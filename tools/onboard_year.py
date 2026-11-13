#!/usr/bin/env python3
"""Take on a new tax year: ``python -m tools.onboard_year --year N``.

Finds the official Canton Zürich guide (Wegleitung) and forms for year N on the
official zh.ch index page, pins their hashes into a new source lock, drafts a
*candidate* pack by copying the year N-1 claims as unverified candidates and
writes a change report against N-1.

* Official hosts only (see ``fetch_official_sources.ALLOWED_HOSTS``).
* If the guide for N is not published, only a ``missing`` marker is written
  (``rules/N/pack.json``); nothing else is created.
* No number is ever invented. Copied values stay flagged ``unverified_candidate``
  until an independent source review passes; the draft is never ``reviewed``.
* For tests, ``--index-file`` and ``--pdf-dir`` replace the network.
"""
from __future__ import annotations

import argparse
import copy
import datetime
import hashlib
import json
import re
import subprocess
import sys
import shutil
import tempfile
import unicodedata
from pathlib import Path
from urllib.error import URLError
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import build_opener

try:
    from .fetch_official_sources import OfficialRedirects, allowed
    from . import year_pack
except ImportError:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fetch_official_sources import OfficialRedirects, allowed
    import year_pack

INDEX_URL = ("https://www.zh.ch/de/steuern-finanzen/steuern/steuern-natuerliche-personen/"
             "steuererklaerung-natuerliche-personen.html")
MAX_PDF = 32 * 1024 * 1024
MAX_INDEX = 16 * 1024 * 1024


class OnboardError(RuntimeError):
    """Onboarding cannot continue; nothing is left half-written."""


# --- input -----------------------------------------------------------------

def _open(url: str, limit: int) -> bytes:
    if not allowed(url):
        raise OnboardError(f"not an official HTTPS host: {url}")
    try:
        with build_opener(OfficialRedirects()).open(url, timeout=60) as response:
            if not allowed(response.geturl()):
                raise OnboardError("redirect outside official hosts")
            data = response.read(limit + 1)
    except (URLError, OSError) as exc:
        raise OnboardError(f"cannot fetch {url}: {exc}") from exc
    if len(data) > limit:
        raise OnboardError(f"download too large: {url}")
    return data


def extract_pages(path: Path) -> list[str]:
    """Text of each PDF page via pdftotext (Poppler); tests replace this function."""
    try:
        out = subprocess.run(["pdftotext", "-enc", "UTF-8", "-raw", str(path), "-"], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf8", errors="replace",
                             timeout=120, check=True).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise OnboardError(f"pdftotext is required to read {path.name}") from exc
    pages = out.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return pages


# --- discovery ---------------------------------------------------------------

_UJ = re.compile(r"(?<![a-z])uj(?![a-z])")


def _number(url: str) -> str | None:
    match = re.match(r"(\d{3})", unquote(urlparse(url).path.rsplit("/", 1)[-1]))
    return match.group(1) if match else None


def discover(html: str, base_url: str, year: int) -> dict:
    """Official PDFs for ``year`` found on the index page: guide, forms, year-independent forms."""
    urls = []
    for href in re.findall(r'href="([^"]+?\.pdf)"', html, flags=re.IGNORECASE):
        url = urljoin(base_url, href)
        if allowed(url) and url not in urls:
            urls.append(url)
    guide, forms, independent, notes = None, {}, {}, []
    for url in urls:
        path = unquote(urlparse(url).path)
        name = path.rsplit("/", 1)[-1]
        if f"/natuerlichepersonen/{year}/est-wegleitungen/" in path and _number(url) == "305" \
                and "wegleitung" in name.lower() and not _UJ.search(name.lower()):
            guide = guide or url
        elif f"/natuerlichepersonen/{year}/est-formulare/" in path and _number(url):
            forms.setdefault(_number(url), url)
        elif "/natuerlichepersonen/jahrunabhaengig/est-formulare/" in path and _number(url):
            independent.setdefault(_number(url), url)
        elif f"/natuerlichepersonen/{year}/" in path and "-uj/" in path:
            notes.append(f"partial-year (UJ) document ignored: {name}")
    if guide is None and any("wegleitung" in n.lower() for n in notes):
        notes.append("only a partial-year (UJ) guide is published; that is not the full Wegleitung")
    return {"guide": guide, "forms": forms, "independent": independent, "notes": notes}


# --- helpers -----------------------------------------------------------------

def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def _write(path: Path, obj: dict) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")


