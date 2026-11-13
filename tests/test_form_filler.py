"""Filling the online tax return: approval, plan, verifier, mock form, safety rules.
Fictional data only; the mock stands in for the real form."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import form_filler as ff  # noqa: E402
from tools import screen_map as smap  # noqa: E402
from tools.mock_online_form import Interrupted, MockOnlineForm, write_pages  # noqa: E402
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
        self.plan = ff.build_plan(self.approved, MAP)

    def runner(self, mock, *, mode="each", yes=True):
        progress = ff.Progress(self.folder / "progress.json", self.plan["run_id"], self.plan["sheet_sha256"])
        return ff.FillRunner(self.plan, mock, progress, confirm=lambda _x: yes, confirm_mode=mode), progress

    def mock(self, **kw):
        return MockOnlineForm(MAP, calculated=kw.pop("calculated", CALCULATED), **kw)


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
                ff.build_plan(approved, MAP)

    def test_markdown_entry_sheet_of_the_example_is_readable(self):
        year, entries = ff.load_entry_sheet(ROOT / "examples/fictional-2025/records/entry-sheet.md")
        self.assertEqual(year, 2025)
        self.assertEqual(entries["income.employment.person1"], Decimal("60000.00"))
        self.assertTrue(set(entries) <= {f["key"] for f in MAP["fields"]})


class PlanTests(Base):
    def test_plan_orders_screens_and_only_uses_approved_figures(self):
        titles = [s["id"] for s in self.plan["screens"]]
        self.assertEqual(titles, ["securities", "professional", "insurance", "main-income", "main-deductions"])
        planned = {i["key"] for s in self.plan["screens"] for i in s["fields"]}
        self.assertEqual(planned, {k for k, _ in ENTRIES})
        sets = {a["field"] for s in self.plan["screens"] for a in s["actions"] if a["action"] == "set"}
        self.assertTrue(sets.isdisjoint(CALCULATED))
        kinds = {a["action"] for s in self.plan["screens"] for a in s["actions"]}
        self.assertEqual(kinds, {"navigate", "check_page", "set", "read_back"})
        self.assertNotIn("submit", json.dumps(self.plan["screens"]).lower())

    def test_dry_run_is_plain_and_complete(self):
        text = ff.dry_run_text(self.plan)
        self.assertIn("Nothing has been typed yet", text)
        self.assertIn("CHF 1'200", text)
        self.assertIn("rounded to whole francs from 1'200.40", text)
        self.assertIn("submit it yourself", text)
        for word in JARGON:
            self.assertNotIn(word, text.lower())

    def test_entry_guide_follows_screen_order(self):
        text = ff.entry_guide_text(self.plan)
        self.assertLess(text.index("Step 1:"), text.index("Step 2:"))
        self.assertIn("do not type it", text)
        for word in JARGON:
            self.assertNotIn(word, text.lower())


class FillTests(Base):
    def test_full_fill_reads_back_equal_and_never_submits(self):
        mock = self.mock()
        result = self.runner(mock)[0].run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertEqual(result.screens_done, [s["id"] for s in self.plan["screens"]])
        self.assertEqual(mock.values["insurance.health"], "1'200")
        self.assertEqual(mock.values["income.employment.person1"], "60'000")
        for item in (i for s in self.plan["screens"] for i in s["fields"] if i["mode"] == "enter"):
            self.assertEqual(mock.values[item["key"]], item["value"])
        self.assertFalse(mock.submit_pressed)
        self.assertEqual(mock.uploads, [])
        self.assertEqual(mock.credential_requests, [])
        self.assertIn("submit it yourself", result.message)

    def test_values_are_set_only_for_approved_fields(self):
        mock = self.mock()
        self.runner(mock)[0].run()
        self.assertEqual({k for k, _ in mock.set_calls}, {k for k, _ in ENTRIES} - set(CALCULATED))

    def test_all_mode_confirms_once(self):
        asked = []
        progress = ff.Progress(self.folder / "p.json", self.plan["run_id"], self.plan["sheet_sha256"])
        runner = ff.FillRunner(self.plan, self.mock(), progress, confirm=lambda x: asked.append(x) or True,
                               confirm_mode="all")
        self.assertEqual(runner.run().status, "completed")
        self.assertEqual(len(asked), 1)

    def test_no_confirmation_means_nothing_is_typed(self):
        mock = self.mock()
        result = self.runner(mock, yes=False)[0].run()
        self.assertEqual(result.status, "stopped")
        self.assertEqual(result.stop.kind, "not_confirmed")
        self.assertEqual(mock.set_calls, [])

    def test_mismatch_stops_the_run_and_names_the_field(self):
        mock = self.mock(corrupt={"insurance.savings_interest": "199"})
        runner, progress = self.runner(mock)
        result = runner.run()
        self.assertEqual(result.status, "stopped")
        self.assertEqual(result.stop.kind, "mismatch")
        self.assertIn("approved 200, form shows 199", result.message)
        self.assertNotIn("insurance", progress.done)
        self.assertNotIn("main-income", mock.navigations)  # later screens untouched
        self.assertFalse(mock.submit_pressed)

    def test_calculated_value_that_differs_stops(self):
        mock = self.mock(calculated={**CALCULATED, "income.total": "60'100"})
        result = self.runner(mock)[0].run()
        self.assertEqual(result.stop.kind, "mismatch")

    def test_unreadable_value_counts_as_mismatch(self):
        mock = self.mock(corrupt={"insurance.health": ""})
        self.assertEqual(self.runner(mock)[0].run().stop.kind, "mismatch")

    def test_changed_form_stops_before_typing(self):
        for kw in ({"extra_labels": {"insurance": ["Neues Feld"]}},
                   {"drop_labels": {"insurance": ["Krankenkassenprämien"]}}):
            with self.subTest(kw=kw):
                label = smap.field(MAP, "insurance.health")["label"]
                if "drop_labels" in kw:
                    kw = {"drop_labels": {"insurance": [label]}}
                mock = self.mock(**kw)
                result = self.runner(mock)[0].run()
                self.assertEqual(result.stop.kind, "page_differs")
                self.assertTrue(all(k.split(".")[0] != "insurance" for k, _ in mock.set_calls))

    def test_resume_after_interruption_skips_finished_screens(self):
        mock = self.mock(interrupt_after_sets=1)
        runner, progress = self.runner(mock)
        with self.assertRaises(Interrupted):
            runner.run()
        self.assertEqual(progress.done, ["securities"])
        mock.interrupt_after_sets = None
        mock.set_calls.clear()
        mock.navigations.clear()
        runner2, progress2 = self.runner(mock)  # fresh runner reads the saved progress file
        self.assertEqual(progress2.done, ["securities"])
        self.assertEqual(runner2.run().status, "completed")
        self.assertNotIn("securities", mock.navigations)
        self.assertNotIn("securities.tax_value", [k for k, _ in mock.set_calls])
        self.assertFalse(mock.submit_pressed)

    def test_progress_is_discarded_when_the_sheet_changes(self):
        runner, progress = self.runner(self.mock())
        runner.run()
        other = ff.Progress(self.folder / "progress.json", self.plan["run_id"], "different")
        self.assertEqual(other.done, [])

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

    def test_credentials_are_never_requested_or_planned(self):
        mock = self.mock()
        self.runner(mock)[0].run()
        self.assertEqual(mock.credential_requests, [])
        blob = json.dumps(self.plan, ensure_ascii=False).lower()
        for word in ("passwort", "password", "zugangscode", "agov", "ahv-nummer"):
            self.assertNotIn(word, blob)

    def test_driver_has_no_submit(self):
        for name in ("press_submit", "submit", "upload", "type_credential"):
            self.assertNotIn(name, ff.Driver.__dict__)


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
                               "--state-dir", str(self.folder / "state")], capture_output=True, text=True,
                              encoding="utf-8")

    def test_dry_run_guide_and_verify(self):
        out = self.run_cli("dry-run")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("Nothing has been typed yet", out.stdout)
        self.assertIn("CHF 10'338", out.stdout)
        self.assertEqual(self.run_cli("guide").returncode, 0)
        readback = self.folder / "rb.json"
        readback.write_text(json.dumps({"securities.tax_value": "10'338"}), encoding="utf-8")
        ok = self.run_cli("verify", "--screen", "securities", "--readback", str(readback))
        self.assertEqual(ok.returncode, 0, ok.stdout)
        status = json.loads(self.run_cli("status").stdout)
        self.assertEqual(status["done"], ["securities"])
        readback.write_text(json.dumps({"securities.tax_value": "10'000"}), encoding="utf-8")
        bad = self.run_cli("verify", "--screen", "securities", "--readback", str(readback))
        self.assertEqual(bad.returncode, 1)
        self.assertIn("approved 10'338, form shows 10'000", bad.stdout)

    def test_cli_refuses_without_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_session(Path(tmp), approve=False)
            out = subprocess.run([sys.executable, str(ROOT / "tools/form_filler.py"), "dry-run",
                                  "--state-dir", str(Path(tmp) / "state")], capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("not been approved", out.stdout)


if __name__ == "__main__":
    unittest.main()
