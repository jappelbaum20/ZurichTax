"""Optional, model-neutral evaluator for intake question predicates.

The question bank is the contract. This helper keeps unresolved answers from
silently activating or skipping a branch and requires only the Python stdlib.
"""

from __future__ import annotations

from typing import Any


def evaluate(predicate: dict[str, Any], answers: dict[str, dict[str, Any]]) -> bool | None:
    """Return True, False, or None for an unresolved predicate.

    Answers use ``{'status': 'answered', 'value': ...}``, ``pending`` or
    ``not applicable``. A missing answer is pending. Compound predicates use
    three-valued any/all logic so a known outcome does not depend on unknowns.
    """
    if "any" in predicate or "all" in predicate:
        if set(predicate) not in ({"any"}, {"all"}):
            raise ValueError("Invalid compound predicate")
        operator = next(iter(predicate))
        parts = predicate[operator]
        if not isinstance(parts, list) or not parts:
            raise ValueError("A compound predicate needs at least one member")
        values = [evaluate(part, answers) for part in parts]
        if operator == "any":
            return True if True in values else (None if None in values else False)
        return False if False in values else (None if None in values else True)

    operator = predicate.get("op")
    if operator not in {"equals", "answered"} or not isinstance(predicate.get("question"), str):
        raise ValueError("Invalid question predicate")
    record = answers.get(predicate["question"])
    if record is None:
        return None
    status = record.get("status")
    if status == "pending":
        return None
    if status == "not applicable":
        return False if operator == "answered" else None
    if status != "answered" or "value" not in record or record["value"] is None:
        raise ValueError("Invalid answer record")
    if operator == "answered":
        return True
    if "value" not in predicate:
        raise ValueError("An equals predicate requires a value")
    actual, expected = record["value"], predicate["value"]
    return type(actual) is type(expected) and actual == expected
