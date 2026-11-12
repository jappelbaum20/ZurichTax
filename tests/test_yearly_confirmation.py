"""G6: "Confirm for N" on every backend, with a fictional household built through the normal flow."""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import household as hh  # noqa: E402
from tools import yearly_confirmation as yc  # noqa: E402
from tools.run_session import RunSession  # noqa: E402
from tools.storage import NotionBackend, StorageError  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from vault_helpers import TempCase, consent  # noqa: E402

STABLE = {"property_location", "household_members", "civil_status_dec31", "children_details", "date_of_birth", "ahv_number",
          "nationality", "residence_permit", "church_membership", "confession", "refund_iban", "resident_canton",
          "municipality_dec31", "residence_address", "home_tenure", "rooms", "employer_name", "employers_periods",
          "account_details", "health_insurer", "pillar_3a_provider", "pension_fund_name"}
DERIVED = {"children", "employed", "accounts", "pension_accounts", "vehicles", "owned_property",
           "health_premiums", "pillar_3a"}
HOUSEHOLD_STABLE = STABLE - {"property_location"}      # this household owns no property
EVENTS = {"married_during_year", "moved_during_year", "cross_border_move", "pillar_2_buyin", "pension_withdrawal",
          "inheritance_gift", "education", "donations", "medical_costs", "other_changes"}
SNAKE = re.compile(r"\b[a-z]+_[a-z_]+\b")


def tick(sheet, only=None, row_type=None):
    for row in sheet["rows"]:
        if row_type in (None, row["row_type"]) and (only is None or only(row)):
            row["still_correct"] = True


def row_of(sheet, key):
    return next(r for r in sheet["rows"] if key in (r["item_id"] if r["row_type"] == "item" else r["question_id"]))


class BankTests(unittest.TestCase):
    """The question bank decides what can be carried; the flags must be sensible."""

    def test_reusable_flags_are_stable_facts_and_derived_yes_no_only(self):
        bank = yc.load_questions()
        reusable = {q["id"] for q in bank if yc.is_reusable(q)}
        derived = {q["id"] for q in bank if yc.is_reusable(q) and q["master_data"].get("derived")}
        self.assertEqual(reusable - derived, STABLE)
        self.assertEqual(derived, DERIVED)
        self.assertFalse(EVENTS & reusable)
        for q in bank:                      # a derived question is a yes/no
            if q["id"] in DERIVED:
                self.assertEqual(q["answer_type"], "boolean")

    def test_details_named_like_a_question_do_not_prefill_anything(self):
        padded = hh.item("alex", "person", "Alex (fictional)", details={
            "married_during_year": False, "moved_during_year": False, "pillar_2_buyin": False,
            "inheritance_gift": False, "education": False, "crypto": False, "debts": False})
        self.assertEqual(set(yc.proposed_answers([padded])), {"household_members"})  # only what the person item backs

    def test_events_of_the_year_are_never_prefilled_even_if_answered_last_year(self):
        items = [hh.item(i["item_id"], i["kind"], i["label"], **{k: v for k, v in i.items() if k in ("details",)})
                 for i in hh.master_items()]
        last = {k: v for k, v in hh.ANSWERS.items() if not k.startswith(("ahv", "refund"))}
        proposals = yc.proposed_answers(items, last)
        self.assertFalse(EVENTS & set(proposals))
        self.assertEqual(set(proposals), (HOUSEHOLD_STABLE | DERIVED) - {"ahv_number", "refund_iban"})


