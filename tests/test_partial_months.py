"""Fictional 2025 stays. KS 45 p. 64 and ZStB 87.3 Rz 13 give no partial-month divisor."""
import sys
import unittest
from decimal import Decimal as D

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_end_to_end as journeys  # noqa: E402
from test_withholding import route  # noqa: E402


def stay(**changes):
    return route(**{**dict(arrival_from="abroad", arrival_date="30.04.2025", departure_date="01.09.2025",
                           gross_income=D(45000), months_liable=6), **changes})


class PartialMonths(unittest.TestCase):
    def test_six_months(self):
        # Four full months give 135,000. Six touched give 90,000.
        self.assertEqual(stay().route, "needs_advisor")

    def test_four_months(self):
        self.assertEqual(stay(months_liable=4).route, "needs_advisor")

    def test_five_months(self):
        self.assertEqual(stay(months_liable=5).route, "needs_advisor")

    def test_no_months(self):
        self.assertEqual(stay(months_liable=None).route, "needs_advisor")

    def test_no_voluntary(self):
        self.assertEqual(stay(wants_ordinary=True).route, "needs_advisor")

    def test_no_correction(self):
        self.assertEqual(stay(tariff_code="B0N").route, "needs_advisor")

    def test_spouse(self):
        result = stay(gross_income=D(20000), civil_status="married", spouse_status="spouse_withheld",
                      spouse_gross_income=D(45000))
        self.assertEqual(result.route, "needs_advisor")
        self.assertIn("test for your spouse may be wrong", result.text())

    def test_one_month(self):
        self.assertEqual(stay(arrival_date="02.09.2025", departure_date="20.09.2025",
                              months_liable=1, gross_income=D(100)).route, "needs_advisor")

    def test_invalid_count(self):
        for count in (3, 7):
            result = stay(months_liable=count)
            self.assertEqual(result.status, "needs_facts")
            self.assertIn("Please check the number of months", result.text())
            self.assertNotIn("scaled your income", result.text())

    def test_arrival_only(self):
        self.assertEqual(stay(departure_date=None, gross_income=D(85000), months_liable=9).route, "needs_advisor")

    def test_departure_only(self):
        self.assertEqual(stay(arrival_date=None, arrival_from=None, gross_income=D(85000), months_liable=9).route, "needs_advisor")

    def test_exact_upper_bound(self):
        self.assertEqual(stay(gross_income=D(40000)).route, "needs_advisor")

    def test_exact_lower_bound(self):
        self.assertEqual(stay(gross_income=D(60000)).route, "mandatory_nov")

    def test_one_off(self):
        # 37,500 x 3 + 7,500 reaches 120,000. One franc more irregular pay drops below it.
        self.assertEqual(stay(gross_irregular=D(7500)).route, "needs_advisor")
        self.assertEqual(stay(gross_irregular=D(7501)).route, "withholding_only")
        self.assertEqual(stay(gross_irregular=D(45000)).route, "withholding_only")

    def test_independent_reasons(self):
        for reason, changes in [("stays_in_nov", dict(previously_in_nov=True)), ("other_income", dict(other_income=D(3000))),
                                ("wealth", dict(wealth=D(500000))), ("spouse_gross_income", dict(civil_status="married",
                                 spouse_status="spouse_withheld", spouse_gross_income=D(61000)))]:
            result = stay(months_liable=4, **changes)
            self.assertEqual(result.route, "mandatory_nov")
            self.assertEqual([t["id"] for t in result.triggers], [reason])
            self.assertNotIn("how to count partial months", result.text())

    def test_no_pay(self):
        result = stay(arrival_date="02.09.2025", departure_date="20.09.2025", months_liable=1, gross_income=D(0))
        self.assertEqual(result.route, "withholding_only")
        self.assertNotIn("how to count partial months", result.text())


