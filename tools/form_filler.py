"""Plan, check and verify the filling of the online tax return.

The skill has no browser. The assistant uses whatever browser tool its host
offers; this module supplies everything deterministic around it:

* ``check_approval``  : only a final entry sheet the taxpayer approved is used
* ``build_plan``      : ordered actions per screen (navigate, set, read back)
* ``dry_run_text`` / ``entry_guide_text`` : plain-language listings, no browser
* ``verify_screen``   : compares read-back values with the entry sheet
* ``Progress``        : saved per screen, so an interrupted fill resumes
* ``FillRunner``      : drives any browser-like driver (the test mock, or a
  host adapter) under the safety rules

Safety rules enforced here: only approved figures; no value for a field the map
does not list; stop on any mismatch; the driver interface has no submit, so the
final submit is never pressed; uploads need a separate explicit confirmation; no
credentials or access codes are ever typed. Standard library only.

The default way to fill the live form is matching mode (``tools/form_matching.py``,
reached through the commands ``fill-list``, ``match``, ``answer``, ``confirm-page``,
``check-page`` and ``unplaced`` below): the assistant reads the live page and the
tool matches what it sees to the approved figures by code, then by label. The
screen-by-screen plan in this module (``build_plan``, ``FillRunner``) remains for
a map whose screens were all confirmed; it stops when a page differs from the map.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # direct execution: python tools/form_filler.py
    sys.path.insert(0, str(ROOT))

from tools import screen_map as smap  # noqa: E402
from tools.pipeline_state import PipelineError, artifact_hash  # noqa: E402
from tools.storage.atomic import write_atomic  # noqa: E402

MODULE_ID = "08-filing"
SHEET_NAME = "entry-sheet.json"
PROGRESS_NAME = "fill-progress.json"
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


# ---- plan ------------------------------------------------------------------------

def build_plan(sheet: ApprovedSheet, data: Mapping[str, Any]) -> dict[str, Any]:
    """Ordered actions per screen from approved figures and the screen map."""
    if sheet.tax_year != data["tax_year"]:
        raise FillError("screen map is for a different tax year")
    by_key = {f["key"]: f for f in data["fields"]}
    unknown = sorted(set(sheet.entries) - set(by_key))
    if unknown:
        raise FillError(f"no screen target for approved figure(s): {', '.join(unknown[:5])}")
    screens = []
    for sc in smap.screens_in_order(data):
        mapped = smap.fields_of(data, sc["id"])
        items = []
        for f in mapped:
            if f["key"] not in sheet.entries:
                continue  # no approved figure: the field stays untouched
            value = sheet.entries[f["key"]]
            text = format_amount(value, f["rounding"])
            note = ""
            if f["rounding"] == "whole_francs" and value != round_francs(value):
                note = f"rounded to whole francs from {format_amount(value, 'none')}"
            items.append({"key": f["key"], "label": f["label"], "code": f["paper_id"], "form": f["form"],
                          "person": f["person"], "mode": f["mode"], "value": text, "note": note,
                          "verified": f["verified"], "rounding": f["rounding"]})
        if not items:
            continue
        actions: list[dict[str, Any]] = [
            {"action": "navigate", "screen": sc["id"], "how": sc["reach"]["instruction"]},
            {"action": "check_page", "screen": sc["id"], "expected_labels": [f["label"] for f in mapped]}]
        actions += [{"action": "set", "field": i["key"], "label": i["label"], "code": i["code"], "value": i["value"]}
                    for i in items if i["mode"] == "enter"]
        actions += [{"action": "read_back", "field": i["key"], "label": i["label"], "code": i["code"],
                     "expect": i["value"]} for i in items]
        screens.append({"id": sc["id"], "title": sc["title"], "reach": sc["reach"]["instruction"],
                        "verified": sc["verified"], "fields": items,
                        "page_labels": [f["label"] for f in mapped], "actions": actions})
    if not screens:
        raise FillError("nothing to fill")
    return {"tax_year": sheet.tax_year, "sheet_sha256": sheet.sheet_sha256, "run_id": sheet.run_id,
            "run_kind": sheet.run_kind, "screens": screens,
            "never": ["press final submit", "upload documents without separate confirmation",
                      "type credentials or access codes"]}


def check_page(screen: Mapping[str, Any], observed_labels: list[str]) -> None:
    """Stop when the page does not show exactly the fields the map lists for it."""
    want = Counter(_norm(x) for x in screen["page_labels"])
    got = Counter(_norm(x) for x in observed_labels)
    if want != got:
        missing = sorted((want - got).elements())
        extra = sorted((got - want).elements())
        raise FillStop("page_differs", f"The page for '{screen['title']}' differs from the saved map.",
                       {"screen": screen["id"], "missing": missing, "unexpected": extra})


def verify_screen(screen: Mapping[str, Any], readback: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Compare read-back values with the entry sheet. Any not-ok row means stop."""
    results = []
    expected_keys = {i["key"] for i in screen["fields"]}
    for item in screen["fields"]:
        key = item["key"]
        observed = readback.get(key)
        expected = parse_amount(item["value"])
        ok = observed is not None and _same_amount(expected, str(observed), item["rounding"])
        results.append({"field": key, "label": item["label"], "code": item["code"], "expected": item["value"],
                        "observed": None if observed is None else str(observed), "ok": ok})
    for key in sorted(set(readback) - expected_keys):
        results.append({"field": key, "label": key, "code": "", "expected": "(nothing approved)",
                        "observed": str(readback[key]), "ok": False})
    return results


