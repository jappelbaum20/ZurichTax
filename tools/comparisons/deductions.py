"""Comparisons and checks for pillar 3a, property, medical, donations, securities, childcare, two earners, training.

Source of truth: Wegleitung 2025 (pages 15, 16, 18, 19, 28, 29). Each function returns a ``Result``.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from ._core import (CANNOT, FED, ZH, ClaimBook, NeedsInput, Option, Result, chf, choose, comparison, dec,
                    tax_effect)

BOTH = (ZH, FED)
ZERO = Decimal(0)


def _effects(book: ClaimBook, tax: Mapping | None, options: Sequence[Option]) -> None:
    for option in options:
        option.tax_effect = tax_effect(book, tax, option.deduction_cantonal, option.deduction_federal)


def _claim_or_not(book, tax, cid, title, claim_label, ded_c, ded_f, no_label="Do not claim") -> tuple[list[Option], str | None]:
    options = [Option("claim", claim_label, ded_c, ded_f), Option("no_claim", no_label, ZERO, ZERO)]
    _effects(book, tax, options)
    pick, _ = choose(options)
    return options, pick


# ------------------------------------------------------------------ pillar 3a
@comparison("pillar_3a", "Pillar 3a: how much room is left")
def compare_pillar_3a(*, contributed: Any, has_pension_fund: bool, earned_income: Any = None,
                      tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Remaining 3a room for 2025: the limit with a pension fund, or 20% of earned income up to a maximum without one.

    ``tax`` must hold the taxable income before the extra payment (it should already include what was paid so far).
    """
    paid = dec(contributed, "amount already paid into pillar 3a")
    book.flag("pillar3a.paid_in_year_only")
    if has_pension_fund is True:
        limit = book.value("pillar3a.covered.maximum", ZH)
        basis = "you belong to a pension fund through work"
    elif has_pension_fund is False:
        earned = dec(earned_income, "earned income")
        limit = min(earned * book.value("pillar3a.uncovered.rate", ZH), book.value("pillar3a.uncovered.maximum", ZH))
        basis = "you have no pension fund through work, so the limit is a share of your earned income"
    else:
        raise NeedsInput("whether you belong to a pension fund through work")
    room = max(ZERO, limit - paid)
    options = [Option("top_up", f"Pay in the remaining room ({chf(room)})", room, room,
                      note="Only payments actually made in the tax year count."),
               Option("no_top_up", "Pay nothing more", ZERO, ZERO)]
    _effects(book, tax, options)
    pick, _ = choose(options)
    if room == 0:
        reason = f"You have already used the full limit of {chf(limit)} ({basis})."
        pick = "no_top_up"
    else:
        reason = (f"The limit is {chf(limit)} ({basis}); you have paid {chf(paid)}, so {chf(room)} is still free. "
                  "Whether you can afford to lock that money away until retirement is your decision.")
    return Result("pillar_3a", compare_pillar_3a.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ property
@comparison("property_maintenance", "Property upkeep: flat rate or actual costs")
def compare_property_maintenance(*, gross_yield: Any, actual_costs: Any, gross_yield_federal: Any = None,
                                 actual_costs_federal: Any = None, mainly_business_use: bool = False,
                                 tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Flat 20% of the gross yield (rent or imputed rental value) against documented upkeep, per property."""
    book.flag("property.maintenance.choice_per_property")
    yield_c = dec(gross_yield, "gross yield (canton)")
    yield_f = yield_c if gross_yield_federal is None else dec(gross_yield_federal, "gross yield (federal)")
    actual_c = dec(actual_costs, "actual upkeep costs")
    actual_f = actual_c if actual_costs_federal is None else dec(actual_costs_federal, "actual upkeep costs (federal)")
    rate = book.value("property.maintenance.flat_rate", ZH)
    options = [Option("actual", "Actual upkeep costs", actual_c, actual_f, note="Needs a detailed list with dates and recipients.")]
    blocked: list[str] = []
    if mainly_business_use:
        book.flag("property.maintenance.flat_not_if_business")
        pick = "actual"
    else:
        book.flag("property.maintenance.flat_excludes_other")
        options.insert(0, Option("flat", "Flat rate (20% of gross yield)", yield_c * rate, yield_f * rate,
                                 note="No other upkeep deductions on top, apart from ground lease interest."))
        _effects(book, tax, options)
        pick, _ = choose(options)
    _effects(book, tax, options)
    if mainly_business_use:
        pick = "actual"
        reason = "The flat rate is not allowed for a property that is mainly used for business, so only actual costs can be deducted."
    elif pick is None:
        reason = "Canton and federal tax favour different options, so no single winner can be named."
    else:
        best = next(o for o in options if o.id == pick)
        other = next(o for o in options if o.id != pick)
        reason = (f"{'The flat rate gives' if pick == 'flat' else 'Your actual costs give'} {chf(best.deduction_cantonal)} against "
                  f"{chf(other.deduction_cantonal)} for {'actual costs' if pick == 'flat' else 'the flat rate'} (canton and municipality).")
    if yield_f != yield_c:
        reason += " The federal figures use the separate federal yield you gave."
    return Result("property_maintenance", compare_property_maintenance.title, "partial" if pick is None else "ok",
                  options, pick, reason, blocked=blocked)


# ------------------------------------------------------------------ medical
@comparison("medical_costs", "Medical costs: do they reach the threshold?")
def check_medical_threshold(*, net_medical_costs: Any, net_income: Any, tax: Mapping | None = None,
                            book: ClaimBook) -> Result:
    """Costs you paid yourself (after insurance) above 5% of the net income on line 21 of the tax return."""
    costs = dec(net_medical_costs, "medical costs paid by yourself")
    income = dec(net_income, "net income (line 21 of the return)")
    book.flag("medical.net_of_third_parties")
    threshold = income * book.value("medical.threshold.rate", ZH)
    ded = max(ZERO, costs - threshold)
    options, pick = _claim_or_not(book, tax, "medical", "", f"Claim the costs above the threshold", ded, ded)
    if ded > 0:
        reason = f"Your costs ({chf(costs)}) are above the threshold of {chf(threshold)} (5% of your net income), so {chf(ded)} can be deducted."
        pick = "claim"
    else:
        reason = (f"Your costs ({chf(costs)}) are below the threshold of {chf(threshold)} (5% of your net income); "
                  f"you would need {chf(threshold - costs)} more before any deduction.")
        pick = "no_claim"
    return Result("medical_costs", check_medical_threshold.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ donations
@comparison("donations", "Donations: minimum and upper limit")
def check_donation_bounds(*, donations: Any, net_income: Any, tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Donations to Swiss tax-exempt public-benefit bodies: at least CHF 100 in the year, at most 20% of net income."""
    gifts = dec(donations, "donations in the year")
    income = dec(net_income, "net income (line 21 of the return)")
    book.flag("donations.recipient_switzerland")
    minimum = book.value("donations.minimum", ZH)
    cap = income * book.value("donations.maximum_rate", ZH)
    ded = ZERO if gifts < minimum else min(gifts, cap)
    options, pick = _claim_or_not(book, tax, "donations", "", "Claim the donations", ded, ded)
    if gifts < minimum:
        reason = f"Your donations ({chf(gifts)}) are below the CHF {int(minimum)} minimum for the year, so nothing can be deducted."
        pick = "no_claim"
    elif gifts > cap:
        reason = (f"The upper limit is {chf(cap)} (20% of your net income); {chf(gifts - cap)} of your donations is above it "
                  f"and gives no deduction. {chf(ded)} can be deducted.")
        pick = "claim"
    else:
        reason = f"All {chf(ded)} can be deducted; you are {chf(cap - gifts)} below the upper limit of {chf(cap)}."
        pick = "claim"
    return Result("donations", check_donation_bounds.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ securities fees
@comparison("asset_management", "Securities fees: flat amount or actual costs")
def compare_asset_management(*, securities_tax_value: Any, actual_fees: Any, tax: Mapping | None = None,
                             book: ClaimBook) -> Result:
    """0.3% of the tax value of securities managed by third parties (maximum CHF 6'000) against proven fees."""
    value = dec(securities_tax_value, "tax value of securities managed by third parties")
    fees = dec(actual_fees, "actual management fees")
    book.flag("asset_management.third_party_only")
    flat = min(value * book.value("asset_management.flat_rate", ZH), book.value("asset_management.flat_cap", ZH))
    book.flag("asset_management.actual_full_proof")
    options = [Option("flat", "Flat amount (0.3% of tax value, at most CHF 6'000)", flat, flat),
               Option("actual", "Actual fees", fees, fees, note="Payment and deductibility must be proven in full.")]
    _effects(book, tax, options)
    pick, _ = choose(options)
    best = next(o for o in options if o.id == pick)
    reason = (f"{'The flat amount gives' if pick == 'flat' else 'Your actual fees give'} {chf(best.deduction_cantonal)}; "
              f"{'actual fees are ' + chf(fees) if pick == 'flat' else 'the flat amount is ' + chf(flat)}. "
              "Purchase and sale costs of securities are not deductible.")
    return Result("asset_management", compare_asset_management.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ childcare
@comparison("childcare", "Childcare costs")
def check_childcare(*, children: Sequence[Mapping], tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Paid childcare for children under 14 living with you, linked to work, training or inability to work.

    Each child: ``cost``, ``age_at_year_end`` (completed years), ``turned_14_during_year`` (optional),
    ``same_household``, ``linked_to_work`` (both True/False/None) and ``half_share`` (True if the deduction is
    split with the other parent).
    """
    if not children:
        raise NeedsInput("at least one child")
    age_limit = book.value("childcare.age_limit", ZH)
    book.flag("childcare.same_household")
    book.flag("childcare.work_link")
    total = {ZH: ZERO, FED: ZERO}
    blocked: list[str] = []
    notes = []
    for index, child in enumerate(children, 1):
        name = child.get("name") or f"child {index}"
        cost = dec(child.get("cost"), f"childcare cost for {name}")
        age = child.get("age_at_year_end")
        if type(age) is not int:
            raise NeedsInput(f"age of {name} at year end")
        if age > age_limit:
            notes.append(f"{name} is too old")
            continue
        if age == age_limit:
            if child.get("turned_14_during_year") is False:
                notes.append(f"{name} is too old")
            else:
                blocked.append(f"{name} turned 14 during the year (or we do not know when); the guide says the child must not have "
                               "completed the 14th year but does not name the date it is measured on")
            continue
        if child.get("same_household") is not True or child.get("linked_to_work") is not True:
            if child.get("same_household") is None or child.get("linked_to_work") is None:
                blocked.append(f"we need to know whether {name} lives in your household and whether the costs are linked to work or training")
            else:
                notes.append(f"{name}: conditions are not met")
            continue
        half = child.get("half_share") is True
        for j, cap_id in ((ZH, "childcare.half_cap.zh" if half else "childcare.cap.zh"),
                          (FED, "childcare.half_cap.dbst" if half else "childcare.cap.dbst")):
            total[j] += min(cost, book.value(cap_id, j))
    options, pick = _claim_or_not(book, tax, "childcare", "", "Claim the childcare costs", total[ZH], total[FED])
    status = "partial" if blocked else "ok"
    if total[ZH] == 0 and total[FED] == 0:
        reason = "No childcare deduction applies" + (": " + "; ".join(notes) if notes else "") + "."
        pick = "no_claim"
    else:
        reason = (f"The childcare costs allow {chf(total[ZH])} for canton and municipality and {chf(total[FED])} for federal tax, "
                  "each child capped at the yearly maximum.")
        pick = "claim"
    return Result("childcare", check_childcare.title, status, options, pick, reason, blocked=blocked)


# ------------------------------------------------------------------ two earners
def _remaining(person: Mapping, name: str) -> Decimal:
    return (dec(person.get("earned_income"), f"earned income of {name}")
            - dec(person.get("professional_costs", 0), f"professional costs of {name}")
            - dec(person.get("pillar_3a", 0), f"pillar 3a of {name}")
            - dec(person.get("pillar_2_buyin", 0), f"pension buy-in of {name}")
            - dec(person.get("ahv_not_in_certificate", 0), f"social insurance contributions of {name} not on the salary certificate"))


@comparison("two_earner", "Deduction when both spouses earn")
def check_two_earner_deduction(*, spouse_a: Mapping, spouse_b: Mapping, married_undivided: bool = True,
                               joint_business: bool = False, tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Special deduction from the lower remaining earned income (canton: up to a maximum; federal: half, between a minimum and maximum).

    Each spouse: ``earned_income`` plus what reduces it first: ``professional_costs``, ``pillar_3a``,
    ``pillar_2_buyin``, ``ahv_not_in_certificate``. With substantial work in the other spouse's business
    (``joint_business``) the joint remaining income is used.
    """
    book.flag("two_earner.remaining_income_basis")
    if married_undivided is not True:
        options = [Option("none", "No two-earner deduction", ZERO, ZERO)]
        return Result("two_earner", check_two_earner_deduction.title, "ok", options, "none",
                      "The deduction is only for spouses living in a legally and actually undivided marriage.")
    a, b = _remaining(spouse_a, "spouse A"), _remaining(spouse_b, "spouse B")
    if joint_business:
        joint = max(ZERO, a + b)
        base_zh, base_fed = joint, joint / 2
    else:
        base_zh = base_fed = max(ZERO, min(a, b))
    cap_zh = book.value("two_earner.zh.maximum", ZH)
    book.flag("two_earner.zh.lower_income_rule", ZH)
    ded_zh = min(base_zh, cap_zh)
    minimum = book.value("two_earner.federal.minimum", FED)
    maximum = book.value("two_earner.federal.maximum", FED)
    rate = book.value("two_earner.federal.rate", FED)
    book.flag("two_earner.federal.below_minimum_rule", FED)
    book.claim("two_earner.federal.equality_boundary", FED)
    if base_fed <= 0:
        ded_fed = ZERO
    elif base_fed <= minimum:
        ded_fed = base_fed
    else:
        ded_fed = min(max(base_fed * rate, minimum), maximum)
    options, pick = _claim_or_not(book, tax, "two_earner", "", "Claim the two-earner deduction", ded_zh, ded_fed)
    if ded_zh == 0 and ded_fed == 0:
        reason = "The lower remaining earned income is zero, so no two-earner deduction applies."
        pick = "no_claim"
    else:
        reason = (f"The lower remaining earned income is {chf(base_zh)} (after professional costs, pillar 3a and pension buy-ins), "
                  f"which gives {chf(ded_zh)} for canton and municipality and {chf(ded_fed)} for federal tax. It can be claimed once per couple.")
        pick = "claim"
    return Result("two_earner", check_two_earner_deduction.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ further education
@comparison("further_education", "Work-related training and further education")
def check_further_education(*, own_costs: Any, third_party_contributions: Any = 0,
                            has_upper_secondary_diploma: bool | None = None, age_20_completed: bool | None = None,
                            costs_are_first_upper_secondary: bool = False, tax: Mapping | None = None,
                            book: ClaimBook) -> Result:
    """Costs you bear yourself, up to a yearly maximum per person, once past the first upper-secondary diploma or age 20."""
    own = dec(own_costs, "training costs")
    third = dec(third_party_contributions, "contributions from employer or others")
    book.flag("education.own_costs_only")
    book.claim("education.alternative_age")
    net = max(ZERO, own - third)
    if has_upper_secondary_diploma is None and age_20_completed is None:
        raise NeedsInput("whether you hold an upper-secondary diploma or have completed your 20th year")
    eligible = (has_upper_secondary_diploma is True or age_20_completed is True) and costs_are_first_upper_secondary is not True
    cap_zh, cap_fed = book.value("education.cap.zh", ZH), book.value("education.cap.dbst", FED)
    ded_zh, ded_fed = (min(net, cap_zh), min(net, cap_fed)) if eligible else (ZERO, ZERO)
    options, pick = _claim_or_not(book, tax, "education", "", "Claim the training costs", ded_zh, ded_fed)
    if not eligible:
        reason = "The conditions are not met (a diploma beyond lower secondary or age 20, and not the cost of the first upper-secondary diploma), so nothing can be deducted."
        pick = "no_claim"
    else:
        reason = (f"Your own costs of {chf(net)} (after contributions from others) give {chf(ded_zh)} for canton and municipality "
                  f"and {chf(ded_fed)} for federal tax, within the yearly maximum per person.")
        pick = "claim"
    return Result("further_education", check_further_education.title, "ok", options, pick, reason)
