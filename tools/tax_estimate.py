"""Tax estimate for the tax year of the pack: canton and municipality (and church), direct federal tax, wealth tax.

Standard library only. All figures come from the pinned sources listed in the year pack's extension claim file:
the cantonal tariffs (Regierungsratsbeschluss), the Staatssteuerfuss, the municipal rates
(Statistisches Amt) and the federal table (ESTV). An estimate is not an
assessment. Anything the pinned data does not cover returns "cannot quantify yet" with
the reason, never a guess.
"""
from __future__ import annotations

import unicodedata
from decimal import ROUND_DOWN, Decimal
from typing import Any

from tools.comparisons._core import (CANNOT, ClaimBook, MissingClaim, NeedsInput, default_book, dec)

TARIFFS = ("single", "married", "single_parent")
CHURCH_KEYS = {"none": "no_church", "reformed": "reformed", "catholic": "catholic",
               "roman_catholic": "catholic", "christ_catholic": "christ_catholic"}
HUNDRED = Decimal(100)


class OutOfTable(NeedsInput):
    """The income is outside what the pinned tariff table covers."""


def _tariff(marital: str) -> str:
    if marital not in TARIFFS:
        raise NeedsInput("marital status must be 'single', 'married' or 'single_parent'")
    return "single" if marital == "single" else "married"


def _norm(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name).strip().lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace(".", "").replace("  ", " ")


# ------------------------------------------------------------------ cantonal tariffs
def _brackets(book: ClaimBook, table_id: str) -> list[tuple[Decimal, Decimal | None]]:
    rows = book.table(table_id)["rows"]
    return [(Decimal(rate), None if width is None else Decimal(width)) for rate, width in rows]


def zh_basic_tax(income: Decimal, tariff: str, book: ClaimBook) -> tuple[Decimal, Decimal]:
    """Einfache Staatssteuer on income and the rate of the slice the next franc falls in (percent)."""
    brackets = _brackets(book, f"tariff.zh.income.{tariff}")
    remaining, tax, marginal = max(income, Decimal(0)), Decimal(0), brackets[0][0]
    start = Decimal(0)
    for rate, width in brackets:
        marginal = rate
        if width is None or remaining < width:
            tax += remaining * rate / HUNDRED
            return tax, rate
        tax += width * rate / HUNDRED
        remaining -= width
        start += width
    return tax, marginal


def zh_basic_wealth_tax(wealth: Decimal, tariff: str, book: ClaimBook) -> tuple[Decimal, Decimal]:
    """Einfache Staatssteuer on wealth (permille slices) and the rate in permille at the margin."""
    brackets = _brackets(book, f"tariff.zh.wealth.{tariff}")
    remaining, tax = max(wealth, Decimal(0)), Decimal(0)
    for rate, width in brackets:
        if width is None or remaining < width:
            return tax + remaining * rate / Decimal(1000), rate
        tax += width * rate / Decimal(1000)
        remaining -= width
    return tax, brackets[-1][0]


def multipliers(book: ClaimBook, municipality: Any, church: str, area: int | None) -> dict:
    """Percentages of the basic tax: canton, municipality, church. Raises NeedsInput if not unique."""
    if municipality is None or str(municipality).strip() == "":
        raise NeedsInput("the municipality is needed for the municipal rate")
    if church not in CHURCH_KEYS:
        raise NeedsInput("church tax is only supported for none, reformed, catholic or christ_catholic")
    rows = book.table(f"municipal.multipliers.{book.year}")["rows"]
    wanted = _norm(municipality)
    match = [(name, row) for name, row in rows.items() if _norm(name) == wanted or str(row["bfs"]) == str(municipality).strip()]
    if not match:
        raise NeedsInput(f"municipality '{municipality}' is not in the pinned municipal list for tax year {book.year}")
    name, row = match[0]
    count = len(row["no_church"])
    if count > 1 and area is None:
        raise NeedsInput(f"{name} has {count} different municipal rates (by area); say which area applies")
    index = (area or 1) - 1
    if not 0 <= index < count:
        raise NeedsInput(f"{name} has no area {area}")
    municipal = Decimal(row["no_church"][index])
    church_pct = Decimal(0)
    if church != "none":
        values = row[CHURCH_KEYS[church]]
        if len(values) != count:
            raise NeedsInput(f"{name} has no church rate for {church} in this area")
        church_pct = Decimal(values[index]) - municipal
    return {"municipality": name, "state": book.value("tax.zh.state_multiplier", "ZH"),
            "municipal": municipal, "church": church_pct}


