"""G2: a pack is reviewed only with a receipt that matches the bytes; the tool that records a review refuses open findings."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pack_helpers import candidate_pack, review_pack, write_test_receipt  # noqa: E402
from vault_helpers import consent  # noqa: E402
from tools import year_pack  # noqa: E402
from tools.journey import Journey  # noqa: E402
from tools.record_review import ReviewRefused, record_review  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def jread(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "rules"
        candidate_pack(self.root)
        self.pack = self.root / "2025"

    def edit_pack(self, **changes):
        manifest = jread(self.pack / "pack.json")
        manifest.update(changes)
        (self.pack / "pack.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline="\n")

    def findings(self, files, **changes):
        data = {"reviewer": "A. Reviewer (fictional)", "date": "2026-12-01", "scope": "rules and field map vs. the guide",
                "verdict": "pass", "evidence": "notes kept by the reviewer", "files": files, "open_findings": []}
        if "reviewed_sha256" not in changes:        # the reviewer's hashes of the bytes read, taken from the files now
            data["reviewed_sha256"] = {n: year_pack.reviewed_bytes_digest(self.pack / n) for n in files if (self.pack / n).is_file()}
        data.update({k: v for k, v in changes.items() if v is not None})
        if changes.get("reviewed_sha256", 0) is None:
            data.pop("reviewed_sha256", None)
        path = self.tmp / "findings.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def unflag(self, *names):
        for name in names:
            data = jread(self.pack / name)
            data["candidate_only"] = False
            (self.pack / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


class EditedStatusTests(Base):
    def test_an_edited_status_line_alone_does_not_make_a_pack_reviewed(self):
        self.edit_pack(status="reviewed")
        policy = year_pack.figure_policy(2025, self.root)
        self.assertEqual(policy.status, "candidate")
        self.assertTrue(policy.filing_blocked)
        self.assertIn("candidate_only", policy.message)

    def test_the_filing_gate_stays_closed_for_an_edited_status_line(self):
        self.edit_pack(status="reviewed")
        journey = Journey.open(self.tmp / "profile", 2025, consent=consent("local"), rules_root=self.root, run_kind="synthetic")
        self.assertFalse(journey.filing_gate()[0])

    def test_the_main_receipt_is_checked_not_only_the_claim_files(self):
        self.unflag("zh-2025.json", "field-map-zh.json", "source-lock-2025.json")
        self.edit_pack(status="reviewed")
        policy = year_pack.figure_policy(2025, self.root)       # flags are off but the receipt has no scope and old hashes
        self.assertEqual(policy.status, "candidate")
        self.assertTrue(any(w in policy.message for w in ("scope", "changed after", "no entry")))

    def test_a_file_changed_after_its_review_demotes_the_pack(self):
        review_pack(self.root, 2025)
        self.assertEqual(year_pack.figure_policy(2025, self.root).status, "reviewed")
        data = jread(self.pack / "zh-2025.json")
        data["definitions"] = {"x": "changed after the review"}
        (self.pack / "zh-2025.json").write_text(json.dumps(data, indent=1), encoding="utf-8", newline="\n")
        policy = year_pack.figure_policy(2025, self.root)
        self.assertEqual((policy.status, policy.filing_blocked), ("candidate", True))
        self.assertIn("changed after its review", policy.message)


class TestDoubleTests(Base):
    @unittest.skipUnless(os.environ.get("TAX_SKILL_SOURCE_DIR") and shutil.which("pdftotext"),
                         "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
    def test_a_test_receipt_never_makes_a_pack_reviewed(self):
        import hashlib
        import os
        source = os.environ.get("TAX_SKILL_SOURCE_DIR")
        if not source or not (Path(source)).is_dir():
            self.skipTest("set TAX_SKILL_SOURCE_DIR to the pinned official sources to build a test receipt")
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "rules" / "2025").iterdir() if p.is_file()}
        receipt = write_test_receipt(source)
        self.assertNotIn(ROOT / "rules", receipt.resolve().parents)
        manifest = jread(self.pack / "pack.json")
        self.edit_pack(status="reviewed")
        shutil.copy(receipt, self.pack / manifest["files"]["review_receipt"])
        self.assertNotEqual(year_pack.load_pack(2025, self.root).status, "reviewed")
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "rules" / "2025").iterdir() if p.is_file()}
        self.assertEqual(before, after)


class ReviewedHashTests(Base):
    """The reviewer's sha256 is checked by the tool: the bytes with candidate_only put back to true must hash to it."""
    NAMES = ["zh-2025.json", "field-map-zh.json", "source-lock-2025.json", "extension-2025.json",
             "withholding-2025.json", "withholding-tariff-2025.json", "collection-2025.json"]

    def flip(self, *names):
        """The only change a review allows: candidate_only true to false, byte for byte (no reformatting)."""
        for name in names:
            data = (self.pack / name).read_bytes()
            self.assertEqual(data.count(b'"candidate_only": true'), 1)
            (self.pack / name).write_bytes(data.replace(b'"candidate_only": true', b'"candidate_only": false'))

    def digests(self):
        import hashlib
        return {name: hashlib.sha256((self.pack / name).read_bytes().replace(bytes([13, 10]), bytes([10]))).hexdigest() for name in self.NAMES}

    def test_the_reviewers_hashes_are_checked_stored_and_the_pack_becomes_reviewed(self):
        read = self.digests()
        self.flip(*self.NAMES)
        result = record_review(2025, self.findings(self.NAMES, reviewed_sha256=read), self.root)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(jread(self.pack / "source-review-2025.json")["reviewed_sha256"], {k: read[k] for k in self.NAMES[:3]})
        self.assertEqual(jread(self.pack / "pack.json")["claim_files"][0]["review_receipt"]["reviewed_sha256"], read[self.NAMES[3]])

    def test_a_file_changed_after_the_review_is_refused(self):
        read = self.digests()
        self.flip(*self.NAMES)
        path = self.pack / "zh-2025.json"
        path.write_bytes(path.read_bytes().replace(b"claims", b"Claims", 1))          # one more byte changed than the flag
        before = (self.pack / "pack.json").read_bytes()
        with self.assertRaises(ReviewRefused) as caught:
            record_review(2025, self.findings(self.NAMES, reviewed_sha256=read), self.root)
        self.assertIn("changed after the review", str(caught.exception))
        self.assertEqual((self.pack / "pack.json").read_bytes(), before)

    def test_a_wrong_hash_and_an_incomplete_map_are_refused(self):
        read = self.digests()
        self.flip(*self.NAMES)
        for bad in ({**read, "zh-2025.json": "0" * 64}, {k: v for k, v in read.items() if k != "zh-2025.json"}):
            with self.subTest(map=len(bad)), self.assertRaises(ReviewRefused):
                record_review(2025, self.findings(self.NAMES, reviewed_sha256=bad), self.root)

    def test_a_file_that_was_reformatted_is_refused_even_if_the_flag_is_right(self):
        read = self.digests()
        self.unflag(*self.NAMES)                                                      # json.dumps: a reformatted file
        with self.assertRaises(ReviewRefused):
            record_review(2025, self.findings(self.NAMES, reviewed_sha256=read), self.root)