# ---- progress --------------------------------------------------------------------

class Progress:
    """Finished screens, saved after each one. A different entry sheet starts over."""

    def __init__(self, path: str | Path, run_id: str, sheet_sha256: str):
        self.path = Path(path)
        self.run_id = run_id
        self.sheet_sha256 = sheet_sha256
        self.done: list[str] = []
        self.last_stop: dict[str, Any] | None = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if saved.get("run_id") == run_id and saved.get("sheet_sha256") == sheet_sha256:
                self.done = [s for s in saved.get("done", []) if isinstance(s, str)]
                self.last_stop = saved.get("last_stop")
        except (OSError, ValueError, AttributeError):
            pass

    def save(self) -> None:
        write_atomic(self.path, json.dumps({"run_id": self.run_id, "sheet_sha256": self.sheet_sha256,
                                            "done": self.done, "last_stop": self.last_stop}, indent=1))

    def mark_done(self, screen_id: str) -> None:
        if screen_id not in self.done:
            self.done.append(screen_id)
        self.last_stop = None
        self.save()

    def record_stop(self, stop: FillStop) -> None:
        self.last_stop = {"kind": stop.kind, "message": stop.message}
        self.save()


# ---- plain-language texts -------------------------------------------------------------

def dry_run_text(plan: Mapping[str, Any], progress: Progress | None = None) -> str:
    """What will be entered, screen by screen. Touches nothing."""
    total = len(plan["screens"])
    lines = [f"Here is what I will enter in your {plan['tax_year']} online tax return. "
             "Nothing has been typed yet.", ""]
    for n, sc in enumerate(plan["screens"], 1):
        done = progress is not None and sc["id"] in progress.done
        lines.append(f"Screen {n} of {total}: {sc['title']}" + ("  (already done)" if done else ""))
        lines.append(f"  How to get there: {sc['reach']}")
        if not sc["verified"]:
            lines.append("  Note: the grouping of this screen is a proposal; I read the real page before I type anything.")
        for it in sc["fields"]:
            who = {"person_1": " (person 1)", "person_2": " (person 2)"}.get(it["person"], "")
            what = "I read this and compare" if it["mode"] == "calculated" else "I type"
            extra = f" ({it['note']})" if it["note"] else ""
            lines.append(f"  - {it['label']}{who}, form code {it['code']}: {what} CHF {it['value']}{extra}")
        lines.append("  Afterwards I read every value back and compare it with your approved entry sheet.")
        lines.append("")
    lines += ["I will not press the final submit button, upload documents, or type any password or code.",
              "When all screens are done, please review the return and submit it yourself."]
    return "\n".join(lines)