def _bump(text: str, old: int, new: int) -> str:
    return text.replace(str(old), str(new)).replace(f"W{old % 100:02d}", f"W{new % 100:02d}")


def _fetch_pdf(url: str, name: str, pdf_dir: Path | None, cache: Path) -> tuple[bytes, Path] | None:
    """Bytes and local path of one PDF, from the local directory (tests) or an official download."""
    base = unquote(urlparse(url).path.rsplit("/", 1)[-1])
    if pdf_dir is not None:
        for candidate in (pdf_dir / base, pdf_dir / name):
            if candidate.is_file():
                return candidate.read_bytes(), candidate
        return None
    try:
        data = _open(url, MAX_PDF)
    except OnboardError:
        return None
    if not data.startswith(b"%PDF-"):
        return None
    cache.mkdir(parents=True, exist_ok=True)
    (cache / name).write_bytes(data)
    return data, cache / name


def _norm(text: str) -> str:
    """Comparable text: composed umlauts, no soft hyphens or line-break hyphens, one kind of apostrophe, one space."""
    text = unicodedata.normalize("NFC", text).replace(chr(0xAD), "").replace(chr(0x2019), "'")
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _pick_url(doc_id: str, doc: dict, found: dict, prev_year: int) -> tuple[str | None, str]:
    """The year-N counterpart of a year-N-1 document: (url, how). ``url`` is None when it cannot be found."""
    url0, number = doc["url"], _number(doc["url"])
    zh = urlparse(url0).hostname == "www.zh.ch"
    if number == "305" and doc_id.startswith("W"):
        return found["guide"], "matched"
    if zh and number in found["forms"] and f"/{prev_year}/" in url0:
        return found["forms"][number], "matched"
    if zh and number in found["independent"] and str(prev_year) in unquote(url0):
        return found["independent"][number], "matched"
    if str(prev_year) in unquote(urlparse(url0).path) or f"/{prev_year}/" in url0:
        return None, "unavailable"          # annual document not discoverable for the new year
    return url0, "carried"                  # year-independent source: same URL, hash re-pinned


_FIGURE = re.compile(r"chf\s*\d|\d\s*%|\d{1,3}(?:'\d{3})+")


def _value_forms(value) -> set[str]:
    """The ways a claim's value is likely to be printed: as stored and with apostrophe thousands."""
    forms = {_norm(str(value))}
    try:
        number = float(str(value))
    except ValueError:
        return forms
    if number == int(number):
        forms.add(f"{int(number):,}".replace(",", "'"))
        forms.add(str(int(number)))
    return forms


def new_claim_candidates(pages: dict[str, list[str]], known_claims: list[dict]) -> list[dict]:
    """Sentences with an amount or a percentage that no existing claim explains: candidates for NEW claims.

    ``pages`` maps a document id to its normalised page texts. The text of every cited phrase and every known value is
    removed first; what is left and still carries a figure is listed for the reviewer. A heuristic, never a claim.
    """
    needles = sorted({_norm(c["locator"]) for c in known_claims if c.get("locator")}, key=len, reverse=True)
    known = set()
    for c in known_claims:
        known |= {f for f in _value_forms(c.get("value", "")) if len(f) > 1}
    out = []
    for doc_id, doc_pages in pages.items():
        for number, text in enumerate(doc_pages, 1):
            for needle in needles:
                text = text.replace(needle, " | ")
            for fragment in re.split(r"(?<=[.;:!?])\s+|\|", text):
                shown = fragment.strip()
                for form in sorted(known, key=len, reverse=True):
                    fragment = re.sub(rf"(?<![\w']){re.escape(form)}(?![\w'])", " ", fragment)
                if len(shown) > 8 and _FIGURE.search(fragment):
                    out.append({"document_id": doc_id, "pdf_page": number, "text": shown[:240]})
    return out[:300]


