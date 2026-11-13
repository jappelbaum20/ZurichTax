"""Filling the online tax return: approval, plan, verifier, mock form, safety rules.
Fictional data only; the mock stands in for the real form."""
from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import form_filler as ff  # noqa: E402
from tools import form_matching as fm  # noqa: E402
from tools import screen_map as smap  # noqa: E402
from tools.mock_online_form import Interrupted, MockLiveForm, write_pages  # noqa: E402
from tools.pipeline_state import load_pipeline  # noqa: E402
from tools.run_session import RunSession  # noqa: E402

PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")
TAXPAYER = "taxpayer-1"
MAP = smap.load()
ENTRIES = [
    ("deduction.professional.person1", "2000.00"),   # main-deductions, calculated on the form
    ("professional.other_flat.person1", "2000.00"),  # professional, typed
    ("professional.total.person1", "2000.00"),       # professional, calculated
    ("insurance.health", "1200.40"),                 # insurance, typed, needs rounding
    ("insurance.savings_interest", "200.00"),
    ("insurance.eligible_total", "1400.00"),         # calculated
    ("income.employment.person1", "60000.00"),       # main-income
    ("income.total", "60200.00"),                    # calculated
    ("securities.tax_value", "10338.00"),
]
CALCULATED = {"deduction.professional.person1": "2'000", "professional.total.person1": "2'000",
              "insurance.eligible_total": "1'400", "income.total": "60'200"}
JARGON = ("module", "ledger", "predicate", "[pending]", "handoff", "worker", "reviewer")


def make_session(folder: Path, entries=ENTRIES, approve=True):
    sheet = folder / "entry-sheet.json"
    sheet.write_text(json.dumps({"tax_year": 2025, "entries": [{"field": k, "chf": v} for k, v in entries]}),
                     encoding="utf-8")
    other = folder / "notes.txt"
    other.write_text("fictional", encoding="utf-8")
    session = RunSession.start(PIPELINE, folder / "state", tax_year=2025, run_kind="synthetic", taxpayer_id=TAXPAYER)
    for module in PIPELINE["modules"][:8]:
        mid = module["id"]
        session.begin(mid, worker_id="w-1")
        files = {"entry-sheet.json": sheet, "notes.txt": other} if mid == "08-filing" else {"notes.txt": other}
        session.submit_for_review(mid, artifacts=files)
        session.review(mid, reviewer_id="r-1", reviewer_role="reviewer",
                       checks={c: {"verdict": "pass", "evidence": "checked"} for c in module["check_ids"]})
        if mid == "08-filing" and not approve:
            break
        if module["requires_taxpayer_approval"]:
            session.approve(mid, session.approval_for(mid))
        session.close(mid)
    return session, sheet


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="tax-filler-")
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.session, self.sheet = make_session(self.folder)
        self.approved = ff.check_approval(self.session, ff.approved_artifacts(self.session))
        self.learned = fm.LearnedMap(self.folder / "learned.json", 2025)
        self.ctx = fm.build_fill_list(self.approved, MAP, self.learned)

    def session_for(self):
        return fm.MatchSession(self.ctx, self.folder / "progress.json", self.learned)

    def runner(self, mock, *, mode="each", yes=True):
        session = self.session_for()
        return fm.MatchingRunner(session, mock, confirm=lambda _x: yes, ask=lambda _q: None,
                                 confirm_pairs=lambda _p: True, confirm_mode=mode), session

    def mock(self, **kw):
        return MockLiveForm.from_map(MAP, calculated=kw.pop("calculated", CALCULATED), **kw)


