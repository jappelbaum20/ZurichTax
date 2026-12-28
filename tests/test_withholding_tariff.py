"""Zürich 2025 withholding tariff (table), its use for estimates, and the deductions outside the tariff. Fictional taxpayers.

Every expected value is worked by hand from the raw ESTV file ``tar25zh.txt`` (read in these tests from the official-source
cache); the working is in the comments. Record layout: ESTV "Aufbau und Recordformate": code at positions 7-16, income from
at 25-33 (Rappen), step at 34-42 (Rappen), children 44-45, minimum tax 46-54, rate 55-59 (hundredths of a percent).
A band covers monthly incomes from "from" up to but not including "from + step".
"""
import hashlib
import json
import os
import re
import shutil
import sys
import unittest
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

from pdf_quotes import page_contains

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.comparisons import CANNOT  # noqa: E402
from tools.comparisons._core import NeedsInput  # noqa: E402
from tools.withholding import load_book  # noqa: E402
from tools.withholding.compare import compare_voluntary_nov, item, standard_deductions  # noqa: E402
from tools.withholding.suggestions import load_suggestions, triggered_suggestions  # noqa: E402
from tools.withholding.tariff import correction_effect, estimate_withholding, rate_percent, suggest_code  # noqa: E402

CACHE = os.environ.get("TAX_SKILL_SOURCE_DIR")
BOOK = load_book()
FILE = json.loads((ROOT / "rules/2025/withholding-tariff-2025.json").read_text(encoding="utf8"))
RAW = Path(CACHE) / "estv-qst-tar25zh.txt" if CACHE else None
CENT = D("0.01")

# Raw records (copied from the file), one per hand-checked lookup. Position 55-59 is the rate in hundredths of a percent.
RECORDS = {
    "A0N": "0601ZHA0N       20250101000495100000005000 0000000000000575   ",  # 4'951.00 to 5'000.99: 5.75%
    "A0Y": "0601ZHA0Y       20250101000665100000005000 0000000000000798   ",  # 6'651.00 to 6'700.99: 7.98%
    "B3N": "0601ZHB3N       20250101000795100000005000 0300000000000155   ",  # 7'951.00 to 8'000.99: 1.55%
    "C3N": "0601ZHC3N       20250101000795100000005000 0300000000000288   ",  # 7'951.00 to 8'000.99: 2.88%
    "B2Y": "0601ZHB2Y       20250101000830100000005000 0200000000000303   ",  # 8'301.00 to 8'350.99: 3.03%
    "C1N": "0601ZHC1N       20250101000995100000005000 0100000000000865   ",  # 9'951.00 to 10'000.99: 8.65%
    "H3Y": "0601ZHH3Y       20250101000665100000005000 0300000000000092   ",  # 6'651.00 to 6'700.99: 0.92%
    "H1N": "0601ZHH1N       20250101000665100000005000 0100000000000337   ",  # 6'651.00 to 6'700.99: 3.37%
    "A0N6651": "0601ZHA0N       20250101000665100000005000 0000000000000777   ",  # 6'651.00 to 6'700.99: 7.77%
}


