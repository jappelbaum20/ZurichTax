"""What fictional taxpayers see when the withholding route needs a qualification."""
import unittest
from decimal import Decimal as D
from unittest.mock import Mock

from tools.comparisons.deductions import compare_pillar_3a
from tools.journey import Journey
from tools.tax_estimate import estimate_income_tax, federal_warning
from tools.withholding import decide_route, load_book
from tools.withholding.compare import compare_voluntary_nov


def route(**changes):
    facts = dict(permit="permit_b", withheld=True, civil_status="single", gross_income=D(40000),
                 other_income=D(0), wealth=D(0), self_employment=False, vst_refund=False,
                 previously_in_nov=False, months_liable=12, deduction_signals=[])
    return decide_route({**facts, **changes}, tax_year=2025)


class WithholdingMessages(unittest.TestCase):
    def test_other_income_limits(self):
        for wants, expected in [(False, "withholding_only"), (True, "voluntary_nov")]:
            for income in (0, 1, 2999, 3000):
                with self.subTest(wants=wants, income=income):
                    result = route(other_income=income, wants_ordinary=wants)
                    self.assertEqual(result.route, "mandatory_nov" if income == 3000 else expected)
                    text = result.text()
                    if income in (1, 2999):
                        self.assertIn("below Zurich's limit of CHF 3'000", text)
                        self.assertIn("KS 45, section 11.2, pp. 64–65", text)
                        self.assertIn("no minimum", text)
                        self.assertIn("request the forms no later than 31 March 2026", text)
                        self.assertNotRegex(text.lower(), "nothing to file|no tax return|you may ask")
                    else:
                        self.assertNotIn("no minimum", text)
                        if income == 0:
                            self.assertIn("You may ask" if wants else "nothing to file", text)

    def test_comparison_keeps_the_filing_question_open(self):
        for inputs in (dict(other_income=1), dict(facts={"other_income": "2'999"})):
            with self.subTest(inputs=inputs):
                result = compare_voluntary_nov(net_salary=60000, withheld_tax=5000, municipality="Zürich", **inputs)
                self.assertIn("ask the tax office in writing", result.text())
                self.assertNotIn("nothing to file", result.text())

    def test_intake_warning_reaches_the_comparison_without_changing_the_amount(self):
        journey = Mock(year=2025, data={"choices": {}})
        journey._claim_book.return_value = load_book(2025)
        journey.effective_answers.return_value = {
            "wt_untaxed": {"status": "answered", "value": "income"},
            "wt_untaxed_income_amount": {"status": "answered", "value": 2999},
        }
        args = dict(net_salary=60000, withheld_tax=5000, municipality="Zürich")
        result = Journey.run_voluntary_assessment(journey, **args)
        self.assertEqual(result["tax_by_option_chf"], compare_voluntary_nov(**args).to_dict()["tax_by_option_chf"])
        self.assertIn("ask the tax office in writing", result["text"])
        self.assertNotIn("nothing to file", result["text"])

    def test_leaver_deadlines(self):
        dates = dict(departure_date="30.09.2025", deregistered_date="30.09.2025", months_liable=9)
        self.assertIn("30 September 2025", route(**dates, wants_ordinary=True).deadline_text)
        self.assertIn("31 March 2026", route(**dates, tariff_code="B0N").deadline_text)

    def test_spouse_warning_follows_the_calculation(self):
        couple = dict(civil_status="married", spouse_status="spouse_withheld", spouse_gross_income=D(50000))
        for changes, expected in [({}, "withholding_only"), (dict(wants_ordinary=True), "voluntary_nov"),
                                  (dict(spouse_gross_income=D(60000)), "mandatory_nov"),
                                  (dict(tariff_code="A0N"), "tariff_correction"),
                                  (dict(wealth=None), None), (dict(foreign_property=True), "needs_advisor")]:
            with self.subTest(expected=expected):
                result = route(months_liable=6, **{**couple, **changes})
                self.assertEqual(result.route, expected)
                self.assertIn("CHF 120'000 test for your spouse may be wrong", result.text())
                self.assertIn("different months", result.text())
                self.assertIn("one-off payment", result.text())
                self.assertIn("Ask the tax office whether you must file a full return.", result.text())
        self.assertNotIn("test for your spouse", route(**couple).text())
        self.assertNotIn("test for your spouse", route(months_liable=6).text())


