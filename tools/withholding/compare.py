"""Stay taxed at source, or ask for an ordinary assessment (voluntary NOV)? Plus the correction alternative.

The withheld tax comes from the employer's statement. Only when the statement lacks it, and the tariff code and gross
pay are known, it is estimated from the pinned Zürich tariff (``tools.withholding.tariff``) and labelled an estimate.
The ordinary tax is estimated with ``tools.tax_estimate`` on the salary after the deductions the taxpayer can prove.
Positive "tax effect" means less tax than staying at source. Result shape as in the G9 comparisons.

Part year: the ordinary tax is an interpreted estimate. The rate is that of the income scaled to twelve months, applied
to the income actually earned (Wegleitung, p. 7); the deductions are scaled the same way. Not modelled (result is then
"cannot quantify yet", never a guess): the municipal and church share of the wealth tax, a part year for a couple, other
income in a part year, and a correction amount without a tariff code and gross pay.
"""
from __future__ import annotations

from calendar import monthrange
from decimal import Decimal
from typing import Any, Mapping, Sequence

from tools import tax_estimate
from tools.comparisons._core import CANNOT, FED, ZH, ClaimBook, MissingClaim, NeedsInput, Option, Result, chf, dec
from tools.comparisons.deductions import check_two_earner_deduction

from .book import load_book
from .routes import _date, _request_deadline
from .tariff import correction_effect, estimate_withholding, suggest_code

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


def _comparison_period(year, facts, part_year, months, arrived, origin):
    """Resolve Swiss liability separately from the months of pay used by the monthly tariff."""
    pending = [key.replace("_", " ") for key in ("arrival_date", "departure_date")
               if facts.get(key + "_status") == "pending"]
    if pending:
        raise NeedsInput("please confirm your " + " and ".join(pending) + " before I compare the tax")
    try:
        arrival = _date(facts.get("arrival_date"))
        departure = _date(facts.get("departure_date"))
        deregistered = _date(facts.get("deregistered_date"))
    except ValueError as exc:
        raise NeedsInput("valid arrival and departure dates") from exc
    later_departure = departure and departure.year > year
    if arrival and arrival.year != year:
        arrival = None
    if departure and departure.year != year:
        departure = None
    if deregistered and deregistered.year == year and not departure:
        raise NeedsInput("your departure date. The date you deregistered alone does not establish your period of residence")
    if origin and facts.get("arrival_from") and origin != facts["arrival_from"]:
        raise NeedsInput("whether you arrived from abroad or another canton, as the answers differ")
    origin = origin or facts.get("arrival_from")
    if arrived is False and (arrival or origin):
        raise NeedsInput("whether you arrived during the tax year, as the answers differ")
    arrived = bool(arrived or arrival or origin)
    if arrived and origin not in ("abroad", "canton"):
        raise NeedsInput("whether you moved to Zürich from abroad or from another canton")
    if ((facts.get("arrival_date_status") == "not applicable" and (arrival or origin == "abroad"))
            or (facts.get("departure_date_status") == "not applicable" and departure)):
        raise NeedsInput("which Swiss arrival or departure dates apply, as the answers differ")
    if facts.get("cross_border_move") is False and (departure or origin == "abroad"):
        raise NeedsInput("whether you moved into or out of Switzerland during the year, as the answers differ")
    if facts.get("cross_border_move") is True and not (arrival or departure or origin == "abroad"):
        raise NeedsInput("your arrival or departure date for the cross-border move during the tax year")
    if arrival and departure and departure < arrival:
        raise NeedsInput("the dates of your stay, as departure is before arrival")
    if months is not None and facts.get("months_liable") not in (None, months):
        raise NeedsInput("the number of months of Swiss tax liability, as the answers differ")
    months = months if months is not None else facts.get("months_liable")
    paid = facts.get("months_withheld")
    for count in (months, paid):
        if count is not None and (type(count) is not int or not 1 <= count <= 12):
            raise NeedsInput("whole numbers of months for Swiss tax liability and withholding (1 to 12)")

    # W25 pp. 5 and 7. A cantonal move alone does not shorten Swiss liability.
    if origin == "canton" and not departure:
        if arrival and (part_year is True or months not in (None, 12)):
            raise NeedsInput("whether you also moved across the Swiss border. A move between cantons alone covers the full year")
        return False, 12, paid or months or 12, arrived, origin
    if origin == "canton" and departure:
        raise NeedsInput("the tax office's allocation for a move between cantons followed by departure abroad")
    if origin == "abroad" and departure and not arrival:
        raise NeedsInput("your arrival date in Switzerland so I can check the months before you left")
    if arrival or departure:
        if (arrival and arrival.day != 1) or (departure and departure.day != monthrange(year, departure.month)[1]):
            raise NeedsInput("the tax office's calculation for a partial month of residence. The guide does not specify the day conversion")
        span = (departure.month if departure else 12) - (arrival.month if arrival else 1) + 1
        if months is not None and months != span:
            raise NeedsInput(f"the months of Swiss tax liability. Your dates cover {span} months but you gave {months}")
        months = span
    no_exit = later_departure or facts.get("departure_date_status") == "not applicable"
    if not arrived and no_exit and (part_year is True or (months and months < 12)):
        raise NeedsInput("when your Swiss tax liability began, since you did not leave during this tax year")
    short = bool((origin == "abroad" and not arrival) or (months and months < 12))
    if (part_year is False or facts.get("cross_border_move") is False) and short:
        raise NeedsInput("whether you were liable for only part of the year, as the dates or months contradict a full year")
    short = short or part_year is True
    if short and (months is None or months == 12):
        raise NeedsInput("the number of months of Swiss tax liability for your part year")
    return short, months or 12, paid or months or 12, arrived, origin


