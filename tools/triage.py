"""Deterministic triage: at most ten questions sort a case into a group.

The groups are Simple, Standard, Complex and Out of scope. The questions, the
signals and the plain-language reasons live in ``modules/01-intake/triage.json``;
this file only applies them. The result is a routing aid, not a tax rule. A
"not sure" answer never lowers the result. Standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
UNSURE = "unsure"
RESULTS = ("simple", "standard", "complex", "out_of_scope")


def load_triage(root: Path = ROOT) -> dict[str, Any]:
    return json.loads((root / "modules" / "01-intake" / "triage.json").read_text(encoding="utf-8"))


def _asked(question: Mapping[str, Any], answers: Mapping[str, str]) -> bool:
    cond = question.get("ask_if")
    if not cond:
        return True
    given = answers.get(cond["question"])
    return given is not None and given in cond["in"]


def _signal(question: Mapping[str, Any], value: str) -> dict[str, Any] | None:
    found = question["signals"].get(value) if value != UNSURE else question["unsure_signal"]
    return {**found, "question": question["id"]} if found else None


def check_answers(answers: Mapping[str, str], triage: Mapping[str, Any] | None = None) -> None:
    triage = triage or load_triage()
    by_id = {q["id"]: q for q in triage["questions"]}
    for qid, value in answers.items():
        if qid not in by_id:
            raise ValueError(f"unknown triage question: {qid}")
        if value != UNSURE and value not in {c["value"] for c in by_id[qid]["choices"]}:
            raise ValueError(f"{value!r} is not a choice for {qid}")


def next_question(answers: Mapping[str, str], triage: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The next triage question to ask, or None when the result is known."""
    triage = triage or load_triage()
    check_answers(answers, triage)
    if any(s["level"] == "out_of_scope" for s in _signals(answers, triage)):
        return None
    for question in triage["questions"]:
        if question["id"] not in answers and _asked(question, answers):
            return question
    return None


def _signals(answers: Mapping[str, str], triage: Mapping[str, Any]) -> list[dict[str, Any]]:
    found = []
    for question in triage["questions"]:
        if question["id"] in answers and _asked(question, answers):
            signal = _signal(question, answers[question["id"]])
            if signal:
                found.append(signal)
    return found


def triage(answers: Mapping[str, str], definition: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Sort the case. ``complete`` is False while a needed question is unanswered."""
    definition = definition or load_triage()
    check_answers(answers, definition)
    signals = _signals(answers, definition)
    soft = [s for s in signals if s["level"] == "soft"]
    soft_topics = {s["id"] for s in soft}
    if any(s["level"] == "out_of_scope" for s in signals):
        result = "out_of_scope"
    elif any(s["level"] == "complex" for s in signals) or len(soft_topics) >= definition["soft_signals_for_complex"]:
        result = "complex"
    elif soft_topics:
        result = "standard"
    else:
        result = "simple"
    complete = next_question(answers, definition) is None
    info = definition["results"][result]
    reasons = [s["reason"] for s in signals]
    if result == "simple":
        reasons = ["None of the questions pointed to anything unusual."]
    elif result == "complex" and not any(s["level"] == "complex" for s in signals):
        reasons.append("Several topics together make the case more involved.")
    out: dict[str, Any] = {"result": result, "label": info["label"], "plain": info["plain"],
                           "reasons": reasons, "signals": [s["id"] for s in signals],
                           "complete": complete,
                           "answered": len(answers), "total": len(definition["questions"])}
    if result == "out_of_scope":
        first = next(s for s in signals if s["level"] == "out_of_scope")
        out["what_to_do"] = info["what_to_do_by_signal"].get(first["id"], info["what_to_do"])
        out["reasons"] = [first["reason"]]
    return out


def seed_answers(answers: Mapping[str, str], triage_def: Mapping[str, Any] | None = None) -> dict[str, bool]:
    """Yes/no triage answers that the intake would otherwise ask again, keyed by intake question id."""
    triage_def = triage_def or load_triage()
    seeded: dict[str, bool] = {}
    for question in triage_def["questions"]:
        bank_id, value = question.get("bank_id"), answers.get(question["id"])
        if bank_id and value in ("yes", "no"):
            seeded[bank_id] = value == "yes"
    return seeded
