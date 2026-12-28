"""Shared pieces for the deduction comparisons: claim lookup, result shape, tax effect.

Standard library only. Every number a comparison uses comes from a claim in the year
pack (``rules/<year>/zh-<year>.json`` plus the claim files listed in ``pack.json``). A claim that is
missing makes the comparison answer "cannot quantify yet"; nothing is guessed.
"""
from __future__ import annotations

import functools
import hashlib
import inspect
import json
import os
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from tools import year_pack

CANNOT = "cannot quantify yet"
ZH, FED = "ZH", "DBST"
JURISDICTION_LABEL = {ZH: "canton and municipality", FED: "federal tax"}


class MissingClaim(LookupError):
    """A rule the comparison needs is not in the year pack."""


class NeedsInput(ValueError):
    """A fact the comparison needs was not supplied (or is not understood)."""


def dec(value: Any, name: str = "value", *, nonnegative: bool = True) -> Decimal:
    """Strict Decimal from a string, int or Decimal (floats are refused)."""
    if value is None or isinstance(value, (bool, float)) or not isinstance(value, (str, int, Decimal)):
        raise NeedsInput(f"{name} must be given as a number")
    try:
        number = Decimal(str(value).replace("'", "").replace("’", "").strip())
    except InvalidOperation as exc:
        raise NeedsInput(f"{name} is not a valid number") from exc
    if not number.is_finite():
        raise NeedsInput(f"{name} is not a valid number")
    if nonnegative and number < 0:
        raise NeedsInput(f"{name} must not be negative")
    return number


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def pct(fraction: Decimal) -> str:
    """A fraction as a percentage text: 0.2 -> 20%, 0.003 -> 0.3%."""
    return f"{(fraction * 100).normalize():f}%"


def chf(value: Decimal | None) -> str:
    """CHF text for people: 1'234 or 1'234.50, never a float."""
    if value is None:
        return CANNOT
    value = money(value)
    whole, _, frac = f"{abs(value):.2f}".partition(".")
    grouped = f"{int(whole):,}".replace(",", "'")
    text = grouped if frac == "00" else f"{grouped}.{frac}"
    return ("-" if value < 0 else "") + "CHF " + text


# --------------------------------------------------------------------------- claims
def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def _absent(path: Path) -> bool:
    """Only absence qualifies. Leave unreadable files and broken links to the normal source check."""
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


