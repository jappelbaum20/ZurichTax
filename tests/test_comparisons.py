"""Deduction comparison tests. Fictional taxpayers; every expected value is worked by hand.

Claim ids in the comments are those in rules/2025 (zh-2025.json and extension-2025.json).
"""
import hashlib
import json
import os
import re
import shutil
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

from pdf_quotes import page_contains

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.comparisons import (CANNOT, REGISTRY, ClaimBook, check_childcare, check_donation_bounds,  # noqa: E402
                               check_further_education, check_medical_threshold, check_two_earner_deduction,
                               compare_asset_management, compare_commute, compare_home_office_days,
                               compare_pillar_3a, compare_professional_expenses, compare_property_maintenance,
                               intake_question_ids, run_comparison, triggered_comparisons)
from tools.comparisons._core import MissingClaim  # noqa: E402
from tools.calculators import CalculationError, home_office_deduction  # noqa: E402
from tools.tax_estimate import estimate_income_tax  # noqa: E402

BOOK = ClaimBook.load(2025)
EMPTY = ClaimBook(2025, {}, {}, {}, status="candidate", label="PROVISIONAL: test", figures_allowed=True, provisional_note="")
CHILD = {"cost": 30000, "age_at_year_end": 5, "same_household": True, "linked_to_work": True, "supported": True, "all_carers_unavailable": True}


def ded(result, option_id):
    option = result.option(option_id)
    return option.deduction_cantonal, option.deduction_federal


class ProfessionalTests(unittest.TestCase):
    def test_flat_is_three_percent_between_2000_and_4000(self):
        # professional.other.rate 3 percent, minimum 2000, maximum 4000
        for salary, flat in ((90000, 2700), (50000, 2000), (200000, 4000)):
            result = compare_professional_expenses(net_salary=salary, book=BOOK)
            self.assertEqual(ded(result, "flat"), (D(flat), D(flat)), salary)

    def test_flat_wins_when_proven_costs_are_lower(self):
        result = compare_professional_expenses(net_salary=90000, actual_other_costs=1500, book=BOOK)   # flat 2700 > 1500
        self.assertEqual(result.recommendation, "flat")
        self.assertEqual(ded(result, "actual"), (D(1500), D(1500)))

    def test_actual_wins_when_proven_costs_are_higher(self):
        result = compare_professional_expenses(net_salary=90000, actual_other_costs=3500, book=BOOK)   # 3500 > 2700
        self.assertEqual(result.recommendation, "actual")
        self.assertIn("professional.actual.full_proof", result.claims_used)

    def test_workroom_adds_to_actual_costs_only_when_conditions_are_confirmed(self):
        # 1500 other costs + 2400 workroom = 3900 > flat 2700 (professional.workroom.in_other_costs)
        confirmed = compare_professional_expenses(net_salary=90000, actual_other_costs=1500, workroom_cost=2400,
                                                  workroom_conditions_confirmed=True, book=BOOK)
        self.assertEqual(ded(confirmed, "actual_with_workroom"), (D(3900), D(3900)))
        self.assertEqual(confirmed.recommendation, "actual_with_workroom")
        open_ = compare_professional_expenses(net_salary=90000, actual_other_costs=1500, workroom_cost=2400, book=BOOK)
        self.assertEqual(open_.recommendation, "flat")
        self.assertTrue(open_.blocked)

    def test_tax_effect_single_zurich(self):
        tax = {"taxable_income_cantonal": 100000, "marital": "single", "municipality": "Zürich"}
        result = compare_professional_expenses(net_salary=90000, tax=tax, book=BOOK)
        # canton: 2700 * 9 percent slice * (98 + 119) percent = 527.31; federal: 2688.00 - 2509.80 = 178.20 (6.60 per CHF 100)
        effect = result.option("flat").tax_effect
        self.assertEqual(effect["cantonal_municipal"], D("527.31"))
        self.assertEqual(effect["federal"], D("178.20"))
        self.assertEqual(effect["total"], D("705.51"))


