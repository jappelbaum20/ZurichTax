"""Comparisons and checks for pillar 3a, property, medical, donations, securities, childcare, two earners, training.

Source of truth: the Wegleitung of the pack year (pages 15, 16, 18, 19, 28, 29). Each function returns a ``Result``.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping, Sequence

from ._core import (CANNOT, FED, ZH, ClaimBook, MissingClaim, NeedsInput, Option, Result, chf, choose, comparison, dec, pct,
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
    """Remaining 3a room for the tax year: the limit with a pension fund, or 20% of earned income up to a maximum without one.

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
                                 building_age_years: Any = None, tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Flat share of the gross yield (rent or imputed rental value) against documented upkeep, per property.

    The canton has one flat rate. For federal tax the flat rate depends on the age of the building at the start of
    the tax period (``building_age_years``: up to ten years or older); without the age, or if the federal rate for
    that age is not in the rule set, the federal flat figure is "cannot quantify yet".
    """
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
        federal_flat = None
        if building_age_years is None:
            blocked.append("the federal flat rate depends on whether the building is up to ten years old at the start of the tax "
                           f"period; tell us its age (federal flat rate {CANNOT})")
        else:
            age = dec(building_age_years, "age of the building in years")
            try:
                federal_rate = book.value("property.federal.flat_rate_young" if age <= 10 else "property.federal.flat_rate_old", FED)
                federal_flat = yield_f * federal_rate
            except MissingClaim:
                blocked.append(f"the federal flat rate for a building up to ten years old is not in our rule set yet (federal flat rate {CANNOT})")
        options.insert(0, Option("flat", f"Flat rate ({pct(rate)} of gross yield for canton and municipality; federal rate by building age)",
                                 yield_c * rate, federal_flat, note=(
                                     "No other upkeep deductions on top, apart from ground lease interest. For direct federal tax, "
                                     "ground lease interest is not deductible if you use the lower rental value based only on the "
                                     "building’s current value (Zeitbauwert, Wegleitung p. 29).")))
        _effects(book, tax, options)
        pick, _ = choose(options)
    _effects(book, tax, options)
    if mainly_business_use:
        pick = "actual"
        reason = "The flat rate is not allowed for a property that is mainly used for business, so only actual costs can be deducted."
    elif pick is None and any(o.deduction_federal is None for o in options):
        flat_c, act_c = options[0].deduction_cantonal, options[1].deduction_cantonal
        reason = (f"For canton and municipality the {'flat rate' if flat_c >= act_c else 'actual costs'} give more "
                  f"({chf(max(flat_c, act_c))} against {chf(min(flat_c, act_c))}); the federal comparison cannot be made yet.")
    elif pick is None:
        reason = "Canton and federal tax favour different options, so no single winner can be named."
    else:
        best = next(o for o in options if o.id == pick)
        other = next(o for o in options if o.id != pick)
        reason = (f"{'The flat rate gives' if pick == 'flat' else 'Your actual costs give'} {chf(best.deduction_cantonal)} against "
                  f"{chf(other.deduction_cantonal)} for {'actual costs' if pick == 'flat' else 'the flat rate'} (canton and municipality).")
    if yield_f != yield_c:
        reason += " The federal figures use the separate federal yield you gave."
    return Result("property_maintenance", compare_property_maintenance.title, "partial" if (pick is None or blocked) else "ok",
                  options, pick, reason, blocked=blocked)


# ------------------------------------------------------------------ medical
@comparison("medical_costs", "Medical costs: do they reach the threshold?")
def check_medical_threshold(*, net_medical_costs: Any, net_income: Any, net_income_federal: Any = None,
                            tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Costs you paid yourself (after insurance) above the threshold share of the net income (line 21 of the return).

    The net income can differ between canton and federal tax; give ``net_income_federal`` when it does.
    """
    costs = dec(net_medical_costs, "medical costs paid by yourself")
    income = {ZH: dec(net_income, "net income (line 21 of the return)")}
    income[FED] = income[ZH] if net_income_federal is None else dec(net_income_federal, "net income for federal tax")
    book.flag("medical.net_of_third_parties")
    rate = {j: book.value("medical.threshold.rate", j) for j in BOTH}
    threshold = {j: income[j] * rate[j] for j in BOTH}
    ded = {j: max(ZERO, costs - threshold[j]) for j in BOTH}
    options, pick = _claim_or_not(book, tax, "medical", "", "Claim the costs above the threshold", ded[ZH], ded[FED])
    share = pct(rate[ZH])
    if ded[ZH] > 0 or ded[FED] > 0:
        reason = (f"Your costs ({chf(costs)}) are above the threshold of {chf(threshold[ZH])} ({share} of your net income) for canton "
                  f"and municipality, so {chf(ded[ZH])} can be deducted")
        reason += (f"; for federal tax the threshold is {chf(threshold[FED])} and {chf(ded[FED])} can be deducted." if income[FED] != income[ZH] else ".")
        pick = "claim"
    else:
        reason = (f"Your costs ({chf(costs)}) are below the threshold of {chf(threshold[ZH])} ({share} of your net income); "
                  f"you would need {chf(threshold[ZH] - costs)} more before any deduction.")
        pick = "no_claim"
    return Result("medical_costs", check_medical_threshold.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ donations
@comparison("donations", "Donations: minimum and upper limit")
def check_donation_bounds(*, donations: Any, net_income: Any, net_income_federal: Any = None,
                          tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Donations to Swiss tax-exempt public-benefit bodies: a minimum per year and a maximum share of the net income.

    The net income can differ between canton and federal tax; give ``net_income_federal`` when it does.
    """
    gifts = dec(donations, "donations in the year")
    income = {ZH: dec(net_income, "net income (line 21 of the return)")}
    income[FED] = income[ZH] if net_income_federal is None else dec(net_income_federal, "net income for federal tax")
    book.flag("donations.recipient_switzerland")
    minimum = book.value("donations.minimum", ZH)
    rate = {j: book.value("donations.maximum_rate", j) for j in BOTH}
    cap = {j: income[j] * rate[j] for j in BOTH}
    ded = {j: ZERO if gifts < minimum else min(gifts, cap[j]) for j in BOTH}
    options, pick = _claim_or_not(book, tax, "donations", "", "Claim the donations", ded[ZH], ded[FED])
    if gifts < minimum:
        reason = f"Your donations ({chf(gifts)}) are below the {chf(minimum)} minimum for the year, so nothing can be deducted."
        pick = "no_claim"
    elif gifts > cap[ZH] or gifts > cap[FED]:
        reason = (f"The upper limit is {chf(cap[ZH])} ({pct(rate[ZH])} of your net income) for canton and municipality"
                  + (f" and {chf(cap[FED])} for federal tax" if cap[FED] != cap[ZH] else "")
                  + f"; the part above it gives no deduction. {chf(ded[ZH])} can be deducted for canton and municipality"
                  + (f" and {chf(ded[FED])} for federal tax." if ded[FED] != ded[ZH] else "."))
        pick = "claim"
    else:
        reason = f"All {chf(ded[ZH])} can be deducted; you are {chf(cap[ZH] - gifts)} below the upper limit of {chf(cap[ZH])}."
        pick = "claim"
    return Result("donations", check_donation_bounds.title, "ok", options, pick, reason)


# ------------------------------------------------------------------ securities fees
@comparison("asset_management", "Securities fees: flat amount or actual costs")
def compare_asset_management(*, securities_tax_value: Any, actual_fees: Any, tax: Mapping | None = None,
                             book: ClaimBook) -> Result:
    """The flat share of the tax value of securities managed by third parties (with a maximum) against proven fees."""
    value = dec(securities_tax_value, "tax value of securities managed by third parties")
    fees = dec(actual_fees, "actual management fees")
    book.flag("asset_management.third_party_only")
    flat = min(value * book.value("asset_management.flat_rate", ZH), book.value("asset_management.flat_cap", ZH))
    book.flag("asset_management.actual_full_proof")
    rate, cap = book.value("asset_management.flat_rate", ZH), book.value("asset_management.flat_cap", ZH)
    options = [Option("flat", f"Flat amount ({pct(rate)} of tax value, at most {chf(cap)})", flat, flat),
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
    """Paid childcare for children who have not completed their 14th year, living with you, linked to work, training or inability to work.

    Each child: ``cost``, ``age_at_year_end`` (completed years), ``same_household``, ``linked_to_work`` (True/False/None),
    ``half_share`` (True if the deduction is split with the other parent) and, for a child who turned 14 during the
    year, ``cost_until_14th_birthday`` (the deduction runs until the 14th birthday).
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
            # Form line 16.6 covers children up to the age limit and ZStB 34.1 Rz 43 lets the deduction run until the 14th birthday.
            book.flag("childcare.birth_years")
            book.flag("childcare.until_14th_birthday", ZH)
            if child.get("cost_until_14th_birthday") is None:
                raise NeedsInput(f"the childcare costs of {name} up to the 14th birthday (the deduction ends on that day)")
            cost = dec(child.get("cost_until_14th_birthday"), f"childcare cost of {name} up to the 14th birthday")
            notes.append(f"{name}: only the costs up to the 14th birthday count")
        conditions = ("same_household", "supported", "linked_to_work", "all_carers_unavailable")
        if any(child.get(key) is False for key in conditions):
            notes.append(f"{name}: conditions are not met for these costs")
            continue
        if any(key in child and child[key] is None for key in conditions):
            raise NeedsInput(f"the tax office's confirmation of eligible care hours and support for {name}")
        if any(child.get(key) is not True for key in conditions):
            raise NeedsInput(f"whether you support {name} in your household and paid only for hours when you "
                             "(and the other parent if they live with you or share care) were working, training "
                             "or unable both to work and to provide care")
        if child.get("half_share", False) is None:
            raise NeedsInput(f"the tax office's confirmation of the share for {name}")
        half = child.get("half_share") is True
        if half and child.get("joint_proof") is True:
            other = dec(child.get("other_parent_cost"), f"the other parent's documented eligible costs for {name}")
            for j, cap_id in ((ZH, "childcare.cap.zh"), (FED, "childcare.cap.dbst")):
                cap = book.value(cap_id, j)
                if cost + other > cap:
                    if j == FED:
                        blocked.append(f"Ask the tax office for the federal allocation for {name}. The combined costs exceed the limit.")
                        continue
                    total[j] += cost * cap / (cost + other)
                else:
                    total[j] += cost
            continue
        if half and cost > book.value("childcare.half_cap.zh", ZH) and child.get("joint_proof") is not False:
            if "joint_proof" in child:
                raise NeedsInput(f"the tax office's confirmation of the documented split for {name}")
            raise NeedsInput(f"whether both parents can document a different split of the care costs for {name}")
        for j, cap_id in ((ZH, "childcare.half_cap.zh" if half else "childcare.cap.zh"),
                          (FED, "childcare.half_cap.dbst" if half else "childcare.cap.dbst")):
            total[j] += min(cost, book.value(cap_id, j))
    if blocked:
        reason = f"The cantonal childcare deduction is {chf(total[ZH])}."
        if total[FED]:
            reason += f" The federal amount for the other children is {chf(total[FED])}."
        reason += " The federal total is still open."
        return Result("childcare", check_childcare.title, "partial",
                      [Option("claim", "Claim the childcare costs", total[ZH], None)], reason=reason, blocked=blocked)
    options, pick = _claim_or_not(book, tax, "childcare", "", "Claim the childcare costs", total[ZH], total[FED])
    status = "partial" if blocked else "ok"
    if total[ZH] == 0 and total[FED] == 0:
        reason = "No childcare deduction applies" + (": " + "; ".join(notes) if notes else "") + "."
        pick = "no_claim"
    else:
        reason = (f"The childcare costs allow {chf(total[ZH])} for canton and municipality and {chf(total[FED])} for federal tax, "
                  "each child capped at the yearly maximum." + (" " + "; ".join(notes) + "." if notes else ""))
        pick = "claim"
    return Result("childcare", check_childcare.title, status, options, pick, reason, blocked=blocked)


# ------------------------------------------------------------------ two earners
def _remaining(person: Mapping, name: str, jurisdiction: str) -> Decimal:
    """Earned income after professional costs (per tax: commute caps differ), pillar 3a, buy-ins and social insurance."""
    costs_key = "professional_costs_federal" if jurisdiction == FED and person.get("professional_costs_federal") is not None else "professional_costs"
    return (dec(person.get("earned_income"), f"earned income of {name}")
            - dec(person.get(costs_key, 0), f"professional costs of {name}")
            - dec(person.get("pillar_3a", 0), f"pillar 3a of {name}")
            - dec(person.get("pillar_2_buyin", 0), f"pension buy-in of {name}")
            - dec(person.get("ahv_not_in_certificate", 0), f"social insurance contributions of {name} not on the salary certificate"))


@comparison("two_earner", "Deduction when both spouses earn")
def check_two_earner_deduction(*, spouse_a: Mapping, spouse_b: Mapping, married_undivided: bool = True,
                               joint_business: bool = False, tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Special deduction from the lower remaining earned income (canton: up to a maximum; federal: half, between a minimum and maximum).

    Each spouse: ``earned_income`` plus what reduces it first: ``professional_costs`` (and ``professional_costs_federal``
    where the federal commute cap makes them differ), ``pillar_3a``,
    ``pillar_2_buyin``, ``ahv_not_in_certificate``. With substantial work in the other spouse's business
    (``joint_business``) the joint remaining income is used.
    """
    book.flag("two_earner.remaining_income_basis")
    if married_undivided is not True:
        options = [Option("none", "No two-earner deduction", ZERO, ZERO)]
        return Result("two_earner", check_two_earner_deduction.title, "ok", options, "none",
                      "The deduction is only for spouses living in a legally and actually undivided marriage.")
    a_zh, b_zh = _remaining(spouse_a, "spouse A", ZH), _remaining(spouse_b, "spouse B", ZH)
    a_fed, b_fed = _remaining(spouse_a, "spouse A", FED), _remaining(spouse_b, "spouse B", FED)
    if joint_business:
        base_zh, base_fed = max(ZERO, a_zh + b_zh), max(ZERO, a_fed + b_fed) / 2
    else:
        base_zh, base_fed = max(ZERO, min(a_zh, b_zh)), max(ZERO, min(a_fed, b_fed))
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
    if has_upper_secondary_diploma is not True and age_20_completed is not True:
        if has_upper_secondary_diploma is None:
            raise NeedsInput("whether you hold an upper-secondary diploma (the age condition is not met or not known)")
        if age_20_completed is None:
            raise NeedsInput("whether you have completed your 20th year (you have no upper-secondary diploma)")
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
