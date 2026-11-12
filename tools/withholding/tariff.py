"""Zürich withholding tariff: look up a rate and estimate the tax at source.

The table ``tariff.zh.qst.<year>`` comes from the ESTV tariff file (layout: "Aufbau und Recordformate", QS_RF).
A row says: from a monthly income of ``from`` Rappen, in steps of ``step`` Rappen, the rates (hundredths of a percent)
in order. The tax at source is the monthly gross times that rate (KS 45, chapter 7). The rate is looked up with the
rate-determining income of the year divided by twelve.

Everything computed here is an ESTIMATE. Which model Zürich's employers use (monthly or annual) is not pinned, the
rounding of the monthly deduction is not stated, and an employer may handle one-off payments differently.
The result says so; callers must keep the word "estimate" next to the figure.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any, Mapping

from tools.comparisons._core import ClaimBook, NeedsInput, dec

TABLE_PREFIX = "tariff.zh.qst."


def table_id(book: ClaimBook) -> str:
    return f"{TABLE_PREFIX}{book.year}"
CENT = Decimal("0.01")
CODE_RE = re.compile(r"\s*([A-Z])\s*(\d{1,2})\s*([YNyn]?)\s*")
ESTIMATE_NOTE = ("This is an estimate from the published tariff: we assume the annual model for the rate and a monthly "
                 "deduction without rounding, and your employer may have applied it slightly differently.")


def parse_code(code: str) -> tuple[str, int, str]:
    """``'B2Y'`` -> ``('B', 2, 'Y')``. The church letter is required, because the tariff differs with and without church tax."""
    match = CODE_RE.fullmatch(code or "")
    if not match:
        raise NeedsInput("your tariff code as printed on the payslip (for example B2Y)")
    if not match[3]:
        raise NeedsInput("the last letter of your tariff code (Y with church tax, N without)")
    return match[1].upper(), int(match[2]), match[3].upper()


def rate_percent(book: ClaimBook, code: str, monthly_income) -> Decimal:
    """Withholding rate in percent for a code and a MONTHLY income (CHF). Raises NeedsInput when the table has no row."""
    letter, kids, church = parse_code(code)
    name = f"{letter}{kids}{church}"
    table = book.table(table_id(book))
    segments = table["rows"].get(name)
    if segments is None:
        raise NeedsInput(f"a tariff code that exists in the Zürich table (code {name} is not in the codes we hold: A, B, C, H)")
    income = dec(monthly_income, "monthly income")
    rappen = int((income * 100).to_integral_value(rounding=ROUND_DOWN))
    if rappen < 100:
        return Decimal(0)
    if rappen >= 10_000_100:  # the layout covers CHF 1.00 to CHF 100'000.00; the file's last record (from 100'001.00) is not a rate for higher pay
        raise NeedsInput("a monthly income up to CHF 100'000 (the tariff stops there)")
    for start, step, rates in segments:
        index = (rappen - start) // step
        if start <= rappen and index < len(rates):
            return Decimal(rates[index]) / 100
    raise NeedsInput("a monthly income up to CHF 100'000 (the tariff stops there)")


@dataclass
class Estimate:
    code: str
    gross: Decimal
    rate_income_monthly: Decimal
    rate_percent: Decimal
    amount: Decimal
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"code": self.code, "gross_chf": str(self.gross), "rate_income_monthly_chf": str(self.rate_income_monthly),
                "rate_percent": str(self.rate_percent), "estimated_withholding_chf": str(self.amount), "notes": list(self.notes)}


def estimate_withholding(book: ClaimBook, code: str, gross, *, months: int = 12, one_off=0) -> Estimate:
    """Estimated tax at source for ``gross`` paid over ``months`` months (periodic pay) plus ``one_off`` pay.

    Rate-determining income: periodic pay scaled to twelve months, one-off pay added afterwards, divided by twelve.
    """
    gross = dec(gross, "gross income")
    one_off = dec(one_off, "one-off pay")
    if gross <= 0:
        raise NeedsInput("a gross income above zero")
    if not isinstance(months, int) or not 1 <= months <= 12:
        raise NeedsInput("the number of months paid (1 to 12)")
    if one_off < 0 or one_off > gross:
        raise NeedsInput("one-off pay between zero and the gross income")
    letter, kids, church = parse_code(code)
    book.claim("wh.method.tax_is_gross_times_rate")
    book.claim("wh.method.rate_from_code_and_annual_income")
    notes = [ESTIMATE_NOTE]
    periodic = gross - one_off
    if months < 12:
        book.claim("wh.method.part_year_annualised")
        book.claim("wh.method.only_periodic_annualised")
        annual = periodic * 12 / months + one_off
        notes.append(f"The rate was set on pay scaled to twelve months ({months} months paid); one-off pay is added afterwards.")
    else:
        annual = gross
    monthly = (annual / 12).quantize(CENT, rounding=ROUND_HALF_UP)
    rate = rate_percent(book, f"{letter}{kids}{church}", monthly)
    book.table(table_id(book))
    amount = (gross * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return Estimate(f"{letter}{kids}{church}", gross, monthly, rate, amount, notes)


def correction_effect(book: ClaimBook, applied_code: str, correct_code: str, gross, *, months: int = 12, one_off=0) -> dict:
    """What a corrected tariff code changes: tax at source with the code applied minus tax with the correct code.

    Positive: too much was withheld (a recalculation would refund this estimate). Negative: too little was withheld.
    """
    applied = estimate_withholding(book, applied_code, gross, months=months, one_off=one_off)
    correct = estimate_withholding(book, correct_code, gross, months=months, one_off=one_off)
    return {"applied": applied, "correct": correct, "refund": applied.amount - correct.amount}


def suggest_code(facts: Mapping[str, Any]) -> str | None:
    """The code the facts point to, or None when they do not settle it (then no amount is given).

    A: single without children. H: single with children in the household. B: married, one earner. C: married, both earn.
    """
    civil = facts.get("civil_status")
    kids = facts.get("children_count")
    member = facts.get("church_member")
    if not isinstance(kids, int) or not 0 <= kids <= 9 or not isinstance(member, bool):
        return None
    church = "Y" if member else "N"
    if civil in ("single", "divorced", "widowed", "separated"):
        return f"{'H' if kids else 'A'}{kids}{church}"
    if civil in ("married", "registered_partnership"):
        spouse = facts.get("spouse_status")
        if spouse == "spouse_no_income":
            return f"B{kids}{church}"
        if spouse == "spouse_withheld":
            return f"C{kids}{church}"
    return None


__all__ = ["TABLE_PREFIX", "table_id", "Estimate", "parse_code", "rate_percent", "estimate_withholding", "correction_effect", "suggest_code"]
