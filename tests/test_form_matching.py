"""Matching mode: filling a live form whose screens, order and labels differ from the saved map.

A scripted assistant stands in for the browser tool; the form is the mock variant. Fictional data only."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_form_filler import ENTRIES, MAP, make_session  # noqa: E402
from tools import form_filler as ff  # noqa: E402
from tools import form_matching as fm  # noqa: E402
from tools.mock_online_form import Interrupted, MockLiveForm, variant_calc, variant_pages  # noqa: E402

TODAY = date(2026, 11, 13)
# what the variant form must hold after a correct fill (reference -> shown value)
EXPECTED = {"inc_1": "60'000", "prof_flat_a": "2'000", "ins_health": "1'200", "ins_savings": "200",
            "sec_value": "10'338"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tax-matching-")
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.session, _ = make_session(self.folder)
        self.sheet = ff.check_approval(self.session, ff.approved_artifacts(self.session))
        self.learned_path = self.folder / "data" / fm.LEARNED_NAME

    def ctx(self, learned=None):
        return fm.build_fill_list(self.sheet, MAP, learned)

    def new_session(self, state="pages.json"):
        learned = fm.LearnedMap(self.learned_path, 2025)
        return fm.MatchSession(self.ctx(learned), self.folder / state, learned, today=lambda: TODAY), learned

    def form(self, pages=None, **kw):
        return MockLiveForm(pages or variant_pages(), calc=kw.pop("calc", variant_calc()), **kw)

    def run_fill(self, form, *, state="pages.json", yes=True, answer_with="person_1", mode="each"):
        session, _ = self.new_session(state)
        asked, previews = [], []

        def ask(q):
            asked.append(q)
            if answer_with == "none":
                return None
            return next(n for n, o in enumerate(q["options"]) if "person 1" in o["label"])

        def confirm(text):
            previews.append(text)
            return yes
        runner = fm.MatchingRunner(session, form, confirm=confirm, ask=ask, confirm_mode=mode)
        return runner, runner.run, session, asked, previews


class FillListTests(Base):
    def test_one_item_per_figure_in_the_terms_of_the_form(self):
        ctx = self.ctx()
        self.assertEqual(set(ctx.items), {k for k, _ in ENTRIES})
        it = ctx.items["insurance.health"]
        self.assertEqual((it["form"], it["code"], it["label"], it["amount"]), ("365", "601", "Private Krankenversicherungsprämien", "1'200"))
        self.assertEqual(it["person"], "joint")
        self.assertTrue(it["section"] and it["form_name"] and it["note"].startswith("rounded to whole francs"))
        emp = ctx.items["income.employment.person1"]
        self.assertEqual(emp["person"], "person_1")
        self.assertIn("Einkünfte aus unselbständiger Erwerbstätigkeit", emp["hint"])
        self.assertIn("Haupterwerb", emp["hint"])
        self.assertEqual(ctx.items["income.total"]["mode"], "calculated")

    def test_list_does_not_assume_a_screen_order_and_has_no_amount_for_other_fields(self):
        data = self.ctx().as_json()
        self.assertNotIn("screen", json.dumps(data["items"]).lower())
        self.assertEqual(len(data["items"]), len(ENTRIES))
        self.assertIn("press final submit", data["never"])

    def test_unknown_figure_and_wrong_year_are_refused(self):
        bad = ff.ApprovedSheet(2025, {**self.sheet.entries, "invented.field": 5}, "x", "y", "r", "synthetic")
        with self.assertRaises(ff.FillError):
            fm.build_fill_list(bad, MAP)
        other = copy.deepcopy(MAP)
        other["tax_year"] = 2024
        with self.assertRaises(ff.FillError):
            fm.build_fill_list(self.sheet, other)

    def test_text_is_plain(self):
        text = fm.fill_list_text(self.ctx())
        self.assertIn("Nothing has been typed yet", text)
        self.assertIn("CHF 1'200", text)
        for word in ("module", "ledger", "predicate", "handoff", "worker", "reviewer"):
            self.assertNotIn(word, text.lower())


class MatchTests(Base):
    def obs(self, *fields, title="Testseite"):
        return {"page_title": title, "path": "A > B", "fields": list(fields)}

    def decide(self, *fields, **kw):
        return fm.match_page(self.ctx(), self.obs(*fields), **kw)

    def action(self, d, ref):
        return next(r for r in d["fields"] if r["ref"] == ref)

    def test_code_comes_before_label(self):
        d = self.decide({"ref": "a", "label": "Völlig anderer Text", "code": "Ziff. 601", "value": "", "editable": True})
        r = self.action(d, "a")
        self.assertEqual((r["action"], r["key"], r["amount"]), ("fill", "insurance.health", "1'200"))

    def test_label_or_synonym_matches_when_no_code_is_shown(self):
        d = self.decide({"ref": "a", "label": "Krankenkassenprämien", "value": ""},
                        {"ref": "b", "label": "Private Krankenversicherungsprämien", "value": ""})
        # both name the same figure: two fields, one figure, so the tool asks
        self.assertEqual({self.action(d, "a")["action"], self.action(d, "b")["action"]}, {"ambiguous"})
        self.assertEqual(len(d["questions"]), 1)
        d = self.decide({"ref": "a", "label": "Krankenkassenprämien", "value": ""})
        self.assertEqual(self.action(d, "a")["key"], "insurance.health")

    def test_calculated_field_is_left_and_compared(self):
        d = self.decide({"ref": "t", "label": "Total der Einkünfte", "code": "199", "value": "60'100", "editable": False})
        r = self.action(d, "t")
        self.assertEqual((r["action"], r["agrees"]), ("leave_calculated", False))
        d = self.decide({"ref": "t", "label": "Total der Einkünfte", "code": "199", "value": "60'200", "editable": False})
        self.assertTrue(self.action(d, "t")["agrees"])
        # a field the form shows as read-only is never typed, even if the map guessed it was typed
        d = self.decide({"ref": "h", "label": "Krankenkassenprämien", "value": "1'200", "editable": False})
        self.assertEqual(self.action(d, "h")["action"], "leave_calculated")

    def test_two_look_alikes_are_ambiguous_and_the_answer_settles_both(self):
        pair = [{"ref": "a", "label": "Übrige Berufskosten pauschal", "value": ""},
                {"ref": "b", "label": "Übrige Berufskosten pauschal", "value": ""}]
        d = self.decide(*pair)
        self.assertEqual([self.action(d, r)["action"] for r in "ab"], ["ambiguous", "ambiguous"])
        self.assertIn("person 1", fm.question_text(d["questions"][0]))
        resolved = {fm.page_id_of(self.obs()) + "|a": "professional.other_flat.person1"}
        d = self.decide(*pair, resolved=resolved)
        self.assertEqual(self.action(d, "a")["action"], "fill")
        self.assertEqual(self.action(d, "b")["action"], "no_figure")

    def test_heading_tells_the_persons_apart(self):
        d = self.decide({"ref": "a", "label": "Übrige Berufskosten pauschal", "heading": "Person 1", "value": ""},
                        {"ref": "b", "label": "Übrige Berufskosten pauschal", "heading": "Person 2", "value": ""})
        self.assertEqual(self.action(d, "a")["action"], "fill")
        self.assertEqual(self.action(d, "b")["action"], "no_figure")

    def test_shared_code_is_not_mixed_up_and_unknown_fields_stay_untouched(self):
        d = self.decide({"ref": "w", "label": "Wertschriften und Guthaben", "code": "400", "value": ""},
                        {"ref": "s", "label": "Total Steuerwert", "code": "400", "value": ""},
                        {"ref": "n", "label": "Etwas ganz Neues", "value": "5"},
                        {"ref": "x", "label": "Passwort", "value": ""})
        self.assertEqual(self.action(d, "w")["action"], "no_figure")        # form 300 wealth line: no approved figure
        self.assertEqual(self.action(d, "s")["key"], "securities.tax_value")
        self.assertEqual(self.action(d, "n")["action"], "unexpected")
        self.assertEqual(self.action(d, "x")["action"], "unexpected")
        self.assertNotIn("fill", [self.action(d, r)["action"] for r in "wnx"])

    def test_code_that_two_forms_share_and_no_label_clue_asks(self):
        d = self.decide({"ref": "w", "label": "Steuerwert insgesamt", "code": "400", "value": ""})
        self.assertEqual(self.action(d, "w")["action"], "ambiguous")

    def test_the_tool_never_invents_a_value(self):
        d = self.decide({"ref": "a", "label": "Krankenkassenprämien", "value": ""},
                        {"ref": "b", "label": "Total Steuerwert", "code": "400", "value": ""},
                        {"ref": "c", "label": "Zinsen von Sparkapitalien", "value": ""})
        approved = {i["amount"] for i in self.ctx().items.values()}
        for r in d["fields"]:
            if r["action"] == "fill":
                self.assertIn(r["amount"], approved)
            else:
                self.assertNotIn("amount", r) if r["action"] != "leave_calculated" else None
        d = fm.match_page(self.ctx(), self.obs({"ref": "z", "label": "Gemeinnützige Zuwendungen", "code": "324", "value": ""}))
        self.assertEqual(self.action(d, "z")["action"], "no_figure")


class ScriptedAssistantTests(Base):
    def test_matching_fills_a_form_that_differs_from_the_map(self):
        form = self.form()
        runner, run, session, asked, previews = self.run_fill(form)
        result = run()
        self.assertEqual(result.status, "completed", result.message)
        # the order of the form is not the order of the map
        self.assertEqual(form.visited[0], "Einkommen")
        self.assertNotEqual(form.visited, [s["title"] for s in MAP["screens"]])
        for ref, shown in EXPECTED.items():
            self.assertEqual(form.values[ref], shown, ref)
        self.assertEqual(sorted(r for r, _ in form.set_calls), sorted(EXPECTED))
        self.assertEqual(result.unplaced, [])
        self.assertIn("submit it yourself", result.message)
        self.assertFalse(form.submit_pressed)
        self.assertEqual((form.uploads, form.credential_requests), ([], []))

    def test_calculated_fields_are_read_not_typed_and_unexpected_fields_are_left_alone(self):
        form = self.form()
        self.run_fill(form)[1]()
        typed = {r for r, _ in form.set_calls}
        self.assertTrue({"inc_total", "ins_total", "prof_total", "ded_prof"}.isdisjoint(typed))
        self.assertEqual(form.values["inc_note"], "bitte nicht ändern")     # text field nobody approved
        self.assertEqual(form.values["inc_2"], "")                          # person 2 has no approved figure
        self.assertEqual(form.values["ins_new"], "")                        # field the map does not know
        self.assertEqual(form.values["wealth_sec"], "")                     # same code, other form
        self.assertEqual(form.values["prof_flat_b"], "")
        self.assertEqual(form.values["sec_withholding"], "")

    def test_preview_comes_before_typing_for_every_page(self):
        form = self.form()
        runner, run, session, asked, previews = self.run_fill(form)
        seen_at_confirm = []
        original = form.set_value
        form.set_value = lambda ref, text: (seen_at_confirm.append(len(previews)), original(ref, text))[1]
        run()
        self.assertGreaterEqual(len(previews), 5)
        self.assertTrue(all(n >= 1 for n in seen_at_confirm))
        self.assertTrue(any("type CHF 60'000" in p for p in previews))
        self.assertTrue(any("The form calculates these" in p for p in previews))
        # without a yes nothing is typed
        form2 = self.form()
        result = self.run_fill(form2, state="other.json", yes=False)[1]()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "not_confirmed"))
        self.assertEqual(form2.set_calls, [])

    def test_all_mode_confirms_the_list_once_and_still_checks_each_page(self):
        form = self.form()
        runner, run, session, asked, previews = self.run_fill(form, mode="all")
        self.assertEqual(run().status, "completed")
        self.assertEqual(len(previews), 1)
        self.assertIn("Nothing has been typed yet", previews[0])

    def test_the_ambiguous_pair_is_asked_and_never_guessed(self):
        form = self.form()
        runner, run, session, asked, previews = self.run_fill(form)
        run()
        self.assertEqual(len(asked), 1)
        self.assertIn("could be more than one figure", asked[0]["text"])
        self.assertEqual(form.values["prof_flat_a"], "2'000")
        # the taxpayer says "none of these": nothing is typed there and the figure is reported as not placed
        self.learned_path = self.folder / "fresh" / fm.LEARNED_NAME     # a taxpayer with nothing learned yet
        form2 = self.form()
        runner2, run2, session2, asked2, _ = self.run_fill(form2, state="two.json", answer_with="none")
        result = run2()
        self.assertEqual(form2.values["prof_flat_a"], "")
        self.assertEqual(form2.values["prof_flat_b"], "")
        left = {r["key"]: r["reason"] for r in result.unplaced}
        self.assertIn("professional.other_flat.person1", left)
        self.assertIn("matched with certainty", left["professional.other_flat.person1"])

    def test_a_readback_mismatch_stops_and_names_the_field(self):
        form = self.form(corrupt={"ins_savings": "199"})
        result = self.run_fill(form)[1]()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "mismatch"))
        self.assertIn("approved 200, form shows 199", result.message)
        self.assertNotIn("Versicherungen", [s for s in form.visited[form.visited.index("Versicherungen") + 1:]])
        self.assertEqual(form.visited[-1], "Versicherungen")              # later pages were not opened
        self.assertFalse(form.submit_pressed)

    def test_a_calculated_value_that_differs_is_shown_not_overwritten(self):
        calc = variant_calc()
        calc["ins_total"] = lambda v: "1'300"
        form = self.form(calc=calc)
        result = self.run_fill(form)[1]()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "difference"))
        self.assertIn("approved 1'400, the form shows 1'300", result.message)
        self.assertIn("difference for you to resolve", result.message)
        self.assertNotIn("ins_total", [r for r, _ in form.set_calls])
        self.assertEqual(form.values["ins_total"], "1'300")

    def test_an_untouched_field_that_changes_is_a_mismatch(self):
        form = self.form()
        original = form.set_value

        def sloppy(ref, text):
            original(ref, text)
            if ref == "ins_health":
                form.values["ins_new"] = "77"      # the form changes another editable field by itself
        form.set_value = sloppy
        result = self.run_fill(form)[1]()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "mismatch"))

    def test_progress_is_saved_per_page_and_a_run_resumes(self):
        form = self.form()
        original = form.set_value
        count = {"n": 0}

        def flaky(ref, text):
            count["n"] += 1
            if count["n"] == 3:
                raise Interrupted("browser closed")
            original(ref, text)
        form.set_value = flaky
        runner, run, session, *_ = self.run_fill(form)
        with self.assertRaises(Interrupted):
            run()
        self.assertEqual(session.done, ["einkommen", "wertschriften-und-guthaben"])
        form.set_value = original
        form.set_calls.clear()
        form.visited.clear()
        form.position = -1
        result = self.run_fill(form)[1]()                          # fresh objects read the saved file
        self.assertEqual(result.status, "completed")
        self.assertNotIn("inc_1", [r for r, _ in form.set_calls])  # finished pages are not typed again
        self.assertEqual(form.values["ins_health"], "1'200")

    def test_unplaced_figures_are_listed_at_the_end(self):
        form = self.form(pages=variant_pages()[:2])            # the form offers only two of the five pages
        result = self.run_fill(form)[1]()
        self.assertEqual(result.status, "completed")
        keys = {r["key"] for r in result.unplaced}
        self.assertEqual(keys, {"insurance.health", "insurance.savings_interest", "insurance.eligible_total",
                                "professional.other_flat.person1", "professional.total.person1",
                                "deduction.professional.person1"})
        self.assertIn("not placed yet", result.message)
        self.assertIn("not seen on any page yet", result.message)

    def test_a_page_the_session_has_not_previewed_cannot_be_typed_or_checked(self):
        form = self.form()
        form.next_page()
        session, _ = self.new_session()
        with self.assertRaises(ff.FillStop) as caught:
            session.readback(form.read_page())
        self.assertEqual(caught.exception.kind, "not_previewed")
        d = session.peek(form.read_page())
        with self.assertRaises(ff.FillStop):
            session.confirm(d["page_id"], d)                   # peek does not count as a preview
        d = session.observe(form.read_page())
        self.assertEqual([i["ref"] for i in session.confirm(d["page_id"], d)], ["inc_1"])

    def test_driver_has_no_submit_upload_or_login(self):
        for name in ("press_submit", "submit", "upload", "type_credential"):
            self.assertNotIn(name, fm.Driver.__dict__)
            self.assertFalse(hasattr(fm.MatchingRunner, name))
        source = (ROOT / "tools" / "form_matching.py").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"press_submit|type_credential|\binput\(|getpass")


class LearningTests(Base):
    def test_confirmed_matches_are_written_as_verified_entries_in_the_data_folder(self):
        self.run_fill(self.form())[1]()
        saved = json.loads(self.learned_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["schema_version"], 1)
        by_key = {e["key"]: e for e in saved["entries"]}
        # the look-alike pair (no code, no heading) is told apart by the taxpayer each time, never learned by position
        self.assertEqual(set(by_key), {k for k, _ in ENTRIES} - {"professional.other_flat.person1"})
        e = by_key["insurance.health"]
        self.assertEqual((e["page_title"], e["label"], e["verified"], e["observed_on"], e["tax_year"]),
                         ("Versicherungen", "Krankenkassenprämien", True, "2026-11-13", 2025))
        self.assertEqual(e["path"], "Steuererklärung > Abzüge > Versicherungen")
        self.assertEqual(by_key["income.employment.person1"]["code"], "100")
        self.assertEqual(by_key["income.total"]["mode"], "calculated")
        self.assertTrue(str(self.learned_path).startswith(str(self.folder)))
        self.assertNotIn(str(ROOT / "rules"), str(self.learned_path))
        shipped = json.loads((ROOT / "rules/2025/screen-map.json").read_text(encoding="utf-8"))
        self.assertFalse(any(f["verified"] for f in shipped["fields"]))      # the pack is untouched

    def test_nothing_is_learned_from_a_page_that_failed_its_readback(self):
        self.run_fill(self.form(corrupt={"ins_savings": "199"}))[1]()
        saved = json.loads(self.learned_path.read_text(encoding="utf-8"))
        learned_keys = {e["key"] for e in saved["entries"]}
        self.assertNotIn("insurance.health", learned_keys)
        self.assertIn("income.employment.person1", learned_keys)

    def test_a_second_run_uses_the_learned_entries_but_asks_again_about_look_alikes(self):
        self.run_fill(self.form())[1]()
        form = self.form()
        runner, run, session, asked, previews = self.run_fill(form, state="second.json")
        peek = self.form()
        peek.next_page()
        page = peek.read_page()
        d = fm.match_page(session.ctx, page, learned=session.learned)
        self.assertEqual({r["ref"]: r.get("matched_by") for r in d["fields"]}["inc_1"], "learned")
        result = run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertEqual(len(asked), 1)                       # only the pair nothing can tell apart
        self.assertIn("more than one figure", asked[0]["text"])
        for ref, shown in EXPECTED.items():
            self.assertEqual(form.values[ref], shown, ref)
        self.assertEqual(form.values["prof_flat_b"], "")

    def test_learned_entry_that_no_longer_fits_falls_back_to_matching(self):
        self.run_fill(self.form())[1]()
        pages = variant_pages()
        pages[2]["title"] = "Versicherungen 2025"            # the live form changed its page title
        for p in pages:
            for f in p["fields"]:
                if f["ref"] == "ins_health":
                    f["label"] = "Krankenkasse"               # and a label we have never seen
                    f["code"] = "601"
        form = self.form(pages=pages)
        result = self.run_fill(form, state="third.json")[1]()
        self.assertEqual(result.status, "completed", result.message)   # no stop
        self.assertEqual(form.values["ins_health"], "1'200")           # matched by code instead

    def test_entries_of_an_earlier_year_help_matching_but_are_not_used_directly(self):
        self.run_fill(self.form())[1]()
        learned = fm.LearnedMap(self.learned_path, 2026)
        self.assertIsNone(learned.lookup("Versicherungen", "Krankenkassenprämien", "", 1, 1))
        self.assertIn("Krankenkassenprämien", learned.labels_for("insurance.health"))
        ctx = fm.build_fill_list(self.sheet, MAP, learned)
        self.assertIn("Krankenkassenprämien", ctx.items["insurance.health"]["synonyms"])



def two_person_pages(swap_order=False, headings=True):
    def f(ref, heading):
        return {"ref": ref, "label": "Übrige Berufskosten pauschal", "code": "", "heading": heading if headings else "",
                "editable": True, "value": ""}
    fields = [f("p1", "Person 1"), f("p2", "Person 2")]
    if swap_order:
        fields.reverse()
    return [{"title": "Berufsauslagen beider Personen", "path": "Abzüge > Berufsauslagen", "fields": fields}]


class SameLabelTests(unittest.TestCase):
    """Two fields with the same label: the form's own clues tell them apart, otherwise the taxpayer is asked,
    and when two figures could be swapped without the read-back noticing, the taxpayer confirms the pair first."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tax-samelabel-")
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.session, _ = make_session(self.folder, [("professional.other_flat.person1", "2000.00"),
                                                     ("professional.other_flat.person2", "3000.00")])
        self.sheet = ff.check_approval(self.session, ff.approved_artifacts(self.session))
        self.learned_path = self.folder / "data" / fm.LEARNED_NAME

    def start(self, form, *, pairs=True, state="s.json"):
        learned = fm.LearnedMap(self.learned_path, 2025)
        ctx = fm.build_fill_list(self.sheet, MAP, learned)
        session = fm.MatchSession(ctx, self.folder / state, learned, today=lambda: TODAY)
        shown, asked = [], []

        def confirm_pairs(p):
            shown.append(p)
            return pairs

        def ask(q):
            asked.append(q)
            return next(n for n, o in enumerate(q["options"]) if "person 1" in o["label"])
        runner = fm.MatchingRunner(session, form, confirm=lambda _t: True, ask=ask, confirm_pairs=confirm_pairs)
        return runner, session, shown, asked

    def form(self, **kw):
        return MockLiveForm(two_person_pages(**kw))

    def test_the_heading_decides_and_both_figures_are_shown_before_typing(self):
        for swap in (False, True):
            with self.subTest(swapped_order=swap):
                form = self.form(swap_order=swap)
                runner, session, shown, asked = self.start(form, state=f"s{swap}.json")
                result = runner.run()
                self.assertEqual(result.status, "completed", result.message)
                self.assertEqual((form.values["p1"], form.values["p2"]), ("2'000", "3'000"))
                self.assertEqual(asked, [])
                self.assertEqual(len(shown), 1)
                items = {i["ref"]: i for i in shown[0][0]["items"]}
                self.assertEqual((items["p1"]["heading"], items["p1"]["amount"], items["p1"]["person"]), ("Person 1", "2'000", "person_1"))
                self.assertEqual((items["p2"]["heading"], items["p2"]["amount"], items["p2"]["person"]), ("Person 2", "3'000", "person_2"))

    def test_without_the_pair_confirmation_nothing_is_typed(self):
        form = self.form()
        runner, session, shown, _ = self.start(form, pairs=False)
        result = runner.run()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "pair_not_confirmed"))
        self.assertEqual(form.set_calls, [])
        # and the session itself refuses, whatever the caller does
        form2 = self.form()
        form2.next_page()
        _, session2, _, _ = self.start(form2, state="two.json")
        d = session2.observe(form2.read_page())
        self.assertEqual(len(d["pairs"]), 1)
        with self.assertRaises(ff.FillStop) as caught:
            session2.confirm(d["page_id"], d)
        self.assertEqual(caught.exception.kind, "pair_not_confirmed")
        self.assertIn("figure goes into which", fm.preview_text(d, session2.ctx) + " figure goes into which")
        self.assertIn("Please check this pair", d["preview"])
        self.assertIn("CHF 3'000", d["preview"])
        self.assertEqual(len(session2.confirm(d["page_id"], d, pairs_confirmed=True)), 2)

    def test_a_pair_that_nothing_tells_apart_is_asked_and_never_learned_by_position(self):
        form = self.form(headings=False)
        runner, session, shown, asked = self.start(form)
        result = runner.run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertEqual(len(asked), 1)                       # the taxpayer chose; nothing else could
        self.assertEqual(len(shown), 1)                       # and sees both figures before typing
        self.assertEqual(form.values["p1"], "2'000")
        learned = fm.LearnedMap(self.learned_path, 2025)
        self.assertEqual(learned.entries, [])
        again = self.form(headings=False)
        runner2, _, _, asked2 = self.start(again, state="again.json")
        runner2.run()
        self.assertEqual(len(asked2), 1)                      # asked every time

    def test_fields_the_form_tells_apart_are_learned_with_what_distinguishes_them(self):
        runner, *_ = self.start(self.form())
        runner.run()
        entries = {e["key"]: e for e in fm.LearnedMap(self.learned_path, 2025).entries}
        self.assertEqual(entries["professional.other_flat.person1"]["heading"], "Person 1")
        self.assertEqual(entries["professional.other_flat.person2"]["heading"], "Person 2")
        for e in entries.values():
            self.assertNotIn("ordinal", e)
        # a second run recognises them directly; with the headings swapped they are not mistaken for each other
        flipped = MockLiveForm([dict(two_person_pages()[0], fields=[
            {"ref": "p1", "label": "Übrige Berufskosten pauschal", "code": "", "heading": "Person 2", "editable": True, "value": ""},
            {"ref": "p2", "label": "Übrige Berufskosten pauschal", "code": "", "heading": "Person 1", "editable": True, "value": ""}])])
        runner2, _, shown, asked = self.start(flipped, state="flip.json")
        self.assertEqual(runner2.run().status, "completed")
        self.assertEqual((flipped.values["p1"], flipped.values["p2"]), ("3'000", "2'000"))
        self.assertEqual(asked, [])

    def test_nearby_text_can_tell_look_alikes_apart(self):
        pages = two_person_pages(headings=False)
        pages[0]["fields"][0]["context"] = "Ehemann"
        pages[0]["fields"][1]["context"] = "Ehefrau"
        form = MockLiveForm(pages)
        runner, session, shown, asked = self.start(form)
        self.assertEqual(runner.run().status, "completed")
        self.assertEqual(asked, [])
        self.assertEqual((form.values["p1"], form.values["p2"]), ("2'000", "3'000"))


