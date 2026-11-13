"""Approval, numbers and safety helpers for filling the online tax return.

The skill has no browser. The assistant uses whatever browser tool its host
offers; ``tools/form_matching.py`` does the filling (fill list, matching, preview,
read-back, progress, learned entries). This module supplies what that path rests on:

* ``check_approval``  : only a final entry sheet the taxpayer approved is used
* ``parse_amount`` / ``format_amount`` : amounts as the form shows them
* ``FillStop``        : the run stopped on purpose; the taxpayer must be told why
* ``mismatch_text``   : plain-language text for a read-back that differs
* ``request_upload``  : uploads need a separate explicit confirmation

Safety rules: only approved figures; the driver interface has no submit, so the
final submit is never pressed; uploads need a separate explicit confirmation; no
credentials or access codes are ever typed. No path stops just because a page
differs from the shipped screen map: the live form is read and matched instead.
The commands (``fill-list``, ``match``, ``answer``, ``confirm-page``,
``check-page``, ``unplaced``, ``guide``) are handled by ``form_matching``.
Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # direct execution: python tools/form_filler.py
    sys.path.insert(0, str(ROOT))

from tools.pipeline_state import PipelineError, artifact_hash  # noqa: E402

MODULE_ID = "08-filing"
SHEET_NAME = "entry-sheet.json"
APPROVED_STATES = ("approved", "closed")


class FillError(ValueError):
    """The fill cannot start: approval, entry sheet or map is not usable."""


class FillStop(Exception):
    """The run stopped on purpose; the taxpayer must be told why."""

    def __init__(self, kind: str, message: str, details: Any = None):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.details = details


class UploadRefused(FillStop):
    def __init__(self, message: str):
        super().__init__("upload_not_confirmed", message)


# ---- numbers -------------------------------------------------------------------

_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def parse_amount(text: Any) -> Decimal:
    """Read an amount as the form shows it: Swiss separators, optional CHF and '.-'."""
    if isinstance(text, Decimal):
        return text
    if isinstance(text, bool) or text is None:
        raise FillError("not an amount")
    s = str(text).strip().replace("−", "-").replace("–", "-")
    s = re.sub(r"^(CHF|Fr\.?)\s*", "", s, flags=re.I)
    s = re.sub(r"\.\s*[-]+$", "", s)  # 1'234.- or 1'234.--
    s = re.sub(r"[\s'’  ]", "", s)
    if not _NUMBER.match(s):
        raise FillError(f"not an amount: {text!r}")
    try:
        return Decimal(s)
    except InvalidOperation as exc:
        raise FillError(f"not an amount: {text!r}") from exc


def round_francs(value: Decimal) -> Decimal:
    return value.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def format_amount(value: Decimal, rounding: str = "whole_francs") -> str:
    """Swiss display: 1'234 (whole francs) or 1'234.50."""
    value = round_francs(value) if rounding == "whole_francs" else value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    digits = f"{abs(value):f}"
    whole, _, frac = digits.partition(".")
    grouped = f"{int(whole):,}".replace(",", "'")
    return f"{sign}{grouped}" + (f".{frac}" if frac else "")


def _same_amount(expected: Decimal, observed_text: str, rounding: str) -> bool:
    try:
        observed = parse_amount(observed_text)
    except FillError:
        return False
    if rounding == "whole_francs":
        return observed == round_francs(expected)
    return observed == expected.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _norm(label: str) -> str:
    return re.sub(r"\s+", " ", label).strip().casefold()


# ---- entry sheet and approval ---------------------------------------------------

@dataclass(frozen=True)
class ApprovedSheet:
    tax_year: int
    entries: Mapping[str, Decimal]
    sheet_sha256: str
    artifact_hash: str
    run_id: str
    run_kind: str


def load_entry_sheet(path: str | Path) -> tuple[int, dict[str, Decimal]]:
    """Read the entry sheet: JSON (``entries`` with ``field`` and ``chf``) or the markdown table."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise FillError(f"cannot read entry sheet: {exc}") from exc
    entries: dict[str, Decimal] = {}
    if p.suffix.lower() == ".json":
        try:
            data = json.loads(text)
            year = data["tax_year"]
            rows = data["entries"]
            for row in rows:
                key = row["field"]
                if key in entries:
                    raise FillError(f"entry sheet lists {key} twice")
                entries[key] = parse_amount(row["chf"])
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, FillError):
                raise
            raise FillError(f"entry sheet is malformed: {exc}") from exc
        if type(year) is not int:
            raise FillError("entry sheet needs a tax year")
        return year, entries
    year_match = re.search(r"tax year[^0-9]*(20\d\d)", text, re.I) or re.search(r"\b(20\d\d)\b", text)
    if not year_match:
        raise FillError("entry sheet needs a tax year")
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or not cells[0].isdigit():
            continue
        key = cells[2].split()[0]
        if key in entries:
            raise FillError(f"entry sheet lists {key} twice")
        entries[key] = parse_amount(cells[4])
    if not entries:
        raise FillError("entry sheet has no entries")
    return int(year_match.group(1)), entries


