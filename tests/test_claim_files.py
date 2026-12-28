"""Additional claim files of a year pack: own status, own receipt, label and stop on a changed source.

Fictional data only. Each test works on a temporary copy of rules/2025.
"""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pack_helpers import candidate_pack, review_pack  # noqa: E402
from tools import year_pack  # noqa: E402
from tools.comparisons import ClaimBook, compare_pillar_3a, compare_professional_expenses  # noqa: E402
from tools.comparisons._core import MissingClaim  # noqa: E402
from tools.tax_estimate import estimate_income_tax, federal_warning  # noqa: E402
from tools.withholding.compare import compare_voluntary_nov  # noqa: E402


class ClaimFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "rules"
        candidate_pack(self.root)
        self.pack_path = self.root / "2025" / "pack.json"

    def edit_pack(self, **changes):
        pack = json.loads(self.pack_path.read_text(encoding="utf8"))
        pack.update(changes)
        self.pack_path.write_text(json.dumps(pack), encoding="utf8")

    def make_reviewed(self, receipt="match"):
        """Pack and main rules reviewed; the extension file listed with the given receipt."""
        review_pack(self.root, 2025, claim_files=False)
        path = self.root / "2025" / "extension-2025.json"
        data = json.loads(path.read_text(encoding="utf8"))
        data["candidate_only"] = False
        path.write_text(json.dumps(data), encoding="utf8")
        entry = {"id": "extension", "file": "extension-2025.json", "status": "reviewed"}
        if receipt == "match":
            entry["review_receipt"] = {"reviewer": "test", "date": "2026-11-12", "sha256": year_pack.claim_file_digest(path),
                                       "reviewed_sha256": year_pack.reviewed_bytes_digest(path)}
        elif receipt == "stale":
            entry["review_receipt"] = {"reviewer": "test", "date": "2026-11-12", "sha256": "0" * 64}
        self.edit_pack(status="reviewed", claim_files=[entry])

    def test_the_shipped_pack_lists_its_claim_files_as_reviewed_and_the_candidate_copy_as_candidates(self):
        ids = ["extension", "withholding", "withholding-tariff", "collection"]
        for root, status in [(None, "reviewed"), (self.root, "candidate")]:
            files = year_pack.claim_files(year_pack.load_pack(2025, root))
            self.assertEqual([(f.id, f.status) for f in files], [(key, status) for key in ids])

    def fictional_cache(self):
        """Pin small local stand-ins in the temporary pack before reviewing the copy."""
        cache = self.tmp / "cache"
        cache.mkdir()
        manifest = json.loads(self.pack_path.read_text(encoding="utf8"))
        names = [manifest["files"]["source_lock"]] + [e["file"] for e in manifest["claim_files"]]
        for name in names:
            path = self.pack_path.parent / name
            data = json.loads(path.read_text(encoding="utf8"))
            for doc in data["documents"].values():
                body = doc["cache_filename"].encode()
                (cache / doc["cache_filename"]).write_bytes(body)
                doc.update(sha256=hashlib.sha256(body).hexdigest(), size_bytes=len(body))
            path.write_text(json.dumps(data), encoding="utf8")
        review_pack(self.root, 2025)
        return cache

    def test_real_run_with_old_cache_matches_pack_without_collection(self):
        cache = self.fictional_cache()
        (cache / "fedlex-dbg-1991-1184-20250101.pdf").unlink()
        old = ClaimBook.load(2025, self.root, cache, require_sources=True)
        self.assertTrue(old.figures_allowed)
        self.assertTrue(old.verified)
        self.assertFalse(old.has("collection.dbst.minimum_amount"))
        entries = json.loads(self.pack_path.read_text(encoding="utf8"))["claim_files"]
        self.edit_pack(claim_files=[e for e in entries if e["id"] != "collection"])
        baseline = ClaimBook.load(2025, self.root, cache, require_sources=True)

        def snapshot(book):
            estimate = estimate_income_tax(taxable_income_cantonal=55900, municipality="Zürich",
                                           marital="single_parent", children_federal=1, book=book)
            self.assertEqual(estimate["federal_tax"], 24)
            self.assertNotIn("federal_warning", estimate)
            return estimate, book.status, book.label, book.verified, book.problems, book.used, book.documents

        self.assertEqual(snapshot(old), snapshot(baseline))

    def test_real_run_display_value_is_available_only_for_text(self):
        book = ClaimBook.load(2025, self.root, self.fictional_cache(), require_sources=True)
        self.assertTrue(book.verified)
        for copy in (book, book.fresh()):
            self.assertIn("up to CHF 24 too high", federal_warning(copy, Decimal(24)))
            for read in (copy.claim, copy.value, copy.flag):
                with self.subTest(method=read.__name__), self.assertRaises(MissingClaim):
                    read("collection.dbst.minimum_amount")
            self.assertEqual(copy.used, [])

    def test_real_run_rejects_altered_display_source_and_missing_required_source(self):
        cache = self.fictional_cache()
        pdf = cache / "fedlex-dbg-1991-1184-20250101.pdf"
        pdf.write_bytes(b"changed")
        stopped = ClaimBook.load(2025, self.root, cache, require_sources=True)
        self.assertFalse(stopped.figures_allowed)
        self.assertIn("FED_DBG: file does not match the pinned hash", stopped.problems)
        pdf.write_bytes(pdf.name.encode())
        (cache / "zh-wegleitung-2025.pdf").unlink()
        stopped = ClaimBook.load(2025, self.root, cache, require_sources=True)
        self.assertFalse(stopped.figures_allowed)
        self.assertIn("W25: file missing", stopped.problems)

    def test_missing_display_source_is_required_when_another_file_pins_it(self):
        cache = self.fictional_cache()
        base = self.pack_path.parent
        source = json.loads((base / "collection-2025.json").read_text(encoding="utf8"))["documents"]["FED_DBG"]
        (cache / source["cache_filename"]).unlink()
        for name, key in (("source-lock-2025.json", "FED_DBG"), ("extension-2025.json", "FED_DBG"),
                          ("extension-2025.json", "SHARED_PDF")):
            with self.subTest(name=name, key=key):
                path = base / name
                original = path.read_bytes()
                data = json.loads(original)
                data["documents"][key] = source
                path.write_text(json.dumps(data), encoding="utf8")
                review_pack(self.root, 2025)
                book = ClaimBook.load(2025, self.root, cache, require_sources=True)
                self.assertFalse(book.figures_allowed)
                self.assertIn("FED_DBG: file missing", book.problems)
                self.assertIn(f"{key}: file missing", book.problems)
                path.write_bytes(original)

    def test_collection_warning_requires_both_reviews_and_changes_only_text(self):
        cache = self.fictional_cache()
        entries = json.loads(self.pack_path.read_text(encoding="utf8"))["claim_files"]
        baseline = None
        for state in ("reviewed", "missing", "candidate file", "candidate pack"):
            with self.subTest(state=state):
                files = [dict(entry) for entry in entries]
                if state == "missing":
                    files = [entry for entry in files if entry["id"] != "collection"]
                if state == "candidate file":
                    for entry in files:
                        if entry["id"] == "collection":
                            entry.update(status="candidate", review_receipt=None)
                self.edit_pack(status="candidate" if state == "candidate pack" else "reviewed", claim_files=files)
                book = ClaimBook.load(2025, root=self.root, source_dir=cache)
                estimate = estimate_income_tax(taxable_income_cantonal=55900, municipality="Zürich",
                                               marital="single_parent", children_federal=1, book=book)
                self.assertEqual(estimate["federal_tax"], 24)
                self.assertEqual(bool(estimate.pop("federal_warning", "")), state == "reviewed")
                self.assertNotIn("collection.dbst.minimum_amount", book.used)
                result = compare_voluntary_nov(net_salary=10800, withheld_tax=500, municipality="Zürich",
                                               part_year=True, months_liable=6, book=book,
                                               facts={"arrival_from": "abroad", "arrival_date": "01.07.2025"})
                self.assertEqual(result.status, "ok")
                self.assertEqual("almost CHF 25 too high" in result.text(), state == "reviewed")
                comparison = result.to_dict()
                comparison.pop("reason")
                actual = estimate, comparison, result.tax_by_option
                if state == "reviewed":
                    baseline = actual
                elif state != "candidate pack":  # A draft pack has its own provisional label.
                    self.assertEqual(actual, baseline)

    def test_warning_uses_the_reviewed_limit_without_recording_it(self):
        path = self.pack_path.parent / "collection-2025.json"
        data = json.loads(path.read_text(encoding="utf8"))
        data["claims"]["collection.dbst.minimum_amount"]["value"] = "30"  # fictional
        path.write_text(json.dumps(data), encoding="utf8")
        book = ClaimBook.load(2025, root=self.root, source_dir=self.fictional_cache())
        self.assertEqual(federal_warning(book, Decimal(29)), "Federal tax amounts under CHF 30 are not collected, "
                         "so the federal tax estimate can be up to CHF 29 too high.")
        self.assertEqual(book.used, [])

    def test_figure_from_a_candidate_file_is_provisional_even_if_the_pack_is_reviewed(self):
        self.make_reviewed(receipt=None)
        book = ClaimBook.load(2025, root=self.root)
        main_only = book.fresh()
        main_only.value("professional.other.rate")      # a claim of zh-2025.json
        self.assertNotIn("PROVISIONAL", main_only.label)
        used_extension = compare_professional_expenses(net_salary=90000, workroom_cost=1000, book=book)       # uses extension claims
        self.assertIn("PROVISIONAL", used_extension.label)
        self.assertIn("extension", used_extension.label)
        estimate = estimate_income_tax(taxable_income_cantonal=100000, municipality="Zürich", book=book)
        self.assertIn("PROVISIONAL", estimate["label"])

    def test_a_reviewed_file_with_a_matching_receipt_is_not_provisional(self):
        self.make_reviewed(receipt="match")
        book = ClaimBook.load(2025, root=self.root)
        self.assertNotIn("PROVISIONAL", compare_professional_expenses(net_salary=90000, book=book).label)

    def test_a_stale_or_missing_receipt_keeps_the_file_a_candidate(self):
        for receipt in ("stale", None):
            self.make_reviewed(receipt=receipt)
            files = year_pack.claim_files(year_pack.load_pack(2025, self.root))
            self.assertEqual(files[0].status, "candidate", receipt)
            self.assertTrue(files[0].problems)
            book = ClaimBook.load(2025, root=self.root)
            self.assertIn("PROVISIONAL", compare_professional_expenses(net_salary=90000, book=book).label)

    def test_a_file_that_still_says_candidate_only_cannot_be_reviewed(self):
        self.make_reviewed(receipt="match")
        path = self.root / "2025" / "extension-2025.json"
        data = json.loads(path.read_text(encoding="utf8"))
        data["candidate_only"] = True
        path.write_text(json.dumps(data), encoding="utf8")
        self.assertEqual(year_pack.claim_files(year_pack.load_pack(2025, self.root))[0].status, "candidate")

    def test_several_claim_files_each_with_its_own_status(self):
        self.make_reviewed(receipt="match")
        second = self.root / "2025" / "withholding-2025.json"
        second.write_text(json.dumps({"candidate_only": True, "claims": {"x.test": {
            "value": "1", "unit": "rule_flag", "jurisdictions": ["ZH"], "source": {}}}, "tables": {}, "documents": {}}), encoding="utf8")
        pack = json.loads(self.pack_path.read_text(encoding="utf8"))
        pack["claim_files"].append({"id": "withholding", "file": "withholding-2025.json", "status": "candidate", "review_receipt": None})
        self.pack_path.write_text(json.dumps(pack), encoding="utf8")
        book = ClaimBook.load(2025, root=self.root)
        self.assertTrue(book.has("x.test"))
        book.flag("x.test")
        self.assertIn("withholding", book.label)

    def test_a_missing_or_malformed_entry_is_an_error(self):
        self.edit_pack(claim_files=[{"id": "x", "file": "nope.json", "status": "candidate"}])
        with self.assertRaises(year_pack.YearPackError):
            year_pack.claim_files(year_pack.load_pack(2025, self.root))
        self.edit_pack(claim_files=[{"id": "x", "file": "extension-2025.json", "status": "maybe"}])
        with self.assertRaises(year_pack.YearPackError):
            year_pack.claim_files(year_pack.load_pack(2025, self.root))

    def test_a_changed_official_file_stops_figures(self):
        cache = self.tmp / "cache"
        cache.mkdir()
        book = ClaimBook.load(2025, root=self.root)
        doc = next(iter(book.documents.values()))
        (cache / doc["cache_filename"]).write_bytes(b"not the pinned file")
        stopped = ClaimBook.load(2025, root=self.root, source_dir=cache)
        self.assertFalse(stopped.figures_allowed)
        result = compare_pillar_3a(contributed=0, has_pension_fund=True, book=stopped)
        self.assertEqual(result.status, "cannot quantify yet")
        self.assertIn("does not match", result.reason)


if __name__ == "__main__":
    unittest.main()
