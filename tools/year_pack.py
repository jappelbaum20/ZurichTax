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
    return Pack(year, manifest["status"], directory, manifest)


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
        return FigurePolicy(year, "candidate", True, f"PROVISIONAL: rules for tax year {year} are candidates", True,
            f"Figures for tax year {year} are provisional; the filing gate stays blocked until an independent source review passes.")
    return FigurePolicy(year, "missing", False, "", True,
        f"The official guide for tax year {year} is not available yet. Documents are collected and master data confirmed only; "
        f"no figures are produced. Return when the Canton Zürich Wegleitung for {year} is published.")