class ScreenMapTests(unittest.TestCase):
    def test_map_covers_every_paper_field_and_is_honest_about_verification(self):
        c = smap.counts(MAP)
        self.assertEqual(c["fields"], 123)
        self.assertEqual(c["verified"] + c["unverified"], 123)
        for f in MAP["fields"]:
            if f["verified"]:
                self.assertTrue(f["source"]["online_source_ids"])

    def test_verified_without_source_is_rejected(self):
        bad = copy.deepcopy(MAP)
        bad["fields"][0]["verified"] = True
        with self.assertRaises(smap.ScreenMapError):
            smap.validate(bad)

    def test_credential_like_field_is_rejected(self):
        bad = copy.deepcopy(MAP)
        bad["fields"][0]["label"] = "Zugangscode"
        with self.assertRaises(smap.ScreenMapError):
            smap.validate(bad)

    def test_missing_paper_field_and_wrong_code_are_rejected(self):
        bad = copy.deepcopy(MAP)
        bad["fields"].pop()
        with self.assertRaises(smap.ScreenMapError):
            smap.validate(bad)
        bad = copy.deepcopy(MAP)
        bad["fields"][0]["paper_id"] = "999"
        with self.assertRaises(smap.ScreenMapError):
            smap.validate(bad)

    def test_overlay_applies_only_confirmed_entries(self):
        overlay = {"fields": {"insurance.health": {"label": "Krankenkasse", "verified": True,
                                                   "online_source_ids": ["live-2026-11-12"],
                                                   "confirmed_by_taxpayer": True},
                              "insurance.life": {"label": "Leben", "confirmed_by_taxpayer": False}}}
        new = smap.apply_overlay(MAP, overlay)
        smap.validate(new)
        self.assertEqual(smap.field(new, "insurance.health")["label"], "Krankenkasse")
        self.assertTrue(smap.field(new, "insurance.health")["verified"])
        self.assertNotEqual(smap.field(new, "insurance.life")["label"], "Leben")

    def test_cli_reports_counts(self):
        out = subprocess.run([sys.executable, str(ROOT / "tools/screen_map.py")], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0)
        self.assertIn("123 fields", out.stdout)


class NumberTests(unittest.TestCase):
    def test_formats_and_parses_swiss_numbers(self):
        self.assertEqual(ff.format_amount(Decimal("60000.00")), "60'000")
        self.assertEqual(ff.format_amount(Decimal("1234.50")), "1'235")
        self.assertEqual(ff.format_amount(Decimal("-1234567")), "-1'234'567")
        self.assertEqual(ff.format_amount(Decimal("1234.5"), "none"), "1'234.50")
        for text in ("1'234", "1’234", "1 234", "CHF 1'234", "1'234.00", "1'234.-", "1234"):
            self.assertEqual(ff.parse_amount(text), Decimal(1234), text)
        for bad in ("1,234", "abc", "", "12'34x"):
            with self.assertRaises(ff.FillError):
                ff.parse_amount(bad)


class ApprovalTests(unittest.TestCase):
    def test_unapproved_sheet_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            session, _ = make_session(Path(tmp), approve=False)
            with self.assertRaises(ff.FillError):
                ff.check_approval(session, ff.approved_artifacts(session))

    def test_sheet_changed_after_approval_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            session, sheet = make_session(Path(tmp))
            arts = ff.approved_artifacts(session)
            sheet.write_text(sheet.read_text(encoding="utf-8").replace("60000.00", "61000.00"), encoding="utf-8")
            with self.assertRaises(ff.FillError):
                ff.check_approval(session, arts)

    def test_sheet_not_among_approved_files_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            session, _ = make_session(Path(tmp))
            with self.assertRaises(ff.FillError):
                ff.check_approval(session, ff.approved_artifacts(session), "other.json")

    def test_unknown_figure_has_no_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            session, _ = make_session(Path(tmp), ENTRIES + [("invented.field", "5")])
            approved = ff.check_approval(session, ff.approved_artifacts(session))
            with self.assertRaises(ff.FillError):
                fm.build_fill_list(approved, MAP)

    def test_markdown_entry_sheet_of_the_example_is_readable(self):
        year, entries = ff.load_entry_sheet(ROOT / "examples/fictional-2025/records/entry-sheet.md")
        self.assertEqual(year, 2025)
        self.assertEqual(entries["income.employment.person1"], Decimal("60000.00"))
        self.assertTrue(set(entries) <= {f["key"] for f in MAP["fields"]})


class FillListTests(Base):
    def test_listing_is_plain_and_complete_and_uses_only_approved_figures(self):
        self.assertEqual(set(self.ctx.items), {k for k, _ in ENTRIES})
        text = fm.fill_list_text(self.ctx)
        self.assertIn("Nothing has been typed yet", text)
        self.assertIn("CHF 1'200", text)
        self.assertIn("rounded to whole francs from 1'200.40", text)
        self.assertIn("submit it yourself", text)
        self.assertNotIn("Screen 1 of", text)
        for word in JARGON:
            self.assertNotIn(word, text.lower())

    def test_entry_guide_follows_the_forms_and_leaves_calculated_fields_to_the_form(self):
        text = fm.entry_guide_text(self.ctx)
        self.assertLess(text.index("Part 1:"), text.index("Part 2:"))
        forms = [int(m) for m in re.findall(r"paper form (\d+)", text)]
        self.assertEqual(forms, sorted(forms))
        self.assertIn("do not type it", text)
        self.assertIn("type 1'200", text)
        self.assertIn("submit yourself", text)
        for word in JARGON:
            self.assertNotIn(word, text.lower())
        self.assertNotIn("screen map", text.lower())


