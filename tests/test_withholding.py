"""Withholding tax (Quellensteuer), subsequent ordinary assessment (NOV) and foreign nationals. Fictional taxpayers.

Every expected CHF value is worked by hand from the pinned 2025 tables; the working is in the comments.
Claim ids are those in rules/2025/withholding-2025.json (and the main pack for the tariffs and limits).
"""
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

from pdf_quotes import page_contains

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from pack_helpers import candidate_pack  # noqa: E402
from tools.calculators import CalculationError  # noqa: E402
from tools.comparisons import CANNOT  # noqa: E402
from tools.intake_logic import evaluate  # noqa: E402
from tools.triage import triage  # noqa: E402
from tools.withholding import ROUTES, decide_route, facts_from_answers, load_book  # noqa: E402
from tools.withholding.compare import compare_voluntary_nov, standard_deductions  # noqa: E402
from tools.withholding.credit import credit_withheld  # noqa: E402
from tools.withholding.suggestions import load_suggestions, triggered_suggestions  # noqa: E402

CACHE = os.environ.get("TAX_SKILL_SOURCE_DIR")
BOOK = load_book()
WH = json.loads((ROOT / "rules/2025/withholding-2025.json").read_text(encoding="utf8"))
QUESTIONS = json.loads((ROOT / "modules/01-intake/questions.json").read_text(encoding="utf8"))

BASE = {"permit": "permit_b", "withheld": True, "civil_status": "single", "gross_income": D(90000), "other_income": D(0),
        "wealth": D(0), "self_employment": False, "vst_refund": False, "previously_in_nov": False, "months_liable": 12,
        "deduction_signals": []}


def route(**changes):
    return decide_route({**BASE, **changes})


def answered(**values):
    return {key: {"status": "answered", "value": value} for key, value in values.items()}


