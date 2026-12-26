"""Year-over-year confirmation: "Confirm for N".

Works on any ``VaultStorage`` backend. When a new tax year N starts and the
vault holds year N-1, ``build_confirmation`` makes one list of lines, each of
which the taxpayer confirms on its own:

* an **item line** for every master data item still on file (a person, an
  account, an employer ...): "Still correct", "Changed" (new value) or "Ended";
* an **answer line** for every intake question that can be carried over, with
  the plain question wording and last year's answer: "Still correct" or
  "Changed".

Nothing is carried silently and one tick never confirms more than its own
line. Which questions can be carried is decided by the question bank
(``master_data.reusable``):

* *stable facts* (marital status, nationality, employer, municipality,
  accounts, insurer ...) are offered as "same as last year?";
* *derived yes/no* questions (do you have a pillar 3a account? do you own
  property?) are offered the same way when an item on file backs them;
* everything else (married during the year, moved, bought a home, inherited,
  paid for training ...) is about the year itself and is always asked fresh.

``apply_confirmation`` turns the filled-in list into year N facts:

* ticked item    -> confirmed for N; changed -> a new version starts in N and the
                    old one stays; ended -> marked ended, never deleted;
* ticked answer  -> an answer for N with origin "carried and confirmed";
                    a changed answer -> origin "changed";
* nothing ticked -> the line stays open and the question is asked again.

If a master data row was edited directly in Notion (so it no longer matches
the version the skill wrote) it is surfaced as such and handled as a change.

A sheet is plain data: ``{"year": N, "rows": [{"row_type", "item_id",
"question_id", "record_id", "label", "current", "machine_value",
"still_correct", "changed", "ended"}]}``. ``changed`` is the new value as text,
or for an item a dict of changes such as ``{"details": {"city": "Winterthur"}}``.
Backends keep the sheet in the ``confirmations`` collection (in Notion: the
"Confirm for N" view of "Yearly confirmations").
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    from .intake_logic import evaluate
    from .storage import StorageError, VaultStorage
    from .storage.consent import looks_masked
    from .storage.notion_backend import humanise, readable
except ImportError:  # run from the tools directory
    from intake_logic import evaluate
    from storage import StorageError, VaultStorage
    from storage.consent import looks_masked
    from storage.notion_backend import humanise, readable

QUESTIONS_PATH = Path(__file__).resolve().parents[1] / "modules" / "01-intake" / "questions.json"
KIND_ORDER = ["person", "child", "address", "employer", "bank_account", "insurance", "pension", "property", "vehicle"]
CHOICE_TEXT = {"store": "stored", "masked": "hidden, last four only", "local_only": "kept on this computer"}
EDIT_NOTE = ("Please change things in the 'Changed value' column of this list. "
             "Do not edit the other tables directly: an edit there is noticed and treated as a change.")


def load_questions(path: str | Path = QUESTIONS_PATH) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["questions"]


def marker(question: dict[str, Any]) -> dict[str, Any]:
    return question.get("master_data") or {}


def is_reusable(question: dict[str, Any]) -> bool:
    mark = marker(question)
    return bool(mark.get("reusable") and mark.get("category"))


# ---- which answers can be carried ---------------------------------------------
def _labels(items: list[dict[str, Any]]) -> list[str]:
    return [i["label"] for i in items]


def _is_3a(item: dict[str, Any]) -> bool:
    return str(item.get("details", {}).get("pillar", "")).lower() == "3a"


def _sources_for(question: dict[str, Any], by_kind: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    mark = marker(question)
    sources = list(by_kind.get(mark["category"], []))
    if mark["category"] == "person":
        sources += by_kind.get("child", []) if question["id"] == "household_members" else []
    if mark["category"] == "pension" and question["id"] in ("pillar_3a", "pillar_3a_provider", "pension_fund_name"):
        sources = [i for i in sources if _is_3a(i) == (question["id"] != "pension_fund_name")]
    return sources


def proposed_answers(items: list[dict[str, Any]], last_answers: dict[str, Any] | None = None,
                     questions: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Intake answers that can be carried into the new year, and why.

    ``items`` are the master data versions in force; ``last_answers`` are last
    year's answers ``{question_id: value}``. Only questions the bank marks
    ``reusable`` take part. Returns ``{question_id: {"value", "sources", "group", "basis"}}`` with
    ``group`` "stable" or "derived" (a yes/no that follows from an item on file)
    and ``basis`` "item on file" or "last year's answer".
    """
    questions = questions if questions is not None else load_questions()
    last = {k: v for k, v in (last_answers or {}).items() if not looks_masked(v)}
    by_kind: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        by_kind.setdefault(item["kind"], []).append(item)
    out: dict[str, dict[str, Any]] = {}
    for question in questions:
        if not is_reusable(question):
            continue
        mark, qid = marker(question), question["id"]
        sources = _sources_for(question, by_kind)
        value: Any = None
        basis = "item on file"
        group = "derived" if mark.get("derived") else "stable"
        if mark.get("identifier_name"):
            have = [i for i in sources if i.get("identifier_name") == mark["identifier_name"]]
            sources = have[:1]
            value = f"on file ({CHOICE_TEXT[have[0].get('identifier_choice', 'store')]})" if have else None
        elif mark.get("derived"):
            if sources:
                value = True
            elif last.get(qid) is False:
                value, basis = False, "last year's answer"
        elif question.get("answer_type") in ("list", "account_list"):
            value = _labels(sources) if sources else None
        elif qid in ("municipality_dec31", "resident_canton"):
            key = "municipality" if qid == "municipality_dec31" else "canton"
            have = [h for h in sources if h.get("details", {}).get(key)]
            sources = have[:1]
            value = have[0]["details"][key] if have else None
        elif qid == "residence_address":
            sources = sources[:1]
            value = sources[0]["label"] if sources else None
        elif question.get("answer_type") == "text" and "name" in question.get("input_hint", "").lower():
            sources = sources[:1]
            value = sources[0]["label"] if sources else None
        if value is None and not mark.get("derived") and qid in last and last[qid] is not None and not mark.get("identifier_name"):
            value, basis, sources = last[qid], "last year's answer", []
        if value is None:
            continue
        out[qid] = {"value": value, "sources": [s["item_id"] for s in sources], "group": group, "basis": basis}
    return out