def _compare_claim_files(prev_year, year, prev_dir, manifest0, found, id_map, docs, texts, pdf_dir, cache):
    """Locator check for the claims and tables of every additional claim file (not only the main file)."""
    rows, states, extra_pages, sources = [], {}, {}, []
    if prev_dir is None:
        return rows, states, extra_pages, sources
    for entry in manifest0.get("claim_files", []):
        data = _read(prev_dir / entry["file"])
        own = {}
        for doc_id, doc in data.get("documents", {}).items():
            url, _how = _pick_url(doc_id, doc, found, prev_year)
            got = _fetch_pdf(url, _bump(doc["cache_filename"], prev_year, year), pdf_dir, cache) if url else None
            if got is None:
                own[doc_id] = None
                continue
            pages = [_norm(page) for page in extract_pages(got[1])]
            own[doc_id] = (hashlib.sha256(got[0]).hexdigest() == doc["sha256"], pages)
            extra_pages[f"{entry['id']}:{doc_id}"] = pages
        for kind in ("claims", "tables"):
            for key, item in data.get(kind, {}).items():
                src = item.get("source", {})
                doc_id = src.get("document_id")
                needle = _norm(src.get("locator", ""))
                if doc_id in id_map:
                    new_id = id_map[doc_id]
                    same = new_id in docs and docs[new_id]["sha256"] == src.get("sha256")
                    pages = texts.get(new_id)
                elif own.get(doc_id):
                    same, pages = own[doc_id]
                else:
                    same, pages = False, None
                if pages is None:
                    state = "source_unavailable"
                elif not needle:
                    state = "no_locator"
                elif any(needle in page for page in pages):
                    state = "found"
                else:
                    state = "unchanged_document" if same else "not_found"
                states[(entry["id"], kind, key)] = state
                rows.append({"id": f"{entry['id']}:{key}", "file": entry["file"], "kind": kind[:-1], "value": item.get("value"),
                             "locator_check": state, "source_document_unchanged": bool(same) and pages is not None})
                sources.append({"locator": src.get("locator"), "value": item.get("value", "")})
    return rows, states, extra_pages, sources


# --- main logic ----------------------------------------------------------------

def onboard(year: int, *, index_html: str, index_url: str = INDEX_URL, rules_root=None,
            pdf_dir: Path | None = None, source_dir: Path | None = None, today: str | None = None) -> dict:
    """Run onboarding for ``year``; returns a summary dict (status ``missing`` or ``candidate``)."""
    root = Path(rules_root) if rules_root is not None else year_pack.RULES_ROOT
    prev_year = year - 1
    out_dir = year_pack.pack_dir(year, root)
    if (out_dir / "pack.json").is_file() and year_pack.pack_status(year, root) != "missing":
        raise OnboardError(f"a pack for {year} already exists; refusing to overwrite it")
    found = discover(index_html, index_url, year)
    today = today or datetime.date.today().isoformat()
    if found["guide"] is None:
        out_dir.mkdir(parents=True, exist_ok=True)
        _write(out_dir / "pack.json", {"schema_version": 1, "year": year, "status": "missing", "checked_at": today,
            "message": f"The official Canton Zürich Wegleitung for {year} is not published on the official index yet. "
                       "No figures are produced; collect documents and confirm master data only, then return and run "
                       f"`python -m tools.onboard_year --year {year}` again.",
            "index_url": index_url, "notes": found["notes"]})
        return {"year": year, "status": "missing", "created": ["pack.json"], "notes": found["notes"]}
    prev = year_pack.load_pack(prev_year, root)
    if prev.status == "missing":
        raise OnboardError(f"no pack for {prev_year} to compare against")
    rules0, fields0, lock0 = (_read(prev.file(k)) for k in ("rules", "field_map", "source_lock"))
    manifest0 = prev.manifest
    with tempfile.TemporaryDirectory() as tmp:
        cache = source_dir if source_dir is not None else Path(tmp)
        return _draft(year, prev_year, found, rules0, fields0, lock0, manifest0, out_dir, pdf_dir, cache, today,
                      prev.directory)