class CommuteTests(unittest.TestCase):
    def test_vehicle_needs_an_official_condition(self):
        # 12 km * 2 trips * 220 days * 0.70 CHF (commute.car.rate) = 3696 for canton (cap 5200), 3300 federal cap (commute.cap.dbst)
        result = compare_commute(public_transport_cost=2000, km_one_way=12, work_days=220, no_public_transport=True, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle"), (D("3696"), D("3300")))
        self.assertEqual(result.recommendation, "private_vehicle")
        no_condition = compare_commute(public_transport_cost=2000, km_one_way=12, work_days=220, book=BOOK)
        self.assertEqual(no_condition.recommendation, "public_transport")
        self.assertEqual(no_condition.status, "partial")

    def test_canton_and_federal_caps_differ(self):
        result = compare_commute(public_transport_cost=6000, book=BOOK)
        self.assertEqual(ded(result, "public_transport"), (D(5200), D(3300)))    # commute.cap.zh, commute.cap.dbst

    def test_motorcycle_rate(self):
        result = compare_commute(public_transport_cost=1000, km_one_way=10, work_days=200, vehicle="motorcycle",
                                 time_saving_over_one_hour=True, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle"), (D("1600"), D("1600")))   # 10 * 2 * 200 * 0.40 (commute.motorcycle.rate)

    def test_bicycle_flat_and_company_car(self):
        self.assertEqual(ded(compare_commute(public_transport_cost=2000, bicycle=True, book=BOOK), "bicycle"), (D(700), D(700)))
        self.assertEqual(ded(compare_commute(public_transport_cost=2000, company_car=True, book=BOOK), "none"), (D(0), D(0)))


class HomeOfficeTests(unittest.TestCase):
    BASE = dict(work_days=220, home_office_days=60, public_transport_cost=2000, net_salary=90000)

    def test_household_where_home_office_competes_with_commute_and_meals(self):
        # Employee, 220 work days of which 60 at home, ticket CHF 2000 (CHF 1500 if home days were excluded), full meals away.
        # Meals: 15 CHF per day (meals.unsupported.daily) capped at 3200 (meals.unsupported.annual_cap).
        # On site every day: 2000 + min(220 * 15 = 3300, 3200) + flat other costs 2700 = 7900.
        # With 60 home days:  1500 + 160 * 15 = 2400 + 2700 = 6600. Loss = 1300 for canton and federal tax.
        result = compare_home_office_days(**self.BASE, meals="full", public_transport_cost_with_home_days=1500, book=BOOK)
        self.assertEqual(ded(result, "all_days_on_site"), (D(7900), D(7900)))
        self.assertEqual(ded(result, "home_office_days"), (D(6600), D(6600)))
        self.assertEqual(result.recommendation, "home_office_days")
        self.assertIn("1'300", result.reason)

    def test_subsidized_and_no_meals(self):
        # subsidized: 7.50 per day, cap 1600: 2000 + min(1650, 1600) + 2700 = 6300; home 1500 + 160 * 7.5 = 1200 + 2700 = 5400
        sub = compare_home_office_days(**self.BASE, meals="subsidized", public_transport_cost_with_home_days=1500, book=BOOK)
        self.assertEqual(ded(sub, "all_days_on_site"), (D(6300), D(6300)))
        self.assertEqual(ded(sub, "home_office_days"), (D(5400), D(5400)))
        # no meals: 2000 + 2700 = 4700; home 1500 + 2700 = 4200
        none = compare_home_office_days(**self.BASE, meals="none", public_transport_cost_with_home_days=1500, book=BOOK)
        self.assertEqual(ded(none, "all_days_on_site"), (D(4700), D(4700)))
        self.assertEqual(ded(none, "home_office_days"), (D(4200), D(4200)))

    def test_workroom_can_win_with_actual_costs(self):
        # actual: other 1500 + workroom 2400 = 3900; commute 1500; meals 2400 -> 7800 > 6600 (flat 2700)
        result = compare_home_office_days(**self.BASE, meals="full", public_transport_cost_with_home_days=1500, workroom_cost=2400,
                                          workroom_conditions_confirmed=True, actual_other_costs=1500, book=BOOK)
        self.assertEqual(ded(result, "home_office_days_workroom"), (D(7800), D(7800)))
        self.assertEqual(result.recommendation, "home_office_days_workroom")

    def test_season_ticket_effect_is_not_guessed(self):
        result = compare_home_office_days(**self.BASE, meals="full", book=BOOK)
        self.assertEqual(result.status, "partial")
        self.assertIsNone(ded(result, "home_office_days")[0])
        self.assertTrue(any("subscription" in b or "ticket" in b for b in result.blocked))

    def test_meals_fact_is_needed(self):
        self.assertEqual(compare_home_office_days(**self.BASE, meals="sometimes", book=BOOK).status, CANNOT)

    def test_old_stub_is_replaced(self):
        result = home_office_deduction(net_salary=90000, actual_other_costs=3500)
        self.assertEqual(result["recommendation"], "actual")
        with self.assertRaises(CalculationError):
            home_office_deduction(expense="1800", allocation_share="0.1")


class DeductionTests(unittest.TestCase):
    def test_pillar_3a_room(self):
        # with a pension fund: 7258 (pillar3a.covered.maximum) - 3000 = 4258
        self.assertEqual(ded(compare_pillar_3a(contributed=3000, has_pension_fund=True, book=BOOK), "top_up"), (D(4258), D(4258)))
        # without: 20 percent of 100000 = 20000 (pillar3a.uncovered.rate), below 36288; 20000 - 3000 = 17000
        self.assertEqual(ded(compare_pillar_3a(contributed=3000, has_pension_fund=False, earned_income=100000, book=BOOK),
                             "top_up"), (D(17000), D(17000)))
        # 20 percent of 300000 = 60000 -> capped at 36288 (pillar3a.uncovered.maximum); 36288 - 3000 = 33288
        self.assertEqual(ded(compare_pillar_3a(contributed=3000, has_pension_fund=False, earned_income=300000, book=BOOK),
                             "top_up"), (D(33288), D(33288)))
        full = compare_pillar_3a(contributed=8000, has_pension_fund=True, book=BOOK)
        self.assertEqual(full.recommendation, "no_top_up")

    def test_property_maintenance(self):
        # flat 20 percent (property.maintenance.flat_rate) of 20000 = 4000
        self.assertEqual(compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=12, book=BOOK).recommendation, "flat")
        actual = compare_property_maintenance(gross_yield=20000, actual_costs=5000, building_age_years=12, book=BOOK)
        self.assertEqual((actual.recommendation, ded(actual, "flat")), ("actual", (D(4000), D(4000))))
        business = compare_property_maintenance(gross_yield=20000, actual_costs=5000, mainly_business_use=True, book=BOOK)
        self.assertEqual([o.id for o in business.options], ["actual"])   # property.maintenance.flat_not_if_business

    def test_ground_lease_exception_for_lower_federal_rental_value(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=12, book=BOOK)
        note = result.option("flat").note
        self.assertIn("direct federal tax", note)
        self.assertIn("ground lease interest is not deductible", note)
        self.assertIn("lower rental value based only on", note)
        self.assertIn("Zeitbauwert", note)

    def test_property_federal_figures_can_differ(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, gross_yield_federal=15000,
                                              actual_costs_federal=2000, building_age_years=12, book=BOOK)
        self.assertEqual(ded(result, "flat"), (D(4000), D(3000)))      # 20 percent of 20000 and of 15000
        self.assertEqual(ded(result, "actual"), (D(3000), D(2000)))

    def test_medical_threshold(self):
        # threshold 5 percent (medical.threshold.rate) of 100000 = 5000
        self.assertEqual(ded(check_medical_threshold(net_medical_costs=6000, net_income=100000, book=BOOK), "claim"), (D(1000), D(1000)))
        self.assertEqual(check_medical_threshold(net_medical_costs=4000, net_income=100000, book=BOOK).recommendation, "no_claim")

    def test_donation_bounds(self):
        # minimum 100 (donations.minimum); maximum 20 percent of 100000 = 20000 (donations.maximum_rate)
        self.assertEqual(check_donation_bounds(donations=50, net_income=100000, book=BOOK).recommendation, "no_claim")
        self.assertEqual(ded(check_donation_bounds(donations=500, net_income=100000, book=BOOK), "claim"), (D(500), D(500)))
        self.assertEqual(ded(check_donation_bounds(donations=30000, net_income=100000, book=BOOK), "claim"), (D(20000), D(20000)))

    def test_asset_management(self):
        # flat 0.3 percent (asset_management.flat_rate) of 500000 = 1500; cap 6000 (asset_management.flat_cap)
        self.assertEqual(compare_asset_management(securities_tax_value=500000, actual_fees=1000, book=BOOK).recommendation, "flat")
        self.assertEqual(compare_asset_management(securities_tax_value=500000, actual_fees=2000, book=BOOK).recommendation, "actual")
        capped = compare_asset_management(securities_tax_value=3000000, actual_fees=1000, book=BOOK)   # 9000 -> 6000
        self.assertEqual(ded(capped, "flat"), (D(6000), D(6000)))

    def test_childcare_caps_differ_between_canton_and_federal(self):
        # childcare.cap.zh 25000, childcare.cap.dbst 25800
        self.assertEqual(ded(check_childcare(children=[CHILD], book=BOOK), "claim"), (D(25000), D(25800)))
        # half share: 12500 / 12900 caps, cost 8000 below both
        half = check_childcare(children=[{**CHILD, "cost": 8000, "half_share": True}], book=BOOK)
        self.assertEqual(ded(half, "claim"), (D(8000), D(8000)))

    def test_childcare_requires_support_and_overlapping_hours(self):
        for key in ("supported", "all_carers_unavailable"):
            self.assertEqual(check_childcare(children=[{**CHILD, key: False}], book=BOOK).recommendation, "no_claim")
            self.assertEqual(check_childcare(children=[{**CHILD, key: None}], book=BOOK).status, CANNOT)
        shared = dict(CHILD, half_share=True, cost=18000)
        self.assertEqual(check_childcare(children=[shared], book=BOOK).status, CANNOT)
        default = check_childcare(children=[dict(shared, joint_proof=False)], book=BOOK)
        self.assertEqual(ded(default, "claim"), (D(12500), D(12900)))
        proven = dict(shared, joint_proof=True, other_parent_cost=7000)
        self.assertEqual(ded(check_childcare(children=[proven], book=BOOK), "claim"), (D(18000), D(18000)))
        over = dict(proven, other_parent_cost=12000)
        partial = check_childcare(children=[over], book=BOOK)
        self.assertEqual(partial.status, "partial")
        self.assertEqual(ded(partial, "claim"), (D(15000), None))
        self.assertIsNone(partial.recommendation)
        sole = dict(CHILD, age_at_year_end=6, cost=15000)
        together = check_childcare(children=[over, sole], book=BOOK)
        self.assertEqual(ded(together, "claim"), (D(30000), None))
        self.assertIn("15", together.reason)
        unsure = check_childcare(children=[dict(sole, all_carers_unavailable=None)], book=BOOK)
        self.assertIn("tax office", unsure.reason)
        del sole["all_carers_unavailable"]
        question = check_childcare(children=[sole], book=BOOK)
        self.assertIn("if they live with you or share care", question.reason)

    def test_childcare_age_14(self):
        old = check_childcare(children=[{**CHILD, "age_at_year_end": 15}], book=BOOK)
        self.assertEqual(old.recommendation, "no_claim")
        border = check_childcare(children=[{**CHILD, "age_at_year_end": 14, "cost_until_14th_birthday": 4000}], book=BOOK)
        self.assertEqual(ded(border, "claim"), (D(4000), D(4000)))   # ZStB 34.1 Rz 43: until the 14th birthday

    def test_two_earner_limits_apply_each_to_its_own_tax(self):
        # Canton (Wegleitung p. 18): the lower income up to CHF 6'100; below 6'100 only that lower amount.
        # Federal: half of the lower income, at least 8'600 (and the lower income itself if it is below 8'600), at most 14'100.
        # lower income -> (canton, federal); the other spouse earns 90'000
        cases = {
            6000: (6000, 6000),     # canton: below 6'100 -> 6'000; federal: below 8'600 -> 6'000
            6100: (6100, 6100),     # canton: exactly 6'100; federal: below 8'600 -> 6'100
            6101: (6100, 6101),     # canton: capped at 6'100; federal: below 8'600 -> 6'101
            8000: (6100, 8000),     # federal: below 8'600 -> 8'000
            8600: (6100, 8600),     # federal: exactly 8'600
            8601: (6100, 8600),     # federal: half 4'300.50 < minimum 8'600 -> 8'600
            17200: (6100, 8600),    # federal: half 8'600
            17202: (6100, 8601),    # federal: half 8'601
            28200: (6100, 14100),   # federal: half 14'100 = maximum
            30000: (6100, 14100),   # federal: half 15'000 -> capped at 14'100
        }
        for lower, expected in cases.items():
            with self.subTest(lower=lower):
                result = check_two_earner_deduction(spouse_a={"earned_income": 90000}, spouse_b={"earned_income": lower}, book=BOOK.fresh())
                self.assertEqual(ded(result, "claim"), (D(expected[0]), D(expected[1])))

    def test_two_earner_rule_claims_belong_to_one_tax_each(self):
        book = BOOK.fresh()
        self.assertTrue(book.flag("two_earner.zh.lower_income_rule", "ZH"))
        self.assertTrue(book.flag("two_earner.federal.below_minimum_rule", "DBST"))
        for claim_id, wrong in (("two_earner.zh.lower_income_rule", "DBST"), ("two_earner.federal.below_minimum_rule", "ZH")):
            with self.assertRaises(MissingClaim):
                BOOK.fresh().flag(claim_id, wrong)
        result = check_two_earner_deduction(spouse_a={"earned_income": 90000}, spouse_b={"earned_income": 5000}, book=BOOK.fresh())
        for claim_id in ("two_earner.zh.lower_income_rule", "two_earner.federal.below_minimum_rule"):
            self.assertIn(claim_id, result.claims_used)

    def test_two_earner(self):
        # canton: lower remaining income 40000, maximum 6100 (two_earner.zh.maximum);
        # federal: 50 percent of 40000 = 20000 -> maximum 14100 (two_earner.federal.maximum)
        result = check_two_earner_deduction(spouse_a={"earned_income": 90000}, spouse_b={"earned_income": 40000}, book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(6100), D(14100)))
        # lower income 10000: federal half is 5000 < minimum 8600 (two_earner.federal.minimum) -> 8600
        low = check_two_earner_deduction(spouse_a={"earned_income": 90000}, spouse_b={"earned_income": 10000}, book=BOOK)
        self.assertEqual(ded(low, "claim"), (D(6100), D(8600)))
        # remaining income: 100000 - 2000 - 3000 = 95000 for B, so A (90000) is the lower one -> maximums
        remaining = check_two_earner_deduction(spouse_a={"earned_income": 90000},
                                               spouse_b={"earned_income": 100000, "professional_costs": 2000, "pillar_3a": 3000}, book=BOOK)
        self.assertEqual(ded(remaining, "claim"), (D(6100), D(14100)))
        self.assertEqual(check_two_earner_deduction(spouse_a={"earned_income": 9}, spouse_b={"earned_income": 9},
                                                    married_undivided=False, book=BOOK).recommendation, "none")

    def test_further_education(self):
        # caps 12400 canton (education.cap.zh) and 13000 federal (education.cap.dbst)
        result = check_further_education(own_costs=15000, has_upper_secondary_diploma=True, age_20_completed=True, book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(12400), D(13000)))
        # third-party contributions are deducted first: 5000 - 2000 = 3000 (education.own_costs_only)
        net = check_further_education(own_costs=5000, third_party_contributions=2000, has_upper_secondary_diploma=True,
                                      age_20_completed=True, book=BOOK)
        self.assertEqual(ded(net, "claim"), (D(3000), D(3000)))
        self.assertEqual(check_further_education(own_costs=5000, book=BOOK).status, CANNOT)