class RouteTests(unittest.TestCase):
    def test_under_the_limit_with_no_other_trigger_stays_at_source(self):
        # gross 90'000 < 120'000 (nov.gross_income.threshold), no other income, no wealth, no self-employment
        result = route()
        self.assertEqual(result.route, "withholding_only")
        self.assertFalse(result.binds_future_years)
        self.assertIn("nov.gross_income.threshold", result.claims)
        # exactly one route from the fixed list
        self.assertIn(result.route, ROUTES)

    def test_limit_is_inclusive(self):
        self.assertEqual(route(gross_income=D(119999)).route, "withholding_only")
        self.assertEqual(route(gross_income=D(120000)).route, "mandatory_nov")

    def test_over_the_limit_is_mandatory_and_binds_later_years(self):
        result = route(gross_income=D(135000))
        self.assertEqual(result.route, "mandatory_nov")
        self.assertTrue(result.binds_future_years)
        self.assertEqual(result.deadline, "2026-03-31")  # 31 March of the year after 2025 (nov.request.*)
        self.assertIn("wh.nov.mandatory.threshold_reached", result.claims)
        self.assertTrue(result.reason and result.what_to_do)

    def test_married_couple_one_spouse_over_the_limit(self):
        # own 125'000 >= 120'000 -> mandatory for the household member who is over; the spouse (60'000) is not added
        result = route(civil_status="married", spouse_status="spouse_withheld", gross_income=D(125000),
                       spouse_gross_income=D(60000))
        self.assertEqual(result.route, "mandatory_nov")
        self.assertIn("wh.nov.mandatory.two_earner_each_spouse", result.claims)

    def test_spouses_are_not_added_together(self):
        # 90'000 + 80'000 = 170'000 would pass, but each is below 120'000 and the incomes are not added
        result = route(civil_status="married", spouse_status="spouse_withheld", gross_income=D(90000),
                       spouse_gross_income=D(80000))
        self.assertEqual(result.route, "withholding_only")
        self.assertIn("wh.nov.mandatory.spouses_not_added", result.claims)

    def test_spouse_over_the_limit_triggers_the_household(self):
        result = route(civil_status="married", spouse_status="spouse_withheld", gross_income=D(90000),
                       spouse_gross_income=D(121000))
        self.assertEqual(result.route, "mandatory_nov")

    def test_part_year_arrival_is_annualised(self):
        # arrived 1 September: 4 months in Switzerland. Regular 45'000 x 12 / 4 = 135'000 >= 120'000 -> mandatory
        self.assertEqual(route(gross_income=D(45000), months_liable=4).route, "mandatory_nov")
        # 9 months, 80'000 regular: 80'000 x 12 / 9 = 106'666.67 < 120'000 -> not mandatory
        under = route(gross_income=D(80000), months_liable=9)
        self.assertEqual(under.route, "withholding_only")
        self.assertIn("wh.nov.mandatory.annualise_any_part_year", under.claims)
        # 9 months, 100'000 gross of which 20'000 one-off: (100'000 - 20'000) x 12 / 9 + 20'000 = 126'666.67 -> mandatory
        self.assertEqual(route(gross_income=D(100000), gross_irregular=D(20000), months_liable=9).route, "mandatory_nov")

    def test_part_year_needs_the_months(self):
        result = route(gross_income=D(45000), months_liable=None, arrival_date=None, departure_date="30.09.2025")
        self.assertEqual(result.status, "decided")  # months derived from the departure date: Jan to Sep = 9
        self.assertTrue(any("9 month" in n for n in result.notes))
        result = route(gross_income=D(45000), months_liable=None, arrival_date="01.09.2025", arrival_from="abroad", departure_date=None)
        self.assertTrue(any("4 month" in n for n in result.notes))  # September to December

    def test_income_not_taxed_at_source_triggers_mandatory(self):
        # 3'000 is the inclusive limit for other income (nov.other_income.threshold)
        self.assertEqual(route(other_income=D(2999)).route, "withholding_only")
        result = route(other_income=D(3000))
        self.assertEqual(result.route, "mandatory_nov")
        self.assertEqual([t["id"] for t in result.triggers], ["other_income"])
        # wealth: 80'000 single, 160'000 married (nov.wealth.*)
        self.assertEqual(route(wealth=D(79999)).route, "withholding_only")
        self.assertEqual(route(wealth=D(80000)).route, "mandatory_nov")
        self.assertEqual(route(civil_status="married", wealth=D(100000)).route, "withholding_only")
        self.assertEqual(route(civil_status="married", wealth=D(160000)).route, "mandatory_nov")

    def test_self_employment_and_withholding_tax_refund_and_earlier_nov(self):
        self.assertEqual(route(self_employment=True).route, "mandatory_nov")
        self.assertEqual(route(vst_refund=True).route, "mandatory_nov")
        stays = route(previously_in_nov=True)
        self.assertEqual(stays.route, "mandatory_nov")
        self.assertIn("wh.nov.mandatory.stays_in_later_years", stays.claims)

    def test_missing_fact_says_what_is_needed_and_does_not_guess(self):
        result = route(gross_income=None)
        self.assertEqual(result.status, "needs_facts")
        self.assertIsNone(result.route)
        self.assertTrue(any("gross income" in item for item in result.missing))
        result = route(other_income=None)
        self.assertEqual(result.status, "needs_facts")
        # a trigger that is already known decides, even if another fact is still open
        self.assertEqual(route(gross_income=D(130000), other_income=None).route, "mandatory_nov")
        self.assertEqual(decide_route({"permit": None, "withheld": True}).status, "needs_facts")

    def test_voluntary_request_when_deductions_are_present(self):
        result = route(deduction_signals=["pillar_3a"])
        self.assertEqual(result.route, "voluntary_nov")
        self.assertTrue(result.binds_future_years)
        self.assertEqual(result.deadline, "2026-03-31")
        self.assertIn("wh.nov.voluntary.binds_later_years", result.claims)
        self.assertIn("cannot be withdrawn", result.binding_note)

    def test_household_whose_permit_changed_during_the_year(self):
        # permit C received on 15 June: assessed in the ordinary way for the whole year, withholding stops from July
        result = route(event="c_permit", event_date="15.06.2025")
        self.assertEqual(result.route, "ordinary")
        self.assertEqual(result.deadline, "2026-03-31")  # ordinary return, W25 p. 7 (wh.filing.deadline)
        self.assertIn("wh.switch.c_permit", result.claims)
        self.assertIn("wh.switch.following_month", result.claims)
        self.assertIn("July", result.reason)
        # marriage to a Swiss citizen is the same
        self.assertEqual(route(event="married_swiss_or_c", spouse_status="spouse_ordinary").route, "ordinary")
        # a divorce brings withholding back: mandatory NOV for the year
        self.assertEqual(route(event="separated_or_divorced", previous_spouse_exempt=True).route, "mandatory_nov")
        # an event the sources do not name goes to an advisor
        other = route(event="other")
        self.assertEqual(other.route, "needs_advisor")
        self.assertTrue(other.advisor_reason)

    def test_household_changes_depend_on_continuing_liability(self):
        for event in ("married_swiss_or_c", "spouse_got_c_or_swiss"):
            self.assertEqual(route(event=event, spouse_status="spouse_abroad", civil_status="married").route, "withholding_only")
            self.assertEqual(route(event=event, spouse_status="spouse_ordinary").route, "ordinary")
            self.assertEqual(route(event=event, spouse_status=None).status, "needs_facts")
        self.assertEqual(route(event="separated_or_divorced", permit="permit_c", withheld=False).route, "ordinary")
        self.assertEqual(route(event="spouse_died").status, "needs_facts")
        for day, start in (("10", "11 June"), ("30", "01 July")):
            result = route(event="spouse_died", previous_spouse_exempt=True, event_date=f"{day}.06.2025")
            self.assertEqual(result.route, "needs_advisor")
            self.assertIn(start, result.text())
            self.assertIn("01 July 2025", result.text())
            self.assertNotIn("wh.switch.back_means_nov_whole_year", result.claims)

    def test_an_event_value_that_is_not_listed_goes_to_an_advisor_not_to_a_silent_pass(self):
        for value in ("zzz", "moved to Mars", "C_PERMIT ", 7):
            with self.subTest(event=value):
                result = route(event=value)
                self.assertEqual(result.route, "needs_advisor")
                self.assertTrue(result.advisor_reason)

    def test_the_route_text_names_its_sources_in_words(self):
        result = route(event="c_permit", event_date="15.06.2025")
        text = result.text()
        self.assertIn("Where this comes from", text)
        self.assertRegex(text, r"- .*guid.*, page \d+")           # document name and page
        self.assertNotRegex(text, r"\bwh\.|\bnov\.[a-z]")          # no claim ids in the words the taxpayer reads
        self.assertTrue(result.source_notes)
        self.assertTrue(all("wh." not in note for note in result.source_notes))

    def test_matching_code_does_not_confirm_either_gross_amount(self):
        for key in ("taxable_gross_correct", "rate_gross_correct"):
            for answer in (True, False, None):
                facts = dict(tariff_code="A0N", children_count=0, **{key: answer})
                result = route(**facts)
                self.assertEqual(result.route, "tariff_correction" if answer is False else "withholding_only")
                comparison = compare_voluntary_nov(net_salary=50000, withheld_tax=3000, municipality="Zürich",
                                                   tariff_code="A0N", correct_code="A0N", facts=facts)
                self.assertEqual(comparison.status, CANNOT if answer is False else "ok")
                if not answer:
                    self.assertIn("31 March 2026", result.text())
                    self.assertIn("gross pay", comparison.text())
            for extra in ({"gross_income": 130000}, {"wants_ordinary": True}):
                self.assertIn("withholding liability, taxable gross pay", route(**extra, **{key: False}).text())

    def test_wrong_code_gives_a_recalculation_route(self):
        # code B1Y: married, one earner; but the spouse also works (spouse_withheld) and there are 2 children, not 1
        result = route(civil_status="married", spouse_status="spouse_withheld", gross_income=D(90000),
                       spouse_gross_income=D(40000), spouse_worldwide_income=True, tariff_code="B1Y", children_count=2, church_member=True)
        self.assertEqual(result.route, "tariff_correction")
        self.assertIn("wh.recalc.no_extra_deductions", result.claims)
        # a matching code does not
        ok = route(civil_status="married", spouse_status="spouse_withheld", gross_income=D(90000),
                   spouse_gross_income=D(40000), tariff_code="C2Y", children_count=2, church_member=True)
        self.assertEqual(ok.route, "withholding_only")

    def test_check_support_and_spouse_income_abroad(self):
        for eligible in (0, None):
            self.assertEqual(route(tariff_code="A0N", children_count=1, eligible_children=eligible).route, "withholding_only")
        self.assertEqual(route(civil_status="married", spouse_status="spouse_abroad", tariff_code="B0N",
                               spouse_worldwide_income=True).route, "tariff_correction")

    def test_worldwide_income_resolves_a_no_income_status(self):
        facts = dict(civil_status="married", spouse_status="spouse_no_income", spouse_worldwide_income=True,
                     children_count=0, church_member=False)
        self.assertEqual(route(**facts, tariff_code="B0N").route, "tariff_correction")
        correct = route(**facts, tariff_code="C0N")
        self.assertEqual(correct.route, "withholding_only")
        self.assertNotIn("Does your spouse", correct.text())

    def test_conflicting_followups_do_not_set_a_code(self):
        self.assertIn("How many children", route(tariff_code="A0N", children_count=1, eligible_children=2).text())
        facts = dict(civil_status="married", spouse_status="spouse_withheld", spouse_gross_income=40000, tariff_code="B0N")
        self.assertIn("Does your spouse", route(**facts, spouse_worldwide_income=False).text())
        unsure = route(**facts, spouse_worldwide_income=None)
        self.assertEqual(unsure.route, "withholding_only")
        self.assertIn("Ask the tax office", unsure.text())
        self.assertEqual(route(**facts, spouse_worldwide_income=None, spouse_simplified_only=False).route, "tariff_correction")
        self.assertNotIn("Tell payroll", route(tariff_code="A0N", event="c_permit", event_date="10.06.2025").text())

    def test_tariff_letters_by_civil_status(self):
        # consistent: A single, B married sole earner, C married two earners, H single parent
        cases = [("A0N", "single", None, 0), ("A0N", "divorced", None, 0), ("B1N", "married", "spouse_no_income", 1),
                 ("C1N", "married", "spouse_withheld", 1), ("H1N", "single", None, 1), ("H2N", "divorced", None, 2)]
        for code, civil, spouse, kids in cases:
            with self.subTest(code=code, civil=civil):
                extra = {"spouse_status": spouse, "spouse_gross_income": D(40000)} if spouse else {}
                result = route(civil_status=civil, tariff_code=code, children_count=kids, eligible_children=kids, church_member=False, **extra)
                self.assertEqual(result.route, "withholding_only", result.reason if hasattr(result, "reason") else "")
        # inconsistent: wrong letter for the civil status, or wrong earner pattern
        wrong = [("A0N", "married", None, 0), ("H1N", "married", None, 1), ("B1N", "single", None, 1),
                 ("C1N", "single", None, 1), ("B1N", "married", "spouse_withheld", 1),
                 ("C1N", "married", "spouse_no_income", 1)]
        for code, civil, spouse, kids in wrong:
            with self.subTest(code=code, civil=civil, spouse=spouse):
                extra = {"spouse_status": spouse, "spouse_gross_income": D(40000)} if spouse else {}
                if spouse == "spouse_withheld":
                    extra["spouse_worldwide_income"] = True
                elif spouse == "spouse_no_income":
                    extra["spouse_worldwide_income"] = False
                result = route(civil_status=civil, tariff_code=code, children_count=kids, eligible_children=kids, church_member=False, **extra)
                self.assertEqual(result.route, "tariff_correction")

    def test_payer_and_liability_challenge_are_separate_from_filing(self):
        challenge = route(permit="swiss_citizen")
        self.assertIn("File your ordinary return by 31 March 2026", challenge.text())
        for payer in (False, None, True):
            row = {"amount": 75000}
            row["swiss_payer"] = payer
            facts = facts_from_answers(answered(wt_gross_income=[row]))
            result = route(swiss_payer=facts["swiss_payer"])
            self.assertEqual(result.route, "withholding_only" if payer else "needs_advisor")
            self.assertIn("31 March 2026", result.text())

    def test_unsettled_payer_or_spouse_cannot_hide_a_duty(self):
        unconfirmed = route(other_income=5000, swiss_payer=None, confirmed_gross=D(0), months_liable=9, departure_date="30.09.2025")
        self.assertNotIn("scaled your income", unconfirmed.text())
        for extra in (dict(other_income=5000), dict(self_employment=True), dict(vst_refund=True), dict(previously_in_nov=True)):
            self.assertEqual(route(swiss_payer=None, **extra).route, "mandatory_nov")
        for event in ("spouse_died", "separated_or_divorced"):
            self.assertEqual(route(event=event, previous_spouse_exempt=False).route, "withholding_only")
            self.assertEqual(route(event=event).status, "needs_facts")
            self.assertEqual(route(event=event, previous_spouse_exempt=None).route, "needs_advisor")
            self.assertEqual(route(event=event, gross_income=130000).route, "mandatory_nov")

    def test_swiss_or_c_holders_are_not_taxed_at_source(self):
        self.assertEqual(route(permit="permit_c", withheld=False).route, "ordinary")
        self.assertEqual(route(permit="swiss_citizen", withheld=False).route, "ordinary")
        self.assertEqual(route(permit="permit_c", withheld=True).route, "tariff_correction")
        # spouse is Swiss: the household is not taxed at source
        self.assertEqual(route(civil_status="married", spouse_swiss_or_c=True, spouse_status="spouse_ordinary",
                               withheld=False).route, "ordinary")

    def test_advisor_cases_name_their_reason(self):
        for changes in ({"permit": "permit_g"}, {"residence_type": "weekly_resident"}, {"residence_type": "cross_border"},
                        {"permit": "other"}, {"canton": "Bern"}, {"withheld": False}, {"foreign_property": True}):
            with self.subTest(changes):
                result = route(**changes)
                self.assertEqual(result.route, "needs_advisor")
                self.assertTrue(result.advisor_reason)

    def test_abroad_joint_denominator_and_alternative(self):
        for status in ("spouse_abroad", None):
            result = route(permit="permit_g", spouse_status=status)
            self.assertIn("both spouses", result.text())
            self.assertIn("comparable", result.text())
            self.assertEqual(result.deadline, "2026-03-31")

    def test_quasi_resident_does_not_apply_to_zurich_residents(self):
        result = route()
        self.assertIn("wh.quasi_resident.abroad_only", result.claims)
        self.assertTrue(any("quasi-resident" in n for n in result.notes))

    def test_spouse_abroad(self):
        self.assertEqual(route(civil_status="married", spouse_status="spouse_abroad").route, "withholding_only")
        self.assertEqual(route(civil_status="married", spouse_status="spouse_abroad", other_income=D(5000)).route, "mandatory_nov")
        self.assertEqual(route(civil_status="married", spouse_status="spouse_abroad",
                               deduction_signals=["alimony"]).route, "needs_advisor")

    def test_only_voluntary_requests_expire_early(self):
        # 80,000 over nine months stays below the annualised threshold.
        for departure, voluntary in [(None, "2026-03-31"), ("30.09.2025", "2025-09-30"),
                                     ("15.02.2026", "2026-02-15"), ("01.04.2026", "2026-03-31")]:
            with self.subTest(departure=departure):
                facts = dict(gross_income=D(80000), departure_date=departure, deregistered_date=departure,
                             months_liable=9 if departure == "30.09.2025" else 12)
                request = route(**facts, deduction_signals=["pillar_3a"])
                self.assertEqual((request.route, request.deadline), ("voluntary_nov", voluntary))
                correction = route(**facts, tariff_code="B0N")
                self.assertEqual((correction.route, correction.deadline), ("tariff_correction", "2026-03-31"))
                for mandatory in (route(**facts, other_income=5000), route(**facts, event="separated_or_divorced", previous_spouse_exempt=True)):
                    self.assertEqual((mandatory.route, mandatory.deadline), ("mandatory_nov", "2026-03-31"))
                    self.assertNotIn("wh.nov.voluntary.departure_deadline", mandatory.claims)
                self.assertNotIn("wh.nov.voluntary.departure_deadline", correction.claims)
                self.assertIn("Tariff correction deadline: 31 March 2026", route(**facts).deadline_text)

    def test_both_deadlines_are_visible(self):
        facts = dict(departure_date="30.09.2025", deregistered_date="30.09.2025", months_liable=9, gross_income=80000)
        comparison = compare_voluntary_nov(net_salary=60000, withheld_tax=5000, municipality="Zürich",
                                           part_year=True, months_liable=9, facts=facts)
        for text in (route(**facts).text(), route(**facts, wants_ordinary=True, tariff_code="B0N").text(), comparison.text()):
            self.assertIn("30 September 2025", text)
            self.assertIn("Tariff correction deadline: 31 March 2026", text)
        leaving = next(s for s in load_suggestions() if s["id"] == "wh-leaving")
        self.assertIn("Tariff corrections and mandatory requests", leaving["text"])

    def test_departure_without_deregistration_and_distinct_dates(self):
        facts = dict(departure_date="30.09.2025", wants_ordinary=True, months_liable=9, gross_income=80000)
        planned = route(**facts)
        self.assertEqual(planned.deadline, "2025-09-30")
        self.assertIn("at the latest", planned.deadline_text)
        self.assertIn("send the request before you deregister", planned.deadline_text)
        earlier = route(**facts, deregistered_date="25.09.2025")
        self.assertEqual(earlier.deadline, "2025-09-25")
        self.assertIn("the day you deregister", earlier.deadline_text)
        self.assertIn("Send the request before you deregister", earlier.deadline_text)
        late = route(**facts, deregistered_date="15.10.2025")
        self.assertEqual(late.deadline, "2025-09-30")
        self.assertIn("at the latest", late.deadline_text)
        april = route(departure_date="15.04.2026", wants_ordinary=True)
        self.assertEqual(april.deadline, "2026-03-31")
        self.assertIn("send the request before you deregister", april.deadline_text)
        self.assertNotIn("wh.nov.mandatory.annualise_any_part_year", april.claims)

    def test_intake_departure_can_be_after_year_end_or_unknown(self):
        question = next(q for q in QUESTIONS["questions"] if q["id"] == "wt_departure_date")
        answers = answered(quellensteuer=True, cross_border_move=False, wt_departure_date="15.02.2026")
        self.assertFalse(evaluate(question["skip_if"], answers))
        self.assertTrue(evaluate(question["skip_if"], answered(quellensteuer=False)))
        facts = facts_from_answers(answers)
        self.assertIsNone(facts.get("deregistered_date"))
        february = route(departure_date=facts["departure_date"], wants_ordinary=True)
        self.assertEqual(february.deadline, "2026-02-15")
        self.assertIn("at the latest", february.deadline_text)
        answers["wt_departure_date"] = {"status": "pending"}
        unknown = facts_from_answers(answers)["departure_date"]
        for wants in (True, False):
            result = route(departure_date=unknown, wants_ordinary=wants)
            self.assertIn("31 March 2026", result.deadline_text)
            self.assertIn("send the request before you deregister", result.deadline_text)
        comparison = compare_voluntary_nov(net_salary=60000, withheld_tax=5000, municipality="Zürich")
        self.assertIn("send the request before you deregister", comparison.text())

    def test_mandatory_electronic_request_has_its_own_authority(self):
        result = route(other_income=5000)
        self.assertIn("wh.nov.mandatory.request_for_other_triggers", result.claims)
        self.assertNotIn("wh.nov.voluntary.electronic_both_spouses", result.claims)
        request = " ".join([result.deadline_text, *result.what_to_do])
        self.assertIn("Rz 14 (2)", request)
        self.assertIn("both spouses", request)
        self.assertIn("electronically", request)
        self.assertNotIn("ZHServices", request)
        self.assertTrue(any("ZHServices" in note and "gross pay" in note for note in result.notes))

    def test_figures_are_labelled_provisional_only_while_the_pack_is_a_candidate(self):
        self.assertNotIn("PROVISIONAL", route().label.upper())            # the shipped pack is reviewed
        with tempfile.TemporaryDirectory() as tmp:
            candidate_pack(Path(tmp))
            book = load_book(2025, Path(tmp))
            self.assertIn("PROVISIONAL", decide_route({**BASE}, book=book).label.upper())

    def test_facts_from_answers(self):
        answers = answered(residence_permit="permit_b", quellensteuer=True, civil_status_dec31="single", wt_gross_income=[{"swiss_payer": True, "amount": 50000}, {"swiss_payer": True, "amount": 40000}],
                           wt_untaxed="none", self_employment=False, wt_previous_nov=False, wt_vst_refund=False,
                           pillar_3a=True, children=False, wt_months_in_ch=12)
        facts = facts_from_answers(answers)
        self.assertEqual(facts["gross_income"], D(90000))
        self.assertEqual(facts["other_income"], D(0))
        self.assertEqual(facts["children_count"], 0)
        self.assertEqual(facts["deduction_signals"], ["pillar_3a"])
        self.assertEqual(decide_route(facts).route, "voluntary_nov")
        # a "not sure" answer is a missing fact, never a value
        answers["wt_untaxed"] = {"status": "pending"}
        self.assertIsNone(facts_from_answers(answers)["other_income"])
        self.assertEqual(decide_route(facts_from_answers(answers)).status, "needs_facts")


