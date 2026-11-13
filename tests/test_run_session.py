"""Stop and resume: saved state, five interrupt points, no repeated questions,
damaged state files, and the "where you left off" card. Fictional data only."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.pipeline_state import PipelineError, load_pipeline  # noqa: E402
from tools.run_session import (PREV_NAME, STATE_NAME, RunSession, SessionError,  # noqa: E402
                               resume_card, where_you_left_off)
from tools.storage import MemoryBackend  # noqa: E402

PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")
JARGON = re.compile(r"module|ledger|predicate|\[PENDING\]|handoff|PENDING", re.I)
TAXPAYER = "taxpayer-1"


def passing():
    return {"01-plan": {"verdict": "pass", "evidence": "checked"},
            "01-safety": {"verdict": "pass", "evidence": "checked"}}


def failing():
    return {"01-plan": {"verdict": "fail", "evidence": "gap"},
            "01-safety": {"verdict": "pass", "evidence": "checked"}}


def script(files):
    """Every step is a function of the session, so it can run before or after a reload."""
    art = {"summary.txt": files}
    mid = "01-intake"
    review = lambda checks: (lambda s: s.review(mid, reviewer_id="rev-1", reviewer_role="reviewer", checks=checks))
    return [
        lambda s: s.answer("household_members", ["Alex (fictional)"]),
        lambda s: s.answer("has_prior_return", True),
        lambda s: s.answer("children", False),
        lambda s: s.set_document("prior-return", "received"),
        lambda s: s.begin(mid, worker_id="worker-1"),
        lambda s: s.submit_for_review(mid, artifacts=art),
        review(failing()),
        lambda s: s.resume_module(mid, worker_id="worker-1"),
        lambda s: s.submit_for_review(mid, artifacts=art),
        review(failing()),
        lambda s: s.resolve_escalation(mid, actor_id=TAXPAYER, actor_role="taxpayer", explicit=True,
                                       resolution="continue"),
        lambda s: s.resume_module(mid, worker_id="worker-1"),
        lambda s: s.submit_for_review(mid, artifacts=art),
        review(passing()),
        lambda s: s.approve(mid, s.approval_for(mid)),
        lambda s: s.close(mid),
        lambda s: s.begin("02-documents", worker_id="worker-1"),
        lambda s: s.reopen(mid),
    ]


def normal(snapshot):
    """Run ids are random; make two runs comparable."""
    text = json.dumps(snapshot, sort_keys=True)
    return json.loads(text.replace(snapshot["run"]["run_id"], "RUN"))


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.file = self.dir / "summary.txt"
        self.file.write_text("fictional summary", encoding="utf-8")
        self.state = self.dir / "state"

    def start(self, **kw):
        return RunSession.start(PIPELINE, self.state, tax_year=2025, run_kind="synthetic",
                                taxpayer_id=TAXPAYER, **kw)

    def resume(self, **kw):
        return RunSession.resume(PIPELINE, self.state, **kw)


class ResumeTests(Base):
    def test_reload_after_every_step_gives_identical_state(self):
        session = self.start()
        for step in script(self.file):
            step(session)
            before = session.snapshot()
            reloaded = self.resume()
            self.assertEqual(reloaded.snapshot(), before)
            self.assertFalse(reloaded.recovered_from_previous)
            self.assertEqual(reloaded.run.events(), session.run.events())
            for module_id in ("01-intake", "02-documents"):
                self.assertEqual(reloaded.run.status(module_id), session.run.status(module_id))

    def test_interrupting_at_five_points_matches_an_uninterrupted_run(self):
        steps = script(self.file)
        full = self.start()
        for step in steps:
            step(full)
        expected = normal(full.snapshot())
        self.assertEqual(expected["run"]["modules"]["01-intake"]["total_failed_rounds"], 2)
        for cut in (2, 4, 7, 11, 15):
            with self.subTest(cut=cut):
                self.state = self.dir / f"state-{cut}"
                session = self.start()
                for step in steps[:cut]:
                    step(session)
                del session  # the session ends here
                session = self.resume()
                for step in steps[cut:]:
                    step(session)
                self.assertEqual(normal(session.snapshot()), expected)

    def test_artifact_hashes_and_failed_rounds_survive(self):
        session = self.start()
        for step in script(self.file)[:10]:
            step(session)
        record = self.resume().run.status("01-intake")
        self.assertTrue(record["artifact_hash"].startswith("sha256:"))
        self.assertEqual(record["total_failed_rounds"], 2)
        self.assertTrue(record["escalation_required"])

    def test_changed_artifact_is_still_detected_after_reload(self):
        session = self.start()
        for step in script(self.file)[:6]:
            step(session)
        self.file.write_text("edited after submission", encoding="utf-8")
        reloaded = self.resume()
        with self.assertRaises(PipelineError):
            reloaded.status("01-intake")  # notices the edit, reopens, and saves that
        self.assertEqual(self.resume().run.status("01-intake")["state"], "in progress")

    def test_refused_action_is_still_saved_and_raises(self):
        session = self.start()
        with self.assertRaises(PipelineError):
            session.begin("02-documents", worker_id="worker-1")
        self.assertEqual(self.resume().snapshot(), session.snapshot())

    def test_no_answered_question_is_offered_again(self):
        session = self.start()
        seen = []
        while (question := session.next_question()) is not None and len(seen) < 60:
            seen.append(question["id"])
            session.answer(question["id"], {"boolean": False, "text": "x", "integer": 1}.get(
                question["answer_type"], ["x"]) if question["answer_type"] != "single_choice"
                else question["options"][0])
            session = self.resume()  # stop and resume after every answer
            for answered in seen:
                self.assertNotIn(answered, [q["id"] for q in session.open_questions()])
        self.assertEqual(len(seen), len(set(seen)))
        self.assertGreater(len(seen), 5)
        with self.assertRaises(SessionError):
            session.answer(seen[0], True)
        session.answer(seen[0], True, change=True, origin="changed")
        self.assertEqual(self.resume().answers[seen[0]]["origin"], "changed")

    def test_pending_question_is_offered_after_fresh_ones(self):
        session = self.start()
        first = session.next_question()["id"]
        session.answer(first, status="pending")
        self.assertNotEqual(session.next_question()["id"], first)
        self.assertEqual(session.open_questions()[-1]["id"], first)

    def test_answer_type_is_checked(self):
        session = self.start()
        question = next(q for q in session.questions if q["answer_type"] == "boolean")
        with self.assertRaises(SessionError):
            session.answer(question["id"], "yes")
        self.assertNotIn(question["id"], session.answers)


class DamageTests(Base):
    def prepare(self):
        session = self.start()
        steps = script(self.file)
        for step in steps[:3]:
            step(session)
        good = session.snapshot()
        steps[3](session)  # one more save, so the previous good copy exists
        return session, good

    def test_truncated_state_file_keeps_previous_good_state(self):
        session, good = self.prepare()
        current = self.state / STATE_NAME
        text = current.read_text(encoding="utf-8")
        current.write_text(text[: len(text) // 2], encoding="utf-8")  # half-written
        reloaded = self.resume()
        self.assertTrue(reloaded.recovered_from_previous)
        self.assertEqual(reloaded.snapshot(), good)
        reloaded.answer("children", False, change=True)  # saving afterwards must not lose it
        self.assertTrue(self.resume().answers["children"]["status"] == "answered")

    def test_altered_content_is_detected_by_checksum(self):
        session, good = self.prepare()
        current = self.state / STATE_NAME
        current.write_text(current.read_text(encoding="utf-8").replace('"children"', '"childrex"'), encoding="utf-8")
        reloaded = self.resume()
        self.assertTrue(reloaded.recovered_from_previous)
        self.assertEqual(reloaded.snapshot(), good)

    def test_damaged_file_is_not_copied_over_the_good_one(self):
        session, good = self.prepare()
        (self.state / STATE_NAME).write_text("{not json", encoding="utf-8")
        session.answer("has_carry_forward", False)  # a save while the newest file is damaged
        prev = json.loads((self.state / PREV_NAME).read_text(encoding="utf-8"))["payload"]
        self.assertEqual(prev, good)
        self.assertEqual(self.resume().answers["has_carry_forward"]["value"], False)

    def test_both_files_damaged_or_missing_fail_clearly(self):
        session, _ = self.prepare()
        (self.state / STATE_NAME).write_text("x", encoding="utf-8")
        (self.state / PREV_NAME).write_text("y", encoding="utf-8")
        with self.assertRaisesRegex(SessionError, "damaged"):
            self.resume()
        self.state = self.dir / "elsewhere"
        with self.assertRaisesRegex(SessionError, "no saved state"):
            self.resume()

    def test_no_temp_files_are_left_behind(self):
        self.prepare()
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), sorted([PREV_NAME, STATE_NAME]))


class MirrorTests(Base):
    def test_vault_mirrors_year_row_answers_and_documents(self):
        vault = MemoryBackend()
        vault.create_vault("Fictional")
        session = self.start(storage=vault)
        row = vault.get("tax_years", "2025")
        self.assertEqual((row["status"], row["current_step"], row["total_steps"]), ("not started", 1, 10))
        for step in script(self.file)[:6]:
            step(session)
        row = vault.get("tax_years", "2025")
        self.assertEqual(row["status"], "waiting for you")  # a document is still missing from the taxpayer
        self.assertEqual(row["next_action"], resume_card(session)["next_action"])
        self.assertEqual(vault.get("answers", "2025:children")["value"], False)
        self.assertEqual(vault.get("documents", "2025:prior-return")["status"], "received")
        for step in script(self.file)[6:16]:
            step(session)
        self.assertEqual(vault.get("tax_years", "2025")["current_step"], 2)
        self.assertEqual(self.resume(storage=vault).snapshot(), session.snapshot())


class CardTests(Base):
    def test_card_structure_and_plain_language_at_every_step(self):
        session = self.start()
        cards = [resume_card(session)]
        for step in script(self.file):
            step(session)
            cards.append(resume_card(session))
        for card in cards:
            self.assertEqual(set(card), {"tax_year", "step", "total_steps", "step_name", "status",
                                         "done", "missing", "next_action", "text",
                                         "stage", "stage_number", "total_stages", "progress",
                                         "changes_not_in_notion", "pack_note"})
            self.assertEqual((card["tax_year"], card["total_steps"]), (2025, 10))
            self.assertIsInstance(card["next_action"], str)
            self.assertIn(f"step {card['step']} of 10", card["text"])
            self.assertIsNone(JARGON.search(card["text"]), card["text"])
            for item in card["missing"]:
                self.assertEqual(set(item), {"what", "who"})
        self.assertEqual(where_you_left_off(session), cards[-1]["text"])

    def test_first_card_asks_the_first_question(self):
        session = self.start()
        session.begin("01-intake", worker_id="worker-1")
        card = resume_card(session)
        self.assertEqual((card["step"], card["status"]), (1, "waiting for you"))
        self.assertIn(session.next_question()["text"], card["next_action"])
        self.assertEqual(card["missing"][0]["who"], "you")

    def test_card_after_resume_equals_card_before(self):
        session = self.start()
        for step in script(self.file)[:14]:
            step(session)
        card = resume_card(session)
        self.assertIn({"what": "Your approval of this step", "who": "you"}, card["missing"])
        self.assertIn("approve", card["next_action"])
        self.assertEqual(resume_card(self.resume()), card)

    def test_done_and_next_step_after_closing(self):
        session = self.start()
        for step in script(self.file)[:17]:
            step(session)
        card = resume_card(session)
        self.assertEqual(card["step"], 2)
        self.assertIn("Your details and answers", card["done"])
        self.assertIn("3 questions answered", card["done"])

    def test_pending_document_names_who_must_supply_it(self):
        session = self.start()
        session.answer("household_members", ["Alex (fictional)"])
        session.set_document("civil-status", "pending", owner="Alex (fictional)", reason="not received yet")
        card = resume_card(session)
        whos = {m["who"] for m in card["missing"]}
        self.assertIn("Alex (fictional)", whos)
        with self.assertRaises(SessionError):
            session.set_document("civil-status", "pending")

    def test_mid_intake_the_next_action_is_the_next_question_not_a_document(self):
        session = self.start()
        session.answer("household_members", ["Alex (fictional)"])
        session.set_document("civil-status", "pending", owner="you", reason="not received yet")
        card = resume_card(session)
        self.assertIsNotNone(session.next_question())
        self.assertTrue(card["next_action"].startswith("Please answer:"), card["next_action"])
        self.assertIn(session.next_question()["text"], card["next_action"])
        session.begin("01-intake", worker_id="worker-1")             # started: still the question, not the document
        card = resume_card(session)
        self.assertTrue(card["next_action"].startswith("Please answer:"), card["next_action"])
        self.assertTrue(any("question" in m["what"] or "answer" in m["what"] for m in card["missing"]))


if __name__ == "__main__":
    unittest.main()