def compare_voluntary_nov(*, net_salary, withheld_tax=None, deductions: Sequence[Mapping] = (), marital: str = "single",
                          municipality: Any = None, church: str = "none", area: int | None = None,
                          children_federal: int = 0, other_income=0, wealth=0, spouse_net_salary=0,
                          spouse_withheld_tax=0, spouse_earns: bool | None = None, part_year: bool | None = None,
                          tariff_mismatch: Sequence[str] = (), months_liable: int | None = None, entry_exit_days: int | None = None, one_off_pay=0,
                          thirteenth: Mapping | None = None, arrived_in_year: bool | None = None, arrival_from: str | None = None,
                          tariff_code: str | None = None, correct_code: str | None = None, gross_salary=None,
                          facts: Mapping[str, Any] | None = None, book: ClaimBook | None = None) -> Result:
    """Options: ``stay`` (tax at source), ``voluntary_nov`` (ordinary assessment), ``tariff_correction`` (fix the code).

    ``tariff_code`` and ``gross_salary`` (gross pay in the year, before deductions) let the tool estimate the tax at
    source when ``withheld_tax`` is missing, and the effect of a corrected code (``correct_code``, or the code the
    ``facts`` point to). Full calendar months of liability can come from the dates or ``months_liable``; ``entry_exit_days`` (days in the entry or exit month) and ``one_off_pay`` refine the tariff estimate. For a 13th salary pass ``thirteenth`` as in ``estimate_withholding``."""
    title = "Stay taxed at source or ask for an ordinary assessment?"
    book = (book or load_book()).fresh()
    try:
        if not book.figures_allowed:
            raise MissingClaim("year pack")
        part_year, months_liable, paid_months, arrived_in_year, arrival_from = _comparison_period(
            book.year, facts or {}, part_year, months_liable, arrived_in_year, arrival_from)
        estimating = withheld_tax is None or (tariff_code and gross_salary is not None)
        if part_year and estimating and facts and facts.get("gross_irregular") and not dec(one_off_pay, "one-off pay"):
            raise NeedsInput("the one-off payment included in gross pay or the actual withholding statement")
        if paid_months > months_liable and estimating:
            raise NeedsInput("please check the months of withholding, which exceed the months of Swiss liability")
        estimated_withheld = None
        if withheld_tax is None:
            if not (tariff_code and gross_salary is not None):
                raise NeedsInput("the tax withheld from your payslip or wage statement (or your tariff code and gross pay, so we can estimate it)")
            estimated_withheld = estimate_withholding(book, tariff_code, gross_salary, months=paid_months,
                                                       partial_days=entry_exit_days, one_off=one_off_pay, thirteenth=thirteenth)
            withheld_tax = estimated_withheld.amount
        res = _compare(book, title, dec(net_salary, "net salary"), dec(withheld_tax, "withheld tax"), deductions, marital,
                       municipality, church, area, children_federal, dec(other_income, "income outside the salary"),
                       dec(wealth, "wealth"), dec(spouse_net_salary, "spouse net salary"),
                       dec(spouse_withheld_tax, "spouse withheld tax"), spouse_earns, part_year, tariff_mismatch, months_liable,
                       tariff_code, correct_code, gross_salary, facts, estimated_withheld, entry_exit_days, one_off_pay,
                       arrived_in_year, arrival_from, thirteenth, paid_months=paid_months)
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
             wealth, spouse_net, spouse_withheld, spouse_earns, part_year, mismatch, months, tariff_code, correct_code, gross,
             facts, estimated_withheld, entry_exit_days=None, one_off_pay=0, arrived_in_year=False, arrival_from=None, thirteenth=None, *, paid_months) -> Result:
    if net <= 0:
        raise NeedsInput("net salary must be above zero")
    if withheld < 0:
        raise NeedsInput("withheld tax cannot be negative")
    if marital == "married" and spouse_earns is None:
        raise NeedsInput("whether your spouse also earns an income (a couple must ask together)")
    binding = _binding_text(book)
    book.claim("wh.nov.voluntary.deadline")
    book.claim("wh.recalc.zh_deadline")
    _, voluntary = _request_deadline(book, book.year, voluntary_facts=facts or {})
    _, correction = _request_deadline(book, book.year)
    binding += f" Voluntary ordinary assessment deadline: {voluntary} Tariff correction deadline: {correction}."
    target = correct_code or (suggest_code(facts) if facts else None)
    same = bool(tariff_code and target) and target.upper().replace(" ", "") == tariff_code.upper().replace(" ", "")
    fix = None
    if tariff_code and target and gross is not None and not same:
        fix = correction_effect(book, tariff_code, target, gross, months=paid_months,
                                partial_days=entry_exit_days, one_off=one_off_pay, thirteenth=thirteenth)
    arrival_notes: list[str] = []
    if arrived_in_year:
        if arrival_from == "canton":
            # Zürich taxes the whole year (Wegleitung p. 5): no part-year scaling; the income of the whole year counts
            book.claim("wh.part_year.arrival_from_canton_whole_year")
            book.claim("wh.part_year.arrival_from_canton_declare_whole_income")
            arrival_notes.append("You moved to Zürich from another canton, so Zürich taxes the whole of the year and the income of the whole year "
                                 "counts, including the time in your former canton. The tax withheld only covers the months in Zürich.")
        else:
            book.claim("wh.part_year.arrival_income_from_arrival")
    claims_c = sum((dec(d["cantonal"], "deduction") for d in deductions), ZERO)
    claims_f = sum((dec(d["federal"], "deduction") for d in deductions), ZERO)
    scale = Decimal(1)  # actual income = annualised income x months / 12
    if part_year:
        if marital == "married" or spouse_net > 0:
            raise NeedsInput("a part year for a couple cannot be quantified yet; ask the tax office or an advisor")
        if other > 0:
            raise NeedsInput("income outside your salary in a part year cannot be quantified yet (it may be one-off)")
        book.claim("wh.part_year.annualise_for_rate")
        book.claim("wh.part_year.irregular_not_annualised")
        if dec(one_off_pay, "one-off pay") or (facts and facts.get("gross_irregular")):
            # Gross tariff inputs cannot tell us how much of the net salary is irregular.
            reason = ("The guide (p. 7) excludes irregular income from annualisation. Please ask the tax office for "
                      "the rate calculation for your regular and one-off net pay before choosing an assessment.")
            estimate = estimated_withheld or (fix and fix["correct"])
            if estimate:
                reason += " " + " ".join(estimate.notes)
            return VoluntaryResult("voluntary_nov", title, "partial", reason=reason, binding=binding,
                                   tax_by_option={"stay": withheld, "voluntary_nov": None,
                                                  "tariff_correction": withheld - fix["refund"] if fix else None})
        scale = Decimal(months) / 12
    married = marital == "married"
    extra_c = extra_f = ZERO
    if married and spouse_earns and spouse_net > 0:
        # the two-earner deduction is part of the ordinary assessment of a couple with two incomes
        two = check_two_earner_deduction(spouse_a={"earned_income": net}, spouse_b={"earned_income": spouse_net}, book=book)
        if two.status == "ok":
            extra_c, extra_f = two.options[0].deduction_cantonal, two.options[0].deduction_federal
    income_c = max(ZERO, net + spouse_net + other - claims_c - extra_c) / scale
    income_f = max(ZERO, net + spouse_net + other - claims_f - extra_f) / scale
    est = tax_estimate.estimate_income_tax(taxable_income_cantonal=income_c, taxable_income_federal=income_f, marital=marital,
                                           municipality=municipality, church=church, area=area,
                                           children_federal=children_federal, book=book)
    book.flag("wh.params.flat_deductions_in_tariff")
    book.flag("wh.nov.voluntary.purpose_deductions")
    withheld_all = withheld + spouse_withheld
    notes: list[str] = list(arrival_notes)
    wealth_state = None
    if wealth > 0:
        w = tax_estimate.estimate_wealth_tax(taxable_wealth=wealth, marital=marital, book=book)
        wealth_state = w["state_tax"] * scale
        notes.append(f"Your wealth is taxed in an ordinary assessment; the canton's share alone is about {chf(wealth_state)} and the "
                     "municipal and church share cannot be quantified yet.")
        book.claim("wh.nov.mandatory.whole_income_and_wealth")
    if est["total_tax"] is None:
        reason = "The ordinary tax cannot be calculated yet: " + "; ".join(est["blocked"])
        return VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=est["blocked"])
    ordinary = est["total_tax"] * scale + (wealth_state or ZERO)
    if part_year:
        duration = "1 month" if months == 1 else f"{months} months"
        notes.append(f"Because your Swiss tax liability lasted {duration}, we scaled regular pay and recurring deductions to twelve months "
                     "to find the rate for actual income. This estimate is our reading of the Wegleitung (p. 7). The tax office does the final calculation.")
        if wealth > 0:
            book.claim("wh.part_year.wealth_by_duration")
    if estimated_withheld is not None:
        notes.append(f"The tax withheld ({chf(withheld)}) is an estimate from the tariff for code {estimated_withheld.code}, because your "
                     "statement did not give it. " + " ".join(estimated_withheld.notes))
    effect = withheld_all - ordinary
    stay_opt = Option("stay", "Stay taxed at source", None, None,
                      {"cantonal_municipal": None, "federal": None, "total": ZERO, "note": f"tax at source {chf(withheld_all)}"},
                      f"Tax withheld {chf(withheld_all)}; nothing to file.")
    nov_opt = Option("voluntary_nov", "Ask for an ordinary assessment", claims_c + extra_c, claims_f + extra_f,
                     {"cantonal_municipal": None, "federal": None, "total": effect,
                      "note": f"estimated ordinary tax {chf(ordinary)} against {chf(withheld_all)} withheld"},
                     "You file a full tax return with proof for every deduction.")
    corr_note = "A recalculation fixes the code (children, church, marital status) or wrong income figures but cannot add deductions."
    corr_total, corr_text = None, f"tax effect {CANNOT}"
    if fix is not None:
        corr_total = fix["refund"]
        corr_text = (f"estimated {chf(abs(corr_total))} {'less' if corr_total >= 0 else 'more'} tax at source with code "
                     f"{fix['correct'].code} instead of {fix['applied'].code}")
        corr_note += (f" With code {fix['correct'].code} instead of {fix['applied'].code} the tax at source would be about "
                      f"{chf(fix['correct'].amount)} instead of {chf(fix['applied'].amount)}: an estimate of "
                      f"{chf(abs(corr_total))} {'refunded' if corr_total >= 0 else 'still to pay'}.")
        if estimated_withheld is None:
            corr_note += " " + " ".join(fix["correct"].notes)
    elif same:
        corr_note += " Your code matches your facts, so a correction would change nothing."
    else:
        corr_note += " The amount cannot be quantified yet: we need your tariff code, the code your facts point to, and your gross pay."
    if mismatch:
        corr_note = "Your code may be wrong (" + "; ".join(mismatch) + "). " + corr_note
    corr_opt = Option("tariff_correction", "Ask to correct the deduction code (recalculation)", None, None,
                      {"cantonal_municipal": None, "federal": None, "total": corr_total, "note": corr_text}, corr_note)
    for claim_id in ("wh.recalc.no_extra_deductions", "wh.recalc.deadline"):
        book.claim(claim_id)
    options = [stay_opt, nov_opt, corr_opt]
    tax_by = {"stay": withheld_all, "voluntary_nov": ordinary,
              "tariff_correction": None if corr_total is None else withheld_all - corr_total}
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
    if notes:
        reason += " " + " ".join(notes)
    return VoluntaryResult("voluntary_nov", title, status, options, pick, reason, binding=binding, tax_by_option=tax_by)


__all__ = ["compare_voluntary_nov", "standard_deductions", "item", "VoluntaryResult"]
