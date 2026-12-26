"""Fixes after the independent source review. Fictional taxpayers; every expected value is worked by hand.

Sources: Wegleitung W25 (p. 13 commute and midday trips, p. 18 two earners and childcare, p. 19 medical, Form 370),
ZStB 34.1 Rz 43, Liegenschaftskostenverordnung Art. 5, and the claims named in the comments.
"""
import copy
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.comparisons import (CANNOT, ClaimBook, check_childcare, check_donation_bounds,  # noqa: E402
                               check_further_education, check_medical_threshold, check_two_earner_deduction,
                               compare_asset_management, compare_commute, compare_home_office_days,
                               compare_professional_expenses, compare_property_maintenance, triggered_comparisons)
from tools.tax_estimate import estimate_income_tax  # noqa: E402

BOOK = ClaimBook.load(2025)
CHILD = {"cost": 30000, "age_at_year_end": 5, "same_household": True, "linked_to_work": True, "supported": True, "all_carers_unavailable": True}


def ded(result, option_id):
    option = result.option(option_id)
    return option.deduction_cantonal, option.deduction_federal


def book_with(changes=None, drop=()):
    """A copy of the 2025 book with some claim values changed or claims removed (to show nothing is hard-coded)."""
    claims = copy.deepcopy(BOOK._claims)
    for key, value in (changes or {}).items():
        claims[key]["value"] = value
    for key in drop:
        del claims[key]
    return ClaimBook(2025, claims, BOOK._tables, BOOK.documents, status="candidate", label=BOOK._label,
                     figures_allowed=True, provisional_note="", origin=BOOK._origin, file_status=BOOK._file_status)


class NetIncomePerTaxTests(unittest.TestCase):                                    # M1
    def test_medical_threshold_uses_net_income_per_tax(self):
        # ZH net 80000 -> threshold 5% = 4000 -> 6000 - 4000 = 2000; federal net 81900 -> 4095 -> 6000 - 4095 = 1905
        result = check_medical_threshold(net_medical_costs=6000, net_income=80000, net_income_federal=81900, book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(2000), D("1905")))

    def test_donation_cap_uses_net_income_per_tax(self):
        # caps: 20% of 80000 = 16000 (canton); 20% of 81900 = 16380 (federal); gifts 20000
        result = check_donation_bounds(donations=20000, net_income=80000, net_income_federal=81900, book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(16000), D(16380)))

    def test_one_net_income_still_works(self):
        self.assertEqual(ded(check_medical_threshold(net_medical_costs=6000, net_income=80000, book=BOOK), "claim"), (D(2000), D(2000)))


class TwoEarnerCostsPerTaxTests(unittest.TestCase):                               # M2
    def test_commute_cap_differs_between_canton_and_federal(self):
        # lower earner: 30000 earned, commute 5000 (canton cap 5200: all of it; federal cap 3300) and flat other costs 2000
        # canton: 30000 - 5000 - 2000 = 23000 -> maximum 6100; federal: 30000 - 3300 - 2000 = 24700, half = 12350 (8600..14100)
        low = {"earned_income": 30000, "professional_costs": 7000, "professional_costs_federal": 5300}
        result = check_two_earner_deduction(spouse_a={"earned_income": 90000}, spouse_b=low, book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(6100), D(12350)))