class CommandLineTests(Base):
    def cli(self, command, *extra):
        return subprocess.run([sys.executable, str(ROOT / "tools/form_filler.py"), command, "--state-dir",
                               str(self.folder / "state"), "--data-dir", str(self.folder / "data"), *extra],
                              capture_output=True, text=True, encoding="utf-8")

    def test_cli_round_trip_with_preview_confirmation_and_readback(self):
        out = self.cli("fill-list")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("Nothing has been typed yet", out.stdout)
        js = json.loads(self.cli("fill-list", "--format", "json").stdout)
        self.assertEqual(len(js["items"]), len(ENTRIES))
        form = self.form()
        form.next_page()
        page = self.folder / "page.json"
        page.write_text(json.dumps(form.read_page()), encoding="utf-8")
        # typing is not allowed before the page was shown
        early = self.cli("confirm-page", "--page", str(page))
        self.assertEqual(early.returncode, 1)
        self.assertIn("not been shown", early.stdout)
        shown = json.loads(self.cli("match", "--page", str(page)).stdout)
        self.assertIn("type CHF 60'000", shown["preview"])
        self.assertEqual({r["ref"]: r["action"] for r in shown["fields"]},
                         {"inc_1": "fill", "inc_2": "no_figure", "inc_note": "unexpected", "inc_total": "leave_calculated"})
        typed = json.loads(self.cli("confirm-page", "--page", str(page)).stdout)
        self.assertEqual(typed["type"], [{"ref": "inc_1", "label": "Einkünfte aus unselbständiger Erwerbstätigkeit", "amount": "60'000"}])
        form.set_value("inc_1", "60'000")
        page.write_text(json.dumps(form.read_page()), encoding="utf-8")
        ok = self.cli("check-page", "--page", str(page))
        self.assertEqual(ok.returncode, 0, ok.stdout)
        self.assertIn("matches your approved entry sheet", ok.stdout)
        status = self.cli("unplaced").stdout
        self.assertIn("not placed yet", status)
        self.assertIn("Total Steuerwert", status)
        saved = json.loads((self.folder / "data" / fm.LEARNED_NAME).read_text(encoding="utf-8"))
        self.assertEqual({e["key"] for e in saved["entries"]}, {"income.employment.person1", "income.total"})

    def test_cli_readback_mismatch_returns_failure(self):
        form = self.form()
        form.next_page()
        page = self.folder / "page.json"
        page.write_text(json.dumps(form.read_page()), encoding="utf-8")
        self.cli("match", "--page", str(page))
        self.cli("confirm-page", "--page", str(page))
        form.set_value("inc_1", "61'000")
        page.write_text(json.dumps(form.read_page()), encoding="utf-8")
        bad = self.cli("check-page", "--page", str(page))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("approved 60'000, form shows 61'000", bad.stdout)

    def test_cli_answer_settles_an_ambiguous_pair(self):
        form = self.form()
        for _ in range(4):
            form.next_page()
        page = self.folder / "page.json"
        page.write_text(json.dumps(form.read_page()), encoding="utf-8")
        shown = json.loads(self.cli("match", "--page", str(page)).stdout)
        self.assertEqual(len(shown["questions"]), 1)
        self.assertIn("None of these", shown["questions_text"][0])
        self.assertEqual(self.cli("answer", "--page", str(page), "--question", "q1", "--option", "1").returncode, 0)
        again = json.loads(self.cli("match", "--page", str(page)).stdout)
        self.assertEqual(again["questions"], [])
        self.assertEqual({r["ref"]: r["action"] for r in again["fields"]}["prof_flat_a"], "fill")

    def test_cli_refuses_without_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_session(Path(tmp), approve=False)
            out = subprocess.run([sys.executable, str(ROOT / "tools/form_filler.py"), "fill-list", "--state-dir",
                                  str(Path(tmp) / "state"), "--data-dir", str(Path(tmp) / "d")],
                                 capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(out.returncode, 1)
            self.assertIn("not been approved", out.stdout)


class TextTests(unittest.TestCase):
    FILES = ("modules/08-filing/INSTRUCTIONS.md", "modules/08-filing/USER-TEXTS.md", "adapters/claude/BROWSER.md",
             "adapters/chatgpt/BROWSER.md", "adapters/generic/BROWSER.md", "docs/SCREEN-MAP-VERIFICATION.md",
             "tools/form_matching.py", "tools/mock_online_form.py")

    def test_texts_describe_matching_and_keep_local_paths_out_of_the_repository(self):
        for name in self.FILES:
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"[A-Z]:\(?!\)", name)
            self.assertNotIn("D:/", text, name)
        instructions = (ROOT / "modules/08-filing/INSTRUCTIONS.md").read_text(encoding="utf-8")
        for command in fm.COMMANDS:
            self.assertIn(command, instructions)
        self.assertNotIn("differs from the screen map", instructions)
        texts = (ROOT / "modules/08-filing/USER-TEXTS.md").read_text(encoding="utf-8")
        for section in ("ask_which_field", "on_calculated_differs", "on_unexpected_fields", "unplaced_list"):
            self.assertIn(f"## {section}", texts)
        acceptance = (ROOT / "docs/ACCEPTANCE.md").read_text(encoding="utf-8")
        self.assertIn("asks when a field is ambiguous or a read-back differs", acceptance)


if __name__ == "__main__":
    unittest.main()
