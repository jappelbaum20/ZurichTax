"""Professional expenses: flat versus actual (with a home workroom), commute, home-office days.

Source of truth: the Wegleitung of the pack year, pages 13-14 (claims professional.*, commute.*, meals.*).
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Mapping

from ._core import (CANNOT, FED, ZH, ClaimBook, NeedsInput, Option, Result, chf, choose, comparison, dec, pct,
                    tax_effect)

BOTH = (ZH, FED)


def _flat_other(book: ClaimBook, net: Decimal, jurisdiction: str) -> Decimal:
    rate = book.value("professional.other.rate", jurisdiction)
    low = book.value("professional.other.minimum", jurisdiction)
    high = book.value("professional.other.maximum", jurisdiction)
    return min(max(net * rate, low), high)


def _with_effect(book: ClaimBook, tax: Mapping | None, options: list[Option]) -> None:
    for option in options:
        option.tax_effect = tax_effect(book, tax, option.deduction_cantonal, option.deduction_federal)


def _decide(options: list[Option], ids=None) -> tuple[str | None, str]:
    return choose(options, ids)


@comparison("professional_expenses", "Professional expenses: flat amount or actual costs")
def compare_professional_expenses(*, net_salary: Any, actual_other_costs: Any = 0, workroom_cost: Any = None,
                                  workroom_conditions_confirmed: bool = False, tax: Mapping | None = None,
                                  book: ClaimBook) -> Result:
    """The flat share of net salary (with a minimum and maximum) against fully documented actual costs, with an optional private workroom.

    Commute and meals are separate categories and are not part of this comparison. The workroom counts as
    an "other professional cost": it can only be claimed together with all other actual costs, never on top
    of the flat amount. The guide does not say when a private workroom is accepted, so the workroom option
    is only used when the taxpayer confirms the conditions were checked with the tax office.
    """
    net = dec(net_salary, "net salary")
    if net <= 0:
        raise NeedsInput("net salary must be above zero")
    actual = dec(actual_other_costs, "actual other professional costs")
    book.flag("professional.actual.full_proof")
    flat = {j: _flat_other(book, net, j) for j in BOTH}
    options = [Option("flat", f"Flat amount ({pct(book.value('professional.other.rate', ZH))} of net salary)", flat[ZH], flat[FED]),
               Option("actual", "Actual costs (fully documented)", actual, actual,
                      note="Needs a full list of the costs with proof.")]
    blocked: list[str] = []
    if workroom_cost is not None:
        room = dec(workroom_cost, "workroom cost")
        book.flag("professional.workroom.in_other_costs")
        if workroom_conditions_confirmed is True:
            options.append(Option("actual_with_workroom", "Actual costs including your home workroom",
                                  actual + room, actual + room,
                                  note="The workroom cost replaces the flat amount; it is not added to it."))
        else:
            blocked.append("the official guide lists a private workroom among the other professional costs but does not "
                           "say when it is accepted; check the conditions with your tax office before claiming it")
    _with_effect(book, tax, options)
    pick, how = _decide(options)
    best = next(o for o in options if o.id == pick) if pick else None
    if best is None:
        status, reason = "partial", "The two tax types prefer different options, so no single winner can be named."
    else:
        status = "ok"
        gap = best.deduction_cantonal - flat[ZH]
        if best.id == "flat":
            reason = (f"The flat amount ({chf(flat[ZH])}) is at least as high as your documented costs "
                      f"({chf(options[1].deduction_cantonal)}), and it needs no proof.")
        else:
            reason = (f"Your documented costs ({chf(best.deduction_cantonal)}) are {chf(gap)} above the flat amount "
                      f"({chf(flat[ZH])}). Claiming them means listing every cost with proof.")
    return Result("professional_expenses", compare_professional_expenses.title, status, options, pick, reason,
                  blocked=blocked)


# ------------------------------------------------------------------ commute
def _commute_private(book: ClaimBook, vehicle: str, km: Decimal, days: Decimal, trips: Decimal,
                     meals: str | None = None) -> tuple[Decimal, str, bool]:
    """Kilometre amount for a private vehicle: (amount, note, midday trips counted).

    Two trips a day are the normal commute. Further trips (the return trips in the lunch break) can only be
    deducted up to the meal amount, and the meal deduction then falls away (W25 p. 13).
    """
    if vehicle not in ("car", "motorcycle"):
        raise NeedsInput("vehicle must be 'car' or 'motorcycle' (white plate)")
    rate = book.value(f"commute.{vehicle}.rate", ZH)
    typical = book.value("commute.private_vehicle.typical_days", ZH)
    counted = min(days, typical)
    note = ""
    if days > typical:
        note = f" The form counts at most {int(typical)} days as a rule, so {int(typical)} days were used."
    regular = min(trips, Decimal(2))
    amount = km * counted * regular * rate
    midday = trips > 2
    if midday:
        book.flag("commute.midday.meal_cap")
        if meals is None:
            raise NeedsInput("whether you eat away from home (meals), because trips home in the lunch break are capped at the meal amount")
        extra = km * counted * (trips - 2) * rate
        meal_amount = _meals(book, meals, days)
        amount += min(extra, meal_amount)
        note += (f" Trips home in the lunch break count only up to the meal amount ({chf(meal_amount)}), "
                 "and then no separate meal deduction is allowed.")
    return amount, note, midday


def _cap(book: ClaimBook, amount: Decimal) -> dict[str, Decimal]:
    return {ZH: min(amount, book.value("commute.cap.zh", ZH)), FED: min(amount, book.value("commute.cap.dbst", FED))}


@comparison("commute", "Commute: public transport or private vehicle")
def compare_commute(*, public_transport_cost: Any, km_one_way: Any = None, work_days: Any = None,
                    trips_per_day: Any = 2, vehicle: str = "car", no_public_transport: bool | None = None,
                    time_saving_over_one_hour: bool | None = None, employer_requires_vehicle: bool | None = None,
                    medical_reason: bool | None = None, company_car: bool = False, bicycle: bool = False,
                    employer_pays_for_commute: bool | None = None, meals: str | None = None,
                    tax: Mapping | None = None, book: ClaimBook) -> Result:
    """Subscription cost against car or motorcycle kilometres, with the official conditions for a private vehicle.

    ``km_one_way`` is the distance of one trip; ``trips_per_day`` is 2 for there and back, and 4 if you also drive
    home and back in the lunch break (then ``meals`` is needed: those extra trips count only up to the meal amount and
    the meal deduction falls away). The private vehicle is only allowed when one of the four conditions on page 13 of
    the guide holds; the employer condition needs that the employer pays nothing for the commute trips.
    """
    if company_car is True:
        book.flag("commute.company_car.excluded")
        options = [Option("none", "No commute deduction (company vehicle)", Decimal(0), Decimal(0))]
        _with_effect(book, tax, options)
        return Result("commute", compare_commute.title, "ok", options, "none",
                      "With a company vehicle no commute costs can be deducted.")
    pt = dec(public_transport_cost, "public transport subscription cost")
    book.flag("commute.public_transport.necessary_cost")
    pt_cap = _cap(book, pt)
    options = [Option("public_transport", "Public transport (subscription)", pt_cap[ZH], pt_cap[FED],
                      note="Only the necessary subscription cost counts.")]
    blocked: list[str] = []
    info = ""
    allowed_ids = ["public_transport"]
    if bicycle:
        flat = book.value("commute.bicycle.flat", ZH)
        flat_cap = _cap(book, flat)
        options.append(Option("bicycle", "Bicycle or small motorcycle (flat amount)", flat_cap[ZH], flat_cap[FED]))
        allowed_ids.append("bicycle")
    if km_one_way is not None:
        km, days, trips = dec(km_one_way, "kilometres one way"), dec(work_days, "working days"), dec(trips_per_day, "trips per day")
        raw, note, _midday = _commute_private(book, vehicle, km, days, trips, meals)
        book.flag("commute.private_vehicle.exceptional")
        book.flag("commute.private_vehicle.no_commute_compensation")
        if employer_requires_vehicle is True:
            employer_condition = None if employer_pays_for_commute is None else employer_pays_for_commute is False
        else:
            employer_condition = employer_requires_vehicle
        for cid in ("commute.public_transport.stop_distance", "commute.private_vehicle.time_saving"):
            book.claim(cid)
        conditions = {"no public transport within 1 km of home or work, or none at the start or end of your shift": no_public_transport,
                      "the car saves more than one hour on the round trip": time_saving_over_one_hour,
                      "your employer requires you to use your own vehicle during working hours, pays you for that, and pays nothing for the trips between home and work": employer_condition,
                      "illness or frailty makes public transport impossible (doctor's certificate)": medical_reason}
        vehicle_cap = _cap(book, raw)
        label = "Car" if vehicle == "car" else "Motorcycle (white plate)"
        if any(v is True for v in conditions.values()):
            options.append(Option("private_vehicle", f"{label} (per kilometre)", vehicle_cap[ZH], vehicle_cap[FED],
                                  note="You must attach proof of the condition." + note))
            allowed_ids.append("private_vehicle")
        elif any(v is None for v in conditions.values()):
            blocked.append("we do not yet know whether one of the official conditions for using your own vehicle is met "
                           "(no public transport nearby, more than one hour saved, employer requirement, illness)")
        else:
            info = ("None of the official conditions for deducting a private vehicle is met, so only the "
                    "public transport subscription cost counts.")
    _with_effect(book, tax, options)
    pick, how = _decide(options, allowed_ids)
    if pick is None:
        status, reason = "partial", "Canton and federal tax favour different options, so no single winner can be named."
    else:
        status = "partial" if (blocked and any("do not yet know" in b for b in blocked)) else "ok"
        best = next(o for o in options if o.id == pick)
        if pick == "private_vehicle":
            reason = (f"Your own vehicle gives the higher deduction ({chf(best.deduction_cantonal)} for canton and municipality, "
                      f"{chf(best.deduction_federal)} for federal tax) against {chf(pt_cap[ZH])} / {chf(pt_cap[FED])} "
                      "for public transport, and an official condition is met.")
        else:
            reason = (f"Public transport gives {chf(best.deduction_cantonal)} for canton and municipality and "
                      f"{chf(best.deduction_federal)} for federal tax; that is the higher or only allowed option.")
        if pt > pt_cap[ZH] or pt > pt_cap[FED]:
            reason += " The yearly maximum for commute costs applies (canton and federal tax have different limits)."
        reason = (reason + " " + info).strip()
    return Result("commute", compare_commute.title, status, options, pick, reason, blocked=blocked)


# ------------------------------------------------------------------ home-office days
def _meals(book: ClaimBook, kind: str, days: Decimal) -> Decimal:
    if kind == "none":
        return Decimal(0)
    if kind not in ("subsidized", "full"):
        raise NeedsInput("meals must be 'none', 'subsidized' (cheaper canteen meal) or 'full'")
    daily = book.value(f"meals.{'subsidized' if kind == 'subsidized' else 'unsupported'}.daily", ZH)
    cap = book.value(f"meals.{'subsidized' if kind == 'subsidized' else 'unsupported'}.annual_cap", ZH)
    book.flag("meals.external_meal_only")
    return min(days * daily, cap)


@comparison("home_office_days", "Home-office days: effect on commute, meals and workroom claims")
def compare_home_office_days(*, work_days: Any, home_office_days: Any, commute_mode: str = "public_transport",
                             public_transport_cost: Any = None, public_transport_cost_with_home_days: Any = None,
                             km_one_way: Any = None, trips_per_day: Any = 2, vehicle: str = "car",
                             private_vehicle_allowed: bool = False, meals: str = "none", net_salary: Any = None,
                             actual_other_costs: Any = 0, workroom_cost: Any = None,
                             workroom_conditions_confirmed: bool = False, tax: Mapping | None = None,
                             book: ClaimBook) -> Result:
    """What days at home do to commute and meal deductions, and whether a workroom claim makes up for it.

    The guide gives commute (per working day for a vehicle) and meals (per working day, only when you eat away
    from home) per day worked on site, so home-office days drop out. For a season ticket the guide only says
    "necessary subscription cost"; you must state what ticket you needed with the home-office days.
    """
    total_days, home = dec(work_days, "working days"), dec(home_office_days, "home-office days")
    if home > total_days or total_days <= 0:
        raise NeedsInput("home-office days cannot exceed working days")
    on_site = total_days - home
    blocked: list[str] = []
    incomplete = False

    def commute(days: Decimal, pt_cost: Any) -> dict[str, Decimal] | None:
        if commute_mode == "public_transport":
            if pt_cost is None:
                return None
            book.flag("commute.public_transport.necessary_cost")
            return _cap(book, dec(pt_cost, "public transport cost"))
        if commute_mode in ("car", "motorcycle"):
            if not private_vehicle_allowed:
                if pt_cost is None:
                    return None
                return _cap(book, dec(pt_cost, "public transport cost"))
            book.flag("commute.private_vehicle.exceptional")
            raw, _, _ = _commute_private(book, commute_mode, dec(km_one_way, "kilometres one way"), days,
                                         dec(trips_per_day, "trips per day"), meals)
            return _cap(book, raw)
        raise NeedsInput("commute mode must be 'public_transport', 'car' or 'motorcycle'")

    pt_home = public_transport_cost_with_home_days
    if pt_home is None and home == 0:
        pt_home = public_transport_cost
    base_commute = commute(total_days, public_transport_cost)
    home_commute = commute(on_site, pt_home)
    if home_commute is None and commute_mode == "public_transport":
        blocked.append("the guide only says that the necessary subscription cost can be deducted; tell us which ticket you "
                       "would have needed with your home-office days so the commute part can be worked out")
    elif home_commute is None:
        blocked.append("your own vehicle is not allowed here, so only the public transport cost counts; tell us the ticket "
                       "you would have needed with your home-office days")
    if base_commute is None:
        blocked.append("the public transport cost is needed to compare")
    meal_all, meal_on = _meals(book, meals, total_days), _meals(book, meals, on_site)
    if commute_mode in ("car", "motorcycle") and private_vehicle_allowed and dec(trips_per_day, "trips per day") > 2:
        meal_all = meal_on = Decimal(0)     # lunch-break trips are deducted instead of the meal amount (W25 p. 13)
    book.flag("meals.deductions.not_cumulative")

    def build(option_id: str, label: str, days_commute: dict | None, meal: Decimal, other: dict | None, note: str = "") -> Option:
        if days_commute is None:
            return Option(option_id, label, None, None, note=(note + " Commute part not worked out yet.").strip())
        o = Option(option_id, label,
                   days_commute[ZH] + meal + (other[ZH] if other else 0),
                   days_commute[FED] + meal + (other[FED] if other else 0), note=note)
        return o

    other_flat = other_actual = None
    if net_salary is not None:
        net = dec(net_salary, "net salary")
        other_flat = {j: _flat_other(book, net, j) for j in BOTH}
        if workroom_cost is not None:
            if workroom_conditions_confirmed is True:
                book.flag("professional.workroom.in_other_costs")
                total = dec(actual_other_costs, "actual other professional costs") + dec(workroom_cost, "workroom cost")
                other_actual = {ZH: total, FED: total}
            else:
                blocked.append("a workroom claim needs the conditions checked with your tax office first")
    options = [build("all_days_on_site", "If you worked on site every working day (for comparison only)", base_commute, meal_all, other_flat,
                     "You cannot claim this: it is only what the home-office days cost you."),
               build("home_office_days", "With your home-office days (flat amount for other costs)" if other_flat else "With your home-office days",
                     home_commute, meal_on, other_flat, "Claim commute and meals only for days on site.")]
    choosable = ["home_office_days"]
    if other_actual is not None:
        options.append(build("home_office_days_workroom", "With your home-office days and your workroom as actual cost", home_commute,
                             meal_on, other_actual, "Needs every actual cost listed with proof."))
        choosable.append("home_office_days_workroom")
    _with_effect(book, tax, options)
    complete = all(o.deduction_cantonal is not None for o in options)
    pick = None
    if complete:
        pick, _ = _decide(options, choosable)
    if home == 0:
        reason = "You have no home-office days, so nothing changes."
    elif complete:
        loss = options[0].deduction_cantonal - options[1].deduction_cantonal
        loss_f = options[0].deduction_federal - options[1].deduction_federal
        reason = (f"Your {int(home)} home-office days lower your commute and meal deductions by {chf(loss)} for canton and "
                  f"municipality and {chf(loss_f)} for federal tax. Claim them only for the {int(on_site)} days on site.")
        if other_actual is not None and pick == "home_office_days_workroom":
            reason += " Claiming the workroom with actual costs gives more than the flat amount."
        elif other_actual is not None:
            reason += " The flat amount for other costs is still at least as good as the workroom."
    else:
        reason = "Part of the effect cannot be worked out yet; see what is missing."
    status = "ok" if complete else "partial"
    return Result("home_office_days", compare_home_office_days.title, status, options, pick, reason, blocked=blocked)