class ArrivalOriginTests(unittest.TestCase):
    """Arrival during the year: from abroad (income from the arrival date) or from another canton (the whole year)."""

    def test_unknown_origin_is_asked_not_guessed(self):
        for changes in ({"arrival_date": "01.07.2025"}, {"moved_during_year": True}):
            result = route(months_liable=None, **changes)
            self.assertEqual(result.status, "needs_facts", changes)
            self.assertTrue(any("where you lived before" in m for m in result.missing))
        # a move inside the canton, or no move, asks nothing
        self.assertEqual(route(moved_during_year=True, moved_from="same_canton").status, "decided")
        self.assertEqual(route(moved_during_year=False).status, "decided")

    def test_from_abroad_the_limit_is_tested_on_the_income_scaled_from_the_arrival_date(self):
        # arrived 1 July: 6 months. 59'999 x 12 / 6 = 119'998 < 120'000; 60'000 x 12 / 6 = 120'000 reaches the limit
        base = dict(months_liable=None, arrival_date="01.07.2025", arrival_from="abroad")
        below, at = route(gross_income=D(59999), **base), route(gross_income=D(60000), **base)
        self.assertEqual((below.route, at.route), ("withholding_only", "mandatory_nov"))
        self.assertIn("wh.part_year.arrival_income_from_arrival", below.claims)
        self.assertTrue(any("6 month" in n for n in below.notes))

    def test_the_entry_month_counts_by_its_days_out_of_30(self):
        # arrived 16 March: 16 of 31 days left in March count as 16/30, plus 9 full months = 9.5333 months
        # 95'333 x 12 / 9.5333 = 119'999.6 (below); 95'334 x 12 / 9.5333 = 120'000.8 (reaches the limit)
        base = dict(months_liable=None, arrival_date="16.03.2025", arrival_from="abroad")
        self.assertEqual(route(gross_income=D(95333), **base).route, "withholding_only")
        self.assertEqual(route(gross_income=D(95334), **base).route, "mandatory_nov")

    def test_from_another_canton_zurich_taxes_the_whole_year_and_nothing_is_scaled(self):
        base = dict(months_liable=None, arrival_date="01.07.2025", arrival_from="canton")
        # the same income that reaches the limit when scaled from abroad is below it here: the whole year counts as it is
        result = route(gross_income=D(60000), **base)
        self.assertEqual(result.route, "withholding_only")
        self.assertIn("wh.part_year.arrival_from_canton_whole_year", result.claims)
        self.assertNotIn("wh.nov.mandatory.annualise_part_year", result.claims)
        self.assertEqual(route(gross_income=D(119999), **base).route, "withholding_only")
        self.assertEqual(route(gross_income=D(120000), **base).route, "mandatory_nov")

    def test_the_intake_answers_carry_the_origin(self):
        abroad = facts_from_answers(answered(cross_border_move=True, wt_arrival_date="01.07.2025"))
        self.assertEqual(abroad["arrival_from"], "abroad")
        canton = facts_from_answers(answered(moved_during_year=True, wt_moved_from="canton"))
        self.assertEqual(canton["arrival_from"], "canton")
        self.assertIsNone(facts_from_answers(answered(moved_during_year=True))["arrival_from"])
        same = facts_from_answers(answered(moved_during_year=True, wt_moved_from="same_canton", wt_arrival_date="01.07.2025"))
        self.assertIsNone(same["arrival_date"])
        questions = {q["id"]: q for q in QUESTIONS["questions"]}
        self.assertEqual([c["value"] for c in questions["wt_moved_from"]["choices"]], ["same_canton", "canton", "abroad"])

    def test_the_comparison_receives_the_same_arrival_facts(self):
        from tools.withholding import arrival_facts
        facts = {"arrival_date": "16.03.2025", "arrival_from": "abroad"}
        self.assertEqual(arrival_facts(facts, 2025), {"arrived_in_year": True, "arrival_from": "abroad", "entry_exit_days": 16})
        self.assertEqual(arrival_facts({"arrival_from": "canton"}, 2025), {"arrived_in_year": True, "arrival_from": "canton"})
        self.assertEqual(arrival_facts({}, 2025), {"arrived_in_year": False, "arrival_from": None})
        self.assertEqual(arrival_facts({"arrival_date": "01.07.2025"}, 2025)["arrival_from"], None)