def entry_guide_text(plan: Mapping[str, Any]) -> str:
    """Click-by-click guide for a taxpayer who types the values personally."""
    lines = [f"Entry guide for your {plan['tax_year']} online tax return",
             "Log in yourself and open your return. Then follow the screens in this order.", ""]
    for n, sc in enumerate(plan["screens"], 1):
        lines += [f"Step {n}: {sc['title']}", f"  1. {sc['reach']}"]
        k = 2
        for it in sc["fields"]:
            who = {"person_1": " (person 1)", "person_2": " (person 2)"}.get(it["person"], "")
            if it["mode"] == "calculated":
                lines.append(f"  {k}. Check that '{it['label']}'{who} (code {it['code']}) shows CHF {it['value']}. "
                             "The form calculates it; do not type it.")
            else:
                lines.append(f"  {k}. Click '{it['label']}'{who} (code {it['code']}) and type {it['value']}.")
            k += 1
        lines += [f"  {k}. Compare each value on screen with the list above before you go on.", ""]
    lines.append("When every screen matches, review the whole return and press submit yourself.")
    return "\n".join(lines)


def mismatch_text(results: list[Mapping[str, Any]]) -> str:
    bad = [r for r in results if not r["ok"]]
    lines = ["I stopped because these values on the form do not match your approved entry sheet:"]
    for r in bad:
        shown = "nothing" if r["observed"] is None else r["observed"]
        lines.append(f"  - {r['label']} (code {r['code']}): approved {r['expected']}, form shows {shown}")
    lines.append("Nothing further was entered. Tell me how you would like to proceed.")
    return "\n".join(lines)


# ---- runner ------------------------------------------------------------------------

class Driver(Protocol):
    """What the runner may ask of a browser. There is deliberately no submit."""

    def navigate(self, screen_id: str) -> None: ...
    def page_labels(self) -> list[str]: ...
    def set_value(self, key: str, text: str) -> None: ...
    def read_value(self, key: str) -> str: ...


@dataclass
class FillResult:
    status: str  # "completed" | "stopped"
    screens_done: list[str] = field(default_factory=list)
    stop: FillStop | None = None
    results: list[dict[str, Any]] = field(default_factory=list)

    @property
    def message(self) -> str:
        if self.status == "completed":
            return "All screens are filled and checked. Please review the return and submit it yourself."
        if self.results:
            return mismatch_text(self.results)
        return self.stop.message if self.stop else ""


class FillRunner:
    """Run a plan against a driver. ``confirm`` is asked per screen or once for all."""

    def __init__(self, plan: Mapping[str, Any], driver: Driver, progress: Progress, *,
                 confirm: Callable[[Any], bool], confirm_mode: str = "each"):
        if confirm_mode not in ("each", "all"):
            raise FillError("confirm mode must be 'each' or 'all'")
        self.plan, self.driver, self.progress = plan, driver, progress
        self.confirm, self.confirm_mode = confirm, confirm_mode

    def run(self) -> FillResult:
        pending = [s for s in self.plan["screens"] if s["id"] not in self.progress.done]
        try:
            if pending and self.confirm_mode == "all" and not self.confirm(self.plan):
                raise FillStop("not_confirmed", "You did not confirm, so nothing was entered.")
            for sc in pending:
                if self.confirm_mode == "each" and not self.confirm(sc):
                    raise FillStop("not_confirmed", f"You did not confirm '{sc['title']}', so I stopped.")
                self._fill_screen(sc)
        except FillStop as stop:
            self.progress.record_stop(stop)
            results = stop.details if stop.kind == "mismatch" else []
            return FillResult("stopped", list(self.progress.done), stop, results)
        return FillResult("completed", list(self.progress.done))

    def _fill_screen(self, sc: Mapping[str, Any]) -> None:
        self.driver.navigate(sc["id"])
        check_page(sc, self.driver.page_labels())
        for item in sc["fields"]:
            if item["mode"] == "enter":
                self.driver.set_value(item["key"], item["value"])
        readback = {i["key"]: self.driver.read_value(i["key"]) for i in sc["fields"]}
        results = verify_screen(sc, readback)
        if not all(r["ok"] for r in results):
            raise FillStop("mismatch", "A value on the form does not match the approved entry sheet.", results)
        self.progress.mark_done(sc["id"])


