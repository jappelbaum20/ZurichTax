"""G4: the real path to Notion. The backend emits connector-neutral requests; an assistant performs them with its own
Notion tools and feeds the answers back. Here the assistant is a script that answers from the fake connector, so the
same round-trip and setup tests run through the request queue."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_notion_backend as tnb  # noqa: E402
from test_storage import fill  # noqa: E402
from vault_helpers import consent  # noqa: E402
from tools.storage import ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend, StoragePolicy  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from tools.storage.notion_bridge import (REQUIRED, TOOL_HINTS, BridgeConnector, BridgeError, BridgeWaiting,  # noqa: E402
                                         drive, run)


class AssistantFake(FakeNotion):
    """Every operation goes through the file queue as a JSON request and is answered by a scripted assistant."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._queue = tempfile.TemporaryDirectory()
        self.bridge = BridgeConnector(self._queue.name)

    def execute(self, operation):
        try:
            return self.bridge.execute(operation)
        except BridgeWaiting as waiting:
            request = json.loads(json.dumps(waiting.request))        # what the assistant reads
            try:
                self.bridge.answer(request["id"], json.loads(json.dumps(FakeNotion.execute(self, request["op"]))))
            except ConnectorError as exc:
                self.bridge.answer(request["id"], error=str(exc))
            return self.bridge.execute(operation)


class ThroughTheBridge:
    def setUp(self):
        patch = mock.patch.object(tnb, "FakeNotion", AssistantFake)
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()

    def test_the_bridge_really_carried_the_requests(self):
        fake, vault = tnb.new_vault()
        self.assertGreater(len(fake.bridge.log()), 20)
        self.assertEqual(fake.bridge.status()["pending"], 0)


class SetupThroughBridge(ThroughTheBridge, tnb.SetupTests):
    pass


class RoundTripThroughBridge(ThroughTheBridge, tnb.RoundTripTests):
    pass