class TariffLookupTests(unittest.TestCase):
    @unittest.skipUnless(RAW and RAW.exists(), "needs TAX_SKILL_SOURCE_DIR")
    def test_the_hand_read_records_are_in_the_raw_file(self):
        lines = {l.rstrip("\r\n") for l in RAW.read_text(encoding="latin-1").splitlines()}
        for name, rec in RECORDS.items():
            self.assertIn(rec, lines, name)

    def test_four_plus_lookups_against_the_raw_records(self):
        # Monthly income -> band start (Rappen position 25-33) -> rate position 55-59 / 100 percent.
        # A0N, 5'000.00: band 4'951.00 (step 50.00 covers 4'951.00-5'000.99) -> 00575 -> 5.75 %
        # A0Y, 6'667.00: band 6'651.00 -> 00798 -> 7.98 %   (church tax N would be 7.77 %)
        # B2Y, 8'333.00: band 8'301.00 -> 00303 -> 3.03 %, two children
        # C1N, 10'000.00: band 9'951.00 -> 00865 -> 8.65 %, one child
        # H3Y, 6'667.00: band 6'651.00 -> 00092 -> 0.92 %, three children
        for code, monthly, expected in (("A0N", 5000, "5.75"), ("A0Y", 6667, "7.98"), ("B2Y", 8333, "3.03"),
                                        ("C1N", 10000, "8.65"), ("H3Y", 6667, "0.92"), ("H1N", 6667, "3.37"), ("A0N", 6667, "7.77")):
            with self.subTest(code=code, monthly=monthly):
                self.assertEqual(rate_percent(BOOK.fresh(), code, monthly), D(expected))

    def test_band_edges(self):
        # The band 4'951.00 to 5'000.99 pays 5.75 % at both ends; 5'001.00 starts the next band (rate from the raw file: 5.77 %? checked below)
        book = BOOK.fresh()
        self.assertEqual(rate_percent(book, "A0N", D("4951.00")), D("5.75"))
        self.assertEqual(rate_percent(book, "A0N", D("5000.99")), D("5.75"))
        self.assertNotEqual(rate_percent(book, "A0N", D("5001.00")), D("5.75"))
        # the last record of the file (from CHF 100'001.00, step CHF 1.00; raw rate 3154) supports that exact amount
        self.assertEqual(rate_percent(book, "A0N", D("100001.00")), D("31.54"))
        self.assertEqual(rate_percent(book, "A0N", 100000), D("30.80"))
        for income in (D("100000.50"), D("100001.01"), 120000, 150000, None):
            with self.assertRaises(NeedsInput):
                rate_percent(book, "A0N", income)
        with self.assertRaisesRegex(NeedsInput, "statement"):
            estimate_withholding(book, "A0N", 120000, months=1)
        with self.assertRaises(NeedsInput):
            rate_percent(book, "Z0N", 5000)
        with self.assertRaises(NeedsInput):
            rate_percent(book, "A0", 5000)

    @unittest.skipUnless(RAW and RAW.exists(), "needs TAX_SKILL_SOURCE_DIR")
    def test_table_is_the_raw_file_for_every_row_of_the_codes_we_hold(self):
        table = BOOK.fresh().table("tariff.zh.qst.2025")["rows"]
        seen = {}
        for line in RAW.read_text(encoding="latin-1").splitlines():
            if line[:2] != "06" or line[6:16].strip()[0] not in "ABCH":
                continue
            code = line[6:16].strip()
            seen[code] = seen.get(code, 0) + 1
            self.assertEqual(int(line[45:54]), 0, "minimum tax")
            income, step, rate = int(line[24:33]), int(line[33:42]), int(line[54:59])
            segment = next(s for s in table[code] if s[0] <= income < s[0] + s[1] * len(s[2]))
            self.assertEqual(segment[2][(income - segment[0]) // segment[1]], rate)
            self.assertEqual(segment[1], step)
        self.assertEqual(sum(seen.values()), sum(len(s[2]) for rows in table.values() for s in rows))
        # A, B, C with 0-9 children and H with 1-9, each with and without church tax
        self.assertEqual(len(seen), 3 * 10 * 2 + 9 * 2)


class EstimateTests(unittest.TestCase):
    def test_expected_withholding_when_the_statement_lacks_it(self):
        # Monthly model (ZStB 87.3 p. 2): B2Y, gross 100'000 over 12 months = 8'333.33 a month -> band 8'301.00 -> 3.03 %.
        # Twelve months x 8'333.33.. x 3.03 % = 100'000 x 3.03 % = 3'030.00
        est = estimate_withholding(BOOK.fresh(), "B2Y", 100000)
        self.assertEqual((est.rate_percent, est.amount), (D("3.03"), D("3030.00")))
        self.assertIn("estimate", " ".join(est.notes).lower())

    def test_months_with_different_pay_are_looked_up_one_by_one(self):
        # A0N, 12 x 6'000 regular + 6'000 one-off (13th salary paid once, counted in full in its month).
        # Eleven months: 6'000 -> band 5'951.00 -> 7.07 %: 11 x 6'000 x 7.07 % = 66'000 x 0.0707 = 4'666.20
        # Payment month: 6'000 + 6'000 = 12'000 -> band 11'951.00 -> 12.79 %: 12'000 x 0.1279 = 1'534.80
        # Total 6'201.00. (An annual lookup on 78'000 / 12 = 6'500 would give a different, wrong rate.)
        est = estimate_withholding(BOOK.fresh(), "A0N", 78000, one_off=6000)
        self.assertEqual(est.amount, D("6201.00"))
        self.assertEqual([(l["months"], l["rate_percent"]) for l in est.lines], [(11, D("7.07")), (1, D("12.79"))])

    def test_thirteenth_salary_uses_contract_period_for_rate_only(self):
        # KS 45 pp. 22, 29 and 30. Each job pays 6,000 per full month.
        for months, partial, gross, paid, period, days, taxable, rate_income in [
                (5, None, 32500, 2500, 6, 150, 8500, 9000),
                (1, 15, 3250, 250, 3, 15, 3250, 7500),
                (6, 15, 35750, 2750, 6, 165, 5750, 9000),
                (5, 15, 29250, 2250, 6, 135, 5250, 9000),
                (12, 15, 74750, 5750, 12, 345, 8750, 12000),
                (7, 15, 42250, 3250, 12, 195, 6250, 12000),
                (12, None, 78000, 6000, 12, 360, 12000, 12000)]:
            with self.subTest(period=period):
                est = estimate_withholding(BOOK.fresh(), "A0N", gross, months=months, partial_days=partial, one_off=paid,
                                           thirteenth={"period_months": period, "covered_days": days,
                                                       "paid_in_partial_month": bool(partial)})
                self.assertEqual((est.lines[-1]["gross"], est.lines[-1]["rate_income"]), (taxable, rate_income))
                self.assertEqual(sum(line["gross"] * line["months"] for line in est.lines), gross)

    def test_thirteenth_salary_needs_coverage_and_payment_month(self):
        for details in ({"period_months": 12}, {"period_months": 12, "covered_days": 195},
                        {"period_months": 6, "covered_days": 195, "paid_in_partial_month": True}):
            with self.assertRaises(NeedsInput):
                estimate_withholding(BOOK.fresh(), "A0N", 42250, months=7, partial_days=15, one_off=3250, thirteenth=details)
        generic = estimate_withholding(BOOK.fresh(), "A0N", 32500, months=5, one_off=2500)
        self.assertEqual(generic.lines[-1]["rate_income"], 8500)
        self.assertIn("too low", " ".join(generic.notes))

    def test_thirteenth_salary_details_require_positive_pay(self):
        for amount in (0, -1):
            with self.assertRaises(NeedsInput):
                estimate_withholding(BOOK.fresh(), "A0N", 72000, one_off=amount,
                                     thirteenth={"period_months": 12, "covered_days": 360})

    def test_entry_month_converts_regular_pay_to_thirty_days_for_the_rate_only(self):
        # A0N, six months paid, first month 15 days: full month 6'000, so the entry month earns 3'000 actually (15 / 30).
        # Gross 5 x 6'000 + 3'000 = 33'000. Rate income of the entry month: 3'000 converted to 30 days = 6'000 -> 7.07 %
        # (not the 2.80 % of 3'000). Tax: 5 x 6'000 x 7.07 % = 2'121.00 plus 3'000 x 7.07 % = 212.10 -> 2'333.10
        est = estimate_withholding(BOOK.fresh(), "A0N", 33000, months=6, partial_days=15)
        self.assertEqual(est.amount, D("2333.10"))
        self.assertEqual(est.lines[-1]["rate_income"], D("6000.00"))
        self.assertEqual(est.lines[-1]["rate_percent"], D("7.07"))

    def test_part_year_of_full_months_has_no_annualisation(self):
        # A0N, 40'000 paid over 6 full months = 6'666.67 a month -> band 6'651.00 -> 7.77 %; 40'000 x 7.77 % = 3'108.00
        est = estimate_withholding(BOOK.fresh(), "A0N", 40000, months=6)
        self.assertEqual((est.rate_percent, est.amount), (D("7.77"), D("3108.00")))

    def test_tariff_correction_cases(self):
        # Children not counted: code A0N applied but H1N is right (single parent, one child), gross 80'000 -> 6'666.67 a month,
        # band 6'651.00 in both: A0N 7.77 % -> 6'216.00; H1N 3.37 % -> 2'696.00; difference 3'520.00 refundable.
        fix = correction_effect(BOOK.fresh(), "A0N", "H1N", 80000)
        self.assertEqual((fix["applied"].amount, fix["correct"].amount, fix["refund"]), (D("6216.00"), D("2696.00"), D("3520.00")))
        # Church letter: A0Y applied, A0N right (left the church): 7.98 % - 7.77 % = 0.21 % of 80'000 = 168.00
        fix = correction_effect(BOOK.fresh(), "A0Y", "A0N", 80000)
        self.assertEqual(fix["refund"], D("168.00"))
        # Wrong way round: too little withheld -> negative
        self.assertEqual(correction_effect(BOOK.fresh(), "A0N", "A0Y", 80000)["refund"], D("-168.00"))

    def test_family_and_concurrent_income_need_separate_checks(self):
        facts = dict(civil_status="single", children_count=1, church_member=False)
        self.assertIsNone(suggest_code(facts))
        self.assertEqual(suggest_code(dict(facts, eligible_children=0)), "A0N")
        self.assertIsNone(suggest_code(dict(facts, eligible_children=1, other_dependants=True)))
        couple = dict(facts, civil_status="married", eligible_children=0, spouse_status="spouse_abroad")
        self.assertIsNone(suggest_code(couple))
        self.assertEqual(suggest_code(dict(couple, spouse_worldwide_income=True)), "C0N")
        for simple in (False, None):
            with self.assertRaises(NeedsInput):
                estimate_withholding(BOOK, "A0N", 4000, months=1, simple_rate=simple)
            with self.assertRaises(NeedsInput):
                correction_effect(BOOK, "A0N", "A0Y", 4000, months=1, simple_rate=simple)

    def test_the_code_the_facts_point_to(self):
        facts = {"civil_status": "single", "children_count": 1, "eligible_children": 1, "church_member": False}
        self.assertEqual(suggest_code(facts), "H1N")
        self.assertEqual(suggest_code({**facts, "children_count": 0, "eligible_children": 0, "church_member": True}), "A0Y")
        self.assertEqual(suggest_code({**facts, "civil_status": "married", "spouse_status": "spouse_withheld"}), "C1N")
        self.assertEqual(suggest_code({**facts, "civil_status": "married", "spouse_status": "spouse_no_income"}), "B1N")
        self.assertIsNone(suggest_code({**facts, "civil_status": "married"}))  # whether the spouse earns is unknown
        self.assertIsNone(suggest_code({"civil_status": "single"}))

    def test_claims_behind_the_method_are_used(self):
        book = BOOK.fresh()
        estimate_withholding(book, "A0N", 40000, months=6)
        for cid in ("wh.method.monthly_model", "wh.method.month_is_tax_period", "wh.method.tax_is_gross_times_rate",
                    "wh.method.rate_from_code_and_monthly_income", "tariff.zh.qst.2025"):
            self.assertIn(cid, book.used)
        book = BOOK.fresh()
        estimate_withholding(book, "A0N", 33000, months=6, partial_days=15, one_off=0)
        for cid in ("wh.method.entry_exit_month_30_days", "wh.method.only_periodic_converted"):
            self.assertIn(cid, book.used)
        book = BOOK.fresh()
        estimate_withholding(book, "A0N", 78000, one_off=6000)
        for cid in ("wh.method.thirteenth_in_payment_month", "wh.method.aperiodic_added_after"):
            self.assertIn(cid, book.used)


class CompareWithTariffTests(unittest.TestCase):
    DEDUCTIONS = [item("all", "Proven deductions", D("6279"), D("5729"), recurring=True)]

    def test_comparison_and_code_correction_use_the_same_thirteenth_salary(self):
        args = dict(net_salary=35000, gross_salary=42250, tariff_code="A0N", correct_code="A0Y", municipality="Zürich",
                    part_year=True, months_liable=7, entry_exit_days=15, one_off_pay=3250)
        self.assertIn("too low", compare_voluntary_nov(**args).text())
        missing = compare_voluntary_nov(**args, thirteenth={"period_months": 12})
        self.assertEqual(missing.status, CANNOT)
        self.assertIn("how many days", missing.reason)
        result = compare_voluntary_nov(**args, thirteenth={"period_months": 12, "covered_days": 195,
                                                          "paid_in_partial_month": True})
        for option, code in [("stay", "A0N"), ("tariff_correction", "A0Y")]:
            expected = (36000 * rate_percent(BOOK.fresh(), code, 6000) + 6250 * rate_percent(BOOK.fresh(), code, 12000)) / 100
            self.assertEqual(result.tax_by_option[option], expected.quantize(D("0.01"), rounding=ROUND_HALF_UP))

    def test_split_payment_warning_appears_once_even_with_a_correction(self):
        args = dict(net_salary=70000, gross_salary=78000, tariff_code="A0N", correct_code="A0Y", municipality="Zürich")
        for withheld in (None, 6000):
            result = compare_voluntary_nov(**args, withheld_tax=withheld, one_off_pay=6000)
            self.assertEqual(result.text().count("paid in several parts"), 1)
            self.assertEqual(result.text().count("estimated tax is too low"), 1)
        self.assertNotIn("paid in several parts", compare_voluntary_nov(**args).text())

    def test_insurance_uses_actual_contributions_net_payments_and_shares(self):
        def insurance(**changes):
            args = dict(net_salary=80000, insurance_paid=6000, subsidy_remaining=0, has_pension_fund=False,
                        pension_contributions=True)
            rows = standard_deductions(BOOK, **{**args, **changes})
            row = next(d for d in rows if d["id"] == "insurance")
            return row["cantonal"], row["federal"]

        self.assertEqual(insurance(), (D(2900), D(1800)))  # pillar 3a only
        self.assertEqual(insurance(pension_contributions=False), (D(4350), D(2700)))
        self.assertEqual(insurance(half_children=1, supported_zh=1), (D(4850), D(2150)))
        self.assertEqual(insurance(subsidy_remaining=5000), (D(1000), D(1000)))
        for key in ("subsidy_remaining", "pension_contributions", "half_children"):
            with self.assertRaises(NeedsInput):
                insurance(**{key: None})

    def test_six_month_deductions_use_the_correct_period(self):
        args = dict(net_salary=40000, withheld_tax=3108, municipality="Zürich",
                    facts={"arrival_from": "abroad", "arrival_date": "01.04.2025", "departure_date": "30.09.2025"})
        inputs = dict(net_salary=40000, months_liable=6, insurance_paid=3000, subsidy_remaining=0, pension_contributions=True)
        regular = standard_deductions(BOOK, **inputs)
        result = compare_voluntary_nov(**args, deductions=regular)
        self.assertEqual(result.recommendation, "stay")
        self.assertEqual(result.option("voluntary_nov").deduction_cantonal, D(2650))
        self.assertEqual(result.option("voluntary_nov").deduction_federal, D(2100))
        self.assertEqual(result.tax_by_option["voluntary_nov"], D("4841.945"))
        self.assertIn("proportional", result.text())
        children = standard_deductions(BOOK, **inputs, children=1)
        child = next(d for d in children if d["id"] == "children")
        self.assertEqual((child["cantonal"], child["federal"]), (D(4650), D(3400)))
        self.assertEqual(compare_voluntary_nov(**args, deductions=children, marital="single_parent", children_federal=1).status, "ok")
        with_pillar = standard_deductions(BOOK, **inputs, pillar_3a_paid=7258)
        # Independent illustration only. The comparison must still refer the one-off payment.
        # Wegleitung pp. 7, 14–16: assume proportional annual caps and count 3a once.
        actual_zh, actual_fed = (40000 - sum(d[key] for d in with_pillar) for key in ("cantonal", "federal"))
        self.assertEqual((actual_zh, actual_fed), (D(30092), D(30642)))
        # Rate incomes 67,442 and 68,542. RRB 2025-0833 p. 5, middle column,
        # state 98% and Zürich 119% (2025, BFS 261). ESTV 58c p. 1 rounds down to 5 cents.
        basic = D(98 + 144 + 316 + 480 + 660 + 903) + (67442 - 58000) * D("0.08")
        federal = (D("819.90") + 35 * D("2.97")) // D("0.05") * D("0.05")
        illustrative = basic * D("2.17") * actual_zh / 67442 + federal * actual_fed / 68542
        self.assertEqual((illustrative - args["withheld_tax"]).quantize(D("0.01")), D("554.75"))
        for deductions, label in [
                (with_pillar, "Pillar 3a"),
                (standard_deductions(BOOK, net_salary=40000), "6 months"),
                ([item("buyin", "Buy-in", 30000, recurring=False)], "Buy-in"),
                ([item("unknown", "Unclassified", 1000)], "Unclassified")]:
            with self.subTest(label=label):
                blocked = compare_voluntary_nov(**args, deductions=deductions)
                self.assertIsNone(blocked.recommendation)
                self.assertFalse(blocked.tax_by_option)
                self.assertIn(label, blocked.text())
                self.assertIn("30 September 2025", blocked.text())
                self.assertIn("31 March 2026", blocked.text())

    def test_both_spouses_need_a_full_year(self):
        args = dict(marital="married", net_salary=60000, spouse_net_salary=30000, spouse_earns=True,
                    withheld_tax=9000, municipality="Zürich")
        for moved in (True, None):
            blocked = compare_voluntary_nov(**args, spouse_part_year=moved)
            self.assertEqual(blocked.status, CANNOT)
            self.assertIsNone(blocked.recommendation)
        self.assertEqual(compare_voluntary_nov(**args, spouse_part_year=False).status, "ok")
        self.assertEqual(compare_voluntary_nov(**args, spouse_part_year=False, months_liable=9).status, CANNOT)

    def test_calendar_period_drives_the_rate_without_a_part_year_flag(self):
        for facts, months in [
                ({"departure_date": "30.09.2025"}, 9),
                ({"arrival_date": "01.04.2025", "arrival_from": "abroad"}, 9),
                ({"arrival_date": "01.04.2025", "arrival_from": "abroad", "departure_date": "30.09.2025"}, 6),
                ({"months_liable": 6}, 6)]:
            with self.subTest(facts=facts):
                args = dict(net_salary=40000, withheld_tax=3000, deductions=self.DEDUCTIONS, municipality="Zürich")
                result = compare_voluntary_nov(**args, facts=facts)
                expected = compare_voluntary_nov(**args, part_year=True, months_liable=months)
                self.assertEqual(result.status, "ok")
                self.assertEqual(result.tax_by_option, expected.tax_by_option)
                self.assertIn(f"liability lasted {months} month", result.text())
                if months == 6:
                    self.assertEqual(result.tax_by_option["voluntary_nov"].quantize(CENT), D("4103.58"))
                    self.assertEqual(result.option("voluntary_nov").deduction_cantonal, D("6279"))

    def test_contradictions_and_unsettled_periods_do_not_produce_a_choice(self):
        for args in [
                dict(facts={"departure_date": "30.09.2025"}, part_year=False),
                dict(facts={"departure_date": "30.09.2025"}, months_liable=12),
                dict(facts={"months_liable": 9}, months_liable=6),
                dict(facts={"arrival_from": "abroad", "arrival_date": "01.04.2025"}, arrived_in_year=False),
                dict(facts={"arrival_from": "abroad", "arrival_date": "01.04.2025"}, arrival_from="canton"),
                dict(facts={"arrival_from": "abroad", "arrival_date": "01.04.2025", "departure_date": "31.03.2025"}),
                dict(facts={"departure_date": "15.02.2026"}, part_year=True, months_liable=9),
                dict(facts={"departure_date": "15.09.2025"}),
                dict(facts={"cross_border_move": True}),
                dict(facts={"cross_border_move": True, "arrival_from": "canton", "arrival_date": "01.04.2025"}),
                dict(facts={"cross_border_move": False, "departure_date": "30.09.2025"}),
                dict(facts={"deregistered_date": "25.09.2025"}),
                dict(arrived_in_year=True, arrival_from="abroad")]:
            with self.subTest(args=args):
                result = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", **args)
                self.assertEqual(result.status, CANNOT)
                self.assertIsNone(result.recommendation)
                self.assertFalse(result.tax_by_option)

    def test_payroll_months_are_separate_from_swiss_liability(self):
        # Six payslips at 6,666.67. A0N 7.77%, H1N 3.37%. Nine months of tax liability.
        result = compare_voluntary_nov(net_salary=35000, gross_salary=40000, tariff_code="A0N", correct_code="H1N",
                                       municipality="Zürich", facts={"departure_date": "30.09.2025", "months_withheld": 6})
        self.assertEqual(result.tax_by_option["stay"], D("3108.00"))
        self.assertEqual(result.tax_by_option["tariff_correction"], D("1348.00"))
        self.assertIn("liability lasted 9 month", result.reason)

    def test_part_year_irregular_pay_does_not_get_annualised(self):
        result = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich",
                                       facts={"departure_date": "30.09.2025", "gross_irregular": 2000})
        self.assertIsNone(result.recommendation)
        self.assertIsNone(result.tax_by_option["voluntary_nov"])
        self.assertIn("one-off net pay", result.reason)

    def test_part_year_comparison_is_quantified(self):
        # 6 months, actual net 40'000, deductions 6'279 (canton) / 5'729 (federal). Scaled to twelve months (x 2): net 80'000,
        # deductions 12'558 / 11'458 = the case worked in test_withholding (2'400 + 2'900 + 7'258 and 2'400 + 1'800 + 7'258):
        # annual ordinary tax 7'283.3012 + 923.85 = 8'207.1512. Applied to six months: x 6 / 12 = 4'103.5756 (4'103.58).
        # Withheld 3'000 (made up) -> effect 3'000 - 4'103.5756 = -1'103.5756: an ordinary assessment would cost 1'103.58 more.
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, deductions=self.DEDUCTIONS, municipality="Zürich",
                                    part_year=True, months_liable=6)
        self.assertEqual(res.status, "ok")
        self.assertEqual(res.tax_by_option["voluntary_nov"].quantize(CENT), D("4103.58"))
        self.assertEqual(res.option("voluntary_nov").tax_effect["total"].quantize(CENT), D("-1103.58"))
        self.assertEqual(res.recommendation, "stay")
        self.assertIn("reading", res.text())  # labelled as our interpretation
        for cid in ("wh.part_year.annualise_for_rate", "wh.part_year.irregular_not_annualised"):
            self.assertIn(cid, res.claims_used)

    def test_part_year_without_months_or_for_a_couple_stays_unquantified(self):
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", part_year=True)
        self.assertEqual(res.status, CANNOT)
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", part_year=True, months_liable=6,
                                    marital="married", spouse_earns=False)
        self.assertEqual(res.status, CANNOT)
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", part_year=True, months_liable=6,
                                    other_income=5000)
        self.assertEqual(res.status, CANNOT)

    def test_missing_withheld_amount_is_estimated_from_the_tariff_and_labelled(self):
        # Same six-month case, no withheld amount: A0N, gross 40'000 over 6 months -> 3'108.00 (see EstimateTests)
        # effect 3'108.00 - 4'103.5756 = -995.5756 (995.58 more)
        res = compare_voluntary_nov(net_salary=40000, deductions=self.DEDUCTIONS, municipality="Zürich", part_year=True,
                                    months_liable=6, tariff_code="A0N", gross_salary=40000)
        self.assertEqual(res.status, "ok")
        self.assertEqual(res.tax_by_option["stay"], D("3108.00"))
        self.assertEqual(res.option("voluntary_nov").tax_effect["total"].quantize(CENT), D("-995.58"))
        self.assertIn("estimate", res.text().lower())
        # neither the amount nor code and gross: cannot quantify
        self.assertEqual(compare_voluntary_nov(net_salary=40000, municipality="Zürich").status, CANNOT)

    def test_suggested_married_code_prices_both_correction_directions(self):
        # 12 x CHF 8,000. B3N: 12 x 124.00 = 1,488.00. C3N: 12 x 230.40 = 2,764.80.
        # Positive means a refund. Only the employee's withholding is being corrected.
        for applied, simplified, withheld, expected, corrected, refund in (
                ("B3N", False, D("1488.00"), "C3N", D("2764.80"), D("-1276.80")),
                ("C3N", True, D("2764.80"), "B3N", D("1488.00"), D("+1276.80"))):
            with self.subTest(applied=applied):
                facts = dict(civil_status="married", church_member=False, children_count=1,
                             eligible_children=1, eligible_children_elsewhere=2, spouse_status="spouse_withheld",
                             spouse_worldwide_income=not simplified, spouse_simplified_only=simplified,
                             swiss_payer=True, taxable_gross_correct=True, rate_gross_correct=True, simple_rate=True)
                result = compare_voluntary_nov(net_salary=80000, gross_salary=96000, withheld_tax=withheld,
                                               marital="married", spouse_earns=True, spouse_part_year=False,
                                               spouse_net_salary=0 if simplified else 30000, municipality="Zürich",
                                               tariff_code=applied, facts=facts)
                self.assertEqual(result.tax_by_option.get("tariff_correction"), corrected)
                option = result.option("tariff_correction")
                self.assertEqual(option.tax_effect["total"], refund)
                self.assertIn(f"With code {expected} instead of {applied}", option.note)

    def test_correction_option_has_a_chf_amount_when_code_and_gross_are_known(self):
        res = compare_voluntary_nov(net_salary=60000, withheld_tax=6216, municipality="Zürich", tariff_code="A0N", correct_code="H1N",
                                    gross_salary=80000)
        opt = res.option("tariff_correction")
        self.assertEqual(opt.tax_effect["total"], D("3520.00"))  # 6'216.00 - 2'696.00, hand-worked above
        self.assertIn("CHF 3'520", res.text())
        self.assertIn("estimate", opt.note.lower())
        # facts decide the correct code: single, one child, no church -> H1N
        res = compare_voluntary_nov(net_salary=60000, withheld_tax=6216, municipality="Zürich", tariff_code="A0N", gross_salary=80000,
                                    facts={"civil_status": "single", "children_count": 1, "eligible_children": 1, "church_member": False})
        self.assertEqual(res.option("tariff_correction").tax_effect["total"], D("3520.00"))
        # no code: still cannot quantify
        res = compare_voluntary_nov(net_salary=60000, withheld_tax=6216, municipality="Zürich")
        self.assertIsNone(res.option("tariff_correction").tax_effect["total"])


