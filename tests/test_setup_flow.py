"""G4: first start, consent, identifier choices, declining Notion, moving later."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import setup_flow as sf  # noqa: E402
from tools.storage import ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend, StorageError  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402

SETUP = ROOT / "modules" / "00-setup"
TEXTS = (SETUP / "USER-TEXTS.md").read_text(encoding="utf-8")
FICTIONAL_AHV = "756.0000.0000.00"
FICTIONAL_IBAN = "CH00 0000 0000 0000 1234 5"


def consent(backend="local", **choices):
    c = sf.Consent(backend=backend, understood=True)
    for kind in sf.IDENTIFIER_KINDS:
        c.choose(kind, choices.get(kind, "store"))
    return c


def person(item_id, name, value, version_year=2025):
    return {"id": f"{item_id}@v1", "item_id": item_id, "version": 1, "kind": "person", "label": "Alex (fictional)",
            "identifier_name": name, "identifier_value": value, "valid_from_year": version_year,
            "ended_year": None, "last_confirmed_year": None, "supersedes": None}


class TextTests(unittest.TestCase):
    def test_every_step_text_exists_in_plain_language(self):
        for step in ("ask_notion", "create_account", "connect_notion", "connection_ok", "connection_failed",
                     "consent_screen", "identifier_choice", "vault_ready", "declined_notion", "move_to_notion_offer"):
            self.assertIn(f"## {step}\n", TEXTS)
        for name in ("USER-TEXTS.md", "GOAL.md", "INSTRUCTIONS.md"):
            text = (SETUP / name).read_text(encoding="utf-8").lower()
            for word in ("module", "ledger", "predicate", "[pending]", "handoff"):
                self.assertNotIn(word, text, f"{name}: {word}")

    def test_consent_screen_states_the_promises(self):
        screen = TEXTS.split("## consent_screen")[1].split("## identifier_choice")[0].lower()
        self.assertIn("never uploaded to notion", screen)
        self.assertIn("stays on this computer", screen)
        self.assertIn("goes to notion", screen)
        choice = TEXTS.split("## identifier_choice")[1].split("## vault_ready")[0].lower()
        for needle in ("store it", "hidden", "only"):
            self.assertIn(needle, choice)

    def test_no_secret_is_requested(self):
        lowered = TEXTS.lower()
        for phrase in ("paste your", "enter your password", "send me your", "api key", "token"):
            self.assertNotIn(phrase, lowered)
        self.assertIn("never ask you for your notion password", lowered)

    def test_host_notes_exist_and_are_short(self):
        for host in ("claude", "chatgpt", "generic"):
            text = (ROOT / "adapters" / host / "NOTION-SETUP.md").read_text(encoding="utf-8")
            self.assertRegex(text, r"(Do not|Never) type")
            self.assertLess(len(text), 2000)


class ConsentTests(unittest.TestCase):
    def test_flow_order(self):
        self.assertEqual(sf.next_step({}), "ask_notion")
        self.assertEqual(sf.next_step({"has_notion": False}), "offer_account_or_local")
        self.assertEqual(sf.next_step({"has_notion": True}), "connect")
        self.assertEqual(sf.next_step({"has_notion": True, "connected": True}), "consent")
        self.assertEqual(sf.next_step({"has_notion": True, "connected": True, "consent_done": True}), "create_vault")
        self.assertEqual(sf.next_step({"has_notion": True, "connected": True, "consent_done": True,
                                       "vault_created": True}), "done")

    def test_nothing_is_stored_before_consent(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(StorageError):
                sf.create_vault(sf.Consent(), temp)
            partial = sf.Consent(understood=True)
            partial.choose("ahv", "store")
            with self.assertRaises(StorageError):
                sf.create_vault(partial, temp)
            vault = LocalBackend(Path(temp) / "v")
            vault.create_vault("v")
            with self.assertRaises(StorageError):
                sf.save_master_item(vault, LocalOnlyStore(temp), partial, person("alex", "AHV number", FICTIONAL_AHV))

    def test_choices_are_validated_and_saved(self):
        c = sf.Consent()
        with self.assertRaises(StorageError):
            c.choose("ahv", "maybe")
        with self.assertRaises(StorageError):
            c.choose("passport", "store")
        with tempfile.TemporaryDirectory() as temp:
            full = consent("notion", ahv="local_only", iban="masked")
            full.save(temp)
            loaded = sf.Consent.load(temp)
            self.assertEqual((loaded.backend, loaded.choices, loaded.complete()), ("notion", full.choices, True))
            self.assertFalse(sf.Consent.load(Path(temp) / "none").complete())


class IdentifierTests(unittest.TestCase):
    def test_each_choice_for_each_group_in_both_backends(self):
        for backend in ("local", "notion"):
            with tempfile.TemporaryDirectory() as temp:
                fake = FakeNotion()
                c = consent(backend, ahv="local_only", iban="masked", policy="store")
                vault = sf.create_vault(c, temp, connector=fake if backend == "notion" else None)
                kept = LocalOnlyStore(temp)
                sf.save_master_item(vault, kept, c, person("alex", "AHV number", FICTIONAL_AHV))
                sf.save_master_item(vault, kept, c, person("bank", "IBAN", FICTIONAL_IBAN))
                sf.save_master_item(vault, kept, c, person("pol", "Policy number", "POL-0000-4321"))
                sf.save_master_item(vault, kept, c, person("misc", "Customer number", "A1234567"))
                stored = {r["item_id"]: r for r in vault.query("master_data")}
                self.assertIsNone(stored["alex"]["identifier_value"])
                self.assertEqual(stored["alex"]["identifier_choice"], "local_only")
                self.assertTrue(stored["bank"]["identifier_value"].endswith("234 5"))
                self.assertNotIn("0000 0000", stored["bank"]["identifier_value"])
                self.assertEqual(stored["pol"]["identifier_value"], "POL-0000-4321")
                self.assertIsNone(stored["misc"]["identifier_value"])      # unlisted kinds stay local
                self.assertEqual(sf.reveal_identifier(vault, kept, "alex"), FICTIONAL_AHV)
                self.assertEqual(sf.reveal_identifier(vault, kept, "misc"), "A1234567")
                self.assertNotIn(FICTIONAL_AHV, json.dumps(vault.export()))
                if backend == "notion":
                    self.assertNotIn(FICTIONAL_AHV, json.dumps(fake.rows))
                    self.assertNotIn("0000 0000 0000", json.dumps(fake.rows))


class VaultCreationTests(unittest.TestCase):
    def test_decline_notion_works_on_the_local_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "profile" / "vault"
            vault = sf.create_vault(consent("local"), folder)
            self.assertIsInstance(vault, LocalBackend)
            vault.upsert("tax_years", {"id": "2025", "tax_year": 2025, "status": "in progress", "current_step": 1,
                                       "total_steps": 10, "next_action": "Answer."})
            self.assertEqual(LocalBackend(folder).query("tax_years")[0]["tax_year"], 2025)

    def test_notion_vault_is_created_in_one_step_after_a_connection_test(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeNotion()
            vault = sf.create_vault(consent("notion"), temp, connector=fake, year=2026)
            self.assertIsInstance(vault, NotionBackend)
            self.assertEqual(len(fake.databases), 7)
            self.assertEqual(fake.calls[0]["op"], "create_page")            # test page first
            self.assertEqual(fake.calls[0]["title"], "Zurich Tax connection test")
            self.assertEqual(fake.calls[1]["op"], "read_page")
            self.assertIn("Confirm for 2026", [v["name"] for d in fake.databases.values() for v in d["views"]])

    def test_notion_without_connection_or_with_failure_creates_nothing(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ConnectorError):
                sf.create_vault(consent("notion"), temp)
            broken = FakeNotion(fail_after=1)
            with self.assertRaises(ConnectorError):
                sf.create_vault(consent("notion"), temp, connector=broken)
            self.assertEqual(broken.databases, {})

    def test_move_from_local_to_notion_later(self):
        with tempfile.TemporaryDirectory() as temp:
            c = consent("local", ahv="local_only")
            local = sf.create_vault(c, temp)
            kept = LocalOnlyStore(temp)
            sf.save_master_item(local, kept, c, person("alex", "AHV number", FICTIONAL_AHV))
            fake = FakeNotion()
            notion_consent = sf.Consent.load(temp)         # the local consent is not enough
            with self.assertRaises(StorageError):
                sf.migrate_to_notion(local, notion_consent, temp, fake)
            self.assertEqual(fake.calls, [])
            fresh = consent("notion", ahv="local_only")    # the Notion consent screen, answered again
            target = sf.migrate_to_notion(local, fresh, temp, fake, year=2026)
            self.assertEqual(target.query("master_data"), local.query("master_data"))
            self.assertEqual(sf.Consent.load(temp).backend, "notion")
            self.assertNotIn(FICTIONAL_AHV, json.dumps(fake.rows))


if __name__ == "__main__":
    unittest.main()