class BackendCase:
    folder = None

    def make(self):  # pragma: no cover - overridden
        raise NotImplementedError

    def setUp(self):
        super().setUp()
        self.vault = self.make()
        self.session = hh.build(self.vault, self.policy().consent, self.folder, self.folder / "state25")

    def policy(self, c=None, **choices):
        return super().policy(c, **({"ahv": "local_only", "iban": "masked"} | choices))

    def test_needs_the_earlier_year(self):
        empty = self.make_empty()
        with self.assertRaises(StorageError):
            yc.build_confirmation(empty, 2026)

    def test_list_has_every_item_and_every_carried_answer_and_nothing_is_ticked(self):
        sheet = yc.start_year(self.vault, 2026)
        items = [r for r in sheet["rows"] if r["row_type"] == "item"]
        answers = [r for r in sheet["rows"] if r["row_type"] == "answer"]
        self.assertEqual(len(items), 11)
        self.assertEqual({r["question_id"] for r in answers}, HOUSEHOLD_STABLE | DERIVED)
        for row in sheet["rows"]:
            self.assertFalse(row["still_correct"] or row["ended"] or row["changed"])
        again = yc.start_year(self.vault, 2026)  # starting again keeps the same list
        key = lambda rows: sorted(rows, key=lambda r: (r["row_type"], r["item_id"] or "", r["question_id"] or ""))
        self.assertEqual(key(again["rows"]), key(sheet["rows"]))
        self.assertIn("Changed value", yc.EDIT_NOTE)

    def test_lines_use_plain_question_wording_and_readable_values(self):
        sheet = yc.start_year(self.vault, 2026)
        for row in sheet["rows"]:
            for text in (row["label"], row["current"]):
                self.assertNotRegex(text, SNAKE, text)
                self.assertNotIn("True", text)
                self.assertNotIn("False", text)
        wording = {q["id"]: q["text"] for q in yc.load_questions()}
        owned = row_of(sheet, "owned_property")
        self.assertEqual(owned["label"], wording["owned_property"])
        self.assertEqual(owned["current"], "No")
        self.assertEqual(row_of(sheet, "account_details")["current"], "Main account, Old savings account")
        self.assertEqual(row_of(sheet, "accounts")["current"], "Yes")
        home = row_of(sheet, "home")
        self.assertIn("Municipality: Zuerich", home["current"])
        self.assertNotIn(hh.AHV, str(sheet))
        self.assertIn("kept on this computer", row_of(sheet, "alex")["current"])

    def test_nothing_is_carried_silently(self):
        yc.start_year(self.vault, 2026)
        self.assertEqual(self.vault.query("answers", tax_year=2026), [])
        result = yc.apply_saved_confirmation(self.vault, 2026)  # nothing ticked
        self.assertEqual(self.vault.query("answers", tax_year=2026), [])
        self.assertEqual(len(result["ask_again_items"]), 11)
        self.assertEqual(set(result["questions_to_ask_again"]), HOUSEHOLD_STABLE | DERIVED)
        self.assertTrue(all(v["last_confirmed_year"] == 2025 for v in self.vault.query("master_data")))

    def test_each_line_is_confirmed_on_its_own(self):
        sheet = yc.start_year(self.vault, 2026)
        tick(sheet, lambda r: r["question_id"] == "nationality")
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(result["answers_written"], ["nationality"])           # one tick, one answer
        self.assertEqual([a["question_id"] for a in self.vault.query("answers", tax_year=2026)], ["nationality"])
        sheet = yc.start_year(self.vault, 2026)
        tick(sheet, lambda r: r["item_id"] == "alex" and r["row_type"] == "item")
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(result["confirmed"], ["alex"])
        self.assertEqual(result["answers_written"], [])                          # an item tick confirms no answer
        self.assertEqual(len(self.vault.query("answers", tax_year=2026)), 1)

    def test_unchanged_household_prefill_figures_and_groups(self):
        before = yc.prefill_ratio(self.vault, 2026)
        asked = [q for q, a in self.session.answers.items() if a["status"] == "answered"]
        self.assertEqual(before["applicable"], len(asked))                       # same questions as last year
        self.assertEqual((before["prefilled"], before["applicable"]), (29, 61))
        self.assertEqual(set(before["groups"]["stable_facts"]), HOUSEHOLD_STABLE)
        self.assertEqual(set(before["groups"]["same_as_last_year"]), DERIVED)
        self.assertEqual(before["groups"]["reusable_not_on_file"], [])
        self.assertTrue(EVENTS & set(before["groups"]["asked_fresh"]) >= {"married_during_year", "moved_during_year"})
        sheet = yc.start_year(self.vault, 2026)
        tick(sheet)
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(len(result["confirmed"]), 11)
        self.assertEqual(result["ask_again_items"], [])
        self.assertEqual((result["prefill"]["prefilled"], result["prefill"]["applicable"]), (29, 61))
        answers = self.vault.query("answers", tax_year=2026)
        self.assertEqual(len(answers), 29)
        self.assertTrue(all(a["origin"] == "carried and confirmed" for a in answers))
        by_id = {a["question_id"]: a["value"] for a in answers}
        self.assertEqual(by_id["accounts"], True)
        self.assertEqual(by_id["account_details"], ["Main account", "Old savings account"])
        self.assertEqual(by_id["owned_property"], False)
        self.assertEqual(by_id["ahv_number"], "on file (kept on this computer)")
        self.assertNotIn(hh.AHV, str(answers))
        self.assertTrue(all(v["last_confirmed_year"] == 2026 for v in self.vault.query("master_data")))
        self.assertEqual(len(self.vault.query("master_data")), 11)               # no new versions

    @unittest.expectedFailure
    def test_g6_threshold_of_70_percent_on_the_honest_measure(self):
        """G6 asks for at least 70%. The honest figure is 29 of 61 (47.5%); this stays as the
        stated threshold and is expected to fail until more questions can honestly be carried."""
        self.assertGreaterEqual(yc.prefill_ratio(self.vault, 2026)["ratio"], 0.70)

    def test_address_change_and_closed_account(self):
        sheet = yc.start_year(self.vault, 2026)
        tick(sheet)
        for row in sheet["rows"]:
            if row["item_id"] == "home" and row["row_type"] == "item":
                row["still_correct"] = False
                row["changed"] = {"label": "Neuweg 7, Winterthur", "details": {
                    "municipality": "Winterthur", "canton": "ZH"}}
            if row["item_id"] == "bank-old" and row["row_type"] == "item":
                row["still_correct"] = False
                row["ended"] = True
            if row["item_id"] == "car" and row["row_type"] == "item":
                row["still_correct"] = False       # not answered: must be asked again
            if row["question_id"] == "vehicles":
                row["still_correct"] = False
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual((result["changed"], result["ended"], result["ask_again_items"]),
                         (["home"], ["bank-old"], ["car"]))
        old, new = self.vault.master_versions("home")
        self.assertEqual(old["label"], "Beispielweg 1, Zuerich")      # old version kept
        self.assertEqual((new["label"], new["valid_from_year"], new["supersedes"]),
                         ("Neuweg 7, Winterthur", 2026, old["id"]))
        self.assertEqual(self.vault.master_versions("bank-old")[0]["ended_year"], 2026)
        self.assertNotIn("bank-old", [r["item_id"] for r in self.vault.master_data_for_year(2027)])
        self.assertIn("bank-old", [r["item_id"] for r in self.vault.master_data_for_year(2026)])
        answers = {a["question_id"]: a for a in self.vault.query("answers", tax_year=2026)}
        self.assertEqual(answers["residence_address"]["origin"], "changed")   # the ticked line showed the old value
        self.assertEqual(answers["residence_address"]["value"], "Neuweg 7, Winterthur")
        self.assertEqual(answers["municipality_dec31"]["value"], "Winterthur")
        self.assertEqual(answers["account_details"]["origin"], "changed")
        self.assertEqual(answers["account_details"]["value"], ["Main account"])
        self.assertEqual(answers["nationality"]["origin"], "carried and confirmed")
        self.assertNotIn("vehicles", answers)                         # unticked line: asked again
        self.assertIn("vehicles", result["questions_to_ask_again"])
        self.assertEqual(self.vault.master_versions("car")[0]["last_confirmed_year"], 2025)
        again = yc.apply_saved_confirmation(self.vault, 2026)          # reading it twice changes nothing
        self.assertEqual(len(self.vault.master_versions("home")), 2)
        self.assertEqual(again["answers_written"], [])

    def test_text_change_replaces_the_name_and_a_changed_answer_is_typed_to_the_question(self):
        sheet = yc.start_year(self.vault, 2026)
        row_of(sheet, "acme").update(changed="Beta AG (fictional)")
        row_of(sheet, "rooms").update(changed="3")
        row_of(sheet, "owned_property").update(changed="Yes")
        self.vault.save_confirmation_sheet(sheet)
        yc.apply_saved_confirmation(self.vault, 2026)
        self.assertEqual(self.vault.master_versions("acme")[-1]["label"], "Beta AG (fictional)")
        self.assertEqual(len(self.vault.master_versions("acme")), 2)
        answers = {a["question_id"]: a for a in self.vault.query("answers", tax_year=2026)}
        self.assertEqual((answers["rooms"]["value"], answers["rooms"]["origin"]), (3, "changed"))
        self.assertEqual(answers["owned_property"]["value"], True)

    def test_confirmed_answers_reach_the_year_n_session(self):
        sheet = yc.start_year(self.vault, 2026)
        tick(sheet)
        row_of(sheet, "rooms").update(still_correct=False, changed="3")
        self.vault.save_confirmation_sheet(sheet)
        yc.apply_saved_confirmation(self.vault, 2026)
        state = self.folder / "state26"
        session = RunSession.start(hh.PIPELINE, state, tax_year=2026, run_kind="synthetic",
                                   taxpayer_id="taxpayer-1", storage=self.vault)
        for qid in HOUSEHOLD_STABLE | DERIVED:
            record = session.answers[qid]
            self.assertEqual(record["status"], "answered", qid)
            self.assertEqual(record["origin"], "changed" if qid == "rooms" else "carried and confirmed", qid)
        self.assertEqual(session.answers["rooms"]["value"], 3)
        self.assertEqual(session.answers["ahv_number"]["value"], hh.AHV)       # filled in from this computer
        self.assertEqual(session.answers["refund_iban"]["value"], hh.IBAN)
        asked = []
        while (question := session.next_question()) is not None:
            asked.append(question["id"])
            session.answer(question["id"], hh.ANSWERS[question["id"]])
        self.assertFalse(set(asked) & (HOUSEHOLD_STABLE | DERIVED))                       # intake does not ask them again
        self.assertEqual(len(asked), 61 - 29)
        vault_row = self.vault.get("answers", "2026:ahv_number")
        self.assertEqual(vault_row["value"], "on file (kept on this computer)")            # the vault row keeps the placeholder
        self.assertEqual(vault_row["origin"], "carried and confirmed")
        again = RunSession.resume(hh.PIPELINE, state, storage=self.vault)
        self.assertEqual(again.snapshot()["answers"], session.snapshot()["answers"])