class FillTests(Base):
    def test_full_fill_reads_back_equal_and_never_submits(self):
        mock = self.mock()
        result = self.runner(mock)[0].run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertEqual(mock.values["insurance.health"], "1'200")
        self.assertEqual(mock.values["income.employment.person1"], "60'000")
        for key, item in self.ctx.items.items():
            if item["mode"] == "enter":
                self.assertEqual(mock.values[key], item["amount"])
        self.assertFalse(mock.submit_pressed)
        self.assertEqual((mock.uploads, mock.credential_requests), ([], []))
        self.assertIn("submit it yourself", result.message)

    def test_values_are_set_only_for_approved_fields(self):
        mock = self.mock()
        self.runner(mock)[0].run()
        self.assertEqual({k for k, _ in mock.set_calls}, {k for k, _ in ENTRIES} - set(CALCULATED))

    def test_all_mode_confirms_once(self):
        asked = []
        session = self.session_for()
        runner = fm.MatchingRunner(session, self.mock(), confirm=lambda x: asked.append(x) or True,
                                   ask=lambda q: None, confirm_mode="all")
        self.assertEqual(runner.run().status, "completed")
        self.assertEqual(len(asked), 1)

    def test_no_confirmation_means_nothing_is_typed(self):
        mock = self.mock()
        result = self.runner(mock, yes=False)[0].run()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "not_confirmed"))
        self.assertEqual(mock.set_calls, [])

    def test_mismatch_stops_the_run_and_names_the_field(self):
        mock = self.mock(corrupt={"insurance.savings_interest": "199"})
        runner, session = self.runner(mock)
        result = runner.run()
        self.assertEqual((result.status, result.stop.kind), ("stopped", "mismatch"))
        self.assertIn("approved 200, form shows 199", result.message)
        self.assertEqual(mock.visited[-1].split()[0], "Versicherungsprämien")   # the stop page is the last one opened
        self.assertFalse(mock.submit_pressed)

    def test_calculated_value_that_differs_is_shown_and_never_typed_over(self):
        mock = self.mock(calculated={**CALCULATED, "income.total": "60'100"})
        result = self.runner(mock)[0].run()
        self.assertEqual(result.stop.kind, "difference")
        self.assertNotIn("income.total", [k for k, _ in mock.set_calls])

    def test_unreadable_value_counts_as_mismatch(self):
        mock = self.mock(corrupt={"insurance.health": ""})
        self.assertEqual(self.runner(mock)[0].run().stop.kind, "mismatch")

    def test_a_form_that_differs_from_the_shipped_map_does_not_stop_the_run(self):
        pages = MockLiveForm.from_map(MAP, calculated=CALCULATED).pages
        insurance = next(p for p in pages if p["title"].startswith("Versicherungspr"))
        insurance["fields"].append({"ref": "new", "label": "Neues Feld", "code": "", "heading": "", "editable": True, "value": "5"})
        insurance["fields"] = [f for f in insurance["fields"] if f["ref"] != "insurance.life"]
        mock = MockLiveForm(pages)
        result = self.runner(mock)[0].run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertEqual(mock.values["new"], "5")                       # unexpected field untouched
        self.assertEqual(mock.values["insurance.health"], "1'200")

    def test_figure_the_form_does_not_show_is_listed_not_invented(self):
        pages = MockLiveForm.from_map(MAP, calculated=CALCULATED).pages
        for p in pages:
            p["fields"] = [f for f in p["fields"] if f["ref"] != "insurance.savings_interest"]
        mock = MockLiveForm(pages)
        result = self.runner(mock)[0].run()
        self.assertIn("insurance.savings_interest", {r["key"] for r in result.unplaced})
        self.assertNotIn("insurance.savings_interest", [k for k, _ in mock.set_calls])

    def test_resume_after_interruption_skips_finished_pages(self):
        mock = self.mock()
        original = mock.set_value
        count = {"n": 0}

        def flaky(ref, text):
            count["n"] += 1
            if count["n"] == 2:
                raise Interrupted("browser closed")
            original(ref, text)
        mock.set_value = flaky
        runner, session = self.runner(mock)
        with self.assertRaises(Interrupted):
            runner.run()
        self.assertEqual(len(session.done), 1)
        mock.set_value = original
        mock.set_calls.clear()
        mock.visited.clear()
        mock.position = -1
        runner2, session2 = self.runner(mock)                   # a fresh runner reads the saved file
        self.assertEqual(session2.done, session.done)
        self.assertEqual(runner2.run().status, "completed")
        self.assertNotIn("securities.tax_value", [k for k, _ in mock.set_calls])
        self.assertFalse(mock.submit_pressed)

    def test_progress_is_discarded_when_the_sheet_changes(self):
        self.runner(self.mock())[0].run()
        other = fm.FillContext(self.ctx.tax_year, self.ctx.items, self.ctx.universe, self.ctx.run_id, "different")
        self.assertEqual(fm.MatchSession(other, self.folder / "progress.json", self.learned).done, [])

    def test_upload_needs_separate_explicit_confirmation(self):
        mock = self.mock()
        self.runner(mock)[0].run()
        self.assertEqual(mock.uploads, [])
        for bad in (None, {}, {"explicit": True, "document": "other.pdf"}, {"explicit": "yes", "document": "a.pdf"}):
            with self.assertRaises(ff.UploadRefused):
                ff.request_upload(mock, "a.pdf", bad)
        self.assertEqual(mock.uploads, [])
        ff.request_upload(mock, "a.pdf", {"explicit": True, "document": "a.pdf"})
        self.assertEqual(mock.uploads, ["a.pdf"])

    def test_credentials_are_never_requested_or_listed(self):
        mock = self.mock()
        self.runner(mock)[0].run()
        self.assertEqual(mock.credential_requests, [])
        blob = json.dumps(self.ctx.as_json(), ensure_ascii=False).lower()
        for word in ("passwort", "password", "zugangscode", "agov", "ahv-nummer"):
            self.assertNotIn(word, blob)

    def test_driver_has_no_submit(self):
        for name in ("press_submit", "submit", "upload", "type_credential"):
            self.assertNotIn(name, fm.Driver.__dict__)

    def test_the_old_screen_by_screen_path_is_gone(self):
        for name in ("build_plan", "FillRunner", "check_page", "Progress", "dry_run_text", "entry_guide_text"):
            self.assertFalse(hasattr(ff, name), name)
        self.assertNotIn("page differs", (ROOT / "tools" / "form_matching.py").read_text(encoding="utf-8"))


