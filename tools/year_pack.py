"""Year packs: everything year-specific lives in ``rules/<year>/``.

A pack directory holds ``pack.json`` (the manifest) plus the rules file, the form
field map, the source lock and the independent review receipt named in it.
The manifest status decides what a run may do (docs/ACCEPTANCE.md, G2):

* ``reviewed``  - figures may be produced.
* ``candidate`` - figures are labelled provisional and the filing gate stays
  blocked until an independent source review passes.
* ``missing``   - the official guide is not published; no figures, collect
  documents and confirm master data only.

The rest of the code asks :func:`figure_policy`; it never reads the status itself.
No network access happens here.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[1]
RULES_ROOT = ROOT / "rules"
STATUSES = ("reviewed", "candidate", "missing")
FILE_KINDS = ("rules", "field_map", "source_lock", "review_receipt")
SOURCE_TIERS = {
    "1": "the year's official Canton Zürich Wegleitung (main source of truth)",
    "2": "other official publications (cantonal and federal leaflets, forms, practice notes)",
    "3": "tax law",
}


class YearPackError(ValueError):
    """The pack is absent, unreadable or inconsistent."""


@dataclass(frozen=True)
class Pack:
    year: int
    status: str
    directory: Path
    manifest: Mapping[str, object]
    problems: tuple[str, ...] = ()   # why a pack whose manifest says "reviewed" is treated as a candidate

    def file(self, kind: str) -> Path:
        """Path of one pack file; raises if the manifest does not list it."""
        files = self.manifest.get("files")
        if self.status == "missing" or not isinstance(files, dict) or kind not in files:
            raise YearPackError(f"Pack {self.year} has no {kind} file")
        name = files[kind]
        if not isinstance(name, str) or Path(name).name != name:
            raise YearPackError(f"Invalid {kind} file name in pack {self.year}")
        return self.directory / name


@dataclass(frozen=True)
class FigurePolicy:
    year: int
    status: str
    figures_allowed: bool
    label: str
    filing_blocked: bool
    message: str


def _root(root) -> Path:
    return Path(root) if root is not None else RULES_ROOT


def pack_dir(year: int, root=None) -> Path:
    return _root(root) / str(year)


def load_pack(year: int, root=None) -> Pack:
    """Load the pack for a year; a year without a pack reads as status ``missing``."""
    directory = pack_dir(year, root)
    manifest_path = directory / "pack.json"
    if not manifest_path.is_file():
        return Pack(year, "missing", directory, {"year": year, "status": "missing", "message": "no pack"})
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise YearPackError(f"Cannot read pack manifest for {year}") from exc
    if not isinstance(manifest, dict) or manifest.get("year") != year or manifest.get("status") not in STATUSES:
        raise YearPackError(f"Invalid pack manifest for {year}")
    if manifest["status"] != "missing":
        files = manifest.get("files")
        if not isinstance(files, dict) or not set(FILE_KINDS) <= set(files):
            raise YearPackError(f"Pack {year} must list {', '.join(FILE_KINDS)}")
    pack = Pack(year, manifest["status"], directory, manifest)
    if pack.status == "reviewed":
        problems = review_problems(pack)
        if problems:      # an edited status line alone never makes a pack reviewed
            return Pack(year, "candidate", directory, manifest, tuple(problems))
    return pack


def _json_file(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError, UnicodeError, ValueError):
        return None


def review_problems(pack: Pack) -> list[str]:
    """Why the pack is not reviewed, though its manifest says so. Empty list: every check passes.

    Reviewed needs, for the rules, the field map and the source lock: ``candidate_only`` off in the file, and a
    receipt naming reviewer, date and scope whose sha256 matches the bytes on disk. Each additional claim file is
    held to the same test on its own (see :func:`claim_files`), so a figure from an unreviewed claim file stays
    provisional even in a reviewed pack.
    """
    problems: list[str] = []
    receipt_path = pack.file("review_receipt")
    receipt = _json_file(receipt_path)
    if not isinstance(receipt, dict):
        return ["the review receipt is missing or unreadable"]
    for key, label in (("reviewer", "reviewer"), ("reviewed_at", "date"), ("scope", "scope")):
        if not isinstance(receipt.get(key), str) or not receipt[key].strip():
            problems.append(f"the review receipt names no {label}")
    if receipt.get("verdict") != "pass":
        problems.append("the review receipt does not say pass")
    recorded = receipt.get("reviewed_files")
    recorded = recorded if isinstance(recorded, dict) else {}
    for kind in ("rules", "field_map", "source_lock"):
        path = pack.file(kind)
        data = _json_file(path)
        if not isinstance(data, dict) or data.get("candidate_only") is not False:
            problems.append(f"{path.name} still says candidate_only")
        sha = recorded.get(f"rules/{pack.year}/{path.name}", recorded.get(path.name))
        if sha is None:
            problems.append(f"{path.name} has no entry in the review receipt")
        elif sha != claim_file_digest(path):
            problems.append(f"{path.name} changed after its review")
        read = receipt.get("reviewed_sha256")
        read = read.get(path.name) if isinstance(read, dict) else None
        if read is None:
            problems.append(f"the review receipt holds no record of the bytes the reviewer read for {path.name}")
        elif read != reviewed_bytes_digest(path):
            problems.append(f"{path.name} is not the file the reviewer read (only candidate_only may differ)")
    return problems


@dataclass(frozen=True)
class ClaimFile:
    """An additional claim file listed in ``pack.json`` under ``claim_files`` (see docs/YEAR-PACKS.md)."""
    id: str
    path: Path
    status: str          # "reviewed" or "candidate": what a figure from this file may be called
    problems: tuple[str, ...] = ()


def reviewed_bytes_digest(path: Path) -> str:
    """sha256 (LF line endings) of the file with its single ``candidate_only`` flag put back to true: the bytes a reviewer
    read. Setting that flag to false after the review is the only change a receipt allows. Empty if the flag is not found."""
    data = path.read_bytes().replace(bytes([13, 10]), bytes([10]))
    flag, true = b'"candidate_only": false', b'"candidate_only": true'
    if data.count(flag) != 1:
        return ""
    return hashlib.sha256(data.replace(flag, true)).hexdigest()


def claim_file_digest(path: Path) -> str:
    """sha256 of the file with line endings normalised to LF, so the receipt holds on every platform."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def claim_files(pack: Pack) -> list[ClaimFile]:
    """The additional claim files of a pack, each with its own status.

    A file counts as ``reviewed`` only if the manifest says so, its own ``candidate_only`` flag is off and its
    review receipt (``reviewer``, ``date``, ``sha256`` of the file bytes) matches the bytes on disk. Anything else
    is ``candidate`` and the reason is kept in ``problems``.
    """
    entries = pack.manifest.get("claim_files", []) if pack.status != "missing" else []
    if not isinstance(entries, list):
        raise YearPackError(f"claim_files of pack {pack.year} must be a list")
    out, seen = [], set()
    for entry in entries:
        if not isinstance(entry, dict) or not {"id", "file", "status"} <= set(entry):
            raise YearPackError(f"Each claim file of pack {pack.year} needs id, file and status")
        name = entry["file"]
        if entry["id"] in seen or not isinstance(name, str) or Path(name).name != name:
            raise YearPackError(f"Invalid or repeated claim file in pack {pack.year}: {entry.get('id')}")
        if entry["status"] not in ("reviewed", "candidate"):
            raise YearPackError(f"Claim file {entry['id']} must be reviewed or candidate")
        seen.add(entry["id"])
        path = pack.directory / name
        if not path.is_file():
            raise YearPackError(f"Claim file {name} of pack {pack.year} is missing")
        status, problems = entry["status"], []
        if status == "reviewed":
            receipt = entry.get("review_receipt")
            try:
                data = json.loads(path.read_text(encoding="utf8"))
            except (OSError, ValueError) as exc:
                raise YearPackError(f"Cannot read claim file {name}") from exc
            if data.get("candidate_only") is not False:
                problems.append("the file still says candidate_only")
            if not isinstance(receipt, dict) or not {"reviewer", "date", "sha256"} <= set(receipt):
                problems.append("no review receipt entry")
            elif receipt["sha256"] != claim_file_digest(path):
                problems.append("the file changed after its review receipt")
            elif receipt.get("reviewed_sha256") is None:
                problems.append("the receipt holds no record of the bytes the reviewer read")
            elif receipt["reviewed_sha256"] != reviewed_bytes_digest(path):
                problems.append("the file is not the one the reviewer read (only candidate_only may differ)")
            if problems:
                status = "candidate"
        out.append(ClaimFile(entry["id"], path, status, tuple(problems)))
    return out