def display_value(question: dict[str, Any], value: Any) -> str:
    """A value as the taxpayer reads it: the answer choice's own wording, Yes/No, comma lists."""
    labels = {c["value"]: c["label"] for c in (question.get("choices") or []) if isinstance(c, dict)}
    if isinstance(value, (str, int)) and value in labels:
        return labels[value]
    if question.get("id") == "wt_gross_income" and isinstance(value, list):
        names = {"swiss_payer": "Employer subject to Swiss withholding", "simple_rate": "Single job without foreign allocation",
                 "taxable_gross_correct": "Taxable gross pay correct", "rate_gross_correct": "Gross pay for the rate correct",
                 "eligible_children": "Qualifying children at home", "other_dependants": "Other people you support",
                 "spouse_worldwide_income": "Spouse has work or replacement income",
                 "eligible_children_elsewhere": "Qualifying children living elsewhere",
                 "spouse_simplified_only": "Spouse paid only under the simplified procedure",
                 "previous_spouse_exempt": "Previously exempt through spouse", "living_separately": "Living separately"}
        value = [{names.get(k, k): "Not sure" if v is None else v for k, v in row.items()}
                 if isinstance(row, dict) else row for row in value]
    return readable(value)


def question_wording(question: dict[str, Any]) -> str:
    return question["text"]