class Intake(journeys.JourneyCase):
    def intake(self, months=6, gross=45000, arrival="30.04.2025", departure="01.09.2025", **changes):
        j = self.open(2025, consent=journeys.consent())
        j.triage({**journeys.TRIAGE, "t_household": "alone", "t_withheld": "yes", "t_permit": "foreign_other",
                  "t_gross_over": "no", "t_home_office_commute": "none", "t_arrival_departure": "yes"})
        pay = dict(amount=gross, swiss_payer=True, taxable_gross_correct=True, rate_gross_correct=True)
        given = {**journeys.WithholdingCase._withholding_answers(self), "pillar_3a": False, "wt_gross_income": [pay],
                 "moved_during_year": True, "move_details": ["Moved to Zürich (fictional)"],
                 "cross_border_dates": [d for d in (arrival, departure) if d[0].isdigit()], "wt_moved_from": "abroad",
                 "wt_months_withheld": months or 6, "wt_months_in_ch": months, "wt_arrival_date": arrival,
                 "wt_departure_date": departure, **changes}
        seen = set()
        while question := j.next_question():
            key = question["id"]
            self.assertNotIn(key, seen)
            seen.add(key)
            if key == "wt_months_in_ch" and months is None:
                j.answer(key, status="pending")
            else:
                j.answer(key, given[key])
        self.assertIn("wt_months_in_ch", seen)
        return j

    def test_summary_and_gates(self):
        j = self.intake()
        self.assertEqual(j.withholding_route()["route"], "needs_advisor")
        summary = j.intake_summary_text()
        self.assertNotRegex(summary.lower(), "nothing to file|no tax return|assessment is required")
        for phrase in ("arrival on 30.04.2025", "departure on 01.09.2025", "Ask the tax office in writing",
                       "request the forms no later than 31 March 2026, even if you have left Switzerland",
                       "Voluntary ordinary assessment deadline: 1 September 2025", "send the request before you deregister",
                       "Tariff correction deadline: 31 March 2026"):
            self.assertIn(phrase, summary)
        result = j.run_voluntary_assessment(net_salary=35000, withheld_tax=5000, municipality="Zürich")
        self.assertIsNone(result["recommendation"])
        self.assertFalse(result["tax_by_option_chf"])
        self.assertFalse(j.filing_gate()[0])
        for module in ("06-optimization", "08-filing"):
            with self.assertRaisesRegex(journeys.JourneyError, "Ask the tax office in writing"):
                j.approve(module, taxpayer_said_yes=True)
        with self.assertRaisesRegex(journeys.FilingBlocked, "Ask the tax office in writing"):
            j.mark_filed("2026-03-20", taxpayer_submitted=True)

    def test_pending(self):
        self.assertEqual(self.intake(None).withholding_route()["route"], "needs_advisor")

    def test_entered_counts(self):
        for months in (4, 5):
            self.home = self.tmp / str(months)
            self.assertEqual(self.intake(months).withholding_route()["route"], "needs_advisor")

    def test_other_stays(self):
        for i, (start, end, months, pay, expected) in enumerate([
            ("30.04.2025", "01.09.2025", 6, 20000, "withholding_only"),
            ("01.05.2025", "31.08.2025", 4, 45000, "mandatory_nov"),
            ("01.05.2025", "31.08.2025", 4, 39000, "withholding_only"),
            ("30.04.2025", "I'm staying", 9, 85000, "needs_advisor"),
            ("30.04.2025", "I'm staying", 9, 79000, "withholding_only"),
            ("I didn't arrive this year", "01.09.2025", 9, 85000, "needs_advisor"),
            ("I didn't arrive this year", "01.09.2025", 9, 91000, "mandatory_nov"),
        ]):
            self.home = self.tmp / str(i)
            result = self.intake(months, pay, start, end).withholding_route()
            self.assertEqual(result["route"], expected, result["text"])
            self.assertEqual("how to count partial months" in result["text"], expected == "needs_advisor")

    def test_irregular_and_exact_threshold(self):
        j = self.intake(wt_gross_irregular=[{"amount": 7500}])
        self.assertEqual(j.withholding_route()["route"], "needs_advisor")
        j.answer("wt_gross_irregular", [{"amount": 7501}], change=True)
        self.assertEqual(j.withholding_route()["route"], "withholding_only")

    def test_same_month_and_zero_pay(self):
        j = self.intake(1, 100, "02.09.2025", "20.09.2025")
        self.assertEqual(j.withholding_route()["route"], "needs_advisor")
        pay = j.effective_answers()["wt_gross_income"]["value"][0]
        j.answer("wt_gross_income", [dict(pay, amount=0)], change=True)
        self.assertEqual(j.withholding_route()["route"], "withholding_only")

    def test_previous(self):
        self.assertEqual(self.intake(wt_previous_nov=True).withholding_route()["route"], "mandatory_nov")