CATALOGUE_PATH = "modules/02-documents/document-catalog.json"


def catalogue_reference(root=None, year=None) -> dict:
    """The document catalogue baseline a pack was built with: file and sha256 (line endings normalised).

    With ``year`` it also names the snapshot file ``document-catalogue-<year>.json`` that the pack keeps next to its
    rules, so the baseline itself (not only a hash) is part of the pack.
    """
    path = (Path(root) if root is not None else ROOT) / CATALOGUE_PATH
    ref = {"file": CATALOGUE_PATH, "sha256": claim_file_digest(path),
           "note": "Document catalogue used as the baseline for this tax year's document checklist."}
    if year is not None:
        ref["snapshot"] = f"document-catalogue-{year}.json"
    return ref


def catalogue_problems(pack: Pack, root=None) -> list[str]:
    """Empty when the pack references the document catalogue and the hash still matches the file."""
    ref = pack.manifest.get("document_catalogue")
    if not isinstance(ref, dict) or not {"file", "sha256"} <= set(ref):
        return ["the pack names no document catalogue baseline"]
    problems = []
    snapshot = ref.get("snapshot")
    if not isinstance(snapshot, str) or Path(snapshot).name != snapshot:
        problems.append("the pack keeps no copy of its document catalogue baseline")
    elif not (pack.directory / snapshot).is_file():
        problems.append(f"the document catalogue baseline copy {snapshot} is missing from the pack")
    elif claim_file_digest(pack.directory / snapshot) != ref["sha256"]:
        problems.append(f"the document catalogue baseline copy {snapshot} does not match the hash the pack recorded")
    now = catalogue_reference(root)
    if ref["file"] != now["file"] or ref["sha256"] != now["sha256"]:
        problems.append("the document catalogue changed since this pack recorded its baseline")
    return problems


