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
from .routes import GROSS_CHECKS, _date, _request_deadline, other_income_warning
from .tariff import correction_effect, estimate_withholding, suggest_code, tariff_questions, tariff_uncertainty

ZERO = Decimal(0)
REQUEST_MARGIN = Decimal(100)  # Our caution when comparing estimates, not a tax rule.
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
        return base + ("\n" + self.binding if self.binding else "")


def item(item_id: str, label: str, cantonal, federal=None, *, recurring: bool | None = None) -> dict:
    """One proven deduction for the comparison (CHF for the actual period)."""
    c = dec(cantonal, label)
    return {"id": item_id, "recurring": recurring, "label": label, "cantonal": c, "federal": c if federal is None else dec(federal, label)}


def standard_deductions(book: ClaimBook, *, net_salary, spouse_net_salary=0, married: bool = False, children: int = 0,
                        has_pension_fund: bool = True, insurance_paid=0, pillar_3a_paid=0, commute_cost=0,
                        pension_contributions=None, subsidy_remaining=None, half_children=0, supported_zh=0, supported_federal=0,
                        meals_cost=0, months_liable: int = 12, other_items: Sequence[dict] = ()) -> list[dict]:
    """The deductions the ordinary assessment gives from the official claims, plus items proven by the taxpayer.

    Professional costs: flat 3% of net salary (claim limits) per earning person, plus commute (capped) and meals as proven.
    Insurance premiums: paid amount up to the cap (actual pillar 2 or 3a contributions, family status and eligible shares).
    Children: the child deduction per child. Married: the federal married deduction. Pillar 3a: paid, up to the cap.
    """
    if type(months_liable) is not int or not 1 <= months_liable <= 12:
        raise NeedsInput("how many months you lived in Switzerland (1 to 12)")
    share = Decimal(months_liable) / 12
    out: list[dict] = []
    for who, salary in (("you", net_salary), ("your spouse", spouse_net_salary)):
        salary = dec(salary, "net salary")
        if salary <= 0:
            continue
        flat = {j: min(max(salary / share * book.value("professional.other.rate", j), book.value("professional.other.minimum", j)),
                       book.value("professional.other.maximum", j)) * share for j in (ZH, FED)}
        out.append(item(f"professional_flat_{'own' if who == 'you' else 'spouse'}",
                        f"Other professional costs, flat amount ({who})", flat[ZH], flat[FED]))
    commute = dec(commute_cost, "commute")
    if commute > 0:
        out.append(item("commute", "Commute", min(commute, book.value("commute.cap.zh", ZH) * share),
                        min(commute, book.value("commute.cap.dbst", FED) * share)))
    meals = dec(meals_cost, "meals")
    if meals > 0:
        out.append(item("meals", "Meals away from home", meals))
    if any(type(n) is not int or n < 0 for n in (children, half_children, supported_zh, supported_federal)):
        raise NeedsInput("confirmed numbers of full and half child allowances and eligible people supported for each tax")
    supported = {ZH: supported_zh, FED: supported_federal}
    paid = dec(insurance_paid, "insurance premiums")
    a3 = dec(pillar_3a_paid, "pillar 3a")
    if paid > 0:
        group = "married" if married else "other"
        paid = max(ZERO, paid - dec(subsidy_remaining, "premium subsidy still to subtract (zero if already net)"))
        if not a3 and type(pension_contributions) is not bool:
            raise NeedsInput("whether you or your employer contributed to pillar 2 or 3a")
        kind = "covered" if pension_contributions or a3 else "uncovered"
        shares = Decimal(children) + Decimal(half_children) / 2
        caps = {j: book.value(f"insurance.{group}.{kind}.{'zh' if j == ZH else 'dbst'}", j)
                + (shares + supported[j]) * book.value(f"insurance.dependent_increment.{'zh' if j == ZH else 'dbst'}", j) for j in (ZH, FED)}
        out.append(item("insurance", "Insurance premiums and savings interest", min(paid, caps[ZH] * share), min(paid, caps[FED] * share)))
    if children:
        out.append(item("children", f"Child deduction ({children})", book.value("child.full.zh", ZH) * children * share,
                        book.value("child.full.dbst", FED) * children * share))
    if half_children:
        out.append(item("half_children", "Half child allowances", book.value("child.half.zh", ZH) * half_children * share,
                        book.value("child.half.dbst", FED) * half_children * share))
    if supported_zh or supported_federal:
        out.append(item("support", "Support allowance", book.value("dependent.support.zh", ZH) * supported_zh * share,
                        book.value("dependent.support.dbst", FED) * supported_federal * share))
    if married:
        out.append(item("married", "Married deduction (federal tax only)", ZERO, book.value("spouse.social.dbst", FED) * share))
    for deduction in out:
        deduction.update(recurring=True, months_liable=months_liable)
    if a3 > 0:
        if not has_pension_fund:
            raise NeedsInput("pillar 3a without a pension fund depends on your earned income; add it as a separate proven amount")
        cap = book.value("pillar3a.covered.maximum")
        out.append(item("pillar_3a", "Pillar 3a payments", min(a3, cap)))
        out[-1]["months_liable"] = months_liable
    out.extend(dict(i) for i in other_items)
    return out


