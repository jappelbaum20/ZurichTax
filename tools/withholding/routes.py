"""Which route applies to a taxpayer whose salary is (or may be) taxed at source (Quellensteuer).

``decide_route(facts)`` maps facts to exactly one of six routes, or says which facts are still missing:

* ``ordinary``       - not subject to withholding: an ordinary return
* ``withholding_only`` - taxed at source, nothing else to do
* ``mandatory_nov``  - subsequent ordinary assessment (nachträgliche ordentliche Veranlagung) is required
* ``voluntary_nov``  - taxed at source, but asking for an ordinary assessment may pay off
* ``tariff_correction`` - recalculation of the withholding (Neuberechnung / Quellensteuerkorrektur)
* ``needs_advisor``  - the pinned sources do not settle the case

Every rule is a claim in the year pack (the year pack's withholding claim file plus the claims it reuses). The function
is deterministic, uses no network and never guesses: a fact that decides the outcome and is unknown gives
``status == "needs_facts"`` with a plain list of what to ask. The result is a routing aid, not an assessment.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Mapping

from tools.comparisons._core import ClaimBook, MissingClaim, NeedsInput, chf, dec

from tools import year_pack

from .book import load_book
from .tariff import spouse_income, tariff_children, tariff_questions, tariff_uncertainty

ROUTES = ("ordinary", "withholding_only", "mandatory_nov", "voluntary_nov", "tariff_correction", "needs_advisor")
ROUTE_TITLES = {
    "ordinary": "You are not taxed at source: ordinary tax return",
    "withholding_only": "Taxed at source only: no tax return needed",
    "mandatory_nov": "Tax return required (subsequent ordinary assessment)",
    "voluntary_nov": "Taxed at source: you may ask for an ordinary assessment",
    "tariff_correction": "Taxed at source: ask for a correction of the deduction",
    "needs_advisor": "Needs an advisor",
}
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
SWISS_OR_C = ("swiss_citizen", "permit_c")
FOREIGN_LIABLE = ("permit_b", "permit_l", "permit_f_n_s")
# household events during the tax year, as the intake asks about them
EVENT_ENDS_WITHHOLDING = {"c_permit": "wh.switch.c_permit", "swiss_citizenship": "wh.switch.swiss_citizenship",
                          "married_swiss_or_c": "wh.switch.marriage_swiss_or_c",
                          "spouse_got_c_or_swiss": "wh.switch.spouse_gets_c_or_swiss"}
EVENT_STARTS_WITHHOLDING = {"separated_or_divorced": "wh.switch.back_after_divorce", "spouse_died": "wh.switch.death_of_spouse"}
EVENT_TEXT = {"c_permit": "received your settlement permit (C)", "swiss_citizenship": "became a Swiss citizen",
              "married_swiss_or_c": "married a Swiss citizen or a permit C holder",
              "spouse_got_c_or_swiss": "saw your spouse receive a settlement permit (C) or Swiss citizenship"}
DEDUCTION_SIGNALS = {"pillar_3a": "pillar 3a payments", "pillar_2_buyin": "pension fund buy-ins", "debts": "debt interest",
                     "education": "work-related training costs", "childcare": "childcare costs",
                     "alimony": "alimony paid", "medical_costs": "high medical costs"}


@dataclass
class RouteDecision:
    route: str | None
    status: str  # "decided" | "needs_facts" | "no_rules"
    title: str = ""
    reason: str = ""
    deadline: str | None = None  # ISO date, when there is one
    deadline_text: str = ""
    what_to_do: list[str] = field(default_factory=list)
    binds_future_years: bool | None = None
    binding_note: str = ""
    claims: list[str] = field(default_factory=list)
    triggers: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    advisor_reason: str = ""
    flags: list[str] = field(default_factory=list)
    label: str = ""
    sources_verified: bool | None = None
    source_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"route": self.route, "status": self.status, "title": self.title, "reason": self.reason,
                "deadline": self.deadline, "deadline_text": self.deadline_text, "what_to_do": list(self.what_to_do),
                "binds_future_years": self.binds_future_years, "binding_note": self.binding_note,
                "claims": list(self.claims), "triggers": list(self.triggers), "notes": list(self.notes),
                "missing": list(self.missing), "advisor_reason": self.advisor_reason, "flags": list(self.flags),
                "label": self.label, "sources_verified": self.sources_verified,
                "source_notes": list(self.source_notes)}

    def text(self) -> str:
        """Plain-language explanation for the intake summary."""
        lines = [self.title] if self.title else []
        if self.label and "provisional" in self.label.lower():
            lines.append(f"({self.label}.)")
        if self.status == "needs_facts":
            lines.append("I cannot say yet which route applies. I still need:")
            lines += [f"- {item}" for item in self.missing]
            if self.deadline_text:
                lines.append(self.deadline_text)
            return "\n".join(lines)
        if self.status == "no_rules":
            lines.append(self.reason)
            return "\n".join(lines)
        lines.append(self.reason)
        if self.deadline_text:
            lines.append(f"Deadline: {self.deadline_text}")
        if self.what_to_do:
            lines.append("What you need to do:")
            lines += [f"- {item}" for item in self.what_to_do]
        if self.binding_note:
            lines.append(self.binding_note)
        lines += self.notes
        if self.source_notes:
            lines += ["Where this comes from (official documents):"] + [f"- {note}" for note in self.source_notes]
        return "\n".join(lines)


# ------------------------------------------------------------------------------------------ facts
def _money_sum(value: Any) -> Decimal | None:
    """Sum of a money answer: a number, or a list of numbers / ``{"amount": n}`` lines."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        total = Decimal(0)
        for item in value:
            if isinstance(item, Mapping):
                item = item.get("amount")
            total += dec(item, "amount")
        return total
    return dec(value, "amount")


def _date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text) or None
    if match:
        return date(int(match[1]), int(match[2]), int(match[3]))
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    if match:
        return date(int(match[3]), int(match[2]), int(match[1]))
    raise NeedsInput(f"the date '{text}' (write it as day.month.year)")


def _answer(answers: Mapping[str, Mapping], key: str) -> Any:
    record = answers.get(key)
    if not record or record.get("status") != "answered":
        return None
    return record.get("value")


def _arrival_origin(moved_from: Any, cross_border_move: Any, arrival_date: Any) -> str | None:
    """Where the taxpayer came from, only as far as an answer says it: ``abroad``, ``canton`` or ``None`` (not known)."""
    if moved_from in ("abroad", "canton"):
        return moved_from
    if moved_from is None and cross_border_move is True and _date(arrival_date):
        return "abroad"          # the arrival date is only asked of people who came into Switzerland
    return None


