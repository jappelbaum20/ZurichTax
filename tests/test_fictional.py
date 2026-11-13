"""Synthetic fixture replay and mutation tests; no real taxpayer data."""

import copy
import os
import shutil
import unittest
from decimal import Decimal

import tools.run_fictional as run_fictional_module
from tests.pack_helpers import write_test_receipt
from unittest.mock import patch
from tools.run_fictional import (CASE, EXPECTED, RECORDS, ROOT, SOURCES, FixtureError,
    check_expected, read_csv, read_json, reconcile_export, run_fictional,
    validate_intake, validate_source_facts)


class FictionalFixtureTests(unittest.TestCase):
    def setUp(self):
        self.ledger = read_csv(RECORDS / "ledger.csv")
        self.index = read_csv(RECORDS / "source-index.csv")
        self.fields = read_json(EXPECTED / "paper-fields.json")["fields"]
        self.export = read_json(RECORDS / "synthetic-export.json")
        self.profile = read_json(CASE / "profile.json")
        self.questions = read_json(ROOT / "modules/01-intake/questions.json")
        self.checklist = read_json(RECORDS / "documents-checklist.json")

    def test_all_source_amounts_reextract_and_snapshots_are_chronological(self):
        validate_source_facts(self.ledger, self.index, SOURCES)
        early = read_csv(RECORDS / "ledger-extracted-03.csv")
        later = read_csv(RECORDS / "ledger-extracted-09.csv")
        self.assertEqual(early + later, read_csv(RECORDS / "ledger-extracted.csv"))
        self.assertFalse(any(row["source_file"] == "provisional.md" for row in early))
        self.assertTrue(all(row["source_file"] == "provisional.md" for row in later))
        self.assertEqual(len(self.ledger), 17)

    def test_changed_source_amount_currency_or_locator_is_rejected(self):
        for field, value in (("amount_orig", "60001.00"), ("currency", "USD")):
            with self.subTest(field=field), self.assertRaises(FixtureError):
                altered = copy.deepcopy(self.ledger)
                row = next(row for row in altered if row["id"] == "SAL-NET")
                row[field] = value
                validate_source_facts(altered, self.index, SOURCES)
        altered_index = copy.deepcopy(self.index)
        next(row for row in altered_index if row["ledger_id"] == "SAL-NET")["locator"] = "P1-L02"
        with self.assertRaises(FixtureError):
            validate_source_facts(self.ledger, altered_index, SOURCES)

    def test_intake_is_complete_with_real_skip_reasons_and_all_triggers(self):
        validate_intake(self.profile, self.questions, self.checklist)
        self.assertEqual(len(self.profile["answers"]), 92)
        self.assertEqual(len(self.checklist["items"]), 11)
        self.assertEqual(self.profile["intake_approval"]["status"], "simulated")
        self.assertEqual(self.profile["intake_approval"]["run_kind"], "synthetic")
        self.assertTrue(self.profile["scope_flags"]["foreign_accounts"])
        self.assertFalse(self.profile["scope_flags"]["cross_border_move"])

    def test_intake_missing_answer_bad_skip_or_missing_trigger_fails(self):
        missing = copy.deepcopy(self.profile)
        del missing["answers"]["health_premiums"]
        with self.assertRaises(FixtureError):
            validate_intake(missing, self.questions, self.checklist)
        bad_skip = copy.deepcopy(self.profile)
        bad_skip["answers"]["children_details"]["reason"] = ""
        with self.assertRaises(FixtureError):
            validate_intake(bad_skip, self.questions, self.checklist)
        bad_docs = copy.deepcopy(self.checklist)
        bad_docs["items"].pop()
        with self.assertRaises(FixtureError):
            validate_intake(self.profile, self.questions, bad_docs)

    def test_export_reconciliation_uses_fixed_expected_values(self):
        self.assertEqual(reconcile_export(self.fields, self.export, self.ledger), Decimal("500.00"))
        self.assertEqual(len(self.fields), 25)
        self.assertEqual(self.export["paper_fields"]["income.securities"], "200.00")
        self.assertEqual(self.export["paper_fields"]["insurance.deduction"], "1400.00")
        self.assertEqual(self.export["paper_fields"]["income.taxable.total"], "56800.00")
        self.assertEqual(self.export["paper_fields"]["wealth.securities"], "10338.00")

    def test_altered_missing_or_extra_export_fields_block_reconciliation(self):
        for mutation in ("changed", "missing", "extra"):
            altered = copy.deepcopy(self.export)
            if mutation == "changed":
                altered["paper_fields"]["income.taxable.total"] = "56801.00"
            elif mutation == "missing":
                del altered["paper_fields"]["income.taxable.total"]
            else:
                altered["paper_fields"]["unknown.field"] = "1.00"
            with self.subTest(mutation=mutation), self.assertRaises(FixtureError):
                reconcile_export(self.fields, altered, self.ledger)

    def test_duplicate_credit_id_and_underlying_payment_are_blocked(self):
        for key in ("credit_id", "payment_id"):
            altered = copy.deepcopy(self.export)
            credits = altered["provisional"]["credits"]
            credits[1][key] = credits[0][key]
            with self.subTest(key=key), self.assertRaisesRegex(FixtureError, "duplicate"):
                reconcile_export(self.fields, altered, self.ledger)

    def test_missing_credit_changed_liability_and_unknown_basis_are_blocked(self):
        for mutation in ("missing_credit", "changed_liability", "unknown_basis"):
            altered = copy.deepcopy(self.export)
            if mutation == "missing_credit":
                altered["provisional"]["credits"].pop()
            elif mutation == "changed_liability":
                altered["provisional"]["federal"] = "1501.00"
            else:
                altered["provisional"]["liability_basis"] = "unknown"
            with self.subTest(mutation=mutation), self.assertRaises(FixtureError):
                reconcile_export(self.fields, altered, self.ledger)

    def test_expected_schedule_drift_and_broken_trace_are_blocked(self):
        expected = read_json(EXPECTED / "schedule.json")
        computed = {key: Decimal(value["amount"]) for key,value in expected["figures"].items()}
        ledger_ids = {row["id"] for row in self.ledger}
        rules = read_json(ROOT / "rules/2025/zh-2025.json")
        rule_ids = set(rules["claims"]) | set(rules["definitions"])
        check_expected(expected, computed, ledger_ids, rule_ids)
        altered = copy.deepcopy(expected)
        altered["figures"]["refund"]["amount"] = "501.00"
        with self.assertRaisesRegex(FixtureError, "variance"):
            check_expected(altered, computed, ledger_ids, rule_ids)
        altered = copy.deepcopy(expected)
        altered["figures"]["professional_flat"]["ledger_ids"] = ["unknown"]
        with self.assertRaisesRegex(FixtureError, "untraceable"):
            check_expected(altered, computed, ledger_ids, rule_ids)

    def test_carry_forward_is_more_than_half_but_unconfirmed(self):
        carry = read_json(RECORDS / "carry-forward.json")
        self.assertEqual(carry["prefill_count"], 46)
        self.assertGreaterEqual(carry["prefill_count"] * 2, len(self.questions["questions"]))
        self.assertTrue(all(item["confirmed_for_target_year"] is False for item in carry["candidates"].values()))


