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
            self.assertNotIn("The sources we checked don't settle how to count these partial months for this test.", result.text())

    def test_zero_full_months_at_limit(self):
        dates = dict(arrival_date="02.09.2025", departure_date="20.09.2025", months_liable=1)
        self.assertEqual(stay(**dates, gross_income=D(10000)).route, "mandatory_nov")
        self.assertEqual(stay(**dates, gross_income=D(9999)).route, "needs_advisor")
        self.assertEqual(stay(**dates, gross_income=D(130000), gross_irregular=D(125000)).route, "mandatory_nov")
        spouse = stay(**dates, gross_income=D(100), civil_status="married", spouse_status="spouse_withheld",
                      spouse_gross_income=D(10000))
        self.assertEqual(spouse.route, "mandatory_nov")
        self.assertEqual(spouse.triggers[0]["id"], "spouse_gross_income")
        self.assertIn("test for your spouse may be wrong", spouse.text())
        adjacent = dict(arrival_date="15.04.2025", departure_date="15.05.2025", months_liable=2)
        self.assertEqual(stay(**adjacent, gross_income=D(20000)).route, "mandatory_nov")
        self.assertEqual(stay(**adjacent, gross_income=D(19999)).route, "needs_advisor")

    def test_canton_departure(self):
        # January through September gives 113,333.33. January through August gives 127,500.
        args = dict(arrival_from="canton", arrival_date=None, gross_income=D(85000), months_liable=9)
        result = stay(**args)
        self.assertNotIn("nothing to file", result.text())
        self.assertEqual(result.route, "needs_advisor")
        self.assertIn("Partial month: departure on 01.09.2025", result.text())
        self.assertIn("from 1 January", result.text())
        self.assertIn("The sources we checked don't settle how to count these partial months for this test.", result.text())
        self.assertNotIn("We do not scale it up", result.text())
        self.assertEqual(stay(**dict(args, arrival_date="15.04.2025")).route, "needs_advisor")
        for count in (7, 10):
            self.assertEqual(stay(**dict(args, months_liable=count)).status, "needs_facts")
        self.assertEqual(stay(**dict(args, gross_income=D(90000))).route, "mandatory_nov")
        self.assertEqual(stay(**dict(args, gross_income=D(79999))).route, "withholding_only")

    def test_open_employer(self):
        for extra in (dict(swiss_payer=None, payer_unasked=True), dict(swiss_payer=False)):
            result = stay(**extra, gross_income=D(60000), confirmed_gross=D(0))
            self.assertIn("You must file a full return. Ask for the forms by 31 March 2026 if they do not arrive.", result.text())
            below = stay(**extra, gross_income=D(59999), confirmed_gross=D(0))
            self.assertNotIn("You must file a full return.", below.text())

    def test_missing_trigger_first(self):
        for extra in (dict(previously_in_nov=None), dict(wealth=None), dict(other_income=None),
                      dict(civil_status="married", spouse_status="spouse_withheld", spouse_gross_income=None)):
            result = stay(**extra)
            self.assertEqual(result.status, "needs_facts")
            self.assertTrue(result.missing)
            self.assertIn("check_residence_months", result.flags)
            self.assertIn("31 March 2026", result.text())
        self.assertEqual(stay(wealth=None, previously_in_nov=True).route, "mandatory_nov")

    def test_advisor_notes(self):
        result = stay(other_income=D(500), foreign_property=True)
        self.assertEqual(result.route, "needs_advisor")
        self.assertIn("below Zurich's limit of CHF 3'000", result.text())
        self.assertIn("no minimum", result.text())
        self.assertIn("You own property abroad.", result.text())
        self.assertIn("wh.foreign.property_declared", result.claims)
        self.assertNotIn("no minimum", stay().text())

    def test_month_wording(self):
        result = stay(arrival_date="01.07.2025", departure_date=None, months_liable=None)
        self.assertIn("We counted 6 months in Switzerland from your dates.", result.text())
        self.assertNotRegex(result.text(), r"out of 30|month\(s\)|6\.00 months")
        invalid = stay(arrival_date="02.09.2025", departure_date="20.09.2025", months_liable=2)
        self.assertIn("0 full calendar months and touch 1 calendar month.", invalid.text())
        invalid = stay(arrival_date="02.07.2025", months_liable=4)
        self.assertIn("1 full calendar month and touch 3 calendar months.", invalid.text())

    def test_no_pay(self):
        result = stay(arrival_date="02.09.2025", departure_date="20.09.2025", months_liable=1, gross_income=D(0))
        self.assertEqual(result.route, "withholding_only")
        self.assertNotIn("The sources we checked don't settle how to count these partial months for this test.", result.text())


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
        self.assertNotRegex(summary.lower(), "nothing to file|no tax return|assessment is required|out of 30|30 days")
        self.assertIn("The sources we checked don't settle how to count these partial months for this test.", summary)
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

    def test_canton_then_departure(self):
        for count, expected in ((9, "needs_advisor"), (None, "needs_advisor"), (3, None)):
            self.home = self.tmp / str(count)
            j = self.intake(count, 85000, "I didn't arrive this year", "01.09.2025", wt_moved_from="canton")
            result = j.withholding_route()
            self.assertNotIn("nothing to file", result["text"])
            self.assertEqual(result["route"], expected)
            self.assertIn("from 1 January" if expected else "Please check the number of months", result["text"])
            comparison = j.run_voluntary_assessment(net_salary=72000, withheld_tax=5000, municipality="Zürich")
            self.assertIsNone(comparison["recommendation"])
            for text in (result["text"], j.intake_summary_text(), comparison["text"]):
                self.assertNotRegex(text.lower(), "whole (of the )?year|do not scale it up|out of 30|30 days")
            origin = next(q for q in j.session.questions if q["id"] == "wt_moved_from")
            self.assertIn("Moving between cantons does not shorten your Swiss tax year.", origin["why_it_matters"])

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
            self.assertEqual("The sources we checked don't settle how to count these partial months for this test." in result["text"], expected == "needs_advisor")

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
