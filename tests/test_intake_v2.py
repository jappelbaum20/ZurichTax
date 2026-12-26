"""Guided intake: question bank v2, master data, withholding-tax intake, stages and progress.
Fictional data only."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.intake_logic import evaluate  # noqa: E402
from tools.pipeline_state import load_pipeline  # noqa: E402
from tools.question_ids import migrate_answers, resolve_id  # noqa: E402
from tools.run_session import RunSession, SessionError, load_stages, resume_card, stage_of  # noqa: E402
from tools.triage import load_triage  # noqa: E402

BANK = json.loads((ROOT / "modules/01-intake/questions.json").read_text(encoding="utf-8"))
QUESTIONS = BANK["questions"]
BY_ID = {q["id"]: q for q in QUESTIONS}
PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")
SCHEMA = json.loads((ROOT / "schemas/vault.schema.json").read_text(encoding="utf-8"))
KINDS = set(SCHEMA["$defs"]["master_data_item"]["properties"]["kind"]["enum"])
RESULTS = {"simple", "standard", "complex"}


class BankV2Tests(unittest.TestCase):
    def test_every_question_is_guided(self):
        section_ids = {s["id"] for s in BANK["sections"]}
        for q in QUESTIONS:
            with self.subTest(q["id"]):
                for key in ("text", "term_de", "example", "why_it_matters"):
                    self.assertTrue(q[key].strip(), key)
                self.assertIn(q["term_de"], q["text"], "the German term stands beside the plain text")
                self.assertNotIn("\n", q["why_it_matters"])
                self.assertIn(q["section"], section_ids)
                self.assertTrue(set(q["applies_to"]) <= RESULTS and q["applies_to"])
                unsure = q["unsure"]
                self.assertEqual((unsure["offered"], unsure["label"], unsure["records_as"]), (True, "Not sure", "pending"))
                self.assertTrue(unsure["effect"].strip())
                if q.get("choices_from"):                     # a closed list taken from the year pack (see tools/choice_lists.py)
                    self.assertEqual(q["answer_type"], "single_choice")
                    self.assertIsNone(q["choices"])
                    self.assertTrue(q["input_hint"] and q["free_text_reason"])
                elif q["answer_type"] in ("boolean", "single_choice"):
                    self.assertGreaterEqual(len(q["choices"]), 2)
                else:
                    self.assertIsNone(q["choices"])
                    self.assertTrue(q["input_hint"] and q["free_text_reason"])
                if q["answer_type"] == "single_choice" and not q.get("choices_from"):
                    self.assertEqual([c["value"] for c in q["choices"]], q["options"])

    def test_sections_are_contiguous_and_ordered(self):
        order = [s["id"] for s in BANK["sections"]]
        seen = [q["section"] for q in QUESTIONS]
        collapsed = [s for i, s in enumerate(seen) if i == 0 or seen[i - 1] != s]
        self.assertEqual(collapsed, order)

    def test_old_ids_are_kept_and_renames_are_mapped(self):
        old_ids = {"household_members", "has_prior_return", "civil_status_dec31", "children", "quellensteuer",
                   "gross_salary", "foreign_accounts", "owned_property", "pillar_3a", "other_changes", "municipality_dec31"}
        self.assertTrue(old_ids <= set(BY_ID))
        for old_id, new_id in BANK["id_aliases"].items():
            self.assertIn(new_id, BY_ID)
            self.assertNotIn(old_id, BY_ID)
        self.assertEqual(resolve_id("children"), "children")
        self.assertEqual(resolve_id("old_name", {"old_name": "children"}), "children")
        moved = migrate_answers({"old_name": {"status": "answered", "value": True}}, {"old_name": "children"})
        self.assertEqual(list(moved), ["children"])
        with self.assertRaises(ValueError):
            migrate_answers({"a": 1, "b": 2}, {"a": "children", "b": "children"})

    def test_master_data_questions_exist_with_category_and_sensitivity(self):
        expected = {"ahv_number": ("person", True), "date_of_birth": ("person", True),
                    "refund_iban": ("bank_account", True), "employer_name": ("employer", False),
                    "health_insurer": ("insurance", False), "pension_fund_name": ("pension", False),
                    "pillar_3a_provider": ("pension", False), "municipality_dec31": ("address", False),
                    "confession": ("person", False), "residence_permit": ("person", False),
                    "nationality": ("person", False)}
        for qid, (category, sensitive) in expected.items():
            with self.subTest(qid):
                md = BY_ID[qid]["master_data"]
                self.assertTrue(md["reusable"])
                self.assertEqual((md["category"], md["sensitive"]), (category, sensitive))
        for q in QUESTIONS:
            if "master_data" in q:
                self.assertIn(q["master_data"]["category"], KINDS, "the category must be a storage kind")
                if q["master_data"].get("identifier_name"):
                    self.assertEqual(set(q["master_data"]["identifier_choices"]), {"store", "masked", "local_only"})
        self.assertEqual({q["id"] for q in QUESTIONS if q.get("master_data", {}).get("sensitive")},
                         {"ahv_number", "date_of_birth", "refund_iban"})

    def test_withholding_intake_collects_facts_only(self):
        for qid in ("residence_permit", "nationality", "quellensteuer", "wt_tariff_code", "wt_gross_income",
                    "wt_spouse_status", "wt_untaxed"):
            self.assertIn(qid, BY_ID)
        for qid in ("wt_tariff_code", "wt_gross_income", "wt_spouse_status", "wt_untaxed", "wt_untaxed_details"):
            self.assertEqual(BY_ID[qid]["skip_if"] is not None, True)
            self.assertEqual(BY_ID[qid]["section"], "withholding")
            text = json.dumps(BY_ID[qid]).lower()
            for word in ("threshold", "120,000", "must file", "obliged", "deadline"):
                self.assertNotIn(word, text)
        no_tax = {"quellensteuer": {"status": "answered", "value": False}}
        self.assertTrue(evaluate(BY_ID["wt_tariff_code"]["skip_if"], no_tax))
        self.assertIsNone(evaluate(BY_ID["wt_tariff_code"]["skip_if"], {"quellensteuer": {"status": "pending"}}))

    def test_permit_and_withholding_documents_are_triggered(self):
        answers = {"residence_permit": {"status": "answered", "value": "permit_b"},
                   "quellensteuer": {"status": "answered", "value": True},
                   "wt_untaxed": {"status": "answered", "value": "income"}}
        fired = set()
        for q in QUESTIONS:
            for t in q["triggers"]:
                if t["target"].startswith("document:") and evaluate(t["when"], answers):
                    fired.add(t["target"][9:])
        self.assertEqual(fired, {"residence-permit", "withholding", "untaxed-income-evidence"})

    def test_simple_cases_get_fewer_questions_than_complex(self):
        counts = {r: sum(r in q["applies_to"] for q in QUESTIONS) for r in RESULTS}
        self.assertLess(counts["simple"], counts["standard"])
        self.assertLessEqual(counts["standard"], counts["complex"])
        self.assertEqual(counts["complex"], len(QUESTIONS))


class StageTests(unittest.TestCase):
    def test_five_stages_cover_all_ten_steps_once(self):
        stages = load_stages()
        self.assertEqual([s["name"] for s in stages],
                         ["About you", "Documents", "Numbers", "Choices", "File and archive"])
        mapped = [m for s in stages for m in s["modules"]]
        self.assertEqual(sorted(mapped), sorted(m["id"] for m in PIPELINE["modules"]))
        self.assertEqual(len(mapped), len(set(mapped)))
        self.assertEqual(stage_of("08-filing", stages)["name"], "File and archive")

    def test_triage_files_match_the_bank(self):
        self.assertTrue((ROOT / "modules/01-intake" / BANK["triage_file"]).is_file())
        self.assertTrue((ROOT / "modules/01-intake" / BANK["stages_file"]).is_file())
        self.assertLessEqual(len(load_triage()["questions"]), 10)


class SessionProgressTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "state"

    def start(self):
        return RunSession.start(PIPELINE, self.state, tax_year=2025, run_kind="synthetic", taxpayer_id="t-1")

    def test_card_shows_stage_and_question_progress(self):
        session = self.start()
        session.begin("01-intake", worker_id="w-1")
        card = resume_card(session)
        total = session.question_progress()[1]
        self.assertEqual((card["stage"], card["stage_number"], card["total_stages"]), ("About you", 1, 5))
        self.assertEqual(card["progress"], f"About you, question 1 of {total}")
        self.assertIn(f"Stage 1 of 5: About you, question 1 of {total}.", card["text"])
        session.answer("household_members", ["Alex (fictional)"])
        self.assertEqual(resume_card(session)["progress"], f"About you, question 2 of {session.question_progress()[1]}")

    def test_pending_cross_border_dates_only_defer_with_an_unknown_withholding_date(self):
        session = self.start()
        session.answer("cross_border_move", True)
        session.answer("cross_border_dates", status="pending")
        session.answer("quellensteuer", True)
        session.answer("wt_arrival_date", status="not applicable")
        self.assertIn("cross_border_dates", {q["id"] for q in session.open_questions()})
        session.answer("wt_departure_date", status="pending")
        self.assertNotIn("cross_border_dates", {q["id"] for q in session.open_questions()})
        session.answer("quellensteuer", False, change=True)
        self.assertIn("cross_border_dates", {q["id"] for q in session.open_questions()})

    def test_triage_sets_the_question_list_and_fills_settled_answers(self):
        session = self.start()
        answers = {"t_canton": "yes", "t_self_employed": "no", "t_household": "alone", "t_property": "no",
                   "t_securities_abroad": "none", "t_home_office_commute": "none", "t_withheld": "no",
                   "t_permit": "swiss", "t_arrival_departure": "no"}
        result = session.set_triage(answers)
        self.assertEqual(result["result"], "simple")
        self.assertEqual(session.answers["quellensteuer"]["value"], False)
        self.assertEqual(session.answers["owned_property"]["origin"], "new")
        asked = {q["id"] for q in session.open_questions()}
        self.assertNotIn("quellensteuer", asked)
        self.assertNotIn("pillar_2_buyin", asked)
        self.assertEqual(self.resume().triage, session.triage)
        full = self.start_other().open_questions()
        self.assertGreater(len(full), len(session.open_questions()))

    def start_other(self):
        other = Path(self.state).parent / "other"
        return RunSession.start(PIPELINE, other, tax_year=2025, run_kind="synthetic", taxpayer_id="t-1")

    def resume(self):
        return RunSession.resume(PIPELINE, self.state)

    def test_out_of_scope_case_gets_a_reason_and_advice_on_the_card(self):
        session = self.start()
        session.set_triage({"t_canton": "yes", "t_self_employed": "yes"})
        self.assertEqual(session.open_questions(), [])
        card = resume_card(session)
        self.assertIn("business accounts", card["missing"][0]["what"])
        self.assertIn("advisor", card["next_action"])

    def test_not_sure_keeps_the_branch_open(self):
        session = self.start()
        session.answer("quellensteuer", status="pending")
        asked = [q["id"] for q in session.open_questions()]
        self.assertIn("wt_tariff_code", asked, "an unknown answer must not skip the follow-up questions")
        session.answer("quellensteuer", False, origin="changed", change=True)
        self.assertNotIn("wt_tariff_code", [q["id"] for q in session.open_questions()])

    def test_choice_answers_are_checked(self):
        session = self.start()
        with self.assertRaises(SessionError):
            session.answer("residence_permit", "permit_x")
        session.answer("residence_permit", "permit_b")


if __name__ == "__main__":
    unittest.main()