class ComparisonTests(unittest.TestCase):
    def test_request_pays_off(self):
        # Single, net salary 80'000, Zürich (state 98% + municipal 119% = 217%), no church. Withheld 9'000 (made up).
        # Deductions: other professional costs 3% = 2'400 (min 2'000, max 4'000); insurance paid 3'000 capped at 2'900
        # (canton) / 1'800 (federal); pillar 3a 7'258.
        # Canton: taxable 80'000 - 2'400 - 2'900 - 7'258 = 67'442. Basic tax by slice (tariff.zh.income.single):
        #   0% to 6'900; 2% x 4'900 = 98; 3% x 4'800 = 144; 4% x 7'900 = 316; 5% x 9'600 = 480; 6% x 11'000 = 660;
        #   7% x 12'900 = 903; 8% x (67'442 - 58'000 = 9'442) = 755.36  -> 3'356.36; x 2.17 = 7'283.30
        # Federal: taxable 80'000 - 2'400 - 1'800 - 7'258 = 68'542, rounded down to 68'500. Table: 819.90 at 65'000,
        #   968.40 at 70'000 -> 2.97 per 100; 35 steps -> 819.90 + 103.95 = 923.85 (tax rounded down to 0.05).
        # Ordinary total 7'283.30 + 923.85 = 8'207.15; effect 9'000 - 8'207.15 = 792.85 less with an ordinary assessment.
        deductions = standard_deductions(BOOK.fresh(), net_salary=80000, insurance_paid=3000, subsidy_remaining=0, pillar_3a_paid=7258)
        self.assertEqual([d["id"] for d in deductions], ["professional_flat_own", "insurance", "pillar_3a"])
        result = compare_voluntary_nov(net_salary=80000, withheld_tax=9000, deductions=deductions, municipality="Zürich")
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.recommendation, "voluntary_nov")
        # (exact: 3'356.36 x 2.17 = 7'283.3012, so 8'207.1512 and 792.8488; compared to the cent)
        cent = D("0.01")
        self.assertEqual(result.option("voluntary_nov").tax_effect["total"].quantize(cent), D("792.85"))
        self.assertEqual(result.tax_by_option["voluntary_nov"].quantize(cent), D("8207.15"))
        self.assertEqual(result.tax_by_option["stay"], D(9000))
        self.assertIn("792.85", result.text())
        # the three options, the correction alternative has no amount and says why
        self.assertEqual([o.id for o in result.options], ["stay", "voluntary_nov", "tariff_correction"])
        self.assertIsNone(result.option("tariff_correction").tax_effect["total"])
        self.assertNotIn("provisional", result.text().lower())             # the shipped pack is reviewed
        self.assertIn("cannot take the request back", result.text())

    def test_request_does_not_pay_off(self):
        # Single, net 50'000, Zürich, withheld 4'000 (made up). Only the flat 3% = 1'500 -> minimum 2'000 applies.
        # Canton: 48'000: 0% to 6'900, then 98 + 144 + 316 + 480 + 660 = 1'698 to 45'100; 7% x 2'900 = 203 -> 1'901; x 2.17 = 4'125.17
        # Federal: 48'000 is a table row: 348.00 (single).
        # Ordinary total 4'125.17 + 348.00 = 4'473.17 -> 473.17 MORE than the 4'000 withheld.
        deductions = standard_deductions(BOOK.fresh(), net_salary=50000)
        result = compare_voluntary_nov(net_salary=50000, withheld_tax=4000, deductions=deductions, municipality="Zürich")
        self.assertEqual(result.recommendation, "stay")
        self.assertEqual(result.option("voluntary_nov").tax_effect["total"], D("-473.17"))
        self.assertIn("473.17 more", result.text())
        self.assertIn("bind", result.text())  # a request binds the following years
        for claim_id in ("wh.nov.voluntary.binds_later_years", "wh.nov.voluntary.irrevocable"):
            self.assertIn(claim_id, result.claims_used)

    def test_wealth_gives_no_winner(self):
        deductions = standard_deductions(BOOK.fresh(), net_salary=80000)
        result = compare_voluntary_nov(net_salary=80000, withheld_tax=9000, deductions=deductions, municipality="Zürich", wealth=50000)
        self.assertEqual(result.status, "partial")
        self.assertIsNone(result.recommendation)

    def test_missing_facts_cannot_be_quantified(self):
        self.assertEqual(compare_voluntary_nov(net_salary=80000, withheld_tax=9000).status, CANNOT)  # no municipality
        self.assertEqual(compare_voluntary_nov(net_salary=0, withheld_tax=1, municipality="Zürich").status, CANNOT)
        part = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", part_year=True)
        self.assertEqual(part.status, CANNOT)
        couple = compare_voluntary_nov(net_salary=80000, withheld_tax=9000, municipality="Zürich", marital="married")
        self.assertEqual(couple.status, CANNOT)  # whether the spouse earns is unknown
        self.assertIn("spouse", couple.reason)

    def test_empty_book_cannot_quantify(self):
        from tools.comparisons import ClaimBook
        empty = ClaimBook(2025, {}, {}, {}, status="candidate", label="PROVISIONAL: test", figures_allowed=True, provisional_note="")
        result = compare_voluntary_nov(net_salary=80000, withheld_tax=9000, municipality="Zürich", book=empty)
        self.assertEqual(result.status, CANNOT)


