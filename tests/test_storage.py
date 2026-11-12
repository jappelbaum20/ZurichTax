"""Storage interface: schema, versioning, identifier choices, backend equivalence."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.storage import (LocalBackend, LocalOnlyStore, MemoryBackend, StorageError,  # noqa: E402
                           ValidationError, mask_identifier, migrate)
from tools.storage.schema import load_schema  # noqa: E402


def person(item_id="person-1", **extra):
    rec = {"id": f"{item_id}@v1", "item_id": item_id, "version": 1, "kind": "person",
           "label": "Alex Muster (fictional)", "details": {"city": "Zuerich"},
           "identifier_name": "AHV number", "identifier_choice": "store",
           "identifier_value": "756.0000.0000.00", "valid_from_year": 2024,
           "ended_year": None, "last_confirmed_year": 2024, "supersedes": None}
    rec.update(extra)
    return rec


def fill(vault):
    vault.create_vault("Fictional vault")
    vault.upsert("master_data", person())
    vault.upsert("master_data", person("bank-1", kind="bank_account", label="Main account",
                                       identifier_name="IBAN", identifier_choice="masked",
                                       identifier_value="CH00 0000 0000 0000 1234 5"))
    vault.new_master_version("person-1", {"details": {"city": "Winterthur"}}, 2025)
    vault.end_item("bank-1", 2024)
    vault.upsert("tax_years", {"id": "2025", "tax_year": 2025, "status": "in progress", "current_step": 1,
                               "total_steps": 10, "next_action": "Answer the next question."})
    vault.upsert("answers", {"id": "2025:children", "tax_year": 2025, "question_id": "children",
                             "value": False, "state": "answered", "origin": "new"})
    vault.upsert("documents", {"id": "2025:salary:alex", "tax_year": 2025, "document_id": "salary",
                               "person": "Alex", "status": "pending", "owner": "taxpayer"})
    vault.upsert("deductions", {"id": "2025:pillar3a", "tax_year": 2025, "topic": "Pillar 3a",
                                "options": [{"option": "pay in", "chf": 1200.5}], "choice": None,
                                "approved": False})
    vault.upsert("results", {"id": "2025:estimate", "tax_year": 2025, "field": "total tax",
                             "kind": "estimate", "amount_chf": 1000})


class SchemaTests(unittest.TestCase):
    def test_schema_is_valid_and_agrees_with_jsonschema(self):
        Draft202012Validator.check_schema(load_schema())
        vault = MemoryBackend()
        fill(vault)
        Draft202012Validator(load_schema()).validate(vault.export())
        bad = vault.export()
        bad["collections"]["answers"][0]["state"] = "maybe"
        self.assertFalse(Draft202012Validator(load_schema()).is_valid(bad))
        with self.assertRaises(ValidationError):
            from tools.storage.schema import validate_export
            validate_export(bad)

    def test_property_names_are_plain_column_names(self):
        import re
        for name, definition in load_schema()["$defs"].items():
            for prop in definition.get("properties", {}):
                self.assertRegex(prop, r"^[a-z][a-z0-9_]*$", f"{name}.{prop}")

    def test_rejects_unknown_property_and_collection(self):
        vault = MemoryBackend()
        vault.create_vault("v")
        with self.assertRaises(ValidationError):
            vault.upsert("master_data", person(extra_thing=1))
        with self.assertRaises(ValidationError):
            vault.upsert("nope", {"id": "x"})


class BehaviourTests(unittest.TestCase):
    def backends(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return [LocalBackend(Path(temp.name) / "vault"), MemoryBackend()]

    def test_versions_are_never_overwritten(self):
        for vault in self.backends():
            fill(vault)
            v1, v2 = vault.master_versions("person-1")
            self.assertEqual(v1["details"], {"city": "Zuerich"})
            self.assertEqual(v2["details"], {"city": "Winterthur"})
            self.assertEqual((v2["version"], v2["supersedes"], v2["valid_from_year"]), (2, v1["id"], 2025))
            with self.assertRaises(StorageError):
                vault.upsert("master_data", person(label="Changed in place"))
            self.assertEqual([r["item_id"] for r in vault.master_data_for_year(2025)], ["person-1"])
            self.assertEqual(vault.master_data_for_year(2025)[0]["version"], 2)
            self.assertEqual(vault.master_data_for_year(2024)[0]["version"], 1)

    def test_ended_item_is_kept_and_cannot_change(self):
        for vault in self.backends():
            fill(vault)
            self.assertEqual(vault.master_versions("bank-1")[0]["ended_year"], 2024)
            with self.assertRaises(StorageError):
                vault.new_master_version("bank-1", {"label": "x"}, 2025)
            self.assertNotIn("bank-1", [r["item_id"] for r in vault.master_data_for_year(2025)])

    def test_identifier_choices(self):
        self.assertEqual(mask_identifier("ab12345678"), "******5678")
        self.assertEqual(mask_identifier(mask_identifier("ab12345678")), "******5678")
        for vault in self.backends():
            vault.create_vault("v")
            vault.upsert("master_data", person())
            self.assertEqual(vault.get("master_data", "person-1@v1")["identifier_value"], "756.0000.0000.00")
            vault.upsert("master_data", person("p2", identifier_choice="masked", identifier_value="756.1111.2222.33"))
            self.assertEqual(vault.get("master_data", "p2@v1")["identifier_value"], mask_identifier("756.1111.2222.33"))
            self.assertNotIn("1111", vault.get("master_data", "p2@v1")["identifier_value"])
            vault.upsert("master_data", person("p3", identifier_choice="local_only", identifier_value="756.9999.9999.99"))
            self.assertIsNone(vault.get("master_data", "p3@v1")["identifier_value"])
            self.assertNotIn("9999", json.dumps(vault.export()))
            vault.new_master_version("p2", {"label": "New label"}, 2025)
            self.assertEqual(vault.get("master_data", "p2@v2")["identifier_value"],
                             vault.get("master_data", "p2@v1")["identifier_value"])

    def test_local_only_store_is_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            store = LocalOnlyStore(temp)
            store.put("p3", "756.9999.9999.99")
            self.assertEqual(store.get("p3"), "756.9999.9999.99")
            self.assertIsNone(store.get("other"))


class RoundTripTests(unittest.TestCase):
    def test_backends_give_identical_exports(self):
        with tempfile.TemporaryDirectory() as temp:
            local, fake = LocalBackend(Path(temp) / "vault"), MemoryBackend()
            fill(local)
            fill(fake)
            self.assertEqual(local.export(), fake.export())

    def test_migrate_local_to_other_backend_and_back(self):
        with tempfile.TemporaryDirectory() as temp:
            local, fake, again = LocalBackend(Path(temp) / "a"), MemoryBackend(), LocalBackend(Path(temp) / "b")
            fill(local)
            migrate(local, fake)
            self.assertEqual(local.export(), fake.export())
            migrate(fake, again)
            self.assertEqual(local.export(), again.export())
            migrate(local, fake)  # repeating changes nothing
            self.assertEqual(local.export(), fake.export())

    def test_every_collection_query_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            local, fake = LocalBackend(Path(temp) / "v"), MemoryBackend()
            fill(local)
            migrate(local, fake)
            for collection in ("master_data", "tax_years", "answers", "documents", "deductions", "results"):
                self.assertEqual(local.query(collection), fake.query(collection))
            self.assertEqual(local.query("answers", tax_year=2025), fake.query("answers", tax_year=2025))
            self.assertEqual(fake.get("answers", "2025:children")["value"], False)

    def test_local_files_are_atomic_and_damage_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            local = LocalBackend(Path(temp) / "vault")
            fill(local)
            self.assertEqual([p.name for p in Path(temp, "vault").glob(".*tmp")], [])
            (Path(temp) / "vault" / "answers.json").write_text('{"half', encoding="utf-8")
            with self.assertRaises(StorageError):
                local.query("answers")

    def test_vault_must_exist(self):
        with self.assertRaises(StorageError):
            MemoryBackend().query("answers")


if __name__ == "__main__":
    unittest.main()
