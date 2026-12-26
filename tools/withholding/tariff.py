"""Zürich withholding tariff: look up a rate and estimate the tax at source.

The table ``tariff.zh.qst.<year>`` comes from the ESTV file ``tar25zh.txt`` (layout: "Aufbau und Recordformate", QS_RF).
A row says: from a monthly income of ``from`` Rappen, in steps of ``step`` Rappen, the rates (hundredths of a percent)
in order. Zürich uses the monthly model (ZStB 87.3 p. 2, KS 45 chapter 6): the month is the tax period, all taxable
payments of the month are added, the rate is looked up for that month's income and the tax is the month's gross times
that rate. There is no annual adjustment. In an entry or exit month the regular pay is converted to 30 calendar days for the
rate only (KS 45 6.6); irregular pay is added to the rate-determining income afterwards.

Everything computed here is an ESTIMATE: the rounding of the monthly deduction is not stated, and an employer may handle
special cases differently. The result says so; callers must keep the word "estimate" next to the figure.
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
ESTIMATE_NOTE = ("This is an estimate from the published tariff, month by month: your employer may have rounded or handled special "
                 "payments differently.")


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
    # QS_RF p. 8 guarantees coverage through CHF 100,000. The file also lists one final exact start.
    final = Decimal(segments[-1][0]) / 100
    if income > final or final - 1 < income < final:
        raise NeedsInput("your withholding statement because this monthly rate is not confirmed by the tariff file")
    rappen = int((income * 100).to_integral_value(rounding=ROUND_DOWN))
    if rappen < 100:
        return Decimal(0)
    for start, step, rates in segments:
        index = (rappen - start) // step
        if start <= rappen and index < len(rates):
            return Decimal(rates[index]) / 100
    raise NeedsInput("your withholding statement because the monthly rate is outside the published bands")


@dataclass
class Estimate:
    code: str
    gross: Decimal
    amount: Decimal
    lines: list = field(default_factory=list)  # one dict per kind of month: months, gross, rate_income, rate_percent, tax
    notes: list[str] = field(default_factory=list)

    @property
    def rate_percent(self) -> Decimal:
        """Rate of the first kind of month (the regular months)."""
        return self.lines[0]["rate_percent"]

    def to_dict(self) -> dict:
        return {"code": self.code, "gross_chf": str(self.gross), "estimated_withholding_chf": str(self.amount),
                "months": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in line.items()} for line in self.lines],
                "notes": list(self.notes)}


def estimate_withholding(book: ClaimBook, code: str, gross, *, months: int = 12, partial_days: int | None = None,
                         one_off=0, thirteenth: Mapping | None = None, simple_rate: bool | None = True) -> Estimate:
    """Estimated tax at source for ``gross`` paid over ``months`` months, by the monthly model.

    Regular pay is split evenly over the months. ``partial_days`` (1 to 29): the first or last month is an entry or exit
    month with that many days; its regular pay is converted to 30 days for the rate only. For a single 13th salary
    payment in ``one_off``, give ``thirteenth`` with contractual ``period_months`` (3, 6 or 12), ``covered_days`` on a
    30-day basis and, if there are both full and partial months, whether it was ``paid_in_partial_month``.
    """
    if simple_rate is not True:
        raise NeedsInput("the withholding statement for concurrent jobs or foreign pay. One salary cannot establish the rate")
    gross = dec(gross, "gross income")
    one_off = dec(one_off, "one-off pay")
    if gross <= 0:
        raise NeedsInput("a gross income above zero")
    if not isinstance(months, int) or not 1 <= months <= 12:
        raise NeedsInput("the number of months paid (1 to 12)")
    if partial_days is not None and (not isinstance(partial_days, int) or not 1 <= partial_days <= 30):
        raise NeedsInput("the days worked in the entry or exit month (1 to 30)")
    if partial_days == 30:
        partial_days = None
    if one_off < 0 or one_off >= gross:
        raise NeedsInput("one-off pay between zero and the gross income")
    letter, kids, church = parse_code(code)
    name = f"{letter}{kids}{church}"
    for claim_id in ("wh.method.monthly_model", "wh.method.month_is_tax_period", "wh.method.tax_is_gross_times_rate",
                     "wh.method.rate_from_code_and_monthly_income"):
        book.claim(claim_id)
    book.table(table_id(book))
    notes = [ESTIMATE_NOTE]
    regular = gross - one_off
    full_months = months - (1 if partial_days else 0)
    equivalents = Decimal(full_months) + (Decimal(partial_days) / 30 if partial_days else 0)
    monthly = regular / equivalents  # the regular pay of a full month
    lines: list[dict] = []

    def add(count: int, month_gross: Decimal, rate_income: Decimal, label: str) -> None:
        rate = rate_percent(book, name, rate_income)
        lines.append({"label": label, "months": count, "gross": month_gross, "rate_income": rate_income.quantize(CENT, ROUND_HALF_UP),
                      "rate_percent": rate, "tax": month_gross * rate / 100 * count})

    rate_extra = one_off
    paid_in_partial = not full_months
    if thirteenth is not None:
        if not isinstance(thirteenth, Mapping) or not one_off:
            raise NeedsInput("the 13th salary amount and the period it covers")
        period = thirteenth.get("period_months")
        days = thirteenth.get("covered_days")
        if type(period) is not int or period not in (3, 6, 12):
            raise NeedsInput("the contractual 13th salary payment interval (3, 6 or 12 months)")
        if type(days) is not int or not 1 <= days <= period * 30:
            raise NeedsInput("how many days the 13th salary covers (count 30 days per full month)")
        paid_in_partial = thirteenth.get("paid_in_partial_month", None if partial_days and full_months else not full_months)
        if not isinstance(paid_in_partial, bool) or not (partial_days if paid_in_partial else full_months):
            raise NeedsInput("whether the 13th salary was paid in the partial month")
        # KS 45 pp. 21–22, 29–30: scale only the rate component to the contractual period.
        rate_extra = one_off * (period * 30) / days
        notes.append(f"For the rate only, the 13th salary was converted from {days} to {period * 30} days (KS 45, pp. 21–22, 29–30).")
    elif one_off:
        notes.append("If this includes a 13th salary for only part of a payment period, the estimated tax is too low. "
                     "If a 13th salary was paid in several parts, the estimate may be wrong. Tell me how often it is paid "
                     "and how many days it covers (30 days per full month).")
    if one_off > 0:
        for claim_id in ("wh.method.thirteenth_in_payment_month", "wh.method.thirteenth_share_annual", "wh.method.aperiodic_added_after"):
            book.claim(claim_id)
    if full_months:
        regular_full = full_months - (1 if one_off and not paid_in_partial else 0)
        if regular_full:
            add(regular_full, monthly, monthly, "regular month")
        if one_off and not paid_in_partial:
            add(1, monthly + one_off, monthly + rate_extra, "month with one-off pay")
    if partial_days:
        book.claim("wh.method.entry_exit_month_30_days")
        book.claim("wh.method.only_periodic_converted")
        notes.append(f"In the entry or exit month ({partial_days} days) the regular pay was converted to 30 days to find the rate.")
        actual = monthly * partial_days / 30
        if one_off and paid_in_partial:
            add(1, actual + one_off, monthly + rate_extra, "entry or exit month with one-off pay")
        else:
            add(1, actual, monthly, "entry or exit month")
    amount = sum((line["tax"] for line in lines), Decimal(0)).quantize(CENT, rounding=ROUND_HALF_UP)
    for line in lines:
        line["tax"] = line["tax"].quantize(CENT, rounding=ROUND_HALF_UP)
        line["gross"] = line["gross"].quantize(CENT, rounding=ROUND_HALF_UP)
    return Estimate(name, gross, amount, lines, notes)


def correction_effect(book: ClaimBook, applied_code: str, correct_code: str, gross, *, months: int = 12,
                      partial_days: int | None = None, one_off=0, thirteenth: Mapping | None = None, simple_rate: bool | None = True) -> dict:
    """What a corrected tariff code changes: tax at source with the code applied minus tax with the correct code.

    Positive: too much was withheld (a recalculation would refund this estimate). Negative: too little was withheld.
    """
    kwargs = {"simple_rate": simple_rate, "months": months, "partial_days": partial_days, "one_off": one_off, "thirteenth": thirteenth}
    applied = estimate_withholding(book, applied_code, gross, **kwargs)
    correct = estimate_withholding(book, correct_code, gross, **kwargs)
    return {"applied": applied, "correct": correct, "refund": applied.amount - correct.amount}


def tariff_uncertainty(facts):
    """One message for the route, code check and figures. Only absent answers get a question."""
    if facts.get("children_unsure"):
        return "Not sure how many children count. Ask the tax office."
    if facts.get("children_count_missing"):
        return "How many children live with you now?"
    if facts.get("civil_status") not in ("married", "registered_partnership"):
        return None
    worldwide = facts.get("spouse_worldwide_income")
    simplified = facts.get("spouse_simplified_only")
    if simplified is True and worldwide is True:
        return "The answers about your spouse's income contradict each other. Not sure which code applies. Ask the tax office."
    code = str(facts.get("tariff_code") or "").strip().upper()
    if code.startswith("C") and facts.get("spouse_status") == "spouse_no_income" and worldwide is None and not simplified:
        if "spouse_worldwide_income" not in facts:
            return "Does your spouse have work or replacement income anywhere, including abroad, apart from simplified pay?"
        return "Not sure whether code C is right. Ask the tax office."
    if code.startswith("B") and facts.get("spouse_status") == "spouse_withheld" and simplified is None:
        if worldwide is not True and ("spouse_simplified_only" in facts or
                                      ("spouse_worldwide_income" in facts and worldwide is None)):
            return ("Not sure whether code B is right. It only applies here if your spouse has nothing but "
                    "simplified pay. Ask the tax office.")
    return None


def tariff_children(facts):
    if facts.get("children_unsure") or facts.get("children_count_missing") or facts.get("other_dependants", False) is not False:
        return None
    count = facts.get("children_count")
    eligible = facts.get("eligible_children")
    elsewhere = 0
    if facts.get("civil_status") in ("married", "registered_partnership"):
        if facts.get("children_elsewhere_unasked"):
            return None
        elsewhere = facts.get("eligible_children_elsewhere", 0)
        if type(elsewhere) is not int or elsewhere < 0:
            return None
    if count == 0:
        return elsewhere
    if type(eligible) is not int or eligible < 0 or (type(count) is int and eligible > count):
        return None
    return eligible + elsewhere


def spouse_income(facts):
    if facts.get("spouse_simplified_only") is True:
        return False
    status = {"spouse_withheld": True, "spouse_no_income": False}.get(facts.get("spouse_status"))
    worldwide = facts.get("spouse_worldwide_income")
    if worldwide is None:
        # Withholding also covers simplified pay. Confirm the exception before challenging B.
        if (status is True and str(facts.get("tariff_code") or "").strip().upper().startswith("B")
                and facts.get("spouse_simplified_only") is not False):
            return None
        return status
    if worldwide is True:
        return True
    return None if status is True else False


def tariff_questions(facts):
    issue = tariff_uncertainty(facts)
    if issue:
        return [issue]
    notes = []
    if tariff_children(facts) is None:
        if facts.get("other_dependants", False) is not False or any(
                k in facts and facts[k] is None for k in ("eligible_children", "eligible_children_elsewhere")):
            notes.append("Ask the tax office about eligible children and other dependants.")
        else:
            notes.append("How many children qualify at home and, for couples, how many elsewhere?")
    if facts.get("civil_status") in ("married", "registered_partnership") and spouse_income(facts) is None:
        if (any(k in facts and facts[k] is None for k in ("spouse_worldwide_income", "spouse_simplified_only"))
                or (facts.get("spouse_status") == "spouse_withheld" and facts.get("spouse_worldwide_income") is False
                    and facts.get("spouse_simplified_only") is False)):
            notes.append("Ask the tax office how your spouse's income affects the code.")
        elif facts.get("spouse_status") == "spouse_withheld":
            notes.append("Does your spouse receive only pay taxed under the simplified procedure (code E)? Your spouse’s employer can tell you.")
        else:
            notes.append("Does your spouse have work or replacement income anywhere in the world, excluding pay taxed only under the simplified procedure?")
    return notes


def suggest_code(facts: Mapping[str, Any]) -> str | None:
    """The code the facts point to, or None when they do not settle it (then no amount is given).

    A: single without children. H: single with children in the household. B: married, one earner. C: married, both earn.
    """
    if tariff_uncertainty(facts):
        return None
    civil = facts.get("civil_status")
    kids = tariff_children(facts)
    member = facts.get("church_member")
    if type(kids) is not int or not 0 <= kids <= 9 or not isinstance(member, bool):
        return None
    church = "Y" if member else "N"
    if civil in ("single", "divorced", "widowed", "separated"):
        return f"{'H' if kids else 'A'}{kids}{church}"
    if civil in ("married", "registered_partnership"):
        spouse = spouse_income(facts)
        if spouse is False:
            return f"B{kids}{church}"
        if spouse is True:
            return f"C{kids}{church}"
    return None


__all__ = ["TABLE_PREFIX", "table_id", "Estimate", "parse_code", "rate_percent", "estimate_withholding", "correction_effect", "suggest_code"]