class ReplayTests(unittest.TestCase):
    """The program is stopped at every request and started again, as happens when a session is interrupted."""

    def program(self, folder):
        def build(connector):
            policy = StoragePolicy(consent(iban="masked"), LocalOnlyStore(Path(folder) / "local"))
            vault = NotionBackend(connector, policy, sleep=lambda s: None)
            vault.create_vault("Fictional vault")
            fill(vault)
            return vault.export()
        return build

    def test_a_task_survives_an_interruption_at_every_request(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeNotion()
            queue = Path(temp) / "queue"
            seen = []

            def assistant(operation):
                seen.append(operation["op"])
                return fake.execute(operation)
            exported = drive(self.program(temp), queue, assistant)
            local = LocalBackend(Path(temp) / "l")
            fill(local)
            self.assertEqual(exported, local.export())
            self.assertGreater(len(seen), 30)
            self.assertEqual(len(seen), len(fake.calls))                 # each request was carried out exactly once
            self.assertEqual(BridgeConnector(queue).status()["pending"], 0)

    def test_a_closed_session_resumes_from_the_file(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeNotion()
            queue = Path(temp) / "queue"
            program = self.program(temp)
            for _ in range(7):                                           # seven answers, then "the session ends"
                outcome = run(program, queue)
                request = outcome["waiting_for"]
                BridgeConnector(queue).answer(request["id"], fake.execute(request["op"]))
            exported = drive(program, queue, fake.execute)               # a new session continues
            self.assertIn("answers", exported["collections"])
            self.assertEqual(len(fake.calls), len(BridgeConnector(queue).log()))

    def test_a_failed_request_is_replayed_as_the_same_error(self):
        with tempfile.TemporaryDirectory() as temp:
            queue = Path(temp) / "q"
            connector = BridgeConnector(queue)
            with self.assertRaises(BridgeWaiting) as waiting:
                connector.execute({"op": "read_page", "page_id": "nope"})
            connector.answer(waiting.exception.request["id"], error="no such page nope")
            with self.assertRaises(ConnectorError):
                BridgeConnector(queue).execute({"op": "read_page", "page_id": "nope"})

    def test_a_changed_program_is_noticed(self):
        with tempfile.TemporaryDirectory() as temp:
            connector = BridgeConnector(temp)
            with self.assertRaises(BridgeWaiting):
                connector.execute({"op": "find_vault", "title": "A"})
            with self.assertRaises(BridgeError):
                BridgeConnector(temp).execute({"op": "find_vault", "title": "B"})

    def test_malformed_answers_are_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            connector = BridgeConnector(temp)
            with self.assertRaises(BridgeWaiting):
                connector.execute({"op": "create_page", "title": "x"})
            with self.assertRaises(BridgeError):
                connector.answer(0, {"id": "wrong shape"})
            with self.assertRaises(BridgeError):
                connector.answer(5, {"page_id": "p"})
            connector.answer(0, {"page_id": "p"})
            with self.assertRaises(BridgeError):
                connector.answer(0, {"page_id": "again"})


def forget(folder):
    """Start of every run of a task: the small file that remembers the vault ids is not there yet."""
    (Path(folder) / "notion-vault.json").unlink(missing_ok=True)


class SetupTasksThroughTheBridge(unittest.TestCase):
    """The two tasks a taxpayer needs Notion for: creating the vault, and moving a local vault to Notion."""

    def test_vault_creation_with_its_connection_test(self):
        from tools import setup_flow as sf
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeNotion()
            drive(lambda connector: sf.create_vault(consent("notion"), Path(temp) / "p", connector, sleep=lambda s: None)
                  and None, Path(temp) / "queue", fake.execute, before=lambda: forget(Path(temp) / "p"))
            self.assertEqual(len(fake.databases), 7)
            self.assertEqual([p["title"] for p in fake.pages.values() if p["parent_id"] is None and not p["archived"]],
                             ["Zurich Tax"])
            self.assertTrue(all(p["archived"] for p in fake.pages.values() if "connection test" in p["title"]))

    def test_moving_a_local_vault_to_notion(self):
        from tools import setup_flow as sf
        with tempfile.TemporaryDirectory() as temp:
            local = sf.create_vault(consent("local"), Path(temp) / "p")
            fill(local)
            fake = FakeNotion()
            queue = Path(temp) / "queue"

            def move(connector):
                return sf.migrate_to_notion(local, consent("notion", iban="masked"), Path(temp) / "p", connector, sleep=lambda s: None).export()
            exported = drive(move, queue, fake.execute, before=lambda: forget(Path(temp) / "p"))
            self.assertEqual(exported, local.export())
            BridgeConnector(queue).reset()
            self.assertEqual(BridgeConnector(queue).status()["requests"], 0)


class CommandLineTests(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "tools" / "storage" / "notion_bridge.py"), *args],
                              capture_output=True, text=True)

    def test_next_result_status_and_reset(self):
        page = {"op": "create_page", "title": "Zurich Tax", "body": "b"}
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(json.loads(self.cli("next", "--dir", temp).stdout), {"pending": False})
            with self.assertRaises(BridgeWaiting):
                BridgeConnector(temp).execute(page)
            request = json.loads(self.cli("next", "--dir", temp).stdout)
            self.assertEqual((request["id"], request["op"]["op"]), (0, "create_page"))
            self.assertEqual(request["how"]["claude_tools"], ["notion-create-pages"])
            self.assertEqual(json.loads(self.cli("status", "--dir", temp).stdout)["pending"], 1)
            bad = self.cli("result", "--dir", temp, "--id", "0", "--json", "{}")
            self.assertEqual(bad.returncode, 1)
            self.assertIn("page_id", bad.stderr)
            good = self.cli("result", "--dir", temp, "--id", "0", "--json", json.dumps({"page_id": "p-1"}))
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(json.loads(self.cli("status", "--dir", temp).stdout)["done"], 1)
            self.assertEqual(BridgeConnector(temp).execute(page), {"page_id": "p-1"})
            self.assertEqual(self.cli("reset", "--dir", temp).returncode, 0)
            self.assertEqual(json.loads(self.cli("status", "--dir", temp).stdout)["requests"], 0)


