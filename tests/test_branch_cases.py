"""Fictional branch checks; arithmetic does not establish real eligibility."""
from __future__ import annotations

import copy
import os
import shutil
import tempfile
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from tests.pack_helpers import write_test_receipt
from tools.check_case_scope import check_case_scope, load_cases
from tools.validate_sources import validate_rule_bundle

ROOT = Path(__file__).resolve().parents[1]
BRANCHES = ROOT / "examples" / "fictional-2025" / "branches"
CASES = BRANCHES / "cases.json"
SOURCE_DIR = Path(os.environ.get("TAX_SKILL_SOURCE_DIR", ROOT / "documents" / "official"))
RECEIPT = ROOT / "rules" / "2025" / "source-review-2025.json"


def D(value):
    return Decimal(str(value))


class FictionalScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = load_cases(CASES)
        cls.cases = {item["id"]: item for item in data["cases"]}

    def test_expected_scope_for_every_case(self):
        for key, case in self.cases.items():
            with self.subTest(case=key):
                result = check_case_scope(case, BRANCHES)
                self.assertEqual(result["status"], case["expected_scope"])
                self.assertIn("source references are labels, not authenticated proof", result["warnings"])
                self.assertNotEqual(result["status"], "eligible")

    def test_explicit_blockers(self):
        expected = {
            "blocked_arrival_and_allocation": {"PARTIAL_YEAR_UNSUPPORTED", "INTERNATIONAL_ALLOCATION_UNSUPPORTED"},
            "blocked_unknown_ownership": {"MISSING_OR_INVALID_OWNERSHIP_SHARE"},
            "blocked_home_office": {"HOME_OFFICE_METHOD_UNRESOLVED"},
            "blocked_broker_security_valuation": {"MISSING_SECURITY_PRICE_OR_VALUATION_BASIS", "MISSING_SECURITIES_INCOME_DAILY_FX"},
            "blocked_foreign_bank_income_fx_basis": {"BANK_INCOME_FX_BASIS_UNRESOLVED"},
            "blocked_expired_voluntary_nov": {"VOLUNTARY_NOV_REQUIRES_DEADLINE_AND_ADVISOR_REVIEW"},
        }
        for key, reasons in expected.items():
            with self.subTest(case=key):
                result = check_case_scope(self.cases[key], BRANCHES)
                self.assertEqual(result["status"], "blocked")
                self.assertTrue(reasons.issubset(set(result["reasons"])), result)

    def test_wrong_year_and_unknown_or_missing_flags_block(self):
        original = self.cases["married_household_independent_branches"]
        mutations = [
            (lambda c: c.update(tax_year=2026), "UNSUPPORTED_TAX_YEAR"),
            (lambda c: c["scope"]["full_year_residency"].update(value="unknown"), "MISSING_FULL_YEAR_RESIDENCY"),
            (lambda c: c["scope"]["zh_tax_residency"].update(value="no"), "ZH_RESIDENCE_UNSUPPORTED"),
            (lambda c: c["scope"].pop("international_allocation"), "MISSING_INTERNATIONAL_ALLOCATION"),
            (lambda c: c["scope"]["home_office_deduction"].update(value="yes"), "HOME_OFFICE_METHOD_UNRESOLVED"),
            (lambda c: c["scope"]["voluntary_nov_considered"].update(value="yes"), "VOLUNTARY_NOV_REQUIRES_DEADLINE_AND_ADVISOR_REVIEW"),
        ]
        for change, expected in mutations:
            case = copy.deepcopy(original)
            change(case)
            with self.subTest(expected=expected):
                result = check_case_scope(case, BRANCHES)
                self.assertEqual(result["status"], "blocked")
                self.assertIn(expected, result["reasons"])

    def test_missing_numeric_input_or_source_blocks(self):
        case = copy.deepcopy(self.cases["owner_flat_independent_branch"])
        case["calculations"][0]["inputs"].pop("gross_property_yield")
        case["scope"]["positions"][0]["ownership_source"] = None
        result = check_case_scope(case, BRANCHES)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("MISSING_OR_INVALID_INPUT", result["reasons"])
        self.assertIn("MISSING_OWNERSHIP_SOURCE", result["reasons"])

    def test_unknown_joint_share_is_never_replaced_by_half(self):
        original = self.cases["blocked_unknown_ownership"]
        self.assertIsNone(original["scope"]["positions"][0]["share"])
        result = check_case_scope(original, BRANCHES)
        self.assertIn("MISSING_OR_INVALID_OWNERSHIP_SHARE", result["reasons"])
        self.assertIsNone(original["scope"]["positions"][0]["share"])

    def test_broker_cash_is_not_silently_relabelled_bank_deposit(self):
        case = copy.deepcopy(self.cases["blocked_unknown_ownership"])
        position = case["scope"]["positions"][0]
        position.update(kind="foreign_broker_cash", share="1")
        result = check_case_scope(case, BRANCHES)
        self.assertIn("BROKER_CASH_CLASSIFICATION_UNRESOLVED", result["reasons"])
        self.assertEqual(position["kind"], "foreign_broker_cash")

    def test_nonexistent_line_reference_is_not_accepted(self):
        case = copy.deepcopy(self.cases["married_household_independent_branches"])
        case["scope"]["full_year_residency"]["source"]["locator"] = "L999"
        result = check_case_scope(case, BRANCHES)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("MISSING_FULL_YEAR_RESIDENCY_SOURCE", result["reasons"])

    def test_chf_statement_is_a_presence_only_candidate_without_fx(self):
        # A fictitious local line tests the shape only. It is not authenticated
        # evidence, does not establish tax treatment and contains no FX quote.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(BRANCHES / "sources", root / "sources")
            (root / "sources" / "shape-only.txt").write_text(
                "Fictional tax-reporting statement: one owner; CHF 9 gross bank interest dated 31 December 2025.\n",
                encoding="utf8")
            case = copy.deepcopy(self.cases["married_household_independent_branches"])
            source = {"file": "sources/shape-only.txt", "locator": "L1"}
            case["scope"]["positions"] = [{"id": "fictitious-bank", "kind": "foreign_bank_balance",
                "share": "1", "ownership_source": source, "ownership_reason": "Fictional statement asserts one owner.",
                "income_status": "yes", "income_source": source, "income_ledger_id": "fixture-income",
                "gross_income": "9", "income_currency": "CHF", "income_date": "2025-12-31"}]
            result = check_case_scope(case, root)
            self.assertEqual(result["status"], "candidate_for_manual_review")
            self.assertIn("source references are labels, not authenticated proof", result["warnings"])
            self.assertNotIn("BANK_INCOME_FX_BASIS_UNRESOLVED", result["reasons"])

    def test_former_lower_earner_must_not_exceed_other(self):
        case = copy.deepcopy(self.cases["married_household_independent_branches"])
        item = next(x for x in case["calculations"] if x["kind"] == "two_earner")
        item["inputs"]["lower_remaining_income"] = "50000"
        self.assertIn("INCONSISTENT_LOWER_EARNER_INCOME", check_case_scope(case, BRANCHES)["reasons"])