class HandEditedReceiptTests(Base):
    """A receipt is an unsigned record inside the repository. The gate compares the hash in the receipt with the file and,
    since this round, the hash of the bytes the reviewer read with the file as it stands (only candidate_only may differ)."""
    def reviewed(self):
        names = ReviewedHashTests.NAMES
        for name in names:
            data = (self.pack / name).read_bytes()
            (self.pack / name).write_bytes(data.replace(b'"candidate_only": true', b'"candidate_only": false'))
        self.assertEqual(record_review(2025, self.findings(names), self.root)["status"], "reviewed")

    def test_the_review_tool_refuses_findings_without_the_reviewers_hashes(self):
        names = ReviewedHashTests.NAMES
        for name in names:
            data = (self.pack / name).read_bytes()
            (self.pack / name).write_bytes(data.replace(b'"candidate_only": true', b'"candidate_only": false'))
        before = (self.pack / "pack.json").read_bytes()
        with self.assertRaisesRegex(ReviewRefused, "reviewed_sha256 is required"):
            record_review(2025, self.findings(names, reviewed_sha256=None), self.root)
        self.assertEqual((self.pack / "pack.json").read_bytes(), before)

    def test_editing_a_rule_and_its_receipt_hash_by_hand_no_longer_opens_the_gate(self):
        self.reviewed()
        self.assertEqual(year_pack.figure_policy(2025, self.root).status, "reviewed")
        path = self.pack / "zh-2025.json"
        path.write_bytes(path.read_bytes().replace(b"claims", b"Claims", 1))
        receipt = jread(self.pack / "source-review-2025.json")
        receipt["reviewed_files"]["rules/2025/zh-2025.json"] = year_pack.claim_file_digest(path)   # the hand edit of one hash
        (self.pack / "source-review-2025.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8", newline=chr(10))
        policy = year_pack.figure_policy(2025, self.root)
        self.assertEqual((policy.status, policy.filing_blocked), ("candidate", True))
        self.assertIn("not the file the reviewer read", policy.message)

    def test_a_claim_file_edited_with_its_receipt_hash_is_a_candidate_too(self):
        self.reviewed()
        path = self.pack / "withholding-2025.json"
        path.write_bytes(path.read_bytes().replace(b"claims", b"Claims", 1))
        manifest = jread(self.pack / "pack.json")
        for entry in manifest["claim_files"]:
            if entry["file"] == path.name:
                entry["review_receipt"]["sha256"] = year_pack.claim_file_digest(path)
        (self.pack / "pack.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8", newline=chr(10))
        files = {f.id: f for f in year_pack.claim_files(year_pack.load_pack(2025, self.root))}
        self.assertEqual(files["withholding"].status, "candidate")
        self.assertTrue(any("not the one the reviewer read" in p for p in files["withholding"].problems))

    def test_rewriting_both_hashes_is_not_detected_because_the_receipt_is_unsigned(self):
        """The honest limit, written down as a test: someone who rewrites the file and both hashes passes the gate."""
        self.reviewed()
        path = self.pack / "zh-2025.json"
        path.write_bytes(path.read_bytes().replace(b"claims", b"Claims", 1))
        receipt = jread(self.pack / "source-review-2025.json")
        receipt["reviewed_files"]["rules/2025/zh-2025.json"] = year_pack.claim_file_digest(path)
        receipt["reviewed_sha256"]["zh-2025.json"] = year_pack.reviewed_bytes_digest(path)
        (self.pack / "source-review-2025.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8", newline=chr(10))
        self.assertEqual(year_pack.figure_policy(2025, self.root).status, "reviewed")