def _binding_text(book: ClaimBook) -> str:
    for claim_id in BINDING_CLAIMS:
        book.claim(claim_id)
    return ("If you ask for the ordinary assessment, you cannot take the request back. It binds you in later years. "
            "The tax office assesses you in the ordinary way every following year until you are no longer taxed at source. "
            "If you ask too late, the tax at source "
            "stays final for that year (Zürcher Steuerbuch Nr. 87.3, Rz 15).")


def _binding_with_dates(book, facts):
    binding = _binding_text(book)
    book.claim("wh.nov.voluntary.deadline")
    book.claim("wh.recalc.zh_deadline")
    try:
        _, voluntary = _request_deadline(book, book.year, voluntary_facts=facts or {})
    except ValueError as exc:
        raise NeedsInput("valid departure and deregistration dates") from exc
    _, correction = _request_deadline(book, book.year)
    binding += f" Voluntary ordinary assessment deadline: {voluntary} Tariff correction deadline: {correction}."
    return binding


class UnclearTariff(NeedsInput):
    """A complete question or referral to show without a missing-fact prefix."""


def _comparison_period(year, facts, part_year, months, arrived, origin, *, voluntary=True):
    """Resolve Swiss liability separately from the months of pay used by the monthly tariff."""
    event = facts.get("event")
    # W25 pp. 4–5: the assessment periods split regardless of withholding status.
    if event == "spouse_died":
        raise NeedsInput("the tax office's assessment of the periods before and after your spouse's death")
    issue = tariff_uncertainty(facts)
    if issue:
        raise UnclearTariff(issue)
    if event == "separated_or_divorced" and facts.get("permit") not in ("swiss_citizen", "permit_c"):
        if (facts.get("spouse_swiss_or_c")
                and facts.get("civil_status") in ("married", "registered_partnership") and facts.get("spouse_status") != "spouse_abroad"):
            if "living_separately" not in facts:
                raise NeedsInput("whether you are living separately despite being married")
            if facts["living_separately"] is not True:
                raise NeedsInput("the tax office's decision on the reported separation")
        if "previous_spouse_exempt" not in facts:
            raise NeedsInput("whether your spouse was Swiss or had a C permit and lived in Switzerland before the change")
        if facts["previous_spouse_exempt"] is None:
            raise NeedsInput("the tax office's decision on the previous exemption")
        if voluntary and facts["previous_spouse_exempt"]:
            raise NeedsInput("You must file an ordinary return after separation. A voluntary request is unnecessary")
        if facts.get("civil_status") in ("married", "registered_partnership"):
            raise NeedsInput("the assessment status for separated spouses from the tax office")
    if facts.get("confirm_residence_months"):
        raise NeedsInput("how many months you lived in Switzerland. If you lived here all year but worked only part of it, answer 12")
    pending = [key.replace("_", " ") for key in ("arrival_date", "departure_date")
               if facts.get(key + "_status") == "pending"
               and not (key == "departure_date" and facts.get("cross_border_move") is False)]
    if pending:
        question = "please confirm your " + " and ".join(pending) + " before I compare the tax"
        if "departure date" in pending:
            question += (f". If you still lived in Switzerland on 31 December {year}, say \"I'm staying\". "
                         "You can change this once you have a date")
        raise NeedsInput(question)
    try:
        arrival = _date(facts.get("arrival_date"))
        departure = _date(facts.get("departure_date"))
        deregistered = _date(facts.get("deregistered_date"))
    except ValueError as exc:
        raise NeedsInput("valid arrival and departure dates") from exc
    later_departure = departure and departure.year > year
    if arrival and arrival.year > year:
        raise NeedsInput("your arrival date, which falls after the year being compared")
    if arrival and arrival.year < year:
        arrival = None
        if (origin or facts.get("arrival_from")) == "abroad":
            facts = {**facts, "arrival_from": None}
            origin = arrived = None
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
        if arrival and (facts.get("cross_border_move") is True or part_year is True or months not in (None, 12)):
            raise NeedsInput("whether you also moved across the Swiss border. A move between cantons alone covers the full year")
        return False, 12, paid or months or 12, arrived, origin
    if origin == "canton" and departure:
        raise NeedsInput("You moved between cantons and then left Switzerland. Ask the tax office which income belongs to each period before sending a request")
    if origin == "abroad" and departure and not arrival:
        raise NeedsInput("your arrival date in Switzerland so I can check the months before you left")
    if arrival or departure:
        if (arrival and arrival.day != 1) or (departure and departure.day != monthrange(year, departure.month)[1]):
            raise NeedsInput("You lived here for only part of a month. The guide does not say how those days count, so I give no amount. Ask the tax office before sending a request")
        span = (departure.month if departure else 12) - (arrival.month if arrival else 1) + 1
        if months is not None and months != span:
            raise NeedsInput(f"the months of Swiss tax liability. Your dates cover {span} months but you gave {months}")
        months = span
    no_exit = later_departure or facts.get("departure_date_status") == "not applicable"
    if not arrived and no_exit and (part_year is True or (months and months < 12)):
        raise NeedsInput("when you began living here. If you lived here all year but worked only part of it, answer 12 months")
    short = bool((origin == "abroad" and not arrival) or (months and months < 12))
    if (part_year is False or facts.get("cross_border_move") is False) and short:
        raise NeedsInput("whether you were liable for only part of the year, as the dates or months contradict a full year. Count all months you lived here, even without work")
    short = short or part_year is True
    if short and (months is None or months == 12):
        raise NeedsInput("the number of months of Swiss tax liability for your part year")
    return short, months or 12, paid or months or 12, arrived, origin


