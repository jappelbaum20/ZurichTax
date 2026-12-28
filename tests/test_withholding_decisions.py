"""Fictional 2025 cases. Use the same taxable amounts on the release and the current pack."""
import inspect
import unittest
from decimal import Decimal as D
from pathlib import Path

from tools.comparisons.deductions import check_childcare
from tools.withholding import decide_route
from tools.withholding.compare import compare_voluntary_nov, item

CENT = D("0.01")
SINGLE = dict(civil_status="single", children_count=0, church_member=False)


def parent(**changes):
    # ESTV tar25zh, 6,651–6,700: A0N 7.77%, H1N 3.37% of 80,000.
    # RRB 833 p. 5: 52,460 -> (126+240+388+555+207.60)*2.17 = 3291.022.
    # Form 58c p. 1: 56,600 -> 289 + 6*2 - 263 = 38.
    args = dict(net_salary=68000, gross_salary=80000, withheld_tax=6216, tariff_code="A0N",
                correct_code="H1N", marital="single_parent", children_federal=1, municipality="Zürich",
                facts=dict(SINGLE, children_count=1, eligible_children=1),
                deductions=[item("all", "Proven costs", 2040+4200+9300, 2040+2500+6800)])
    return compare_voluntary_nov(**{**args, **changes})


def couple(**changes):
    # ESTV tar25zh, 7,951–8,000: B0N 6.22%, B3N 1.55% of 96,000.
    # RRB 833 p. 5: 41,940 -> (126+240+388+202)*2.17 = 2074.52.
    # Form 58c p. 1: 50,500 -> 208 before credits. Only count eligible household members.
    args = dict(net_salary=82000, gross_salary=96000, withheld_tax=D("5971.20"), tariff_code="B0N",
                correct_code="B3N", marital="married", spouse_earns=False, children_federal=3, municipality="Zürich",
                facts=dict(civil_status="married", spouse_status="spouse_no_income", children_count=3,
                           eligible_children=3, church_member=False),
                deductions=[item("all", "Proven costs", 2460+9700+27900, 2460+5800+20400+2800)])
    if "spouse_part_year" in inspect.signature(compare_voluntary_nov).parameters:
        args["spouse_part_year"] = False
    return compare_voluntary_nov(**{**args, **changes})


def dated(gross, **dates):
    facts = dict(permit="permit_b", withheld=True, civil_status="single", gross_income=D(gross),
                 other_income=D(0), wealth=D(0), self_employment=False, vst_refund=False,
                 previously_in_nov=False, months_liable=None, deduction_signals=[])
    return decide_route({**facts, **dates}, tax_year=2025)