def arrival_facts(facts: Mapping[str, Any], year: int) -> dict[str, Any]:
    """What the comparison needs about an arrival in the year, from the same facts as the route:
    ``arrived_in_year``, ``arrival_from`` ("abroad", "canton" or ``None`` when unknown) and, for an arrival from abroad
    with a date, ``entry_exit_days`` (days of the entry month, at most 30, as the tariff counts them)."""
    arrival = _date(facts.get("arrival_date"))
    origin = facts.get("arrival_from")
    if origin == "abroad" and arrival and arrival.year < year:
        origin = None
    arrived = bool(arrival and arrival.year == year) or origin in ("abroad", "canton")
    out: dict[str, Any] = {"arrived_in_year": arrived, "arrival_from": origin if arrived else None}
    if arrived and origin == "abroad" and arrival and arrival.year == year and arrival.day != 1:
        out["entry_exit_days"] = _entry_days(arrival)
    return out


def _entry_days(arrival: date) -> int:
    last = (date(arrival.year + (arrival.month == 12), arrival.month % 12 + 1, 1) - date(arrival.year, arrival.month, 1)).days
    return min(30, last - arrival.day + 1)


def facts_from_answers(answers: Mapping[str, Mapping]) -> dict:
    """Facts for :func:`decide_route` from intake answers (``{"status": "answered", "value": ...}``).

    Pending ("not sure") and missing answers become ``None``; nothing is inferred except what an answer itself says
    (for example "no income outside the salary" means 0).
    """
    get = lambda key: _answer(answers, key)  # noqa: E731
    # The single intake date may be a plan. Only a separate confirmed date sets deregistered_date.
    facts: dict[str, Any] = {"permit": get("residence_permit"), "withheld": get("quellensteuer"),
                             "civil_status": get("civil_status_dec31"), "spouse_status": get("wt_spouse_status"),
                             "spouse_swiss_or_c": get("wt_spouse_swiss_c"), "tariff_code": get("wt_tariff_code"),
                             "church_member": get("church_membership"), "children_count": get("wt_children_count"),
                             "months_liable": get("wt_months_in_ch"), "months_withheld": get("wt_months_withheld"),
                             "previously_in_nov": get("wt_previous_nov"), "wants_ordinary": get("wt_wants_nov"),
                             "self_employment": get("self_employment"), "vst_refund": get("wt_vst_refund"),
                             "foreign_property": get("foreign_property"), "event": get("wt_permit_change"),
                             "event_date": get("wt_permit_change_date"), "arrival_date": get("wt_arrival_date"),
                             "departure_date": get("wt_departure_date")}
    if answers.get("wt_permit_change_date", {}).get("status") == "pending":
        facts["event_date_unsure"] = True
    if answers.get("wt_months_in_ch", {}).get("status") == "pending":
        facts["confirm_residence_months"] = True
    for key in ("arrival_date", "departure_date"):
        status = answers.get("wt_" + key, {}).get("status")
        if status in ("pending", "not applicable"):
            facts[key + "_status"] = status
    if get("children") is False:
        facts["children_count"] = 0
    elif get("quellensteuer") is True:
        if any(answers.get(key, {}).get("status") == "pending" for key in ("children", "wt_children_count")):
            facts["children_unsure"] = True
        elif get("children") is True and facts["children_count"] is None:
            facts["children_count_missing"] = True
    facts["cross_border_move"] = get("cross_border_move")
    facts["moved_during_year"] = get("moved_during_year")
    facts["moved_from"] = get("wt_moved_from")
    if get("wt_moved_from") == "same_canton":
        facts["arrival_date"] = None            # the taxpayer says there was no arrival
    facts["arrival_from"] = _arrival_origin(get("wt_moved_from"), get("cross_border_move"), get("wt_arrival_date"))
    canton = get("resident_canton")
    if isinstance(canton, str) and canton.strip():
        facts["canton"] = canton.strip()
    residence = get("wt_residence_type")
    if residence is not None:
        facts["residence_type"] = residence
    for key, source in (("gross_income", "wt_gross_income"), ("spouse_gross_income", "wt_gross_income_spouse"),
                        ("gross_irregular", "wt_gross_irregular"), ("withheld_total", "wt_withheld_total")):
        facts[key] = _money_sum(get(source))
    pay = get("wt_gross_income")
    if pay:
        rows = pay if isinstance(pay, list) else [pay]
        first = rows[0] if isinstance(rows[0], Mapping) else {}
        for key in ("eligible_children", "other_dependants", "eligible_children_elsewhere", "spouse_simplified_only", "spouse_worldwide_income", "previous_spouse_exempt", "living_separately"):
            if key in first:
                facts[key] = first[key]
        if get("children") is False:
            facts["eligible_children_elsewhere"] = 0
        elif "eligible_children_elsewhere" not in first and (
                facts["spouse_status"] == "spouse_abroad" or get("children") is True):
            facts["children_elsewhere_unasked"] = True
        facts["simple_rate"] = first.get("simple_rate")
        payers = [row.get("swiss_payer") if isinstance(row, Mapping) else None for row in rows]
        facts["payer_unasked"] = any(not isinstance(row, Mapping) or "swiss_payer" not in row for row in rows)
        facts["payer_unsure"] = any(isinstance(row, Mapping) and "swiss_payer" in row and row["swiss_payer"] is None for row in rows)
        facts["confirmed_gross"] = _money_sum([row for row in rows if isinstance(row, Mapping) and row.get("swiss_payer") is True])
        facts["swiss_payer"] = False if False in payers else True if all(v is True for v in payers) else None
        for key in ("taxable_gross_correct", "rate_gross_correct"):
            checks = [row.get(key) if isinstance(row, Mapping) else None for row in rows]
            facts[key] = False if False in checks else True if all(v is True for v in checks) else None
    untaxed = get("wt_untaxed")
    income_amount = _money_sum(get("wt_untaxed_income_amount"))
    wealth_amount = _money_sum(get("wt_untaxed_wealth_amount"))
    facts["other_income"] = {"none": Decimal(0), "assets": Decimal(0)}.get(untaxed, income_amount if untaxed in ("income", "both") else None)
    facts["wealth"] = {"none": Decimal(0), "income": Decimal(0)}.get(untaxed, wealth_amount if untaxed in ("assets", "both") else None)
    signals = [name for name in DEDUCTION_SIGNALS if get(name) is True]
    unknown = [name for name in DEDUCTION_SIGNALS if get(name) is None]
    facts["deduction_signals"] = signals
    facts["deduction_signals_open"] = unknown
    return facts