class ClaimBook:
    """The year pack's claims and tables, read-only, with a record of what was used."""

    def __init__(self, year: int, claims: Mapping[str, Mapping], tables: Mapping[str, Mapping],
                 documents: Mapping[str, Mapping], *, status: str, label: str, figures_allowed: bool,
                 provisional_note: str, verified: bool | None = None, problems: Sequence[str] = (),
                 origin: Mapping[str, str] | None = None, file_status: Mapping[str, str] | None = None,
                 display_claims: Mapping[str, Mapping] | None = None):
        self.year = year
        self._claims = dict(claims)
        self._display_claims = dict(display_claims or {})
        self._tables = dict(tables)
        self.documents = dict(documents)
        self.status = status
        self._label = label
        self.figures_allowed = figures_allowed
        self.provisional_note = provisional_note
        self.verified = verified
        self.problems = tuple(problems)
        self._origin = dict(origin or {})            # claim or table id -> claim file id ("rules" = main rules file)
        self._file_status = dict(file_status or {})  # claim file id -> "reviewed" | "candidate"
        self.used: list[str] = []

    @property
    def label(self) -> str:
        """Provisional when the pack is a candidate or ANY claim file a used figure came from is a candidate."""
        if not self.figures_allowed or "provisional" in self._label.lower():
            return self._label
        candidates = sorted({self._origin.get(i, "rules") for i in self.used
                             if self._file_status.get(self._origin.get(i, "rules"), "reviewed") != "reviewed"})
        if candidates:
            return f"PROVISIONAL: rules for tax year {self.year} from {', '.join(candidates)} are candidates"
        return self._label

    # -- loading
    @classmethod
    def load(cls, year: int, root=None, source_dir=None, *, require_sources: bool = False) -> "ClaimBook":
        policy = year_pack.figure_policy(year, root)
        if not policy.figures_allowed:
            return cls(year, {}, {}, {}, status=policy.status, label=policy.label, figures_allowed=False,
                       provisional_note=policy.message)
        pack = year_pack.load_pack(year, root)
        rules = _read(pack.file("rules"))
        lock = _read(pack.file("source_lock"))
        claims = dict(rules["claims"])
        tables: dict = {}
        documents = dict(lock["documents"])
        origin = {cid: "rules" for cid in claims}
        file_status = {"rules": policy.status}
        directory = source_dir or os.environ.get("TAX_SKILL_SOURCE_DIR")
        if require_sources and not directory:
            directory = year_pack.ROOT / "documents" / "official"
        files = [(cf, _read(cf.path)) for cf in year_pack.claim_files(pack)]
        pins = [documents] + [data.get("documents", {}) for _, data in files]
        ids = Counter(key for group in pins for key in group)
        names = Counter(doc["cache_filename"] for group in pins for doc in group.values())
        display_claims = {}
        for cf, data in files:
            display = data.get("display_only") is True
            own = data.get("documents", {})
            missing = set()
            if display and directory:
                missing = {key for key, doc in own.items()
                           if ids[key] == 1 and names[doc["cache_filename"]] == 1
                           and _absent(Path(directory) / doc["cache_filename"])}
            # Even when one pin is absent, verify every remaining pin for altered bytes.
            documents.update({key: doc for key, doc in own.items() if key not in missing})
            if missing:
                continue
            file_status[cf.id] = cf.status
            target = display_claims if display else claims
            for cid, item in data.get("claims", {}).items():
                target[cid] = item
                origin[cid] = cf.id
            if not display:
                for tid, item in data.get("tables", {}).items():
                    tables[tid] = item
                    origin[tid] = cf.id
        book = cls(year, claims, tables, documents, status=policy.status, label=policy.label,
                   figures_allowed=True, provisional_note=policy.message, origin=origin, file_status=file_status,
                   display_claims=display_claims)
        if directory:
            book.verified, book.problems = book.verify_sources(directory)
            mismatches = [p for p in book.problems if "does not match" in p]
            blockers = list(book.problems) if require_sources and policy.status == "reviewed" else mismatches
            if blockers:
                return cls(year, {}, {}, {}, status=policy.status, label=policy.label, figures_allowed=False,
                           provisional_note=f"Figures for tax year {year} are stopped: " + "; ".join(blockers),
                           verified=False, problems=book.problems)
        return book

    def verify_sources(self, source_dir) -> tuple[bool, tuple[str, ...]]:
        """Check the cached official files against the pinned hashes (no network)."""
        problems = []
        for doc_id, doc in self.documents.items():
            path = Path(source_dir) / doc["cache_filename"]
            try:
                actual = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                problems.append(f"{doc_id}: file missing")
                continue
            if actual != doc["sha256"]:
                problems.append(f"{doc_id}: file does not match the pinned hash")
        return (not problems, tuple(problems))

    def fresh(self) -> "ClaimBook":
        """A copy with an empty usage record (one per comparison call)."""
        other = ClaimBook(self.year, self._claims, self._tables, self.documents, status=self.status, label=self._label,
                          figures_allowed=self.figures_allowed, provisional_note=self.provisional_note,
                          verified=self.verified, problems=self.problems, origin=self._origin,
                          file_status=self._file_status, display_claims=self._display_claims)
        return other

    # -- lookup
    def has(self, claim_id: str) -> bool:
        return claim_id in self._claims or claim_id in self._display_claims

    def reviewed_value(self, claim_id: str) -> Decimal | None:
        """Read optional display data without recording a calculation dependency."""
        item = self._display_claims.get(claim_id) or self._claims.get(claim_id)
        if self.status != "reviewed" or not item or item.get("tax_year") != self.year:
            return None
        if self._file_status.get(self._origin.get(claim_id)) != "reviewed":
            return None
        return Decimal(item["value"])

    def claim(self, claim_id: str, jurisdiction: str | None = None) -> Mapping:
        item = self._claims.get(claim_id)
        if item is None or (jurisdiction and jurisdiction not in item.get("jurisdictions", ())):
            raise MissingClaim(claim_id)
        if claim_id not in self.used:
            self.used.append(claim_id)
        return item

    def value(self, claim_id: str, jurisdiction: str | None = None) -> Decimal:
        return Decimal(self.claim(claim_id, jurisdiction)["value"])

    def flag(self, claim_id: str, jurisdiction: str | None = None) -> bool:
        """Record that a rule flag backs a statement (and fail if the rule is absent)."""
        self.claim(claim_id, jurisdiction)
        return True

    def table(self, table_id: str) -> Mapping:
        item = self._tables.get(table_id)
        if item is None:
            raise MissingClaim(table_id)
        if table_id not in self.used:
            self.used.append(table_id)
        return item

    def source_of(self, claim_id: str) -> dict:
        item = self._claims.get(claim_id) or self._tables.get(claim_id)
        return dict(item["source"]) if item else {}


_DEFAULT: dict[tuple, ClaimBook] = {}