# ------------------------------------------------------------------ federal tariff
def _federal_rows(book: ClaimBook) -> list[tuple[Decimal, Decimal | None, Decimal | None]]:
    out = []
    for income, single, married in book.table(f"tariff.dbst.income.{book.year}")["rows"]:
        out.append((Decimal(income), None if single is None else Decimal(single), None if married is None else Decimal(married)))
    return out


def federal_tax(income: Decimal, tariff: str, book: ClaimBook) -> tuple[Decimal, Decimal]:
    """Direct federal tax on income, and the marginal rate (a fraction) for the next franc."""
    column = 1 if tariff == "single" else 2
    step = book.value("tariff.dbst.income_round_down", "DBST")
    income = (max(income, Decimal(0)) // step) * step
    if income == 0:
        return Decimal(0), Decimal(0)
    rows = [(r[0], r[column]) for r in _federal_rows(book) if r[column] is not None]
    final_rate = book.value("tariff.dbst.rate_above_table", "DBST") / HUNDRED
    if income < rows[0][0]:
        raise OutOfTable(f"federal tax below CHF {rows[0][0]:,.0f} taxable income is not in the pinned table".replace(",", "'"))
    if income >= rows[-1][0]:
        tax = income * final_rate
        slope = final_rate
    else:
        i = max(k for k, r in enumerate(rows) if r[0] <= income)
        (x0, y0), (x1, y1) = rows[i], rows[i + 1]
        steps = (income - x0) / step
        per_step = (y1 - y0) / ((x1 - x0) / step)
        tax = y0 + per_step * steps
        slope = per_step / step
    unit = book.value("tariff.dbst.tax_round_down", "DBST")
    return (tax // unit) * unit, slope


def federal_warning(book: ClaimBook, amount: Decimal | None) -> str:
    """Display only, after credits and any part-year adjustment."""
    limit = book.reviewed_value("collection.dbst.minimum_amount")
    if limit is None or amount is None or not 0 < amount < limit:
        return ""
    # A part-year share can include cents above the last whole franc.
    excess = f"up to CHF {limit - 1}" if amount <= limit - 1 else f"almost CHF {limit}"
    return f"Federal tax amounts under CHF {limit} are not collected, so the federal tax estimate can be {excess} too high."


# ------------------------------------------------------------------ public API
def estimate_income_tax(*, taxable_income_cantonal: Any, taxable_income_federal: Any = None, marital: str = "single",
                        municipality: Any = None, church: str = "none", area: int | None = None,
                        children_federal: int = 0, supported_federal: int = 0, book: ClaimBook | None = None) -> dict:
    """Income tax for the pack year on the given taxable incomes.

    Returns Decimals: ``basic_tax_cantonal`` (einfache Staatssteuer), ``state_tax``, ``municipal_tax``,
    ``church_tax``, ``cantonal_municipal_tax``, ``federal_tax``, ``total_tax`` and the marginal rates
    (fractions). A part that cannot be quantified is ``None`` and explained in ``blocked``.
    """
    book = book or default_book()
    if not book.figures_allowed:
        raise MissingClaim("year pack")
    tariff = _tariff(marital)
    income_c = dec(taxable_income_cantonal, "taxable income (canton)")
    income_f = income_c if taxable_income_federal is None else dec(taxable_income_federal, "taxable income (federal)")
    if type(children_federal) is not int or children_federal < 0:
        raise NeedsInput("the number of children must be a whole number")
    if tariff == "married" and (type(supported_federal) is not int or supported_federal < 0):
        raise NeedsInput("the number of qualifying needy people other than the children already counted")
    out: dict[str, Any] = {"year": book.year, "tariff": tariff, "label": book.label, "blocked": [],
                           "basic_tax_cantonal": None, "state_tax": None, "municipal_tax": None, "church_tax": None,
                           "cantonal_municipal_tax": None, "federal_tax": None, "total_tax": None,
                           "marginal_rate_cantonal_municipal": None, "marginal_rate_federal": None,
                           "marginal_rate_total": None}
    basic, bracket_rate = zh_basic_tax(income_c, tariff, book)
    out["basic_tax_cantonal"] = basic
    try:
        mult = multipliers(book, municipality, church, area)
        out["municipality"] = mult["municipality"]
        out["state_tax"] = basic * mult["state"] / HUNDRED
        out["municipal_tax"] = basic * mult["municipal"] / HUNDRED
        out["church_tax"] = basic * mult["church"] / HUNDRED
        out["cantonal_municipal_tax"] = out["state_tax"] + out["municipal_tax"] + out["church_tax"]
        out["marginal_rate_cantonal_municipal"] = (bracket_rate / HUNDRED) * (mult["state"] + mult["municipal"] + mult["church"]) / HUNDRED
    except NeedsInput as exc:
        out["blocked"].append(f"canton and municipality {CANNOT}: {exc}")
    try:
        fed, slope = federal_tax(income_f, tariff, book)
        if tariff == "married" and (children_federal or supported_federal):
            credit = book.value("tariff.dbst.child_credit", "DBST") * (children_federal + supported_federal)
            reduced = fed - credit
            fed = max(Decimal(0), reduced)
            if reduced < 0:
                slope = Decimal(0)    # the child credit has wiped out the tax: one more franc of income costs nothing yet
        out["federal_tax"] = fed
        if warning := federal_warning(book, fed):
            out["federal_warning"] = warning
        out["marginal_rate_federal"] = slope
    except NeedsInput as exc:
        out["blocked"].append(f"federal tax {CANNOT}: {exc}")
    if out["cantonal_municipal_tax"] is not None and out["federal_tax"] is not None:
        out["total_tax"] = out["cantonal_municipal_tax"] + out["federal_tax"]
        out["marginal_rate_total"] = out["marginal_rate_cantonal_municipal"] + out["marginal_rate_federal"]
    out["status"] = "ok" if not out["blocked"] else ("partial" if out["federal_tax"] is not None or out["cantonal_municipal_tax"] is not None else CANNOT)
    out["claims_used"] = list(book.used)
    out["label"] = book.label      # after use: provisional if any claim file used is a candidate
    return out


def estimate_wealth_tax(*, taxable_wealth: Any, marital: str = "single", book: ClaimBook | None = None) -> dict:
    """Cantonal wealth tax (state part only).

    The pinned sources give the tariff and the Staatssteuerfuss (percent of the basic tax). They do not
    say that the municipal and church rates also apply to wealth, so that part is "cannot quantify yet".
    """
    book = book or default_book()
    if not book.figures_allowed:
        raise MissingClaim("year pack")
    tariff = _tariff(marital)
    wealth = dec(taxable_wealth, "taxable wealth")
    basic, margin = zh_basic_wealth_tax(wealth, tariff, book)
    state = basic * book.value("tax.zh.state_multiplier", "ZH") / HUNDRED
    return {"year": book.year, "tariff": tariff, "label": book.label, "basic_tax_cantonal": basic, "state_tax": state,
            "marginal_permille_basic": margin, "municipal_and_church_wealth_tax": None,
            "blocked": [f"municipal and church share of the wealth tax {CANNOT}: the pinned sources do not state it"],
            "status": "partial", "claims_used": list(book.used)}
