"""Credit of tax withheld at source in the refund estimate, exactly once.

Withheld tax is a payment on account of the ordinary assessment. ``credit_withheld`` builds the liabilities (gross,
before credits) and one credit per withholding statement, and hands them to ``tools.calculators.estimate_refund``, which
refuses a duplicated credit or payment. The credit is interest free; the federal share is credited first and any
surplus goes to the canton and municipality (claims ``wh.nov.credit_interest_free`` and ``wh.nov.credit_federal_first``).
The credit is the amount on the statement(s); nothing is recomputed from a tariff, because no tariff is pinned.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping, Sequence

from tools.calculators import CalculationError, RefundEstimate, TaxCredit, TaxLiability, estimate_refund


@dataclass(frozen=True)
class WithholdingCredit:
    estimate: RefundEstimate
    credited_total: Decimal
    federal_share: Decimal
    cantonal_municipal_share: Decimal
    note: str


def credit_withheld(*, tax_year: int, cantonal_municipal_tax, federal_tax,
                    withheld_statements: Sequence[Mapping], other_credits: Sequence[TaxCredit] = (),
                    source_file: str = "tax calculation", locator: str = "ordinary assessment estimate") -> WithholdingCredit:
    """``withheld_statements``: ``[{"id": "stmt-1", "amount": 4200, "source_file": ..., "locator": ...}]``.

    One entry per withholding statement (employer and month range). The same statement twice raises ``CalculationError``.
    """
    credits: list[TaxCredit] = []
    for item in withheld_statements:
        sid = str(item["id"])
        credits.append(TaxCredit(credit_id=f"wage_withholding:{sid}", payment_id=f"wage_withholding:{sid}",
                                 kind="wage_withholding", amount_chf=item["amount"], tax_year=tax_year,
                                 source_file=item.get("source_file", "withholding statement"),
                                 locator=item.get("locator", sid),
                                 applicability_evidence="tax withheld at source on the wages of the tax year"))
    credits.extend(other_credits)
    liabilities = [TaxLiability("cantonal_municipal", cantonal_municipal_tax, tax_year, "gross_before_credits",
                                source_file, locator, "tax before any credit"),
                   TaxLiability("federal", federal_tax, tax_year, "gross_before_credits", source_file, locator,
                                "tax before any credit")]
    estimate = estimate_refund(tax_year=tax_year, liabilities=liabilities, credits=credits,
                               credits_completeness_evidence="all withholding statements of the year were listed by the taxpayer")
    credited = sum((c.amount_chf for c in credits if c.kind == "wage_withholding"), Decimal(0))
    federal_gross = liabilities[1].amount_chf
    federal_share = min(credited, federal_gross)
    return WithholdingCredit(estimate, credited, federal_share, credited - federal_share,
                             "Credited once, without interest; the federal tax is covered first and any surplus goes to canton and municipality.")


__all__ = ["credit_withheld", "WithholdingCredit", "CalculationError"]