class ArrivalOriginTests(unittest.TestCase):
    ALL = [item("all", "Proven deductions", D("12558"), D("11458"))]  # 2'400 + 2'900 + 7'258 (canton), 2'400 + 1'800 + 7'258 (federal)

    def test_arrival_from_another_canton_means_the_whole_year(self):
        # Moved to Zürich in July from another canton: Zürich taxes the whole year, so the 80'000 of the whole year count and
        # nothing is scaled. Same figures as the full-year case: ordinary tax 7'283.3012 + 923.85 = 8'207.1512; withheld 9'000
        # (for the months in Zürich) -> 9'000 - 8'207.1512 = 792.8488, i.e. 792.85 less with an ordinary assessment.
        res = compare_voluntary_nov(net_salary=80000, withheld_tax=9000, deductions=self.ALL, municipality="Zürich", part_year=True,
                                    months_liable=6, arrived_in_year=True, arrival_from="canton")
        self.assertEqual(res.status, "ok")
        self.assertEqual(res.option("voluntary_nov").tax_effect["total"].quantize(CENT), D("792.85"))
        self.assertIn("another canton", res.text())
        for cid in ("wh.part_year.arrival_from_canton_whole_year", "wh.part_year.arrival_from_canton_declare_whole_income"):
            self.assertIn(cid, res.claims_used)

    def test_arrival_from_abroad_scales_the_rate_and_an_unknown_origin_is_not_guessed(self):
        # From abroad: the six-month case worked above (ordinary tax 8'207.1512 x 6 / 12 = 4'103.5756; withheld 3'000 -> 1'103.58 more)
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, deductions=[item("all", "Proven deductions", D("6279"), D("5729"), recurring=True)],
                                    municipality="Zürich", part_year=True, months_liable=6, arrived_in_year=True, arrival_from="abroad")
        self.assertEqual(res.option("voluntary_nov").tax_effect["total"].quantize(CENT), D("-1103.58"))
        self.assertIn("wh.part_year.arrival_income_from_arrival", res.claims_used)
        res = compare_voluntary_nov(net_salary=40000, withheld_tax=3000, municipality="Zürich", part_year=True, months_liable=6,
                                    arrived_in_year=True)
        self.assertEqual(res.status, CANNOT)
        self.assertIn("another canton", res.reason)

    def test_the_arrival_claims_carry_their_condition(self):
        claims = BOOK.fresh()
        self.assertIn("ABROAD", claims.claim("wh.part_year.arrival_income_from_arrival")["description"])
        self.assertIn("ANOTHER CANTON", claims.claim("wh.part_year.arrival_from_canton_whole_year")["description"])


