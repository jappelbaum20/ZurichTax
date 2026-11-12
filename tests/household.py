"""A fictional household built through the normal flow, for the yearly-confirmation tests.

Master data goes in through ``save_master_item`` (the setup flow). The intake
answers for the earlier year are given one by one through ``RunSession``, which
asks the questions in order and skips the ones that do not apply. Nothing is
padded into item details. Fictional data only.
"""
from __future__ import annotations

from pathlib import Path

from tools import setup_flow as sf
from tools.pipeline_state import load_pipeline
from tools.run_session import RunSession
from tools.storage import LocalOnlyStore

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")
AHV = "756.0000.0000.00"
IBAN = "CH00 0000 0000 0000 1234 5"

ANSWERS = {
    "has_prior_return": True, "has_carry_forward": False, "carry_forward_review": "No carry-forward items.",
    "prior_year_changes": "Nothing changed.",
    "household_members": ["Alex Muster (fictional)", "Sam Muster (fictional)", "Mia Muster (fictional)"],
    "civil_status_dec31": "married", "married_during_year": False, "children": True,
    "children_details": ["Mia Muster (fictional)"], "childcare": True, "supported_persons": False,
    "date_of_birth": "01.01.1980", "ahv_number": AHV, "nationality": "Switzerland",
    "residence_permit": "swiss_citizen", "church_membership": True, "confession": "reformed",
    "refund_iban": IBAN, "resident_canton": "ZH", "municipality_dec31": "Zuerich",
    "residence_address": "Beispielweg 1, Zuerich", "moved_during_year": False, "cross_border_move": False,
    "home_tenure": "rented", "rooms": 4, "employed": True, "employer_name": "Acme AG (fictional)",
    "employers_periods": ["Acme AG (fictional): 1 January to 31 December"],
    "gross_salary": [{"employer": "Acme AG (fictional)", "chf": 100000}], "commute": True,
    "commute_details": "Train, 20 km", "work_meals": False, "home_office": False, "education": False,
    "quellensteuer": False, "accounts": True, "account_details": ["Main account", "Old savings account"],
    "joint_or_coowned": False, "foreign_accounts": False, "crypto": False, "pension_accounts": True,
    "vehicles": True, "owned_property": False, "loans_given": False, "debts": False, "health_premiums": True,
    "health_insurer": "Health insurer (fictional)", "medical_costs": False, "premium_reductions": False,
    "pillar_3a": True, "pillar_3a_provider": "Pillar 3a provider (fictional)",
    "pension_fund_name": "Pension fund (fictional)", "pillar_2_buyin": False, "pension_withdrawal": False,
    "donations": False, "alimony": False, "side_income": False, "self_employment": False,
    "active_business_owner": False, "rental_income": False, "inheritance_gift": False,
    "other_changes": "Nothing.",
}


def item(item_id, kind, label, year=2025, **extra):
    rec = {"id": f"{item_id}@v1", "item_id": item_id, "version": 1, "kind": kind, "label": label,
           "valid_from_year": year, "ended_year": None, "last_confirmed_year": year, "supersedes": None}
    rec.update(extra)
    return rec


def master_items():
    return [
        item("alex", "person", "Alex Muster (fictional)", identifier_name="AHV number", identifier_value=AHV),
        item("sam", "person", "Sam Muster (fictional)"),
        item("mia", "child", "Mia Muster (fictional)"),
        item("home", "address", "Beispielweg 1, Zuerich", details={"municipality": "Zuerich", "canton": "ZH"}),
        item("acme", "employer", "Acme AG (fictional)"),
        item("bank-main", "bank_account", "Main account", identifier_name="IBAN", identifier_value=IBAN),
        item("bank-old", "bank_account", "Old savings account"),
        item("health", "insurance", "Health insurer (fictional)"),
        item("p3a", "pension", "Pillar 3a provider (fictional)", details={"pillar": "3a"}),
        item("pk", "pension", "Pension fund (fictional)", details={"pillar": "2"}),
        item("car", "vehicle", "Small car (fictional)"),
    ]


def build(vault, consent, folder, state_dir, answers=None, year=2025):
    """Create the household in ``vault`` and answer every question that is asked in ``year``.

    Returns the finished ``RunSession`` (its ``answers`` are what was asked).
    """
    vault.create_vault("Fictional vault")
    kept = LocalOnlyStore(folder)
    for rec in master_items():
        sf.save_master_item(vault, kept, consent, rec)
    session = RunSession.start(PIPELINE, state_dir, tax_year=year, run_kind="synthetic",
                               taxpayer_id="taxpayer-1", storage=vault)
    given = answers or ANSWERS
    while (question := session.next_question()) is not None:
        session.answer(question["id"], given[question["id"]])
    return session
