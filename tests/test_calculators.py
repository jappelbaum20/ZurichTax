"""Synthetic arithmetic, metadata boundary and fail-closed calculator tests.

Fixture numbers and mock metadata are invented. They do not validate a source
or authorize a real tax result. No private tax data is used.
"""

import json
import os
import shutil
import tempfile
import unittest
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tests.pack_helpers import write_test_receipt
from tools.calculators import (
    CalculationError, OtherProfessionalExpense, OwnershipEvidence, SourceAmount,
    TaxCredit, TaxLiability, _check_fx_claim, _check_professional_claim, _claim,
    compare_professional_other_expenses, convert_fx, estimate_refund,
    home_office_deduction, illustrate_fx, illustrate_professional_comparison,
    illustrate_supplied_allocation,
)
from tools.validate_sources import RuleBundle, SourceValidationError, _check_receipt, validate_rule_bundle


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests/cases/calculators-2025.json").read_text(encoding="utf-8"))


class SyntheticArithmeticTests(unittest.TestCase):
    def test_fx_golden_examples_include_per_100_quote(self):
        for case in FIXTURE["fx"]:
            with self.subTest(case=case):
                result = illustrate_fx(amount=case["amount"], rate=case["rate"],
                                       per_units=case["per_units"], share=case["share"])
                self.assertEqual(result.status, "illustration_only")
                self.assertEqual(result.values["amount_chf"], Decimal(case["amount_chf"]))
                self.assertEqual(result.values["declared_chf"], Decimal(case["declared_chf"]))

    def test_professional_comparison_golden_minimum_maximum_and_tie(self):
        for case in FIXTURE["professional_other"]:
            with self.subTest(case=case):
                result = illustrate_professional_comparison(**{key: case[key] for key in
                    ("net_income", "rate", "minimum", "maximum", "actual_other")})
                self.assertEqual(result.status, "illustration_only")
                self.assertEqual(result.values["flat"], Decimal(case["flat"]))
                self.assertEqual(result.values["higher"], Decimal(case["higher"]))
                self.assertEqual(result.values["higher_option"], case["higher_option"])

    def test_home_office_allocation_is_never_a_deduction(self):
        with self.assertRaises(CalculationError):
            home_office_deduction(expense="1800", allocation_share="0.1")
        case = FIXTURE["home_office_arithmetic"]
        result = illustrate_supplied_allocation(expense=case["expense"],
            allocation_share=case["allocation_share"], source_evidence="synthetic expense source",
            allocation_evidence="synthetic supplied allocation")
        self.assertEqual(result.values["allocated_amount"], Decimal(case["allocated_amount"]))
        self.assertEqual(result.status, "illustration_only_not_deductible")
        with self.assertRaises(CalculationError):
            illustrate_supplied_allocation(expense="1", allocation_share="0.2",
                                          source_evidence="[PENDING]", allocation_evidence="source")

    def test_reject_float_nonfinite_negative_and_out_of_range_values(self):
        cases = [
            {"amount": 1.1, "rate": "1", "per_units": "1", "share": "1"},
            {"amount": "NaN", "rate": "1", "per_units": "1", "share": "1"},
            {"amount": "Infinity", "rate": "1", "per_units": "1", "share": "1"},
            {"amount": "-1", "rate": "1", "per_units": "1", "share": "1"},
            {"amount": "1", "rate": "0", "per_units": "1", "share": "1"},
            {"amount": "1", "rate": "1", "per_units": "10", "share": "1"},
            {"amount": "1", "rate": "1", "per_units": "1", "share": "1.01"},
            {"amount": "1", "rate": "1", "per_units": "1", "share": "-0.1"},
            {"amount": True, "rate": "1", "per_units": "1", "share": "1"},
            {"amount": "1e100", "rate": "1", "per_units": "1", "share": "1"},
        ]
        for case in cases:
            with self.subTest(case=case), self.assertRaises(CalculationError):
                illustrate_fx(**case)

    def test_professional_invalid_rate_bounds_and_negative_expenses(self):
        base = {"net_income": "1000", "rate": "0.05", "minimum": "100", "maximum": "500", "actual_other": "0"}
        for change in ({"rate": "0"}, {"rate": "1.01"}, {"net_income": "0"},
                       {"minimum": "501"}, {"actual_other": "-1"}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                illustrate_professional_comparison(**{**base, **change})


class CalculatorEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.source = SourceAmount(ledger_id="synthetic-row", position_id="position-a", amount="12500",
                                   currency="JPY", tax_year=2025, source_file="synthetic statement", locator="page 1")
        self.ownership = OwnershipEvidence(position_id="position-a", share="0.4", tax_year=2025,
                                           source_file="synthetic owner proof", locator="page 1", reason="documented share")
        self.fx = dict(bundle=None, source_amount=self.source, ownership=self.ownership, jurisdiction="ZH",
                       rate_basis="year_end", value_kind="asset", position_type="foreign_bank_balance",
                       instrument_evidence="bank statement", basis_evidence="source basis locator",
                       partial_year=False, residency_evidence="residence period proof", international_allocation=False,
                       allocation_evidence="allocation applicability checked", valuation_date="2025-12-31")
        self.professional = dict(bundle=None, tax_year=2025, jurisdiction="ZH", net_employment_income="40000",
                                 salary_source="synthetic salary", salary_locator="page 1",
                                 employment_kind="primary", full_year_employment=True, full_year_residency=True,
                                 residency_evidence="documented residence", eligibility_evidence="documented full-year eligibility",
                                 actual_expenses=[], completeness_evidence="all relevant expenses considered")

    def test_rule_calculations_fail_without_verified_bundle(self):
        with self.assertRaises(CalculationError):
            convert_fx(**self.fx)
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**self.professional)
        self.fx["bundle"] = {"verified": True, "tax_year": 2025}
        with self.assertRaises(CalculationError):
            convert_fx(**self.fx)
        self.professional["bundle"] = {"verified": True, "tax_year": 2025}
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**self.professional)

    def test_source_bytes_and_independent_receipt_are_required(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(SourceValidationError):
                validate_rule_bundle(ROOT / "rules/2025/zh-2025.json", ROOT / "rules/2025/field-map-zh.json", directory)
        with self.assertRaisesRegex(SourceValidationError, "receipt"):
            _check_receipt(None, {}, {})
        with self.assertRaises(SourceValidationError):
            RuleBundle(_token=object())

    def test_fx_basis_date_year_ownership_and_partial_year_blocked(self):
        cases = [
            {"rate_basis": "annual_average"}, {"valuation_date": "2024-12-31"},
            {"value_kind": "income"}, {"jurisdiction": "other"},
            {"partial_year": True}, {"partial_year": None},
            {"international_allocation": True}, {"international_allocation": None},
            {"position_type": "foreign_cash"}, {"position_type": "security"}, {"instrument_evidence": "unknown"},
            {"basis_evidence": "unverified"}, {"residency_evidence": "[PENDING]"},
            {"ownership": replace(self.ownership, position_id="other")},
            {"ownership": replace(self.ownership, tax_year=2024)},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(CalculationError):
                convert_fx(**{**self.fx, **change})

    def test_ownership_must_be_explicit_and_within_bounds(self):
        for change in ({"share": "1.1"}, {"share": "-0.1"}, {"reason": ""},
                       {"source_file": "unknown"}, {"locator": "[PENDING]"}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                replace(self.ownership, **change)
        self.assertEqual(self.ownership.share, Decimal("0.4"))
        self.assertEqual(self.ownership.reason, "documented share")

    def test_fx_claim_rejects_wrong_metadata_and_units(self):
        sample = dict(value=Decimal("0.65"), per_units=Decimal("100"), tax_year=2025,
                      currency="JPY", basis="year_end", jurisdictions=("ZH", "DBST"),
                      unit="CHF_per_100_JPY", source={"document_id": "synthetic-metadata"})
        expected = dict(tax_year=2025, currency="JPY", basis="year_end", jurisdiction="ZH")
        self.assertEqual(_check_fx_claim(SimpleNamespace(**sample), **expected), (Decimal("0.65"), Decimal("100")))
        for change in ({"tax_year": 2024}, {"currency": "USD"}, {"basis": "annual_average"},
                       {"jurisdictions": ("DBST",)}, {"unit": "CHF_per_1_JPY"},
                       {"per_units": Decimal("1")}, {"value": Decimal("0")}, {"source": {}}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                _check_fx_claim(SimpleNamespace(**{**sample, **change}), **expected)

    def test_professional_claim_metadata_is_year_unit_basis_and_jurisdiction_specific(self):
        sample = dict(tax_year=2025, unit="fraction_of_net_salary", basis="net_salary",
                      currency=None, jurisdictions=("ZH", "DBST"), source={"document_id": "synthetic-metadata"})
        expected = dict(part="rate", tax_year=2025, jurisdiction="ZH")
        _check_professional_claim(SimpleNamespace(**sample), **expected)
        for change in ({"tax_year": 2024}, {"unit": "percent"}, {"basis": "gross_salary"},
                       {"currency": "CHF"}, {"jurisdictions": ("DBST",)}, {"source": {}}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                _check_professional_claim(SimpleNamespace(**{**sample, **change}), **expected)
        cap = {**sample, "unit": "CHF_per_year", "basis": "calendar_year", "currency": "CHF"}
        _check_professional_claim(SimpleNamespace(**cap), part="maximum", tax_year=2025, jurisdiction="ZH")
        with self.assertRaises(CalculationError):
            _check_professional_claim(SimpleNamespace(**{**cap, "unit": "CHF"}), part="minimum", tax_year=2025, jurisdiction="ZH")

    def test_missing_claim_blocks_calculation(self):
        class MissingClaim:
            def claim(self, claim_id):
                raise KeyError(claim_id)
        with self.assertRaises(CalculationError):
            _claim(MissingClaim(), "professional.other.rate")

    def test_professional_short_employment_missing_classification_and_duplicates_blocked(self):
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**{**self.professional, "full_year_employment": False})
        for change in ({"full_year_residency": False}, {"employment_kind": "secondary"}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                compare_professional_other_expenses(**{**self.professional, **change})
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**{**self.professional, "eligibility_evidence": "unknown"})
        for category in ("commute", "meals", "education", "unknown"):
            with self.subTest(category=category), self.assertRaises(CalculationError):
                OtherProfessionalExpense(ledger_id="expense-a", amount_chf="10", tax_year=2025,
                    category=category, source_file="receipt", locator="page 1", classification_evidence="source",
                    home_office_related=False, reimbursement_status="none", reimbursement_evidence="receipt")
        item = OtherProfessionalExpense(ledger_id="expense-a", amount_chf="10", tax_year=2025,
            category="other_professional", source_file="receipt", locator="page 1", classification_evidence="source",
            home_office_related=False, reimbursement_status="none", reimbursement_evidence="receipt")
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**{**self.professional, "actual_expenses": [item, item]})
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**{**self.professional, "actual_expenses": [replace(item, tax_year=2024)]})
        with self.assertRaises(CalculationError):
            replace(item, classification_evidence="unverified")
        for change in ({"home_office_related": True}, {"home_office_related": None},
                       {"reimbursement_status": "unknown"}, {"reimbursement_evidence": "pending"}):
            with self.subTest(change=change), self.assertRaises(CalculationError):
                replace(item, **change)

    def test_fx_control_flow_with_isolated_mock_bundle(self):
        # This test replaces the trust gate in its own process only. The invented
        # claim tests arithmetic and wiring; it does not validate any source.
        claim = SimpleNamespace(value=Decimal("0.65"), per_units=Decimal("100"), tax_year=2025,
            currency="JPY", basis="year_end", jurisdictions=("ZH",), unit="CHF_per_100_JPY",
            source={"document_id": "invented-test-only"})
        fake = SimpleNamespace(claim=lambda claim_id: claim if claim_id == "fx.JPY.year_end" else None)
        with patch("tools.calculators._verified_bundle", return_value=fake):
            result = convert_fx(**self.fx)
        self.assertEqual(result.amount_chf, Decimal("81.25"))
        self.assertEqual(result.declared_chf, Decimal("32.50"))
        self.assertEqual(result.rate_claim_id, "fx.JPY.year_end")
        self.assertEqual(result.ownership.reason, "documented share")
        self.assertEqual(result.status, "unrounded_requires_review")

    def test_income_exchange_rate_basis_remains_blocked(self):
        income = replace(self.source, amount="2000", currency="USD")
        share = replace(self.ownership, share="1")
        args = {**self.fx, "source_amount": income, "ownership": share, "jurisdiction": "DBST",
                "rate_basis": "annual_average", "value_kind": "income",
                "position_type": "foreign_bank_interest", "valuation_date": None}
        for position_type in ("foreign_bank_interest", "security_dividend", "unclassified_income"):
            with self.subTest(position_type=position_type), self.assertRaisesRegex(CalculationError, "income conversion is unresolved"):
                convert_fx(**{**args, "position_type": position_type})

    def test_professional_control_flow_with_isolated_mock_bundle(self):
        def claim(value, unit, basis, currency):
            return SimpleNamespace(value=Decimal(value), tax_year=2025, unit=unit, basis=basis,
                currency=currency, jurisdictions=("ZH",), source={"document_id": "invented-test-only"})
        claims = {
            "professional.other.rate": claim("0.05", "fraction_of_net_salary", "net_salary", None),
            "professional.other.minimum": claim("500", "CHF_per_year", "calendar_year", "CHF"),
            "professional.other.maximum": claim("3000", "CHF_per_year", "calendar_year", "CHF"),
        }
        fake = SimpleNamespace(claim=lambda claim_id: claims[claim_id])
        expense = OtherProfessionalExpense(ledger_id="expense-a", amount_chf="2200", tax_year=2025,
            category="other_professional", source_file="synthetic receipt", locator="page 1",
            classification_evidence="synthetic classification", home_office_related=False,
            reimbursement_status="none", reimbursement_evidence="synthetic pay record")
        with patch("tools.calculators._verified_bundle", return_value=fake):
            result = compare_professional_other_expenses(**{**self.professional, "actual_expenses": [expense]})
        self.assertEqual(result.amounts["flat"], Decimal("2000"))
        self.assertEqual(result.amounts["higher"], Decimal("2200"))
        self.assertEqual(result.amounts["higher_option"], "actual")
        self.assertEqual(result.rule_values["rate"], Decimal("0.05"))
        self.assertEqual(result.expense_items[0].ledger_id, "expense-a")

    def test_professional_above_income_is_unsupported_at_both_boundaries(self):
        def claim(value, unit, basis, currency):
            return SimpleNamespace(value=Decimal(value), tax_year=2025, unit=unit, basis=basis,
                currency=currency, jurisdictions=("ZH",), source={"document_id": "invented-test-only"})
        claims = {
            "professional.other.rate": claim("0.05", "fraction_of_net_salary", "net_salary", None),
            "professional.other.minimum": claim("500", "CHF_per_year", "calendar_year", "CHF"),
            "professional.other.maximum": claim("3000", "CHF_per_year", "calendar_year", "CHF"),
        }
        fake = SimpleNamespace(claim=lambda claim_id: claims[claim_id])
        item = OtherProfessionalExpense(ledger_id="expense-a", amount_chf="40001", tax_year=2025,
            category="other_professional", source_file="synthetic receipt", locator="page 1",
            classification_evidence="synthetic classification", home_office_related=False,
            reimbursement_status="none", reimbursement_evidence="synthetic pay record")
        with patch("tools.calculators._verified_bundle", return_value=fake):
            with self.assertRaisesRegex(CalculationError, "above employment income"):
                compare_professional_other_expenses(**{**self.professional, "net_employment_income": "400"})
            with self.assertRaisesRegex(CalculationError, "above employment income"):
                compare_professional_other_expenses(**{**self.professional, "actual_expenses": [item]})
            boundary = compare_professional_other_expenses(**{**self.professional, "net_employment_income": "500"})
        self.assertEqual(boundary.amounts["flat"], Decimal("500"))


class RefundTests(unittest.TestCase):
    def liability(self, jurisdiction, amount, basis="gross_before_credits", embedded=(), year=2025):
        return TaxLiability(jurisdiction=jurisdiction, amount_chf=amount, tax_year=year, basis=basis,
                            source_file="synthetic provisional statement", locator="page 1",
                            basis_evidence="documented credit treatment", embedded_credit_ids=embedded)

    def credit(self, credit_id, kind, amount, payment_id=None, year=2025):
        return TaxCredit(credit_id=credit_id, payment_id=payment_id or credit_id + "-payment", kind=kind,
                         amount_chf=amount, tax_year=year, source_file="synthetic payment record",
                         locator="page 1", applicability_evidence="documented application")

    def evaluate(self, liabilities, credits, **changes):
        options = dict(tax_year=2025, liabilities=liabilities, credits=credits,
                       credits_completeness_evidence="synthetic inventory reconciled")
        return estimate_refund(**{**options, **changes})

    def test_gross_basis_and_distinct_wage_investment_and_prepayment_credits(self):
        case = FIXTURE["refund"]
        liabilities = [self.liability("cantonal_municipal", case["gross_cantonal_municipal"]),
                       self.liability("federal", case["gross_federal"])]
        credits = [self.credit("wage", "wage_withholding", case["wage_withholding"]),
                   self.credit("investment", "investment_withholding", case["investment_withholding"]),
                   self.credit("prepayment", "prepayment", case["prepayment"])]
        result = self.evaluate(liabilities, credits)
        self.assertEqual(result.net_credit_minus_liability, Decimal(case["gross_basis_result"]))
        self.assertEqual(result.result_kind, "estimated refund")
        self.assertEqual(result.status, "provisional_arithmetic_requires_review")
        self.assertEqual(result.added_credit_ids, ("wage", "investment", "prepayment"))

    def test_net_basis_excludes_credit_already_embedded(self):
        case = FIXTURE["refund"]
        liabilities = [self.liability("cantonal_municipal", case["net_cantonal_municipal_after_wage"],
                                      "net_after_credits", ("wage",)),
                       self.liability("federal", case["gross_federal"])]
        credits = [self.credit("wage", "wage_withholding", case["net_wage_withholding_embedded"]),
                   self.credit("investment", "investment_withholding", case["investment_withholding"]),
                   self.credit("prepayment", "prepayment", case["prepayment"])]
        result = self.evaluate(liabilities, credits)
        self.assertEqual(result.net_credit_minus_liability, Decimal(case["net_basis_result"]))
        self.assertEqual(result.result_kind, "estimated payment")
        self.assertEqual(result.embedded_credit_ids, ("wage",))
        self.assertEqual(result.added_credit_ids, ("investment", "prepayment"))

    def test_duplicate_credit_or_payment_rejected_across_all_kinds(self):
        liabilities = [self.liability("cantonal_municipal", "100"), self.liability("federal", "50")]
        original = self.credit("a", "wage_withholding", "100", payment_id="payment-one")
        for kind in ("wage_withholding", "investment_withholding", "prepayment", "other_supported_credit"):
            duplicate_id = self.credit("a", kind, "5", payment_id="payment-two")
            duplicate_payment = self.credit("b", kind, "5", payment_id="payment-one")
            for duplicate in (duplicate_id, duplicate_payment):
                with self.subTest(kind=kind, duplicate=duplicate), self.assertRaises(CalculationError):
                    self.evaluate(liabilities, [original, duplicate])

    def test_missing_or_double_embedded_credit_and_unknown_treatment_fail(self):
        credit = self.credit("a", "wage_withholding", "100")
        net = self.liability("cantonal_municipal", "100", "net_after_credits", ("a",))
        other_net = self.liability("federal", "50", "net_after_credits", ("a",))
        gross = self.liability("federal", "50")
        with self.assertRaises(CalculationError):
            self.evaluate([net, gross], [])
        with self.assertRaises(CalculationError):
            self.evaluate([net, other_net], [credit])
        with self.assertRaises(CalculationError):
            self.liability("federal", "100", "gross_before_credits", ("a",))
        with self.assertRaises(CalculationError):
            self.liability("federal", "100", "net_after_credits", ())
        with self.assertRaises(CalculationError):
            self.liability("federal", "100", "unknown", ())
        with self.assertRaises(CalculationError):
            self.evaluate([net, gross], [credit], credits_completeness_evidence="unverified")

    def test_wrong_year_incomplete_jurisdictions_and_sources_fail(self):
        canton = self.liability("cantonal_municipal", "100")
        federal = self.liability("federal", "50")
        credit = self.credit("a", "wage_withholding", "100")
        for liabilities, credits in (([canton], [credit]), ([canton, canton], [credit]),
                                     ([canton, replace(federal, tax_year=2024)], [credit]),
                                     ([canton, federal], [replace(credit, tax_year=2024)])):
            with self.subTest(liabilities=liabilities, credits=credits), self.assertRaises(CalculationError):
                self.evaluate(liabilities, credits)
        with self.assertRaises(CalculationError):
            replace(credit, applicability_evidence="[PENDING]")
        with self.assertRaises(CalculationError):
            replace(federal, basis_evidence="unknown")

    def test_net_credit_can_make_negative_liability_and_balanced_result(self):
        net = self.liability("cantonal_municipal", "-100", "net_after_credits", ("a",))
        federal = self.liability("federal", "100")
        credit = self.credit("a", "wage_withholding", "200")
        result = self.evaluate([net, federal], [credit])
        self.assertEqual(result.net_credit_minus_liability, Decimal("0"))
        self.assertEqual(result.result_kind, "balanced")
        with self.assertRaises(CalculationError):
            self.liability("federal", "-1")


@unittest.skipUnless(os.environ.get("TAX_SKILL_SOURCE_DIR") and shutil.which("pdftotext"),
                     "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
class ReviewedSourceIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = validate_rule_bundle(ROOT / "rules/2025/zh-2025.json", ROOT / "rules/2025/field-map-zh.json",
            os.environ["TAX_SKILL_SOURCE_DIR"], write_test_receipt(os.environ["TAX_SKILL_SOURCE_DIR"]))

    def test_unpatched_jpy_quote_per_100_and_supported_ownership(self):
        amount = SourceAmount(ledger_id="case-jpy", position_id="bank-jpy", amount="12000", currency="JPY",
            tax_year=2025, source_file="synthetic bank statement", locator="page 1 line 1")
        ownership = OwnershipEvidence(position_id="bank-jpy", share="0.4", tax_year=2025,
            source_file="synthetic ownership record", locator="page 1 line 2", reason="evidenced share")
        result = convert_fx(bundle=self.bundle, source_amount=amount, ownership=ownership,
            jurisdiction="ZH", rate_basis="year_end", value_kind="asset", position_type="foreign_bank_balance",
            instrument_evidence="synthetic bank classification", basis_evidence="year-end valuation source",
            partial_year=False, residency_evidence="synthetic full-year residence", international_allocation=False,
            allocation_evidence="synthetic full-year allocation review", valuation_date="2025-12-31")
        self.assertEqual(result.per_units, Decimal("100"))
        self.assertEqual(result.amount_chf, Decimal("60.648"))
        self.assertEqual(result.declared_chf, Decimal("24.2592"))
        self.assertEqual(result.rate_claim_id, "fx.JPY.year_end")

    def test_unpatched_professional_allowance_and_wrong_year(self):
        expense = OtherProfessionalExpense(ledger_id="synthetic-expense", amount_chf="600", tax_year=2025,
            category="other_professional", source_file="synthetic expense source", locator="page 1 line 1",
            classification_evidence="synthetic other-category proof", home_office_related=False,
            reimbursement_status="none", reimbursement_evidence="synthetic employer record")
        args = dict(bundle=self.bundle, tax_year=2025, jurisdiction="ZH", net_employment_income="60000",
            salary_source="synthetic salary", salary_locator="page 1", employment_kind="primary",
            full_year_employment=True, full_year_residency=True, residency_evidence="synthetic full-year residence",
            eligibility_evidence="synthetic full-year employment evidence", actual_expenses=[expense],
            completeness_evidence="synthetic complete inventory")
        result = compare_professional_other_expenses(**args)
        self.assertEqual(result.amounts["flat"], Decimal("2000"))
        self.assertEqual(result.amounts["actual_other"], Decimal("600"))
        with self.assertRaises(CalculationError):
            compare_professional_other_expenses(**{**args, "tax_year": 2024,
                                                    "actual_expenses": [replace(expense, tax_year=2024)]})


if __name__ == "__main__":
    unittest.main()
