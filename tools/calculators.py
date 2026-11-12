"""Optional Decimal arithmetic; formulas and limitations live in rules/FORMULAS.md.

Rule-based comparisons and FX require a separately verified RuleBundle.
Illustrations and provisional refund arithmetic do not establish eligibility,
authenticate documents or authorize a tax-return entry.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any, Mapping, Sequence


class CalculationError(ValueError):
    """Insufficient evidence, unsupported treatment, or invalid arithmetic input."""


_MAX_DIGITS = 36
_MAX_EXPONENT = 20
_PRECISION = 128


def _decimal(value: Any, name: str, *, nonnegative: bool = False) -> Decimal:
    if isinstance(value, (bool, float)) or not isinstance(value, (str, int, Decimal)):
        raise CalculationError(f"{name} must be a decimal string, integer or Decimal; floats are unsupported")
    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise CalculationError(f"{name} is not a valid decimal") from exc
    if (not result.is_finite() or len(result.as_tuple().digits) > _MAX_DIGITS
            or abs(result.as_tuple().exponent) > _MAX_EXPONENT):
        raise CalculationError(f"{name} must be finite and within supported precision")
    if nonnegative and result < 0:
        raise CalculationError(f"{name} must not be negative")
    return result


def _evidence(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CalculationError(f"{name} is required")
    value = value.strip()
    if value.lower() in {"pending", "[pending]", "unknown", "unverified", "n/a", "?"}:
        raise CalculationError(f"{name} is unresolved")
    return value


def _year(year: Any) -> int:
    if type(year) is not int or not 1000 <= year <= 9999:
        raise CalculationError("tax year must be a four-digit integer")
    return year


def _share(value: Any) -> Decimal:
    result = _decimal(value, "ownership share", nonnegative=True)
    if result > 1:
        raise CalculationError("ownership share must be between zero and one")
    return result


def _verified_bundle(bundle: Any, tax_year: int) -> Any:
    # Imported lazily so the arithmetic-only helpers remain standard-library
    # usable while the independently maintained source validator is unavailable.
    try:
        from tools.validate_sources import RuleBundle
    except ImportError as exc:
        raise CalculationError("verified source validator is unavailable") from exc
    if type(bundle) is not RuleBundle:
        raise CalculationError("a verified RuleBundle is required")
    try:
        bundle.require_verified()
    except Exception as exc:
        raise CalculationError("source bundle, source bytes or independent review receipt failed validation") from exc
    if bundle.tax_year != _year(tax_year):
        raise CalculationError("rule bundle tax year does not match the calculation")
    return bundle


def _claim(bundle: Any, claim_id: str) -> Any:
    try:
        return bundle.claim(claim_id)
    except Exception as exc:
        raise CalculationError(f"required verified rule claim is unavailable: {claim_id}") from exc


@dataclass(frozen=True)
class OwnershipEvidence:
    position_id: str
    share: Decimal | str | int
    tax_year: int
    source_file: str
    locator: str
    reason: str

    def __post_init__(self) -> None:
        for field_name in ("position_id", "source_file", "locator", "reason"):
            object.__setattr__(self, field_name, _evidence(getattr(self, field_name), field_name))
        object.__setattr__(self, "share", _share(self.share))
        _year(self.tax_year)


@dataclass(frozen=True)
class SourceAmount:
    ledger_id: str
    position_id: str
    amount: Decimal | str | int
    currency: str
    tax_year: int
    source_file: str
    locator: str

    def __post_init__(self) -> None:
        for field_name in ("ledger_id", "position_id", "source_file", "locator"):
            object.__setattr__(self, field_name, _evidence(getattr(self, field_name), field_name))
        object.__setattr__(self, "amount", _decimal(self.amount, "source amount", nonnegative=True))
        if not isinstance(self.currency, str) or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isalpha() or self.currency != self.currency.upper():
            raise CalculationError("currency must be a three-letter uppercase code")
        _year(self.tax_year)


@dataclass(frozen=True)
class FXResult:
    status: str
    source_amount: SourceAmount
    ownership: OwnershipEvidence
    jurisdiction: str
    position_type: str
    instrument_evidence: str
    rate_claim_id: str
    rate: Decimal
    per_units: Decimal
    basis: str
    basis_evidence: str
    residency_evidence: str
    allocation_evidence: str
    valuation_date: str | None
    rate_source: Mapping[str, Any]
    amount_chf: Decimal
    declared_chf: Decimal


@dataclass(frozen=True)
class Illustration:
    status: str
    values: Mapping[str, Decimal | str]
    note: str
    evidence: Mapping[str, str] | None = None


def _fx_math(amount: Decimal, rate: Decimal, per_units: Decimal, share: Decimal) -> tuple[Decimal, Decimal]:
    if rate <= 0 or per_units not in (Decimal(1), Decimal(100)):
        raise CalculationError("rate must be positive and quote units must be 1 or 100")
    with localcontext() as context:
        context.prec = _PRECISION
        chf = amount * rate / per_units
        return chf, chf * share


def _check_fx_claim(claim: Any, *, tax_year: int, currency: str, basis: str,
                    jurisdiction: str) -> tuple[Decimal, Decimal]:
    rate = _decimal(claim.value, "verified FX rate", nonnegative=True)
    per_units = _decimal(claim.per_units, "verified quote units", nonnegative=True)
    if (claim.tax_year != tax_year or claim.currency != currency or claim.basis != basis
            or per_units not in (Decimal(1), Decimal(100)) or jurisdiction not in claim.jurisdictions
            or claim.unit != f"CHF_per_{int(per_units)}_{currency}" or not claim.source):
        raise CalculationError("FX claim year, basis, currency, jurisdiction, source or quote unit does not match")
    if rate <= 0:
        raise CalculationError("FX rate must be positive")
    return rate, per_units


def illustrate_fx(*, amount: Any, rate: Any, per_units: Any, share: Any) -> Illustration:
    """Synthetic arithmetic only; a supplied number is not an official FX rate."""
    gross, declared = _fx_math(_decimal(amount, "amount", nonnegative=True),
                               _decimal(rate, "rate", nonnegative=True),
                               _decimal(per_units, "quote units", nonnegative=True), _share(share))
    return Illustration("illustration_only", {"amount_chf": gross, "declared_chf": declared},
                        "Not an official rate, supported ownership decision or return entry.")


def convert_fx(*, bundle: Any, source_amount: SourceAmount, ownership: OwnershipEvidence,
               jurisdiction: str, rate_basis: str, value_kind: str, position_type: str,
               instrument_evidence: str, basis_evidence: str, partial_year: bool,
               residency_evidence: str, international_allocation: bool, allocation_evidence: str,
               valuation_date: str | None = None) -> FXResult:
    """Convert a sourced position with the exact year, basis, currency and share.

    Residency and other exceptional allocation methods are deliberately not
    guessed. A reviewer must independently verify the supplied basis evidence.
    """
    if not isinstance(source_amount, SourceAmount) or not isinstance(ownership, OwnershipEvidence):
        raise CalculationError("sourced amount and explicit ownership evidence are required")
    if jurisdiction not in ("ZH", "DBST"):
        raise CalculationError("jurisdiction must be ZH or DBST")
    if type(partial_year) is not bool or partial_year:
        raise CalculationError("partial-year or unknown allocation is unsupported")
    if type(international_allocation) is not bool or international_allocation:
        raise CalculationError("international or unknown allocation is unsupported")
    instrument_evidence = _evidence(instrument_evidence, "position classification evidence")
    basis_evidence = _evidence(basis_evidence, "rate basis applicability evidence")
    residency_evidence = _evidence(residency_evidence, "residency period evidence")
    allocation_evidence = _evidence(allocation_evidence, "allocation applicability evidence")
    if ownership.position_id != source_amount.position_id or ownership.tax_year != source_amount.tax_year:
        raise CalculationError("ownership evidence must match the position and tax year")
    if value_kind in ("asset", "debt"):
        if rate_basis != "year_end" or valuation_date != f"{source_amount.tax_year}-12-31":
            raise CalculationError("asset and debt conversion requires the stated year-end date and basis")
        required_type = "foreign_bank_balance" if value_kind == "asset" else "foreign_debt_balance"
        if position_type != required_type:
            raise CalculationError("cash, securities and unclassified position valuation are unsupported")
    elif value_kind == "income":
        raise CalculationError("foreign income conversion is unresolved: payment-date and annual-average rate treatment require source-specific review")
    else:
        raise CalculationError("unsupported value kind")
    verified = _verified_bundle(bundle, source_amount.tax_year)
    claim_id = f"fx.{source_amount.currency}.{rate_basis}"
    claim = _claim(verified, claim_id)
    rate, per_units = _check_fx_claim(claim, tax_year=source_amount.tax_year,
                                      currency=source_amount.currency, basis=rate_basis,
                                      jurisdiction=jurisdiction)
    chf, declared = _fx_math(source_amount.amount, rate, per_units, ownership.share)
    return FXResult("unrounded_requires_review", source_amount, ownership, jurisdiction, position_type,
                    instrument_evidence, claim_id, rate, per_units, rate_basis, basis_evidence,
                    residency_evidence, allocation_evidence, valuation_date, claim.source, chf, declared)


def _professional_math(net_income: Decimal, rate: Decimal, minimum: Decimal,
                       maximum: Decimal, actual_other: Decimal) -> dict[str, Decimal | str]:
    if net_income <= 0 or not 0 < rate <= 1 or maximum < minimum:
        raise CalculationError("positive employment income and valid rate/minimum/maximum are required")
    with localcontext() as context:
        context.prec = _PRECISION
        uncapped = net_income * rate
        flat = min(max(uncapped, minimum), maximum)
    decision = "flat" if flat > actual_other else "actual" if actual_other > flat else "tie"
    return {"uncapped": uncapped, "flat": flat, "actual_other": actual_other,
            "higher": max(flat, actual_other), "higher_option": decision}


def illustrate_professional_comparison(*, net_income: Any, rate: Any, minimum: Any,
                                       maximum: Any, actual_other: Any) -> Illustration:
    values = _professional_math(_decimal(net_income, "net income", nonnegative=True),
                                _decimal(rate, "rate", nonnegative=True),
                                _decimal(minimum, "minimum", nonnegative=True),
                                _decimal(maximum, "maximum", nonnegative=True),
                                _decimal(actual_other, "other professional expenses", nonnegative=True))
    return Illustration("illustration_only", values,
                        "Synthetic numbers and preclassified other expenses; no eligibility or tax deduction is established.")


@dataclass(frozen=True)
class OtherProfessionalExpense:
    ledger_id: str
    amount_chf: Decimal | str | int
    tax_year: int
    category: str
    source_file: str
    locator: str
    classification_evidence: str
    home_office_related: bool
    reimbursement_status: str
    reimbursement_evidence: str

    def __post_init__(self) -> None:
        for field_name in ("ledger_id", "source_file", "locator", "classification_evidence", "reimbursement_evidence"):
            object.__setattr__(self, field_name, _evidence(getattr(self, field_name), field_name))
        object.__setattr__(self, "amount_chf", _decimal(self.amount_chf, "expense", nonnegative=True))
        if self.category != "other_professional":
            raise CalculationError("commute, meals and other categories cannot enter the other-expenses comparison")
        if self.home_office_related is not False:
            raise CalculationError("home-office or unknown allocation is unsupported in the expense comparison")
        if self.reimbursement_status not in ("none", "verified_net_of_reimbursements"):
            raise CalculationError("reimbursement treatment must be established")
        _year(self.tax_year)


@dataclass(frozen=True)
class ProfessionalComparison:
    status: str
    tax_year: int
    jurisdiction: str
    net_income: Decimal
    salary_source: str
    salary_locator: str
    eligibility_evidence: str
    residency_evidence: str
    completeness_evidence: str
    expense_items: tuple[OtherProfessionalExpense, ...]
    amounts: Mapping[str, Decimal | str]
    rule_values: Mapping[str, Decimal]
    rule_sources: Mapping[str, Mapping[str, Any]]


def _check_professional_claim(claim: Any, *, part: str, tax_year: int, jurisdiction: str) -> None:
    if part not in ("rate", "minimum", "maximum"):
        raise CalculationError("unsupported professional claim part")
    expected_unit = "fraction_of_net_salary" if part == "rate" else "CHF_per_year"
    expected_basis = "net_salary" if part == "rate" else "calendar_year"
    expected_currency = None if part == "rate" else "CHF"
    if (claim.tax_year != tax_year or claim.unit != expected_unit or claim.basis != expected_basis
            or claim.currency != expected_currency or jurisdiction not in claim.jurisdictions or not claim.source):
        raise CalculationError(f"professional {part} claim has an incompatible year, unit, basis, currency, jurisdiction or source")


def compare_professional_other_expenses(*, bundle: Any, tax_year: int, jurisdiction: str,
                                        net_employment_income: Any, salary_source: str,
                                        salary_locator: str, employment_kind: str, full_year_employment: bool,
                                        full_year_residency: bool, residency_evidence: str,
                                        eligibility_evidence: str, actual_expenses: Sequence[OtherProfessionalExpense],
                                        completeness_evidence: str) -> ProfessionalComparison:
    """Compare the flat allowance only with evidenced other-expense items.

    Unsupported short employment and other missing eligibility facts fail closed.
    Separate commuting and meal deductions are outside this comparison.
    """
    _year(tax_year)
    if jurisdiction not in ("ZH", "DBST"):
        raise CalculationError("jurisdiction must be ZH or DBST")
    for value, name in ((salary_source, "salary source"), (salary_locator, "salary locator"),
                        (eligibility_evidence, "full-year eligibility evidence"),
                        (residency_evidence, "full-year residency evidence"),
                        (completeness_evidence, "expense completeness evidence")):
        _evidence(value, name)
    if employment_kind != "primary" or full_year_employment is not True or full_year_residency is not True:
        raise CalculationError("secondary employment, partial-year or unknown treatment is unsupported")
    income = _decimal(net_employment_income, "net employment income", nonnegative=True)
    if not isinstance(actual_expenses, (list, tuple)) or any(not isinstance(item, OtherProfessionalExpense) for item in actual_expenses):
        raise CalculationError("actual expenses must be a documented list of classified items")
    if any(item.tax_year != tax_year for item in actual_expenses):
        raise CalculationError("expense tax year does not match")
    ids = [item.ledger_id for item in actual_expenses]
    if len(ids) != len(set(ids)):
        raise CalculationError("an expense ledger entry cannot be counted twice")
    verified = _verified_bundle(bundle, tax_year)
    claims = {part: _claim(verified, f"professional.other.{part}") for part in ("rate", "minimum", "maximum")}
    for part, claim in claims.items():
        _check_professional_claim(claim, part=part, tax_year=tax_year, jurisdiction=jurisdiction)
    with localcontext() as context:
        context.prec = _PRECISION
        actual = sum((item.amount_chf for item in actual_expenses), Decimal(0))
    rule_values = {part: _decimal(claim.value, part, nonnegative=True) for part, claim in claims.items()}
    amounts = _professional_math(income, rule_values["rate"], rule_values["minimum"], rule_values["maximum"], actual)
    if amounts["flat"] > income or actual > income:
        raise CalculationError("professional expenses above employment income require a separately verified loss treatment")
    return ProfessionalComparison("unrounded_requires_review_and_taxpayer_choice", tax_year, jurisdiction, income,
                                  salary_source, salary_locator, eligibility_evidence, residency_evidence, completeness_evidence,
                                  tuple(actual_expenses), amounts, rule_values,
                                  {part: claim.source for part, claim in claims.items()})


def home_office_deduction(**facts: Any) -> dict:
    """Home-office result for the tax year: the flat-versus-actual comparison including a private workroom.

    Zürich has no separate home-office deduction. A private workroom belongs to the "other professional costs",
    so the answer compares the flat amount with documented actual costs plus the workroom (see
    ``tools/comparisons``). Use ``compare_home_office_days`` for the effect of home-office days on commute and
    meals. Facts: ``net_salary``, optional ``actual_other_costs``, ``workroom_cost``,
    ``workroom_conditions_confirmed`` and ``tax``. Returns the comparison as a dict; a missing fact or rule gives
    ``status == "cannot quantify yet"``.
    """
    unsupported = set(facts) - {"net_salary", "actual_other_costs", "workroom_cost", "workroom_conditions_confirmed", "tax", "book"}
    if unsupported:
        raise CalculationError("home office is not a separate deduction in Zürich; pass net_salary and the workroom cost "
                               f"(unsupported: {', '.join(sorted(unsupported))})")
    from tools.comparisons import compare_professional_expenses  # lazy: keeps this module's imports light
    return compare_professional_expenses(**facts).to_dict()


def illustrate_supplied_allocation(*, expense: Any, allocation_share: Any,
                                   source_evidence: str, allocation_evidence: str) -> Illustration:
    source_evidence = _evidence(source_evidence, "expense source")
    allocation_evidence = _evidence(allocation_evidence, "supplied allocation evidence")
    with localcontext() as context:
        context.prec = _PRECISION
        result = _decimal(expense, "expense", nonnegative=True) * _share(allocation_share)
    return Illustration("illustration_only_not_deductible", {"allocated_amount": result},
                        "Supplied allocation arithmetic only; no home-office deduction or legal method is established.",
                        {"source_evidence": source_evidence, "allocation_evidence": allocation_evidence})


@dataclass(frozen=True)
class TaxLiability:
    jurisdiction: str
    amount_chf: Decimal | str | int
    tax_year: int
    basis: str
    source_file: str
    locator: str
    basis_evidence: str
    embedded_credit_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.jurisdiction not in ("cantonal_municipal", "federal"):
            raise CalculationError("unknown liability jurisdiction")
        if self.basis not in ("gross_before_credits", "net_after_credits"):
            raise CalculationError("gross or net liability basis must be established")
        amount = _decimal(self.amount_chf, "tax liability")
        if self.basis == "gross_before_credits" and amount < 0:
            raise CalculationError("gross liability cannot be negative")
        object.__setattr__(self, "amount_chf", amount)
        _year(self.tax_year)
        for field_name in ("source_file", "locator", "basis_evidence"):
            object.__setattr__(self, field_name, _evidence(getattr(self, field_name), field_name))
        if not isinstance(self.embedded_credit_ids, tuple):
            raise CalculationError("embedded credit IDs must be an explicit tuple")
        ids = tuple(_evidence(item, "embedded credit ID") for item in self.embedded_credit_ids)
        if len(ids) != len(set(ids)) or (self.basis == "gross_before_credits" and ids) or (self.basis == "net_after_credits" and not ids):
            raise CalculationError("embedded credit list is inconsistent with the stated liability basis")
        object.__setattr__(self, "embedded_credit_ids", ids)


@dataclass(frozen=True)
class TaxCredit:
    credit_id: str
    payment_id: str
    kind: str
    amount_chf: Decimal | str | int
    tax_year: int
    source_file: str
    locator: str
    applicability_evidence: str

    def __post_init__(self) -> None:
        for field_name in ("credit_id", "payment_id", "source_file", "locator", "applicability_evidence"):
            object.__setattr__(self, field_name, _evidence(getattr(self, field_name), field_name))
        if self.kind not in ("wage_withholding", "investment_withholding", "prepayment", "other_supported_credit"):
            raise CalculationError("credit kind is unsupported or unspecified")
        object.__setattr__(self, "amount_chf", _decimal(self.amount_chf, "credit", nonnegative=True))
        _year(self.tax_year)


@dataclass(frozen=True)
class RefundEstimate:
    status: str
    tax_year: int
    net_credit_minus_liability: Decimal
    result_kind: str
    embedded_credit_ids: tuple[str, ...]
    added_credit_ids: tuple[str, ...]
    credits_completeness_evidence: str
    liabilities: tuple[TaxLiability, ...]
    credits: tuple[TaxCredit, ...]


def estimate_refund(*, tax_year: int, liabilities: Sequence[TaxLiability],
                    credits: Sequence[TaxCredit], credits_completeness_evidence: str) -> RefundEstimate:
    """Compute a provisional balance without counting a payment twice."""
    _year(tax_year)
    credits_completeness_evidence = _evidence(credits_completeness_evidence, "credit inventory completeness evidence")
    if not isinstance(liabilities, (list, tuple)) or any(not isinstance(item, TaxLiability) for item in liabilities):
        raise CalculationError("two documented liabilities are required")
    if len(liabilities) != 2 or {item.jurisdiction for item in liabilities} != {"cantonal_municipal", "federal"}:
        raise CalculationError("exactly one cantonal/municipal and one federal liability are required")
    if not isinstance(credits, (list, tuple)) or any(not isinstance(item, TaxCredit) for item in credits):
        raise CalculationError("credits must be an explicit list of documented entries")
    if any(item.tax_year != tax_year for item in (*liabilities, *credits)):
        raise CalculationError("liability or credit tax year does not match")
    ids = [item.credit_id for item in credits]
    payments = [item.payment_id for item in credits]
    if len(ids) != len(set(ids)) or len(payments) != len(set(payments)):
        raise CalculationError("a credit ID or underlying payment is duplicated")
    embedded = [credit_id for liability in liabilities for credit_id in liability.embedded_credit_ids]
    if len(embedded) != len(set(embedded)) or not set(embedded).issubset(ids):
        raise CalculationError("embedded credits are duplicated or missing from the credit inventory")
    added = [item for item in credits if item.credit_id not in set(embedded)]
    with localcontext() as context:
        context.prec = _PRECISION
        balance = sum((item.amount_chf for item in added), Decimal(0)) - sum((item.amount_chf for item in liabilities), Decimal(0))
    result = "estimated refund" if balance > 0 else "estimated payment" if balance < 0 else "balanced"
    return RefundEstimate("provisional_arithmetic_requires_review", tax_year, balance, result,
                          tuple(embedded), tuple(item.credit_id for item in added), credits_completeness_evidence,
                          tuple(liabilities), tuple(credits))
