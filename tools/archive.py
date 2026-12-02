"""Outputs of a tax year and the read-only pack of the year (G10).

For each year the vault holds, in the same shape on every backend:

* ``results``: one row per figure and kind (``filed``, ``estimate``, ``assessment``, ``final_bill``);
* ``deductions``: the comparisons, the choice and whether it was approved;
* ``tax_years``: the filing date, the dates the assessment and the final bill were recorded, and the
  lessons and reminders for next year.

An assessment (Veranlagung) and a final bill arrive months after filing. ``record_assessment`` and
``record_final_bill`` add them later without touching what was filed, and ``variance`` shows the
difference. ``build_year_pack`` writes a folder for the year: entry sheet, choices, estimate, results,
document index with local paths (the originals are referenced and given a checksum, never copied),
the source versions used and a checksums manifest. The files are set read-only. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable, Mapping

from tools import year_pack
from tools.storage.atomic import write_atomic
from tools.storage.base import VaultStorage
from tools.storage.schema import validate_record

KINDS = ("filed", "estimate", "assessment", "final_bill")
KIND_TEXT = {"filed": "Filed", "estimate": "Estimate", "assessment": "Assessment", "final_bill": "Final bill"}
SUMMARY_FIELD = "total_tax"          # the one figure the estimate, the assessment and the final bill share
MANIFEST = "MANIFEST.sha256"
NOTE_FIELDS = ("filed_on", "assessment_on", "final_bill_on", "lessons", "reminders")


class ArchiveError(ValueError):
    """A figure, date or pack is not usable."""


def _amount(value: Any, label: str) -> float:
    if isinstance(value, bool) or value is None:
        raise ArchiveError(f"{label}: an amount in CHF is needed")
    try:
        number = Decimal(str(value).replace("'", "").strip())
    except InvalidOperation as exc:
        raise ArchiveError(f"{label}: not a number") from exc
    if not number.is_finite():
        raise ArchiveError(f"{label}: not a number")
    return float(number)


def _date(value: Any, label: str) -> str:
    text = str(value or "").strip()
    parts = text.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts) or len(parts[0]) != 4:
        raise ArchiveError(f"{label}: give the date as YYYY-MM-DD")
    return text


def result_id(year: int, kind: str, field: str) -> str:
    return f"{year}:{kind}:{field}"


def _year_row(vault: VaultStorage, year: int) -> dict[str, Any]:
    row = vault.get("tax_years", str(year))
    if row is None:
        row = {"id": str(year), "tax_year": year, "status": "in progress", "current_step": 1, "total_steps": 10,
               "next_action": "Continue with your tax return."}
    return dict(row)


def _set_year_notes(vault: VaultStorage, year: int, **notes: str) -> dict[str, Any]:
    row = _year_row(vault, year)
    row.update({k: v for k, v in notes.items() if v is not None})
    return vault.upsert("tax_years", row)


# ---- figures ------------------------------------------------------------------------------------------
def record_results(vault: VaultStorage, year: int, kind: str, figures: Mapping[str, Any], *,
                   source: str = "", recorded_on: str | None = None) -> list[str]:
    """Write one result row per figure. A figure written again replaces the earlier row of the same kind."""
    if kind not in KINDS:
        raise ArchiveError(f"unknown kind of result: {kind}")
    if not figures:
        raise ArchiveError("no figures to record")
    records = []
    day = _date(recorded_on, "date") if recorded_on else None
    for field, value in figures.items():
        rec = {"id": result_id(year, kind, field), "tax_year": year, "field": field, "kind": kind,
               "amount_chf": _amount(value, field), "source": source or None,
               "recorded_on": day}
        validate_record("results", rec)
        vault._check_outgoing("results", rec)
        records.append(rec)
    for rec in records:
        vault.upsert("results", rec)
    return [rec["id"] for rec in records]


def record_estimate(vault: VaultStorage, year: int, figures: Mapping[str, Any], *, source: str = "tax estimate") -> list[str]:
    return record_results(vault, year, "estimate", figures, source=source)


def record_filing(vault: VaultStorage, year: int, filed_on: str, figures: Mapping[str, Any], *,
                  source: str = "approved entry sheet") -> list[str]:
    """The taxpayer filed on ``filed_on``: keep the filed figure of every form field and the date."""
    day = _date(filed_on, "filing date")
    ids = record_results(vault, year, "filed", figures, source=source, recorded_on=day)
    _set_year_notes(vault, year, filed_on=day)
    return ids


def record_assessment(vault: VaultStorage, year: int, figures: Mapping[str, Any], received_on: str, *,
                      source: str = "assessment notice") -> list[str]:
    """Months after filing: the figures of the assessment notice. What was filed is not changed."""
    day = _date(received_on, "date of the assessment notice")
    ids = record_results(vault, year, "assessment", figures, source=source, recorded_on=day)
    _set_year_notes(vault, year, assessment_on=day)
    return ids


def record_final_bill(vault: VaultStorage, year: int, amount_chf: Any, received_on: str, *,
                      field: str = SUMMARY_FIELD, source: str = "final bill") -> list[str]:
    """The amount of the final bill (tax to pay, or a refund as a negative number)."""
    day = _date(received_on, "date of the final bill")
    ids = record_results(vault, year, "final_bill", {field: amount_chf}, source=source, recorded_on=day)
    _set_year_notes(vault, year, final_bill_on=day)
    return ids


def record_lessons(vault: VaultStorage, year: int, lessons: Iterable[str] = (), reminders: Iterable[str] = ()) -> dict[str, Any]:
    """Lessons and reminders for next year, one per line."""
    clean = lambda items: "\n".join(s.strip() for s in items if s and s.strip())  # noqa: E731
    return _set_year_notes(vault, year, lessons=clean(lessons), reminders=clean(reminders))


def record_choices(vault: VaultStorage, year: int, choices: Iterable[Mapping[str, Any]]) -> list[str]:
    """Keep the deduction choices: ``topic``, ``options`` [{option, chf}], ``choice``, ``approved``, ``reason``."""
    ids = []
    for item in choices:
        topic = item["topic"]
        rec = {"id": f"{year}:{topic}", "tax_year": year, "topic": topic,
               "options": [{"option": str(o["option"]), "chf": _amount(o["chf"], topic)} for o in item["options"]],
               "choice": item.get("choice"), "approved": bool(item.get("approved", False)),
               "reason": item.get("reason", "")}
        vault.upsert("deductions", rec)
        ids.append(rec["id"])
    return ids


# ---- reading back -------------------------------------------------------------------------------------
def results_for(vault: VaultStorage, year: int) -> dict[str, dict[str, Decimal]]:
    """``{field: {kind: amount}}`` for the year."""
    out: dict[str, dict[str, Decimal]] = {}
    for rec in vault.query("results", tax_year=year):
        if rec.get("amount_chf") is not None:
            out.setdefault(rec["field"], {})[rec["kind"]] = Decimal(str(rec["amount_chf"]))
    return out


def variance(vault: VaultStorage, year: int) -> dict[str, Any]:
    """How the assessment and the final bill differ from what was filed and estimated.

    One row per figure that exists in at least two kinds. ``assessment_vs_filed`` is assessment minus filed;
    ``final_vs_estimate`` is the final bill minus the estimate. Nothing is guessed: a missing side is None.
    """
    rows = []
    for field, kinds in sorted(results_for(vault, year).items()):
        if len(kinds) < 2:
            continue
        diff = lambda a, b: (kinds[a] - kinds[b]) if a in kinds and b in kinds else None  # noqa: E731
        rows.append({"field": field, **{k: kinds.get(k) for k in KINDS},
                     "assessment_vs_filed": diff("assessment", "filed"),
                     "final_vs_estimate": diff("final_bill", "estimate"),
                     "final_vs_assessment": diff("final_bill", "assessment")})
    return {"year": year, "rows": rows, "text": variance_text(year, rows)}


def _chf(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    whole, _, frac = f"{abs(value):.2f}".partition(".")
    text = f"{int(whole):,}".replace(",", "'")
    return f"{sign}CHF {text}" + ("" if frac == "00" else f".{frac}")


def variance_text(year: int, rows: list[dict[str, Any]]) -> str:
    if not rows:
        return f"Tax year {year}: no assessment or final bill has been recorded yet, so there is nothing to compare."
    lines = [f"Tax year {year}: what changed after you filed"]
    for row in rows:
        for key, label, base in (("assessment_vs_filed", "the assessment against what you filed", "filed"),
                                 ("final_vs_estimate", "the final bill against our estimate", "estimate")):
            diff = row[key]
            if diff is None:
                continue
            word = "the same" if diff == 0 else ("higher" if diff > 0 else "lower")
            amount = "" if diff == 0 else f" by {_chf(abs(diff))}"
            lines.append(f"- {row['field']}: {label} is {word}{amount} ({_chf(row[base])} to "
                         f"{_chf(row['assessment'] if key == 'assessment_vs_filed' else row['final_bill'])}).")
    return "\n".join(lines)


def carry_forward(vault: VaultStorage, year: int) -> dict[str, Any]:
    """What this year hands to the next: lessons, reminders and the documents that arrive every year."""
    row = _year_row(vault, year)
    docs = [d for d in vault.query("documents", tax_year=year) if d.get("status") != "not applicable"]
    return {"year": year, "lessons": [s for s in (row.get("lessons") or "").splitlines() if s],
            "reminders": [s for s in (row.get("reminders") or "").splitlines() if s],
            "recurring_documents": sorted({d["document_id"] for d in docs})}


# ---- the read-only pack ---------------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def source_versions(year: int, rules_root: Any = None, claims_used: Iterable[str] = ()) -> dict[str, Any]:
    """Which pinned sources and rule files the figures of the year rest on."""
    pack = year_pack.load_pack(year, rules_root)
    out: dict[str, Any] = {"year": year, "pack_status": pack.status, "figures_label": year_pack.figure_policy(year, rules_root).label,
                           "pack_manifest_sha256": None, "rule_files": {}, "claim_files": [], "official_sources": {},
                           "claims_used": sorted(set(claims_used))}
    if pack.status == "missing":
        return out
    out["pack_manifest_sha256"] = sha256_file(pack.directory / "pack.json")
    for kind in year_pack.FILE_KINDS:
        path = pack.file(kind)
        out["rule_files"][path.name] = year_pack.claim_file_digest(path)
    lock = json.loads(pack.file("source_lock").read_text(encoding="utf-8"))
    docs = dict(lock.get("documents", {}))
    for cf in year_pack.claim_files(pack):
        out["claim_files"].append({"id": cf.id, "file": cf.path.name, "status": cf.status,
                                   "sha256": year_pack.claim_file_digest(cf.path), "problems": list(cf.problems)})
        docs.update(json.loads(cf.path.read_text(encoding="utf-8")).get("documents", {}))
    out["official_sources"] = {k: {"title": v.get("title"), "url": v.get("url"), "sha256": v.get("sha256")}
                               for k, v in sorted(docs.items())}
    return out


def _json(path: Path, data: Any) -> None:
    write_atomic(path, json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False, default=str) + "\n")


def _document_index(vault: VaultStorage, year: int) -> list[dict[str, Any]]:
    index = []
    for rec in sorted(vault.query("documents", tax_year=year), key=lambda r: r["id"]):
        entry = {"document_id": rec["document_id"], "person": rec.get("person"), "status": rec["status"],
                 "kept_locally_at": rec.get("kept_locally_at"), "sha256_of_original": None}
        where = rec.get("kept_locally_at")
        if where and Path(where).is_file():
            entry["sha256_of_original"] = sha256_file(Path(where))      # the original stays where it is
        index.append(entry)
    return index


def _choices_text(year: int, choices: list[dict[str, Any]]) -> str:
    lines = [f"Your choices for tax year {year}", ""]
    for c in choices:
        options = "; ".join(f"{o['option']} (CHF {o['chf']})" for o in c["options"])
        state = "approved" if c.get("approved") else "not approved"
        lines.append(f"- {c['topic']}: {options}. Your choice: {c.get('choice') or 'none yet'} ({state}). {c.get('reason', '')}".rstrip())
    return "\n".join(lines) + "\n"


def build_year_pack(vault: VaultStorage, year: int, out_dir: str | Path, *, entry_sheet: str | Path | None = None,
                    rules_root: Any = None, claims_used: Iterable[str] = ()) -> dict[str, Any]:
    """Write the read-only pack of the year into ``out_dir`` (a new folder) and return what it holds.

    The folder is rebuilt only into an empty or absent place: a frozen pack is never overwritten.
    """
    folder = Path(out_dir)
    if folder.exists() and any(folder.iterdir()):
        raise ArchiveError("this pack folder already exists; a frozen pack is not overwritten")
    folder.mkdir(parents=True, exist_ok=True)
    row = _year_row(vault, year)
    choices = sorted(vault.query("deductions", tax_year=year), key=lambda r: r["topic"])
    results = sorted(vault.query("results", tax_year=year), key=lambda r: r["id"])
    if entry_sheet is not None:
        sheet = Path(entry_sheet)
        write_atomic(folder / "entry-sheet.json", sheet.read_text(encoding="utf-8"))
    _json(folder / "choices.json", choices)
    write_atomic(folder / "choices.txt", _choices_text(year, choices))
    _json(folder / "estimate.json", [r for r in results if r["kind"] == "estimate"])
    _json(folder / "results.json", results)
    write_atomic(folder / "variance.txt", variance(vault, year)["text"] + "\n")
    _json(folder / "documents.json", _document_index(vault, year))
    _json(folder / "sources.json", source_versions(year, rules_root, claims_used))
    _json(folder / "year.json", {k: row.get(k) for k in ("tax_year", "status", "pack_status", "key_results", *NOTE_FIELDS)})
    carry = carry_forward(vault, year)
    _json(folder / "carry-forward.json", carry)
    write_atomic(folder / "README.txt", "\n".join([
        f"Your records for tax year {year}", "",
        "This folder is a read-only copy of what was decided and filed. Your original documents are NOT in it:",
        "documents.json lists where each one is kept on this computer, with a checksum of the original.",
        f"{MANIFEST} lists a checksum for every file here, so you can see whether anything was changed.",
        "Nothing in this folder is uploaded to Notion.", ""]))
    files = sorted(p for p in folder.iterdir() if p.is_file())
    lines = [f"{sha256_file(p)}  {p.name}" for p in files]
    write_atomic(folder / MANIFEST, "\n".join(lines) + "\n")
    for p in folder.iterdir():
        os.chmod(p, stat.S_IREAD)
    return {"folder": str(folder), "files": [p.name for p in files] + [MANIFEST], "year": year}


def verify_year_pack(folder: str | Path) -> list[str]:
    """Problems found in a pack folder: a missing, changed or extra file. An empty list means it is intact."""
    base = Path(folder)
    manifest = base / MANIFEST
    if not manifest.is_file():
        return [f"{MANIFEST} is missing"]
    listed: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        if name:
            listed[name] = digest
    problems = []
    for name, digest in listed.items():
        path = base / name
        if not path.is_file():
            problems.append(f"{name} is missing")
        elif sha256_file(path) != digest:
            problems.append(f"{name} was changed")
    for path in base.iterdir():
        if path.is_file() and path.name != MANIFEST and path.name not in listed:
            problems.append(f"{path.name} is not in the manifest")
    return problems


def is_read_only(folder: str | Path) -> bool:
    return all(not os.access(p, os.W_OK) for p in Path(folder).iterdir() if p.is_file())