class CreditTests(unittest.TestCase):
    def test_withheld_tax_is_credited_exactly_once(self):
        # liabilities 7'283.30 (canton and municipality) + 923.85 (federal) = 8'207.15; withheld 9'000 in two statements
        # (5'000 + 4'000) -> refund 792.85. The federal tax is covered first (923.85), the rest goes to canton and municipality.
        out = credit_withheld(tax_year=2025, cantonal_municipal_tax=D("7283.30"), federal_tax=D("923.85"),
                              withheld_statements=[{"id": "employer-a", "amount": 5000}, {"id": "employer-b", "amount": 4000}])
        self.assertEqual(out.estimate.net_credit_minus_liability, D("792.85"))
        self.assertEqual(out.estimate.result_kind, "estimated refund")
        self.assertEqual(out.credited_total, D(9000))
        self.assertEqual(out.federal_share, D("923.85"))
        self.assertEqual(out.cantonal_municipal_share, D("8076.15"))
        self.assertEqual(len(out.estimate.added_credit_ids), 2)

    def test_no_double_credit(self):
        stmt = {"id": "employer-a", "amount": 5000}
        with self.assertRaises(CalculationError):
            credit_withheld(tax_year=2025, cantonal_municipal_tax=D("7283.30"), federal_tax=D("923.85"),
                            withheld_statements=[stmt, dict(stmt)])

    def test_no_missing_credit(self):
        without = credit_withheld(tax_year=2025, cantonal_municipal_tax=D("7283.30"), federal_tax=D("923.85"), withheld_statements=[])
        self.assertEqual(without.estimate.net_credit_minus_liability, D("-8207.15"))
        self.assertEqual(without.estimate.result_kind, "estimated payment")
        one = credit_withheld(tax_year=2025, cantonal_municipal_tax=D("7283.30"), federal_tax=D("923.85"),
                              withheld_statements=[{"id": "x", "amount": 9000}])
        self.assertEqual(one.estimate.net_credit_minus_liability - without.estimate.net_credit_minus_liability, D(9000))


