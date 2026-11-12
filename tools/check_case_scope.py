"""Check only the bounded synthetic branch fixture, never taxpayer eligibility.

Source references below are human-readable labels checked for local existence,
not authenticated evidence.  This gate does no tax calculation and does not
produce a filing result. Other scopes require a separate supported workflow.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


class CaseFormatError(ValueError):
    """The fictional fixture cannot be parsed without ambiguity."""


_RULES_DIR = Path(__file__).resolve().parents[1] / "rules"


def default_tax_year() -> int:
    """Newest tax year declared by a year pack shipped in rules/<year>/ (no year is hard-coded here)."""
    years = []
    for path in _RULES_DIR.glob("[0-9][0-9][0-9][0-9]/zh-[0-9][0-9][0-9][0-9].json"):
        try:
            year = json.loads(path.read_text(encoding="utf8")).get("tax_year")
        except (OSError, UnicodeError, ValueError):
            continue
        if type(year) is int:
            years.append(year)
    if not years:
        raise CaseFormatError("no rules file declares a tax year; pass the tax year explicitly")
    return max(years)


_LOCATOR = re.compile(r"^L([1-9][0-9]*)(?:-L([1-9][0-9]*))?$")
_REQUIRED = {
    "insurance": ("health_premiums", "accident_premiums", "savings_interest", "premium_reduction", "qualifying_children", "pillar_contributions", "marital_status"),
    "two_earner": ("lower_remaining_income", "other_remaining_income", "marital_status", "independent_employment"),
    "childcare": ("child_age", "qualifying_childcare", "same_household", "care_connection"),
    "social": ("qualifying_children", "qualifying_full_child_deduction", "marital_status"),
    "property_maintenance": ("property_id", "gross_property_yield", "eligible_actual_cost", "market_value", "predominantly_private"),
}
_NUMERIC = frozenset({"health_premiums", "accident_premiums", "savings_interest", "premium_reduction",
                      "qualifying_children", "lower_remaining_income", "other_remaining_income", "child_age",
                      "qualifying_childcare", "gross_property_yield", "eligible_actual_cost", "market_value"})
_INTEGER = frozenset({"qualifying_children", "child_age"})
_FLAGS = ("full_year_residency", "zh_tax_residency", "international_allocation", "home_office_deduction", "voluntary_nov_considered")


def _unique_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise CaseFormatError(f"duplicate JSON key: {key}")
        out[key] = value
    return out


def load_cases(path: Path, tax_year: int | None = None) -> dict:
    year = default_tax_year() if tax_year is None else tax_year
    try:
        data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=_unique_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CaseFormatError(f"cannot read fictional fixture: {exc}") from exc
    if (not isinstance(data, dict) or type(data.get("schema_version")) is not int
            or data["schema_version"] != 1 or type(data.get("tax_year")) is not int
            or data["tax_year"] != year):
        raise CaseFormatError("invalid fixture schema or tax year")
    cases = data.get("cases")
    if not isinstance(cases, list) or any(not isinstance(x, dict) for x in cases):
        raise CaseFormatError("cases must be a list of objects")
    ids = [item.get("id") for item in cases]
    if any(not isinstance(x, str) or not x.strip() for x in ids) or len(ids) != len(set(ids)):
        raise CaseFormatError("case IDs must be unique nonempty strings")
    return data


def _reference_present(reference: Any, fixture_root: Path) -> bool:
    if not isinstance(reference, dict):
        return False
    name, locator = reference.get("file"), reference.get("locator")
    if not isinstance(name, str) or not isinstance(locator, str):
        return False
    match = _LOCATOR.fullmatch(locator)
    if not match:
        return False
    allowed = (fixture_root / "sources").resolve()
    path = (fixture_root / name).resolve()
    if path.parent != allowed or path.suffix != ".txt":
        return False
    try:
        lines = path.read_text(encoding="utf8").splitlines()
    except (OSError, UnicodeError):
        return False
    start = int(match.group(1))
    end = int(match.group(2) or start)
    return 1 <= start <= end <= len(lines) and all(lines[n - 1].strip() for n in range(start, end + 1))


def _number(value: Any, *, integral: bool = False) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        x = Decimal(value)
    except InvalidOperation:
        return False
    if not x.is_finite() or len(x.as_tuple().digits) > 36 or abs(x.as_tuple().exponent) > 20:
        return False
    return x >= 0 and (not integral or x == x.to_integral_value())


def _positive_number(value: Any) -> bool:
    return _number(value) and Decimal(value) > 0


def check_case_scope(case: Any, fixture_root: Path, tax_year: int | None = None) -> dict:
    """Return blocked or candidate-for-manual-review; never an eligibility pass."""
    year = default_tax_year() if tax_year is None else tax_year
    reasons: list[str] = []
    warnings = ["source references are labels, not authenticated proof",
                "no tax liability or filing result is calculated"]

    def block(code: str) -> None:
        if code not in reasons:
            reasons.append(code)

    if not isinstance(case, dict):
        return {"status": "blocked", "reasons": ["INVALID_CASE"], "warnings": warnings}
    if type(case.get("tax_year")) is not int or case["tax_year"] != year:
        block("UNSUPPORTED_TAX_YEAR")
    try:
        date.fromisoformat(case.get("as_of", ""))
    except (TypeError, ValueError):
        block("MISSING_OR_INVALID_AS_OF_DATE")
    scope = case.get("scope")
    if not isinstance(scope, dict):
        return {"status": "blocked", "reasons": reasons + ["MISSING_SCOPE"], "warnings": warnings}
    for name in _FLAGS:
        item = scope.get(name)
        if not isinstance(item, dict) or item.get("value") not in ("yes", "no"):
            block("MISSING_" + name.upper())
        elif not _reference_present(item.get("source"), fixture_root):
            block("MISSING_" + name.upper() + "_SOURCE")
    if isinstance(scope.get("full_year_residency"), dict) and scope["full_year_residency"].get("value") == "no":
        block("PARTIAL_YEAR_UNSUPPORTED")
    if isinstance(scope.get("zh_tax_residency"), dict) and scope["zh_tax_residency"].get("value") == "no":
        block("ZH_RESIDENCE_UNSUPPORTED")
    if isinstance(scope.get("international_allocation"), dict) and scope["international_allocation"].get("value") == "yes":
        block("INTERNATIONAL_ALLOCATION_UNSUPPORTED")
    if isinstance(scope.get("home_office_deduction"), dict) and scope["home_office_deduction"].get("value") == "yes":
        block("HOME_OFFICE_METHOD_UNRESOLVED")
    if isinstance(scope.get("voluntary_nov_considered"), dict) and scope["voluntary_nov_considered"].get("value") == "yes":
        block("VOLUNTARY_NOV_REQUIRES_DEADLINE_AND_ADVISOR_REVIEW")
    positions = scope.get("positions")
    position_ids: set[str] = set()
    if not isinstance(positions, list):
        block("MISSING_POSITIONS")
        positions = []
    for position in positions:
        if not isinstance(position, dict):
            block("INVALID_POSITION")
            continue
        pos_id = position.get("id")
        if not isinstance(pos_id, str) or not pos_id.strip() or pos_id in position_ids:
            block("MISSING_OR_DUPLICATE_POSITION_ID")
        else:
            position_ids.add(pos_id)
        if not _number(position.get("share")) or Decimal(position["share"]) > 1:
            block("MISSING_OR_INVALID_OWNERSHIP_SHARE")
        if not _reference_present(position.get("ownership_source"), fixture_root):
            block("MISSING_OWNERSHIP_SOURCE")
        if not isinstance(position.get("ownership_reason"), str) or not position["ownership_reason"].strip():
            block("MISSING_OWNERSHIP_REASON")
        kind = position.get("kind")
        if kind == "foreign_broker_security":
            if (not isinstance(position.get("instrument_description"), str)
                    or not position["instrument_description"].strip()
                    or not _reference_present(position.get("instrument_source"), fixture_root)
                    or not _positive_number(position.get("quantity"))
                    or not isinstance(position.get("quantity_unit"), str)
                    or not position["quantity_unit"].strip()):
                block("MISSING_SECURITY_CLASSIFICATION_OR_QUANTITY")
            try:
                price_date = date.fromisoformat(position.get("security_price_date", ""))
            except (TypeError, ValueError):
                price_date = None
            price_currency = position.get("security_price_currency")
            if (not _reference_present(position.get("official_security_price_source"), fixture_root)
                    or position.get("price_tax_year") != year
                    or not isinstance(position.get("valuation_basis"), str)
                    or not position["valuation_basis"].strip()
                    or not _positive_number(position.get("security_price"))
                    or not _positive_number(position.get("security_price_per_units"))
                    or not isinstance(price_currency, str)
                    or not re.fullmatch(r"[A-Z]{3}", price_currency)
                    or price_date is None or price_date.year != year):
                block("MISSING_SECURITY_PRICE_OR_VALUATION_BASIS")
            else:
                warnings.append("manual security valuation still requires an independent source review; automatic pricing is unsupported")
                if price_currency != "CHF" and (not _reference_present(position.get("security_price_fx_source"), fixture_root)
                        or not _positive_number(position.get("security_price_fx_quote"))
                        or not _positive_number(position.get("security_price_fx_per_units"))
                        or position.get("security_price_fx_date") != f"{year}-12-31"):
                    block("MISSING_SECURITY_PRICE_FX")
            income_status = position.get("income_status")
            if income_status not in ("yes", "no") or not _reference_present(position.get("income_source"), fixture_root):
                block("MISSING_SECURITY_INCOME_EVIDENCE")
            elif income_status == "yes":
                currency = position.get("income_currency")
                try:
                    income_date = date.fromisoformat(position.get("income_date", ""))
                except (TypeError, ValueError):
                    income_date = None
                if (not isinstance(position.get("income_ledger_id"), str) or not position["income_ledger_id"].strip()
                        or not _number(position.get("gross_income")) or not isinstance(currency, str)
                        or not re.fullmatch(r"[A-Z]{3}", currency) or income_date is None
                        or income_date.year != year):
                    block("MISSING_SECURITY_GROSS_INCOME_OR_DATE")
                if currency != "CHF" and (not _reference_present(position.get("daily_income_fx_source"), fixture_root)
                        or position.get("daily_income_fx_date") != position.get("income_date")
                        or position.get("daily_income_fx_tax_year") != year
                        or position.get("daily_income_fx_quote_currency") != "CHF"
                        or not _positive_number(position.get("daily_income_fx_quote"))
                        or not _positive_number(position.get("daily_income_fx_per_units"))
                        or not _reference_present(position.get("daily_income_fx_basis_review"), fixture_root)):
                    block("MISSING_SECURITIES_INCOME_DAILY_FX")
        elif kind == "foreign_broker_cash":
            block("BROKER_CASH_CLASSIFICATION_UNRESOLVED")
        elif kind == "foreign_bank_balance":
            income_status = position.get("income_status")
            if income_status not in ("yes", "no") or not _reference_present(position.get("income_source"), fixture_root):
                block("MISSING_BANK_INCOME_EVIDENCE")
            elif income_status == "yes":
                currency = position.get("income_currency")
                try:
                    income_date = date.fromisoformat(position.get("income_date", ""))
                except (TypeError, ValueError):
                    income_date = None
                if (not isinstance(position.get("income_ledger_id"), str) or not position["income_ledger_id"].strip()
                        or not _number(position.get("gross_income")) or not isinstance(currency, str)
                        or not re.fullmatch(r"[A-Z]{3}", currency) or income_date is None
                        or income_date.year != year):
                    block("MISSING_BANK_GROSS_INCOME_OR_DATE")
                if currency != "CHF":
                    if (not _reference_present(position.get("income_fx_method_source"), fixture_root)
                            or not _reference_present(position.get("income_fx_quote_source"), fixture_root)
                            or not _reference_present(position.get("income_fx_basis_review"), fixture_root)
                            or not _positive_number(position.get("income_fx_quote"))
                            or not _positive_number(position.get("income_fx_per_units"))
                            or position.get("income_fx_tax_year") != year
                            or not isinstance(position.get("income_fx_basis"), str)
                            or not position["income_fx_basis"].strip()):
                        block("BANK_INCOME_FX_BASIS_UNRESOLVED")
                    else:
                        warnings.append("bank-income rate basis still requires independent source review; no automatic income FX result is produced")
        elif kind not in ("private_property", "foreign_bank_balance"):
            block("UNSUPPORTED_POSITION_CLASSIFICATION")
    calculations = case.get("calculations")
    if not isinstance(calculations, list):
        block("MISSING_CALCULATIONS")
        calculations = []
    if not calculations:
        block("NO_SUPPORTED_CALCULATIONS")
    for calc in calculations:
        if not isinstance(calc, dict):
            block("INVALID_CALCULATION")
            continue
        kind = calc.get("kind")
        if kind not in _REQUIRED:
            block("UNSUPPORTED_CALCULATION")
            continue
        inputs = calc.get("inputs")
        if not isinstance(inputs, dict):
            block("MISSING_CALCULATION_INPUTS")
            continue
        for field in _REQUIRED[kind]:
            value = inputs.get(field)
            if field in _NUMERIC:
                if not _number(value, integral=field in _INTEGER):
                    block("MISSING_OR_INVALID_INPUT")
            elif not isinstance(value, str) or not value.strip():
                block("MISSING_OR_INVALID_INPUT")
        if not _reference_present(calc.get("source"), fixture_root):
            block("MISSING_CALCULATION_SOURCE")
        refs = calc.get("claim_ids")
        if not isinstance(refs, list) or not refs or any(not isinstance(x, str) or not x.strip() for x in refs):
            block("MISSING_CLAIM_REFERENCES")
        if kind in ("insurance", "two_earner", "social") and inputs.get("marital_status") != "married_unseparated":
            block("UNSUPPORTED_MARITAL_STATUS")
        if kind == "insurance" and inputs.get("pillar_contributions") != "yes":
            block("UNSUPPORTED_PILLAR_STATUS")
        if kind == "two_earner" and inputs.get("independent_employment") != "yes":
            block("UNSUPPORTED_EARNER_STATUS")
        if (kind == "two_earner" and _number(inputs.get("lower_remaining_income"))
                and _number(inputs.get("other_remaining_income"))
                and Decimal(inputs["lower_remaining_income"]) > Decimal(inputs["other_remaining_income"])):
            block("INCONSISTENT_LOWER_EARNER_INCOME")
        if kind == "childcare" and (inputs.get("same_household") != "yes" or inputs.get("care_connection") != "both_parents_work"):
            block("UNSUPPORTED_CHILDCARE_FACTS")
        if kind == "social" and inputs.get("qualifying_full_child_deduction") != "yes":
            block("UNSUPPORTED_CHILD_DEDUCTION_FACTS")
        if kind == "property_maintenance" and (inputs.get("predominantly_private") != "yes" or inputs.get("property_id") not in position_ids):
            block("UNSUPPORTED_PROPERTY_FACTS")
    return {"status": "blocked" if reasons else "candidate_for_manual_review", "reasons": reasons, "warnings": warnings}


def main() -> int:
    parser = argparse.ArgumentParser(description="Check a fictional branch fixture; never authenticate facts or perform a filing.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--case", required=True, help="Fictional case ID")
    parser.add_argument("--year", type=int, default=None, help="Tax year the fixture must declare (default: year of the shipped rules)")
    args = parser.parse_args()
    try:
        data = load_cases(args.file, args.year)
        matches = [item for item in data["cases"] if item["id"] == args.case]
        if len(matches) != 1:
            raise CaseFormatError("unknown case ID")
        result = check_case_scope(matches[0], args.file.parent, args.year)
    except CaseFormatError as exc:
        parser.exit(2, f"Fictional scope check blocked: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "candidate_for_manual_review" else 2


if __name__ == "__main__":
    raise SystemExit(main())
