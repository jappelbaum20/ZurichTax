"""Year-over-year confirmation: "Confirm for N".

Works on any ``VaultStorage`` backend. When a new tax year N starts and the
vault holds year N-1, ``build_confirmation`` lists every reusable item (master
data) with a "Still correct" tick and a "Changed" value, and ``apply_confirmation``
turns the filled-in list into facts for year N:

* ticked        -> the item is confirmed for N and its answers are pre-filled
                   (origin "carried and confirmed");
* changed value -> a new version starts in N, the old one stays (origin "changed");
* ended         -> the item is marked ended, never deleted;
* nothing ticked-> the item stays unconfirmed and its questions are asked again.

Nothing is carried silently: an answer exists for year N only after the
taxpayer ticked or changed the item it comes from.

A sheet is plain data: ``{"year": N, "rows": [{"record_id", "item_id", "kind",
"label", "current", "still_correct", "changed", "ended"}]}``. ``changed`` is
the new value as text (it replaces the item's name) or a dict of changes such
as ``{"details": {"city": "Winterthur"}}`` that the assistant built from what
the taxpayer said. Backends keep the sheet where the taxpayer can see it (in
Notion: the "Confirm for N" view of Master data).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from .intake_logic import evaluate
    from .storage import StorageError, VaultStorage
except ImportError:  # run from the tools directory
    from intake_logic import evaluate
    from storage import StorageError, VaultStorage

QUESTIONS_PATH = Path(__file__).resolve().parents[1] / "modules" / "01-intake" / "questions.json"
KIND_ORDER = ["person", "child", "address", "employer", "bank_account", "insurance", "pension", "property", "vehicle"]


def load_questions(path: str | Path = QUESTIONS_PATH) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["questions"]


# ---- which answers an item can pre-fill -----------------------------------
def _labels(items: list[dict[str, Any]]) -> list[str]:
    return [i["label"] for i in items]


def _mark_driven(question: dict[str, Any], by_kind: dict[str, list[dict[str, Any]]], put) -> None:
    """Pre-fill a question from the master data category its ``master_data`` marker names.

    Only questions marked ``reusable`` take part. An identifier question (AHV
    number, IBAN) is answered only by an item that carries that identifier, and
    only with how it is kept, never with the number. A list question takes the
    labels of all items of its category. A text question that asks for a name
    takes the label of the first item. Other attribute questions (date of
    birth, nationality, ...) are pre-filled only from a ``details`` entry named
    like the question; see ``proposed_answers``. Pillar 3a items answer the 3a
    provider question, all other pension items answer the pension fund question.
    """
    mark = question.get("master_data") or {}
    if not mark.get("reusable") or not mark.get("category"):
        return
    sources = by_kind.get(mark["category"], [])
    if mark["category"] == "pension":
        is_3a = lambda i: str(i.get("details", {}).get("pillar", "")).lower() == "3a"  # noqa: E731
        sources = [i for i in sources if is_3a(i) == (question["id"] == "pillar_3a_provider")]
    if mark.get("identifier_name"):
        have = [i for i in sources if i.get("identifier_name") == mark["identifier_name"]]
        put(question["id"], f"on file ({have[0].get('identifier_choice', 'stored')})" if have else None, have[:1])
    elif question.get("answer_type") in ("list", "account_list"):
        put(question["id"], _labels(sources), sources)
    elif question.get("answer_type") == "text" and "name" in question.get("input_hint", "").lower():
        put(question["id"], sources[0]["label"] if sources else None, sources[:1])


def proposed_answers(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Intake answers that follow from these master data versions.

    Returns ``{question_id: {"value": ..., "sources": [item_id, ...]}}``. Every
    item also pre-fills any question whose id appears as a key in its
    ``details`` (standing facts such as ``church_membership`` or ``crypto``).
    """
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_kind.setdefault(item["kind"], []).append(item)
    out: dict[str, dict[str, Any]] = {}

    def put(question: str, value: Any, sources: list[dict[str, Any]]) -> None:
        if sources:
            out[question] = {"value": value, "sources": [s["item_id"] for s in sources]}

    people = by_kind.get("person", []) + by_kind.get("child", [])
    put("household_members", _labels(people), people)
    kids = by_kind.get("child", [])
    put("children", True, kids)
    put("children_details", _labels(kids), kids)
    homes = by_kind.get("address", [])
    put("residence_address", homes[0]["label"] if homes else None, homes[:1])
    for question, key in (("municipality_dec31", "municipality"), ("resident_canton", "canton")):
        have = [h for h in homes if h.get("details", {}).get(key)]
        put(question, have[0]["details"][key] if have else None, have[:1])
    jobs = by_kind.get("employer", [])
    put("employed", True, jobs)
    put("employers_periods", _labels(jobs), jobs)
    banks = by_kind.get("bank_account", [])
    put("accounts", True, banks)
    put("account_details", _labels(banks), banks)
    put("health_premiums", True, by_kind.get("insurance", []))
    pensions = by_kind.get("pension", [])
    put("pension_accounts", True, pensions)
    p3a = [p for p in pensions if str(p.get("details", {}).get("pillar", "")).lower() == "3a"]
    put("pillar_3a", True, p3a)
    homes_owned = by_kind.get("property", [])
    put("owned_property", True, homes_owned)
    put("property_location", _labels(homes_owned), homes_owned)
    put("vehicles", True, by_kind.get("vehicle", []))
    bank = load_questions()
    for question in bank:                    # the bank's own reusable / category markers
        if question["id"] not in out:
            _mark_driven(question, by_kind, put)
    known = {s["id"] for s in bank}
    for item in items:                       # standing facts named after a question
        for key, value in item.get("details", {}).items():
            if key in known and value is not None:
                out[key] = {"value": value, "sources": [item["item_id"]]}
    return out