# ------------------------------------------------------------------------------------------ helpers
def partial_month_dates(arrival_in_year, departure, origin, year):
    partial = []
    if origin != "canton" and arrival_in_year and arrival_in_year.year == year and arrival_in_year.day != 1:
        partial.append(f"arrival on {arrival_in_year:%d.%m.%Y}")
    if departure and departure.year == year and (departure + timedelta(days=1)).day != 1:
        partial.append(f"departure on {departure:%d.%m.%Y}")
    return partial


def _months_text(count, qualifier=""):
    return f"{count} {qualifier}month{'s' if count != 1 else ''}"


def _months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + end.month - start.month + 1


GROSS_CHECKS = {"taxable_gross_correct": "taxable gross pay", "rate_gross_correct": "gross pay used for the rate"}


def _tariff_mismatch(facts: Mapping, book: ClaimBook) -> list[str]:
    """Differences between the tariff code on the payslip and the facts. Empty list: nothing found or not checkable."""
    code = facts.get("tariff_code")
    if not isinstance(code, str) or tariff_uncertainty(facts):
        return []
    match = re.fullmatch(r"\s*([A-Z])\s*(\d{1,2})\s*([YNyn]?)\s*", code)
    if not match:
        return []
    letter, children, church = match[1], int(match[2]), match[3].upper()
    found: list[str] = []
    civil = facts.get("civil_status")
    spouse = spouse_income(facts)
    if letter in "ABCH":
        for tariff in ("a", "b", "c", "h"):
            book.claim(f"wh.tariff.{tariff}")
    if letter in "BC" and civil in ("single", "divorced", "widowed", "separated"):
        found.append("your code starts with a letter for married people, but your civil status is not married")
    if letter in "AH" and civil in ("married", "registered_partnership"):
        found.append("your code is for people who are not married, but you are married")
    if letter == "B" and spouse is True:
        found.append("code B is for couples where only one spouse works, but your spouse has work or replacement income")
    if letter == "C" and spouse is False:
        found.append("code C is for couples where both spouses have income that counts, but your spouse has none")
    kids = tariff_children(facts)
    if isinstance(kids, int) and letter in "ABCH" and kids != children:
        found.append(f"your code counts {children} child(ren) but you told us {kids}")
        book.claim("wh.tariff.taxpayer_must_report_changes")
    if letter == "A" and isinstance(kids, int) and kids > 0 and civil in ("single", "divorced", "widowed", "separated"):
        found.append("check code H for children you live with and mainly support")
    member = facts.get("church_member")
    if church and isinstance(member, bool):
        book.claim("wh.tariff.church")
        if member and church == "N":
            found.append("your code says no church tax, but you belong to a recognised church")
        if not member and church == "Y":
            found.append("your code says church tax, but you do not belong to a recognised church")
    return found


def _use(book: ClaimBook, *ids: str) -> None:
    for claim_id in ids:
        book.claim(claim_id)


def _request_deadline(book: ClaimBook, year: int, *, voluntary_facts: Mapping | None = None) -> tuple[str, str]:
    """Only a voluntary NOV request can expire early on departure (ZStB 87.3, Rz 15)."""
    final = date(year + 1, int(book.value("nov.request.month")), int(book.value("nov.request.day")))
    suffix = ""
    if voluntary_facts is not None:
        book.claim("wh.nov.voluntary.departure_deadline")
        dereg = _date(voluntary_facts.get("deregistered_date"))
        departure = _date(voluntary_facts.get("departure_date"))
        if dereg and dereg < final and (not departure or dereg <= departure):
            final = dereg
            suffix = " (the day you deregister). Send the request before you deregister."
        elif departure:
            final = min(final, departure)
            suffix = " at the latest. The time ends earlier if you deregister earlier, so send the request before you deregister."
        else:
            suffix = ". If you leave Switzerland before then, send the request before you deregister."
    return final.isoformat(), f"{final.day} {MONTHS[final.month - 1]} {final.year}{suffix}"


def decide_route(facts: Mapping[str, Any], *, book: ClaimBook | None = None, tax_year: int | None = None) -> RouteDecision:
    """Decide which route applies; see the module text. ``facts`` keys are listed in ``facts_from_answers``."""
    tax_year = book.year if book is not None else (tax_year if tax_year is not None else year_pack.latest_year())
    book = (book or load_book(tax_year)).fresh()
    if not book.figures_allowed:
        return RouteDecision(None, "no_rules", title="No figures yet", reason=book.provisional_note, label=book.label)
    warnings: list[str] = []
    try:
        result = _decide(facts, book, tax_year, warnings)
        issue = tariff_uncertainty(facts) if facts.get("withheld") else None
        if issue and result.status == "needs_facts":
            result.missing.append(issue)
        elif issue and not facts.get("tariff_code"):
            result.notes.append(issue)
        if result.route and facts.get("withheld") and facts.get("tariff_code"):
            _, due = _request_deadline(book, tax_year)
            for question in tariff_questions(facts):
                result.notes.append(f"{question} Check the code no later than {due}.")
            if result.route not in ("ordinary", "needs_advisor") and facts.get("permit") not in SWISS_OR_C and not (
                    facts.get("spouse_swiss_or_c") and facts.get("spouse_status") != "spouse_abroad" and not facts.get("living_separately")):
                result.notes.append("Tell payroll promptly about changes in your work or replacement income or your spouse's.")
        if facts.get("withheld") and result.route and (result.route in ("mandatory_nov", "voluntary_nov")
                                                       or any(facts.get(k, True) is not True for k in GROSS_CHECKS)):
            _use(book, "wh.recalc.zh_contest_liability", "wh.recalc.reasons_wrong_gross",
                 "wh.recalc.reasons_wrong_rate_income", "wh.recalc.reasons_wrong_tariff", "wh.recalc.zh_electronic")
            _, due = _request_deadline(book, tax_year)
            result.notes.append(f"Check both gross amounts on each payslip. No later than {due} you can ask via ZHServices for a "
                                "decision on withholding liability, taxable gross pay, gross pay used for the rate or the tariff.")
    except NeedsInput as exc:
        result = RouteDecision(None, "needs_facts", missing=[str(exc)])
    except MissingClaim as exc:
        result = RouteDecision("needs_advisor", "decided", title=ROUTE_TITLES["needs_advisor"],
                               reason=f"The official rules for this are not in our {tax_year} rule set yet (missing: {exc}).",
                               advisor_reason=f"missing rule {exc}")
    if warnings:
        if result.status == "needs_facts":
            result.title = " ".join(filter(None, [result.title, *warnings]))
        else:
            result.reason = " ".join([result.reason, *warnings])
    if result.route:
        result.title = result.title or ROUTE_TITLES[result.route]
    result.claims = list(book.used)
    result.source_notes = source_notes(book, result.claims)
    result.label = book.label
    result.sources_verified = book.verified
    return result