def latest_year(root=None) -> int:
    """The newest year that has a pack with figures (the default when a caller names no year)."""
    years = available_years(root)
    if not years:
        raise YearPackError("no year pack is available")
    return years[-1]


def pack_status(year: int, root=None) -> str:
    return load_pack(year, root).status


def available_years(root=None, *, include_missing: bool = False) -> list[int]:
    """Years that have a pack, oldest first; ``missing`` markers only on request."""
    base = _root(root)
    years = []
    if base.is_dir():
        for child in base.iterdir():
            if re.fullmatch(r"[0-9]{4}", child.name) and (child / "pack.json").is_file():
                try:
                    status = load_pack(int(child.name), root).status
                except YearPackError:
                    continue
                if include_missing or status != "missing":
                    years.append(int(child.name))
    return sorted(years)


def figure_policy(year: int, root=None) -> FigurePolicy:
    """The one question the rest of the code asks: may figures be produced for ``year``, and with what label."""
    pack = load_pack(year, root)
    if pack.status == "reviewed":
        return FigurePolicy(year, "reviewed", True, f"Rules for tax year {year}: reviewed", False,
                            f"Figures may be produced for tax year {year}.")
    if pack.status == "candidate":
        why = f" (marked reviewed, but: {'; '.join(pack.problems)})" if pack.problems else ""
        return FigurePolicy(year, "candidate", True, f"PROVISIONAL: rules for tax year {year} are candidates", True,
            f"Figures for tax year {year} are provisional{why}; the filing gate stays blocked until an independent source review passes.")
    return FigurePolicy(year, "missing", False, "", True,
        f"The official guide for tax year {year} is not available yet. Documents are collected and master data confirmed only; "
        f"no figures are produced. Return when the Canton Zürich Wegleitung for {year} is published.")