FRESH_SECTIONS = {"last_year"}


def asked_fresh(question: dict[str, Any]) -> bool:
    """True for questions that are about this year only and are never pre-filled.

    These are the "Last year" questions of the intake (do you have the prior
    return, what changed since last year, ...). Their answer cannot be carried
    over by definition, so they are asked fresh and reported separately
    (``asked_fresh``) instead of counting against the reusable ratio.
    """
    return question.get("section") in FRESH_SECTIONS


def prefill_report(proposals: dict[str, dict[str, Any]], questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """How many of the applicable intake questions have a proposed answer.

    A question is applicable unless its ``skip_if`` is already true given the
    proposed answers (an unresolved condition keeps it applicable) or it is
    about this year only (see ``asked_fresh``): those are listed under
    ``asked_fresh`` and left out of ``applicable`` and the ratio.
    """
    questions = questions if questions is not None else load_questions()
    answers = {q: {"status": "answered", "value": p["value"]} for q, p in proposals.items()
               if p["value"] is not None}
    applicable, prefilled, missing, fresh = [], [], [], []
    for question in questions:
        if asked_fresh(question):
            fresh.append(question["id"])
            continue
        skip = question.get("skip_if")
        if skip is not None and evaluate(skip, answers) is True:
            continue
        applicable.append(question["id"])
        (prefilled if question["id"] in answers else missing).append(question["id"])
    ratio = len(prefilled) / len(applicable) if applicable else 0.0
    return {"applicable": len(applicable), "prefilled": len(prefilled), "ratio": round(ratio, 3),
            "still_to_ask": missing, "asked_fresh": fresh, "unknown_mapped_ids": sorted(set(proposals) - {q["id"] for q in questions})}


# ---- build the list -------------------------------------------------------
def current_value_text(item: dict[str, Any]) -> str:
    """A short, readable description of what is on file."""
    parts = [item["label"]]
    parts += [f"{k}: {v}" for k, v in sorted(item.get("details", {}).items()) if v not in (None, "")]
    if item.get("identifier_name"):
        value = item.get("identifier_value")
        parts.append(f"{item['identifier_name']}: " + (value if value else "(kept on this computer)"))
    return "; ".join(parts)


def _offered_items(vault: VaultStorage, year: int) -> list[dict[str, Any]]:
    earlier = [r for r in vault.query("master_data") if r["valid_from_year"] <= year - 1]
    if not earlier:
        raise StorageError(f"the vault has nothing from {year - 1} to confirm")
    return vault.master_data_for_year(year)


def build_confirmation(vault: VaultStorage, year: int) -> dict[str, Any]:
    """The "Confirm for N" list: every reusable item still on file, nothing ticked."""
    items = [i for i in _offered_items(vault, year) if i["last_confirmed_year"] != year]
    items.sort(key=lambda i: (KIND_ORDER.index(i["kind"]), i["item_id"]))
    rows = [{"record_id": i["id"], "item_id": i["item_id"], "kind": i["kind"], "label": i["label"],
             "current": current_value_text(i), "still_correct": False, "changed": None, "ended": False}
            for i in items]
    return {"year": year, "rows": rows}


def prefill_ratio(vault: VaultStorage, year: int, questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Before anything is confirmed: how much of the intake the list can pre-fill for year N."""
    return prefill_report(proposed_answers(_offered_items(vault, year)), questions)


def start_year(vault: VaultStorage, year: int) -> dict[str, Any]:
    """Build and save the list for year N once (calling again returns the saved list)."""
    saved = vault.load_confirmation_sheet(year)
    if saved is not None:
        return saved
    sheet = build_confirmation(vault, year)
    vault.save_confirmation_sheet(sheet)
    if hasattr(vault, "add_year_views"):
        vault.add_year_views(year)
    return sheet


# ---- read it back -----------------------------------------------------------
def _as_changes(changed: Any) -> dict[str, Any]:
    if isinstance(changed, dict):
        return changed
    text = str(changed).strip()
    return {"label": text}


def apply_confirmation(vault: VaultStorage, sheet: dict[str, Any],
                       questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Turn the filled-in list into year N facts. Safe to run twice."""
    year = sheet["year"]
    confirmed, changed, ended, pending = [], [], [], []
    for row in sheet["rows"]:
        item_id = row["item_id"]
        latest = vault.master_versions(item_id)[-1]
        if latest["ended_year"] is not None:
            ended.append(item_id)                      # already ended earlier; nothing more to do
        elif row.get("ended"):
            vault.end_item(item_id, year)
            ended.append(item_id)
        elif row.get("changed") not in (None, "", {}):
            changes = _as_changes(row["changed"])
            if not all(latest.get(k) == v for k, v in changes.items()):
                vault.new_master_version(item_id, changes, year)
            changed.append(item_id)
        elif row.get("still_correct"):
            vault.confirm_item(item_id, year)
            confirmed.append(item_id)
        else:
            pending.append(item_id)
    offered = [vault.master_versions(r["item_id"]) for r in sheet["rows"]]
    all_items = [v[-1] for v in offered]
    # Answers: each question comes from the items it depends on, and is written
    # only when none of them is still waiting for the taxpayer.
    before = proposed_answers([_before(vault, r["item_id"], year) for r in sheet["rows"]])
    effective = [i for i in all_items if i["item_id"] in confirmed + changed]
    after = proposed_answers(effective)
    written, ask_again = [], []
    for question, info in sorted(before.items()):
        if set(info["sources"]) & set(pending):
            ask_again.append(question)
            continue
        if question not in after:
            ask_again.append(question)
            continue
        answer_id = f"{year}:{question}"
        if vault.get("answers", answer_id) is not None:
            continue
        origin = "changed" if set(info["sources"]) & set(changed + ended) else "carried and confirmed"
        vault.upsert("answers", {"id": answer_id, "tax_year": year, "question_id": question,
                                 "value": after[question]["value"], "state": "answered", "origin": origin,
                                 "master_item_id": after[question]["sources"][0]})
        written.append(question)
    return {"year": year, "confirmed": sorted(confirmed), "changed": sorted(changed), "ended": sorted(ended),
            "ask_again_items": sorted(pending), "answers_written": sorted(written),
            "questions_to_ask_again": sorted(ask_again),
            "prefill": prefill_report(after, questions)}


def _before(vault: VaultStorage, item_id: str, year: int) -> dict[str, Any]:
    """The version that was on file when the list was built (the one valid before year N)."""
    versions = vault.master_versions(item_id)
    earlier = [v for v in versions if v["valid_from_year"] < year]
    return (earlier or versions)[-1]


def apply_saved_confirmation(vault: VaultStorage, year: int,
                             questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Read the list the taxpayer filled in from the vault and apply it."""
    sheet = vault.load_confirmation_sheet(year)
    if sheet is None:
        raise StorageError(f"no 'Confirm for {year}' list has been started")
    return apply_confirmation(vault, sheet, questions)
