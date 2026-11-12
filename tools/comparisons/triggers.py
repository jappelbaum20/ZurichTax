"""Which comparisons the intake answers switch on, and how to run one by name.

The answer ids are the ones in ``modules/01-intake/questions.json`` (a test checks that every id used here
exists there). Answers use the shape ``{"status": "answered", "value": ...}``; an unanswered question
leaves the comparison "unresolved" so it is asked about rather than skipped.
"""
from __future__ import annotations

from typing import Any, Mapping

from tools.intake_logic import evaluate

from .deductions import (check_childcare, check_donation_bounds, check_further_education, check_medical_threshold,
                         check_two_earner_deduction, compare_asset_management, compare_pillar_3a,
                         compare_property_maintenance)
from .professional import compare_commute, compare_home_office_days, compare_professional_expenses


def _yes(question: str) -> dict:
    return {"question": question, "op": "equals", "value": True}


REGISTRY: dict[str, dict[str, Any]] = {
    "professional_expenses": {"function": compare_professional_expenses, "lever": "professional-expenses",
                              "when": {"any": [_yes("employed"), _yes("home_office")]},
                              "why": "You worked for an employer, so we compare the flat amount for professional costs with your actual costs."},
    "commute": {"function": compare_commute, "lever": "professional-expenses", "when": _yes("commute"),
                "why": "You travel to a workplace, so we compare public transport with your own vehicle."},
    "home_office_days": {"function": compare_home_office_days, "lever": "professional-expenses", "when": _yes("home_office"),
                         "why": "You work from home on some days, which changes your commute and meal deductions."},
    "pillar_3a": {"function": compare_pillar_3a, "lever": "pillar-3a",
                  "when": {"any": [_yes("pillar_3a"), _yes("pension_accounts")]},
                  "why": "You have a pillar 3a or similar account, so we check how much room is left this year."},
    "property_maintenance": {"function": compare_property_maintenance, "lever": "property-maintenance",
                             "when": {"any": [_yes("owned_property"), _yes("rental_income"),
                                              {"question": "home_tenure", "op": "equals", "value": "owned"}]},
                             "why": "You own property or receive rent, so we compare the flat upkeep rate with your actual costs."},
    "medical_costs": {"function": check_medical_threshold, "lever": "medical-costs", "when": _yes("medical_costs"),
                      "why": "You paid medical costs yourself, so we check whether they reach the threshold."},
    "donations": {"function": check_donation_bounds, "lever": "donations", "when": _yes("donations"),
                  "why": "You made donations, so we check the minimum and the upper limit."},
    "asset_management": {"function": compare_asset_management, "lever": "asset-management",
                         "when": {"any": [_yes("accounts"), _yes("foreign_accounts")]},
                         "why": "You hold accounts or securities, so we compare the flat fee deduction with your actual fees."},
    "childcare": {"function": check_childcare, "lever": "childcare", "when": _yes("childcare"),
                  "why": "You paid for childcare, so we check the conditions and the yearly maximum per child."},
    "two_earner": {"function": check_two_earner_deduction, "lever": "two-earner",
                   "when": {"all": [{"any": [{"question": "civil_status_dec31", "op": "equals", "value": "married"},
                                             {"question": "civil_status_dec31", "op": "equals", "value": "registered_partnership"}]},
                                    {"any": [_yes("employed"), _yes("self_employment")]}]},
                   "why": "You are married or in a registered partnership and work (as an employee or for yourself), so we check the deduction for two earners."},
    "further_education": {"function": check_further_education, "lever": "further-education", "when": _yes("education"),
                          "why": "You paid for training yourself, so we check the conditions and the yearly maximum."},
}


def intake_question_ids() -> set[str]:
    """Every question id the triggers read."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "question" in node:
                found.add(node["question"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    for entry in REGISTRY.values():
        walk(entry["when"])
    return found


def triggered_comparisons(answers: Mapping[str, Mapping]) -> list[dict]:
    """The comparisons the answers switch on: ``on`` when they apply, ``ask`` when an answer is still open."""
    out = []
    for comparison_id, entry in REGISTRY.items():
        verdict = evaluate(entry["when"], dict(answers))
        if verdict is False:
            continue
        out.append({"comparison": comparison_id, "lever": entry["lever"], "switch": "on" if verdict else "ask",
                    "why": entry["why"]})
    return out


def run_comparison(comparison_id: str, **facts: Any):
    """Run one comparison by name with its facts (keyword arguments)."""
    try:
        function = REGISTRY[comparison_id]["function"]
    except KeyError as exc:
        raise ValueError(f"unknown comparison: {comparison_id}") from exc
    return function(**facts)