class Decisions(unittest.TestCase):
    def test_parent_633(self):
        result = parent()
        amounts = result.tax_by_option
        self.assertEqual(amounts["tariff_correction"], D(2696))
        self.assertEqual(amounts["voluntary_nov"].quantize(CENT), D("3329.02"))
        self.assertEqual((amounts["voluntary_nov"] - amounts["tariff_correction"]).quantize(CENT), D("633.02"))
        self.assertEqual(result.recommendation, "tariff_correction")
        self.assertIn("CHF 2'696", result.reason)
        self.assertIn("CHF 3'329.02", result.reason)
        self.assertIn("cannot take the request back", result.text())
        self.assertIn("every following year", result.text())

    def test_couple_586(self):
        result = couple()
        self.assertEqual(result.tax_by_option["tariff_correction"], D(1488))
        self.assertEqual(result.tax_by_option["voluntary_nov"], D("2074.52"))
        self.assertEqual(result.recommendation, "tariff_correction")

    def test_children_elsewhere(self):
        result = couple(children_federal=0, facts=dict(civil_status="married", spouse_status="spouse_no_income",
                        children_count=0, eligible_children_elsewhere=3, church_member=False))
        self.assertEqual(result.tax_by_option["voluntary_nov"], D("2282.52"))
        self.assertEqual(result.recommendation, "tariff_correction")

    def test_correction_equal(self):
        # Vary only the statement total. The estimated refund remains 5971.20 - 1488 = 4483.20.
        result = couple(withheld_tax=D("6557.72"))
        self.assertEqual(result.tax_by_option["tariff_correction"], result.tax_by_option["voluntary_nov"])
        self.assertEqual(result.recommendation, "tariff_correction")

    def test_correction_within_margin(self):
        result = couple(withheld_tax=D("6657.72"))
        self.assertEqual(result.recommendation, "tariff_correction")
        self.assertIn("CHF 100", result.reason)

    def test_correction_dearer(self):
        result = couple(withheld_tax=D("6657.73"))
        self.assertIsNone(result.recommendation)
        self.assertIn("CHF 100.01 less than the corrected tax", result.reason)

    def test_unpriced(self):
        result = parent(gross_salary=None)
        self.assertIsNone(result.recommendation)
        self.assertIn("clarify the code first", result.reason)
        self.assertIn("Voluntary ordinary assessment deadline", result.text())
        self.assertIn("Tariff correction deadline", result.text())

    def test_wealth(self):
        result = parent(wealth=50000)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.recommendation, "tariff_correction")
        self.assertIn("at least", result.reason)

    def test_no_refund(self):
        result = parent(tariff_code="H1N", correct_code="A0N", facts=SINGLE, withheld_tax=2696)
        self.assertIsNone(result.recommendation)
        self.assertIn("would not reduce", result.reason)

    def test_unknown_code(self):
        result = compare_voluntary_nov(net_salary=48000, withheld_tax=5000, municipality="Zürich")
        self.assertIsNone(result.recommendation)
        self.assertIn("clarify the code first", result.reason)

    def test_margin(self):
        # RRB single tariff 1,901 * 2.17 plus Form 58c single tax 348 = 4473.17.
        args = dict(net_salary=48000, municipality="Zürich", facts=SINGLE, tariff_code="A0N")
        for difference, pick in [(100, None), (0, None), (101, "voluntary_nov"), (-101, "stay")]:
            result = compare_voluntary_nov(**args, withheld_tax=D("4473.17")+difference)
            self.assertEqual(result.tax_by_option["voluntary_nov"], D("4473.17"))
            self.assertEqual(result.recommendation, pick)
            if pick is None:
                self.assertIn("too small", result.reason)
                self.assertIn("not an official figure", result.reason)

    def test_estimated(self):
        result = compare_voluntary_nov(net_salary=48000, municipality="Zürich", facts=SINGLE,
                                       tariff_code="A0N", gross_salary=80000)
        self.assertIsNone(result.recommendation)
        self.assertIn("cannot tell how accurate", result.reason)

    def test_unplaced_bonus(self):
        result = compare_voluntary_nov(net_salary=48000, municipality="Zürich", facts=dict(SINGLE, gross_irregular=5000),
                                       tariff_code="A0N", withheld_tax=6216)
        self.assertIsNone(result.recommendation)
        self.assertIn("cannot tell how accurate", result.reason)

    def test_conflicting_code(self):
        for changes in (dict(tariff_mismatch=["church"]), dict(facts=dict(SINGLE, tariff_code="A0Y")),
                        dict(facts=dict(SINGLE, simple_rate=None)), dict(facts=None, correct_code="A0N")):
            args = dict(net_salary=48000, municipality="Zürich", facts=SINGLE, tariff_code="A0N", withheld_tax=6216)
            self.assertIsNone(compare_voluntary_nov(**{**args, **changes}).recommendation)

    def test_february(self):
        result = dated(109450, arrival_from="abroad", arrival_date="01.02.2025")
        self.assertEqual(result.route, "withholding_only")
        self.assertIn("119'400", result.text())

    def test_boundaries(self):
        # ZStB 87.3 Rz 13 and KS 45 p. 64 annualise regular gross. KS 45 p. 22 uses
        # 30 days for payroll, without specifying the threshold convention. Use only full months and months touched.
        for day, threshold in [("01.01", 120000), ("01.02", 110000), ("01.03", 100000),
                               ("02.02", 109000), ("30.04", D("80333.33")), ("exit01.09", 90000), ("exit30.09", 90000)]:
            dates = (dict(departure_date=day[4:]+".2025") if day.startswith("exit") else
                     dict(arrival_date=day+".2025", arrival_from="abroad"))
            for delta, route in [(-1, "withholding_only"), (1, "mandatory_nov")]:
                with self.subTest(day=day, delta=delta):
                    result = dated(threshold+delta, **dates)
                    if day in ("02.02", "30.04") or (day == "exit01.09" and delta < 0):
                        self.assertEqual(result.route, "needs_advisor")
                        self.assertIn("The sources we checked don't settle how to count these partial months for this test.", result.text())
                    else:
                        self.assertEqual(result.route, route)

    def test_statement_period(self):
        result = compare_voluntary_nov(net_salary=40000, withheld_tax=5400, municipality="Zürich",
                                       part_year=True, months_liable=6, facts=dict(months_withheld=9,
                                       arrival_from="abroad", arrival_date="01.07.2025"))
        self.assertIn("months of withholding", result.reason)
        self.assertIsNone(result.recommendation)
        self.assertFalse(result.tax_by_option)

    def test_credit_instructions(self):
        path = Path(__file__).resolve().parents[1] / "modules/06-optimization/INSTRUCTIONS.md"
        text = path.read_text()
        self.assertIn("Never copy the deduction counts into the credit counts", text)
        self.assertIn("live in the taxpayer’s household", text)

    def test_single_child(self):
        child = dict(cost=18000, age_at_year_end=5, same_household=True, linked_to_work=True, supported=True,
                     all_carers_unavailable=True, half_share=True, joint_proof=True, other_parent_cost=12000)
        result = check_childcare(children=[child])
        self.assertNotIn("other children", result.reason)
        self.assertIn("The federal total is still open", result.reason)
