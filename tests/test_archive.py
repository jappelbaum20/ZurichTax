"""G10: outputs of a year in the vault (both backends, one schema), assessment and final bill later, variance,
and the read-only local pack. Fictional data only."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tools import archive as ar  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from tools.storage.notion_backend import SensitiveValueError  # noqa: E402
from tools.storage.schema import ValidationError  # noqa: E402
from vault_helpers import FICTIONAL_AHV, TempCase, consent  # noqa: E402


class ArchiveBase(TempCase):
    def backends(self):
        yield "local", self.local()
        yield "memory", self.memory()
        yield "notion", self.notion()[1]

    def fill(self, vault, year=2025):
        ar.record_estimate(vault, year, {"total_tax": "9000.50", "income.total": 60200})
        ar.record_choices(vault, year, [{"topic": "Professional costs", "options": [{"option": "Flat", "chf": 2850},
                                         {"option": "Actual", "chf": 4500}], "choice": "Actual", "approved": True,
                                         "reason": "Costs are higher than the flat amount."}])
        ar.record_filing(vault, year, "2026-03-15", {"income.total": "60200.00", "insurance.health": 1200.4})
        ar.record_lessons(vault, year, ["Keep the bank statements together."], ["Order the salary certificate in January."])


class OutputTests(ArchiveBase):
    def test_every_backend_holds_the_same_outputs(self):
        exports = []
        for name, vault in self.backends():
            with self.subTest(name):
                self.fill(vault)
                row = vault.get("tax_years", "2025")
                self.assertEqual(row["filed_on"], "2026-03-15")
                self.assertIn("salary certificate", row["reminders"])
                self.assertEqual(vault.get("deductions", "2025:Professional costs")["reason"][:5], "Costs")
                self.assertEqual(ar.results_for(vault, 2025)["income.total"],
                                 {"estimate": Decimal("60200"), "filed": Decimal("60200")})
                exports.append(json.dumps(vault.export()["collections"]["results"], sort_keys=True))
        self.assertEqual(len(set(exports)), 1)

    def test_assessment_and_final_bill_months_later_keep_the_filed_figure(self):
        vault = self.local()
        self.fill(vault)
        ar.record_assessment(vault, 2025, {"income.total": "60500.00", "total_tax": "9100.00"}, "2026-08-01")
        ar.record_final_bill(vault, 2025, "9120.00", "2026-09-10")
        res = ar.results_for(vault, 2025)
        self.assertEqual(res["income.total"]["filed"], Decimal("60200"))
        v = ar.variance(vault, 2025)
        rows = {r["field"]: r for r in v["rows"]}
        self.assertEqual(rows["income.total"]["assessment_vs_filed"], Decimal("300"))
        self.assertEqual(rows["total_tax"]["final_vs_estimate"], Decimal("119.50"))
        self.assertIn("higher by CHF 300", v["text"])
        year = vault.get("tax_years", "2025")
        self.assertEqual((year["filed_on"], year["assessment_on"], year["final_bill_on"]),
                         ("2026-03-15", "2026-08-01", "2026-09-10"))

    def test_bad_dates_and_amounts_are_refused(self):
        vault = self.local()
        with self.assertRaises(ar.ArchiveError):
            ar.record_filing(vault, 2025, "15.03.2026", {"a": 1})
        with self.assertRaises(ar.ArchiveError):
            ar.record_estimate(vault, 2025, {"a": "abc"})

    def test_batch_correction_validates_before_writing_and_can_be_retried(self):
        vault = self.local()
        ids = ar.record_estimate(vault, 2025, {"a": 1, "b": 2})
        before = vault.export()["collections"]["results"]
        with patch.object(vault, "upsert", wraps=vault.upsert) as upsert:
            with self.assertRaises(ar.ArchiveError):
                ar.record_estimate(vault, 2025, {"a": 3, "b": "invalid"})
            upsert.assert_not_called()
            self.assertEqual(vault.export()["collections"]["results"], before)

            self.assertEqual(ar.record_estimate(vault, 2025, {"a": 3, "b": 4}), ids)
            self.assertEqual([call.args[1]["id"] for call in upsert.call_args_list], ids)
        self.assertEqual(ar.results_for(vault, 2025), {"a": {"estimate": 3}, "b": {"estimate": 4}})

    def test_batch_with_a_later_schema_failure_writes_nothing(self):
        vault = self.local()
        ar.record_estimate(vault, 2025, {"a": 1})
        before = vault.export()["collections"]["results"]
        with patch.object(vault, "upsert", wraps=vault.upsert) as upsert:
            with self.assertRaises(ValidationError):
                ar.record_estimate(vault, 2025, {"a": 3, "": 4})          # the schema refuses an empty field name
            upsert.assert_not_called()
        self.assertEqual(vault.export()["collections"]["results"], before)

    def test_batch_with_a_later_outgoing_guard_failure_writes_nothing(self):
        fake, vault = self.notion(c=consent(ahv="local_only"))
        ar.record_estimate(vault, 2025, {"a": 1})
        before = json.dumps(fake.rows, sort_keys=True)
        with patch.object(vault, "upsert", wraps=vault.upsert) as upsert:
            with self.assertRaises(SensitiveValueError):
                ar.record_estimate(vault, 2025, {"a": 3, f"note {FICTIONAL_AHV}": 4})
            upsert.assert_not_called()
        self.assertEqual(json.dumps(fake.rows, sort_keys=True), before)
        self.assertNotIn(FICTIONAL_AHV, json.dumps(fake.calls))

    def test_nothing_to_compare_says_so(self):
        vault = self.local()
        self.assertIn("nothing to compare", ar.variance(vault, 2025)["text"])


class PackTests(ArchiveBase):
    def test_pack_is_complete_read_only_and_checksummed(self):
        vault = self.local()
        self.fill(vault)
        original = self.folder / "documents" / "salary.pdf"
        original.parent.mkdir()
        original.write_text("fictional salary certificate", encoding="utf-8")
        vault.upsert("documents", {"id": "2025:salary-certificate", "tax_year": 2025, "document_id": "salary-certificate",
                                   "person": None, "status": "received", "owner": None, "reason": None,
                                   "kept_locally_at": str(original)})
        sheet = self.folder / "entry-sheet.json"
        sheet.write_text(json.dumps({"tax_year": 2025, "entries": []}), encoding="utf-8")
        out = self.folder / "pack"
        info = ar.build_year_pack(vault, 2025, out, entry_sheet=sheet, claims_used=["x.claim"])
        for name in ("entry-sheet.json", "choices.json", "estimate.json", "documents.json", "sources.json",
                     "results.json", "year.json", "carry-forward.json", "variance.txt", "README.txt", ar.MANIFEST):
            self.assertIn(name, info["files"])
        self.assertEqual(ar.verify_year_pack(out), [])
        self.assertTrue(ar.is_read_only(out))
        docs = json.loads((out / "documents.json").read_text(encoding="utf-8"))
        self.assertEqual(docs[0]["kept_locally_at"], str(original))
        self.assertEqual(docs[0]["sha256_of_original"], ar.sha256_file(original))
        self.assertFalse(any(p.name == "salary.pdf" for p in out.rglob("*")))        # referenced, never copied
        sources = json.loads((out / "sources.json").read_text(encoding="utf-8"))
        self.assertEqual(sources["pack_status"], "reviewed")
        self.assertTrue(sources["official_sources"] and sources["claims_used"] == ["x.claim"])
        with self.assertRaises(PermissionError):
            (out / "choices.json").write_text("changed", encoding="utf-8")
        os.chmod(out / "choices.json", 0o600)                                          # a deliberate change is detected
        (out / "choices.json").write_text("[]", encoding="utf-8")
        self.assertIn("choices.json was changed", ar.verify_year_pack(out))
        with self.assertRaises(ar.ArchiveError):                                       # a frozen pack is not overwritten
            ar.build_year_pack(vault, 2025, out)

    def test_nothing_in_the_pack_reaches_notion(self):
        fake, vault = self.notion()
        self.fill(vault)
        out = self.folder / "pack"
        ar.build_year_pack(vault, 2025, out)
        self.assertNotIn(str(out), json.dumps(fake.rows))


if __name__ == "__main__":
    unittest.main()