def default_book(year: int | None = None) -> ClaimBook:
    year = year_pack.latest_year() if year is None else year
    key = (year, os.environ.get("TAX_SKILL_SOURCE_DIR"))
    if key not in _DEFAULT:
        _DEFAULT[key] = ClaimBook.load(year)
    return _DEFAULT[key]


# --------------------------------------------------------------------------- result
@dataclass
class Option:
    id: str
    label: str
    deduction_cantonal: Decimal | None = None
    deduction_federal: Decimal | None = None
    tax_effect: dict | None = None  # {"cantonal_municipal": Decimal|None, "federal": Decimal|None, "total": Decimal|None, "note": str}
    note: str = ""

    def total_deduction(self) -> Decimal | None:
        if self.deduction_cantonal is None or self.deduction_federal is None:
            return None
        return self.deduction_cantonal + self.deduction_federal


@dataclass
class Result:
    comparison_id: str
    title: str
    status: str  # "ok" | "partial" | "cannot quantify yet"
    options: list[Option] = field(default_factory=list)
    recommendation: str | None = None
    reason: str = ""
    claims_used: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    label: str = ""
    sources_verified: bool | None = None

    def option(self, option_id: str) -> Option:
        return next(o for o in self.options if o.id == option_id)

    def to_dict(self) -> dict:
        def conv(value):
            if isinstance(value, Decimal):
                return str(money(value))
            if isinstance(value, dict):
                return {k: conv(v) for k, v in value.items()}
            if isinstance(value, (list, tuple)):
                return [conv(v) for v in value]
            return value
        return conv({
            "comparison": self.comparison_id, "title": self.title, "status": self.status,
            "options": [{"id": o.id, "label": o.label, "deduction_cantonal_chf": o.deduction_cantonal,
                         "deduction_federal_chf": o.deduction_federal, "tax_effect_chf": o.tax_effect, "note": o.note}
                        for o in self.options],
            "recommendation": self.recommendation, "reason": self.reason, "claims_used": self.claims_used,
            "blocked": self.blocked, "label": self.label, "sources_verified": self.sources_verified})

    def text(self) -> str:
        """Plain-language message for the taxpayer."""
        lines = [self.title]
        if self.label and "provisional" in self.label.lower():
            lines.append(f"({self.label}.)")
        if self.status == CANNOT:
            lines.append(f"Cannot quantify yet. {self.reason}")
        else:
            lines.append(self.reason)
            for o in self.options:
                parts = []
                if o.deduction_cantonal is not None or o.deduction_federal is not None:
                    if o.deduction_cantonal == o.deduction_federal:
                        parts.append(f"deduction {chf(o.deduction_cantonal)}")
                    else:
                        parts.append(f"deduction {chf(o.deduction_cantonal)} for canton and municipality, "
                                     f"{chf(o.deduction_federal)} for federal tax")
                effect = o.tax_effect
                if self.comparison_id == "voluntary_nov" and effect and effect.get("note"):
                    parts.append(effect["note"])
                elif effect and effect.get("total") is not None:
                    parts.append(f"about {chf(effect['total'])} less tax")
                elif effect and effect.get("note"):
                    parts.append(effect["note"])
                lines.append(f"- {o.label}: " + "; ".join(parts) + (f". {o.note}" if o.note else ""))
        for reason in self.blocked:
            lines.append(f"Not yet possible: {reason}")
        return "\n".join(x for x in lines if x)


def comparison(comparison_id: str, title: str):
    """Wrap a comparison so missing claims or facts give "cannot quantify yet", not an error."""
    def decorate(func: Callable[..., Result]) -> Callable[..., Result]:
        required = [name for name, p in inspect.signature(func).parameters.items()
                    if p.kind is inspect.Parameter.KEYWORD_ONLY and p.default is inspect.Parameter.empty and name != "book"]

        @functools.wraps(func)
        def run(*args, book: ClaimBook | None = None, **kwargs) -> Result:
            base = book or default_book()
            used = base.fresh()
            try:
                if not used.figures_allowed:
                    raise MissingClaim("year pack")
                missing = [name.replace("_", " ") for name in required if name not in kwargs]
                if missing and not args:
                    raise NeedsInput("still needed: " + ", ".join(missing))
                result = func(*args, book=used, **kwargs)
            except MissingClaim as exc:
                if not used.figures_allowed:
                    reason = used.provisional_note
                else:
                    reason = (f"The official rules for this are not in our {used.year} rule set yet (missing: {exc}), "
                              "so no amount is given.")
                result = Result(comparison_id, title, CANNOT, reason=reason, blocked=[reason])
            except NeedsInput as exc:
                reason = f"A fact is missing or unclear: {exc}."
                result = Result(comparison_id, title, CANNOT, reason=reason, blocked=[reason])
            except (TypeError, KeyError, AttributeError, ValueError, IndexError, ArithmeticError) as exc:
                # a fact of the wrong kind (a list where a number belongs, a missing field): ask, never show an error
                reason = ("A fact is missing or unclear: the facts given could not be used as they are"
                          + (f" (check: {', '.join(str(k).replace('_', ' ') for k in sorted(kwargs))})" if kwargs else "") + ".")
                result = Result(comparison_id, title, CANNOT, reason=reason, blocked=[reason])
            for option in result.options:
                if warning := (option.tax_effect or {}).get("federal_warning"):
                    result.reason += " " + warning
                    break
            result.claims_used = list(used.used)
            result.label = used.label
            result.sources_verified = used.verified
            return result
        run.comparison_id = comparison_id  # type: ignore[attr-defined]
        run.title = title  # type: ignore[attr-defined]
        return run
    return decorate


