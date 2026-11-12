"""Stay taxed at source, or ask for an ordinary assessment (voluntary NOV)? Plus the correction alternative.

The withheld tax comes from the employer's statement (no withholding tariff is pinned, so it is never recomputed).
The ordinary tax is estimated with ``tools.tax_estimate`` on the salary after the deductions the taxpayer can prove.
Positive "tax effect" means less tax than staying at source. Result shape as in the G9 comparisons.

Not modelled (result is then "cannot quantify yet", never a guess): part-year liability (the pinned texts name the
annualisation for the rate but not the full computation), the municipal and church share of the wealth tax,
and the tariff recalculation amount.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from tools import tax_estimate
from tools.comparisons._core import CANNOT, FED, ZH, ClaimBook, MissingClaim, NeedsInput, Option, Result, chf, dec
from tools.comparisons.deductions import check_two_earner_deduction

from .book import load_book

ZERO = Decimal(0)
BINDING_CLAIMS = ("wh.nov.voluntary.irrevocable", "wh.nov.voluntary.binds_later_years", "wh.nov.voluntary.late_request_final")


class VoluntaryResult(Result):
    """A Result that also states the binding of a request, with its source claims."""

    def __init__(self, *args, binding: str = "", tax_by_option: dict | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.binding = binding
        self.tax_by_option = tax_by_option or {}

    def to_dict(self) -> dict:
        data = super().to_dict()
        data["binding"] = self.binding
        data["tax_by_option_chf"] = {k: (None if v is None else str(dec(v, "x").quantize(Decimal("0.01"))))
                                     for k, v in self.tax_by_option.items()}
        return data

    def text(self) -> str:
        base = super().text()
        return base + ("\n" + self.binding if self.binding and self.status != CANNOT else "")


def item(item_id: str, label: str, cantonal, federal=None) -> dict:
    """One proven deduction for the comparison (CHF per year)."""
    c = dec(cantonal, label)
    return {"id": item_id, "label": label, "cantonal": c, "federal": c if federal is None else dec(federal, label)}


def standard_deductions(book: ClaimBook, *, net_salary, spouse_net_salary=0, married: bool = False, children: int = 0,
                        has_pension_fund: bool = True, insurance_paid=0, pillar_3a_paid=0, commute_cost=0,
                        meals_cost=0, other_items: Sequence[dict] = ()) -> list[dict]:
    """The deductions the ordinary assessment gives from the official claims, plus items proven by the taxpayer.

    Professional costs: flat 3% of net salary (claim limits) per earning person, plus commute (capped) and meals as proven.
    Insurance premiums: paid amount up to the cap (pension fund member or not, married or not, plus per child).
    Children: the child deduction per child. Married: the federal married deduction. Pillar 3a: paid, up to the cap.
    """
    out: list[dict] = []
    for who, salary in (("you", net_salary), ("your spouse", spouse_net_salary)):
        salary = dec(salary, "net salary")
        if salary <= 0:
            continue
        flat = {j: min(max(salary * book.value("professional.other.rate", j), book.value("professional.other.minimum", j)),
                       book.value("professional.other.maximum", j)) for j in (ZH, FED)}
        out.append(item(f"professional_flat_{'own' if who == 'you' else 'spouse'}",
                        f"Other professional costs, flat amount ({who})", flat[ZH], flat[FED]))
    commute = dec(commute_cost, "commute")
    if commute > 0:
        out.append(item("commute", "Commute", min(commute, book.value("commute.cap.zh", ZH)),
                        min(commute, book.value("commute.cap.dbst", FED))))
    meals = dec(meals_cost, "meals")
    if meals > 0:
        out.append(item("meals", "Meals away from home", meals))
    paid = dec(insurance_paid, "insurance premiums")
    if paid > 0:
        group = "married" if married else "other"
        kind = "covered" if has_pension_fund else "uncovered"
        caps = {j: book.value(f"insurance.{group}.{kind}.{'zh' if j == ZH else 'dbst'}", j)
                + children * book.value(f"insurance.dependent_increment.{'zh' if j == ZH else 'dbst'}", j) for j in (ZH, FED)}
        out.append(item("insurance", "Insurance premiums and savings interest", min(paid, caps[ZH]), min(paid, caps[FED])))
    if children:
        out.append(item("children", f"Child deduction ({children})", book.value("child.full.zh", ZH) * children,
                        book.value("child.full.dbst", FED) * children))
    if married:
        out.append(item("married", "Married deduction (federal tax only)", ZERO, book.value("spouse.social.dbst", FED)))
    a3 = dec(pillar_3a_paid, "pillar 3a")
    if a3 > 0:
        if not has_pension_fund:
            raise NeedsInput("pillar 3a without a pension fund depends on your earned income; add it as a separate proven amount")
        cap = book.value("pillar3a.covered.maximum")
        out.append(item("pillar_3a", "Pillar 3a payments", min(a3, cap)))
    out.extend(dict(i) for i in other_items)
    return out


def _binding_text(book: ClaimBook) -> str:
    for claim_id in BINDING_CLAIMS:
        book.claim(claim_id)
    return ("If you ask for the ordinary assessment, you cannot take the request back, and the tax office then assesses you in the "
            "ordinary way every following year until you are no longer taxed at source. If you ask too late, the tax at source "
            "stays final for that year (Zürcher Steuerbuch Nr. 87.3, Rz 15).")


def compare_voluntary_nov(*, net_salary, withheld_tax, deductions: Sequence[Mapping] = (), marital: str = "single",
                          municipality: Any = None, church: str = "none", area: int | None = None,
                          children_federal: int = 0, other_income=0, wealth=0, spouse_net_salary=0,
                          spouse_withheld_tax=0, spouse_earns: bool | None = None, part_year: bool = False,
                          tariff_mismatch: Sequence[str] = (), book: ClaimBook | None = None) -> Result:
    """Options: ``stay`` (tax at source), ``voluntary_nov`` (ordinary assessment), ``tariff_correction`` (fix the code)."""
    title = "Stay taxed at source or ask for an ordinary assessment?"
    book = (book or load_book()).fresh()
    try:
        if not book.figures_allowed:
            raise MissingClaim("year pack")
        res = _compare(book, title, dec(net_salary, "net salary"), dec(withheld_tax, "withheld tax"), deductions, marital,
                       municipality, church, area, children_federal, dec(other_income, "income outside the salary"),
                       dec(wealth, "wealth"), dec(spouse_net_salary, "spouse net salary"),
                       dec(spouse_withheld_tax, "spouse withheld tax"), spouse_earns, part_year, tariff_mismatch)
    except MissingClaim as exc:
        reason = book.provisional_note if not book.figures_allowed else \
            f"The official rules for this are not in our {book.year} rule set yet (missing: {exc}), so no amount is given."
        res = VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=[reason])
    except NeedsInput as exc:
        reason = f"A fact is missing or unclear: {exc}."
        res = VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=[reason])
    res.claims_used = list(book.used)
    res.label = book.label
    res.sources_verified = book.verified
    return res


def _compare(book, title, net, withheld, deductions, marital, municipality, church, area, children_federal, other,
             wealth, spouse_net, spouse_withheld, spouse_earns, part_year, mismatch) -> Result:
    if net <= 0:
        raise NeedsInput("net salary must be above zero")
    if withheld < 0:
        raise NeedsInput("withheld tax cannot be negative")
    if marital == "married" and spouse_earns is None:
        raise NeedsInput("whether your spouse also earns an income (a couple must ask together)")
    if part_year:
        reason = ("You were taxed at source for only part of the year. The official texts describe how the rate is set for a part year, "
                  "but not the full computation, so no amount is given. Ask the tax office or an advisor.")
        book.claim("wh.part_year.annualise_for_rate")
        return VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=[reason])
    claims_c = sum((dec(d["cantonal"], "deduction") for d in deductions), ZERO)
    claims_f = sum((dec(d["federal"], "deduction") for d in deductions), ZERO)
    married = marital == "married"
    extra_c = extra_f = ZERO
    if married and spouse_earns and spouse_net > 0:
        # the two-earner deduction is part of the ordinary assessment of a couple with two incomes
        two = check_two_earner_deduction(spouse_a={"earned_income": net}, spouse_b={"earned_income": spouse_net}, book=book)
        if two.status == "ok":
            extra_c, extra_f = two.options[0].deduction_cantonal, two.options[0].deduction_federal
    income_c = max(ZERO, net + spouse_net + other - claims_c - extra_c)
    income_f = max(ZERO, net + spouse_net + other - claims_f - extra_f)
    est = tax_estimate.estimate_income_tax(taxable_income_cantonal=income_c, taxable_income_federal=income_f, marital=marital,
                                           municipality=municipality, church=church, area=area,
                                           children_federal=children_federal, book=book)
    book.flag("wh.params.flat_deductions_in_tariff")
    book.flag("wh.nov.voluntary.purpose_deductions")
    withheld_all = withheld + spouse_withheld
    notes: list[str] = []
    wealth_state = None
    if wealth > 0:
        w = tax_estimate.estimate_wealth_tax(taxable_wealth=wealth, marital=marital, book=book)
        wealth_state = w["state_tax"]
        notes.append(f"Your wealth is taxed in an ordinary assessment; the canton's share alone is about {chf(wealth_state)} and the "
                     "municipal and church share cannot be quantified yet.")
        book.claim("wh.nov.mandatory.whole_income_and_wealth")
    if est["total_tax"] is None:
        reason = "The ordinary tax cannot be calculated yet: " + "; ".join(est["blocked"])
        return VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=est["blocked"])
    ordinary = est["total_tax"] + (wealth_state or ZERO)
    effect = withheld_all - ordinary
    stay_opt = Option("stay", "Stay taxed at source", None, None,
                      {"cantonal_municipal": None, "federal": None, "total": ZERO, "note": f"tax at source {chf(withheld_all)}"},
                      f"Tax withheld {chf(withheld_all)}; nothing to file.")
    nov_opt = Option("voluntary_nov", "Ask for an ordinary assessment", claims_c + extra_c, claims_f + extra_f,
                     {"cantonal_municipal": None, "federal": None, "total": effect,
                      "note": f"estimated ordinary tax {chf(ordinary)} against {chf(withheld_all)} withheld"},
                     "You file a full tax return with proof for every deduction.")
    corr_note = ("A recalculation fixes the code (children, church, marital status) or wrong income figures but cannot add deductions; "
                 "the amount cannot be quantified yet because no withholding tariff is pinned.")
    if mismatch:
        corr_note = "Your code may be wrong (" + "; ".join(mismatch) + "). " + corr_note
    corr_opt = Option("tariff_correction", "Ask to correct the deduction code (recalculation)", None, None,
                      {"cantonal_municipal": None, "federal": None, "total": None, "note": f"tax effect {CANNOT}"}, corr_note)
    for claim_id in ("wh.recalc.no_extra_deductions", "wh.recalc.deadline"):
        book.claim(claim_id)
    binding = _binding_text(book)
    options = [stay_opt, nov_opt, corr_opt]
    tax_by = {"stay": withheld_all, "voluntary_nov": ordinary, "tariff_correction": None}
    # without the municipal wealth share the cost of an ordinary assessment is understated
    if wealth > 0:
        status, pick = "partial", None
        reason = (f"Your estimated ordinary tax is {chf(ordinary)} plus the municipal wealth share we cannot quantify, against "
                  f"{chf(withheld_all)} withheld, so I cannot name a winner.")
    elif effect > 0:
        status, pick = "ok", "voluntary_nov"
        reason = (f"With your deductions the ordinary tax is about {chf(ordinary)}, which is {chf(effect)} less than the "
                  f"{chf(withheld_all)} withheld. The saving only counts if the request is on time and every deduction is proven.")
    elif effect == 0:
        status, pick = "ok", "stay"
        reason = "The two routes cost about the same, so staying at source is simpler and does not bind later years."
    else:
        status, pick = "ok", "stay"
        mult = book.value("wh.params.municipal_avg_church" if church not in ("none", None, "") else "wh.params.municipal_avg_no_church")
        reason = (f"An ordinary assessment would cost about {chf(-effect)} more: the ordinary tax is about {chf(ordinary)} against "
                  f"{chf(withheld_all)} withheld. Your deductions are not enough, and your own municipal tax rate is applied instead "
                  f"of the average of {mult}% built into the withholding tariff. Asking would also bind the following years.")
        book.claim("wh.params.professional_pct")
    if other > 0:
        notes.append(f"Income outside your salary of {chf(other)} is included in the ordinary tax.")
    if notes and status == "ok":
        reason += " " + " ".join(notes)
    return VoluntaryResult("voluntary_nov", title, status, options, pick, reason, binding=binding, tax_by_option=tax_by)


__all__ = ["compare_voluntary_nov", "standard_deductions", "item", "VoluntaryResult"]
