"""The Notion backend against a connector that behaves like a real one: paging, kept ids,
resumable setup, temporary failures, Notion-shaped values, a repaired two-step write, a queue
for changes that did not get through, and readable columns. Fictional data only."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import household as hh  # noqa: E402
from tools.run_session import RunSession, resume_card  # noqa: E402
from tools.storage import (COLLECTIONS, ConnectorError, MemoryBackend, NotionBackend, StorageError)  # noqa: E402
from tools.storage import notion_backend as nb  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from vault_helpers import TempCase, consent, person_item  # noqa: E402


def answer_row(n, year=2025, **extra):
    return {"id": f"{year}:q{n:04d}", "tax_year": year, "question_id": f"q{n:04d}", "value": n % 2 == 0,
            "state": "answered", "origin": "new", **extra}


class PagingTests(TempCase):
    def test_more_than_250_rows_come_back_through_the_cursor(self):
        fake, vault = self.notion()
        for n in range(263):
            vault.upsert("answers", answer_row(n, year=2025 if n < 200 else 2026))
        fake.calls.clear()
        everything = vault.query("answers")
        self.assertEqual(len(everything), 263)
        self.assertEqual(len({r["id"] for r in everything}), 263)
        pages = [c for c in fake.calls if c["op"] == "query_rows"]
        self.assertGreaterEqual(len(pages), 3)                       # 100 + 100 + 63
        self.assertEqual([bool(c.get("cursor")) for c in pages], [False, True, True])
        self.assertEqual(len(vault.export()["collections"]["answers"]), 263)

    def test_a_filter_goes_to_the_connector_and_every_row_is_still_found(self):
        fake, vault = self.notion()
        for n in range(263):
            vault.upsert("answers", answer_row(n, year=2025 if n < 130 else 2026))
        fake.calls.clear()
        rows = vault.query("answers", tax_year=2026, origin="new")
        self.assertEqual(len(rows), 133)                              # more than one page, filtered
        ops = [c for c in fake.calls if c["op"] == "query_rows"]
        self.assertEqual(ops[0]["filter"], {"column": "Tax year", "equals": 2026})
        self.assertEqual(vault.get("answers", "2026:q0200")["value"], True)

    def test_a_repeated_cursor_is_reported_not_looped_on(self):
        class Stuck(FakeNotion):
            def _op_query_rows(self, op):
                return {"rows": [], "next_cursor": "same"}
        fake = Stuck()
        vault = NotionBackend(fake, self.policy(), sleep=lambda s: None)
        vault.create_vault("v")
        with self.assertRaises(ConnectorError):
            vault.query("answers")


class KeptIdsTests(TempCase):
    def finds(self, fake):
        return [c for c in fake.calls if c["op"] == "find_vault"]

    def test_ids_are_kept_after_setup_and_the_vault_is_not_searched_again(self):
        fake, vault = self.notion()
        config = json.loads((self.folder / "notion-vault.json").read_text(encoding="utf-8"))
        page_id = next(i for i, p in fake.pages.items() if p["title"] == "Zurich Tax")
        self.assertEqual(config["page_id"], page_id)
        self.assertEqual(len(config["databases"]), len(COLLECTIONS))
        fake.calls.clear()
        vault.upsert("answers", answer_row(1))
        vault.query("answers")
        self.assertEqual(self.finds(fake), [])                       # the same backend never searches again
        again = NotionBackend(fake, self.policy(), config_path=self.folder / "notion-vault.json",
                              sleep=lambda s: None)
        again.query("answers")
        self.assertTrue(all("page_id" in c for c in self.finds(fake)))   # a new session looks the page up by id

    def test_an_empty_search_right_after_creation_does_not_create_a_second_vault(self):
        fake = FakeNotion()
        fake.search_blind = True                                     # the search index has not caught up
        vault = NotionBackend(fake, self.policy(), config_path=self.folder / "notion-vault.json",
                              sleep=lambda s: None)
        vault.create_vault("Fictional vault")
        vault.create_vault("Fictional vault")                        # asked twice, search still blind
        vault.upsert("answers", answer_row(1))
        self.assertEqual(len([p for p in fake.pages.values() if p["parent_id"] is None]), 1)
        self.assertEqual(len(fake.databases), len(COLLECTIONS))
        later = NotionBackend(fake, self.policy(), config_path=self.folder / "notion-vault.json",
                              sleep=lambda s: None)
        later.create_vault("Fictional vault")                        # a later session: ids come from the config
        self.assertEqual(later.get("answers", "2025:q0001")["id"], "2025:q0001")
        self.assertEqual(len([p for p in fake.pages.values() if p["parent_id"] is None]), 1)

    def test_the_vault_page_id_is_in_the_local_config(self):
        fake, vault = self.notion()
        config = json.loads((self.folder / "notion-vault.json").read_text(encoding="utf-8"))
        self.assertIn("page_id", config)
        self.assertEqual(vault._name(), "Fictional vault")


class ResumableSetupTests(TempCase):
    def check_complete(self, fake):
        mapping = nb.load_mapping()
        titles = sorted(d["title"] for d in fake.databases.values())
        self.assertEqual(titles, sorted(s["title"] for s in mapping["databases"].values()))   # none twice
        self.assertEqual(len([p for p in fake.pages.values() if p["parent_id"] is None]), 1)
        by_title = {d["title"]: d for d in fake.databases.values()}
        for collection, spec in mapping["databases"].items():
            db = by_title[spec["title"]]
            for rel in spec["relations"]:
                self.assertEqual(db["properties"][rel["column"]]["type"], "relation", rel["column"])
            names = [v["name"] for v in db["views"]]
            self.assertEqual(sorted(names), sorted(v["name"] for v in spec["views"] if not v.get("per_year")))

    def test_setup_interrupted_at_every_step_is_finished_by_running_it_again(self):
        total = None
        for fail_after in range(0, 200):
            self.setUp()
            fake = FakeNotion(fail_after=fail_after)
            vault = NotionBackend(fake, self.policy(), config_path=self.folder / "notion-vault.json",
                                  sleep=lambda s: None)
            try:
                vault.create_vault("Fictional vault")
            except ConnectorError:
                pass
            else:
                total = fail_after
                self.check_complete(fake)
                break
            fake.fail_after = None                                   # the connection is back
            resumed = NotionBackend(fake, self.policy(), config_path=self.folder / "notion-vault.json",
                                    sleep=lambda s: None)
            resumed.create_vault("Fictional vault")
            with self.subTest(fail_after=fail_after):
                self.check_complete(fake)
                self.assertEqual(resumed._name(), "Fictional vault")
                resumed.upsert("answers", answer_row(1))
        self.assertIsNotNone(total)
        self.assertGreater(total, 30)                                # many separate steps were tried

    def test_resuming_without_the_local_config_finds_the_partial_vault_by_title(self):
        fake = FakeNotion(fail_after=12)
        vault = NotionBackend(fake, self.policy(), sleep=lambda s: None)
        with self.assertRaises(ConnectorError):
            vault.create_vault("Fictional vault")
        fake.fail_after = None
        NotionBackend(fake, self.policy(), sleep=lambda s: None).create_vault("Fictional vault")
        self.check_complete(fake)

    def test_year_views_are_added_once(self):
        fake, vault = self.notion()
        vault.add_year_views(2026)
        vault.add_year_views(2026)
        names = [v["name"] for d in fake.databases.values() for v in d["views"]]
        self.assertEqual(names.count("Confirm for 2026"), 1)


class TemporaryFailureTests(TempCase):
    def make(self, fake):
        self.sleeps = []
        vault = NotionBackend(fake, self.policy(), sleep=self.sleeps.append)
        vault.create_vault("Fictional vault")
        return vault

    def test_a_rate_limit_is_retried_with_growing_pauses_then_works(self):
        fake = FakeNotion()
        vault = self.make(fake)
        self.sleeps.clear()
        fake.fail_temporarily(3, "rate_limit", op="create_row")
        vault.upsert("answers", answer_row(1))
        self.assertEqual(self.sleeps, [0.5, 1.0, 2.0])
        self.assertEqual(vault.get("answers", "2025:q0001")["id"], "2025:q0001")

    def test_a_timeout_is_retried_too(self):
        fake = FakeNotion()
        vault = self.make(fake)
        fake.fail_temporarily(2, "timeout", op="query_rows")
        self.assertEqual(vault.query("answers"), [])

    def test_a_timeout_after_the_row_was_written_does_not_make_a_second_row(self):
        fake = FakeNotion()
        vault = self.make(fake)
        fake.fail_temporarily(1, "timeout", op="create_row", then_do_it=True)
        vault.upsert("answers", answer_row(1))
        self.assertEqual(len(vault.query("answers")), 1)
        self.assertEqual(len([r for r in fake.rows.values() if r["properties"].get("Record ID") == "2025:q0001"]), 1)

    def test_giving_up_is_bounded_and_the_message_is_plain(self):
        fake = FakeNotion()
        vault = self.make(fake)
        self.sleeps.clear()
        fake.fail_temporarily(99, "rate_limit")
        with self.assertRaises(ConnectorError) as raised:
            vault.query("answers")
        self.assertEqual(len(self.sleeps), 4)                        # bounded backoff
        self.assertLessEqual(max(self.sleeps), 8.0)
        message = str(raised.exception)
        self.assertIn("did not answer after several tries", message)
        self.assertIn("saved on this computer", message)
        for jargon in ("RateLimited", "cursor", "429", "Traceback"):
            self.assertNotIn(jargon, message)

    def test_other_errors_are_not_retried(self):
        fake = FakeNotion()
        vault = self.make(fake)
        self.sleeps.clear()
        fake.fail_after = len(fake.calls)
        with self.assertRaises(ConnectorError):
            vault.query("answers")
        self.assertEqual(self.sleeps, [])


class NotionShapesTests(TempCase):
    def test_the_fake_returns_notion_like_values_and_the_backend_reads_them(self):
        fake, vault = self.notion()
        vault.upsert("master_data", hh.item("home", "address", "Beispielweg 1", details={"rooms": 4}))
        vault.upsert("answers", answer_row(1, master_item_id="home"))
        raw = fake.execute({"op": "query_rows", "database_id": vault._db("answers")})["rows"][0]["properties"]
        self.assertIsInstance(raw["Record ID"], list)                # rich-text array
        self.assertEqual(raw["Record ID"][0]["plain_text"], "2025:q0001")
        self.assertEqual(raw["State"], {"name": "Answered"})         # select object
        self.assertEqual(raw["Tax year row"], [])                    # relation list
        self.assertEqual(raw["Master data row"][0].keys(), {"id"})
        master = fake.execute({"op": "query_rows", "database_id": vault._db("master_data")})["rows"][0]["properties"]
        self.assertEqual(master["Valid from"], {"start": "2025-01-01"})   # date object
        self.assertEqual(vault.get("answers", "2025:q0001")["master_item_id"], "home")
        self.assertEqual(vault.get("master_data", "home@v1")["details"], {"rooms": 4})

    def test_normalise_accepts_both_shapes(self):
        self.assertEqual(nb.normalise_property("text", [{"plain_text": "a"}, {"plain_text": "b"}]), "ab")
        self.assertEqual(nb.normalise_property("text", []), None)
        self.assertEqual(nb.normalise_property("text", "plain"), "plain")
        self.assertEqual(nb.normalise_property("select", {"name": "x"}), "x")
        self.assertEqual(nb.normalise_property("date", {"start": "2025-01-01", "end": None}), "2025-01-01")
        self.assertEqual(nb.normalise_property("relation", [{"id": "r1"}, "r2"]), ["r1", "r2"])
        self.assertEqual(nb.normalise_property("checkbox", True), True)

    def test_round_trip_is_unchanged_with_shaped_values(self):
        fake, vault = self.notion()
        memory = self.memory(consent("local"))
        for target in (vault, memory):
            target.upsert("answers", {"id": "a", "tax_year": 2025, "question_id": "q", "value": {"k": ["ü", 1]},
                                      "state": "answered", "origin": "new"})
        self.assertEqual(vault.export(), memory.export())


class VersionRepairTests(TempCase):
    def test_two_rows_claiming_current_are_repaired_and_the_newest_wins(self):
        fake, vault = self.notion()
        vault.upsert("master_data", hh.item("home", "address", "Beispielweg 1"))
        vault.new_master_version("home", {"label": "Neuweg 7"}, 2026)
        rows = {r["properties"]["Record ID"]: r for r in fake.rows.values() if r["properties"].get("Item ID") == "home"}
        self.assertEqual([rows[k]["properties"]["Current version"] for k in sorted(rows)], [False, True])
        rows["home@v1"]["properties"]["Current version"] = True      # an interrupted two-step write
        again = NotionBackend(fake, vault.policy, sleep=lambda s: None)
        versions = again.master_versions("home")
        self.assertEqual([v["version"] for v in versions], [1, 2])
        self.assertEqual([rows[k]["properties"]["Current version"] for k in sorted(rows)], [False, True])
        self.assertEqual(again.master_data_for_year(2026)[0]["label"], "Neuweg 7")

    def test_the_next_write_after_an_interrupted_one_also_repairs(self):
        fake, vault = self.notion()
        vault.upsert("master_data", hh.item("home", "address", "Beispielweg 1"))
        fake.fail_after = len(fake.calls) + 4                        # the new row is written, the old one not cleared
        with self.assertRaises(ConnectorError):
            vault.new_master_version("home", {"label": "Neuweg 7"}, 2026)
        fake.fail_after = None
        claimed = [r["properties"]["Current version"] for r in fake.rows.values() if r["properties"].get("Item ID") == "home"]
        again = NotionBackend(fake, vault.policy, sleep=lambda s: None)
        again.master_versions("home")
        claimed = [r["properties"]["Current version"] for r in fake.rows.values() if r["properties"].get("Item ID") == "home"]
        self.assertEqual(sum(claimed), 1)


class CountingMemory(MemoryBackend):
    def __init__(self):
        super().__init__()
        self.writes = []

    def upsert(self, collection, record):
        self.writes.append((collection, record["id"]))
        return super().upsert(collection, record)


class FlakyMemory(CountingMemory):
    """A vault that can be switched off (Notion not reachable)."""
    down = False

    def upsert(self, collection, record):
        if self.down:
            raise ConnectorError("the connection to Notion was lost")
        return super().upsert(collection, record)


class PendingWritesTests(TempCase):
    """Finding 7: a Notion write that fails is kept and sent again; nothing drifts."""

    def start(self, vault, year=2025):
        return RunSession.start(hh.PIPELINE, self.folder / "state", tax_year=year, run_kind="synthetic",
                                taxpayer_id="taxpayer-1", storage=vault)

    def test_a_failed_write_is_queued_shown_on_the_card_and_sent_at_the_next_save(self):
        fake, vault = self.notion()
        session = self.start(vault)
        fake.fail_after = len(fake.calls)                            # Notion goes away
        session.answer("children", False)                            # must not raise or be refused later
        session.answer("has_prior_return", True)
        self.assertEqual(session.answers["children"]["value"], False)    # saved on this computer
        waiting = len(session.pending_writes)
        self.assertGreaterEqual(waiting, 2)
        card = resume_card(session)
        self.assertEqual(card["changes_not_in_notion"], waiting)
        self.assertIn(f"{waiting} changes not yet in Notion", card["text"])
        fake.fail_after = None
        session.set_document("prior-return", "received")             # the next save
        self.assertEqual(session.pending_writes, [])
        self.assertEqual(vault.get("answers", "2025:children")["value"], False)
        self.assertEqual(vault.get("answers", "2025:has_prior_return")["value"], True)
        self.assertEqual(vault.get("documents", "2025:prior-return")["status"], "received")
        self.assertNotIn("not yet in Notion", resume_card(session)["text"])

    def test_the_queue_survives_a_restart_and_is_sent_at_session_start(self):
        fake, vault = self.notion()
        session = self.start(vault)
        fake.fail_after = len(fake.calls)
        session.answer("children", False)
        pending = len(session.pending_writes)
        down = RunSession.resume(hh.PIPELINE, self.folder / "state", storage=vault)   # still down
        self.assertEqual(len(down.pending_writes), pending)
        self.assertIn("not yet in Notion", resume_card(down)["text"])
        fake.fail_after = None
        up = RunSession.resume(hh.PIPELINE, self.folder / "state", storage=vault)     # back
        self.assertEqual(up.pending_writes, [])
        self.assertEqual(vault.get("answers", "2025:children")["value"], False)
        self.assertEqual(RunSession.resume(hh.PIPELINE, self.folder / "state", storage=vault).pending_writes, [])

    def test_a_retry_is_not_needed_and_a_newer_change_replaces_an_older_queued_one(self):
        vault = FlakyMemory()
        vault.create_vault("v")
        session = self.start(vault)
        vault.down = True
        session.answer("children", False)
        session.answer("children", True, change=True)
        queued = [w for w in session.pending_writes if w["collection"] == "answers"]
        self.assertEqual(len(queued), 1)
        vault.down = False
        session.save()
        self.assertEqual(vault.get("answers", "2025:children")["value"], True)

    def test_the_year_row_is_written_only_when_something_changed(self):
        vault = CountingMemory()
        vault.create_vault("v")
        session = self.start(vault)
        count = lambda: sum(1 for w in vault.writes if w[0] == "tax_years")
        self.assertEqual(count(), 1)
        for _ in range(4):
            session.status("01-intake")                              # reads only
            resume_card(session)
        self.assertEqual(count(), 1)
        session.answer("children", False)                            # progress changes the row text
        after_change = count()
        session.answer("has_prior_return", True)
        self.assertGreaterEqual(count(), after_change)
        steady = count()
        session.status("01-intake")
        self.assertEqual(count(), steady)
        resumed = RunSession.resume(hh.PIPELINE, self.folder / "state", storage=vault)   # and not again at resume
        resumed.status("01-intake")
        self.assertEqual(count(), steady)

    def test_a_refused_change_does_not_block_the_queue(self):
        fake, vault = self.notion(c=consent(ahv="store", iban="store"))
        session = self.start(vault)
        session.answer("children", False)
        vault.policy.consent.choices["ahv"] = "local_only"           # the choice tightens; the AHV is guarded
        session.answer("prior_year_changes", "the AHV is 756.0000.0000.00")
        self.assertEqual(session.pending_writes, [])
        self.assertEqual(vault.get("answers", "2025:prior_year_changes")["value"], "(kept on this computer)")


class ReadableColumnTests(TempCase):
    """Answer and Details read as plain text; the exact value is in a separate hidden column."""

    def test_answer_and_details_are_readable_and_the_machine_value_is_kept_apart(self):
        fake, vault = self.notion()
        vault.upsert("answers", {"id": "2025:children", "tax_year": 2025, "question_id": "children", "value": True,
                                 "state": "answered", "origin": "new"})
        vault.upsert("answers", {"id": "2025:account_details", "tax_year": 2025, "question_id": "account_details",
                                 "value": ["Main account", "Old savings account"], "state": "answered", "origin": "new"})
        vault.upsert("answers", {"id": "2025:rooms", "tax_year": 2025, "question_id": "rooms", "value": 4,
                                 "state": "answered", "origin": "new"})
        vault.upsert("master_data", hh.item("home", "address", "Beispielweg 1",
                                            details={"municipality": "Zuerich", "heated": False, "rooms": 4}))
        by_id = {r["properties"]["Record ID"]: r["properties"] for r in fake.rows.values()}
        self.assertEqual(by_id["2025:children"]["Answer"], "Yes")
        self.assertEqual(by_id["2025:children"]["Answer (data)"], "true")
        self.assertEqual(by_id["2025:account_details"]["Answer"], "Main account, Old savings account")
        self.assertEqual(json.loads(by_id["2025:account_details"]["Answer (data)"]),
                         ["Main account", "Old savings account"])
        self.assertEqual(by_id["2025:rooms"]["Answer"], "4")
        details = by_id["home@v1"]["Details"]
        self.assertEqual(details, "Municipality: Zuerich; Heated: No; Rooms: 4")
        self.assertEqual(json.loads(by_id["home@v1"]["Details (data)"])["heated"], False)
        # the skill reads the hidden column, so a person's edit of the readable text changes nothing
        next(r for r in fake.rows.values() if r["properties"]["Record ID"] == "2025:children")["properties"]["Answer"] = "Maybe"
        self.assertEqual(vault.get("answers", "2025:children")["value"], True)
        # views show the readable columns, not the hidden ones
        shown = {c for d in fake.databases.values() for v in d["views"] for c in v["columns"]}
        self.assertIn("Answer", shown)
        self.assertFalse({"Answer (data)", "Details (data)", "Content hash", "Value (data)"} & shown)

    def test_where_a_document_is_kept_locally_is_filled(self):
        fake, vault = self.notion()
        session = RunSession.start(hh.PIPELINE, self.folder / "state", tax_year=2025, run_kind="synthetic",
                                   taxpayer_id="taxpayer-1", storage=vault)
        session.set_document("prior-return", "received", kept_locally_at="documents/2025/prior-return.pdf")
        row = vault.get("documents", "2025:prior-return")
        self.assertEqual(row["kept_locally_at"], "documents/2025/prior-return.pdf")
        cells = next(r["properties"] for r in fake.rows.values() if r["properties"]["Record ID"] == "2025:prior-return")
        self.assertEqual(cells["Kept on this computer at"], "documents/2025/prior-return.pdf")
        self.assertEqual(RunSession.resume(hh.PIPELINE, self.folder / "state", storage=vault)
                         .documents["prior-return"]["kept_locally_at"], "documents/2025/prior-return.pdf")


if __name__ == "__main__":
    unittest.main()