def prefill_report(proposals: dict[str, dict[str, Any]], questions: list[dict[str, Any]] | None = None,
                   last_answers: dict[str, Any] | None = None) -> dict[str, Any]:
    """How many of the applicable intake questions have an answer that can be confirmed.

    A question is applicable unless its ``skip_if`` is already true. For an
    unchanged household that is judged on last year's answers together with the
    proposals (the same household has the same questions that apply); without
    last year's answers an unresolved condition keeps the question applicable.

    Every applicable question lands in exactly one group:
    ``stable_facts`` (carried, confirmable), ``same_as_last_year`` (a yes/no that follows from an
    item on file, confirmable), ``reusable_not_on_file`` (could be carried but nothing is on
    file), ``events`` (one-year events: never carried, asked in the "What happened in N?"
    checklist) and ``asked_fresh`` (follow-ups and amounts about the year itself).
    ``reusable_ratio`` is the share of applicable stable-fact questions (the ones the bank marks
    reusable) that are pre-filled; that is the G6 measure.
    """
    questions = questions if questions is not None else load_questions()
    context = {q: {"status": "answered", "value": v} for q, v in (last_answers or {}).items() if v is not None}
    context.update({q: {"status": "answered", "value": p["value"]} for q, p in proposals.items()
                    if p["value"] is not None})
    groups: dict[str, list[str]] = {"stable_facts": [], "same_as_last_year": [], "reusable_not_on_file": [],
                                    "events": [], "asked_fresh": []}
    applicable = 0
    for question in questions:
        skip = question.get("skip_if")
        if skip is not None and evaluate(skip, context) is True:
            continue
        applicable += 1
        qid = question["id"]
        if qid in proposals:
            groups["same_as_last_year" if proposals[qid]["group"] == "derived" else "stable_facts"].append(qid)
        elif is_reusable(question):
            groups["reusable_not_on_file"].append(qid)
        elif question.get("event"):
            groups["events"].append(qid)
        else:
            groups["asked_fresh"].append(qid)
    prefilled = len(groups["stable_facts"]) + len(groups["same_as_last_year"])
    ratio = prefilled / applicable if applicable else 0.0
    reusable_total = prefilled + len(groups["reusable_not_on_file"])
    reusable_ratio = prefilled / reusable_total if reusable_total else 1.0
    return {"applicable": applicable, "prefilled": prefilled, "ratio": round(ratio, 3), "groups": groups,
            "reusable_applicable": reusable_total, "reusable_ratio": round(reusable_ratio, 3),
            "still_to_ask": groups["reusable_not_on_file"] + groups["events"] + groups["asked_fresh"],
            "asked_fresh": groups["asked_fresh"],
            "unknown_mapped_ids": sorted(set(proposals) - {q["id"] for q in questions})}


# ---- "What happened in N?" --------------------------------------------------
def is_event(question: dict[str, Any]) -> bool:
    return bool(question.get("event")) and not is_reusable(question)


