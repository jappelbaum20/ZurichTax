"""Closed lists a taxpayer picks from instead of typing (standard library only).

* ``resident_canton``: the 26 Swiss cantons (a fixed list; the bank holds it).
* ``municipality_dec31``: the municipalities of the pinned municipal list of the tax year, read from the year pack's
  claim files (``municipal.multipliers.<year>``). If a year has no such list yet, the question stays a text question.

A question in the bank asks for a list with ``"choices_from": "<table id with {year}>"``. :func:`resolve_choices`
fills ``choices`` and ``options`` for the tax year; :func:`match_choice` accepts what a person (or an earlier year's
carried answer) wrote in other spellings (umlauts, case, the canton's English name) and returns the listed value.
"""
from __future__ import annotations

import copy
import json
import unicodedata
from pathlib import Path
from typing import Any

from tools import year_pack

CANTONS = (
    ("AG", "Aargau", "Aargau"), ("AI", "Appenzell Innerrhoden", "Appenzell Inner Rhodes"),
    ("AR", "Appenzell Ausserrhoden", "Appenzell Outer Rhodes"), ("BE", "Bern", "Bern"), ("BL", "Basel-Landschaft", "Basel-Landschaft"),
    ("BS", "Basel-Stadt", "Basel-Stadt"), ("FR", "Freiburg", "Fribourg"), ("GE", "Genf", "Geneva"), ("GL", "Glarus", "Glarus"),
    ("GR", "Graubünden", "Grisons"), ("JU", "Jura", "Jura"), ("LU", "Luzern", "Lucerne"), ("NE", "Neuenburg", "Neuchâtel"),
    ("NW", "Nidwalden", "Nidwalden"), ("OW", "Obwalden", "Obwalden"), ("SG", "St. Gallen", "St. Gallen"),
    ("SH", "Schaffhausen", "Schaffhausen"), ("SO", "Solothurn", "Solothurn"), ("SZ", "Schwyz", "Schwyz"),
    ("TG", "Thurgau", "Thurgau"), ("TI", "Tessin", "Ticino"), ("UR", "Uri", "Uri"), ("VD", "Waadt", "Vaud"),
    ("VS", "Wallis", "Valais"), ("ZG", "Zug", "Zug"), ("ZH", "Zürich", "Zurich"),
)


def fold(text: Any) -> str:
    """Lower case without accents or dots; ``ue`` for ``ü`` is folded too, so 'Zuerich' and 'Zürich' meet."""
    text = unicodedata.normalize("NFKD", str(text).strip().lower())
    text = "".join(c for c in text if not unicodedata.combining(c)).replace(".", "").replace("  ", " ")
    return text.replace("ue", "u").replace("oe", "o").replace("ae", "a")


def canton_choices() -> list[dict[str, str]]:
    return [{"value": code, "label": f"{en} ({code})" if en == de else f"{en} / {de} ({code})"} for code, de, en in CANTONS]


def read_table(year: int, table_id: str, root=None) -> dict[str, Any] | None:
    """The table ``table_id`` from the main rules file or a claim file of the year's pack, or ``None``."""
    try:
        pack = year_pack.load_pack(year, root)
    except year_pack.YearPackError:
        return None
    if pack.status == "missing":
        return None
    manifest = json.loads((pack.directory / "pack.json").read_text(encoding="utf-8"))
    names = [pack.file("rules").name] + [entry["file"] for entry in manifest.get("claim_files", [])]
    for name in names:
        path = pack.directory / name
        if not path.is_file():
            continue
        table = json.loads(path.read_text(encoding="utf-8")).get("tables", {}).get(table_id)
        if table:
            return table
    return None


def municipalities(year: int, root=None) -> list[str]:
    table = read_table(year, f"municipal.multipliers.{year}", root)
    return sorted(table["rows"], key=fold) if table else []


def resolve_choices(questions: list[dict[str, Any]], year: int, root=None) -> list[dict[str, Any]]:
    """A copy of the bank in which every ``choices_from`` question has its choices for ``year``. Where the year has
    no list, the question stays a text question (its input hint and reason are already in the bank)."""
    out = []
    for question in questions:
        source = question.get("choices_from")
        if not source:
            out.append(question)
            continue
        question = copy.deepcopy(question)
        names = municipalities(year, root) if source == "municipalities" else []
        if names:
            question["choices"] = [{"value": name, "label": name} for name in names]
            question["options"] = names
        else:
            question["answer_type"], question["choices"] = "text", None
            question.pop("options", None)
        out.append(question)
    return out


def match_choice(question: dict[str, Any], value: Any) -> Any:
    """The listed value that ``value`` means, or ``None``. Accepts the value, the label, a canton's English or German
    name, and spellings that differ only by case, accents or ``ue``/``ü``."""
    if not isinstance(value, str) or not value.strip():
        return None
    options = list(question.get("options") or [])
    wanted = fold(value)
    labels = {c["value"]: c.get("label", "") for c in question.get("choices") or [] if isinstance(c, dict)}
    for option in options:
        if wanted in (fold(option), fold(labels.get(option, ""))):
            return option
    if question["id"] == "resident_canton":
        for code, de, en in CANTONS:
            if code in options and wanted in (fold(de), fold(en)):
                return code
    return None