class IntakeAndTriageTests(unittest.TestCase):
    QS = {q["id"]: q for q in QUESTIONS["questions"]}

    def skipped(self, qid, **values):
        return evaluate(self.QS[qid]["skip_if"], answered(**values))

    def test_the_section_is_off_unless_tax_is_withheld(self):
        wt = [q for q in QUESTIONS["questions"] if q["section"] == "withholding" and q["id"] != "quellensteuer"]
        self.assertGreaterEqual(len(wt), 23)
        for q in wt:
            with self.subTest(q["id"]):
                self.assertTrue(self.skipped(q["id"], quellensteuer=False))
                self.assertIsNot(evaluate(q["skip_if"], answered(quellensteuer=True)), True)  # on when tax is withheld

    def test_follow_up_questions_switch_on_only_when_relevant(self):
        self.assertTrue(self.skipped("wt_permit_change_date", quellensteuer=True, wt_permit_change="none"))
        self.assertFalse(self.skipped("wt_permit_change_date", quellensteuer=True, wt_permit_change="c_permit"))
        self.assertTrue(self.skipped("wt_gross_income_spouse", quellensteuer=True, wt_spouse_status="no_spouse"))
        self.assertFalse(self.skipped("wt_gross_income_spouse", quellensteuer=True, wt_spouse_status="spouse_withheld"))
        self.assertTrue(self.skipped("wt_untaxed_income_amount", quellensteuer=True, wt_untaxed="none"))
        self.assertFalse(self.skipped("wt_untaxed_income_amount", quellensteuer=True, wt_untaxed="both"))
        self.assertTrue(self.skipped("wt_untaxed_wealth_amount", quellensteuer=True, wt_untaxed="income"))
        self.assertTrue(self.skipped("wt_arrival_date", quellensteuer=True, cross_border_move=False))
        self.assertTrue(self.skipped("wt_children_count", quellensteuer=True, children=False))

    def test_each_question_is_plain_and_has_not_sure(self):
        for q in QUESTIONS["questions"]:
            if q["id"].startswith("wt_"):
                self.assertTrue(q["example"] and q["why_it_matters"] and q["term_de"] in q["text"])
                self.assertEqual(q["unsure"]["label"], "Not sure")

    def test_documents_are_listed_for_the_new_facts(self):
        docs = {d["id"]: d for d in json.loads((ROOT / "modules/02-documents/document-catalog.json").read_text(encoding="utf8"))["documents"]}
        for doc_id, question in (("wage-statement-withheld", "wt_withheld_total"), ("prior-nov-decision", "wt_previous_nov"),
                                 ("nov-request-form", "wt_wants_nov"), ("foreign-tax-certificate", "wt_foreign_tax_paid")):
            self.assertEqual(docs[doc_id]["trigger_question_ids"], [question])

    def test_triage_flags_the_withholding_cases(self):
        base = {"t_canton": "yes", "t_self_employed": "no", "t_household": "alone", "t_property": "no",
                "t_securities_abroad": "none", "t_home_office_commute": "none", "t_withheld": "no",
                "t_permit": "swiss", "t_arrival_departure": "no"}
        self.assertEqual(triage(base)["result"], "simple")
        for changes in ({"t_withheld": "yes", "t_gross_over": "no"}, {"t_permit": "foreign_c"},
                        {"t_withheld": "yes", "t_gross_over": "yes"}, {"t_arrival_departure": "yes"}):
            with self.subTest(changes):
                self.assertEqual(triage({**base, **changes})["result"], "complex")


