"""Candidate source-bundle tests. No test fabricates an independent pass."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.response import addinfourl
from zipfile import ZipFile

from tools import fetch_official_sources as fetch
from tools.year_pack import load_pack

from tools.validate_sources import SourceValidationError, inspect_rule_bundle, validate_rule_bundle

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "rules" / "2025" / "zh-2025.json"
FIELDS = ROOT / "rules" / "2025" / "field-map-zh.json"
LOCK = ROOT / "rules" / "2025" / "source-lock-2025.json"
SOURCE_DIR = Path(os.environ.get("TAX_SKILL_SOURCE_DIR", ROOT / "documents" / "official"))


class CandidateStructureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rules = self.root / "zh-2025.json"
        self.fields = self.root / "field-map-zh.json"
        self.lock = self.root / "source-lock-2025.json"
        for src, dst in ((RULES, self.rules), (FIELDS, self.fields), (LOCK, self.lock)):
            shutil.copyfile(src, dst)
        self.addCleanup(self.tmp.cleanup)

    def rewrite(self, path, change):
        data = json.loads(path.read_text(encoding="utf8"))
        change(data)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")

    def inspect(self):
        return inspect_rule_bundle(self.rules, self.fields)

    def test_candidate_reports_unreviewed_and_has_locators(self):
        report = self.inspect()
        self.assertEqual(report["status"], "candidate_not_authorized")
        self.assertFalse(report["local_sources_checked"])
        rules = json.loads(self.rules.read_text(encoding="utf8"))
        self.assertGreaterEqual(report["claim_count"], 70)
        for key, claim in rules["claims"].items():
            with self.subTest(claim=key):
                self.assertTrue(claim["source"]["locator"].strip())
                self.assertEqual(claim["tax_year"], 2025)
                self.assertEqual(claim["source"]["tax_year"], 2025)

    def test_correct_paper_field_namespace(self):
        self.inspect()
        f = json.loads(self.fields.read_text(encoding="utf8"))["fields"]
        self.assertEqual((f["professional.other_actual.person1"]["form"],
                          f["professional.other_actual.person1"]["paper_id"]), ("360", "213"))
        self.assertEqual((f["deduction.professional.person1"]["form"],
                          f["deduction.professional.person1"]["paper_id"]), ("300", "220"))
        self.assertFalse(any(x["digital_ui_verified"] for x in f.values()))

    def test_wrong_tax_year_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"].update(tax_year=2026))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_duplicate_json_key_blocks(self):
        text = self.rules.read_text(encoding="utf8")
        text = text.replace('"tax_year": 2025,', '"tax_year": 2025, "tax_year": 2025,', 1)
        self.rules.write_text(text, encoding="utf8")
        with self.assertRaisesRegex(SourceValidationError, "Duplicate JSON key"):
            self.inspect()

    def test_missing_source_hash_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"]["source"].pop("sha256"))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_out_of_range_pdf_page_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"]["source"].update(pdf_page=41))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_wrong_printed_page_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"]["source"].update(printed_page=13))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_missing_locator_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"]["source"].update(locator=""))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_fx_quote_unit_mismatch_blocks(self):
        self.rewrite(self.rules, lambda x: x["claims"]["fx.JPY.year_end"].update(per_units="1"))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_invalid_jurisdiction_type_is_validation_error(self):
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"].update(jurisdictions=[["ZH"]]))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_missing_field_or_document_blocks(self):
        self.rewrite(self.fields, lambda x: x["fields"].pop("wealth.securities"))
        with self.assertRaises(SourceValidationError):
            self.inspect()

    def test_modified_candidate_has_different_review_snapshot(self):
        before = self.inspect()["reviewed_files"]
        self.rewrite(self.rules, lambda x: x["claims"]["professional.other.rate"].update(value="0.04"))
        after = self.inspect()["reviewed_files"]
        self.assertNotEqual(before["rules/2025/zh-2025.json"], after["rules/2025/zh-2025.json"])
        # This is a candidate integrity check, not proof of which value is legally correct.
        self.assertEqual(self.inspect()["status"], "candidate_not_authorized")

    def test_absent_source_cache_blocks_accepted_output(self):
        with self.assertRaises(SourceValidationError):
            validate_rule_bundle(self.rules, self.fields, self.root / "missing")

    def test_year_download_includes_claim_sources(self):
        docs = fetch.pack_documents(load_pack(2025))
        self.assertEqual(len(docs), 25)
        self.assertEqual(docs["FED_DBG"]["cache_filename"], "fedlex-dbg-1991-1184-20250101.pdf")
        self.assertTrue(all(fetch.allowed(doc["url"]) for doc in docs.values()))
        self.assertEqual(docs["QS_ZH"]["container_member"], "tar25zh.txt")
        self.assertEqual(docs["ZH_STF"]["format"], "csv")

    def test_tariff_download_checks_both_the_container_and_member(self):
        body = b"fictional tariff rows"
        archive = io.BytesIO()
        with ZipFile(archive, "w") as z:
            z.writestr("tariffs/table.txt", body)
        data = archive.getvalue()
        doc = {"url": "https://www.estv2.admin.ch/table.zip", "cache_filename": "tariff.txt",
               "container_member": "table.txt", "container_sha256": hashlib.sha256(data).hexdigest(),
               "sha256": hashlib.sha256(body).hexdigest(), "size_bytes": len(body)}

        def read(document):
            opener = Mock()
            opener.open.return_value = addinfourl(io.BytesIO(data), {}, document["url"])
            return fetch.source_bytes(document, opener)

        self.assertEqual(read(doc), body)
        for key in ("sha256", "container_sha256", "container_member"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                read({**doc, key: "different"})

    def test_fetch_helper_is_dry_run_by_default(self):
        target = self.root / "not-created"
        command = [sys.executable, str(ROOT / "tools" / "fetch_official_sources.py"),
                   "--source-lock", str(self.lock), "--source-dir", str(target)]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("no network requests were sent", result.stdout)
        self.assertFalse(target.exists())


@unittest.skipUnless((SOURCE_DIR / "zh-wegleitung-2025.pdf").is_file() and shutil.which("pdftotext"),
                     "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
class OfficialCacheTests(unittest.TestCase):
    def test_original_bytes_and_metadata_are_inspectable_without_review(self):
        report = inspect_rule_bundle(RULES, FIELDS, SOURCE_DIR)
        self.assertTrue(report["local_sources_checked"])
        self.assertEqual(report["status"], "candidate_not_authorized")
        self.assertEqual(report["document_count"], 13)

    def test_actual_sources_without_independent_receipt_do_not_authorize(self):
        with self.assertRaisesRegex(SourceValidationError, "receipt"):
            validate_rule_bundle(RULES, FIELDS, SOURCE_DIR)

    def test_changed_actual_source_bytes_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            docs = json.loads(LOCK.read_text(encoding="utf8"))["documents"]
            for doc in docs.values():
                shutil.copyfile(SOURCE_DIR / doc["cache_filename"], cache / doc["cache_filename"])
            path = cache / docs["W25"]["cache_filename"]
            with path.open("ab") as out:
                out.write(b"tampered")
            with self.assertRaisesRegex(SourceValidationError, "bytes"):
                inspect_rule_bundle(RULES, FIELDS, cache)

    def test_pending_review_record_does_not_authorize(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pending.json"
            path.write_text(json.dumps({"schema_version": 1, "tax_year": 2025, "verdict": "pending"}))
            with self.assertRaisesRegex(SourceValidationError, "does not record a pass"):
                validate_rule_bundle(RULES, FIELDS, SOURCE_DIR, path)


if __name__ == "__main__":
    unittest.main()