# --------------------------------------------------------------------------- tax effect
def tax_effect(book: ClaimBook, tax: Mapping | None, deduction_cantonal: Decimal | None,
               deduction_federal: Decimal | None) -> dict | None:
    """Tax saved by taking the deductions, from the taxable income before them.

    ``tax`` holds ``taxable_income_cantonal`` / ``taxable_income_federal`` (before this
    deduction), ``marital`` ("single" or "married"), ``municipality`` and, if relevant,
    ``church``, ``area`` and ``children_federal``. Without it the effect is not quantified.
    """
    from tools import tax_estimate  # local import: tax_estimate imports this module

    if not tax:
        return {"cantonal_municipal": None, "federal": None, "total": None,
                "note": "tax effect not calculated (no taxable income given)"}
    try:
        before = tax_estimate.estimate_income_tax(book=book, **dict(tax))
        income_c = dec(tax.get("taxable_income_cantonal"), "taxable income (canton)")
        income_f = dec(tax.get("taxable_income_federal", tax.get("taxable_income_cantonal")), "taxable income (federal)")
        after_args = dict(tax)
        after_args["taxable_income_cantonal"] = max(Decimal(0), income_c - (deduction_cantonal or Decimal(0)))
        after_args["taxable_income_federal"] = max(Decimal(0), income_f - (deduction_federal or Decimal(0)))
        after = tax_estimate.estimate_income_tax(book=book, **after_args)
    except (NeedsInput, MissingClaim) as exc:
        return {"cantonal_municipal": None, "federal": None, "total": None, "note": f"tax effect {CANNOT}: {exc}"}
    cantonal = None if before["cantonal_municipal_tax"] is None or after["cantonal_municipal_tax"] is None \
        else before["cantonal_municipal_tax"] - after["cantonal_municipal_tax"]
    federal = None if before["federal_tax"] is None or after["federal_tax"] is None \
        else before["federal_tax"] - after["federal_tax"]
    total = None if cantonal is None or federal is None else cantonal + federal
    notes = []
    if cantonal is None:
        notes.append(f"canton and municipality {CANNOT}: " + "; ".join(before.get("blocked", [])))
    if federal is None:
        notes.append(f"federal {CANNOT}: " + "; ".join(before.get("blocked", [])))
    effect = {"cantonal_municipal": cantonal, "federal": federal, "total": total, "note": " ".join(notes)}
    if warning := before.get("federal_warning") or after.get("federal_warning"):
        effect["federal_warning"] = warning
    return effect


def choose(options: Sequence[Option], ids: Sequence[str] | None = None) -> tuple[str | None, str]:
    """Pick the option with the highest tax effect (or deduction if no tax context).

    Returns (option id or None, how it was decided). Ties keep the first listed option.
    """
    pool = [o for o in options if ids is None or o.id in ids]
    if not pool:
        return None, "no option"
    if all(o.tax_effect and o.tax_effect.get("total") is not None for o in pool):
        best = max(pool, key=lambda o: o.tax_effect["total"])
        return best.id, "tax"
    if all(o.deduction_cantonal is not None and o.deduction_federal is not None for o in pool):
        best_c = max(pool, key=lambda o: o.deduction_cantonal)
        best_f = max(pool, key=lambda o: o.deduction_federal)
        ties_c = [o for o in pool if o.deduction_cantonal == best_c.deduction_cantonal]
        ties_f = [o for o in pool if o.deduction_federal == best_f.deduction_federal]
        common = [o for o in ties_c if o in ties_f]
        if common:
            return common[0].id, "deduction"
        return None, "split"
    return None, "unknown"