class SuggestionTests(unittest.TestCase):
    def test_every_claim_exists_and_every_trigger_uses_a_real_question(self):
        ids = {q["id"] for q in QUESTIONS["questions"]}
        for s in load_suggestions():
            with self.subTest(s["id"]):
                for claim_id in s["claims"]:
                    self.assertTrue(BOOK.has(claim_id), claim_id)
                text = json.dumps(s["when"])
                for qid in re.findall(r'"question": "([a-z0-9_]+)"', text):
                    self.assertIn(qid, ids)

    def test_trigger_conditions(self):
        out = triggered_suggestions(answered(quellensteuer=True, pillar_3a=True, alimony=False))
        self.assertEqual([s["id"] for s in out], ["wh-pillar-3a"])
        self.assertEqual(triggered_suggestions(answered(quellensteuer=False, pillar_3a=True)), [])
        self.assertEqual(triggered_suggestions({"quellensteuer": {"status": "pending"}, "pillar_3a": {"status": "answered", "value": True}}), [])

    def test_the_lever_lists_its_tools_without_touching_the_comparison_list(self):
        catalog = json.loads((ROOT / "modules/06-optimization/lever-catalog.json").read_text(encoding="utf8"))
        lever = next(x for x in catalog["levers"] if x["id"] == "voluntary-ordinary-assessment")
        self.assertNotIn("comparisons", lever)
        self.assertIn("tools/withholding/compare.py", lever["tools"])