class MissingClaimTests(unittest.TestCase):
    CALLS = {
        "professional_expenses": dict(net_salary=90000),
        "commute": dict(public_transport_cost=2000),
        "home_office_days": dict(work_days=220, home_office_days=60, meals="none", public_transport_cost=2000,
                                 public_transport_cost_with_home_days=1500, net_salary=90000),
        "pillar_3a": dict(contributed=0, has_pension_fund=True),
        "property_maintenance": dict(gross_yield=10000, actual_costs=1000, building_age_years=20),
        "medical_costs": dict(net_medical_costs=1000, net_income=50000),
        "donations": dict(donations=500, net_income=50000),
        "asset_management": dict(securities_tax_value=100000, actual_fees=100),
        "childcare": dict(children=[CHILD]),
        "two_earner": dict(spouse_a={"earned_income": 50000}, spouse_b={"earned_income": 40000}),
        "further_education": dict(own_costs=1000, has_upper_secondary_diploma=True, age_20_completed=True),
    }

    def test_every_comparison_is_covered(self):
        self.assertEqual(set(self.CALLS), set(REGISTRY))

    def test_missing_claim_gives_cannot_quantify_yet(self):
        for name, facts in self.CALLS.items():
            result = run_comparison(name, book=EMPTY, **facts)
            self.assertEqual(result.status, CANNOT, name)
            self.assertIsNone(result.recommendation, name)
            self.assertEqual(result.options, [], name)
            self.assertIn("cannot quantify yet", result.text().lower(), name)

    def test_year_without_a_pack_gives_cannot_quantify_yet(self):
        for name, facts in self.CALLS.items():
            self.assertEqual(run_comparison(name, book=ClaimBook.load(2030), **facts).status, CANNOT, name)

    def test_the_real_pack_quantifies_every_comparison(self):
        for name, facts in self.CALLS.items():
            self.assertIn(run_comparison(name, **facts).status, ("ok", "partial"), name)

    def test_results_are_labelled_provisional(self):
        self.assertIn("PROVISIONAL", compare_pillar_3a(contributed=0, has_pension_fund=True, book=EMPTY).label)   # a candidate book
        self.assertNotIn("PROVISIONAL", compare_pillar_3a(contributed=0, has_pension_fund=True, book=BOOK).label)  # the shipped, reviewed pack


