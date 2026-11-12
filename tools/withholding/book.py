"""The claim book for the withholding-tax tools: the year pack with every claim file its manifest lists.

``ClaimBook.load`` already merges the claim files named under ``claim_files`` in ``pack.json`` (see
docs/YEAR-PACKS.md), including their own status; this only caches the loaded book.
"""
from __future__ import annotations

import os

from tools import year_pack
from tools.comparisons._core import ClaimBook

_CACHE: dict[tuple, ClaimBook] = {}


def load_book(year: int | None = None, root=None, source_dir=None) -> ClaimBook:
    year = year_pack.latest_year(root) if year is None else year
    key = (year, str(root), str(source_dir), os.environ.get("TAX_SKILL_SOURCE_DIR"))
    if key not in _CACHE:
        _CACHE[key] = ClaimBook.load(year, root, source_dir)
    return _CACHE[key]
