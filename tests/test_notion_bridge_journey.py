"""G4: a whole journey with Notion as the live store, run one call at a time through the bridge.

The assistant is a script that answers every request from the fake Notion connector. Every journey call is a turn
(tools/storage/bridge_journey.py): the profile folder goes back to the turn's start before each replay, so no call
changes local state twice. Fictional data only."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_end_to_end import (AHV, ANSWERS, CALCULATED, DOC_SECRET, ENTRIES, IBAN, MAP, TRIAGE, Recorder,  # noqa: E402
                             consent, reviewed_rules_root)
from tools.journey import Journey, JourneyError  # noqa: E402
from tools.mock_online_form import MockLiveForm  # noqa: E402
from tools.storage import ConnectorError  # noqa: E402
from tools.storage.bridge_journey import drive_turn, open_turn, run_turn  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from tools.storage.notion_bridge import BridgeConnector, BridgeError  # noqa: E402


class BridgeJourneyCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="tax-bridge-journey-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.home, self.queue = self.tmp / "profile", self.tmp / "queue"
        self.rules = reviewed_rules_root(self.tmp)
        self.fake = FakeNotion()
        self.answered = 0
        self.options = {"consent": consent("notion", ahv="local_only", iban="local_only", policy="local_only"),
                        "rules_root": self.rules, "run_kind": "synthetic", "notion_options": {"sleep": lambda s: None}}

    def assistant(self, operation):
        """What the assistant does with its Notion tool: perform the request and hand back the answer as JSON."""
        self.answered += 1
        return json.loads(json.dumps(self.fake.execute(operation)))

    def turn(self, method, *args, **kwargs):
        return drive_turn(self.home, 2025, self.queue, method, *args, answerer=self.assistant,
                          open_kwargs=self.options, **kwargs)

    def reader(self):
        """A look at the journey that changes nothing (the live store is the same fake)."""
        return Journey.open(self.home, 2025, connector=self.fake, rules_root=self.rules, run_kind="synthetic",
                            notion_options={"sleep": lambda s: None})


class WholeJourneyThroughTheBridge(BridgeJourneyCase):
    def test_a_whole_journey_runs_call_by_call_with_notion_as_the_live_store(self):
        self.turn("triage", TRIAGE)
        asked = 0
        while (question := self.reader().next_question()) is not None:
            if asked == 5:                                       # a session that ends in the middle of a call
                first = run_turn(self.home, 2025, self.queue, "answer", question["id"], ANSWERS[question["id"]],
                                 open_kwargs=self.options)
                self.assertIs(first["done"], False)               # the call is waiting for Notion
                self.assertEqual(open_turn(self.queue)["method"], "answer")
                with self.assertRaisesRegex(BridgeError, "finish the open call first"):
                    run_turn(self.home, 2025, self.queue, "triage", TRIAGE, open_kwargs=self.options)
            self.turn("answer", question["id"], ANSWERS[question["id"]])
            asked += 1
        self.assertGreater(asked, 40)
        self.assertIsNone(open_turn(self.queue))                 # nothing is left waiting between calls
        r = self.turn("submit_intake")
        self.assertTrue(r.ok and r.awaiting_approval, r.problems)
        self.turn("approve", "01-intake", taxpayer_said_yes=True)
        for doc in self.reader().session.required_documents():
            path = self.tmp / "documents" / (doc["document_id"] + ".pdf")
            path.parent.mkdir(exist_ok=True)
            path.write_text(DOC_SECRET, encoding="utf-8")
            self.turn("set_document", doc["document_id"], "received", kept_locally_at=str(path))
        self.assertTrue(self.turn("submit_documents").ok)
        for key, (chf, source) in ENTRIES.items():
            self.turn("record_figure", key, chf, source)
        self.assertEqual([x.ok for x in self.turn("submit_numbers")], [True, True, True])
        pro = self.turn("run_choice", "professional_expenses", {"net_salary": 95000, "actual_other_costs": 4500}, taxable_income=80000)
        self.assertEqual(pro["recommendation"], "actual")
        self.turn("run_choice", "commute", {"public_transport_cost": 1200}, taxable_income=80000)
        self.turn("choose", "professional_expenses", "actual")
        self.turn("choose", "commute", "public_transport")
        self.assertIsNotNone(self.turn("estimate", 80000, children_federal=1)["total_tax"])
        r = self.turn("submit_choices")
        self.assertTrue(r.ok and r.awaiting_approval, r.problems)
        self.turn("approve", "06-optimization", taxpayer_said_yes=True)
        self.assertTrue(self.turn("submit_schedule").ok)
        r = self.turn("submit_entry_sheet")
        self.assertTrue(r.ok and r.awaiting_approval, r.problems)
        self.turn("approve", "08-filing", taxpayer_said_yes=True)
        j = self.reader()                                        # the browser run is not a Notion call
        mock = MockLiveForm.from_map(MAP, calculated=CALCULATED)
        result = j.filler(Recorder(mock), confirm=lambda _x: True, confirm_pairs=lambda _p: True).run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertFalse(mock.submit_pressed)
        with self.assertRaises(JourneyError):
            self.turn("mark_filed", "2026-03-15", taxpayer_submitted=False)
        self.turn("mark_filed", "2026-03-15", taxpayer_submitted=True)
        self.assertTrue(self.turn("submit_reconciliation").ok)
        res = self.turn("archive_year", lessons=["Ask the bank for the year-end statement in January."],
                        reminders=["Order the salary certificate before 31 January."])
        self.assertTrue(res.ok, res.problems)

        # Notion holds the live state; the journey ended complete
        self.assertEqual(self.reader().card()["status"], "complete")
        year_rows = [r for r in self.fake.rows.values() if str(r["properties"].get("Tax year")) == "2025"]
        self.assertTrue(year_rows)
        self.assertGreater(len(self.fake.rows), 50)
        self.assertGreater(self.answered, 100)                   # every one of these was an assistant tool call
        everything = json.dumps({"pages": self.fake.pages, "databases": self.fake.databases, "rows": self.fake.rows},
                                ensure_ascii=False)
        for secret in (AHV, AHV.replace(".", ""), "0000 0000 0000 1234", DOC_SECRET):
            self.assertNotIn(secret, everything)

    def test_a_failed_notion_request_is_replayed_as_the_same_error_and_the_call_can_be_repeated(self):
        self.turn("triage", TRIAGE)
        failing = {"left": 1}

        def flaky(operation):
            if operation["op"] == "create_row" and failing["left"]:
                failing["left"] -= 1
                raise ConnectorError("Notion is busy")
            return self.assistant(operation)
        value = drive_turn(self.home, 2025, self.queue, "answer", "has_prior_return", True, answerer=flaky,
                           open_kwargs=self.options)
        self.assertIsNone(value)
        self.assertEqual(self.reader().session.answers["has_prior_return"]["value"], True)
        self.assertIsNone(open_turn(self.queue))

    def test_the_queue_folder_must_be_outside_the_profile_and_only_journey_calls_are_run(self):
        with self.assertRaisesRegex(BridgeError, "outside the profile"):
            run_turn(self.home, 2025, self.home / "queue", "card", open_kwargs=self.options)
        with self.assertRaisesRegex(BridgeError, "not a journey call"):
            run_turn(self.home, 2025, self.queue, "_save", open_kwargs=self.options)
        self.assertIsInstance(BridgeConnector(self.queue).status(), dict)


if __name__ == "__main__":
    unittest.main()