def _filing_note(book, other_income, facts):
    """Keep the filing question visible even if a part-year comparison cannot quote tax."""
    reported = (facts or {}).get("other_income")
    try:
        other = dec(other_income)
    except NeedsInput:
        return ""
    try:
        reported = dec(reported) if reported is not None else None
    except NeedsInput:
        reported = None
    notes = []
    if reported is not None and reported != other:
        notes.append(f"Your other income differs between intake ({chf(reported)}) and this comparison ({chf(other)}). "
                     "Check both amounts against your statements before deciding.")
    if other or reported:
        try:
            limit = book.value("nov.other_income.threshold")
            _, deadline = _request_deadline(book, book.year)
        except MissingClaim:
            return " ".join(notes)
        notes.append(other_income_warning(limit, deadline, below_limit=max(other, reported or ZERO) < limit))
    return " ".join(notes)


def compare_voluntary_nov(*, net_salary, withheld_tax=None, deductions: Sequence[Mapping] = (), marital: str = "single",
                          municipality: Any = None, church: str = "none", area: int | None = None,
                          children_federal: int = 0, supported_federal: int = 0, other_income=0, wealth=0, spouse_net_salary=0,
                          spouse_withheld_tax=0, spouse_earns: bool | None = None, spouse_part_year: bool | None = None,
                          part_year: bool | None = None,
                          tariff_mismatch: Sequence[str] = (), months_liable: int | None = None, entry_exit_days: int | None = None, one_off_pay=0,
                          thirteenth: Mapping | None = None, arrived_in_year: bool | None = None, arrival_from: str | None = None,
                          tariff_code: str | None = None, correct_code: str | None = None, gross_salary=None,
                          facts: Mapping[str, Any] | None = None, book: ClaimBook | None = None) -> Result:
    """Options: ``stay`` (tax at source), ``voluntary_nov`` (ordinary assessment), ``tariff_correction`` (fix the code).

    ``tariff_code`` and ``gross_salary`` (gross pay in the year, before deductions) let the tool estimate the tax at
    source when ``withheld_tax`` is missing, and the effect of a corrected code (``correct_code``, or the code the
    ``facts`` point to). Full calendar months of liability can come from the dates or ``months_liable``; ``entry_exit_days`` (days in the entry or exit month) and ``one_off_pay`` refine the tariff estimate. For a 13th salary pass ``thirteenth`` as in ``estimate_withholding``."""
    title = "Stay taxed at source, correct the tariff or request an ordinary assessment?"
    book = (book or load_book()).fresh()
    binding = ""
    filing_note = _filing_note(book.fresh(), other_income, facts) if book.figures_allowed else ""
    try:
        if not book.figures_allowed:
            raise MissingClaim("year pack")
        binding = _binding_with_dates(book, facts)
        if facts and facts.get("payer_unasked"):
            raise NeedsInput("whether each employer is based in Switzerland or confirmed subject to Swiss withholding")
        if facts and facts.get("swiss_payer", True) is not True:
            raise NeedsInput("the tax office's confirmation of the employer's withholding duty")
        intake_code = (facts or {}).get("tariff_code")
        code_conflict = bool(intake_code and tariff_code and intake_code != tariff_code)
        if tariff_code and facts:
            if facts.get("tariff_code") and facts["tariff_code"] != tariff_code:
                issue = tariff_uncertainty(facts)
                if issue:
                    raise UnclearTariff(issue)
            facts = {**facts, "tariff_code": tariff_code}
        if tariff_code and facts and not correct_code and not tariff_uncertainty(facts):
            for question in tariff_questions(facts):
                binding += " " + question
        uncertain_pay = [label for key, label in GROSS_CHECKS.items() if facts and facts.get(key, True) is not True]
        if uncertain_pay:
            binding += " Check " + " and ".join(uncertain_pay) + " with payroll. Ask for correction via ZHServices by the tariff correction deadline."
            if any(facts.get(key) is False for key in GROSS_CHECKS):
                raise NeedsInput("corrected gross pay from payroll before comparing")
            if withheld_tax is None:
                raise NeedsInput("the tax actually withheld on your statement")
            gross_salary = None
        if facts and facts.get("civil_status") in ("married", "registered_partnership") and marital != "married":
            raise NeedsInput("please confirm the married tax tariff and your spouse's residence period")
        part_year, months_liable, paid_months, arrived_in_year, arrival_from = _comparison_period(
            book.year, facts or {}, part_year, months_liable, arrived_in_year, arrival_from)
        estimating = withheld_tax is None or (tariff_code and gross_salary is not None)
        if estimating and facts and facts.get("simple_rate", True) is not True:
            if withheld_tax is None:
                raise NeedsInput("the actual withholding statement for concurrent jobs or foreign pay")
            gross_salary = None
            estimating = False
            binding += " The statement covers withholding. A code correction needs confirmed monthly rate income."
        if part_year and estimating and facts and facts.get("gross_irregular") and not dec(one_off_pay, "one-off pay"):
            raise NeedsInput("the one-off payment included in gross pay or the actual withholding statement")
        if paid_months > months_liable:
            raise NeedsInput("please check the months of withholding, which exceed the months of Swiss liability")
        estimated_withheld = None
        if withheld_tax is None:
            if not (tariff_code and gross_salary is not None):
                raise NeedsInput("the tax withheld from your payslip or wage statement (or your tariff code and gross pay, so we can estimate it)")
            estimated_withheld = estimate_withholding(book, tariff_code, gross_salary, months=paid_months,
                                                       partial_days=entry_exit_days, one_off=one_off_pay, thirteenth=thirteenth)
            withheld_tax = estimated_withheld.amount
        res = _compare(book, title, dec(net_salary, "net salary"), dec(withheld_tax, "withheld tax"), deductions, marital,
                       municipality, church, area, children_federal, supported_federal, dec(other_income, "income outside the salary"),
                       dec(wealth, "wealth"), dec(spouse_net_salary, "spouse net salary"),
                       dec(spouse_withheld_tax, "spouse withheld tax"), spouse_earns, part_year, tariff_mismatch, months_liable,
                       tariff_code, correct_code, gross_salary, facts, estimated_withheld, entry_exit_days, one_off_pay,
                       arrived_in_year, arrival_from, thirteenth, paid_months=paid_months, spouse_part_year=spouse_part_year,
                       check_filing=bool(filing_note), code_conflict=code_conflict)
    except MissingClaim as exc:
        reason = book.provisional_note if not book.figures_allowed else \
            f"The official rules for this are not in our {book.year} rule set yet (missing: {exc}), so no amount is given."
        res = VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=[reason])
    except NeedsInput as exc:
        reason = str(exc) if isinstance(exc, UnclearTariff) else (
            f"{exc}." if str(exc).startswith("You ") else f"A fact is missing or unclear: {exc}.")
        res = VoluntaryResult("voluntary_nov", title, CANNOT, reason=reason, blocked=[reason])
    if filing_note:
        res.reason += " " + filing_note
    res.binding = binding
    res.claims_used = list(book.used)
    res.label = book.label
    res.sources_verified = book.verified
    return res


