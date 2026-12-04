"""Explain a tax term from the year's official guide.

The glossary of a year (``rules/<year>/glossary-<year>.json``) holds a plain-language explanation for each term and
the page of a pinned official document where the term is treated. The explanation carries no amount: every amount
shown is read from the year's claims, with its own page. A term that is not in the glossary gets no explanation
from this file; the answer then says how the assistant must go on (official sources only, named, or "not covered").

    python tools/explain.py --year YEAR Eigenmietwert
    python tools/explain.py --year YEAR --list
    python tools/explain.py --year YEAR --verify          # needs TAX_SKILL_SOURCE_DIR and pdftotext

Standard library only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import year_pack
from tools.comparisons._core import ClaimBook, chf

ENTRY_KEYS = {"id", "term", "also", "plain", "source", "figures"}
JURISDICTIONS = {("ZH",): "cantonal and municipal tax", ("DBST",): "federal tax",
                 ("DBST", "ZH"): "cantonal, municipal and federal tax"}
NOT_COVERED = ("'{term}' is not in the {year} glossary. Answer only from the {year} official guide or another official "
               "source (the cantonal tax office at zh.ch, the federal tax administration), and name the document and "
               "the page. If no official source covers it, say so and refer the taxpayer to the tax office "
               "(Steueramt) or an advisor. Do not answer from memory.")
NO_GLOSSARY = ("There is no glossary for tax year {year}. Answer only from that year's official guide or another "
               "official source, and name the document and the page; otherwise say it is not covered.")


class GlossaryError(ValueError):
    """The glossary is unreadable or breaks its own rules."""


def glossary_path(year: int, root=None) -> Path:
    return year_pack.pack_dir(year, root) / f"glossary-{year}.json"


def load_glossary(year: int, root=None) -> dict[str, Any] | None:
    path = glossary_path(year, root)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise GlossaryError(f"the {year} glossary cannot be read") from exc
    if not isinstance(data, dict) or data.get("tax_year") != year or not isinstance(data.get("entries"), list):
        raise GlossaryError(f"the {year} glossary is not for tax year {year}")
    return data


def _key(text: str) -> str:
    """Lower case, letters and digits only, umlauts folded: 'Säule 3a', 'saeule 3a' and 'SAULE-3A' are one key."""
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss")).lower()
    text = "".join(c for c in text if c.isalnum())
    return text.replace("ae", "a").replace("oe", "o").replace("ue", "u")


def _names(entry: Mapping[str, Any]) -> list[str]:
    return [entry["id"], entry["term"], *entry.get("also", [])]


def find(term: str, glossary: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The entry for a term: an exact name first, then a name that contains the term or is contained in it."""
    wanted = _key(term)
    if not wanted:
        return None
    for entry in glossary["entries"]:
        if wanted in {_key(n) for n in _names(entry)}:
            return entry
    if len(wanted) < 4:
        return None
    hits = [e for e in glossary["entries"] if any(wanted in _key(n) or (len(_key(n)) >= 5 and _key(n) in wanted)
                                                  for n in _names(e))]
    return hits[0] if len(hits) == 1 else None


def _amount(claim: Mapping[str, Any]) -> str:
    value, unit = Decimal(claim["value"]), str(claim.get("unit", ""))
    if unit.startswith("CHF"):
        rest = unit[3:].strip("_").replace("_", " ")
        return chf(value) + (f" ({rest})" if rest else "")
    if unit.startswith("fraction"):
        percent = (value * 100).normalize()
        return f"{percent:f}%"
    return f"{value.normalize():f} {unit.replace('_', ' ')}".strip()


def _where(source: Mapping[str, Any], documents: Mapping[str, Mapping]) -> dict[str, Any]:
    doc = documents.get(source["document_id"], {})
    return {"document_id": source["document_id"], "title": doc.get("title", source["document_id"]),
            "page": source["pdf_page"], "url": doc.get("url", source.get("url", ""))}