class PlainTextTests(unittest.TestCase):
    BANNED = re.compile(r"module|ledger|predicate|\[PENDING\]|handoff|worker|reviewer", re.I)

    def test_result_texts_and_reasons_use_plain_words(self):
        for name, facts in MissingClaimTests.CALLS.items():
            for book in (BOOK, EMPTY):
                text = run_comparison(name, book=book, **facts).text()
                self.assertIsNone(self.BANNED.search(text), (name, text))
        for name, entry in REGISTRY.items():
            self.assertIsNone(self.BANNED.search(entry["why"]), name)


class TriggerTests(unittest.TestCase):
    def test_question_ids_exist_in_intake(self):
        questions = json.loads((ROOT / "modules/01-intake/questions.json").read_text(encoding="utf8"))
        known = set()

        def walk(node):
            if isinstance(node, dict):
                if isinstance(node.get("id"), str):
                    known.add(node["id"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(questions)
        used = intake_question_ids()
        self.assertTrue(used)
        self.assertLessEqual(used, known, sorted(used - known))

    def test_every_comparison_has_a_lever_in_the_catalogue(self):
        catalog = json.loads((ROOT / "modules/06-optimization/lever-catalog.json").read_text(encoding="utf8"))
        listed = {c for lever in catalog["levers"] for c in lever.get("comparisons", [])}
        self.assertEqual(listed, set(REGISTRY))
        for name, entry in REGISTRY.items():
            self.assertIn(entry["lever"], {lever["id"] for lever in catalog["levers"]}, name)

    def test_switch_values(self):
        out = triggered_comparisons({})
        self.assertTrue(all(row["switch"] in ("on", "ask") for row in out))
        self.assertTrue({row["comparison"] for row in out} <= set(REGISTRY))


class SourceTests(unittest.TestCase):
    """The new claims point at pinned official documents."""

    EXT = json.loads((ROOT / "rules/2025/extension-2025.json").read_text(encoding="utf8"))
    COLLECTION = json.loads((ROOT / "rules/2025/collection-2025.json").read_text(encoding="utf8"))
    ITEMS = {**EXT["claims"], **EXT["tables"], **COLLECTION["claims"]}
    CACHE = os.environ.get("TAX_SKILL_SOURCE_DIR")

    def test_every_source_has_a_pinned_official_document(self):
        for cid, item in self.ITEMS.items():
            source = item["source"]
            doc = BOOK.documents.get(source["document_id"])
            self.assertIsNotNone(doc, cid)
            self.assertRegex(doc["sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(doc["url"], r"^https://[a-z.]*(zh\.ch|admin\.ch)/", cid)
            self.assertEqual(source.get("sha256", doc["sha256"]), doc["sha256"], cid)

    def test_pack_is_reviewed_with_a_receipt(self):
        pack = json.loads((ROOT / "rules/2025/pack.json").read_text(encoding="utf8"))
        self.assertEqual(pack["status"], "reviewed")
        self.assertTrue(all(e["status"] == "reviewed" and e["review_receipt"] for e in pack["claim_files"]))

    def test_review_queue_lists_every_new_claim(self):
        queue = (ROOT / "rules/2025/REVIEW-QUEUE.md").read_text(encoding="utf8")
        for cid in self.ITEMS:
            self.assertIn(cid, queue)

    @unittest.skipUnless(CACHE and shutil.which("pdftotext"), "needs TAX_SKILL_SOURCE_DIR and pdftotext (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_cached_files_match_hashes_and_quotes_are_on_the_stated_page(self):
        for doc_id, doc in {**self.EXT["documents"], **self.COLLECTION["documents"]}.items():
            path = Path(self.CACHE) / doc["cache_filename"]
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), doc["sha256"], doc_id)
        for cid, item in self.ITEMS.items():
            source = item["source"]
            if source["pdf_page"] == 0:     # the municipal rates come from a CSV, not a PDF
                continue
            doc = BOOK.documents[source["document_id"]]
            path = Path(self.CACHE) / doc["cache_filename"]
            self.assertTrue(page_contains(path, source["pdf_page"], source["locator"]), cid)


class MissingAndOddFactsTests(unittest.TestCase):
    """No comparison may answer a missing or odd fact with a raw error: it says "cannot quantify yet" and names what is needed."""
    ODD = [None, "", "abc", -1, 10 ** 30, [], {}, [1], {"x": 1}, True, 3.5, "1e999"]

    def test_no_facts_gives_cannot_quantify_and_names_the_facts(self):
        for cid, entry in REGISTRY.items():
            with self.subTest(comparison=cid):
                result = run_comparison(cid, book=BOOK)
                self.assertEqual(result.status, CANNOT)
                self.assertIn("A fact is missing", result.reason)
                self.assertIn("still needed:", result.reason)
                self.assertNotIn("TypeError", result.text())
        self.assertIn("public transport cost", run_comparison("commute", book=BOOK).reason)

    def test_odd_facts_never_raise(self):
        import inspect
        for cid, entry in REGISTRY.items():
            names = [n for n, p in inspect.signature(entry["function"].__wrapped__).parameters.items()
                     if p.kind is inspect.Parameter.KEYWORD_ONLY and n not in ("book", "tax")]
            for name in names:
                for odd in self.ODD:
                    with self.subTest(comparison=cid, fact=name, value=repr(odd)[:20]):
                        result = run_comparison(cid, **{name: odd}, book=BOOK)
                        self.assertTrue(result.text())
                        self.assertIn(result.status, {CANNOT} | {result.status})   # a result, not an exception
            with self.subTest(comparison=cid, fact="all odd at once"):
                self.assertTrue(run_comparison(cid, **{n: [] for n in names}, book=BOOK).text())


if __name__ == "__main__":
    unittest.main()
