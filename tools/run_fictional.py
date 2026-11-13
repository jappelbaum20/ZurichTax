#!/usr/bin/env python3
"""Replay the public synthetic main case against reviewed source claims.

No portal, real taxpayer, real submission, or independent execution is
involved. The state-machine portion uses mocked review and approval records
solely to exercise mechanics; it does not pass real module checks or gates.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from tools import choice_lists
from tools.check_case_scope import default_tax_year
from tools.year_pack import figure_policy, load_pack
from tools.calculators import (CalculationError, OtherProfessionalExpense, OwnershipEvidence,
    SourceAmount, TaxCredit, TaxLiability, compare_professional_other_expenses, convert_fx, estimate_refund)
from tools.intake_logic import evaluate
from tools.triage import triage
from tools.pipeline_state import PipelineRun, load_pipeline
from tools.validate_ledger import Validator
from tools.validate_sources import validate_rule_bundle


ROOT = Path(__file__).resolve().parents[1]
# The default year is the one declared by the shipped rules file; every
# function below also accepts an explicit tax_year.
TAX_YEAR = default_tax_year()


def fixture_paths(tax_year: int) -> tuple[Path, Path, Path, Path]:
    case = ROOT / "examples" / f"fictional-{tax_year}"
    return case, case / "records", case / "source-docs", case / "expected"


CASE, RECORDS, SOURCES, EXPECTED = fixture_paths(TAX_YEAR)


class FixtureError(ValueError):
    """A fictional input, expected result, or reconciliation is inconsistent."""


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value: Any, label: str) -> Decimal:
    if not isinstance(value, str):
        raise FixtureError(f"{label} must be a decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise FixtureError(f"invalid {label}") from exc
    if not result.is_finite():
        raise FixtureError(f"nonfinite {label}")
    return result


def validate_intake(profile: dict[str, Any], question_bank: dict[str, Any], checklist: dict[str, Any],
                    tax_year: int = TAX_YEAR) -> None:
    answers = profile.get("answers", {})
    questions = choice_lists.resolve_choices(question_bank["questions"], tax_year)   # closed lists of the year
    if profile.get("tax_year") != tax_year or set(answers) != {item["id"] for item in questions}:
        raise FixtureError("intake year or question coverage is incomplete")
    triggers: set[str] = set()
    for item in questions:
        record = answers[item["id"]]
        skip = evaluate(item["skip_if"], answers) if item["skip_if"] else False
        if skip is None:
            raise FixtureError("intake skip predicate is unresolved")
        if skip:
            if record.get("status") != "not applicable" or not str(record.get("reason", "")).strip():
                raise FixtureError("skipped intake answer lacks a reason")
            continue
        if record.get("status") != "answered" or record.get("value") is None:
            raise FixtureError("an applicable intake answer is unresolved")
        value = record["value"]
        answer_type = item["answer_type"]
        if ((answer_type == "boolean" and type(value) is not bool)
                or (answer_type == "integer" and type(value) is not int)
                or (answer_type in {"list", "money_list", "account_list"} and not isinstance(value, list))
                or (answer_type in {"text", "single_choice"} and (not isinstance(value, str) or not value.strip()))
                or (answer_type == "single_choice" and value not in item.get("options", []))):
            raise FixtureError("intake answer has an incompatible type or option")
        for trigger in item["triggers"]:
            outcome = evaluate(trigger["when"], answers)
            if outcome is True and trigger["target"].startswith("document:"):
                triggers.add(trigger["target"].split(":", 1)[1])
    flags = {name: evaluate(predicate, answers) for name, predicate in question_bank["scope_flags"].items()}
    if any(value is None for value in flags.values()) or flags != profile.get("scope_flags"):
        raise FixtureError("scope flags do not match the resolved intake")
    if set(profile.get("triggered_documents", [])) != triggers:
        raise FixtureError("triggered document list is incomplete")
    items = checklist.get("items", [])
    if len(items) != len(triggers) or {item.get("document_id") for item in items} != triggers:
        raise FixtureError("document checklist does not cover triggered items")
    for item in items:
        parts = item.get("source_ref", "").split()
        if item.get("status") != "received" or not parts or not (SOURCES / parts[0]).is_file():
            raise FixtureError("required fictional document is not received")
    if checklist.get("pending") or profile.get("pending_items"):
        raise FixtureError("fictional intake has unresolved material")
    sorting = profile.get("triage")
    if sorting is not None and (not sorting.get("answers") or sorting.get("result") != triage(sorting["answers"])["result"]):
        raise FixtureError("triage result does not follow from the triage answers")
    approval = profile.get("intake_approval", {})
    if approval.get("status") != "simulated" or approval.get("run_kind") != "synthetic":
        raise FixtureError("fixture approval must be explicitly simulated")


def validate_source_facts(ledger: list[dict[str, str]], source_index: list[dict[str, str]], source_root: Path,
                          tax_year: int = TAX_YEAR) -> None:
    """Re-extract every fictional monetary fact from its exact Markdown line."""
    by_id = {row["id"]: row for row in ledger}
    if len(by_id) != len(ledger):
        raise FixtureError("duplicate ledger identifier")
    refs = {row["ledger_id"]: row for row in source_index}
    if len(refs) != len(source_index) or set(refs) != set(by_id):
        raise FixtureError("source index does not identify every ledger row once")
    seen: set[str] = set()
    pattern = re.compile(r"^(P[1-9]\d*-L\d+)\s*\|\s*([A-Z][A-Z0-9-]+)\s*\|\s*(CHF|USD)\s*\|\s*([0-9]+(?:\.[0-9]+)?)\s*$")
    parsed: dict[tuple[str, str], tuple[str, str, str]] = {}
    for path in source_root.glob("*.md"):
        text = path.read_text(encoding="utf-8")
        if "FICTIONAL" not in text or str(tax_year) not in text or "Case A" not in text:
            raise FixtureError("a fictional source lacks case, year or synthetic label")
        for line in text.splitlines():
            match = pattern.match(line)
            if match:
                locator, ident, currency, amount = match.groups()
                key = (path.name, locator)
                if key in parsed or ident in seen:
                    raise FixtureError("duplicate fictional monetary source")
                parsed[key] = (ident, currency, amount)
                seen.add(ident)
    if seen != set(by_id):
        raise FixtureError("fictional source figures and ledger IDs differ")
    for ident, row in by_id.items():
        ref = refs[ident]
        if ref["source_file"] != row["source_file"] or ref["page"] != row["page"]:
            raise FixtureError("source index file or page differs from ledger")
        fact = parsed.get((ref["source_file"], ref["locator"]))
        if not fact or fact[0] != ident or fact[1] != row["currency"] or number(fact[2], ident) != number(row["amount_orig"], ident):
            raise FixtureError("source amount, currency or locator differs from extraction")


def check_expected(expected: dict[str, Any], computed: dict[str, Decimal], ledger_ids: set[str], rule_ids: set[str],
                   tax_year: int = TAX_YEAR) -> None:
    figures = expected.get("figures", {})
    if expected.get("tax_year") != tax_year or set(figures) != set(computed):
        raise FixtureError("expected schedule coverage differs from computed figures")
    for key, actual in computed.items():
        row = figures[key]
        if number(row.get("amount"), key) != actual:
            raise FixtureError(f"schedule variance: {key}")
        if not row.get("ledger_ids") or not set(row["ledger_ids"]).issubset(ledger_ids) or not row.get("formula"):
            raise FixtureError(f"untraceable schedule figure: {key}")
        if not set(row.get("rule_ids", [])).issubset(rule_ids):
            raise FixtureError(f"unknown rule reference: {key}")


def reconcile_export(fields: list[dict[str, Any]], export: dict[str, Any], ledger: list[dict[str, str]],
                     tax_year: int = TAX_YEAR) -> Decimal:
    """Compare every fixture field and compute refund without duplicate credits."""
    if export.get("tax_year") != tax_year or "synthetic" not in export.get("status", "").lower():
        raise FixtureError("export is not labeled as the synthetic tax-year fixture")
    expected = {field["field_key"]: number(field["amount"], field["field_key"]) for field in fields}
    if len(expected) != len(fields) or not isinstance(export.get("paper_fields"), dict) or set(export["paper_fields"]) != set(expected):
        raise FixtureError("export has missing, duplicate or unexpected paper fields")
    for key, value in expected.items():
        if number(export["paper_fields"][key], key) != value:
            raise FixtureError(f"unexplained export variance: {key}")
    rows = {row["id"]: row for row in ledger}
    provisional = export.get("provisional", {})
    if provisional.get("liability_basis") != "gross_before_credits":
        raise FixtureError("synthetic provisional liability basis is unresolved")
    for key, ident in (("cantonal_municipal", "PROV-ZH"), ("federal", "PROV-DBST")):
        if number(provisional.get(key), key) != number(rows[ident]["chf_declared"], ident):
            raise FixtureError("provisional liability differs from its source")
    entries = provisional.get("credits")
    if not isinstance(entries, list):
        raise FixtureError("complete credit inventory is required")
    expected_credits = {
        "wage-A": ("wage-payment-A", "wage_withholding", "WAGE-WITHHOLDING"),
        "investment-A": ("investment-payment-A", "investment_withholding", "CHF-VST"),
        "prepayment-A": ("payment-A", "prepayment", "PREPAYMENT"),
    }
    ids = [entry.get("credit_id") for entry in entries]
    payments = [entry.get("payment_id") for entry in entries]
    if len(ids) != len(set(ids)) or len(payments) != len(set(payments)):
        raise FixtureError("duplicate credit ID or underlying payment")
    if set(ids) != set(expected_credits):
        raise FixtureError("credit inventory is incomplete or contains extra items")
    credits = []
    for entry in entries:
        expected_payment, expected_kind, ledger_id = expected_credits[entry["credit_id"]]
        if (entry.get("payment_id"), entry.get("kind"), entry.get("ledger_id")) != (expected_payment, expected_kind, ledger_id):
            raise FixtureError("credit identifier, kind or source does not match")
        if number(entry.get("amount"), "credit") != number(rows[ledger_id]["chf_declared"], ledger_id):
            raise FixtureError("credit amount differs from its source")
        credits.append(TaxCredit(credit_id=entry["credit_id"], payment_id=entry["payment_id"],
            kind=entry["kind"], amount_chf=entry["amount"], tax_year=tax_year,
            source_file=rows[ledger_id]["source_file"], locator="fictional source index",
            applicability_evidence="fictional provisional statement identifies credit treatment"))
    liabilities = [TaxLiability(jurisdiction=jurisdiction, amount_chf=provisional[key], tax_year=tax_year,
        basis="gross_before_credits", source_file="provisional.md", locator=locator,
        basis_evidence="fictional provisional statement P1-L05 explicitly says gross")
        for jurisdiction, key, locator in (("cantonal_municipal", "cantonal_municipal", "P1-L02"),
                                          ("federal", "federal", "P1-L03"))]
    try:
        result = estimate_refund(tax_year=tax_year, liabilities=liabilities, credits=credits,
                                 credits_completeness_evidence="fictional provisional statement P1-L05")
    except CalculationError as exc:
        raise FixtureError("refund inputs are not consistent") from exc
    return result.net_credit_minus_liability


def _mechanics_only_pipeline(tax_year: int = TAX_YEAR) -> dict[str, Any]:
    """Exercise synthetic state transitions with mocked review/approval claims."""
    CASE, RECORDS, SOURCES, EXPECTED = fixture_paths(tax_year)
    pipeline = load_pipeline(ROOT / "orchestration/pipeline.json")
    run = PipelineRun(pipeline, tax_year=tax_year, run_kind="synthetic", taxpayer_id="simulated-taxpayer")
    artifacts = {
        "01-intake": [CASE / "profile.json"],
        "02-documents": [RECORDS / "documents-checklist.json"],
        "03-extraction": [RECORDS / "ledger-extracted-03.csv", RECORDS / "source-index.csv"],
        "04-valuation": [RECORDS / "ledger.csv", RECORDS / "ownership-evidence.csv"],
        "05-deductions": [RECORDS / "rule-evaluation.json"],
        "06-optimization": [RECORDS / "lever-evaluation.json", RECORDS / "decisions.md"],
        "07-schedule": [EXPECTED / "schedule.json", RECORDS / "20261109_ZurichTax_Working-Schedule_v1.md"],
        "08-filing": [RECORDS / "entry-sheet.md", RECORDS / "beilagen-guide.md", RECORDS / "bemerkungen.md"],
        "09-reconciliation": [RECORDS / "synthetic-export.json", RECORDS / "reconciliation.md"],
        "10-archive": [RECORDS / "carry-forward.json", RECORDS / "carry-forward.md"],
    }
    for module in pipeline["modules"]:
        module_id = module["id"]
        run.begin(module_id, worker_id="simulated-worker")
        run.submit_for_review(module_id, artifacts={path.name: path for path in artifacts[module_id]})
        checks = {check_id: {"verdict": "pass", "evidence": "MOCKED fixture review for state mechanics only; not real module evidence"}
                  for check_id in module["check_ids"]}
        run.review(module_id, reviewer_id="simulated-reviewer", reviewer_role="reviewer", checks=checks)
        if module["requires_taxpayer_approval"]:
            run.approve(module_id, {"actor_id": run.taxpayer_id, "actor_role": "taxpayer", "explicit": True,
                "run_id": run.run_id, "run_kind": "synthetic", "module_id": module_id,
                "tax_year": tax_year, "artifact_hash": run.status(module_id)["artifact_hash"]})
        run.close(module_id)
    return {"run_kind": "synthetic", "mock_state_count": len(pipeline["modules"]),
            "limitation": "Mocked review and gates demonstrate state mechanics only; no real module check, approval, entry or filing is established."}


def run_fictional(source_dir: str | Path, tax_year: int = TAX_YEAR) -> dict[str, Any]:
    """Validate fixed synthetic inputs and independently specified expectations."""
    CASE, RECORDS, SOURCES, EXPECTED = fixture_paths(tax_year)
    policy = figure_policy(tax_year)
    if not policy.figures_allowed:
        raise FixtureError(policy.message)
    pack = load_pack(tax_year)
    bundle = validate_rule_bundle(pack.file("rules"), pack.file("field_map"), source_dir, pack.file("review_receipt"))
    profile = read_json(CASE / "profile.json")
    bank = read_json(ROOT / "modules/01-intake/questions.json")
    validate_intake(profile, bank, read_json(RECORDS / "documents-checklist.json"), tax_year)
    ledger = read_csv(RECORDS / "ledger.csv")
    index = read_csv(RECORDS / "source-index.csv")
    issues = Validator(SOURCES).validate(RECORDS / "ledger.csv", RECORDS / "source-index.csv",
        RECORDS / "ledger-classification.csv", RECORDS / "ownership-evidence.csv", RECORDS / "ledger-extracted.csv")
    if issues:
        raise FixtureError("fixture ledger structure is inconsistent")
    validate_source_facts(ledger, index, SOURCES, tax_year)
    phase03, phase09 = read_csv(RECORDS / "ledger-extracted-03.csv"), read_csv(RECORDS / "ledger-extracted-09.csv")
    if phase03 + phase09 != read_csv(RECORDS / "ledger-extracted.csv"):
        raise FixtureError("extraction snapshots are not an accumulated chronological baseline")
    if any(row["source_file"] == "provisional.md" for row in phase03) or any(row["source_file"] != "provisional.md" for row in phase09):
        raise FixtureError("provisional figures appeared before simulated entry")
    rows = {row["id"]: row for row in ledger}
    for row in ledger:
        if row["currency"] == "CHF":
            if row["fx_source"] != "identity:CHF" or number(row["fx_rate"], "CHF identity") != 1:
                raise FixtureError("CHF source amount was incorrectly converted")
            if number(row["amount_chf"], "CHF amount") != number(row["amount_orig"], "source amount"):
                raise FixtureError("CHF source amount was changed")
        if number(row["amount_chf"], "CHF amount") * number(row["share"], "share") != number(row["chf_declared"], "declared amount"):
            raise FixtureError("ledger declared share calculation differs")
    amount = lambda key: number(rows[key]["chf_declared"], key)
    if amount("SAL-GROSS") - amount("SAL-PAYROLL-DEDUCTIONS") != amount("SAL-NET"):
        raise FixtureError("salary source does not tie")
    ownership = read_csv(RECORDS / "ownership-evidence.csv")
    ownership_by_id = {row["ledger_id"]: row for row in ownership}
    for ident in ("CHF-JOINT", "CHF-INTEREST", "CHF-VST", "USD-BANK", "FOREIGN-CHF-INTEREST"):
        item = ownership_by_id[ident]
        text = (SOURCES / item["source_file"]).read_text(encoding="utf-8")
        source_lines = [line for line in text.splitlines() if line.startswith(item["locator"] + " |")]
        if len(source_lines) != 1 or number(source_lines[0].split("|")[-1].strip(), "documented share") != number(item["share"], "ownership share"):
            raise FixtureError("account ownership share is not supported by the fictional source")
    foreign = convert_fx(bundle=bundle,
        source_amount=SourceAmount(ledger_id="USD-BANK", position_id="USD-BANK", amount=rows["USD-BANK"]["amount_orig"],
            currency="USD", tax_year=tax_year, source_file="accounts.md", locator="P1-L05"),
        ownership=OwnershipEvidence(position_id="USD-BANK", share=rows["USD-BANK"]["share"], tax_year=tax_year,
            source_file="ownership.md", locator="P1-L04", reason="explicit synthetic ownership"),
        jurisdiction="ZH", rate_basis="year_end", value_kind="asset", position_type="foreign_bank_balance",
        instrument_evidence="ownership.md P1-L05", basis_evidence=f"{tax_year} year-end bank balance",
        partial_year=False, residency_evidence="facts.md P1-L03", international_allocation=False,
        allocation_evidence="facts.md P1-L03", valuation_date=f"{tax_year}-12-31")
    if (foreign.rate != number(rows["USD-BANK"]["fx_rate"], "rate") or foreign.amount_chf != number(rows["USD-BANK"]["amount_chf"], "CHF amount")
            or foreign.declared_chf != amount("USD-BANK") or rows["USD-BANK"]["fx_source"] != foreign.rate_claim_id):
        raise FixtureError("foreign bank FX result differs from the ledger")
    if rows["FOREIGN-CHF-INTEREST"]["currency"] != "CHF" or "CHF-denominated, CHF-paid" not in (SOURCES / "accounts.md").read_text(encoding="utf-8"):
        raise FixtureError("foreign interest must be directly sourced CHF, without inferred FX")
    work = OtherProfessionalExpense(ledger_id="WORK-EQUIPMENT", amount_chf=amount("WORK-EQUIPMENT"), tax_year=tax_year,
        category="other_professional", source_file="expenses.md", locator="P1-L02",
        classification_evidence="expenses.md P1-L05", home_office_related=False,
        reimbursement_status="none", reimbursement_evidence="salary.md P1-L07")
    comparison = compare_professional_other_expenses(bundle=bundle, tax_year=tax_year, jurisdiction="ZH",
        net_employment_income=amount("SAL-NET"), salary_source="salary.md", salary_locator="P1-L04",
        employment_kind="primary", full_year_employment=True, full_year_residency=True,
        residency_evidence="facts.md P1-L03", eligibility_evidence="salary.md P1-L01",
        actual_expenses=[work], completeness_evidence="expenses.md P1-L01")
    if comparison.amounts["higher_option"] != "flat":
        raise FixtureError("expected professional-expense choice differs")
    interest = amount("CHF-INTEREST") + amount("FOREIGN-CHF-INTEREST")
    premium = amount("HEALTH-PREMIUM")
    reduction = amount("PREMIUM-REDUCTION")
    insurance_subtotal = premium + interest
    eligible_insurance = insurance_subtotal - reduction
    cap_zh = bundle.claim("insurance.other.covered.zh")
    cap_dbst = bundle.claim("insurance.other.covered.dbst")
    for cap, jurisdiction in ((cap_zh, "ZH"), (cap_dbst, "DBST")):
        if cap.tax_year != tax_year or cap.unit != "CHF_per_year" or jurisdiction not in cap.jurisdictions:
            raise FixtureError("insurance cap claim metadata is incompatible")
    insurance_zh = min(eligible_insurance, cap_zh.value)
    insurance_dbst = min(eligible_insurance, cap_dbst.value)
    if insurance_zh != insurance_dbst:
        raise FixtureError("fixture expected equal insurance deductions across jurisdictions")
    flat = comparison.amounts["flat"]
    actual_other = comparison.amounts["actual_other"]
    income = amount("SAL-NET") + interest
    deductions = flat + insurance_zh
    net = income - deductions
    wealth = amount("CHF-JOINT") + amount("USD-BANK")
    refund = reconcile_export(read_json(EXPECTED / "paper-fields.json")["fields"],
                              read_json(RECORDS / "synthetic-export.json"), ledger)
    saving = amount("ALT-TAX") - amount("BASE-TAX")
    if saving != (flat - actual_other) * Decimal("0.25") or amount("BASE-TAX") != amount("PROV-ZH") + amount("PROV-DBST"):
        raise FixtureError("synthetic optimization scenario does not tie")
    computed = {"salary":amount("SAL-NET"), "interest":interest, "income_total":income,
        "professional_flat":flat, "professional_actual":actual_other, "premium":premium,
        "premium_reduction":reduction, "insurance_subtotal":insurance_subtotal,
        "eligible_insurance":eligible_insurance, "investment_withholding":amount("CHF-VST"),
        "insurance":insurance_zh, "deductions":deductions, "net_income":net, "taxable_income":net,
        "joint_chf":amount("CHF-JOINT"), "foreign_chf":amount("USD-BANK"), "wealth_total":wealth,
        "tax_zh":amount("PROV-ZH"), "tax_dbst":amount("PROV-DBST"), "prepayment":amount("PREPAYMENT"),
        "refund":refund, "optimization_saving":saving}
    rules = read_json(pack.file("rules"))
    check_expected(read_json(EXPECTED / "schedule.json"), computed, set(rows), set(rules["claims"]) | set(rules["definitions"]), tax_year)
    evaluations = read_json(RECORDS / "rule-evaluation.json")
    if {item["rule_id"] for item in evaluations} != set(rules["definitions"]) or len(evaluations) != len(rules["definitions"]):
        raise FixtureError("rule evaluation does not cover every definition")
    for item in evaluations:
        definition = rules["definitions"][item["rule_id"]]
        if (item["status"] not in {"applied", "not eligible", "needs advisor"} or not item["reason"]
                or item["source"] != definition["source"]["document_id"]
                or item["source_pdf_page"] != definition["source"]["pdf_page"]
                or item["claim_ids"] != definition["claim_ids"]):
            raise FixtureError("rule evaluation is incomplete or source reference differs")
    levers = read_json(RECORDS / "lever-evaluation.json")
    catalog = read_json(ROOT / "modules/06-optimization/lever-catalog.json")
    if {item["lever_id"] for item in levers} != {item["id"] for item in catalog["levers"]} or len(levers) != len(catalog["levers"]):
        raise FixtureError("lever evaluation does not cover the catalog")
    applied = [item for item in levers if item["status"] == "applied"]
    if len(applied) != 1 or applied[0]["lever_id"] != "professional-expenses" or number(applied[0]["effect_chf"], "effect") != saving or not applied[0].get("rule_ids"):
        raise FixtureError("fictional applied-lever effect is not supported")
    fields = read_json(EXPECTED / "paper-fields.json")["fields"]
    for field in fields:
        sourced = bundle.field(field["field_key"])
        if (sourced.tax_year != tax_year or sourced.paper_id != field["paper_id"] or sourced.form != field["form"]
                or tuple(field["jurisdictions"]) != sourced.jurisdictions or sourced.digital_ui_verified
                or sourced.source["document_id"] != field["source_document"]
                or sourced.source["pdf_page"] != field["source_pdf_page"]
                or number(field["amount"], "paper field") != computed[field["figure"]]):
            raise FixtureError("paper field differs from reviewed source or schedule")
    carry = read_json(RECORDS / "carry-forward.json")
    candidates = carry["candidates"]
    if (carry["prefill_count"] != len(candidates) or len(candidates) * 2 < len(bank["questions"])
            or any(item["confirmed_for_target_year"] is not False for item in candidates.values())):
        raise FixtureError("carry-forward coverage or confirmation status is inconsistent")
    return {"case": "fictional-case-A", "tax_year": tax_year, "figure_label": policy.label, "source_rows": len(ledger),
            "intake_questions": len(bank["questions"]), "rule_definitions": len(evaluations),
            "paper_fields": len(fields), "synthetic_refund_chf": str(refund),
            "pipeline_mechanics": _mechanics_only_pipeline(tax_year),
            "limitation": "Deterministic synthetic replay only; no real review, entry, filing, taxpayer approval or platform-session acceptance."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", default=os.environ.get("TAX_SKILL_SOURCE_DIR"),
                        help="local cache of the pinned official PDFs; or set TAX_SKILL_SOURCE_DIR")
    args = parser.parse_args()
    if not args.source_dir:
        parser.error("--source-dir or TAX_SKILL_SOURCE_DIR is required")
    try:
        print(json.dumps(run_fictional(args.source_dir), indent=2))
    except (FixtureError, CalculationError, OSError, ValueError) as exc:
        parser.exit(1, f"Synthetic fixture replay blocked: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