class OneConsistentPropertyRuleTests(unittest.TestCase):
    def test_the_twenty_percent_flat_rate_is_cantonal_only(self):
        from tools.comparisons._core import MissingClaim
        book = BOOK.fresh()
        self.assertEqual(book.value("property.maintenance.flat_rate", "ZH"), D("0.20"))
        with self.assertRaises(MissingClaim):
            book.value("property.maintenance.flat_rate", "DBST")
        # the federal tax follows the LKV by building age: 10 % up to ten years, 20 % above
        self.assertEqual(book.value("property.federal.flat_rate_young", "DBST"), D("0.10"))
        self.assertEqual(book.value("property.federal.flat_rate_old", "DBST"), D("0.20"))


class DeductionSuggestionTests(unittest.TestCase):
    def test_new_deduction_claims_are_pinned_and_listed(self):
        queue = (ROOT / "rules/2025/REVIEW-QUEUE.md").read_text(encoding="utf8")
        for cid in FILE["claims"]:
            self.assertIn(f"| {cid} |", queue)
        for text in ("Not confirmed by an official source", "further education", "childcare", "medical"):
            self.assertIn(text, queue)

    def test_pillar_3a_debt_interest_and_buy_in_suggestions_cite_the_claims(self):
        by_id = {s["id"]: s for s in load_suggestions()}
        for sid, claim in (("wh-pillar-3a", "wh.ded.individual_not_in_tariff"),
                           ("wh-debt-interest", "wh.ded.individual_via_nov"),
                           ("wh-pension-buy-in", "wh.ded.recalc_excludes_additional")):
            self.assertIn(sid, by_id)
            self.assertIn(claim, by_id[sid]["claims"], sid)
            self.assertTrue(by_id[sid]["when"], sid)

    def test_triggers_fire_from_the_signals(self):
        def answered(**values):
            return {key: {"status": "answered", "value": value} for key, value in values.items()}
        ids = lambda out: {s["id"] for s in out}  # noqa: E731
        everything = triggered_suggestions(answered(quellensteuer=True, pillar_3a=True, debts=True, pillar_2_buyin=True))
        self.assertTrue({"wh-pillar-3a", "wh-debt-interest", "wh-pension-buy-in"} <= ids(everything))
        only_debts = triggered_suggestions(answered(quellensteuer=True, pillar_3a=False, debts=True, pillar_2_buyin=False))
        self.assertEqual(ids(only_debts), {"wh-debt-interest"})
        # not taxed at source: nothing; unresolved answer: nothing
        self.assertEqual(triggered_suggestions(answered(quellensteuer=False, debts=True, pillar_2_buyin=True)), [])
        self.assertEqual(triggered_suggestions({"quellensteuer": {"status": "answered", "value": True}, "debts": {"status": "pending"}}), [])


