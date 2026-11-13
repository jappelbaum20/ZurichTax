"""Document catalogue v2 and the checklist builder. Fictional data only."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.document_checklist import PARTNER, YOU, build_checklist, default_people  # noqa: E402
from tools.pipeline_state import load_pipeline  # noqa: E402
from tools.run_session import RunSession  # noqa: E402
from tools.storage.memory import MemoryBackend  # noqa: E402

BANK = json.loads((ROOT / "modules/01-intake/questions.json").read_text(encoding="utf-8"))["questions"]
CATALOG = json.loads((ROOT / "modules/02-documents/document-catalog.json").read_text(encoding="utf-8"))
DOCS = CATALOG["documents"]
PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")
FIELDS = ("name_de", "name_en", "issuer", "how_to_get", "usually_arrives", "why_needed", "if_missing")
LEGAL = re.compile(r"deadline|by law|legally|must be (filed|submitted)|no later than", re.I)


def ans(**values):
    return {k: ({"status": "pending"} if v is None else {"status": "answered", "value": v}) for k, v in values.items()}


class CatalogueTests(unittest.TestCase):
    def test_every_entry_is_complete(self):
        for doc in DOCS:
            with self.subTest(doc["id"]):
                for field in FIELDS:
                    self.assertTrue(doc[field].strip(), field)
                self.assertIn(doc["requirement"], {"required", "optional"})
                self.assertIn(doc["scope"], {"person", "household"})
                self.assertIn(doc["topic"], CATALOG["topics"])
                self.assertIsInstance(doc["recurring"], bool)
                self.assertEqual(doc["description"], doc["name_en"])

    def test_availability_is_guidance_not_a_legal_deadline(self):
        for doc in DOCS:
            for field in FIELDS:
                self.assertIsNone(LEGAL.search(doc[field]), (doc["id"], field))
            self.assertRegex(doc["usually_arrives"], r"(?i)usually|typically|often|already|vary|throughout|weeks|a few|when you|spread|straight|within|after you")

    def test_new_documents_for_new_questions_exist(self):
        ids = {d["id"] for d in DOCS}
        self.assertTrue({"withholding", "residence-permit", "untaxed-income-evidence", "spouse-income-evidence",
                         "pension-fund-certificate"} <= ids)
        self.assertEqual(len(DOCS), 44)


class ChecklistTests(unittest.TestCase):
    def build(self, answers, documents=None, **kw):
        return build_checklist(BANK, CATALOG, answers, documents, **kw)

    def test_built_from_answers_and_grouped_by_person_and_topic(self):
        answers = ans(civil_status_dec31="married", employed=True, health_premiums=True, accounts=True,
                      quellensteuer=False, children=False, pillar_3a=False)
        checklist = self.build(answers)
        self.assertEqual(checklist["people"], [YOU, PARTNER])
        groups = [g["group"] for g in checklist["groups"]]
        self.assertEqual(groups, [YOU, PARTNER, "Household"])
        you = checklist["groups"][0]
        self.assertIn("Your work", [t["topic"] for t in you["topics"]])
        salary_rows = [i for i in checklist["items"] if i["document_id"] == "salary"]
        self.assertEqual({i["person"] for i in salary_rows}, {YOU, PARTNER})
        household = next(g for g in checklist["groups"] if g["group"] == "Household")
        self.assertIn("accounts", {i["document_id"] for t in household["topics"] for i in t["items"]})
        self.assertNotIn("children", {i["document_id"] for i in checklist["items"]})
        for item in checklist["items"]:
            self.assertEqual(item["status"], "pending")
            self.assertEqual(item["status_label"], "Still missing")

    def test_single_person_and_saved_statuses(self):
        answers = ans(civil_status_dec31="single", employed=True)
        documents = {"salary:You": {"document_id": "salary", "person": YOU, "status": "received", "owner": None, "reason": None},
                     "civil-status": {"document_id": "civil-status", "person": None, "status": "not applicable",
                                      "owner": None, "reason": "no change"}}
        checklist = self.build(answers, documents)
        self.assertEqual(checklist["people"], [YOU])
        status = {i["document_id"]: i["status_label"] for i in checklist["items"]}
        self.assertEqual(status["salary"], "Received")
        self.assertEqual(checklist["counts"]["received"], 1)
        self.assertEqual(checklist["counts"]["not needed"], 1)
        self.assertIn("2 of 2 done", checklist["text"])

    def test_not_sure_lists_documents_to_check(self):
        checklist = self.build(ans(employed=True, quellensteuer=None))
        row = next(i for i in checklist["items"] if i["document_id"] == "withholding")
        self.assertEqual(row["status_label"], "To check")
        self.assertIn("not sure", row["why_listed"])
        self.assertEqual(checklist["counts"]["to check"], 1)

    def test_withholding_answers_add_the_new_documents(self):
        answers = ans(civil_status_dec31="married", employed=True, quellensteuer=True, residence_permit="permit_b",
                      wt_spouse_status="spouse_withheld", wt_untaxed="both")
        ids = {i["document_id"] for i in self.build(answers)["items"]}
        self.assertTrue({"withholding", "residence-permit", "untaxed-income-evidence", "spouse-income-evidence"} <= ids)

    def test_recurring_documents_are_prelisted_from_last_year(self):
        previous = [{"document_id": "salary", "status": "received"}, {"document_id": "pillar-3a", "status": "received"},
                    {"document_id": "civil-status", "status": "received"},  # not recurring: not pre-listed
                    {"document_id": "debt", "status": "pending"}]  # never received: not pre-listed
        checklist = self.build({}, previous=previous)
        listed = {i["document_id"]: i for i in checklist["items"]}
        self.assertEqual(set(listed), {"salary", "pillar-3a"})
        self.assertTrue(all(i["from_last_year"] for i in listed.values()))
        self.assertEqual(listed["salary"]["why_listed"], "You had this last year.")
        self.assertIn("(from last year)", checklist["text"])

    def test_default_people(self):
        self.assertEqual(default_people(ans(civil_status_dec31="single")), [YOU])
        self.assertEqual(default_people(ans(civil_status_dec31="single", wt_spouse_status="spouse_abroad")), [YOU, PARTNER])

    def test_session_checklist_uses_storage_for_last_year(self):
        vault = MemoryBackend()
        vault.create_vault("Fictional")
        vault.upsert("documents", {"id": "2024:salary:You", "tax_year": 2024, "document_id": "salary", "person": "You",
                                   "status": "received", "owner": None, "reason": None})
        with tempfile.TemporaryDirectory() as tmp:
            session = RunSession.start(PIPELINE, Path(tmp) / "s", tax_year=2025, run_kind="synthetic",
                                       taxpayer_id="t-1", storage=vault)
            checklist = session.checklist()
            self.assertEqual([i["document_id"] for i in checklist["items"]], ["salary"])
            session.answer("employed", True)
            session.set_document("salary", "received", person="You")
            checklist = session.checklist()
            self.assertEqual(checklist["counts"], {"total": 1, "received": 1, "not needed": 0, "missing": 0, "to check": 0})

    def test_fictional_profile_gives_the_expected_documents(self):
        profile = json.loads((ROOT / "examples/fictional-2025/profile.json").read_text(encoding="utf-8"))
        checklist = self.build(profile["answers"])
        self.assertEqual({i["document_id"] for i in checklist["items"]}, set(profile["triggered_documents"]))


if __name__ == "__main__":
    unittest.main()