def _draft(year, prev_year, found, rules0, fields0, lock0, manifest0, out_dir, pdf_dir, cache, today,
           prev_dir=None) -> dict:
    # 1. match each N-1 document to a year N counterpart and pin its hash
    docs, report_docs, texts, id_map = {}, [], {}, {}
    for doc_id, doc in lock0["documents"].items():
        new_id = _bump(doc_id, prev_year, year) if re.fullmatch(r"W\d\d", doc_id) else doc_id
        id_map[doc_id] = new_id
        url, how = _pick_url(doc_id, doc, found, prev_year)
        name = _bump(doc["cache_filename"], prev_year, year)
        got = _fetch_pdf(url, name, pdf_dir, cache) if url is not None else None
        if got is None:
            report_docs.append({"id": doc_id, "status": "removed", "reason": "not found for the new year on official sources",
                                "old_sha256": doc["sha256"]})
            continue
        data, path = got
        pages = extract_pages(path)
        sha = hashlib.sha256(data).hexdigest()
        texts[new_id] = [_norm(p) for p in pages]
        basis = f"{year}_title" if pages and str(year) in pages[0] else "unverified_year_basis"
        docs[new_id] = {"tax_year": year, "title": _bump(doc["title"], prev_year, year), "url": url, "sha256": sha,
            "size_bytes": len(data), "pdf_pages": len(pages), "printed_page_numbering": "unverified",
            "cache_filename": name, "tax_year_basis": basis}
        report_docs.append({"id": new_id, "status": how, "unchanged_bytes": sha == doc["sha256"],
                            "old_sha256": doc["sha256"], "new_sha256": sha, "url": url})
    known = {_number(d["url"]) for d in lock0["documents"].values()}
    new_docs = [{"number": n, "url": u} for n, u in sorted(found["forms"].items()) if n not in known]

    # 2. draft rules and field map as unverified candidates; values are copied, never computed
    def carry_source(src: dict) -> dict:
        d = docs.get(id_map[src["document_id"]])
        out = {"document_id": id_map[src["document_id"]], "url": d["url"] if d else None,
               "sha256": d["sha256"] if d else None, "tax_year": year, "pdf_page": src["pdf_page"], "printed_page": None}
        if "locator" in src:
            out["locator"] = src["locator"]
        return out

    def locator_check(src: dict) -> str:
        new_id = id_map[src["document_id"]]
        if new_id not in docs:
            return "source_unavailable"
        needle = _norm(src.get("locator", ""))
        if not needle:
            return "no_locator"
        if any(needle in page for page in texts[new_id]):
            return "found"
        if docs[new_id]["sha256"] == src["sha256"]:
            return "unchanged_document"      # identical bytes: nothing can have changed or moved
        return "not_found"

    rules = copy.deepcopy(rules0)
    rules["tax_year"], rules["candidate_only"] = year, True
    claim_rows = []
    for cid, claim in rules["claims"].items():
        state = locator_check(claim["source"])
        new_id = id_map[claim["source"]["document_id"]]
        same_doc = new_id in docs and docs[new_id]["sha256"] == claim["source"]["sha256"]
        claim["tax_year"] = year
        claim["source"] = carry_source(claim["source"])
        claim.update(status="unverified_candidate", carried_from_tax_year=prev_year, locator_check=state)
        claim_rows.append({"id": cid, "value": claim["value"], "tier": claim.get("source_tier"),
                           "locator_check": state, "source_document_unchanged": same_doc})
    def_rows = []
    for rid, rule in rules["definitions"].items():
        available = id_map[rule["source"]["document_id"]] in docs
        rule["tax_year"] = year
        rule["source"] = carry_source(rule["source"])
        rule["status"] = "unverified_candidate"
        def_rows.append({"id": rid, "source_available": available})
    fields = copy.deepcopy(fields0)
    fields["tax_year"], fields["candidate_only"] = year, True
    fields["description"] = (f"{year} paper forms copied from {prev_year} as unverified candidates; "
                             f"every field needs checking against the {year} forms.")
    for field in fields["fields"].values():
        field["tax_year"] = year
        field["source"] = carry_source(field["source"])
        field["status"] = "unverified_candidate"
    lock = {"schema_version": 1, "tax_year": year, "candidate_only": True, "documents": docs}
    tiers = {id_map.get(k, k): v for k, v in manifest0.get("document_tiers", {}).items() if id_map.get(k, k) in docs}
    pack = {"schema_version": 1, "year": year, "status": "candidate",
            "status_reason": f"Drafted {today} by tools/onboard_year.py: every claim is copied from {prev_year} and unverified. "
                             "An independent source review against the official documents is required before figures can be relied on.",
            "files": {"rules": f"zh-{year}.json", "field_map": "field-map-zh.json", "source_lock": f"source-lock-{year}.json",
                      "review_receipt": f"source-review-{year}.json"},
            "source_tiers": manifest0.get("source_tiers", year_pack.SOURCE_TIERS), "document_tiers": tiers}
    out_dir.mkdir(parents=True, exist_ok=True)
    file_rows, file_states, extra_pages, file_sources = _compare_claim_files(
        prev_year, year, prev_dir, manifest0, found, id_map, docs, texts, pdf_dir, cache)
    extras = _carry_extras(year, prev_year, prev_dir, manifest0, out_dir, file_states)
    if extras["claim_files"]:
        pack["claim_files"] = extras["claim_files"]
    pack["document_catalogue"] = year_pack.catalogue_reference(year=year)
    shutil.copyfile(year_pack.ROOT / year_pack.CATALOGUE_PATH, out_dir / f"document-catalogue-{year}.json")
    known = [{"locator": c["source"].get("locator"), "value": c["value"]} for c in rules["claims"].values()] + file_sources
    fresh = new_claim_candidates({**texts, **extra_pages}, known)
    counts = {"claims_total": len(claim_rows), "claim_file_items_total": len(file_rows),
              "claim_file_items_locator_found": sum(r["locator_check"] == "found" for r in file_rows),
              "claim_file_items_changed_or_moved": sum(r["locator_check"] in {"not_found", "no_locator"} for r in file_rows),
              "claim_file_items_removed_source_unavailable": sum(r["locator_check"] == "source_unavailable" for r in file_rows),
              "new_claim_candidates": len(fresh),
              "claims_locator_found": sum(r["locator_check"] == "found" for r in claim_rows),
              "claims_changed_or_moved": sum(r["locator_check"] in {"not_found", "no_locator"} for r in claim_rows),
              "claims_unchanged_document": sum(r["locator_check"] == "unchanged_document" for r in claim_rows),
              "claims_removed_source_unavailable": sum(r["locator_check"] == "source_unavailable" for r in claim_rows),
              "claims_unverified": len(claim_rows)}
    report = {"year": year, "compared_with": prev_year, "generated": today, "documents": report_docs,
              "new_documents_without_claims": new_docs, "counts": counts, "claims": claim_rows,
              "claim_file_items": file_rows, "new_claim_candidates": fresh,
              "definitions": def_rows, "notes": found["notes"] + extras["notes"],
              "carried_files": extras["carried"],
              "limits": "Values are copied from the previous year and were not checked against the new guide. "
                        "'Found' only means the cited German phrase still occurs in the new document; "
                        "new claims are never created by this tool; sentences with a figure that no claim explains are listed "
                        "as candidates for new claims."}
    out_dir.mkdir(parents=True, exist_ok=True)
    _write(out_dir / f"zh-{year}.json", rules)
    _write(out_dir / "field-map-zh.json", fields)
    _write(out_dir / f"source-lock-{year}.json", lock)
    _write(out_dir / f"change-report-vs-{prev_year}.json", report)
    (out_dir / f"change-report-vs-{prev_year}.md").write_text(render_report(report), encoding="utf8", newline="\n")
    _write(out_dir / "pack.json", pack)
    return {"year": year, "status": "candidate", "counts": counts, "documents": report_docs, "new_documents": new_docs}


