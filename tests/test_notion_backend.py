"""Notion backend through the fake connector: mapping, round trip, migration, setup."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_storage import fill  # noqa: E402
from vault_helpers import TempCase, consent  # noqa: E402
from tools.storage import (COLLECTIONS, ConnectorError, LocalBackend, MemoryBackend,  # noqa: E402
                           NotionBackend, StorageError, migrate)
from tools.storage import notion_backend as nb  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from tools.storage.schema import load_schema  # noqa: E402

PLAIN_BANNED = ("module", "ledger", "predicate", "[pending]", "handoff")


_TEMPS = []


def new_vault(year=None, **choices):
    """A Notion vault on the fake connector with a completed consent (AHV stored, IBAN masked)."""
    temp = tempfile.TemporaryDirectory()
    _TEMPS.append(temp)
    from tools.storage import LocalOnlyStore, StoragePolicy
    fake = FakeNotion()
    c = consent(**({"iban": "masked"} | choices))
    vault = NotionBackend(fake, StoragePolicy(c, LocalOnlyStore(temp.name)), sleep=lambda seconds: None)
    vault.create_vault("Fictional vault")
    return fake, vault


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.mapping = nb.load_mapping()
        self.schema = load_schema()

    def test_every_schema_property_is_mapped_with_a_sensible_type(self):
        defs = {"master_data": "master_data_item", "tax_years": "tax_year", "answers": "answer",
                "documents": "document", "deductions": "deduction_choice", "results": "result",
                "confirmations": "confirmation"}
        self.assertEqual(list(self.mapping["databases"]), list(COLLECTIONS))
        for collection, name in defs.items():
            fields = self.mapping["databases"][collection]["fields"]
            props = self.schema["$defs"][name]["properties"]
            self.assertEqual(set(fields), set(props), collection)
            columns = [f["column"] for f in fields.values()]
            self.assertEqual(len(columns), len(set(columns)))
            for field, col in fields.items():
                self.assertIn(col["type"], {"title", "text", "number", "select", "checkbox"})
                if col["type"] == "select":
                    allowed = props[field].get("enum")
                    self.assertEqual(set(col["options"]), {v for v in allowed if v is not None}, field)

    def test_every_database_has_a_plain_saved_view_and_year_views_exist(self):
        for collection, spec in self.mapping["databases"].items():
            self.assertTrue(spec["views"], collection)
            columns = set(nb.database_properties(collection)) | {spec["title_column"]}
            columns |= {r["column"] for r in spec["relations"]}
            for view in spec["views"]:
                self.assertTrue(view["plain_description"])
                used = [c["column"] for c in view["filter"]] + [s["column"] for s in view["sort"]] + view["columns"]
                self.assertLessEqual(set(used), columns, (collection, view["name"]))
        names = [v["name"] for s in self.mapping["databases"].values() for v in s["views"]]
        for wanted in ("Confirm for {year}", "Missing documents", "This year"):
            self.assertIn(wanted, names)

    def test_relations_point_at_real_databases(self):
        for spec in self.mapping["databases"].values():
            for rel in spec["relations"]:
                self.assertIn(rel["target"], self.mapping["databases"])

    def test_texts_a_person_reads_avoid_jargon(self):
        text = json.dumps(self.mapping).lower()
        for word in PLAIN_BANNED:
            self.assertNotIn(word, text)


class SetupTests(unittest.TestCase):
    def test_one_step_creates_page_seven_databases_relations_and_views(self):
        fake, vault = new_vault()
        pages = [p for p in fake.pages.values() if p["parent_id"] is None]
        self.assertEqual([p["title"] for p in pages], ["Zurich Tax"])
        self.assertEqual(len(fake.databases), 7)
        self.assertEqual(sorted(d["title"] for d in fake.databases.values()),
                         sorted(s["title"] for s in nb.load_mapping()["databases"].values()))
        for db in fake.databases.values():
            self.assertTrue(db["views"], db["title"])
            self.assertTrue(any(p["type"] == "relation" for p in db["properties"].values())
                            or db["title"] in ("Master data", "Tax years"))
        self.assertEqual(vault._name(), "Fictional vault")

    def test_creating_twice_does_not_duplicate(self):
        fake, vault = new_vault()
        vault.create_vault("Fictional vault")
        NotionBackend(fake, vault.policy).create_vault("Other name")
        self.assertEqual(len(fake.databases), 7)
        self.assertEqual(NotionBackend(fake, vault.policy)._name(), "Fictional vault")

    def test_year_views_include_confirm_for_year(self):
        fake, vault = new_vault()
        vault.add_year_views(2026)
        views = [v["name"] for d in fake.databases.values() for v in d["views"]]
        self.assertIn("Confirm for 2026", views)
        self.assertIn("This year", views)
        confirm = next(v for d in fake.databases.values() for v in d["views"] if v["name"] == "Confirm for 2026")
        vault.add_year_views(2026)   # asking again adds nothing
        self.assertEqual(sum(v["name"] == "Confirm for 2026" for d in fake.databases.values() for v in d["views"]), 1)
        self.assertEqual(confirm["filter"][0]["value"], 2026)

    def test_connection_test_writes_reads_and_cleans_up(self):
        fake = FakeNotion()
        self.assertTrue(nb.verify_connection(fake, "abc"))
        self.assertTrue(all(p["archived"] for p in fake.pages.values()))
        self.assertEqual(fake.databases, {})

    def test_connection_test_detects_a_connection_that_loses_data(self):
        class Forgetful(FakeNotion):
            def _op_read_page(self, op):
                return {"title": "Zurich Tax connection test", "body": ""}
        with self.assertRaises(ConnectorError):
            nb.verify_connection(Forgetful(), "abc")

    def test_connection_failure_is_a_clear_error(self):
        with self.assertRaises(ConnectorError):
            NotionBackend(FakeNotion(fail_after=2), TempCase.policy_for(consent())).create_vault("v")

    def test_use_before_create_is_refused(self):
        with self.assertRaises(StorageError):
            NotionBackend(FakeNotion(), TempCase.policy_for(consent())).query("answers")


class RoundTripTests(unittest.TestCase):
    def test_notion_fake_gives_same_export_as_local(self):
        with tempfile.TemporaryDirectory() as temp:
            local = LocalBackend(Path(temp) / "v")
            fill(local)
            fake, notion = new_vault()
            fill(notion)
            self.assertEqual(local.export(), notion.export())

    def test_migrate_local_to_notion_and_back(self):
        with tempfile.TemporaryDirectory() as temp:
            local, back = LocalBackend(Path(temp) / "a"), LocalBackend(Path(temp) / "b")
            fill(local)
            fake, notion = new_vault()
            migrate(local, notion)
            self.assertEqual(local.export(), notion.export())
            migrate(notion, back)
            self.assertEqual(local.export(), back.export())
            before = len(fake.rows)
            migrate(local, notion)  # repeating adds no rows
            self.assertEqual(len(fake.rows), before)
            self.assertEqual(local.export(), notion.export())

    def test_a_second_session_reads_what_the_first_wrote(self):
        fake, notion = new_vault()
        fill(notion)
        again = NotionBackend(fake, notion.policy)
        self.assertEqual(again.export(), notion.export())

    def test_awkward_values_survive(self):
        fake, notion = new_vault()
        memory = MemoryBackend()
        for vault in (notion, memory):
            vault.create_vault("Fictional vault")
            vault.upsert("answers", {"id": "a1", "tax_year": 2025, "question_id": "q", "value": None,
                                     "state": "pending", "origin": "new"})
            vault.upsert("answers", {"id": "a2", "tax_year": 2025, "question_id": "q2", "value": "",
                                     "state": "answered", "origin": "new", "master_item_id": None})
            vault.upsert("answers", {"id": "a3", "tax_year": 2025, "question_id": "q3", "value": 0,
                                     "state": "answered", "origin": "changed"})
            vault.upsert("answers", {"id": "a4", "tax_year": 2025, "question_id": "q4",
                                     "value": {"list": [1, "zwei"], "ü": True}, "state": "answered", "origin": "new"})
            vault.upsert("results", {"id": "r1", "tax_year": 2025, "field": "f", "kind": "filed", "amount_chf": 12.5})
            vault.upsert("documents", {"id": "d1", "tax_year": 2025, "document_id": "x", "status": "pending",
                                       "person": None, "reason": ""})
        self.assertEqual(notion.export(), memory.export())

    def test_rows_are_readable_and_linked(self):
        fake, notion = new_vault()
        fill(notion)
        db = {d["title"]: i for i, d in fake.databases.items()}
        master = [r["properties"] for r in fake.rows.values() if r["database_id"] == db["Master data"]]
        person = next(p for p in master if p["Record ID"] == "person-1@v1")
        self.assertEqual(person["Kind"], "Person")
        self.assertEqual(person["Identifier choice"], "Stored in Notion")
        self.assertIs(person["Current version"], False)  # replaced by version 2
        newest = next(p for p in master if p["Record ID"] == "person-1@v2")
        self.assertIs(newest["Current version"], True)
        self.assertEqual(len(newest["Earlier version"]), 1)
        self.assertEqual(newest["Valid from"], "2025-01-01")
        answers = [r["properties"] for r in fake.rows.values() if r["database_id"] == db["Answers"]]
        self.assertEqual(answers[0]["State"], "Answered")
        self.assertEqual(answers[0]["Name"], "children (2025)")

    def test_versions_stay_protected_and_filters_work(self):
        fake, notion = new_vault()
        fill(notion)
        with self.assertRaises(StorageError):
            notion.upsert("master_data", {**notion.get("master_data", "person-1@v1"), "label": "Edited"})
        self.assertEqual([r["id"] for r in notion.query("answers", tax_year=2025)], ["2025:children"])
        self.assertEqual(notion.master_data_for_year(2025)[0]["version"], 2)

    def test_long_value_is_refused_clearly(self):
        fake, notion = new_vault()
        with self.assertRaises(StorageError):
            notion.upsert("answers", {"id": "big", "tax_year": 2025, "question_id": "q", "value": "x" * 2500,
                                      "state": "answered", "origin": "new"})

    def test_hosts_that_return_text_for_checkboxes_and_numbers(self):
        cells = {"Record ID": "x", "Tax year": "2025", "Topic": "t", "Options and CHF (data)": "[]", "Choice": None,
                 "Approved": "__YES__", "Name": "t (2025)"}
        rec = nb.cells_to_record("deductions", cells)
        self.assertEqual((rec["tax_year"], rec["approved"], rec["choice"]), (2025, True, ""))


if __name__ == "__main__":
    unittest.main()
