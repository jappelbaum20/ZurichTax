"""Year packs (G2): the loader, the three statuses and the onboarding tool.

Everything runs against the fictional fixtures in tests/fixtures/year-packs; no network.
"""
import json
import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from pack_helpers import review_pack
from tools import onboard_year, year_pack
from tools.comparisons import ClaimBook
from tools.tax_estimate import federal_warning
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

    def test_shipped_2025_pack_is_reviewed_with_matching_receipts(self):
        pack = year_pack.load_pack(2025)
        self.assertEqual((pack.status, pack.problems), ("reviewed", ()))
        self.assertEqual(year_pack.review_problems(pack), [])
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

    def test_carried_collection_claim_cannot_warn_in_a_draft_year(self):
        base = self.root / "2025"
        name = "collection-2025.json"
        shutil.copy(ROOT / "rules" / "2025" / name, base)
        manifest = json.loads((base / "pack.json").read_text(encoding="utf8"))
        manifest["claim_files"] = [{"id": "collection", "file": name, "status": "candidate", "review_receipt": None}]
        (base / "pack.json").write_text(json.dumps(manifest), encoding="utf8")
        self.run_onboarding()
        # Isolate draft status from the separate missing-cache check.
        with mock.patch.dict(os.environ, {"TAX_SKILL_SOURCE_DIR": ""}):
            book = ClaimBook.load(2026, root=self.root)
        self.assertEqual(book.status, "candidate")
        self.assertTrue(book.has("collection.dbst.minimum_amount"))
        self.assertEqual(federal_warning(book, Decimal(24)), "")
        self.assertEqual(book.used, [])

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
        self.assertEqual(federal_warning(ClaimBook.load(2026, root=self.root), Decimal(24)), "")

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

    def test_every_claim_file_the_screen_map_and_the_catalogue_baseline_are_carried(self):
        base = self.root / "2025"
        (base / "extra-2025.json").write_text(json.dumps({"schema_version": 1, "tax_year": 2025, "candidate_only": False,
            "claims": {"x.rate": {"tax_year": 2025, "value": "1", "unit": "rule_flag", "source": {"document_id": "W25"}}},
            "tables": {}, "documents": {}}), encoding="utf8")
        (base / "screen-map.json").write_text(json.dumps({"tax_year": 2025, "candidate_only": False,
            "sources_file": "rules/2025/online-form-sources.json", "field_map_file": "rules/2025/field-map-zh.json",
            "entry_points": [{"id": "start", "verified": True}], "screens": [{"id": "s", "title_verified": True}],
            "fields": [{"key": "a", "verified": True, "label_verified": True, "mode_verified": True}]}), encoding="utf8")
        manifest = json.loads((base / "pack.json").read_text(encoding="utf8"))
        manifest["claim_files"] = [{"id": "extra", "file": "extra-2025.json", "status": "candidate", "review_receipt": None}]
        (base / "pack.json").write_text(json.dumps(manifest), encoding="utf8")
        self.run_onboarding()
        new = self.root / "2026"
        entries = json.loads((new / "pack.json").read_text(encoding="utf8"))["claim_files"]
        self.assertEqual([(e["id"], e["file"], e["status"]) for e in entries], [("extra", "extra-2026.json", "candidate")])
        carried = json.loads((new / "extra-2026.json").read_text(encoding="utf8"))
        self.assertTrue(carried["candidate_only"])
        self.assertEqual(carried["claims"]["x.rate"]["status"], "unverified_candidate")
        screens = json.loads((new / "screen-map.json").read_text(encoding="utf8"))
        self.assertEqual(screens["tax_year"], 2026)
        self.assertEqual(screens["sources_file"], "rules/2026/online-form-sources.json")
        self.assertNotIn("true", json.dumps(screens).replace('"candidate_only": true', ""))   # nothing is marked verified
        self.assertEqual(year_pack.catalogue_problems(year_pack.load_pack(2026, self.root)), [])
        files = year_pack.claim_files(year_pack.load_pack(2026, self.root))
        self.assertEqual([(f.id, f.status) for f in files], [("extra", "candidate")])

    def test_change_report_covers_claim_files_and_lists_new_figures(self):
        """A synthetic guide adds, changes and removes a claim, in the main file and in a claim file."""
        base = self.root / "2025"
        source = {"document_id": "W25", "url": "u", "sha256": "0" * 64, "tax_year": 2025, "pdf_page": 1}
        (base / "extra-2025.json").write_text(json.dumps({"schema_version": 1, "tax_year": 2025, "candidate_only": False,
            "claims": {
                "x.kept": {"value": "5", "unit": "rule_flag", "source": dict(source, locator="FIKTIV Mindestbetrag")},
                "x.changed": {"value": "7", "unit": "rule_flag", "source": dict(source, locator="FIKTIV Spezialabzug alt")},
                "x.removed": {"value": "9", "unit": "rule_flag", "source": dict(source, document_id="F365", locator="FIKTIV Versicherung")}},
            "tables": {"x.table": {"source": dict(source, locator="FIKTIV Tabelle alt"), "rows": {}}}, "documents": {}}), encoding="utf8")
        manifest = json.loads((base / "pack.json").read_text(encoding="utf8"))
        manifest["claim_files"] = [{"id": "extra", "file": "extra-2025.json", "status": "candidate", "review_receipt": None}]
        (base / "pack.json").write_text(json.dumps(manifest), encoding="utf8")
        guide = self.pdf_dir / "fictional-guide-2026.txt"
        guide.write_text(guide.read_text(encoding="utf8") + chr(10) + "FIKTIV Neuer Abzug von CHF 1'500 fuer Beispielkosten.", encoding="utf8")
        self.run_onboarding()
        report = json.loads((self.root / "2026" / "change-report-vs-2025.json").read_text(encoding="utf8"))
        main = {r["id"]: r["locator_check"] for r in report["claims"]}
        files = {r["id"]: r["locator_check"] for r in report["claim_file_items"]}
        self.assertEqual(main["nov.gross_income.threshold"], "not_found")                 # main file: changed
        self.assertEqual(main["professional.other.minimum"], "found")                     # main file: kept
        self.assertEqual(main["fx.USD.annual_average"], "source_unavailable")             # main file: removed
        self.assertEqual(files["extra:x.kept"], "found")                                  # claim file: kept
        self.assertEqual(files["extra:x.changed"], "not_found")                           # claim file: changed
        self.assertEqual(files["extra:x.table"], "not_found")                             # claim file table: changed
        self.assertEqual(files["extra:x.removed"], "source_unavailable")                  # claim file: removed
        texts = [c["text"] for c in report["new_claim_candidates"]]
        self.assertTrue(any("neuer abzug von chf 1'500" in t for t in texts), texts)      # added figure is listed
        self.assertEqual(len(texts), 1)                                                   # known claims are not reported as new
        self.assertEqual(report["counts"]["claim_file_items_changed_or_moved"], 2)
        self.assertEqual(report["counts"]["new_claim_candidates"], 1)
        text = (self.root / "2026" / "change-report-vs-2025.md").read_text(encoding="utf8")
        for word in ("extra:x.changed", "extra:x.removed", "New figures that no claim explains", "1'500"):
            self.assertIn(word, text)
        carried = json.loads((self.root / "2026" / "extra-2026.json").read_text(encoding="utf8"))
        self.assertEqual(carried["claims"]["x.changed"]["locator_check"], "not_found")

    def test_the_catalogue_baseline_is_copied_into_the_new_pack(self):
        self.run_onboarding()
        new = self.root / "2026"
        pack = year_pack.load_pack(2026, self.root)
        self.assertEqual(pack.manifest["document_catalogue"]["snapshot"], "document-catalogue-2026.json")
        self.assertEqual(year_pack.catalogue_problems(pack), [])
        (new / "document-catalogue-2026.json").write_text("{}", encoding="utf8")
        self.assertTrue(any("does not match" in p for p in year_pack.catalogue_problems(pack)))
        (new / "document-catalogue-2026.json").unlink()
        self.assertTrue(any("missing" in p for p in year_pack.catalogue_problems(pack)))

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