def explain(term: str, year: int, *, root=None, book: ClaimBook | None = None, source_dir=None, require_sources: bool = False) -> dict[str, Any]:
    """What the year's glossary says about a term, with its official page and the year's amounts.

    ``found`` is False when the year has no glossary or the term is not in it; ``text`` then tells the assistant
    how to answer. Nothing here is a tax rule or a decision about a taxpayer's case.
    """
    glossary = load_glossary(year, root)
    if glossary is None:
        return {"found": False, "term": term, "year": year, "text": NO_GLOSSARY.format(year=year)}
    entry = find(term, glossary)
    if entry is None:
        return {"found": False, "term": term, "year": year, "text": NOT_COVERED.format(term=term, year=year),
                "known_terms": [e["term"] for e in glossary["entries"]]}
    if book is not None and book.year != year:
        raise GlossaryError(f"the supplied claims are not for tax year {year}")
    if entry["figures"]:
        book = book.fresh() if book is not None else ClaimBook.load(year, root, source_dir, require_sources=require_sources)
    documents = dict(book.documents) if book is not None else {}
    if not documents:                      # a pack that allows no figures still names its documents
        pack = year_pack.load_pack(year, root)
        if pack.status != "missing":
            documents = json.loads(pack.file("source_lock").read_text(encoding="utf8"))["documents"]
    figures = []
    if book is not None and book.figures_allowed:
        for item in entry.get("figures", []):
            if not book.has(item["claim_id"]):
                continue
            claim = book.claim(item["claim_id"])
            applies = JURISDICTIONS.get(tuple(sorted(claim.get("jurisdictions", ()))), "")
            figures.append({"claim_id": item["claim_id"], "label": item["label"], "amount": _amount(claim),
                            "applies_to": applies, "source": _where(claim["source"], book.documents)})
    source = _where(entry["source"], documents)
    label = book.label if figures else ""
    lines = [f"{entry['term']} (tax year {year})", entry["plain"]]
    if figures:
        if "provisional" in label.lower():
            lines.append(f"({label}.)")
        for f in figures:
            applies = f", {f['applies_to']}" if f["applies_to"] else ""
            lines.append(f"- {f['label']}{applies}: {f['amount']} ({f['source']['title']}, page {f['source']['page']})")
    lines.append(f"Source: {source['title']}, page {source['page']}." + (f" {source['url']}" if source["url"] else ""))
    lines.append("This explains the term. Whether it applies to you depends on your documents.")
    return {"found": True, "id": entry["id"], "term": entry["term"], "year": year, "plain": entry["plain"],
            "source": source, "figures": figures, "label": label, "text": "\n".join(lines)}


# --------------------------------------------------------------------------- checks
def structure_problems(year: int, root=None, book: ClaimBook | None = None) -> list[str]:
    """Problems that need no source file: shape, duplicate names, unknown documents and claims, amounts in the text."""
    glossary = load_glossary(year, root)
    if glossary is None:
        return [f"no glossary for {year}"]
    book = book or ClaimBook.load(year, root)
    pack = year_pack.load_pack(year, root)
    documents = json.loads(pack.file("source_lock").read_text(encoding="utf8"))["documents"]
    problems, seen = [], {}
    for entry in glossary["entries"]:
        name = entry.get("id", "?")
        if set(entry) != ENTRY_KEYS:
            problems.append(f"{name}: keys must be {sorted(ENTRY_KEYS)}")
            continue
        for n in _names(entry):
            if seen.setdefault(_key(n), name) != name:
                problems.append(f"{name}: '{n}' is also a name of {seen[_key(n)]}")
        source = entry["source"]
        doc = documents.get(source.get("document_id"))
        if doc is None:
            problems.append(f"{name}: document {source.get('document_id')} is not in the source lock")
        elif not isinstance(source.get("pdf_page"), int) or not 1 <= source["pdf_page"] <= doc.get("pdf_pages", 0):
            problems.append(f"{name}: page {source.get('pdf_page')} is not a page of {source['document_id']}")
        if not isinstance(source.get("locator"), str) or len(source["locator"].strip()) < 12:
            problems.append(f"{name}: the quote must be at least 12 characters")
        if not entry["plain"].strip() or re.search(r"CHF|%|\d{3}", entry["plain"]):
            problems.append(f"{name}: the explanation must not carry an amount; use figures")
        for item in entry["figures"]:
            if set(item) != {"claim_id", "label"} or (book.figures_allowed and not book.has(item["claim_id"])):
                problems.append(f"{name}: figure {item.get('claim_id')} is not a claim of {year}")
    return problems


