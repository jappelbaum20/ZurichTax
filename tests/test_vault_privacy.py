"""Identifiers and consent: what may reach Notion, how it changes later, how it moves.

Findings covered: sensitive answers follow the consent choice, consent is
enforced inside the storage layer, free text is guarded, a changed local-only
identifier is not lost, migration needs a new Notion consent, masked values
keep the full value locally, a failed connection check cleans up, and a stored
identifier can be removed later. Fictional data only.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import household as hh  # noqa: E402
from tools import setup_flow as sf  # noqa: E402
from tools import yearly_confirmation as yc  # noqa: E402
from tools.run_session import RunSession  # noqa: E402
from tools.storage import (Consent, ConnectorError, LocalOnlyStore, NotionBackend, StorageError,  # noqa: E402
                           mask_identifier)
from tools.storage import notion_backend as nb  # noqa: E402
from tools.storage.consent import PLACEHOLDER, StoragePolicy  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from vault_helpers import FICTIONAL_AHV, FICTIONAL_IBAN, TempCase, consent, person_item  # noqa: E402

NEW_IBAN = "CH11 1111 1111 1111 9876 5"


def rows_text(fake):
    return json.dumps(fake.rows, ensure_ascii=False)


class MaskTests(unittest.TestCase):
    def test_short_values_are_hidden_completely(self):
        for value in ("1", "1234", "AB12", "ab12345"):
            self.assertEqual(mask_identifier(value), "*" * len(value))
        self.assertEqual(mask_identifier("12345678"), "****5678")
        self.assertEqual(mask_identifier("756.0000.0000.00"), "***.****.**00.00")
        for value in ("1234", "12345678", FICTIONAL_IBAN):
            self.assertEqual(mask_identifier(mask_identifier(value)), mask_identifier(value))


class SensitiveAnswerTests(TempCase):
    """Finding 1: the Answers table must not carry what the consent keeps away."""

    def session(self, vault, year=2025):
        return RunSession.start(hh.PIPELINE, self.folder / f"state{year}", tax_year=year, run_kind="synthetic",
                                taxpayer_id="taxpayer-1", storage=vault)

    def test_local_only_and_masked_answers_do_not_reach_notion(self):
        fake, vault = self.notion(c=consent(ahv="local_only", iban="masked"))
        session = self.session(vault)
        session.answer("ahv_number", FICTIONAL_AHV)
        session.answer("refund_iban", FICTIONAL_IBAN)
        text = rows_text(fake)
        for secret in (FICTIONAL_AHV, "0000.0000", FICTIONAL_IBAN, "0000 0000 0000"):
            self.assertNotIn(secret, text)
        self.assertEqual(vault.get("answers", "2025:ahv_number")["value"], PLACEHOLDER)
        self.assertEqual(vault.get("answers", "2025:refund_iban")["value"], mask_identifier(FICTIONAL_IBAN))
        kept = LocalOnlyStore(self.folder)
        self.assertEqual(kept.get("answer:2025:ahv_number"), FICTIONAL_AHV)          # still usable at filing
        self.assertEqual(kept.get("answer:2025:refund_iban"), FICTIONAL_IBAN)
        self.assertEqual(session.answers["ahv_number"]["value"], FICTIONAL_AHV)       # the run keeps the real value
        self.assertEqual(sf.reveal_answer(vault, kept, "2025:refund_iban"), FICTIONAL_IBAN)
        readable_cell = next(r["properties"]["Answer"] for r in fake.rows.values()
                             if r["properties"].get("Question") == "ahv_number")
        self.assertEqual(readable_cell, PLACEHOLDER)

    def test_store_choice_keeps_the_answer_as_given(self):
        fake, vault = self.notion(c=consent(ahv="store", iban="store"))
        self.session(vault).answer("ahv_number", FICTIONAL_AHV)
        self.assertEqual(vault.get("answers", "2025:ahv_number")["value"], FICTIONAL_AHV)

    def test_every_backend_follows_the_choice(self):
        for make in (self.memory, self.local):
            vault = make(c=consent("local", ahv="local_only"))
            vault.upsert("answers", {"id": "2025:ahv_number", "tax_year": 2025, "question_id": "ahv_number",
                                     "value": FICTIONAL_AHV, "state": "answered", "origin": "new"})
            self.assertEqual(vault.get("answers", "2025:ahv_number")["value"], PLACEHOLDER)

    def test_free_text_with_an_ahv_number_or_iban_is_refused_when_not_stored(self):
        fake, vault = self.notion(c=consent(ahv="local_only", iban="masked"))
        for text in (f"My AHV is {FICTIONAL_AHV}.", "756 0000 0000 00", FICTIONAL_IBAN,
                     "pay to CH00 0000 0000 0000 1234 5 please", "CH0000000000000001234"):
            with self.assertRaises(nb.SensitiveValueError):
                vault.upsert("answers", {"id": "2025:other_changes", "tax_year": 2025, "question_id": "other_changes",
                                         "value": text, "state": "answered", "origin": "new"})
        with self.assertRaises(nb.SensitiveValueError):       # any field, not only answers
            vault.upsert("documents", {"id": "d", "tax_year": 2025, "document_id": "x", "status": "pending",
                                       "reason": f"see {FICTIONAL_IBAN}"})
        with self.assertRaises(nb.SensitiveValueError):
            vault.upsert("master_data", person_item("misc", "Customer number", None, label=f"Konto {FICTIONAL_IBAN}"))
        self.assertEqual(vault.query("answers"), [])
        self.assertNotIn("0000 0000", rows_text(fake))
        self.assertIsNone(LocalOnlyStore(self.folder).get("answer:2025:other_changes"))   # nothing half-kept

    def test_free_text_is_allowed_when_the_taxpayer_chose_to_store_that_kind(self):
        fake, vault = self.notion(c=consent(ahv="store", iban="local_only"))
        vault.upsert("answers", {"id": "2025:other_changes", "tax_year": 2025, "question_id": "other_changes",
                                 "value": f"AHV {FICTIONAL_AHV}", "state": "answered", "origin": "new"})
        self.assertIn(FICTIONAL_AHV, rows_text(fake))
        with self.assertRaises(nb.SensitiveValueError):
            vault.upsert("answers", {"id": "2025:x", "tax_year": 2025, "question_id": "other_changes",
                                     "value": FICTIONAL_IBAN, "state": "answered", "origin": "new"})

    def test_a_run_keeps_free_text_with_a_number_on_this_computer(self):
        fake, vault = self.notion(c=consent(ahv="local_only", iban="masked"))
        session = self.session(vault)
        session.answer("other_changes", f"New bank {FICTIONAL_IBAN}")
        self.assertEqual(vault.get("answers", "2025:other_changes")["value"], PLACEHOLDER)
        self.assertNotIn("0000 0000", rows_text(fake))
        self.assertEqual(session.pending_writes, [])
        self.assertEqual(LocalOnlyStore(self.folder).get("answer:2025:other_changes"), f"New bank {FICTIONAL_IBAN}")
        self.assertEqual(session.answers["other_changes"]["value"], f"New bank {FICTIONAL_IBAN}")


class ConsentInTheStorageLayerTests(TempCase):
    """Finding 1: every write to the Notion backend needs the completed consent."""

    def test_no_write_without_a_completed_consent(self):
        for bad in (None, Consent(backend="notion"), Consent(backend="notion", understood=True)):
            fake = FakeNotion()
            policy = None if bad is None else StoragePolicy(bad, LocalOnlyStore(self.folder))
            vault = NotionBackend(fake, policy, sleep=lambda s: None)
            with self.assertRaises(StorageError):
                vault.create_vault("v")
            self.assertEqual([c["op"] for c in fake.calls if c["op"] not in ("find_vault",)], [])

    def test_consent_withdrawn_later_stops_writes(self):
        fake, vault = self.notion()
        before = len(fake.calls)
        vault.policy.consent.understood = False
        with self.assertRaises(StorageError):
            vault.upsert("answers", {"id": "a", "tax_year": 2025, "question_id": "q", "state": "pending",
                                     "origin": "new"})
        with self.assertRaises(StorageError):
            vault.save_confirmation_sheet({"year": 2026, "rows": [{
                "row_type": "answer", "question_id": "q", "label": "Q?", "current": "x"}]})
        self.assertEqual([c for c in fake.calls[before:] if c["op"] in nb.WRITE_OPS], [])

    def test_the_connector_level_guard_also_blocks_a_stray_write(self):
        fake, vault = self.notion()
        vault.policy.consent.understood = False
        with self.assertRaises(StorageError):
            vault._call({"op": "create_row", "database_id": vault._db("answers"), "properties": {}})


class ChangedIdentifierTests(TempCase):
    """Finding 3: a changed kept-local identifier is not lost."""

    def build(self, backend, choice):
        make = {"notion": lambda c: self.notion(c=c)[1], "memory": lambda c: self.memory(c), "local": lambda c: self.local(c)}
        c = consent(backend if backend != "memory" else "local", iban=choice, ahv=choice)
        vault = make[backend](c)
        kept = LocalOnlyStore(self.folder)
        sf.save_master_item(vault, kept, c, hh.item("bank-main", "bank_account", "Main account",
                                                    identifier_name="IBAN", identifier_value=FICTIONAL_IBAN,
                                                    last_confirmed_year=2025))
        return vault, kept

    def test_after_a_change_reveal_returns_the_new_value_and_the_old_version_keeps_its_own(self):
        for backend in ("memory", "local", "notion"):
            for choice in ("local_only", "masked"):
                with self.subTest(backend=backend, choice=choice):
                    self.setUp()
                    vault, kept = self.build(backend, choice)
                    new = vault.new_master_version("bank-main", {"identifier_value": NEW_IBAN}, 2026)
                    self.assertEqual(new["id"], "bank-main@v2")
                    self.assertEqual(sf.reveal_identifier(vault, kept, "bank-main"), NEW_IBAN)
                    self.assertEqual(kept.get("bank-main@v1"), FICTIONAL_IBAN)       # the old version keeps its own
                    self.assertEqual(kept.get("bank-main@v2"), NEW_IBAN)
                    shown = [r["identifier_value"] for r in vault.master_versions("bank-main")]
                    self.assertEqual(shown, [None, None] if choice == "local_only"
                                     else [mask_identifier(FICTIONAL_IBAN), mask_identifier(NEW_IBAN)])
                    self.assertTrue(all(r["identifier_choice"] == choice for r in vault.master_versions("bank-main")))

    def test_a_new_version_that_does_not_touch_the_identifier_keeps_it(self):
        vault, kept = self.build("memory", "local_only")
        vault.new_master_version("bank-main", {"label": "Salary account"}, 2026)
        self.assertEqual(sf.reveal_identifier(vault, kept, "bank-main"), FICTIONAL_IBAN)
        self.assertEqual(kept.get("bank-main@v2"), FICTIONAL_IBAN)

    def test_a_change_through_the_yearly_list_updates_the_local_value(self):
        fake, vault = self.notion(c=consent(iban="local_only", ahv="local_only"))
        kept = LocalOnlyStore(self.folder)
        for rec in hh.master_items():
            sf.save_master_item(vault, kept, vault.policy.consent, rec)
        sheet = yc.build_confirmation(vault, 2026)
        row = next(r for r in sheet["rows"] if r["row_type"] == "item" and r["item_id"] == "bank-main")
        row["changed"] = {"identifier_value": NEW_IBAN}
        yc.apply_confirmation(vault, sheet)
        self.assertEqual(sf.reveal_identifier(vault, kept, "bank-main"), NEW_IBAN)
        self.assertEqual(kept.get("bank-main@v1"), hh.IBAN)
        self.assertNotIn("1111 1111", rows_text(fake))
        self.assertNotIn("0000 0000 0000", rows_text(fake))


class MigrationTests(TempCase):
    """Finding 4: moving to Notion needs a fresh Notion consent, applied to everything before export."""

    def local_vault(self, **local_choices):
        c = consent("local", **local_choices)
        vault = sf.create_vault(c, self.folder)
        kept = LocalOnlyStore(self.folder)
        for rec in (person_item("alex", "AHV number", FICTIONAL_AHV),
                    person_item("bank", "IBAN", FICTIONAL_IBAN, kind="bank_account")):
            sf.save_master_item(vault, kept, c, rec)
        vault.new_master_version("alex", {"label": "Alex Muster (fictional)"}, 2026)
        vault.upsert("answers", {"id": "2025:ahv_number", "tax_year": 2025, "question_id": "ahv_number",
                                 "value": FICTIONAL_AHV, "state": "answered", "origin": "new"})
        return vault, kept

    def test_a_local_store_choice_is_not_carried_into_notion(self):
        vault, kept = self.local_vault(ahv="store", iban="store")
        self.assertEqual(vault.get("master_data", "alex@v1")["identifier_value"], FICTIONAL_AHV)   # stored locally
        for notion_choices, shown in (({"ahv": "local_only", "iban": "masked"}, (None, mask_identifier(FICTIONAL_IBAN))),
                                      ({"ahv": "masked", "iban": "local_only"}, (mask_identifier(FICTIONAL_AHV), None))):
            with self.subTest(notion=notion_choices):
                fake = FakeNotion()
                (self.folder / "notion-vault.json").unlink(missing_ok=True)   # a different Notion, so no saved page
                target = sf.migrate_to_notion(vault, consent("notion", **notion_choices), self.folder, fake,
                                              sleep=lambda s: None)
                text = rows_text(fake)
                for secret in (FICTIONAL_AHV, FICTIONAL_IBAN, "0000.0000", "0000 0000 0000"):
                    self.assertNotIn(secret, text)
                alex = target.master_versions("alex")
                self.assertEqual([r["identifier_value"] for r in alex], [shown[0]] * 2)    # every version
                self.assertEqual(target.get("master_data", "bank@v1")["identifier_value"], shown[1])
                answer = target.get("answers", "2025:ahv_number")["value"]                  # every sensitive answer
                self.assertEqual(answer, PLACEHOLDER if notion_choices["ahv"] == "local_only"
                                 else mask_identifier(FICTIONAL_AHV))
                self.assertEqual(kept.get("alex@v1"), FICTIONAL_AHV)
                self.assertEqual(kept.get("alex@v2"), FICTIONAL_AHV)
                self.assertEqual(kept.get("bank@v1"), FICTIONAL_IBAN)

    def test_store_in_notion_is_allowed_only_when_chosen_again(self):
        vault, _ = self.local_vault(ahv="local_only", iban="local_only")
        fake = FakeNotion()
        target = sf.migrate_to_notion(vault, consent("notion", ahv="store", iban="store"), self.folder, fake,
                                      sleep=lambda s: None)
        self.assertEqual(target.get("master_data", "alex@v1")["identifier_value"], FICTIONAL_AHV)

    def test_the_local_consent_or_an_incomplete_one_is_refused(self):
        vault, _ = self.local_vault(ahv="store", iban="store")
        fake = FakeNotion()
        for bad in (Consent.load(self.folder), consent("local"), Consent(backend="notion", understood=True),
                    Consent(backend="notion")):
            with self.assertRaises(StorageError):
                sf.migrate_to_notion(vault, bad, self.folder, fake)
        self.assertEqual(fake.calls, [])


class MaskedKeepsTheFullValueTests(TempCase):
    """Finding 8: masked means hidden in Notion, but the refund IBAN stays available at filing."""

    def test_masked_value_is_available_locally_and_the_text_says_so(self):
        c = consent("local", iban="masked")
        vault = sf.create_vault(c, self.folder)
        kept = LocalOnlyStore(self.folder)
        sf.save_master_item(vault, kept, c, person_item("bank", "IBAN", FICTIONAL_IBAN, kind="bank_account"))
        self.assertNotIn("0000 0000", json.dumps(vault.export()))
        self.assertEqual(sf.reveal_identifier(vault, kept, "bank"), FICTIONAL_IBAN)
        texts = (ROOT / "modules" / "00-setup" / "USER-TEXTS.md").read_text(encoding="utf-8")
        choice = texts.split("## identifier_choice")[1].split("## vault_ready")[0]
        self.assertIn("full number stays on this computer", choice)
        self.assertIn("refund", choice)


class ConnectionCheckTests(unittest.TestCase):
    def test_a_failed_check_removes_its_test_page(self):
        class Unreadable(FakeNotion):
            def _op_read_page(self, op):
                raise ConnectorError("cannot read")

        class Forgetful(FakeNotion):
            def _op_read_page(self, op):
                return {"title": "Zurich Tax connection test", "body": ""}

        for fake in (Unreadable(), Forgetful()):
            with self.assertRaises(ConnectorError):
                nb.verify_connection(fake, "abc")
            self.assertTrue(fake.pages and all(p["archived"] for p in fake.pages.values()))

    def test_the_connect_text_recommends_one_page_not_the_whole_workspace(self):
        for path in ("modules/00-setup/USER-TEXTS.md", "adapters/claude/NOTION-SETUP.md",
                     "adapters/chatgpt/NOTION-SETUP.md", "adapters/generic/NOTION-SETUP.md"):
            text = " ".join((ROOT / path).read_text(encoding="utf-8").lower().split())
            self.assertIn("one page", text, path)
            self.assertNotIn("allow access to your workspace", text, path)


class RemoveAStoredIdentifierTests(TempCase):
    """Finding 10: a real operation to switch a stored identifier to masked or local-only."""

    def stored(self, backend):
        c = consent("notion" if backend == "notion" else "local", ahv="store", iban="store")
        if backend == "notion":
            fake, vault = self.notion(c=c)
        else:
            fake, vault = None, self.local(c)
        kept = LocalOnlyStore(self.folder)
        sf.save_master_item(vault, kept, c, person_item("alex", "AHV number", FICTIONAL_AHV))
        vault.new_master_version("alex", {"label": "Alex M. (fictional)"}, 2026)
        sf.save_master_item(vault, kept, c, person_item("bank", "IBAN", FICTIONAL_IBAN, kind="bank_account"))
        vault.upsert("answers", {"id": "2025:ahv_number", "tax_year": 2025, "question_id": "ahv_number",
                                 "value": FICTIONAL_AHV, "state": "answered", "origin": "new"})
        return fake, vault, kept, c

    def test_switching_to_local_only_rewrites_every_stored_row(self):
        for backend in ("local", "notion"):
            with self.subTest(backend=backend):
                self.setUp()
                fake, vault, kept, c = self.stored(backend)
                if fake:
                    self.assertIn(FICTIONAL_AHV, rows_text(fake))               # it was stored
                counts = sf.change_identifier_choice(vault, kept, c, "ahv", "local_only", self.folder)
                self.assertEqual(counts, {"versions": 2, "answers": 1})
                self.assertTrue(all(r["identifier_value"] is None and r["identifier_choice"] == "local_only"
                                    for r in vault.master_versions("alex")))
                self.assertEqual(vault.get("answers", "2025:ahv_number")["value"], PLACEHOLDER)
                self.assertEqual(kept.get("alex@v1"), FICTIONAL_AHV)             # copied here first
                self.assertEqual(kept.get("alex@v2"), FICTIONAL_AHV)
                self.assertEqual(kept.get("answer:2025:ahv_number"), FICTIONAL_AHV)
                self.assertEqual(sf.reveal_identifier(vault, kept, "alex"), FICTIONAL_AHV)
                self.assertEqual(vault.get("master_data", "bank@v1")["identifier_value"], FICTIONAL_IBAN)  # other kinds untouched
                if fake:
                    self.assertNotIn(FICTIONAL_AHV, rows_text(fake))
                    self.assertNotIn("0000.0000", rows_text(fake))
                self.assertEqual(Consent.load(self.folder).choices["ahv"], "local_only")
                new = vault.new_master_version("alex", {"label": "Alex Muster (fictional)"}, 2027)  # new entries follow it
                self.assertIsNone(new["identifier_value"])

    def test_switching_to_masked_keeps_the_last_four_and_the_full_value_locally(self):
        fake, vault, kept, c = self.stored("notion")
        sf.change_identifier_choice(vault, kept, c, "iban", "masked")
        self.assertEqual(vault.get("master_data", "bank@v1")["identifier_value"], mask_identifier(FICTIONAL_IBAN))
        self.assertNotIn("0000 0000 0000", rows_text(fake))
        self.assertEqual(sf.reveal_identifier(vault, kept, "bank"), FICTIONAL_IBAN)
        # a second switch to the stricter choice keeps working from the masked rows
        sf.change_identifier_choice(vault, kept, c, "iban", "local_only")
        self.assertIsNone(vault.get("master_data", "bank@v1")["identifier_value"])
        self.assertEqual(sf.reveal_identifier(vault, kept, "bank"), FICTIONAL_IBAN)

    def test_showing_more_needs_the_consent_screen(self):
        fake, vault, kept, c = self.stored("notion")
        with self.assertRaises(StorageError):
            sf.change_identifier_choice(vault, kept, c, "ahv", "store")
        with self.assertRaises(StorageError):
            sf.change_identifier_choice(vault, kept, c, "passport", "masked")

    def test_the_user_text_explains_how_to_remove_a_stored_number(self):
        texts = (ROOT / "modules" / "00-setup" / "USER-TEXTS.md").read_text(encoding="utf-8")
        self.assertIn("## change_identifier_choice", texts)
        section = texts.split("## change_identifier_choice")[1].lower()
        for needle in ("hidden", "only on this computer", "rewrite", "page history"):
            self.assertIn(needle, section)
        consent_screen = texts.split("## consent_screen")[1].split("## identifier_choice")[0].lower()
        self.assertIn("ahv number, your iban or a policy number follows", " ".join(consent_screen.split()))


class PlainWordsTests(unittest.TestCase):
    """Finding 10: no "vault", "Master data" or "Blank fields" in the sentences a person reads."""

    TITLES = "Master data, Tax years, Answers, Documents, Deductions and choices, Results and Yearly confirmations"

    def test_user_texts_use_plain_words(self):
        text = (ROOT / "modules" / "00-setup" / "USER-TEXTS.md").read_text(encoding="utf-8")
        body = "\n".join(line for line in text.splitlines() if not line.startswith("## "))
        body = " ".join(body.split()).replace(self.TITLES, "")
        for word in ("vault", "master data", "blank fields"):
            self.assertNotIn(word, body.lower())

    def test_notion_texts_a_person_reads_use_plain_words(self):
        mapping = nb.load_mapping()
        texts = [mapping["parent_page"]["intro"], mapping["parent_page"]["name_line_prefix"]]
        for spec in mapping["databases"].values():
            texts.append(spec["purpose"])
            texts += [v["plain_description"] for v in spec["views"]]
        for text in texts:
            for word in ("vault", "master data", "blank fields"):
                self.assertNotIn(word, text.lower(), text)
        self.assertNotIn("blank fields", mapping["blank_fields_column"].lower())
        confirm = next(v for v in mapping["databases"]["confirmations"]["views"] if v["name"].startswith("Confirm for"))
        self.assertIn("Changed value", confirm["plain_description"])
        self.assertIn("do not edit the other tables", confirm["plain_description"].lower())


if __name__ == "__main__":
    unittest.main()
