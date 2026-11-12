"""Structured optimisation suggestions for people taxed at source (lever ``voluntary-ordinary-assessment`` in ``modules/06-optimization/lever-catalog.json``)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from tools.intake_logic import evaluate

from .book import load_book

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "modules" / "06-optimization" / "lever-catalog.json"


def load_suggestions() -> list[dict]:
    levers = json.loads(FILE.read_text(encoding="utf8"))["levers"]
    return next(x for x in levers if x["id"] == "voluntary-ordinary-assessment")["suggestions"]


def triggered_suggestions(answers: Mapping[str, Mapping], *, book=None) -> list[dict]:
    """Suggestions whose trigger is true for these intake answers; every claim id is checked against the year pack."""
    book = book or load_book()
    out = []
    for suggestion in load_suggestions():
        if evaluate(suggestion["when"], answers) is True:
            for claim_id in suggestion["claims"]:
                book.claim(claim_id)  # raises MissingClaim if the pack does not have it
            out.append({k: suggestion[k] for k in ("id", "title", "text", "claims", "action", "lever")})
    return out