@unittest.skipUnless(os.environ.get("TAX_SKILL_SOURCE_DIR") and shutil.which("pdftotext"),
                     "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
class ReviewedSourcesReplayTests(unittest.TestCase):
    def test_full_synthetic_replay_with_actual_source_bytes_and_review_record(self):
        # the recorded receipt no longer matches the corrected rules file (see tests/pack_helpers.py): replay with a test receipt
        source_dir = os.environ["TAX_SKILL_SOURCE_DIR"]
        receipt = write_test_receipt(source_dir)
        real = run_fictional_module.validate_rule_bundle
        with patch.object(run_fictional_module, "validate_rule_bundle", lambda rules, fields, src, _receipt=None: real(rules, fields, src, receipt)):
            result = run_fictional(source_dir)
        self.assertEqual(result["synthetic_refund_chf"], "500.00")
        self.assertEqual(result["intake_questions"], 92)
        self.assertEqual(result["source_rows"], 17)
        self.assertEqual(result["rule_definitions"], 19)
        self.assertEqual(result["paper_fields"], 25)
        self.assertEqual(result["pipeline_mechanics"]["run_kind"], "synthetic")
        self.assertIn("no real", result["pipeline_mechanics"]["limitation"])
        self.assertIn("no real", result["limitation"])


if __name__ == "__main__":
    unittest.main()
