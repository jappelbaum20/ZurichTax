"""The claim book for the withholding-tax tools: the year pack plus the extra claim files its manifest lists."""
from __future__ import annotations

import json
import os

from tools import year_pack
from tools.comparisons._core import ClaimBook

PROVISIONAL = "PROVISIONAL: the withholding-tax rules for tax year {year} are candidates"

_CACHE: dict[tuple, ClaimBook] = {}


def load_book(year: int = 2025, root=None, source_dir=None) -> ClaimBook:
    """Year pack claims plus every claim file named in ``pack.json`` under ``claim_files``.

    The manifest entry is ``{"file": ..., "kind": "claims", "status": "candidate" | "reviewed"}``. A file that is
    still a candidate keeps the book labelled provisional, whatever the pack status says.
    """
    key = (year, str(root), str(source_dir), os.environ.get("TAX_SKILL_SOURCE_DIR"))
    if key in _CACHE:
        return _CACHE[key]
    book = ClaimBook.load(year, root, source_dir)
    if book.figures_allowed:
        pack = year_pack.load_pack(year, root)
        for entry in pack.manifest.get("claim_files", []):
            if entry.get("kind") != "claims":
                continue
            data = json.loads((pack.directory / entry["file"]).read_text(encoding="utf8"))
            book._claims.update(data.get("claims", {}))
            book._tables.update(data.get("tables", {}))
            book.documents.update(data.get("documents", {}))
            if entry.get("status") != "reviewed" and "PROVISIONAL" not in book.label.upper():
                book.label = PROVISIONAL.format(year=year)
        directory = source_dir or os.environ.get("TAX_SKILL_SOURCE_DIR")
        if directory:
            book.verified, book.problems = book.verify_sources(directory)
    _CACHE[key] = book
    return book