class TariffClaimFileTests(unittest.TestCase):
    def test_every_claim_has_tier_page_hash_and_a_german_quote(self):
        for cid, claim in FILE["claims"].items():
            with self.subTest(cid):
                src = claim["source"]
                self.assertTrue(src["pdf_page"] >= 1 and src["locator"].strip() and re.fullmatch(r"[0-9a-f]{64}", src["sha256"]))
                self.assertEqual(claim["tax_year"], 2025)
                self.assertIn(claim["source_tier"], (1, 2, 3))

    @unittest.skipUnless(CACHE and shutil.which("pdftotext"), "needs TAX_SKILL_SOURCE_DIR and pdftotext (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_cached_files_match_hashes_and_quotes_are_on_the_stated_page(self):
        for doc_id, doc in FILE["documents"].items():
            self.assertEqual(hashlib.sha256((Path(CACHE) / doc["cache_filename"]).read_bytes()).hexdigest(), doc["sha256"], doc_id)
        for cid, claim in FILE["claims"].items():
            source = claim["source"]
            doc = FILE["documents"].get(source["document_id"]) or BOOK.documents[source["document_id"]]
            path = Path(CACHE) / doc["cache_filename"]
            self.assertTrue(page_contains(path, source["pdf_page"], source["locator"]), cid)


class CorrectedMainFileQuoteTests(unittest.TestCase):
    """The main rules file claims whose quotes were made contiguous after the 2026-11-12 source review."""
    CLAIMS = ("commute.cap.zh", "commute.cap.dbst", "pillar3a.covered.maximum", "debt_interest.gross_return_extra",
              "nov.other_income.threshold", "commute.private_vehicle.typical_days", "disability.flat.deafness_or_dialysis",
              "two_earner.federal.equality_boundary", "fx.USD.annual_average", "fx.EUR.annual_average", "fx.JPY.annual_average",
              "fx.USD.year_end", "fx.EUR.year_end", "fx.JPY.year_end", "wh.part_year.arrival_income_from_arrival",
              "wh.part_year.arrival_from_canton_whole_year", "wh.part_year.arrival_from_canton_declare_whole_income")

    @unittest.skipUnless(CACHE and shutil.which("pdftotext"), "needs TAX_SKILL_SOURCE_DIR and pdftotext (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_quotes_are_contiguous_on_the_stated_page_and_carry_no_ellipsis(self):
        main = json.loads((ROOT / "rules/2025/zh-2025.json").read_text(encoding="utf8"))["claims"]
        withholding = json.loads((ROOT / "rules/2025/withholding-2025.json").read_text(encoding="utf8"))["claims"]
        for cid in self.CLAIMS:
            claim = main.get(cid) or withholding[cid]
            src = claim["source"]
            doc = BOOK.documents[src["document_id"]]
            self.assertNotIn("[...]", src["locator"], cid)
            self.assertTrue(page_contains(Path(CACHE) / doc["cache_filename"], src["pdf_page"], src["locator"]), cid)


if __name__ == "__main__":
    unittest.main()