def check_approval(run: Any, artifacts: Mapping[str, str | Path], sheet_name: str = SHEET_NAME) -> ApprovedSheet:
    """Return the entry sheet only if the taxpayer approved exactly these files.

    ``run`` is a PipelineRun or a RunSession. The approval record, the run, the
    year and the hash of the submitted files must all match the files on disk.
    """
    run = getattr(run, "run", run)
    try:
        status = run.status(MODULE_ID)
    except PipelineError as exc:
        raise FillError(f"approval cannot be checked: {exc}") from exc
    if status["state"] not in APPROVED_STATES or not status["approval"]:
        raise FillError("the final entry sheet has not been approved by the taxpayer")
    if sheet_name not in artifacts:
        raise FillError("the entry sheet is not part of the approved files")
    try:
        current = artifact_hash(artifacts)
    except PipelineError as exc:
        raise FillError(f"approved files cannot be read: {exc}") from exc
    approval = status["approval"]
    expected = {"actor_id": run.taxpayer_id, "actor_role": "taxpayer", "explicit": True,
                "run_id": run.run_id, "run_kind": run.run_kind, "module_id": MODULE_ID,
                "tax_year": run.tax_year, "artifact_hash": current}
    if current != status["artifact_hash"] or json.dumps(approval, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise FillError("the entry sheet changed after the taxpayer approved it, or the approval does not match")
    year, entries = load_entry_sheet(artifacts[sheet_name])
    if year != run.tax_year:
        raise FillError("the entry sheet is for a different tax year")
    sheet_hash = hashlib.sha256(Path(artifacts[sheet_name]).read_bytes()).hexdigest()
    return ApprovedSheet(year, entries, sheet_hash, current, run.run_id, run.run_kind)


def approved_artifacts(session: Any) -> dict[str, Path]:
    """The files submitted for the filing step, as recorded in the saved run state."""
    state = getattr(session, "run", session).to_state()
    return {name: Path(path) for name, path in state["modules"][MODULE_ID]["artifacts"].items()}


def mismatch_text(results: list[Mapping[str, Any]]) -> str:
    bad = [r for r in results if not r["ok"]]
    lines = ["I stopped because these values on the form do not match your approved entry sheet:"]
    for r in bad:
        shown = "nothing" if r["observed"] is None else r["observed"]
        lines.append(f"  - {r['label']} (code {r['code']}): approved {r['expected']}, form shows {shown}")
    lines.append("Nothing further was entered. Tell me how you would like to proceed.")
    return "\n".join(lines)


def request_upload(driver: Any, document: str, confirmation: Mapping[str, Any] | None) -> None:
    """Uploads are never part of a plan; each one needs its own explicit confirmation."""
    if not confirmation or confirmation.get("explicit") is not True or confirmation.get("document") != document:
        raise UploadRefused(f"Uploading '{document}' needs your separate, explicit confirmation for that document.")
    driver.upload(document)


# ---- command line (for the assistant) ----------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """All commands live in ``form_matching``; this entry point is kept so the documented call still works."""
    from tools import form_matching
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "dry-run":
        args[0] = "fill-list"
    return form_matching.main(args)


if __name__ == "__main__":
    sys.exit(main())