@unittest.skipUnless((SOURCE_DIR / "zh-wegleitung-2025.pdf").is_file() and RECEIPT.is_file() and shutil.which("pdftotext"),
                     "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
class SourcedFictionalBranchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {x["id"]: x for x in load_cases(CASES)["cases"]}
        # the recorded receipt no longer matches the corrected rules file (see tests/pack_helpers.py): use a test receipt
        cls.bundle = validate_rule_bundle(ROOT / "rules" / "2025" / "zh-2025.json", ROOT / "rules" / "2025" / "field-map-zh.json", SOURCE_DIR,
                                          write_test_receipt(SOURCE_DIR))
        ids = {claim for c in cls.cases.values() for item in c["calculations"] for claim in item["claim_ids"]}
        ids.update({"nov.request.month", "nov.request.day"})
        cls.claims = {key: cls.bundle.claim(key) for key in ids}

    def amount(self, claim_id, jurisdiction):
        claim = self.claims[claim_id]
        self.assertEqual(claim.tax_year, 2025)
        self.assertIn(jurisdiction, claim.jurisdictions)
        self.assertTrue(claim.source["sha256"])
        self.assertGreater(claim.source["pdf_page"], 0)
        return claim.value

    def calculations(self, case_id, kind):
        return [x for x in self.cases[case_id]["calculations"] if x["kind"] == kind]

    def test_married_insurance_paid_amount_and_caps(self):
        case = self.calculations("married_household_independent_branches", "insurance")[0]
        x, expected = case["inputs"], case["expected"]
        paid = D(x["health_premiums"]) + D(x["accident_premiums"]) + D(x["savings_interest"]) - D(x["premium_reduction"])
        self.assertEqual(paid, D(expected["eligible_total"]))
        for jurisdiction, suffix in (("ZH", "zh"), ("DBST", "dbst")):
            cap = self.amount("insurance.married.covered." + suffix, jurisdiction) + D(x["qualifying_children"]) * self.amount("insurance.dependent_increment." + suffix, jurisdiction)
            self.assertEqual(cap, D(expected["cap_" + jurisdiction]))
            self.assertEqual(min(paid, cap), D(expected["deduction_" + jurisdiction]))
        self.assertEqual(self.bundle.field("deduction.insurance").paper_id, "270")

    def test_two_earner_boundaries_including_equality(self):
        cases = self.calculations("married_household_independent_branches", "two_earner")
        self.assertEqual({x["inputs"]["lower_remaining_income"] for x in cases},
                         {"0", "5700", "6100", "8600", "9200", "17200", "23800", "28200", "36000"})
        zh_cap = self.amount("two_earner.zh.maximum", "ZH")
        federal_rate = self.amount("two_earner.federal.rate", "DBST")
        federal_min = self.amount("two_earner.federal.minimum", "DBST")
        federal_max = self.amount("two_earner.federal.maximum", "DBST")
        self.assertEqual(federal_min, self.amount("two_earner.federal.equality_boundary", "DBST"))
        for case in cases:
            with self.subTest(case=case["id"]):
                lower = D(case["inputs"]["lower_remaining_income"])
                self.assertLessEqual(lower, D(case["inputs"]["other_remaining_income"]))
                zh = min(lower, zh_cap)
                dbst = lower if lower <= federal_min else min(max(lower * federal_rate, federal_min), federal_max)
                self.assertEqual(zh, D(case["expected"]["deduction_ZH"]))
                self.assertEqual(dbst, D(case["expected"]["deduction_DBST"]))
        self.assertEqual(self.bundle.field("deduction.two_earner").paper_id, "290")

    def test_childcare_and_child_spouse_social_deductions(self):
        childcare = self.calculations("married_household_independent_branches", "childcare")[0]
        x, expected = childcare["inputs"], childcare["expected"]
        self.assertLess(D(x["child_age"]), self.amount("childcare.age_limit", "ZH"))
        for jurisdiction, suffix in (("ZH", "zh"), ("DBST", "dbst")):
            result = min(D(x["qualifying_childcare"]), self.amount("childcare.cap." + suffix, jurisdiction))
            self.assertEqual(result, D(expected["deduction_" + jurisdiction]))
        social = self.calculations("married_household_independent_branches", "social")[0]
        child_count = D(social["inputs"]["qualifying_children"])
        self.assertEqual(child_count * self.amount("child.full.zh", "ZH"), D(social["expected"]["child_ZH"]))
        self.assertEqual(child_count * self.amount("child.full.dbst", "DBST"), D(social["expected"]["child_DBST"]))
        self.assertEqual(self.amount("spouse.social.dbst", "DBST"), D(social["expected"]["spouse_DBST"]))
        self.assertEqual(self.bundle.field("deduction.spouse").jurisdictions, ("DBST",))
        self.assertEqual(D(social["expected"]["child_ZH"]) + D(social["expected"]["spouse_ZH"]), D(social["expected"]["social_total_ZH"]))
        self.assertEqual(D(social["expected"]["child_DBST"]) + D(social["expected"]["spouse_DBST"]), D(social["expected"]["social_total_DBST"]))

    def test_property_comparison_uses_yield_not_market_value(self):
        rate = self.amount("property.maintenance.flat_rate", "ZH")
        # the 20% flat rate is the cantonal rule only (Wegleitung p. 29); the federal tax follows the LKV by building age
        # (property.federal.flat_rate_young / _old in the extension file), so the main claim must not cover DBST
        self.assertEqual(self.claims["property.maintenance.flat_rate"].jurisdictions, ("ZH",))
        for case_id in ("owner_flat_independent_branch", "owner_actual_independent_branch"):
            case = self.calculations(case_id, "property_maintenance")[0]
            x, expected = case["inputs"], case["expected"]
            with self.subTest(case=case_id):
                gross, actual, market = D(x["gross_property_yield"]), D(x["eligible_actual_cost"]), D(x["market_value"])
                flat = gross * rate
                self.assertNotEqual(flat, market * rate)
                self.assertEqual(flat, D(expected["flat_cost"]))
                self.assertEqual(actual, D(expected["actual_cost"]))
                selected = "flat" if flat > actual else "actual" if actual > flat else "tie"
                self.assertEqual(selected, expected["selected"])
                self.assertEqual(max(flat, actual), D(expected["selected_cost"]))
                self.assertEqual(gross - max(flat, actual), D(expected["remaining_yield"]))
        self.assertEqual(self.bundle.field("property.flat.1").paper_id, "5731")
        self.assertEqual(self.bundle.field("property.actual.1").paper_id, "5741")
        self.assertEqual(self.bundle.field("income.property.net").paper_id, "188")

    def test_expired_voluntary_nov_is_an_explicit_historical_scenario(self):
        case = self.cases["blocked_expired_voluntary_nov"]
        month = int(self.amount("nov.request.month", "ZH"))
        day = int(self.amount("nov.request.day", "ZH"))
        deadline = date(case["tax_year"] + 1, month, day)
        self.assertEqual(deadline, date(2026, 3, 31))
        self.assertGreater(date.fromisoformat(case["as_of"]), deadline)
        self.assertEqual(check_case_scope(case, BRANCHES)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