def request_upload(driver: Any, document: str, confirmation: Mapping[str, Any] | None) -> None:
    """Uploads are never part of a plan; each one needs its own explicit confirmation."""
    if not confirmation or confirmation.get("explicit") is not True or confirmation.get("document") != document:
        raise UploadRefused(f"Uploading '{document}' needs your separate, explicit confirmation for that document.")
    driver.upload(document)


# ---- command line (for the assistant) ----------------------------------------------------

def _load_context(args: list[str]) -> tuple[Any, dict[str, Any], Path]:
    opts = {"--state-dir": None, "--sheet-name": SHEET_NAME, "--overlay": None, "--year": None}
    rest = []
    it = iter(args)
    for a in it:
        if a in opts:
            opts[a] = next(it, None)
        else:
            rest.append(a)
    if not opts["--state-dir"]:
        raise FillError("--state-dir is required")
    from tools.pipeline_state import load_pipeline
    from tools.run_session import RunSession
    pipeline = load_pipeline(ROOT / "orchestration/pipeline.json")
    session = RunSession.resume(pipeline, opts["--state-dir"])
    sheet = check_approval(session, approved_artifacts(session), opts["--sheet-name"])
    data = smap.load(year=int(opts["--year"]) if opts["--year"] else session.run.tax_year, overlay=opts["--overlay"])
    return build_plan(sheet, data), {"rest": rest}, Path(opts["--state-dir"])


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # German labels on a Windows console
    args = list(sys.argv[1:] if argv is None else argv)
    from tools import form_matching  # matching mode: the default way to fill the live form
    if args and args[0] in form_matching.COMMANDS:
        return form_matching.main(args)
    if args and args[0] == "dry-run":
        args[0] = "fill-list"
        return form_matching.main(args)
    if not args or args[0] not in ("guide", "plan", "verify", "status"):
        print("usage: form_filler.py fill-list|match|answer|confirm-page|check-page|unplaced|guide --state-dir DIR "
              "[--data-dir DIR] [--page FILE]   (also dry-run, plan, status, verify for a fully confirmed map)")
        return 2
    command, rest = args[0], args[1:]
    screen_id = readback_file = None
    for flag in ("--screen", "--readback"):
        if flag in rest:
            i = rest.index(flag)
            value = rest[i + 1]
            del rest[i:i + 2]
            if flag == "--screen":
                screen_id = value
            else:
                readback_file = value
    try:
        plan, _, state_dir = _load_context(rest)
        progress = Progress(state_dir / PROGRESS_NAME, plan["run_id"], plan["sheet_sha256"])
        if command == "guide":
            print(entry_guide_text(plan))
        elif command == "plan":
            print(json.dumps({**plan, "done": progress.done}, indent=1, ensure_ascii=False))
        elif command == "status":
            left = [s["id"] for s in plan["screens"] if s["id"] not in progress.done]
            print(json.dumps({"done": progress.done, "next": left[:1], "last_stop": progress.last_stop}, indent=1))
        else:
            screen = next((s for s in plan["screens"] if s["id"] == screen_id), None)
            if screen is None or not readback_file:
                raise FillError("verify needs --screen (a screen in the plan) and --readback FILE")
            readback = json.loads(Path(readback_file).read_text(encoding="utf-8"))
            results = verify_screen(screen, readback)
            if all(r["ok"] for r in results):
                progress.mark_done(screen["id"])
                print(f"Screen '{screen['title']}' matches your approved entry sheet.")
            else:
                progress.record_stop(FillStop("mismatch", "mismatch"))
                print(mismatch_text(results))
                return 1
    except (FillError, PipelineError, OSError, ValueError, smap.ScreenMapError) as exc:
        print(f"Cannot continue: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
