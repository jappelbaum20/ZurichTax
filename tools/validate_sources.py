"""Fail-closed validation for a candidate Zürich source bundle (one tax year).

The JSON rule files and review record are editable. Hashes verify
that files match the reviewed snapshot, not that a source proves a tax rule or
that a reviewer is independent. No network requests are made here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from types import MappingProxyType
from typing import Mapping


class SourceValidationError(ValueError):
    """A candidate or its evidence is incomplete, inconsistent, or unreviewed."""


JURISDICTIONS = frozenset({"ZH", "DBST"})
REQUIRED_CLAIMS = frozenset({
    "professional.other.rate", "professional.other.minimum", "professional.other.maximum",
    "property.maintenance.flat_rate", "nov.gross_income.threshold",
    "fx.USD.annual_average", "fx.USD.year_end", "fx.EUR.annual_average",
    "fx.EUR.year_end", "fx.JPY.annual_average", "fx.JPY.year_end",
})
REQUIRED_FIELDS = frozenset({
    "income.employment.person1", "income.employment.person2", "deduction.professional.person1",
    "deduction.professional.person2", "deduction.debt_interest", "deduction.pillar3a.person1",
    "deduction.pillar3a.person2", "deduction.insurance", "deduction.two_earner",
    "income.net", "income.taxable.total", "wealth.securities", "wealth.debts",
})


def _year_bases(year: int) -> tuple[frozenset, frozenset]:
    """Return (bases shown on PDF page one, other recognised bases) for a tax year."""
    guide = f"W{year % 100}"
    on_page_one = frozenset({
        f"{year}_title", f"{year}_footer", f"{year}_applicability_on_pdf_pages_1_and_3",
    })
    other = frozenset({
        f"linked_from_{year}_official_index_and_{guide}_page_16",
        f"linked_from_{year}_official_index_and_{guide}_pages_17_19",
        "official_instruction_effective_2013_through_2026",
        "instruction_effective_2024",
    })
    return on_page_one, other


def _declared_year(obj: object) -> int:
    """The tax year a rules file declares for itself."""
    value = obj.get("tax_year") if isinstance(obj, dict) else None
    if type(value) is not int or not 2000 <= value <= 2100:
        raise SourceValidationError("Missing or invalid tax_year in the rules file")
    return value

_SHA = re.compile(r"^[0-9a-f]{64}$")


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise SourceValidationError(f"Cannot read required file {path}: {exc.strerror or exc}") from exc


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise SourceValidationError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_json(path: Path) -> tuple[dict, bytes]:
    raw = _read_bytes(path)
    try:
        obj = json.loads(raw, object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SourceValidationError(f"Not valid JSON: {path}") from exc
    if not isinstance(obj, dict):
        raise SourceValidationError(f"Expected an object in {path}")
    return obj, raw


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _nonempty(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SourceValidationError(f"Missing or invalid {label}")
    return value


def _positive_int(value: object, label: str) -> int:
    if type(value) is not int or value < 1:
        raise SourceValidationError(f"Missing or invalid {label}")
    return value


def _year(value: object, label: str, year: int) -> None:
    if type(value) is not int or value != year:
        raise SourceValidationError(f"Wrong or missing tax year in {label}")


def _jurisdictions(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise SourceValidationError(f"Missing or invalid jurisdictions for {label}")
    if any(not isinstance(x, str) or x not in JURISDICTIONS for x in value):
        raise SourceValidationError(f"Unsupported jurisdiction for {label}")
    if len(set(value)) != len(value):
        raise SourceValidationError(f"Duplicate jurisdiction for {label}")
    return tuple(value)


def _decimal(value: object, label: str) -> Decimal:
    if not isinstance(value, str):
        raise SourceValidationError(f"{label} must be a decimal string")
    try:
        out = Decimal(value)
    except InvalidOperation as exc:
        raise SourceValidationError(f"Invalid decimal for {label}") from exc
    if not out.is_finite():
        raise SourceValidationError(f"Non-finite decimal for {label}")
    return out


def _source(source: object, documents: dict, label: str, *, locator: bool, year: int) -> dict:
    if not isinstance(source, dict):
        raise SourceValidationError(f"Missing source for {label}")
    doc_id = _nonempty(source.get("document_id"), f"{label} document ID")
    if doc_id not in documents:
        raise SourceValidationError(f"Unknown document {doc_id} for {label}")
    doc = documents[doc_id]
    _year(source.get("tax_year"), f"{label} source", year)
    if source.get("url") != doc["url"] or source.get("sha256") != doc["sha256"]:
        raise SourceValidationError(f"Source identity mismatch for {label}")
    page = _positive_int(source.get("pdf_page"), f"{label} PDF page")
    if page > doc["pdf_pages"]:
        raise SourceValidationError(f"PDF page outside source for {label}")
    printed = source.get("printed_page")
    if printed is not None:
        _positive_int(printed, f"{label} printed page")
    if "printed_page" not in source:
        raise SourceValidationError(f"Missing printed-page distinction for {label}")
    if doc["printed_page_numbering"] == "same_as_pdf" and printed != page:
        raise SourceValidationError(f"Printed/PDF page mismatch for {label}")
    if doc["printed_page_numbering"] == "unverified" and printed is not None:
        raise SourceValidationError(f"Unverified printed page for {label}")
    if locator:
        _nonempty(source.get("locator"), f"{label} German locator")
    return source


def _candidate(rules_path: Path, fieldmap_path: Path) -> tuple[dict, dict, dict, dict, int]:
    rules, rules_bytes = _read_json(rules_path)
    year = _declared_year(rules)
    lock_path = rules_path.parent / f"source-lock-{year}.json"
    bases_on_page_one, bases_other = _year_bases(year)
    fields, field_bytes = _read_json(fieldmap_path)
    lock, lock_bytes = _read_json(lock_path)
    for name, obj in (("rules", rules), ("field map", fields), ("source lock", lock)):
        if type(obj.get("schema_version")) is not int or obj["schema_version"] != 1:
            raise SourceValidationError(f"Unsupported schema version in {name}")
        _year(obj.get("tax_year"), name, year)
    docs = lock.get("documents")
    if not isinstance(docs, dict) or not docs:
        raise SourceValidationError("Source lock has no documents")
    filenames = set()
    for doc_id, doc in docs.items():
        _nonempty(doc_id, "document ID")
        if not isinstance(doc, dict):
            raise SourceValidationError(f"Invalid document {doc_id}")
        _year(doc.get("tax_year"), f"document {doc_id}", year)
        _nonempty(doc.get("title"), f"document {doc_id} title")
        url = _nonempty(doc.get("url"), f"document {doc_id} URL")
        if not (url.startswith("https://www.zh.ch/") or url.startswith("https://www.ictax.admin.ch/") or url.startswith("https://steuerbuch.so.ch/")):
            raise SourceValidationError(f"Unsupported official source host for {doc_id}")
        if not isinstance(doc.get("sha256"), str) or not _SHA.fullmatch(doc["sha256"]):
            raise SourceValidationError(f"Missing or invalid source hash for {doc_id}")
        _positive_int(doc.get("size_bytes"), f"document {doc_id} size")
        _positive_int(doc.get("pdf_pages"), f"document {doc_id} page count")
        if doc.get("printed_page_numbering") not in {"same_as_pdf", "unverified"}:
            raise SourceValidationError(f"Unknown printed-page convention for {doc_id}")
        name = _nonempty(doc.get("cache_filename"), f"document {doc_id} filename")
        if Path(name).name != name or name in filenames:
            raise SourceValidationError(f"Invalid or duplicate source filename {name}")
        filenames.add(name)
        if doc.get("tax_year_basis") not in bases_on_page_one | bases_other:
            raise SourceValidationError(f"Unrecognized year evidence for {doc_id}")
    _jurisdictions(rules.get("jurisdictions"), "rules")
    claims = rules.get("claims")
    if not isinstance(claims, dict) or not REQUIRED_CLAIMS.issubset(claims):
        raise SourceValidationError("Missing required rule claims")
    for claim_id, claim in claims.items():
        _nonempty(claim_id, "claim ID")
        if not isinstance(claim, dict):
            raise SourceValidationError(f"Invalid claim {claim_id}")
        _year(claim.get("tax_year"), claim_id, year)
        _jurisdictions(claim.get("jurisdictions"), claim_id)
        if type(claim.get("source_tier")) is not int or claim["source_tier"] not in (1, 2, 3):
            raise SourceValidationError(f"Missing or invalid source tier for {claim_id}")
        _decimal(claim.get("value"), claim_id)
        _nonempty(claim.get("unit"), f"{claim_id} unit")
        _source(claim.get("source"), docs, claim_id, locator=True, year=year)
        if claim_id.startswith("fx."):
            pieces = claim_id.split(".")
            if len(pieces) != 3 or claim.get("currency") != pieces[1] or claim.get("basis") != pieces[2]:
                raise SourceValidationError(f"FX identity/basis mismatch for {claim_id}")
            if pieces[2] not in {"annual_average", "year_end"}:
                raise SourceValidationError(f"Unsupported FX basis for {claim_id}")
            units = _decimal(claim.get("per_units"), f"{claim_id} foreign units")
            if units not in {Decimal(1), Decimal(100)} or claim.get("unit") != f"CHF_per_{int(units)}_{pieces[1]}":
                raise SourceValidationError(f"FX quote-unit mismatch for {claim_id}")
            if _decimal(claim["value"], claim_id) <= 0:
                raise SourceValidationError(f"Nonpositive FX rate for {claim_id}")
    definitions = rules.get("definitions")
    if not isinstance(definitions, dict) or not definitions:
        raise SourceValidationError("Missing rule definitions")
    for rule_id, rule in definitions.items():
        if not isinstance(rule, dict):
            raise SourceValidationError(f"Invalid definition {rule_id}")
        _year(rule.get("tax_year"), rule_id, year)
        _source(rule.get("source"), docs, rule_id, locator=False, year=year)
        refs = rule.get("claim_ids")
        if not isinstance(refs, list) or any(not isinstance(x, str) or x not in claims for x in refs):
            raise SourceValidationError(f"Invalid claim references for {rule_id}")
        if not isinstance(rule.get("conditions"), list) or not rule["conditions"] or any(not isinstance(x, str) or not x.strip() for x in rule["conditions"]):
            raise SourceValidationError(f"Missing applicability conditions for {rule_id}")
        if not isinstance(rule.get("blocked_without"), list) or not rule["blocked_without"] or any(not isinstance(x, str) or not x.strip() for x in rule["blocked_without"]):
            raise SourceValidationError(f"Missing unsupported-context guards for {rule_id}")
    field_items = fields.get("fields")
    if not isinstance(field_items, dict) or not REQUIRED_FIELDS.issubset(field_items):
        raise SourceValidationError("Missing required paper form fields")
    for field_id, field in field_items.items():
        if not isinstance(field, dict):
            raise SourceValidationError(f"Invalid field {field_id}")
        _year(field.get("tax_year"), field_id, year)
        _jurisdictions(field.get("jurisdictions"), field_id)
        for key in ("paper_id", "form", "person", "german_label", "section"):
            _nonempty(field.get(key), f"{field_id} {key}")
        if not field["paper_id"].isdigit() or field.get("digital_ui_verified") is not False:
            raise SourceValidationError(f"Invalid paper field or unverified digital claim: {field_id}")
        _source(field.get("source"), docs, field_id, locator=False, year=year)
    snapshots = {
        f"rules/{year}/zh-{year}.json": _sha(rules_bytes),
        f"rules/{year}/field-map-zh.json": _sha(field_bytes),
        f"rules/{year}/source-lock-{year}.json": _sha(lock_bytes),
    }
    return rules, fields, lock, snapshots, year


def _run(command: list[str], label: str) -> str:
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SourceValidationError(f"Cannot inspect {label}; pdfinfo and pdftotext are required") from exc
    if result.returncode:
        raise SourceValidationError(f"Cannot inspect {label} with PDF tools")
    return result.stdout


def _page_count(path: Path, label: str) -> int | None:
    """PDF page count from pdfinfo; where only pdftotext exists (some Windows installs), count its page breaks."""
    if shutil.which("pdfinfo"):
        match = re.search(r"^Pages:\s*(\d+)\s*$", _run(["pdfinfo", str(path)], label), re.MULTILINE)
        return int(match.group(1)) if match else None
    return _run(["pdftotext", "-layout", str(path), "-"], label).count("") or None


def _check_sources(documents: dict, source_dir: Path, year: int) -> None:
    bases_on_page_one, bases_other = _year_bases(year)
    for doc_id, doc in documents.items():
        path = source_dir / doc["cache_filename"]
        data = _read_bytes(path)
        if len(data) != doc["size_bytes"] or _sha(data) != doc["sha256"]:
            raise SourceValidationError(f"Actual source bytes do not match pin: {doc_id}")
        if not data.startswith(b"%PDF-"):
            raise SourceValidationError(f"Source is not a PDF: {doc_id}")
        if _page_count(path, doc_id) != doc["pdf_pages"]:
            raise SourceValidationError(f"Source PDF page count mismatch: {doc_id}")
        if doc["tax_year_basis"] in bases_on_page_one:
            first_page = _run(["pdftotext", "-f", "1", "-l", "1", "-raw", str(path), "-"], doc_id)
            if str(year) not in first_page:
                raise SourceValidationError(f"Source year not supported on first PDF page: {doc_id}")
    # Undated or older forms require this locked year-specific guide as the
    # documented applicability anchor; checking it is not semantic review.
    if any(d["tax_year_basis"] in bases_other for d in documents.values()) and f"W{year % 100}" not in documents:
        raise SourceValidationError("Year-specific guide missing for non-year-specific sources")


def _check_receipt(receipt_path: Path | None, snapshots: dict, documents: dict, year: int | None = None) -> str:
    if receipt_path is None:
        raise SourceValidationError("Independent source-review receipt is required for accepted output")
    receipt, raw = _read_json(receipt_path)
    if receipt.get("schema_version") != 1:
        raise SourceValidationError("Unsupported source-review receipt version")
    if year is None:
        year = _declared_year(receipt)
    _year(receipt.get("tax_year"), "review receipt", year)
    if receipt.get("verdict") != "pass":
        raise SourceValidationError("Source-review receipt does not record a pass")
    for key in ("reviewer", "reviewed_at", "review_evidence"):
        _nonempty(receipt.get(key), f"review receipt {key}")
    if receipt.get("reviewed_files") != snapshots:
        raise SourceValidationError("Review receipt does not cover the current rule and field files")
    expected_docs = {key: doc["sha256"] for key, doc in documents.items()}
    if receipt.get("reviewed_documents") != expected_docs:
        raise SourceValidationError("Review receipt does not cover the exact source documents")
    return _sha(raw)


def inspect_rule_bundle(rules_path, fieldmap_path, source_dir=None) -> dict:
    """Inspect candidate structure only; the result cannot authorize a tax output.

    If source_dir is supplied, this also checks pinned local bytes and PDF
    metadata. This is still not a semantic source review and performs no network.
    """
    rules, fields, lock, snapshots, year = _candidate(Path(rules_path), Path(fieldmap_path))
    if source_dir is not None:
        _check_sources(lock["documents"], Path(source_dir), year)
    return {"tax_year": year, "status": "candidate_not_authorized",
            "claim_count": len(rules["claims"]), "field_count": len(fields["fields"]),
            "document_count": len(lock["documents"]), "local_sources_checked": source_dir is not None,
            "reviewed_files": snapshots,
            "reviewed_documents": {key: doc["sha256"] for key, doc in lock["documents"].items()}}


@dataclass(frozen=True)
class Claim:
    identifier: str
    value: Decimal
    unit: str
    jurisdictions: tuple[str, ...]
    source: Mapping[str, object]
    tax_year: int
    basis: str | None = None
    currency: str | None = None
    per_units: Decimal | None = None


@dataclass(frozen=True)
class PaperField:
    identifier: str
    paper_id: str
    form: str
    person: str
    jurisdictions: tuple[str, ...]
    german_label: str
    section: str
    source: Mapping[str, object]
    tax_year: int
    digital_ui_verified: bool


_ISSUED = object()


@dataclass(frozen=True, init=False)
class RuleBundle:
    """Read-only reviewed snapshot; the record is a workflow gate, not a signature."""
    tax_year: int
    _rules_path: Path
    _fieldmap_path: Path
    _source_dir: Path
    _receipt_path: Path
    _snapshot: tuple
    _claims: Mapping[str, Claim]
    _fields: Mapping[str, PaperField]

    def __init__(self, *, _token, **values):
        if _token is not _ISSUED:
            raise SourceValidationError("RuleBundle must be returned by validate_rule_bundle")
        for key, value in values.items():
            object.__setattr__(self, key, value)

    def require_verified(self) -> None:
        """Recheck sources, review scope, and unchanged snapshot before use."""
        _, _, lock, snapshots, _ = _candidate(self._rules_path, self._fieldmap_path)
        _check_sources(lock["documents"], self._source_dir, self.tax_year)
        receipt_hash = _check_receipt(self._receipt_path, snapshots, lock["documents"], self.tax_year)
        if (tuple(sorted(snapshots.items())), receipt_hash) != self._snapshot:
            raise SourceValidationError("Validated snapshot or review record has changed")

    def claim(self, identifier: str) -> Claim:
        self.require_verified()
        try:
            return self._claims[identifier]
        except KeyError as exc:
            raise SourceValidationError(f"Unknown or unsupported rule claim: {identifier}") from exc

    def field(self, identifier: str) -> PaperField:
        self.require_verified()
        try:
            return self._fields[identifier]
        except KeyError as exc:
            raise SourceValidationError(f"Unknown or unsupported paper field: {identifier}") from exc


def validate_rule_bundle(rules_path, fieldmap_path, source_dir, review_receipt=None) -> RuleBundle:
    """Return a RuleBundle only for exact source bytes and a scoped review record.

    The review record must be authored after a fresh independent source review;
    its editable contents are workflow evidence, not a cryptographic authority.
    """
    rules_path, fieldmap_path, source_dir = Path(rules_path), Path(fieldmap_path), Path(source_dir)
    rules, fields, lock, snapshots, year = _candidate(rules_path, fieldmap_path)
    _check_sources(lock["documents"], source_dir, year)
    receipt_path = Path(review_receipt) if review_receipt is not None else None
    receipt_hash = _check_receipt(receipt_path, snapshots, lock["documents"], year)
    claim_values = {}
    for identifier, item in rules["claims"].items():
        claim_values[identifier] = Claim(identifier, Decimal(item["value"]), item["unit"],
            tuple(item["jurisdictions"]), MappingProxyType(dict(item["source"])), year,
            item.get("basis"), item.get("currency"),
            Decimal(item["per_units"]) if "per_units" in item else None)
    field_values = {}
    for identifier, item in fields["fields"].items():
        field_values[identifier] = PaperField(identifier, item["paper_id"], item["form"], item["person"],
            tuple(item["jurisdictions"]), item["german_label"], item["section"],
            MappingProxyType(dict(item["source"])), year, item["digital_ui_verified"])
    return RuleBundle(_token=_ISSUED, tax_year=year, _rules_path=rules_path,
        _fieldmap_path=fieldmap_path, _source_dir=source_dir, _receipt_path=receipt_path,
        _snapshot=(tuple(sorted(snapshots.items())), receipt_hash),
        _claims=MappingProxyType(claim_values), _fields=MappingProxyType(field_values))


def _default_rules(year: int | None) -> str:
    """Pick rules/<year>/zh-<year>.json; without a year the only pack rules file must be unambiguous."""
    if year is not None:
        return f"rules/{year}/zh-{year}.json"
    found = sorted(Path("rules").glob("[0-9][0-9][0-9][0-9]/zh-[0-9][0-9][0-9][0-9].json"))
    if len(found) != 1:
        raise SourceValidationError("Pass --year or --rules: no single default rules file")
    return found[0].as_posix()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a candidate rules bundle (its tax year comes from the rules file) or validate an independently reviewed bundle; never downloads sources.")
    parser.add_argument("--rules", default=None, help="Rules file (default: rules/<year>/zh-<year>.json)")
    parser.add_argument("--year", type=int, default=None, help="Tax year used to pick the default rules file; the rules file must declare the same year")
    parser.add_argument("--fieldmap", default=None, help="Field map (default: field-map-zh.json next to the rules file)")
    parser.add_argument("--source-dir", default="documents/official", help="Local directory containing pinned official PDFs")
    parser.add_argument("--structure-only", action="store_true", help="Inspect references without checking source bytes; never authorizes output")
    parser.add_argument("--review-receipt", default=None)
    parser.add_argument("--accept", action="store_true", help="Require sources and a scoped independent review record")
    args = parser.parse_args()
    try:
        if args.rules is None:
            args.rules = _default_rules(args.year)
        if args.fieldmap is None:
            args.fieldmap = str(Path(args.rules).parent / "field-map-zh.json")
        if args.accept:
            if args.structure_only:
                raise SourceValidationError("--accept cannot be combined with --structure-only")
            bundle = validate_rule_bundle(args.rules, args.fieldmap, args.source_dir, args.review_receipt)
            print(json.dumps({"tax_year": bundle.tax_year, "status": "review_record_and_sources_checked"}))
        else:
            print(json.dumps(inspect_rule_bundle(args.rules, args.fieldmap, None if args.structure_only else args.source_dir), indent=2))
    except SourceValidationError as exc:
        parser.exit(2, f"Source validation blocked: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