def source_notes(book: ClaimBook, claim_ids: list[str]) -> list[str]:
    """The sources of the claims used, in words: document title and page (no claim ids)."""
    notes: list[str] = []
    for claim_id in claim_ids:
        try:
            source = book.claim(claim_id)["source"]
        except (MissingClaim, KeyError):
            continue
        document = book.documents.get(source.get("document_id"), {})
        title = document.get("title") or "an official document of the tax year"
        page = source.get("printed_page") or source.get("pdf_page")
        where = f", page {page}" if page else ""
        note = f"{title}{where}"
        if note not in notes:
            notes.append(note)
    return notes


def _advisor(reason: str, why_not_settled: str, book: ClaimBook, *claims: str, flags: list[str] | None = None) -> RouteDecision:
    _use(book, *claims)
    return RouteDecision("needs_advisor", "decided", reason=f"{reason} {why_not_settled}",
                         what_to_do=["Talk to the cantonal tax office (Kantonales Steueramt Zürich) or a tax advisor before you act.",
                                     "Bring your permit, your wage statements and the withholding statements."],
                         advisor_reason=why_not_settled, flags=flags or [])


def _other_income_context(limit: Decimal) -> str:
    return (f"Your other income is below Zurich's limit of {chf(limit)}, but the federal circular "
            "(KS 45, section 11.2, pp. 64–65) gives no minimum for this income.")


def other_income_warning(limit: Decimal, deadline: str, *, below_limit: bool = True) -> str:
    context = _other_income_context(limit) + " " if below_limit else ""
    return (context + "Please ask the tax office in writing whether you must file a full return. "
            f"If you must file, request the forms no later than {deadline}, even if you have left Switzerland.")