class RecordReviewTests(Base):
    def test_open_findings_are_refused_and_nothing_is_written(self):
        before = (self.pack / "pack.json").read_bytes()
        self.unflag("zh-2025.json")
        with self.assertRaises(ReviewRefused):
            record_review(2025, self.findings(["zh-2025.json"], open_findings=["page 12 unclear"]), self.root)
        self.assertEqual((self.pack / "pack.json").read_bytes(), before)

    def test_a_file_that_still_says_candidate_only_is_refused(self):
        with self.assertRaises(ReviewRefused):
            record_review(2025, self.findings(["zh-2025.json"]), self.root)

    def test_missing_reviewer_failed_verdict_and_foreign_file_are_refused(self):
        self.unflag("zh-2025.json")
        for changes in ({"reviewer": ""}, {"verdict": "fail"}, {"files": ["other.json"]}, {"date": "12.11.2026"}):
            with self.subTest(changes=changes), self.assertRaises(ReviewRefused):
                record_review(2025, self.findings(changes.get("files", ["zh-2025.json"]), **{k: v for k, v in changes.items() if k != "files"}), self.root)

    def test_a_full_review_in_one_command_makes_the_pack_reviewed(self):
        names = ["zh-2025.json", "field-map-zh.json", "source-lock-2025.json", "extension-2025.json",
                 "withholding-2025.json", "withholding-tariff-2025.json", "collection-2025.json"]
        self.unflag(*names)
        result = record_review(2025, self.findings(names), self.root)
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(result["still_open"], [])
        policy = year_pack.figure_policy(2025, self.root)
        self.assertEqual((policy.status, policy.filing_blocked), ("reviewed", False))
        receipt = jread(self.pack / "source-review-2025.json")
        self.assertEqual((receipt["reviewer"], receipt["reviewed_at"]), ("A. Reviewer (fictional)", "2026-12-01"))
        self.assertTrue(receipt["scope"])
        self.assertEqual({f.status for f in year_pack.claim_files(year_pack.load_pack(2025, self.root))}, {"reviewed"})

    def test_a_partial_review_leaves_the_rest_open(self):
        self.unflag("zh-2025.json")
        result = record_review(2025, self.findings(["zh-2025.json"]), self.root)
        self.assertEqual(result["status"], "candidate")
        self.assertTrue(result["still_open"])

    def test_command_line_refuses_with_open_findings(self):
        self.unflag("zh-2025.json")
        path = self.findings(["zh-2025.json"], open_findings=["x"])
        run = subprocess.run([sys.executable, str(ROOT / "tools" / "record_review.py"), "--year", "2025", "--findings",
                              str(path), "--rules-root", str(self.root)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("open", run.stderr)


if __name__ == "__main__":
    unittest.main()