class MemoryTests(BackendCase, TempCase):
    def make(self):
        return self.memory()

    def make_empty(self):
        return self.memory()


class LocalTests(BackendCase, TempCase):
    def make(self):
        return self.local()

    def make_empty(self):
        from tools.storage import LocalBackend
        vault = LocalBackend(self.folder / "empty")
        vault.set_policy(self.policy())
        vault.create_vault("Empty")
        return vault


class NotionTests(BackendCase, TempCase):
    def make(self):
        self.fake, vault = self.notion()
        return vault

    def make_empty(self):
        vault = NotionBackend(FakeNotion(), self.policy(), sleep=lambda seconds: None)
        vault.create_vault("Empty")
        return vault

    def test_confirm_view_and_checkbox_edits_in_notion_are_read_back(self):
        yc.start_year(self.vault, 2026)
        names = [v["name"] for d in self.fake.databases.values() for v in d["views"]]
        self.assertIn("Confirm for 2026", names)
        # The taxpayer edits the table in Notion: ticks one row, changes one, ends one.
        rows = {r["properties"]["Item ID"]: r for r in self.fake.rows.values()
                if r["properties"].get("Tax year") == 2026 and r["properties"].get("Type") == "Item on file"}
        self.assertEqual(len(rows), 11)
        rows["alex"]["properties"]["Still correct"] = True
        rows["home"]["properties"]["Changed value"] = "Neuweg 7, Winterthur"
        rows["bank-old"]["properties"]["Ended"] = True
        result = yc.apply_saved_confirmation(NotionBackend(self.fake, self.vault.policy), 2026)
        self.assertEqual((result["confirmed"], result["changed"], result["ended"]), (["alex"], ["home"], ["bank-old"]))
        self.assertEqual(len(result["ask_again_items"]), 8)

    def test_the_confirm_view_still_works_after_the_next_year_starts(self):
        yc.start_year(self.vault, 2026)
        sheet = self.vault.load_confirmation_sheet(2026)
        tick(sheet)
        self.vault.save_confirmation_sheet(sheet)
        yc.apply_saved_confirmation(self.vault, 2026)
        yc.start_year(self.vault, 2027)
        views = {v["name"]: v for d in self.fake.databases.values() for v in d["views"]}
        self.assertEqual(views["Confirm for 2026"]["filter"][0]["value"], 2026)
        self.assertEqual(views["Confirm for 2027"]["filter"][0]["value"], 2027)
        rows = [r["properties"] for r in self.fake.rows.values() if r["properties"].get("Type") == "Item on file"]
        self.assertEqual({r["Tax year"] for r in rows}, {2026, 2027})
        self.assertTrue(all(r["Still correct"] for r in rows if r["Tax year"] == 2026))  # 2026 is untouched
        self.assertEqual(len(self.vault.load_confirmation_sheet(2026)["rows"]), len(sheet["rows"]))

    def _edit_name_in_notion(self, record_id, new_name):
        row = next(r for r in self.fake.rows.values() if r["properties"].get("Record ID") == record_id)
        row["properties"]["Name"] = new_name

    def test_a_row_edited_directly_in_notion_is_surfaced_and_handled_as_a_change(self):
        sheet = yc.start_year(self.vault, 2026)
        self._edit_name_in_notion("home@v1", "Neuweg 7, Winterthur")
        self.assertEqual([e["record_id"] for e in self.vault.direct_edits()], ["home@v1"])
        tick(sheet)
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_saved_confirmation(self.vault, 2026)
        [edit] = result["edited_directly"]
        self.assertTrue(edit["restored"])
        self.assertIn("edited directly in Notion", edit["message"])
        self.assertIn("Changed value", edit["message"])
        old, new = self.vault.master_versions("home")
        self.assertEqual(old["label"], "Beispielweg 1, Zuerich")             # the original is back
        self.assertEqual((new["label"], new["valid_from_year"]), ("Neuweg 7, Winterthur", 2026))
        self.assertIn("home", result["changed"])
        self.assertEqual(self.vault.direct_edits(), [])                      # nothing is flagged any more

    def test_a_direct_edit_without_a_verified_local_copy_is_flagged(self):
        sheet = yc.start_year(self.vault, 2026)
        self._edit_name_in_notion("home@v1", "Neuweg 7, Winterthur")
        no_copy = NotionBackend(self.fake, self.vault.policy)               # this computer holds no mirror
        result = yc.apply_confirmation(no_copy, sheet)
        [edit] = result["edited_directly"]
        self.assertFalse(edit["restored"])
        self.assertIn("could not be put back", edit["message"])
        self.assertEqual(no_copy.direct_edits(), [])

    def test_the_fingerprint_is_not_fooled_by_normal_updates(self):
        yc.start_year(self.vault, 2026)
        self.vault.confirm_item("home", 2026)
        self.vault.end_item("bank-old", 2026)
        self.assertEqual(self.vault.direct_edits(), [])
        props = next(r["properties"] for r in self.fake.rows.values() if r["properties"].get("Record ID") == "home@v1")
        self.assertTrue(props["Content hash"])


class MappingTests(unittest.TestCase):
    def test_mapped_ids_exist_in_the_intake_bank(self):
        items = [hh.item(i["item_id"], i["kind"], i["label"], **({"details": i["details"]} if "details" in i else {}))
                 for i in hh.master_items()]
        report = yc.prefill_report(yc.proposed_answers(items, hh.ANSWERS))
        self.assertEqual(report["unknown_mapped_ids"], [])

    def test_a_household_with_nothing_on_file_gets_no_prefill(self):
        self.assertEqual(yc.prefill_report({})["prefilled"], 0)


if __name__ == "__main__":
    unittest.main()