def event_checklist(answers: dict[str, Any] | None = None, year: int | None = None,
                    questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The one-year event questions that apply, grouped by topic, in plain wording.

    ``answers`` are the answers of the year-N run so far (``RunSession.answers``). An event
    question already answered is left out; one whose ``skip_if`` is true (for example the
    commute of someone with no job) is not offered. Nothing here is carried from last year.
    """
    questions = questions if questions is not None else load_questions()
    answers = answers or {}
    topics: dict[str, list[dict[str, str]]] = {}
    for question in questions:
        if not is_event(question):
            continue
        if answers.get(question["id"], {}).get("status") in ("answered", "not applicable"):
            continue
        skip = question.get("skip_if")
        if skip is not None and evaluate(skip, answers) is True:
            continue
        topics.setdefault(question["event"]["topic"], []).append(
            {"question_id": question["id"], "wording": question["event"]["wording"]})
    heading = f"What happened in {year}?" if year else "What happened this year?"
    return {"heading": heading, "groups": [{"topic": t, "items": items} for t, items in topics.items()],
            "question_ids": [i["question_id"] for items in topics.values() for i in items],
            "note": "Tick everything that applies. Anything you leave unticked counts as no."}


def event_checklist_text(checklist: dict[str, Any]) -> str:
    lines = [checklist["heading"], checklist["note"], ""]
    for group in checklist["groups"]:
        lines.append(group["topic"])
        lines += [f"  [ ] {item['wording']}" for item in group["items"]]
        lines.append("")
    return "\n".join(lines).rstrip()


def apply_event_checklist(session: Any, ticked: list[str] | set[str],
                          questions: list[dict[str, Any]] | None = None) -> dict[str, list[str]]:
    """Record the taxpayer's ticks in the year-N run: ticked is yes, everything else offered is no.

    Both are answers with origin "new". A yes switches on the follow-up questions, a no skips
    them, so intake does not ask these one by one again. Returns ``{"yes": [...], "no": [...]}``.
    """
    offered = event_checklist(session.answers, None, questions)["question_ids"]
    unknown = set(ticked) - set(offered)
    if unknown:
        raise StorageError("not on the checklist: " + ", ".join(sorted(unknown)))
    done: dict[str, list[str]] = {"yes": [], "no": []}
    for qid in offered:
        yes = qid in ticked
        session.answer(qid, yes, origin="new")
        done["yes" if yes else "no"].append(qid)
    return done


# ---- build the list -------------------------------------------------------
def current_value_text(item: dict[str, Any]) -> str:
    """A short, readable description of what is on file (no ids, no True/False)."""
    parts = [item["label"]]
    parts += [f"{humanise(k)}: {readable(v)}" for k, v in sorted(item.get("details", {}).items()) if v not in (None, "")]
    if item.get("identifier_name"):
        value = item.get("identifier_value")
        parts.append(f"{item['identifier_name']}: " + (value if value else "kept on this computer"))
    return "; ".join(parts)


def _offered_items(vault: VaultStorage, year: int) -> list[dict[str, Any]]:
    earlier = [r for r in vault.query("master_data") if r["valid_from_year"] <= year - 1]
    if not earlier:
        raise StorageError(f"the vault has nothing from {year - 1} to confirm")
    return vault.master_data_for_year(year)


def last_year_answers(vault: VaultStorage, year: int) -> dict[str, Any]:
    """Last year's answered questions, ``{question_id: value}``."""
    return {a["question_id"]: a.get("value") for a in vault.query("answers", tax_year=year - 1)
            if a["state"] == "answered"}


def build_confirmation(vault: VaultStorage, year: int, questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The "Confirm for N" list: one line per item and one per carried answer, nothing ticked."""
    questions = questions if questions is not None else load_questions()
    offered = _offered_items(vault, year)
    items = [i for i in offered if i["last_confirmed_year"] != year]
    items.sort(key=lambda i: (KIND_ORDER.index(i["kind"]), i["item_id"]))
    rows: list[dict[str, Any]] = [
        {"row_type": "item", "item_id": i["item_id"], "question_id": None, "record_id": i["id"], "label": i["label"],
         "current": current_value_text(i), "machine_value": None, "still_correct": False, "changed": None,
         "ended": False} for i in items]
    by_id = {q["id"]: q for q in questions}
    proposals = proposed_answers(offered, last_year_answers(vault, year), questions)
    for qid, info in proposals.items():
        existing = vault.get("answers", f"{year}:{qid}")
        if existing is not None and existing["state"] == "answered":
            continue
        rows.append({"row_type": "answer", "item_id": info["sources"][0] if info["sources"] else None,
                     "question_id": qid, "record_id": None, "label": question_wording(by_id[qid]),
                     "current": display_value(by_id[qid], info["value"]),
                     "machine_value": info["value"], "still_correct": False, "changed": None, "ended": False})
    rows.sort(key=lambda r: (r["row_type"] != "item",))  # items first, answers after (stable within each)
    return {"year": year, "rows": rows, "note": EDIT_NOTE}


def prefill_ratio(vault: VaultStorage, year: int, questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Before anything is confirmed: how much of the intake the list can pre-fill for year N."""
    last = last_year_answers(vault, year)
    return prefill_report(proposed_answers(_offered_items(vault, year), last, questions), questions, last)


def start_year(vault: VaultStorage, year: int) -> dict[str, Any]:
    """Build and save the list for year N once (calling again returns the saved list)."""
    saved = vault.load_confirmation_sheet(year)
    if saved is not None:
        return {**saved, "note": EDIT_NOTE}
    sheet = build_confirmation(vault, year)
    vault.save_confirmation_sheet(sheet)
    if hasattr(vault, "add_year_views"):
        vault.add_year_views(year)
    return sheet


# ---- read it back -----------------------------------------------------------
def _as_changes(changed: Any) -> dict[str, Any]:
    if isinstance(changed, dict):
        return changed
    return {"label": str(changed).strip()}


def _coerce(question: dict[str, Any], text: Any) -> Any:
    """The taxpayer's changed value for an answer line, as the question's answer type."""
    kind = question["answer_type"]
    if not isinstance(text, str):
        return text
    text = text.strip()
    if kind == "boolean":
        if text.lower() in ("yes", "y", "true", "ja"):
            return True
        if text.lower() in ("no", "n", "false", "nein"):
            return False
        raise StorageError("answer Yes or No")
    if kind == "integer":
        return int(text)
    if kind in ("list", "account_list"):
        return [part.strip() for part in text.split(",") if part.strip()]
    return text


def handle_direct_edits(vault: VaultStorage, year: int) -> list[dict[str, Any]]:
    """Treat a master data row edited directly in Notion as a change.

    The earlier version is put back from the hash-verified copy on this
    computer when there is one; the edited values start a new version in
    ``year``. Without a verified copy the edit is accepted as it stands (so it
    stops being flagged), a new version records it, and it is reported as not
    restorable.
    """
    found = []
    for edit in vault.direct_edits():
        edited = edit["record"]
        original = vault.verified_original(edit) if hasattr(vault, "verified_original") else None
        latest = vault.master_versions(edited["item_id"])[-1]
        if original is not None:
            vault.rewrite("master_data", {**original, "ended_year": edited["ended_year"],
                                          "last_confirmed_year": edited["last_confirmed_year"]})
            base = original
        else:
            vault.rewrite("master_data", edited)
            base = latest if latest["id"] != edited["id"] else {}
        changes = {k: edited[k] for k in ("label", "details") if k in edited and edited.get(k) != base.get(k)}
        if original is None and latest["id"] == edited["id"]:
            changes = {}          # nothing to compare with: the edited row is now the version on file
        new_id = None
        if changes and edited["id"] == latest["id"] and latest["ended_year"] is None:
            new_id = vault.new_master_version(edited["item_id"], changes, year)["id"]
        found.append({"item_id": edited["item_id"], "record_id": edited["id"], "label": edited["label"],
                      "restored": original is not None, "new_version": new_id,
                      "message": (f"This row was edited directly in Notion: {edited['label']}. "
                                  + ("The earlier version was put back and your edit was kept as a change for "
                                     f"{year}. " if original is not None else
                                     "The earlier version could not be put back, so the edited row stands as it is. ")
                                  + "Next time please use the 'Changed value' column.")})
    return found


def apply_confirmation(vault: VaultStorage, sheet: dict[str, Any],
                       questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Turn the filled-in list into year N facts. Safe to run twice."""
    year = sheet["year"]
    questions = questions if questions is not None else load_questions()
    by_id = {q["id"]: q for q in questions}
    edited = handle_direct_edits(vault, year)
    edited_ids = {e["item_id"] for e in edited}
    confirmed, changed, ended, pending = [], [], [], []
    for row in (r for r in sheet["rows"] if r["row_type"] == "item"):
        item_id = row["item_id"]
        latest = vault.master_versions(item_id)[-1]
        if item_id in edited_ids:
            changed.append(item_id)                    # the direct edit already made its new version
        elif latest["ended_year"] is not None:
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
    # Answer lines: each line is confirmed on its own.
    last = last_year_answers(vault, year)
    still_on_file = [i for i in vault.master_data_for_year(year) if i["ended_year"] is None]
    after = proposed_answers(still_on_file, last, questions)
    written, ask_again, written_info = [], [], {}
    for row in (r for r in sheet["rows"] if r["row_type"] == "answer"):
        qid = row["question_id"]
        answer_id = f"{year}:{qid}"
        existing = vault.get("answers", answer_id)
        if existing is not None and existing["state"] == "answered":
            continue
        if row.get("changed") not in (None, "", {}):
            try:
                value = _coerce(by_id[qid], row["changed"])
            except (ValueError, StorageError):
                ask_again.append(qid)
                continue
            origin = "changed"
        elif row.get("still_correct") and qid in after:
            value = after[qid]["value"]
            origin = "carried and confirmed" if value == row.get("machine_value") else "changed"
        else:
            ask_again.append(qid)
            continue
        sources = after.get(qid, {}).get("sources") or ([row["item_id"]] if row.get("item_id") else [])
        vault.upsert("answers", {"id": answer_id, "tax_year": year, "question_id": qid, "value": value,
                                 "state": "answered", "origin": origin,
                                 "master_item_id": sources[0] if sources else None})
        written.append(qid)
        written_info[qid] = {"value": value, "group": after.get(qid, {}).get("group", "stable")}
    carried = {a["question_id"]: {"value": a.get("value"), "group": (after.get(a["question_id"]) or {}).get("group", "stable")}
               for a in vault.query("answers", tax_year=year) if a["state"] == "answered"
               and a["origin"] in ("carried and confirmed", "changed")}
    return {"year": year, "confirmed": sorted(confirmed), "changed": sorted(changed), "ended": sorted(ended),
            "ask_again_items": sorted(pending), "answers_written": sorted(written),
            "questions_to_ask_again": sorted(ask_again), "edited_directly": edited,
            "prefill": prefill_report(carried, questions, last)}


def apply_saved_confirmation(vault: VaultStorage, year: int,
                             questions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Read the list the taxpayer filled in from the vault and apply it."""
    sheet = vault.load_confirmation_sheet(year)
    if sheet is None:
        raise StorageError(f"no 'Confirm for {year}' list has been started")
    return apply_confirmation(vault, sheet, questions)
