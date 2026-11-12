"""Year packs (G2): the loader, the three statuses and the onboarding tool.

Everything runs against the fictional fixtures in tests/fixtures/year-packs; no network.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pack_helpers import review_pack
from tools import onboard_year, year_pack
from tools.validate_sources import SourceValidationError, inspect_rule_bundle

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "year-packs"
FIX_RULES = FIX / "rules"


def fake_extract(path):
    """Page text for the fictional PDFs comes from the .txt next to each one."""
    return path.with_suffix(".txt").read_text(encoding="utf8").split("\f")


class TempRules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "rules"
        shutil.copytree(FIX_RULES, self.root)
        review_pack(self.root, 2026)        # the fixture's 2026 pack is a reviewed pack with a real receipt

    def set_status(self, year, status):
        path = self.root / str(year) / "pack.json"
        manifest = json.loads(path.read_text(encoding="utf8"))
        manifest["status"] = status
        path.write_text(json.dumps(manifest), encoding="utf8")
        if status == "reviewed":
            review_pack(self.root, year)


class LoaderTests(TempRules):
    def test_fixture_is_labelled_fictional(self):
        manifest = json.loads((FIX_RULES / "2026" / "pack.json").read_text(encoding="utf8"))
        self.assertIs(manifest["fictional"], True)
        self.assertIn("FICTIONAL", manifest["status_reason"])

    def test_find_pack_list_years_and_read_status(self):
        pack = year_pack.load_pack(2026, self.root)
        self.assertEqual((pack.year, pack.status), (2026, "reviewed"))
        self.assertEqual(pack.file("rules"), self.root / "2026" / "zh-2026.json")
        self.assertEqual(year_pack.available_years(self.root), [2025, 2026])
        self.assertEqual(year_pack.pack_status(2025, self.root), "candidate")

    def test_year_without_pack_reads_as_missing(self):
        self.assertEqual(year_pack.pack_status(2027, self.root), "missing")
        with self.assertRaises(year_pack.YearPackError):
            year_pack.load_pack(2027, self.root).file("rules")

    def test_invalid_manifest_is_rejected(self):
        self.set_status(2026, "approved")
        with self.assertRaises(year_pack.YearPackError):
            year_pack.load_pack(2026, self.root)

    def test_shipped_2025_pack_is_honestly_candidate(self):
        pack = year_pack.load_pack(2025)
        self.assertEqual(pack.status, "candidate")
        for kind in year_pack.FILE_KINDS:
            self.assertTrue(pack.file(kind).is_file(), kind)
        claims = json.loads(pack.file("rules").read_text(encoding="utf8"))["claims"]
        self.assertTrue(all(c["source_tier"] in (1, 2, 3) for c in claims.values()))
        self.assertEqual({c["source_tier"] for c in claims.values() if c["source"]["document_id"] == "W25"}, {1})

    def test_fixture_pack_passes_the_structure_check(self):
        pack = year_pack.load_pack(2026, self.root)
        report = inspect_rule_bundle(pack.file("rules"), pack.file("field_map"))
        self.assertEqual((report["tax_year"], report["status"]), (2026, "candidate_not_authorized"))


class StatusBehaviourTests(TempRules):
    def test_reviewed_allows_figures(self):
        policy = year_pack.figure_policy(2026, self.root)
        self.assertTrue(policy.figures_allowed)
        self.assertFalse(policy.filing_blocked)
        self.assertNotIn("PROVISIONAL", policy.label)

    def test_candidate_labels_figures_provisional_and_blocks_filing(self):
        self.set_status(2026, "candidate")
        policy = year_pack.figure_policy(2026, self.root)
        self.assertTrue(policy.figures_allowed)
        self.assertTrue(policy.filing_blocked)
        self.assertIn("PROVISIONAL", policy.label)

    def test_missing_produces_no_figures_and_says_when_to_return(self):
        self.set_status(2026, "missing")
        for year in (2026, 2027):
            policy = year_pack.figure_policy(year, self.root)
            self.assertFalse(policy.figures_allowed)
            self.assertTrue(policy.filing_blocked)
            self.assertEqual(policy.label, "")
            self.assertIn("Return when", policy.message)

    def test_run_refuses_a_missing_year(self):
        from tools.run_fictional import FixtureError, run_fictional
        with mock.patch("tools.run_fictional.figure_policy", lambda year: year_pack.figure_policy(year, self.root / "none")):
            with self.assertRaisesRegex(FixtureError, "not available yet"):
                run_fictional(self.root)


@mock.patch("tools.onboard_year.extract_pages", fake_extract)
class OnboardingTests(TempRules):
    def setUp(self):
        super().setUp()
        shutil.rmtree(self.root / "2026")   # year 2026 starts without a pack; 2025 is the baseline
        self.index = (FIX / "site" / "index-2026.html").read_text(encoding="utf8")
        # *.pdf is git-ignored on purpose, so the stand-in PDFs are made here from the committed .txt files.
        self.pdf_dir = self.root.parent / "pdf"
        self.pdf_dir.mkdir()
        for txt in (FIX / "pdf").glob("*.txt"):
            shutil.copy(txt, self.pdf_dir / txt.name)
            (self.pdf_dir / txt.with_suffix(".pdf").name).write_bytes(b"%PDF-1.4 fictional " + txt.read_bytes())

    def run_onboarding(self, **kwargs):
        return onboard_year.onboard(2026, index_html=self.index, rules_root=self.root, pdf_dir=self.pdf_dir, today="2026-01-01", **kwargs)

    def test_discovery_picks_the_full_guide_not_the_partial_year_one(self):
        html = (FIX / "site" / "index-2026-no-guide.html").read_text(encoding="utf8")
        found = onboard_year.discover(html, onboard_year.INDEX_URL, 2026)
        self.assertIsNone(found["guide"])
        self.assertEqual(found["forms"], {})
        self.assertTrue(any("partial-year" in note for note in found["notes"]))

    def test_missing_guide_creates_only_a_missing_marker(self):
        self.index = (FIX / "site" / "index-2026-no-guide.html").read_text(encoding="utf8")
        result = self.run_onboarding()
        self.assertEqual(result["status"], "missing")
        self.assertEqual([p.name for p in (self.root / "2026").iterdir()], ["pack.json"])
        self.assertEqual(year_pack.pack_status(2026, self.root), "missing")
        self.assertFalse(year_pack.figure_policy(2026, self.root).figures_allowed)

    def test_candidate_pack_is_drafted_with_copied_unverified_claims(self):
        result = self.run_onboarding()
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(year_pack.pack_status(2026, self.root), "candidate")
        old = json.loads((self.root / "2025" / "zh-2025.json").read_text(encoding="utf8"))
        new = json.loads((self.root / "2026" / "zh-2026.json").read_text(encoding="utf8"))
        self.assertEqual(new["tax_year"], 2026)
        self.assertEqual(set(new["claims"]), set(old["claims"]))
        for cid, claim in new["claims"].items():
            self.assertEqual(claim["value"], old["claims"][cid]["value"])      # copied, never invented
            self.assertEqual(claim["status"], "unverified_candidate")
            self.assertEqual(claim["source_tier"], old["claims"][cid]["source_tier"])
        lock = json.loads((self.root / "2026" / "source-lock-2026.json").read_text(encoding="utf8"))
        self.assertEqual(set(lock["documents"]), {"W26", "F360", "Z87"})
        self.assertTrue(all(len(d["sha256"]) == 64 and d["tax_year"] == 2026 for d in lock["documents"].values()))
        pack = year_pack.load_pack(2026, self.root)
        with self.assertRaisesRegex(SourceValidationError, "year evidence"):   # draft does not validate until a human reviews it
            inspect_rule_bundle(pack.file("rules"), pack.file("field_map"))
        self.assertFalse((self.root / "2026" / "source-review-2026.json").exists())   # no review is ever invented

    def test_change_report_lists_changed_new_and_removed(self):
        result = self.run_onboarding()
        report = json.loads((self.root / "2026" / "change-report-vs-2025.json").read_text(encoding="utf8"))
        states = {row["id"]: row["locator_check"] for row in report["claims"]}
        self.assertEqual(states["nov.gross_income.threshold"], "not_found")            # changed or moved
        self.assertEqual(states["property.maintenance.flat_rate"], "found")
        self.assertEqual(states["fx.USD.annual_average"], "source_unavailable")        # removed
        self.assertEqual(states["professional.other.rate"], "found")
        self.assertEqual({d["id"] for d in report["documents"] if d["status"] == "removed"}, {"F365", "FX_AVG"})
        self.assertEqual([d["number"] for d in report["new_documents_without_claims"]], ["999"])  # new
        self.assertEqual(result["counts"]["claims_unverified"], result["counts"]["claims_total"])
        text = (self.root / "2026" / "change-report-vs-2025.md").read_text(encoding="utf8")
        for word in ("REMOVED", "NEW document", "Changed or moved"):
            self.assertIn(word, text)

    def test_existing_pack_is_not_overwritten(self):
        self.run_onboarding()
        with self.assertRaises(onboard_year.OnboardError):
            self.run_onboarding()

    def test_only_official_hosts_are_accepted(self):
        html = '<a href="https://example.com/natuerlichepersonen/2026/est-wegleitungen/305_Wegleitung.pdf">x</a>'
        self.assertIsNone(onboard_year.discover(html, onboard_year.INDEX_URL, 2026)["guide"])
        with self.assertRaises(onboard_year.OnboardError):
            onboard_year._open("https://example.com/x.pdf", 10)

    def test_command_line_uses_local_fixtures_only(self):
        code = onboard_year.main(["--year", "2026", "--rules-root", str(self.root), "--index-file", str(FIX / "site" / "index-2026.html"),
                                  "--pdf-dir", str(self.pdf_dir)])
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "2026" / "change-report-vs-2025.md").is_file())


if __name__ == "__main__":
    unittest.main()
