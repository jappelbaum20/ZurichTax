"""G6: "Confirm for N" on every backend, with a fictional household."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import yearly_confirmation as yc  # noqa: E402
from tools.storage import LocalBackend, MemoryBackend, NotionBackend, StorageError  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402

FLAGS = dict(civil_status_dec31="married", married_during_year=False, church_membership=False,
             supported_persons=False, childcare=False, quellensteuer=False, foreign_accounts=False,
             crypto=False, loans_given=False, debts=False, side_income=False, self_employment=False,
             active_business_owner=False, rental_income=False, home_tenure="rent", home_office=False,
             alimony=False, owned_property=False, moved_during_year=False, cross_border_move=False,
             pillar_2_buyin=False, inheritance_gift=False, education=False,
             date_of_birth="01.01.1980", nationality="Switzerland", residence_permit="swiss_citizen")


def item(item_id, kind, label, **extra):
    rec = {"id": f"{item_id}@v1", "item_id": item_id, "version": 1, "kind": kind, "label": label,
           "valid_from_year": 2024, "ended_year": None, "last_confirmed_year": 2025, "supersedes": None}
    rec.update(extra)
    return rec


def household(vault):
    vault.create_vault("Fictional vault")
    for rec in (
        item("alex", "person", "Alex Muster (fictional)", details=FLAGS, identifier_name="AHV number",
             identifier_choice="masked", identifier_value="756.0000.0000.00"),
        item("sam", "person", "Sam Muster (fictional)"),
        item("mia", "child", "Mia Muster (fictional)"),
        item("home", "address", "Beispielweg 1, Zuerich",
             details={"municipality": "Zuerich", "canton": "ZH", "rooms": 4}),
        item("acme", "employer", "Acme AG (fictional)"),
        item("bank-main", "bank_account", "Main account", identifier_name="IBAN",
             identifier_choice="store", identifier_value="CH00 0000 0000 0000 1234 5"),
        item("bank-old", "bank_account", "Old savings account"),
        item("health", "insurance", "Health insurer (fictional)", details={"premium_reductions": False}),
        item("p3a", "pension", "Pillar 3a provider (fictional)", details={"pillar": "3a"}),
        item("car", "vehicle", "Small car (fictional)"),
    ):
        vault.upsert("master_data", rec)
    vault.upsert("tax_years", {"id": "2025", "tax_year": 2025, "status": "complete", "current_step": 10,
                               "total_steps": 10, "next_action": "Nothing."})


def tick_all(sheet):
    for row in sheet["rows"]:
        row["still_correct"] = True


class BackendCase:
    def make(self):  # pragma: no cover - overridden
        raise NotImplementedError

    def setUp(self):
        self.vault = self.make()
        household(self.vault)

    def test_needs_the_earlier_year(self):
        empty = self.make()
        empty.create_vault("v")
        with self.assertRaises(StorageError):
            yc.build_confirmation(empty, 2026)

    def test_list_has_every_reusable_item_and_nothing_is_ticked(self):
        sheet = yc.start_year(self.vault, 2026)
        self.assertEqual(len(sheet["rows"]), 10)
        for row in sheet["rows"]:
            self.assertFalse(row["still_correct"] or row["ended"] or row["changed"])
        alex = next(r for r in sheet["rows"] if r["item_id"] == "alex")
        self.assertIn("AHV number", alex["current"])
        again = yc.start_year(self.vault, 2026)  # starting again keeps the same list
        key = lambda rows: sorted(rows, key=lambda r: r["record_id"])
        self.assertEqual(key(again["rows"]), key(sheet["rows"]))

    def test_nothing_is_carried_silently(self):
        yc.start_year(self.vault, 2026)
        self.assertEqual(self.vault.query("answers", tax_year=2026), [])
        result = yc.apply_saved_confirmation(self.vault, 2026)  # nothing ticked
        self.assertEqual(self.vault.query("answers", tax_year=2026), [])
        self.assertEqual(len(result["ask_again_items"]), 10)
        self.assertTrue(all(v["last_confirmed_year"] == 2025 for v in self.vault.query("master_data")))

    def test_unchanged_household_is_mostly_prefilled_and_confirmable(self):
        before = yc.prefill_ratio(self.vault, 2026)
        self.assertGreaterEqual(before["ratio"], 0.70, before)
        self.assertEqual(before["asked_fresh"], ["has_prior_return", "has_carry_forward",
                                                 "carry_forward_review", "prior_year_changes"])
        sheet = yc.start_year(self.vault, 2026)
        tick_all(sheet)
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(len(result["confirmed"]), 10)
        self.assertEqual(result["ask_again_items"], [])
        self.assertGreaterEqual(result["prefill"]["ratio"], 0.70, result["prefill"])
        answers = self.vault.query("answers", tax_year=2026)
        self.assertEqual(len(answers), result["prefill"]["prefilled"])
        self.assertTrue(all(a["origin"] == "carried and confirmed" and a["master_item_id"] for a in answers))
        by_id = {a["question_id"]: a["value"] for a in answers}
        self.assertEqual(by_id["accounts"], True)
        self.assertEqual(by_id["account_details"], ["Main account", "Old savings account"])
        self.assertEqual(by_id["crypto"], False)
        self.assertTrue(all(v["last_confirmed_year"] == 2026 for v in self.vault.query("master_data")))
        self.assertEqual(len(self.vault.query("master_data")), 10)  # no new versions

    def test_address_change_and_closed_account(self):
        sheet = yc.start_year(self.vault, 2026)
        tick_all(sheet)
        for row in sheet["rows"]:
            if row["item_id"] == "home":
                row["still_correct"] = False
                row["changed"] = {"label": "Neuweg 7, Winterthur", "details": {
                    "municipality": "Winterthur", "canton": "ZH", "rooms": 3}}
            if row["item_id"] == "bank-old":
                row["still_correct"] = False
                row["ended"] = True
            if row["item_id"] == "car":
                row["still_correct"] = False       # not answered: must be asked again
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual((result["changed"], result["ended"], result["ask_again_items"]),
                         (["home"], ["bank-old"], ["car"]))
        old, new = self.vault.master_versions("home")
        self.assertEqual(old["label"], "Beispielweg 1, Zuerich")      # old version kept
        self.assertEqual((new["label"], new["valid_from_year"], new["supersedes"]), ("Neuweg 7, Winterthur", 2026, old["id"]))
        self.assertEqual(self.vault.master_versions("bank-old")[0]["ended_year"], 2026)
        self.assertNotIn("bank-old", [r["item_id"] for r in self.vault.master_data_for_year(2027)])
        self.assertIn("bank-old", [r["item_id"] for r in self.vault.master_data_for_year(2026)])
        answers = {a["question_id"]: a for a in self.vault.query("answers", tax_year=2026)}
        self.assertEqual(answers["residence_address"]["origin"], "changed")
        self.assertEqual(answers["residence_address"]["value"], "Neuweg 7, Winterthur")
        self.assertEqual(answers["municipality_dec31"]["value"], "Winterthur")
        self.assertEqual(answers["account_details"]["origin"], "changed")
        self.assertEqual(answers["account_details"]["value"], ["Main account"])
        self.assertNotIn("vehicles", answers)                         # unticked car: asked again
        self.assertIn("vehicles", result["questions_to_ask_again"])
        self.assertEqual(self.vault.master_versions("car")[0]["last_confirmed_year"], 2025)
        again = yc.apply_saved_confirmation(self.vault, 2026)          # reading it twice changes nothing
        self.assertEqual(len(self.vault.master_versions("home")), 2)
        self.assertEqual(again["answers_written"], [])

    def test_text_change_replaces_the_name(self):
        sheet = yc.start_year(self.vault, 2026)
        next(r for r in sheet["rows"] if r["item_id"] == "acme").update(changed="Beta AG (fictional)")
        self.vault.save_confirmation_sheet(sheet)
        yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(self.vault.master_versions("acme")[-1]["label"], "Beta AG (fictional)")
        self.assertEqual(len(self.vault.master_versions("acme")), 2)


class MemoryTests(BackendCase, unittest.TestCase):
    def make(self):
        return MemoryBackend()


class LocalTests(BackendCase, unittest.TestCase):
    def make(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return LocalBackend(Path(temp.name) / "vault")


class NotionTests(BackendCase, unittest.TestCase):
    def make(self):
        self.fake = FakeNotion()
        return NotionBackend(self.fake)

    def test_confirm_view_and_checkbox_edits_in_notion_are_read_back(self):
        sheet = yc.start_year(self.vault, 2026)
        names = [v["name"] for d in self.fake.databases.values() for v in d["views"]]
        self.assertIn("Confirm for 2026", names)
        # The taxpayer edits the table in Notion: ticks one row, changes one, ends one.
        rows = {r["properties"]["Item ID"]: r for r in self.fake.rows.values() if r["properties"].get("Confirm year") == 2026}
        self.assertEqual(len(rows), 10)
        rows["alex"]["properties"]["Still correct"] = True
        rows["home"]["properties"]["Changed value"] = "Neuweg 7, Winterthur"
        rows["bank-old"]["properties"]["Ended"] = True
        result = yc.apply_saved_confirmation(NotionBackend(self.fake), 2026)
        self.assertEqual((result["confirmed"], result["changed"], result["ended"]), (["alex"], ["home"], ["bank-old"]))
        self.assertEqual(len(result["ask_again_items"]), 7)


class MappingTests(unittest.TestCase):
    def test_mapped_ids_exist_in_the_intake_bank(self):
        vault = MemoryBackend()
        household(vault)
        report = yc.prefill_ratio(vault, 2026)
        self.assertEqual(report["unknown_mapped_ids"], [])

    def test_a_household_with_nothing_on_file_gets_no_prefill(self):
        self.assertEqual(yc.prefill_report({})["prefilled"], 0)


if __name__ == "__main__":
    unittest.main()