def _decide(facts: Mapping[str, Any], book: ClaimBook, year: int, warnings: list[str]) -> RouteDecision:
    permit, withheld = facts.get("permit"), facts.get("withheld")
    missing = []
    if permit is None:
        missing.append("your residence permit or nationality (Swiss, permit C, B, L, G, F/N/S or another)")
    if withheld is None:
        missing.append("whether tax was taken from your salary at source in the year")
    arrival_in_year = _date(facts.get("arrival_date"))
    arrival_in_year = arrival_in_year if arrival_in_year and arrival_in_year.year == year else None
    if facts.get("arrival_from") is None and (arrival_in_year or (facts.get("moved_during_year") is True
                                                                  and facts.get("moved_from") is None)):
        missing.append("where you lived before you moved to Zürich this year (abroad, another Swiss canton, or the canton of Zürich)")
    if missing:
        return RouteDecision(None, "needs_facts", missing=missing)

    # ---- outside what the pinned sources settle -------------------------------------------------
    canton = facts.get("canton")
    if isinstance(canton, str) and not re.search(r"z[uü]e?rich|^zh$", canton, re.I):
        return _advisor("You did not live in the canton of Zürich.", "This skill covers the canton of Zürich only.", book)
    residence = facts.get("residence_type")
    if permit == "permit_g" or residence in ("cross_border", "weekly_resident", "other"):
        kind = {"weekly_resident": "a weekly resident (you live abroad and stay in Switzerland during the week)",
                "cross_border": "a cross-border commuter (you live abroad)"}.get(residence, "living or working across the border")
        result = _advisor(f"You are {kind}.",
                          "For the 90% test compare Swiss-taxable gross income with worldwide gross income, including "
                          "both spouses if not separated. Ask the tax office whether your situation is comparable to "
                          "a Swiss resident's even below 90%.", book, "wh.liable.no_residence_for_cross_border",
                          "wh.liable.abroad_conditions", "wh.quasi_resident.abroad_only", "wh.quasi_resident.ninety_percent",
                          flags=["abroad"])
        result.deadline, result.deadline_text = _request_deadline(book, year)
        result.deadline_text += " (apply electronically through ZHServices)"
        return result
    if permit == "other":
        return _advisor("You hold a permit that is not on our list.",
                        "The official texts we use only settle permits B, C, L, F, N and S and Swiss citizens.", book,
                        "wh.liable.resident_without_c")

    swiss_or_c = permit in SWISS_OR_C
    spouse_exempt = facts.get("spouse_swiss_or_c") is True and facts.get("spouse_status") != "spouse_abroad" \
        and facts.get("civil_status") in ("married", "registered_partnership")
    spouse_abroad = facts.get("spouse_status") == "spouse_abroad"
    flags = ["spouse_abroad"] if spouse_abroad else []
    event = facts.get("event") or None
    if event == "none":
        event = None
    liable = not swiss_or_c and not spouse_exempt
    if facts.get("spouse_swiss_or_c") is True and spouse_abroad and not swiss_or_c:
        _use(book, "wh.liable.spouse_abroad_stays")

    # ---- change of status during the year -----------------------------------------------------
    if event in ("married_swiss_or_c", "spouse_got_c_or_swiss") and not swiss_or_c:
        if facts.get("spouse_status") in (None, "no_spouse"):
            raise NeedsInput("whether your spouse lives separately abroad or lives in Switzerland")
        if spouse_abroad:
            _use(book, "wh.liable.spouse_abroad_stays")
            event = None
    if event in EVENT_STARTS_WITHHOLDING and swiss_or_c:
        event = None
    questions, referrals = [], []
    if event in EVENT_STARTS_WITHHOLDING:
        liable = True
    if event == "separated_or_divorced" and spouse_exempt and facts.get("living_separately") is not True:
        if "living_separately" not in facts:
            questions.append("Are you living separately even though you are still married?")
        else:
            referrals.append("Ask the tax office how the reported separation affects your joint assessment.")
        event = None
    if event in EVENT_STARTS_WITHHOLDING and facts.get("previous_spouse_exempt") is not True:
        if "previous_spouse_exempt" not in facts:
            questions.append("Was your spouse Swiss or a C permit holder living in Switzerland before the change?")
        elif facts["previous_spouse_exempt"] is None:
            referrals.append("Ask the tax office whether your former spouse's status exempted you from withholding.")
        event = None
    if event == "spouse_died":
        when = _date(facts.get("event_date"))
        if facts.get("event_date_unsure"):
            result = _advisor("You must file a full return.", "Ask the tax office to establish the date and the two assessment periods.",
                              book, EVENT_STARTS_WITHHOLDING[event])
            result.deadline, result.deadline_text = _request_deadline(book, year)
            return result
        if not when or when.year != year:
            return RouteDecision(None, "needs_facts", missing=[f"You must file a full return. When did your spouse die in {year}? "
                                                             f"Ask for the forms by {_request_deadline(book, year)[1]}."])
        following = when + timedelta(days=1)
        payroll = date(when.year + (when.month == 12), when.month % 12 + 1, 1)
        result = _advisor("You must file a full return. Your spouse's status exempted you from withholding and "
                          f"joint assessment runs through {when:%d %B %Y}.",
                          f"Your own subsequent ordinary assessment starts {following:%d %B %Y} and withholding resumes "
                          f"{payroll:%d %B %Y}. Ask the tax office to confirm both periods.",
                          book, EVENT_STARTS_WITHHOLDING[event])
        result.deadline, result.deadline_text = _request_deadline(book, year)
        result.deadline_text += " (ask for the forms if they have not arrived)"
        return result
    if event in EVENT_ENDS_WITHHOLDING:
        _use(book, EVENT_ENDS_WITHHOLDING[event], "wh.switch.whole_period_ordinary", "wh.switch.following_month",
             "wh.nov.credit_interest_free")
        when = _date(facts.get("event_date"))
        month_text = f"from {MONTHS[when.month % 12]}" if when else "from the month after"
        filing = date.fromisoformat(book.claim("wh.filing.deadline")["value"])
        return RouteDecision(
            "ordinary", "decided",
            reason=f"You {EVENT_TEXT[event]} during {year}. You are no longer taxed at source {month_text}, and your whole "
                   f"{year} is assessed in the ordinary procedure. The tax already taken from your salary is credited, without interest.",
            deadline=filing.isoformat(), deadline_text=f"{filing.day} {MONTHS[filing.month - 1]} {filing.year} (ordinary tax return)",
            what_to_do=["File an ordinary return for the whole year, including the months when tax was taken at source.",
                        "Add the wage statements and the withholding statement so the tax already paid is credited once.",
                        "Tell your employer about the change so the deduction stops."],
            binds_future_years=None, binding_note="From now on you file an ordinary return every year.", flags=flags)
    if event in EVENT_STARTS_WITHHOLDING:
        _use(book, EVENT_STARTS_WITHHOLDING[event], "wh.switch.back_means_nov_whole_year", "wh.nov.credit_interest_free")
        ded, dtext = _request_deadline(book, year)
        return RouteDecision(
            "mandatory_nov", "decided",
            reason="After the end of your marriage (divorce or separation) you are taxed at source again from the next month. "
                   "Because you were first assessed in the ordinary way and then at source in the same year, your whole year is assessed "
                   "afterwards in the ordinary procedure, and this continues until you stop being taxed at source.",
            deadline=ded, deadline_text=f"{dtext} (the tax return is sent to you; ask for the forms if it does not arrive)",
            what_to_do=["File an ordinary return for the whole year; tax already withheld is credited."],
            binds_future_years=True, binding_note="It continues in later years until withholding ends.", flags=flags)
    if event == "other" or (event is not None and event not in EVENT_ENDS_WITHHOLDING and event not in EVENT_STARTS_WITHHOLDING):
        return _advisor("Something changed that affects your permit or marriage.",
                        "The official texts we use settle a C permit, Swiss citizenship, marriage to a Swiss citizen or C-permit holder, "
                        "divorce, separation and death, but not other changes.", book)

    # ---- not subject to withholding -----------------------------------------------------------
    if not liable:
        if withheld is False:
            _use(book, "wh.liable.spouse_swiss_or_c_exempt" if spouse_exempt and not swiss_or_c else "wh.liable.resident_without_c")
            filing = date.fromisoformat(book.claim("wh.filing.deadline")["value"])
            who = "Your spouse is a Swiss citizen or a permit C holder" if spouse_exempt and not swiss_or_c else \
                "You are a Swiss citizen or hold a settlement permit (C)"
            return RouteDecision(
                "ordinary", "decided",
                reason=f"{who}, so your salary is not taxed at source. You file the ordinary tax return.",
                deadline=filing.isoformat(), deadline_text=f"{filing.day} {MONTHS[filing.month - 1]} {filing.year}, extension possible if you ask before it ends",
                what_to_do=["Follow the normal steps: documents, numbers, deductions and filing."], binds_future_years=None, flags=flags)
        _use(book, "wh.recalc.zh_contest_liability", "wh.recalc.zh_deadline", "wh.liable.spouse_swiss_or_c_exempt" if spouse_exempt
             else "wh.liable.resident_without_c")
        ded, dtext = _request_deadline(book, year)
        return RouteDecision(
            "tariff_correction", "decided",
            reason="Tax was taken from your salary, but as a Swiss citizen, permit C holder or spouse of one you should not be taxed at source "
                   "(unless something changed during the year). You can ask the tax office to review whether you owe the tax.",
            deadline=ded, deadline_text=dtext,
            what_to_do=[f"File your ordinary return by {date.fromisoformat(book.claim('wh.filing.deadline')['value']):%d %B %Y} "
                        "even if you challenge withholding.",
                        "Ask your employer for the withholding statement.",
                        "Ask the tax office for a decision on whether you owe tax at source (Verfügung über Bestand und Umfang), "
                        "electronically through ZHServices, by the deadline.",
                        "Tell us if you changed permit or married during the year; that is a different route."],
            binds_future_years=None, binding_note="The texts we use do not say whether this binds later years.", flags=flags)

    # ---- liable foreign national ----------------------------------------------------------------
    _use(book, "wh.liable.resident_without_c")
    if withheld is False:
        return _advisor("You are a foreign national without a settlement permit, but no tax was taken from your salary.",
                        "Your employer should normally take it, and the tax office can claim it later. The official texts we use do not "
                        "say what to do in your case.", book, "wh.liable.start_with_work", "wh.recalc.employer_refund")

    if facts.get("payer_unasked"):
        questions.append("Is each employer based in Switzerland or confirmed subject to Swiss withholding?")
    if facts.get("swiss_payer") is False or facts.get("payer_unsure") or (
            not facts.get("payer_unasked") and facts.get("swiss_payer", True) is None):
        referrals.append("A foreign employer normally means an ordinary return. Ask the tax office to check "
                         "any Swiss establishment, effective employer or staff leasing exception.")

    triggers: list[dict] = []
    needs: list[str] = []
    notes: list[str] = []
    threshold = book.value("nov.gross_income.threshold")
    months = facts.get("months_liable")
    arrival, departure = _date(facts.get("arrival_date")), _date(facts.get("departure_date"))
    if arrival and arrival.year < year:
        arrival = None
    if departure and departure.year != year:
        departure = None  # A later departure can limit a request without shortening this tax year.
    origin = facts.get("arrival_from")
    if origin == "canton" and arrival_in_year and facts.get("cross_border_move") is True:
        raise NeedsInput("when you moved into Switzerland and when you changed cantons, so the income period can be checked")
    if origin == "canton":
        # The move between cantons does not change the start of Swiss liability.
        _use(book, "wh.part_year.arrival_from_canton_whole_year", "wh.part_year.arrival_from_canton_declare_whole_income")
        if departure:
            notes.append("Your move between cantons did not shorten your Swiss tax year. We count from 1 January until you left Switzerland.")
        else:
            notes.append("You moved to Zürich from another canton, so Zürich taxes the whole of the year and the income of the whole year "
                         "counts for the limit, including the time before the move. We do not scale it up.")
        arrival = None
        months = 12 if not departure else months
    elif origin == "abroad":
        _use(book, "wh.part_year.arrival_income_from_arrival")
    part_year = bool(arrival or departure) or (isinstance(months, int) and months < 12)
    partial = partial_month_dates(arrival_in_year, departure, origin, year)
    if facts.get("confirm_residence_months") and not partial:
        raise NeedsInput("how many months you lived in Switzerland, including months without work")
    invalid_months = False
    uncertain = False
    if partial:
        start = arrival if arrival and arrival.year == year else date(year, 1, 1)
        end = departure or date(year, 12, 31)
        if end < start:
            raise NeedsInput("your arrival and departure dates, as departure is before arrival")
        touched = _months_between(start, end)
        full = max(0, touched - len(partial))
        invalid_months = months is not None and (type(months) is not int or not max(1, full) <= months <= touched)
    elif months is None and (arrival or departure):
        start = arrival if arrival and arrival.year == year else date(year, 1, 1)
        end = departure if departure and departure.year == year else date(year, 12, 31)
        months = _months_between(start, end)
        notes.append(f"We counted {_months_text(months)} in Switzerland from your dates.")
    book.flag("wh.nov.mandatory.threshold_reached")
    book.claim("nov.gross_income.threshold")

    def annualised(gross: Decimal, irregular: Decimal) -> Decimal | None:
        nonlocal uncertain
        if not part_year:
            return gross
        if invalid_months:
            return None
        _use(book, "wh.nov.mandatory.annualise_part_year", "wh.nov.mandatory.annualise_any_part_year",
             "wh.nov.mandatory.irregular_not_annualised")
        if partial:
            # Compare before division so reaching the threshold exactly counts.
            regular = (gross - irregular) * 12
            if regular > 0 and (threshold - irregular) * full <= regular < (threshold - irregular) * touched:
                uncertain = True
                return None
            return regular / touched + irregular  # lower bound, never a choice of day convention
        if not isinstance(months, (int, Decimal)) or isinstance(months, bool) or not 0 < months <= 12:
            raise NeedsInput("the number of months you lived in Switzerland in the year (1 to 12)")
        return (gross - irregular) * 12 / months + irregular

    gross = facts.get("gross_income")
    irregular = facts.get("gross_irregular") or Decimal(0)
    if facts.get("swiss_payer", True) is not True:
        gross = facts.get("confirmed_gross", Decimal(0))
        irregular = min(irregular, gross)
    own_test = None
    if gross is None:
        needs.append("your gross income for the year from all employers, before any deduction")
    else:
        own_test = annualised(dec(gross), dec(irregular))
        if part_year and gross and not partial:
            notes.append(f"For the {chf(threshold)} test we scaled your income of {chf(dec(gross))} over {_months_text(months)} up to "
                         f"twelve months: {chf(own_test)}. One-off payments are not scaled.")
        if own_test is not None and own_test >= threshold:
            triggers.append({"id": "gross_income", "label": f"your gross income of {'at least ' if partial else ''}{chf(own_test)} reaches {chf(threshold)}",
                             "ask_for_forms": False})
            _use(book, "wh.nov.mandatory.threshold_reached", "wh.nov.mandatory.forms_sent_by_municipality")
    if facts.get("spouse_status") == "spouse_withheld":
        spouse_gross = facts.get("spouse_gross_income")
        _use(book, "wh.nov.mandatory.two_earner_each_spouse", "wh.nov.mandatory.spouses_not_added")
        if spouse_gross is None:
            needs.append("your spouse's gross income for the year")
        else:
            spouse_test = annualised(dec(spouse_gross), Decimal(0)) if part_year else dec(spouse_gross)
            if part_year and (not partial or spouse_gross):
                warnings.append(f"The {chf(threshold)} test for your spouse may be wrong if you lived in Switzerland for "
                                "different months or your spouse received a one-off payment. "
                                "Ask the tax office whether you must file a full return.")
            if spouse_test is not None and spouse_test >= threshold:
                triggers.append({"id": "spouse_gross_income",
                                 "label": f"your spouse's gross income of {'at least ' if partial else ''}{chf(spouse_test)} reaches {chf(threshold)}",
                                 "ask_for_forms": False})
            elif own_test is not None and own_test < threshold:
                notes.append("The two incomes are not added together for this test.")
    if facts.get("previously_in_nov") is True:
        triggers.append({"id": "stays_in_nov", "label": "you were already assessed in the ordinary way in an earlier year",
                         "ask_for_forms": False})
        _use(book, "wh.nov.mandatory.stays_in_later_years")
    elif facts.get("previously_in_nov") is None:
        needs.append("whether you were already assessed in the ordinary way in an earlier year (a full tax return despite tax at source)")

    other = facts.get("other_income")
    if other is not None and dec(other) >= book.value("nov.other_income.threshold"):
        triggers.append({"id": "other_income", "ask_for_forms": True,
                         "label": f"you have income outside your salary of {chf(dec(other))} (the limit is "
                                  f"{chf(book.value('nov.other_income.threshold'))}, counted without deductions)"})
        _use(book, "wh.nov.trigger.other_income", "wh.nov.trigger.no_deductions_for_thresholds", "wh.nov.mandatory.request_for_other_triggers")
    elif other is None:
        needs.append("how much income you have that is not taxed at source (interest, dividends, rent, alimony received, pensions)")
    wealth = facts.get("wealth")
    married = facts.get("civil_status") in ("married", "registered_partnership")
    limit = book.value("nov.wealth.joint.threshold" if married else "nov.wealth.single.threshold")
    if wealth is not None and dec(wealth) >= limit:
        triggers.append({"id": "wealth", "ask_for_forms": True,
                         "label": f"your taxable wealth of {chf(dec(wealth))} reaches {chf(limit)}"})
        _use(book, "wh.nov.trigger.wealth", "wh.nov.trigger.no_deductions_for_thresholds", "wh.nov.mandatory.request_for_other_triggers")
    elif wealth is None:
        needs.append("your total wealth at the end of the year (accounts, securities, vehicles; without property abroad)")
    if facts.get("self_employment") is True:
        triggers.append({"id": "self_employment", "ask_for_forms": True, "label": "you earn income from self-employment"})
        _use(book, "wh.nov.trigger.self_employment", "wh.nov.mandatory.request_for_other_triggers")
    elif facts.get("self_employment") is None:
        needs.append("whether you earned income from self-employment")
    if facts.get("vst_refund") is True:
        triggers.append({"id": "withholding_tax_refund", "ask_for_forms": True,
                         "label": "you want to reclaim Swiss withholding tax (Verrechnungssteuer)"})
        _use(book, "wh.nov.trigger.withholding_tax_refund", "wh.nov.mandatory.request_for_other_triggers")
    elif facts.get("vst_refund") is None:
        needs.append("whether you want to reclaim Swiss withholding tax (Verrechnungssteuer) on interest or dividends")

    # ---- mandatory NOV -------------------------------------------------------------------------
    notes.extend(questions + referrals)
    if invalid_months:
        check = ("Please check the number of months you lived in Switzerland. "
                 f"Your dates cover {_months_text(full, 'full calendar ')} and touch {_months_text(touched, 'calendar ')}.")
        if not triggers:
            return RouteDecision(None, "needs_facts", missing=[check], flags=flags + ["check_residence_months"])
        notes.append(check)
    if triggers:
        _use(book, "wh.nov.mandatory.whole_income_and_wealth", "wh.nov.credit_interest_free", "wh.nov.mandatory.stays_in_later_years")
        ded, dtext = _request_deadline(book, year)
        asks = any(t["ask_for_forms"] for t in triggers)
        reasons = "; ".join(t["label"] for t in triggers)
        todo = ["File a full tax return with all income and all wealth, including what is not taxed at source.",
                "Add the wage statement and the withholding statement; the tax already taken is credited once, without interest."]
        if asks:
            todo.insert(0, "Request the forms electronically from the cantonal tax office by the deadline. "
                           "For couples, both spouses must apply (ZStB 87.3, p. 4, Rz 14 (2)).")
            dtext_full = f"{dtext} (request the forms by then)"
        else:
            dtext_full = f"{dtext} for the request; the municipality should send the return to you, so tell us if it does not arrive"
        if spouse_abroad:
            notes.append("Your spouse lives abroad. The texts we use do not settle how your spouse's income and assets abroad are "
                         "treated, so ask the tax office or an advisor about that part.")
            todo.append("Ask an advisor how your spouse's foreign income and assets are treated.")
        if facts.get("foreign_property") is True:
            notes.append("Property abroad must be declared as well; the texts we use do not say whether it counts towards the limits.")
            _use(book, "wh.foreign.property_declared")
        return RouteDecision(
            "mandatory_nov", "decided",
            reason=f"A subsequent ordinary assessment is required because {reasons}. Tax is still withheld from your salary, but your whole "
                   "income and wealth are assessed and the tax withheld is credited.",
            deadline=ded, deadline_text=dtext_full, what_to_do=todo, binds_future_years=True,
            binding_note="This stays the same in later years until you stop being taxed at source, even if the figures drop below the limits.",
            triggers=[{k: v for k, v in t.items() if k != "ask_for_forms"} for t in triggers], notes=notes, flags=flags)

    # When payroll status is open, confirmed pay alone may understate the filing duty.
    duty = ""
    if (questions or referrals) and facts.get("gross_income") is not None:
        total = annualised(dec(facts["gross_income"]), dec(facts.get("gross_irregular") or 0))
        if total is not None and total >= threshold:
            _, correction = _request_deadline(book, year)
            duty = f"You must file a full return. Ask for the forms by {correction} if they do not arrive."
    if uncertain and not duty:
        due, march = _request_deadline(book, year)
        _, voluntary = _request_deadline(book, year, voluntary_facts=facts)
        deadlines = (f"If you must file, request the forms no later than {march}, even if you have left Switzerland. "
                     f"Voluntary ordinary assessment deadline: {voluntary} Tariff correction deadline: {march}.")
        if needs or questions:
            return RouteDecision(None, "needs_facts", missing=needs + questions + referrals, deadline=due,
                                 deadline_text=deadlines, flags=flags + ["check_residence_months"])
        decision = _advisor(
            ("Partial month: " if len(partial) == 1 else "Partial months: ") + " and ".join(partial) + ".",
            f"It is unclear whether the {chf(threshold)} limit is reached. "
            "The sources we checked don't settle how to count these partial months for this test. "
            "Ask the tax office in writing whether you must file a full return.",
            book, "wh.nov.mandatory.request_for_other_triggers", "wh.recalc.zh_deadline",
            flags=flags + ["check_residence_months"])
        decision.deadline = due
        decision.deadline_text = deadlines
        decision.notes.extend(notes)
        income_limit = book.value("nov.other_income.threshold")
        if 0 < dec(other) < income_limit:
            decision.notes.append(_other_income_context(income_limit))
        if facts.get("foreign_property") is True:
            book.claim("wh.foreign.property_declared")
            decision.notes.append("You own property abroad. The official texts we use do not say whether income or value of property abroad "
                                  "counts towards the limits that make an ordinary assessment mandatory.")
        return decision

    # ---- not mandatory: facts that would have decided it must be known --------------------------
    if questions or referrals:
        due, correction = _request_deadline(book, year)
        _, voluntary = _request_deadline(book, year, voluntary_facts=facts)
        deadlines = f"Withholding challenge: {correction}. Voluntary assessment: {voluntary}"
        if questions:
            return RouteDecision(None, "needs_facts", title=duty, missing=questions + referrals, deadline=due,
                                 deadline_text=deadlines)
        decision = _advisor(duty, " ".join(referrals), book)
        decision.deadline, decision.deadline_text = due, deadlines
        return decision
    if needs:
        return RouteDecision(None, "needs_facts", missing=needs)
    if facts.get("foreign_property") is True:
        return _advisor("You own property abroad.", "The official texts we use do not say whether income or value of property abroad counts "
                        "towards the limits that make an ordinary assessment mandatory.", book, "wh.foreign.property_declared")
    if facts.get("foreign_property") is None and False:  # pragma: no cover - kept explicit: an unknown answer is not a blocker
        pass
    _use(book, "wh.liable.resident_without_c")
    notes.append("The quasi-resident request (90% rule) is only for people who live abroad; it does not apply to you.")
    _use(book, "wh.quasi_resident.abroad_only")
    ded, dtext = _request_deadline(book, year)
    mismatches = _tariff_mismatch(facts, book)
    mismatches.extend(label for key, label in GROSS_CHECKS.items() if facts.get(key) is False)
    signals = list(facts.get("deduction_signals") or [])
    wants = facts.get("wants_ordinary") is True
    if spouse_abroad and (signals or wants):
        return _advisor("Your spouse lives abroad and you may have deductions the tax at source does not include.",
                        "The texts we use do not settle how an ordinary assessment treats a spouse who lives in another country, so I cannot "
                        "compare the two routes for you.", book, "wh.liable.spouse_abroad_stays", flags=flags)

    limit = book.value("nov.other_income.threshold")
    check_filing = 0 < dec(other) < limit
    title = "Taxed at source: check whether you must file a full return" if check_filing else ""
    if signals or wants:
        voluntary, voluntary_text = _request_deadline(book, year, voluntary_facts=facts)
        _use(book, "wh.nov.voluntary.deadline", "wh.nov.voluntary.purpose_deductions", "wh.nov.voluntary.irrevocable",
             "wh.nov.voluntary.binds_later_years", "wh.nov.voluntary.late_request_final", "wh.nov.voluntary.electronic_both_spouses",
             "wh.nov.credit_interest_free", "wh.nov.mandatory.whole_income_and_wealth")
        named = ", ".join(DEDUCTION_SIGNALS[s] for s in signals)
        why = f"You have deductions that the tax at source includes only in part or not at all ({named})" if signals else \
            "You asked whether an ordinary assessment would be better for you"
        if mismatches:
            notes.append("Your withholding may also be wrong (" + "; ".join(mismatches) + "). A correction request cannot add "
                         "deductions, but it can fix the code or gross amounts.")
            notes.append(f"Tariff correction deadline: {dtext}.")
            _use(book, "wh.recalc.no_extra_deductions", "wh.recalc.zh_deadline")
        next_step = ("If filing is optional, compare the costs before deciding." if check_filing
                     else "Let me compare the two options in CHF before you decide.")
        if facts.get("event") == "spouse_died":
            next_step = "Ask the tax office to assess the periods before and after your spouse's death."
        elif tariff_uncertainty(facts):
            next_step = "Clarify the tariff before comparing the two options."
        return RouteDecision(
            "voluntary_nov", "decided", title=title,
            reason=(f"{why}. " + other_income_warning(limit, dtext)
                    + " If filing is optional, an ordinary assessment could save you money or cost you more."
                    if check_filing else f"{why}. You may ask for an ordinary assessment; whether it pays off depends on the figures. "
                    "It can also cost more, because the whole income and wealth are then taxed."),
            deadline=voluntary, deadline_text=("Voluntary ordinary assessment: " if check_filing else "") + voluntary_text,
            what_to_do=[next_step,
                        "If you decide to ask, send the request electronically through ZHServices by the deadline (both spouses for a couple).",
                        "Then file a fully completed tax return with the deduction proofs."],
            binds_future_years=True,
            binding_note="A request cannot be withdrawn, and the ordinary assessment then continues every year until you stop being taxed at source.",
            notes=notes, flags=flags)
    if mismatches:
        if check_filing and (facts.get("departure_date") or facts.get("deregistered_date")):
            try:
                _, voluntary_text = _request_deadline(book.fresh(), year, voluntary_facts=facts)
                notes.append(f"Voluntary ordinary assessment deadline: {voluntary_text}")
            except (ValueError, MissingClaim):
                notes.append("Check your departure dates and send any voluntary request before you deregister.")
        _use(book, "wh.recalc.deadline", "wh.recalc.reasons_wrong_tariff", "wh.recalc.no_extra_deductions",
             "wh.recalc.zh_deadline", "wh.recalc.zh_electronic")
        return RouteDecision(
            "tariff_correction", "decided",
            reason="The withholding on your payslip may not match your situation (" + "; ".join(mismatches) + "). You can ask for the "
                   "tax at source to be recalculated." + (" " + other_income_warning(limit, dtext) if check_filing else ""),
            deadline=ded, deadline_text=dtext,
            what_to_do=["Tell your employer about the change so the right code applies from now on.",
                        "Ask the tax office for a recalculation (Neuberechnung) electronically through ZHServices by the deadline.",
                        "Add proof of your situation, for example a family certificate or proof of church membership."],
            binds_future_years=None, binding_note="The texts we use do not say that a recalculation request binds later years.",
            notes=notes, flags=flags)
    _use(book, "wh.nov.voluntary.deadline", "wh.recalc.deadline", "wh.recalc.zh_deadline")
    _, voluntary_text = _request_deadline(book, year, voluntary_facts=facts)
    return RouteDecision(
        "withholding_only", "decided", title=title,
        reason=other_income_warning(limit, dtext) if check_filing else
               "Your tax was taken at source and none of the situations that require a tax return applies to you, so no tax return is needed.",
        deadline=None,
        deadline_text=("" if check_filing else "nothing to file. ") + f"Tariff correction deadline: {dtext}. "
                      f"Voluntary ordinary assessment deadline: {voluntary_text}",
        what_to_do=["Check that the tax on your wage statement matches your withholding statement.",
                    "Check the code on your payslip: marital status, number of children and church tax."],
        binds_future_years=False, binding_note="" if check_filing else "You can decide again every year.", notes=notes, flags=flags)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - thin CLI
    import json
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("usage: python -m tools.withholding.routes <answers.json>   (intake answers: {id: {status, value}})")
        return 2
    answers = json.loads(open(args[0], encoding="utf8").read())
    decision = decide_route(facts_from_answers(answers))
    print(decision.text())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