def _compare(book, title, net, withheld, deductions, marital, municipality, church, area, children_federal, supported_federal, other,
             wealth, spouse_net, spouse_withheld, spouse_earns, part_year, mismatch, months, tariff_code, correct_code, gross,
             facts, estimated_withheld, entry_exit_days=None, one_off_pay=0, arrived_in_year=False, arrival_from=None, thirteenth=None, *,
             paid_months, spouse_part_year, check_filing, code_conflict) -> Result:
    if net <= 0:
        raise NeedsInput("net salary must be above zero")
    if withheld < 0:
        raise NeedsInput("withheld tax cannot be negative")
    if marital == "married" and spouse_earns is None:
        raise NeedsInput("whether your spouse also earns an income (a couple must ask together)")
    if marital == "married":
        if spouse_part_year is None:
            raise NeedsInput("whether your spouse lived in Switzerland for the whole year")
        if spouse_part_year:
            raise NeedsInput("a part year for a couple cannot be quantified yet. Ask the tax office before sending a request")
    inferred = suggest_code(facts) if facts else None
    target = correct_code or inferred
    applied = tariff_code or (facts or {}).get("tariff_code")
    confirmed = (inferred is not None and applied is not None and inferred == applied.upper().replace(" ", "")
                 and not code_conflict and not mismatch and not tariff_questions(facts)
                 and facts.get("simple_rate", True) is True
                 and all(facts.get(key, True) is True for key in GROSS_CHECKS)
                 and (not correct_code or inferred == correct_code.upper().replace(" ", "")))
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
    for deduction in deductions:
        label = deduction.get("label", "Deduction")
        if deduction.get("months_liable", months) != months:
            raise NeedsInput(f"{label} must be recalculated for {months} months of residence")
        if part_year and deduction.get("recurring") is not True:
            raise NeedsInput(f"{label} may be a one-off payment. The guide does not scale one-off amounts up. "
                             "Ask the tax office for the rate before sending a request")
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
            return VoluntaryResult("voluntary_nov", title, "partial", reason=reason,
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
                                           children_federal=children_federal, supported_federal=supported_federal, book=book)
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
    if warning := tax_estimate.federal_warning(book.year, est["federal_tax"] * scale):
        notes.append(warning)
    if part_year:
        duration = "1 month" if months == 1 else f"{months} months"
        notes.append(f"Because your Swiss tax liability lasted {duration}, we scaled regular pay and recurring deductions to twelve months "
                     "to find the rate for actual income. Yearly fixed amounts and limits are proportional to the months in this estimate. "
                     "The guide does not specify this detail. This estimate is our reading of the Wegleitung (p. 7). The tax office does the final calculation.")
        if wealth > 0:
            book.claim("wh.part_year.wealth_by_duration")
    if estimated_withheld is not None:
        notes.append(f"The tax withheld ({chf(withheld)}) is an estimate from the tariff for code {estimated_withheld.code}, because your "
                     "statement did not give it. " + " ".join(estimated_withheld.notes))
    effect = withheld_all - ordinary
    stay_opt = Option("stay", "Stay taxed at source", None, None,
                      {"cantonal_municipal": None, "federal": None, "total": ZERO, "note": f"tax at source {chf(withheld_all)}"})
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
    elif confirmed:
        corr_note += " The code matches. Check taxable gross pay and the gross pay used for the rate separately."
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
    # Compare existing option totals. A recommendation never selects or approves an option.
    corrected = tax_by["tariff_correction"]
    status, pick = ("partial" if wealth > 0 else "ok"), None
    caution = f"We use a margin of {chf(REQUEST_MARGIN)} as a precaution. It is not an official figure."
    clarify = "Please clarify the code first with payroll or the tax office."
    irregular = (facts or {}).get("gross_irregular")
    unplaced = irregular and dec(irregular, "irregular pay") != dec(one_off_pay, "one-off pay")
    if corrected is not None:
        reason = (f"Estimated tax after a tariff correction is {chf(corrected)}. "
                  f"An ordinary assessment would cost {'at least ' if wealth else 'about '}{chf(ordinary)}.")
        if unplaced:
            reason += " Check which month included the one-off payment."
        if code_conflict or unplaced or (inferred and inferred != target.upper().replace(" ", "")):
            reason += " " + clarify
        elif corrected < withheld_all and corrected <= ordinary + REQUEST_MARGIN:
            pick = "tariff_correction"
            reason += " I recommend asking for a tariff correction."
            if corrected > ordinary:
                reason += " The difference is too small to justify an irrevocable request. " + caution
        else:
            if corrected >= withheld_all:
                reason += " A correction would not reduce the tax withheld."
            if ordinary < corrected and not wealth:
                reason += f" The ordinary assessment is {chf(corrected - ordinary)} less than the corrected tax."
            reason += " " + clarify
    elif wealth > 0:
        reason = (f"Your estimated ordinary tax is {chf(ordinary)} plus the municipal wealth share we cannot quantify, against "
                  f"{chf(withheld_all)} withheld, so I cannot name a winner.")
        if not confirmed:
            reason += " " + clarify
    else:
        if effect > 0:
            reason = (f"With your deductions the ordinary tax is about {chf(ordinary)}, which is {chf(effect)} less than the "
                      f"{chf(withheld_all)} withheld.")
        elif effect == 0:
            reason = f"The two routes cost about the same. Both amounts are {chf(ordinary)}."
        else:
            reason = (f"An ordinary assessment would cost about {chf(-effect)} more: the ordinary tax is about {chf(ordinary)} against "
                      f"{chf(withheld_all)} withheld.")
        if not confirmed:
            reason += " " + clarify
        elif estimated_withheld is not None or unplaced:
            reason += " I cannot tell how accurate this estimate is. Check the monthly payments against your withholding statement before deciding."
        elif abs(effect) <= REQUEST_MARGIN:
            reason += " The difference is too small to decide on. " + caution
        elif effect > 0 and not check_filing:
            pick = "voluntary_nov"
            reason += " I recommend requesting an ordinary assessment if you can prove the deductions and apply on time. " + caution
        elif effect < 0 and not check_filing:
            pick = "stay"
            reason += " I recommend staying taxed at source."
    if effect < 0 and corrected is None:
        mult = book.value("wh.params.municipal_avg_church" if church not in ("none", None, "") else "wh.params.municipal_avg_no_church")
        notes.append(f"An ordinary assessment uses your own municipal tax rate instead of the average of {mult}% in the withholding tariff.")
        book.claim("wh.params.professional_pct")
    if other > 0:
        notes.append(f"Income outside your salary of {chf(other)} is included in the ordinary tax.")
    if notes:
        reason += " " + " ".join(notes)
    return VoluntaryResult("voluntary_nov", title, status, options, pick, reason, tax_by_option=tax_by)


__all__ = ["compare_voluntary_nov", "standard_deductions", "item", "VoluntaryResult"]