_FLAGS = ("verified", "label_verified", "title_verified", "mode_verified")


def _unverify(node) -> None:
    """Set every verification flag below ``node`` to False (a carried screen map was not seen on the new form)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _FLAGS:
                node[key] = False
            else:
                _unverify(value)
    elif isinstance(node, list):
        for item in node:
            _unverify(item)


def _carry_extras(year: int, prev_year: int, prev_dir, manifest0: dict, out_dir: Path, states=None) -> dict:
    """Carry the additional claim files and the screen map into the draft, as candidate and unverified."""
    out = {"claim_files": [], "carried": [], "notes": []}
    if prev_dir is None:
        return out
    for entry in manifest0.get("claim_files", []):
        data = _read(prev_dir / entry["file"])
        name = entry["file"].replace(str(prev_year), str(year))
        data["tax_year"], data["candidate_only"] = year, True
        data["note"] = (f"Carried from tax year {prev_year} on {year} onboarding: every claim and table is an unverified "
                        f"candidate and needs an independent source review. {data.get('note', '')}").strip()
        for kind in ("claims", "tables"):
            for key, item in data.get(kind, {}).items():
                item["tax_year"] = year
                item["status"], item["carried_from_tax_year"] = "unverified_candidate", prev_year
                if states and (entry["id"], kind, key) in states:
                    item["locator_check"] = states[(entry["id"], kind, key)]
        for doc in data.get("documents", {}).values():
            doc["carried_from_tax_year"] = prev_year
        _write(out_dir / name, data)
        out["claim_files"].append({"id": entry["id"], "file": name, "status": "candidate", "review_receipt": None})
        out["carried"].append(name)
    for name in ("online-form-sources.json", "screen-map.json"):
        source = prev_dir / name
        if not source.is_file():
            continue
        data = _read(source)
        data["tax_year"] = year
        if name == "screen-map.json":
            data["candidate_only"] = True
            data["sources_file"] = f"rules/{year}/online-form-sources.json"
            data["field_map_file"] = f"rules/{year}/field-map-zh.json"
            data["description"] = (f"Carried from tax year {prev_year}: every screen and field is unverified until seen "
                                   f"on the live {year} return. {data.get('description', '')}").strip()
            _unverify(data)
        else:
            data["carried_from_tax_year"] = prev_year
        _write(out_dir / name, data)
        out["carried"].append(name)
    if "screen-map.json" in out["carried"]:
        out["notes"].append("the screen map was carried over with every field marked unverified")
    return out


def render_report(r: dict) -> str:
    c, y, p = r["counts"], r["year"], r["compared_with"]
    lines = [f"# Change report {y} against {p}", "", f"Generated {r['generated']}. {r['limits']}", "", "## Documents", ""]
    for d in r["documents"]:
        if d["status"] == "removed":
            lines.append(f"- REMOVED {d['id']}: {d['reason']}")
        else:
            lines.append(f"- {d['id']} ({d['status']}): " + (f"bytes identical to {p}" if d["unchanged_bytes"] else "CHANGED"))
    for d in r["new_documents_without_claims"]:
        lines.append(f"- NEW document {d['number']}: {d['url']} (no {p} counterpart; claims must be extracted by review)")
    lines += ["", "## Claims", "",
              f"- total copied as unverified candidates: {c['claims_total']}",
              f"- cited phrase found in the new document (value still to verify): {c['claims_locator_found']}",
              f"- changed or moved (cited phrase not found): {c['claims_changed_or_moved']}",
              f"- document is byte-identical, so nothing changed (cited phrase is not a verbatim quote): {c.get('claims_unchanged_document', 0)}",
              f"- removed (source document not available): {c['claims_removed_source_unavailable']}",
              f"- new claims: none created; {c.get('new_claim_candidates', 0)} candidate sentence(s) with a figure no claim explains, and new documents, need review", ""]
    files = r.get("claim_file_items", [])
    if files:
        lines += [f"- claims and tables in the additional claim files: {c.get('claim_file_items_total', len(files))} "
                  f"(phrase found: {c.get('claim_file_items_locator_found', 0)}; changed or moved: "
                  f"{c.get('claim_file_items_changed_or_moved', 0)}; removed: {c.get('claim_file_items_removed_source_unavailable', 0)})", ""]
    for label, keys in (("Changed or moved", {"not_found", "no_locator"}), ("Removed", {"source_unavailable"})):
        rows = [x["id"] for x in r["claims"] + files if x["locator_check"] in keys]
        if rows:
            lines += [f"### {label}", ""] + [f"- {i}" for i in rows] + [""]
    fresh = r.get("new_claim_candidates", [])
    if fresh:
        lines += ["### New figures that no claim explains (candidates for new claims; a heuristic list)", ""]
        lines += [f"- {x['document_id']} page {x['pdf_page']}: {x['text']}" for x in fresh[:60]]
        if len(fresh) > 60:
            lines.append(f"- ... and {len(fresh) - 60} more in the JSON report")
        lines.append("")
    if r.get("carried_files"):
        lines += ["## Carried over as candidate and unverified", ""] + [f"- {n}" for n in r["carried_files"]] + [""]
    lines += [f"Note: {n}" for n in r["notes"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Draft a candidate year pack from official sources; never invents numbers.")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--rules-root", default=None, help="Pack root (default: rules/)")
    parser.add_argument("--index-url", default=INDEX_URL)
    parser.add_argument("--index-file", default=None, help="Local copy of the index page (offline/tests)")
    parser.add_argument("--pdf-dir", default=None, help="Local directory of PDFs instead of downloading (offline/tests)")
    parser.add_argument("--source-dir", default=None, help="Where downloaded PDFs are cached (default: temporary)")
    args = parser.parse_args(argv)
    try:
        if args.index_file:
            html = Path(args.index_file).read_text(encoding="utf8")
        else:
            html = _open(args.index_url, MAX_INDEX).decode("utf8", errors="replace")
        result = onboard(args.year, index_html=html, index_url=args.index_url, rules_root=args.rules_root,
                         pdf_dir=Path(args.pdf_dir) if args.pdf_dir else None,
                         source_dir=Path(args.source_dir) if args.source_dir else None)
    except (OnboardError, year_pack.YearPackError, OSError, KeyError, ValueError) as exc:
        print(f"Onboarding blocked: {exc}", file=sys.stderr)
        return 2
    if result["status"] == "missing":
        print(f"Tax year {args.year}: the official guide is not published yet. Created only the 'missing' marker.")
    else:
        print(f"Tax year {args.year}: candidate pack drafted; all claims unverified. {result['counts']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