class ClaimTests(unittest.TestCase):
    def test_candidate_status_and_labels(self):
        self.assertFalse(WH["candidate_only"])
        pack = json.loads((ROOT / "rules/2025/pack.json").read_text(encoding="utf8"))
        entry = next(e for e in pack["claim_files"] if e["file"] == "withholding-2025.json")
        self.assertEqual(entry["status"], "reviewed")
        self.assertNotIn("PROVISIONAL", BOOK.fresh().label.upper())
        with tempfile.TemporaryDirectory() as tmp:                           # the candidate behaviour, on a candidate copy
            candidate_pack(Path(tmp))
            self.assertIn("PROVISIONAL", load_book(2025, Path(tmp)).fresh().label.upper())

    def test_every_claim_has_tier_page_hash_and_a_german_quote(self):
        for cid, item in WH["claims"].items():
            with self.subTest(cid):
                self.assertIn(item["source_tier"], (1, 2, 3))
                src = item["source"]
                self.assertTrue(src["pdf_page"] >= 1 and src["locator"].strip() and re.fullmatch(r"[0-9a-f]{64}", src["sha256"]))
                self.assertEqual(item["tax_year"], 2025)

    def test_review_queue_lists_every_new_claim_and_the_unconfirmed_list(self):
        queue = (ROOT / "rules/2025/REVIEW-QUEUE.md").read_text(encoding="utf8")
        for cid in WH["claims"]:
            self.assertIn(f"| {cid} |", queue)
        self.assertIn("Not confirmed by an official source", queue)

    @unittest.skipUnless(CACHE and shutil.which("pdftotext"), "needs TAX_SKILL_SOURCE_DIR and pdftotext (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_cached_files_match_hashes_and_quotes_are_on_the_stated_page(self):
        for doc_id, doc in WH["documents"].items():
            self.assertEqual(hashlib.sha256((Path(CACHE) / doc["cache_filename"]).read_bytes()).hexdigest(), doc["sha256"], doc_id)
        for cid, item in WH["claims"].items():
            source = item["source"]
            doc = BOOK.documents[source["document_id"]]
            path = Path(CACHE) / doc["cache_filename"]
            self.assertTrue(page_contains(path, source["pdf_page"], source["locator"]), cid)


if __name__ == "__main__":
    unittest.main()
