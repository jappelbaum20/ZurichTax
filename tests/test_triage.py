"""Triage sorts fictional households into the four groups. Fictional data only."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.triage import UNSURE, check_answers, load_triage, next_question, seed_answers, triage  # noqa: E402

BASE = {"t_canton": "yes", "t_self_employed": "no", "t_household": "alone", "t_property": "no",
        "t_securities_abroad": "none", "t_home_office_commute": "none", "t_withheld": "no",
        "t_permit": "swiss", "t_arrival_departure": "no"}


def case(**changes):
    return {**BASE, **changes}


HOUSEHOLDS = {
    "Mia, single renter with one salary": (case(), "simple"),
    "Jonas and Eva, couple with a child and a rented flat": (case(t_household="couple_children"), "standard"),
    "Lea, owns a flat and holds a custody account": (case(t_property="yes", t_securities_abroad="securities"), "standard"),
    "Paul, home office and commute, one salary": (case(t_home_office_commute="commute"), "simple"),
    "Nora, salary taxed at source, permit B, income above the amount": (
        case(t_withheld="yes", t_permit="foreign_other", t_gross_over="yes"), "complex"),
    "Ivo and Tina, family, owned home, securities and home office plus commute": (
        case(t_household="couple_children", t_property="yes", t_securities_abroad="securities"), "complex"),
    "Sven, account abroad": (case(t_securities_abroad="abroad"), "complex"),
    "Kai, arrived from abroad in spring": (case(t_arrival_departure="yes"), "complex"),
    "Ana, freelance designer": (case(t_self_employed="yes"), "out_of_scope"),
    "Bruno, lived in canton Bern": (case(t_canton="no"), "out_of_scope"),
}


class TriageTests(unittest.TestCase):
    def test_at_most_ten_questions_with_plain_parts(self):
        definition = load_triage()
        self.assertLessEqual(len(definition["questions"]), 10)
        for q in definition["questions"]:
            with self.subTest(q["id"]):
                self.assertTrue(q["text"] and q["example"] and q["why"])
                self.assertIn("Not sure", q["unsure"]["label"])
                self.assertTrue(q["unsure"]["effect"])
                self.assertGreaterEqual(len(q["choices"]), 2)

    def test_fictional_households_land_in_the_right_group(self):
        seen = set()
        for name, (answers, expected) in HOUSEHOLDS.items():
            with self.subTest(name):
                answers = {**answers}
                if answers.get("t_withheld") == "yes":
                    answers.setdefault("t_gross_over", "no")
                result = triage(answers)
                self.assertEqual(result["result"], expected, result)
                self.assertTrue(result["complete"])
                self.assertTrue(result["reasons"])
                seen.add(result["result"])
        self.assertEqual(seen, {"simple", "standard", "complex", "out_of_scope"})

    def test_out_of_scope_gives_reason_and_what_to_do(self):
        for key, value in (("t_self_employed", "yes"), ("t_canton", "no")):
            result = triage(case(**{key: value}))
            self.assertEqual(result["label"], "Out of scope")
            self.assertTrue(result["reasons"][0] and result["what_to_do"])
        self.assertNotEqual(triage(case(t_canton="no"))["what_to_do"], triage(case(t_self_employed="yes"))["what_to_do"])

    def test_not_sure_never_lowers_the_result(self):
        for qid in [q["id"] for q in load_triage()["questions"] if q["id"] != "t_gross_over"]:
            answers = case(**{qid: UNSURE})
            if qid == "t_withheld":
                answers["t_gross_over"] = "no"
            self.assertNotEqual(triage(answers)["result"], "simple", qid)
        everything = {q["id"]: UNSURE for q in load_triage()["questions"]}
        self.assertEqual(triage(everything)["result"], "complex")

    def test_gross_income_question_only_follows_tax_at_source(self):
        self.assertIsNone(next_question(case()))
        self.assertEqual(next_question(case(t_withheld="yes"))["id"], "t_gross_over")
        self.assertEqual(next_question({})["id"], "t_canton")
        incomplete = triage({"t_canton": "yes"})
        self.assertFalse(incomplete["complete"])

    def test_stops_asking_once_out_of_scope(self):
        self.assertIsNone(next_question({"t_canton": "no"}))

    def test_same_answers_same_result(self):
        answers = case(t_property="yes", t_household="couple")
        self.assertEqual(triage(answers), triage(dict(reversed(list(answers.items())))))

    def test_bad_answers_are_rejected(self):
        with self.assertRaises(ValueError):
            check_answers({"t_canton": "maybe"})
        with self.assertRaises(ValueError):
            check_answers({"nope": "yes"})

    def test_yes_no_answers_seed_the_intake(self):
        seeded = seed_answers(case(t_property="yes", t_withheld="yes", t_self_employed=UNSURE, t_securities_abroad="securities"))
        self.assertEqual(seeded, {"owned_property": True, "quellensteuer": True, "foreign_accounts": False, "cross_border_move": False})


if __name__ == "__main__":
    unittest.main()
