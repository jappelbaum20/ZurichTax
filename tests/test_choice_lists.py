"""G7: closed lists are choices, not free text (tools/choice_lists.py). Fictional data only."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import choice_lists  # noqa: E402
from tools.pipeline_state import load_pipeline  # noqa: E402
from tools.run_session import RunSession, SessionError  # noqa: E402

PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")


class ChoiceListTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)

    def session(self, year=2025, rules_root=None):
        return RunSession.start(PIPELINE, self.tmp / f"state-{year}", tax_year=year, run_kind="synthetic",
                                taxpayer_id="t", rules_root=rules_root)

    def question(self, session, qid):
        return next(q for q in session.questions if q["id"] == qid)

    def test_the_canton_is_a_list_of_the_26_cantons(self):
        q = self.question(self.session(), "resident_canton")
        self.assertEqual(q["answer_type"], "single_choice")
        self.assertEqual(len(q["options"]), 26)
        self.assertIn("ZH", q["options"])

    def test_the_municipality_is_the_pinned_list_of_the_year(self):
        q = self.question(self.session(), "municipality_dec31")
        self.assertEqual(q["answer_type"], "single_choice")
        self.assertEqual(len(q["options"]), 160)
        self.assertIn("Zürich", q["options"])
        self.assertEqual(q["options"], choice_lists.municipalities(2025))

    def test_other_spellings_are_taken_as_the_listed_value(self):
        s = self.session()
        s.answer("municipality_dec31", "Zuerich")
        s.answer("resident_canton", "zürich")
        self.assertEqual(s.answers["municipality_dec31"]["value"], "Zürich")
        self.assertEqual(s.answers["resident_canton"]["value"], "ZH")
        t = self.session()
        t.answer("resident_canton", "Zurich")                  # English name of the canton
        self.assertEqual(t.answers["resident_canton"]["value"], "ZH")

    def test_a_value_that_is_not_listed_is_refused_in_plain_words(self):
        s = self.session()
        for qid, bad in (("municipality_dec31", "Atlantis"), ("resident_canton", "Mars")):
            with self.subTest(question=qid), self.assertRaisesRegex(SessionError, "pick one of the answers offered"):
                s.answer(qid, bad)

    def test_a_year_without_a_list_falls_back_to_a_text_question(self):
        rules = self.tmp / "rules"
        shutil.copytree(ROOT / "rules" / "2025", rules / "2025")
        manifest = json.loads((rules / "2025" / "pack.json").read_text(encoding="utf-8"))
        # a 2026 pack with the same files but no municipal table for 2026
        shutil.copytree(rules / "2025", rules / "2026")
        s = self.session(2026, rules)
        q = self.question(s, "municipality_dec31")
        self.assertEqual(q["answer_type"], "text")
        s.answer("municipality_dec31", "Beispieldorf (fictional)")
        self.assertEqual(s.answers["municipality_dec31"]["value"], "Beispieldorf (fictional)")
        self.assertEqual(choice_lists.municipalities(2030), [])
        self.assertTrue(manifest)

    def test_every_remaining_free_text_question_has_no_closed_list_behind_it(self):
        """Nationality and the withholding tariff code stay text: no pinned closed list exists for them."""
        s = self.session()
        free = {q["id"] for q in s.questions if q["answer_type"] == "text"}
        self.assertIn("nationality", free)
        self.assertIn("wt_tariff_code", free)
        for qid in ("resident_canton", "municipality_dec31"):
            self.assertNotIn(qid, free)


if __name__ == "__main__":
    unittest.main()