class MiddayTripsTests(unittest.TestCase):                                        # M3
    def test_midday_trips_are_capped_at_the_meal_amount(self):
        # car, 10 km, 4 trips a day (2 normal + 2 at lunch), 160 days: normal 10 * 160 * 2 * 0.70 = 2240;
        # lunch trips 2240, meal amount min(160 * 15, 3200) = 2400 -> 2240; total 4480 (canton cap 5200, federal cap 3300)
        result = compare_commute(public_transport_cost=2000, km_one_way=10, work_days=160, trips_per_day=4, meals="full",
                                 no_public_transport=True, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle"), (D(4480), D(3300)))
        self.assertIn("commute.midday.meal_cap", result.claims_used)

    def test_lunch_trips_cost_more_than_the_meal_amount(self):
        # subsidized meals: min(160 * 7.50, 1600) = 1200; lunch trips 2240 -> 1200; total 2240 + 1200 = 3440
        result = compare_commute(public_transport_cost=2000, km_one_way=10, work_days=160, trips_per_day=4, meals="subsidized",
                                 no_public_transport=True, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle"), (D(3440), D(3300)))

    def test_no_meals_means_no_lunch_trips(self):
        result = compare_commute(public_transport_cost=2000, km_one_way=10, work_days=160, trips_per_day=4, meals="none",
                                 no_public_transport=True, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle")[0], D(2240))

    def test_the_meal_fact_is_needed_for_lunch_trips(self):
        result = compare_commute(public_transport_cost=2000, km_one_way=10, work_days=160, trips_per_day=4,
                                 no_public_transport=True, book=BOOK)
        self.assertEqual(result.status, CANNOT)

    def test_home_office_household_with_lunch_trips_has_no_meal_deduction(self):
        # 200 days, 40 at home, car 10 km, 4 trips, full meals, flat other costs 2700 (3% of 90000).
        # all days: 10 * 200 * 2 * 0.70 = 2800 + min(2800, min(200 * 15, 3200) = 3000) = 5600 -> canton cap 5200, federal 3300
        #   canton 5200 + 2700 = 7900; federal 3300 + 2700 = 6000 (no meal deduction on top)
        # 160 days on site: 2240 + min(2240, 2400) = 4480 -> canton 4480 + 2700 = 7180; federal 3300 + 2700 = 6000
        result = compare_home_office_days(work_days=200, home_office_days=40, commute_mode="car", private_vehicle_allowed=True,
                                          km_one_way=10, trips_per_day=4, meals="full", net_salary=90000, book=BOOK)
        self.assertEqual(ded(result, "all_days_on_site"), (D(7900), D(6000)))
        self.assertEqual(ded(result, "home_office_days"), (D(7180), D(6000)))


class EmployerCompensationTests(unittest.TestCase):                               # L5
    FACTS = dict(public_transport_cost=2000, km_one_way=12, work_days=220, no_public_transport=False,
                 time_saving_over_one_hour=False, medical_reason=False, employer_requires_vehicle=True)

    def test_employer_who_pays_for_the_commute_trips_does_not_open_the_vehicle_option(self):
        result = compare_commute(**self.FACTS, employer_pays_for_commute=True, book=BOOK)
        self.assertEqual([o.id for o in result.options], ["public_transport"])
        self.assertEqual(result.recommendation, "public_transport")

    def test_no_compensation_for_the_commute_trips_opens_it(self):
        result = compare_commute(**self.FACTS, employer_pays_for_commute=False, book=BOOK)
        self.assertEqual(ded(result, "private_vehicle"), (D(3696), D(3300)))    # 12 * 220 * 2 * 0.70
        self.assertIn("commute.private_vehicle.no_commute_compensation", result.claims_used)

    def test_unknown_compensation_is_asked(self):
        result = compare_commute(**self.FACTS, book=BOOK)
        self.assertEqual(result.status, "partial")


class ChildTurning14Tests(unittest.TestCase):                                     # M4
    def test_costs_until_the_birthday_count(self):
        # age 14 at year end: ZStB 34.1 Rz 43, deduction until the 14th birthday; costs up to then 9000 (caps 25000 / 25800)
        child = {**CHILD, "age_at_year_end": 14, "cost": 30000, "cost_until_14th_birthday": 9000}
        result = check_childcare(children=[child], book=BOOK)
        self.assertEqual(ded(result, "claim"), (D(9000), D(9000)))
        self.assertEqual(result.status, "ok")
        self.assertFalse(result.blocked)
        self.assertIn("childcare.until_14th_birthday", result.claims_used)

    def test_the_birthday_costs_are_asked_for(self):
        self.assertEqual(check_childcare(children=[{**CHILD, "age_at_year_end": 14}], book=BOOK).status, CANNOT)

    def test_older_children_are_out(self):
        self.assertEqual(check_childcare(children=[{**CHILD, "age_at_year_end": 15}], book=BOOK).recommendation, "no_claim")


class FederalPropertyRateTests(unittest.TestCase):                                # M5
    def test_young_building_has_the_lower_federal_flat_rate(self):
        # LKV Art. 5: up to 10 years 10% (federal), canton 20% (W25 p. 29); gross yield 20000, actual costs 3000
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=5, book=BOOK)
        self.assertEqual(ded(result, "flat"), (D(4000), D(2000)))
        self.assertIsNone(result.recommendation)       # canton prefers flat (4000 > 3000), federal prefers actual (3000 > 2000)
        self.assertIn("property.federal.flat_rate_young", result.claims_used)

    def test_older_building_has_the_federal_rate_of_20_percent(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=12, book=BOOK)
        self.assertEqual(ded(result, "flat"), (D(4000), D(4000)))
        self.assertEqual(result.recommendation, "flat")

    def test_ten_years_counts_as_young(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=10, book=BOOK)
        self.assertEqual(ded(result, "flat")[1], D(2000))

    def test_age_missing_gives_cannot_quantify_for_the_federal_flat_rate(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=3000, book=BOOK)
        self.assertEqual(ded(result, "flat"), (D(4000), None))
        self.assertTrue(any(CANNOT in b for b in result.blocked))
        self.assertEqual(result.status, "partial")

    def test_federal_rate_missing_from_the_rules_gives_cannot_quantify(self):
        book = book_with(drop=["property.federal.flat_rate_young"])
        young = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=8, book=book)
        self.assertIsNone(ded(young, "flat")[1])
        self.assertTrue(any(CANNOT in b for b in young.blocked))
        old = compare_property_maintenance(gross_yield=20000, actual_costs=3000, building_age_years=30, book=book)
        self.assertEqual(ded(old, "flat")[1], D(4000))

    def test_business_use_needs_no_age(self):
        result = compare_property_maintenance(gross_yield=20000, actual_costs=5000, mainly_business_use=True, book=BOOK)
        self.assertEqual(result.recommendation, "actual")
        self.assertFalse(result.blocked)


class FurtherEducationUnknownTests(unittest.TestCase):                            # L1
    def test_no_diploma_and_age_unknown_is_not_zero(self):
        result = check_further_education(own_costs=5000, has_upper_secondary_diploma=False, book=BOOK)
        self.assertEqual(result.status, CANNOT)
        self.assertEqual(check_further_education(own_costs=5000, age_20_completed=False, book=BOOK).status, CANNOT)

    def test_both_known_and_not_met_is_nothing(self):
        result = check_further_education(own_costs=5000, has_upper_secondary_diploma=False, age_20_completed=False, book=BOOK)
        self.assertEqual((result.status, result.recommendation), ("ok", "no_claim"))


class NoHardCodedFiguresTests(unittest.TestCase):                                 # L2
    def test_labels_and_reasons_follow_the_claims(self):
        book = book_with({"professional.other.rate": "0.04", "medical.threshold.rate": "0.06", "donations.maximum_rate": "0.25",
                          "asset_management.flat_rate": "0.004", "asset_management.flat_cap": "5000",
                          "property.maintenance.flat_rate": "0.15"})
        self.assertIn("4%", compare_professional_expenses(net_salary=90000, book=book).option("flat").label)
        self.assertIn("6%", check_medical_threshold(net_medical_costs=9000, net_income=100000, book=book).reason)
        self.assertIn("25%", check_donation_bounds(donations=90000, net_income=100000, book=book).reason)
        asset = compare_asset_management(securities_tax_value=500000, actual_fees=100, book=book).option("flat").label
        self.assertIn("0.4%", asset)
        self.assertIn("CHF 5'000", asset)
        self.assertIn("15%", compare_property_maintenance(gross_yield=20000, actual_costs=1, building_age_years=20, book=book).option("flat").label)

    def test_the_flat_amount_follows_the_changed_rate_too(self):
        book = book_with({"professional.other.rate": "0.04"})
        self.assertEqual(ded(compare_professional_expenses(net_salary=90000, book=book), "flat"), (D(3600), D(3600)))   # 4% of 90000


class ChildCreditMarginalTests(unittest.TestCase):                                # L3
    def test_marginal_federal_rate_is_zero_when_the_credit_wipes_out_the_tax(self):
        # married, 33000: table 33.00; credit 263 per child -> 0; one more franc costs nothing
        out = estimate_income_tax(taxable_income_cantonal=33000, marital="married", municipality="Zürich", children_federal=1, book=BOOK)
        self.assertEqual(out["federal_tax"], D(0))
        self.assertEqual(out["marginal_rate_federal"], D(0))
        self.assertEqual(out["marginal_rate_total"], out["marginal_rate_cantonal_municipal"])

    def test_marginal_rate_is_kept_when_tax_remains(self):
        # married 100000: 1816.00 - 263 = 1553.00 > 0; slope 5.00 per CHF 100 = 0.05
        out = estimate_income_tax(taxable_income_cantonal=100000, marital="married", municipality="Zürich", children_federal=1, book=BOOK)
        self.assertEqual(out["federal_tax"], D("1553.00"))
        self.assertEqual(out["marginal_rate_federal"], D("0.05"))


class TaxEffectByHandTests(unittest.TestCase):                                    # L6
    def test_effect_of_3500_for_a_married_couple_in_winterthur_with_catholic_church_tax(self):
        tax = {"taxable_income_cantonal": 100000, "marital": "married", "municipality": "Winterthur", "church": "catholic"}
        result = compare_professional_expenses(net_salary=90000, actual_other_costs=3500, tax=tax, book=BOOK)
        effect = result.option("actual").tax_effect
        # married tariff, basic tax at 100000: 4785; at 96500: 4393 (up to 95100) + 1400 * 8% = 4505; difference 280 (3500 * 8%)
        # multipliers: state 98% + Winterthur 142% (catholic, municipality and church) = 240% -> 280 * 2.40 = 672.00
        # federal married: 100000 -> 1816.00; 96500 -> 1566.00 (95000) + 15 * 5.00 = 1641.00; difference 175.00
        self.assertEqual(effect["cantonal_municipal"], D("672.00"))
        self.assertEqual(effect["federal"], D("175.00"))
        self.assertEqual(effect["total"], D("847.00"))


class TwoEarnerTriggerTests(unittest.TestCase):
    def test_self_employed_spouse_switches_the_comparison_on(self):
        def answer(value):
            return {"status": "answered", "value": value}
        answers = {"civil_status_dec31": answer("married"), "employed": answer(False), "self_employment": answer(True)}
        rows = {row["comparison"]: row["switch"] for row in triggered_comparisons(answers)}
        self.assertEqual(rows.get("two_earner"), "on")


if __name__ == "__main__":
    unittest.main()