def _squash(text: str) -> str:
    """Text as compared: no soft hyphens, no line-break hyphens, no white space, one kind of apostrophe."""
    text = text.replace("­", "").replace("’", "'")
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", "", text).lower()


def _page_text(path: Path, page: int) -> str:
    try:
        result = subprocess.run(["pdftotext", "-enc", "UTF-8", "-f", str(page), "-l", str(page), "-raw", str(path), "-"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GlossaryError("pdftotext is required to check the glossary against the official documents") from exc
    if result.returncode:
        raise GlossaryError(f"page {page} of {path.name} cannot be read")
    return result.stdout.decode("utf8", errors="replace")


def source_problems(year: int, source_dir, root=None) -> list[str]:
    """Check every entry against the pinned official file: same bytes as the source lock, quote on the cited page."""
    glossary = load_glossary(year, root)
    if glossary is None:
        return [f"no glossary for {year}"]
    pack = year_pack.load_pack(year, root)
    documents = json.loads(pack.file("source_lock").read_text(encoding="utf8"))["documents"]
    problems, checked, pages = [], {}, {}
    for entry in glossary["entries"]:
        source = entry["source"]
        doc = documents.get(source["document_id"])
        if doc is None:
            problems.append(f"{entry['id']}: document {source['document_id']} is not in the source lock")
            continue
        path = Path(source_dir) / doc["cache_filename"]
        if path not in checked:
            checked[path] = path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == doc["sha256"]
        if not checked[path]:
            problems.append(f"{entry['id']}: {doc['cache_filename']} is missing or does not match the pinned hash")
            continue
        key = (path, source["pdf_page"])
        if key not in pages:
            pages[key] = _squash(_page_text(path, source["pdf_page"]))
        if _squash(source["locator"]) not in pages[key]:
            problems.append(f"{entry['id']}: quote not found on page {source['pdf_page']} of {source['document_id']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Explain a tax term from the year's official guide.")
    parser.add_argument("term", nargs="*")
    parser.add_argument("--year", type=int, default=None)
    parser.add_argument("--list", action="store_true", help="list the terms of the year's glossary")
    parser.add_argument("--verify", action="store_true", help="check every entry against the pinned official files")
    parser.add_argument("--source-dir", default=os.environ.get("TAX_SKILL_SOURCE_DIR"))
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    year = args.year or year_pack.latest_year()
    try:
        if args.verify:
            problems = structure_problems(year)
            if not args.source_dir:
                problems.append("no source folder: set TAX_SKILL_SOURCE_DIR or pass --source-dir")
            else:
                problems += source_problems(year, args.source_dir)
            print("\n".join(problems) if problems else f"glossary {year}: every entry found on its cited page")
            return 1 if problems else 0
        if args.list:
            glossary = load_glossary(year)
            print("\n".join(e["term"] for e in glossary["entries"]) if glossary else NO_GLOSSARY.format(year=year))
            return 0
        if not args.term:
            parser.error("give a term, --list or --verify")
        answer = explain(" ".join(args.term), year)
        print(answer["text"])
        return 0 if answer["found"] else 2
    except (GlossaryError, year_pack.YearPackError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