class FilingMessages(unittest.TestCase):
    forms = "request the forms no later than 31 March 2026, even if you have left Switzerland."
    comparison = dict(net_salary=60000, municipality="Zürich")

    def test_other_income_before_deregistration(self):
        dates = dict(departure_date="30.09.2025", deregistered_date="25.09.2025")
        for wants in (False, True):
            with self.subTest(wants=wants):
                result = route(other_income=1500, gross_income=45000, wants_ordinary=wants, months_liable=9, **dates)
                self.assertIn(self.forms, result.text())
                self.assertIn("25 September 2025 (the day you deregister)", result.text())
                self.assertNotIn("Before 25 September 2025, ask", result.text())
        blocked = compare_voluntary_nov(**self.comparison, withheld_tax=5000, other_income=1500, facts=dates)
        self.assertIn(self.forms, blocked.text())
        self.assertIn("Voluntary ordinary assessment deadline: 25 September 2025", blocked.text())

    def test_planned_departure_after_tax_year(self):
        dates = dict(departure_date="15.02.2026")
        result = compare_voluntary_nov(**self.comparison, withheld_tax=5000, other_income=1500, facts=dates)
        self.assertIn(self.forms, result.text())
        self.assertIn("Voluntary ordinary assessment deadline: 15 February 2026", result.text())
        self.assertIn("send the request before you deregister", result.text())

    def test_correction_keeps_filing_question(self):
        for dates in ({}, dict(departure_date="30.09.2025", deregistered_date="25.09.2025", months_liable=9)):
            with self.subTest(dates=dates):
                result = route(gross_income=60000, other_income=2500, wealth=10000, tariff_code="A0Y",
                               church_member=False, **dates)
                self.assertEqual((result.route, result.deadline_text), ("tariff_correction", "31 March 2026"))
                self.assertIn("church tax", result.text())
                self.assertIn("ZHServices", result.text())
                self.assertIn("below Zurich's limit of CHF 3'000", result.text())
                self.assertIn(self.forms, result.text())
                if dates:
                    self.assertIn("Voluntary ordinary assessment deadline: 25 September 2025", result.text())

    def test_voluntary_reason_names_deductions(self):
        result = route(other_income=500, deduction_signals=["pillar_3a", "childcare"])
        self.assertIn("pillar 3a payments, childcare costs", result.text())
        self.assertIn("no minimum", result.text())
        self.assertIn("could save you money or cost you more", result.text())

    def test_conflicting_income(self):
        for intake, comparison in [(2500, 3200), (2500, 3000), (3200, 2500), (1, 2999), (0, 500)]:
            with self.subTest(intake=intake, comparison=comparison):
                result = compare_voluntary_nov(**self.comparison, withheld_tax=5000, other_income=comparison,
                                               facts={"other_income": intake})
                text = result.text()
                self.assertIn("other income differs between intake", text)
                self.assertIn("Check both amounts", text)
                self.assertNotIn("nothing to file", text)
                self.assertEqual("below Zurich's limit" in text, max(intake, comparison) < 3000)

    def test_equal_cost_does_not_settle_filing(self):
        args = dict(**self.comparison, other_income=1500)
        ordinary = compare_voluntary_nov(**args, withheld_tax=5000).tax_by_option["voluntary_nov"]
        result = compare_voluntary_nov(**args, withheld_tax=ordinary)
        self.assertIn("The two routes cost about the same", result.text())
        self.assertNotIn("does not bind later years", result.text())
        self.assertIn("ask the tax office in writing", result.text())


class FederalMessages(unittest.TestCase):
    warning = "Federal tax amounts under CHF 25 are not collected"

    def test_unknown_amount_has_no_warning(self):
        self.assertEqual(federal_warning(load_book(), None), "")

    def test_estimate_after_family_credits(self):
        # ESTV Form 58c (2025), p. 1. Family tariff less CHF 263 per child.
        # 259 - 263 floored at zero, 287 - 263 = 24, 551 - 526 = 25.
        for income, children, amount in [(54500, 1, 0), (55900, 1, 24), (66500, 2, 25)]:
            with self.subTest(amount=amount):
                estimate = estimate_income_tax(taxable_income_cantonal=income, municipality="Zürich",
                                               marital="single_parent", children_federal=children)
                self.assertEqual(estimate["federal_tax"], amount)
                self.assertEqual(estimate.get("federal_warning", ""), (
                    self.warning + ", so the federal tax estimate can be up to CHF 24 too high." if amount == 24 else ""))

    def test_comparison_checks_tax_not_saving(self):
        # A CHF 100 top-up saves CHF 2 in either case. Only the first brings tax below CHF 25.
        for income in (56000, 57000):
            with self.subTest(income=income):
                result = compare_pillar_3a(contributed=7158, has_pension_fund=True,
                                           tax=dict(taxable_income_cantonal=income, municipality="Zürich",
                                                    marital="single_parent", children_federal=1))
                self.assertEqual(result.option("top_up").tax_effect["federal"], 2)
                self.assertEqual(result.text().count(self.warning), int(income == 56000))

    def test_ordinary_comparison_uses_the_actual_period(self):
        # Form 58c p. 1. CHF 36.95 for twelve months, half of that for six.
        arrival = {"arrival_from": "abroad", "arrival_date": "01.07.2025"}
        for pay, facts in [(10000, arrival), (10800, arrival), (20000, {})]:
            with self.subTest(pay=pay):
                result = compare_voluntary_nov(net_salary=pay, withheld_tax=500, municipality="Zürich", facts=facts,
                                               part_year=bool(facts), months_liable=6 if facts else 12)
                self.assertEqual(result.status, "ok")
                self.assertEqual(result.text().count(self.warning), int(bool(facts)))
                if pay == 10800:  # CHF 49.25 / 2 exceeds CHF 24.
                    self.assertIn(self.warning + ", so the federal tax estimate can be almost CHF 25 too high.",
                                  result.text())