class RealConnectorShapeTests(unittest.TestCase):
    """What the first run against a real Notion connector showed (fictional data): flat rows with Markdown-escaped
    text, two ids per database, a trash step that may be refused."""
    B = chr(92)

    def flat(self):
        b = self.B
        return {"results": [{
            "Record ID": f"2025:has{b}_children", "Name": f"has{b}_children (2025)", "Tax year": 2025,
            "Identifier value": f"{b}*{b}*{b}*{b}* {b}*234 5", "Current version": "__YES__", "Ended": "__NO__",
            "Empty values (technical)": f'{b}{{"absent": {b}["master{b}_item{b}_id"{b}]{b}}}', "Details": "",
            "date:Valid from:start": "2025-01-01", "date:Valid from:end": None, "date:Valid from:is_datetime": 0,
            "Path": f"C:{b}temp", "createdTime": "2026-01-01T00:00:00Z",
            "url": "https://app.notion.com/p/Some-title-41810b7628a281b5a05ed5fbf0a8bc85?pvs=204"}], "has_more": False}

    def test_flat_rows_become_the_answer_the_backend_reads(self):
        from tools.storage.notion_bridge import rows_from_connector
        answer = rows_from_connector(self.flat())
        row = answer["rows"][0]
        self.assertEqual(row["row_id"], "41810b76-28a2-81b5-a05e-d5fbf0a8bc85")
        props = row["properties"]
        self.assertEqual(props["Record ID"], "2025:has_children")
        self.assertEqual(props["Identifier value"], "**** *234 5")
        self.assertEqual(json.loads(props["Empty values (technical)"]), {"absent": ["master_item_id"]})
        self.assertIs(props["Current version"], True)
        self.assertIs(props["Ended"], False)
        self.assertEqual(props["Valid from"], "2025-01-01")
        self.assertEqual(props["Path"], f"C:{self.B}temp")          # a backslash before a letter is kept
        self.assertNotIn("url", props)
        self.assertNotIn("createdTime", props)
        self.assertFalse(any(name.startswith("date:") for name in props))
        self.assertIsNone(answer["next_cursor"])
        more = rows_from_connector({"results": [], "has_more": True, "next_cursor": "c2"})
        self.assertEqual(more, {"rows": [], "next_cursor": "c2"})

    def test_malformed_tool_output_is_refused(self):
        from tools.storage.notion_bridge import rows_from_connector
        for bad in ([], {"rows": []}, {"results": [{"Name": "x"}]}, {"results": [{"url": "https://app.notion.com/p/short"}]}):
            with self.assertRaises(BridgeError):
                rows_from_connector(bad)

    def test_the_command_line_takes_the_tool_output_as_it_is(self):
        query = {"op": "query_rows", "database_id": "d-1"}
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(BridgeWaiting):
                BridgeConnector(temp).execute(query)
            source = Path(temp) / "rows.json"
            source.write_text(json.dumps(self.flat()), encoding="utf-8")
            done = subprocess.run([sys.executable, str(ROOT / "tools" / "storage" / "notion_bridge.py"), "result", "--dir", temp,
                                   "--id", "0", "--connector-rows", str(source)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            rows = BridgeConnector(temp).execute(query)["rows"]
            self.assertEqual(rows[0]["properties"]["Record ID"], "2025:has_children")

    def test_a_second_database_id_travels_with_later_requests(self):
        create = {"op": "create_database", "parent_id": "p", "title": "Answers", "title_column": "Name", "properties": {}}
        view = {"op": "create_view", "database_id": "source-1", "name": "This year", "filter": [], "sort": [], "columns": []}
        other = {"op": "create_view", "database_id": "source-2", "name": "This year", "filter": [], "sort": [], "columns": []}
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(BridgeWaiting):
                BridgeConnector(temp).execute(create)
            BridgeConnector(temp).answer(0, {"database_id": "source-1", "database_page_id": "page-1"})
            bridge = BridgeConnector(temp)
            bridge.execute(create)
            with self.assertRaises(BridgeWaiting) as waiting:
                bridge.execute(view)
            self.assertEqual(waiting.exception.request["context"], {"database_page_id": "page-1"})
            BridgeConnector(temp).answer(1, {"view_id": "v-1"})
            bridge = BridgeConnector(temp)
            bridge.execute(create)
            bridge.execute(view)
            with self.assertRaises(BridgeWaiting) as waiting:
                bridge.execute(other)
            self.assertNotIn("context", waiting.exception.request)       # nothing was reported for that database

    def test_the_log_is_read_once_per_run(self):
        page = {"op": "create_page", "title": "t", "body": "b"}
        with tempfile.TemporaryDirectory() as temp:
            for index in range(3):
                with self.assertRaises(BridgeWaiting):
                    replay = BridgeConnector(temp)
                    for done in range(index):
                        replay.execute({**page, "title": f"t{done}"})
                    replay.execute({**page, "title": f"t{index}"})
                BridgeConnector(temp).answer(index, {"page_id": f"p{index}"})
            bridge = BridgeConnector(temp)
            with mock.patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as read:
                self.assertEqual([bridge.execute({**page, "title": f"t{i}"})["page_id"] for i in range(3)], ["p0", "p1", "p2"])
            self.assertEqual(read.call_count, 1)

    def test_saving_a_record_looks_its_row_up_once(self):
        fake = FakeNotion()
        seen = []
        original = fake.execute
        fake.execute = lambda operation: (seen.append(operation), original(operation))[1]
        with tempfile.TemporaryDirectory() as temp:
            vault = NotionBackend(fake, StoragePolicy(consent("notion"), LocalOnlyStore(temp)))
            vault.create_vault("Fictional vault")
            seen.clear()
            vault.upsert("master_data", {"id": "emp@v1", "item_id": "emp", "version": 1, "kind": "employer",
                                         "label": "Acme AG (fictional)", "identifier_name": None, "identifier_value": None,
                                         "valid_from_year": 2025, "ended_year": None, "last_confirmed_year": None,
                                         "supersedes": None})
            lookups = [op for op in seen if op["op"] == "query_rows" and op.get("filter", {}).get("equals") == "emp@v1"]
            self.assertEqual(len(lookups), 1)
            self.assertEqual(vault.get("master_data", "emp@v1")["label"], "Acme AG (fictional)")   # read after the write

    def test_the_adapters_say_what_the_real_run_showed(self):
        for adapter in ("claude", "chatgpt", "generic"):
            text = (ROOT / "adapters" / adapter / "NOTION-BRIDGE.md").read_text(encoding="utf-8")
            for needle in ("--connector-rows", "database_page_id", "exactly", "confirm"):
                self.assertIn(needle, text, f"{adapter}: {needle}")


class MappingDocumentationTests(unittest.TestCase):
    def test_every_operation_has_a_tool_mapping_in_the_code_and_in_every_adapter(self):
        operations = {name[4:] for name in dir(FakeNotion) if name.startswith("_op_")}
        self.assertEqual(operations, set(TOOL_HINTS))
        self.assertTrue(set(REQUIRED) <= operations)
        claude = (ROOT / "adapters" / "claude" / "NOTION-BRIDGE.md").read_text(encoding="utf-8")
        for adapter in ("claude", "chatgpt", "generic"):
            text = (ROOT / "adapters" / adapter / "NOTION-BRIDGE.md").read_text(encoding="utf-8")
            self.assertIn("notion_bridge.py", text, adapter)
            for operation in operations:
                self.assertIn(operation, text, f"{adapter}: {operation}")
        for operation, hint in TOOL_HINTS.items():
            for tool in hint["claude_tools"]:
                self.assertIn(tool, claude, f"{operation}: {tool}")


if __name__ == "__main__":
    unittest.main()