class CatalogueAndTextTests(unittest.TestCase):
    def test_the_real_2025_pack_names_its_document_catalogue_baseline(self):
        self.assertEqual(year_pack.catalogue_problems(year_pack.load_pack(2025)), [])
        pack = year_pack.load_pack(2025)
        snapshot = pack.directory / pack.manifest["document_catalogue"]["snapshot"]
        self.assertEqual(year_pack.claim_file_digest(snapshot), year_pack.claim_file_digest(ROOT / year_pack.CATALOGUE_PATH))
        # the baseline itself, not only a hash
        manifest = {"year": 2025, "status": "candidate", "files": {}, "document_catalogue": {"file": "x", "sha256": "0" * 64}}
        self.assertTrue(year_pack.catalogue_problems(year_pack.Pack(2025, "candidate", Path("."), manifest)))

    def test_pdf_text_is_read_as_utf8_so_umlauts_survive_on_windows(self):
        class Done:
            stdout = "EinkünfteSeite 2"
        with mock.patch("tools.onboard_year.subprocess.run", return_value=Done()) as run:
            pages = onboard_year.extract_pages(Path("x.pdf"))
        self.assertEqual(pages[0], "Einkünfte")
        command = run.call_args[0][0]
        self.assertEqual(command[command.index("-enc") + 1], "UTF-8")

    @unittest.skipUnless(os.environ.get("TAX_SKILL_SOURCE_DIR") and shutil.which("pdftotext"),
                         "needs TAX_SKILL_SOURCE_DIR and pdftotext (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_an_identical_guide_reports_no_changed_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rules"
            shutil.copytree(ROOT / "rules" / "2025", root / "2025")
            pdf_dir = Path(tmp) / "pdf"
            pdf_dir.mkdir()
            guide = Path(os.environ["TAX_SKILL_SOURCE_DIR"]) / "zh-wegleitung-2025.pdf"
            shutil.copy(guide, pdf_dir / "305_Wegleitung_ZH_2026_HA bf DEF.pdf")     # the same bytes as the 2025 guide
            html = (FIX / "site" / "index-2026-no-guide.html").read_text(encoding="utf8")
            html += (FIX / "site" / "index-2026.html").read_text(encoding="utf8").split("<ul>")[1].split("</li>")[0] + "</li>"
            result = onboard_year.onboard(2026, index_html=html, rules_root=root, pdf_dir=pdf_dir, today="2026-01-01")
            counts = result["counts"]
            self.assertEqual(counts["claims_changed_or_moved"], 0, counts)


if __name__ == "__main__":
    unittest.main()