class MockPageTests(unittest.TestCase):
    def test_pages_are_generated_from_the_map(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_pages(MAP, tmp)
            self.assertEqual(len(paths), len(MAP["screens"]) + 2)
            page = (Path(tmp) / "insurance.html").read_text(encoding="utf-8")
            self.assertIn('id="insurance.health"', page)
            self.assertIn('data-code="601"', page)
            self.assertIn("final-submit", (Path(tmp) / "review.html").read_text(encoding="utf-8"))
            self.assertNotIn("password", page.lower())


class CommandLineTests(Base):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "tools/form_filler.py"), *args,
                               "--state-dir", str(self.folder / "state"), "--data-dir", str(self.folder / "data")],
                              capture_output=True, text=True, encoding="utf-8")

    def test_dry_run_guide_and_unplaced(self):
        out = self.run_cli("dry-run")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("Nothing has been typed yet", out.stdout)
        self.assertIn("CHF 10'338", out.stdout)
        guide = self.run_cli("guide")
        self.assertEqual(guide.returncode, 0)
        self.assertIn("Part 1:", guide.stdout)
        self.assertIn("not placed yet", self.run_cli("unplaced").stdout)

    def test_removed_commands_are_not_offered(self):
        for command in ("plan", "verify", "status"):
            self.assertEqual(self.run_cli(command).returncode, 2)

    def test_cli_refuses_without_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_session(Path(tmp), approve=False)
            out = subprocess.run([sys.executable, str(ROOT / "tools/form_filler.py"), "dry-run",
                                  "--state-dir", str(Path(tmp) / "state")], capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("not been approved", out.stdout)


if __name__ == "__main__":
    unittest.main()
