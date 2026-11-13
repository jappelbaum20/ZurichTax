"""Build the taxpayer's document checklist from the intake answers.

The checklist lists the documents the answers call for, grouped by person and
topic, with a plain status for each. Documents that usually come back every
year are pre-listed from the previous year when the storage has one. A
document that a "not sure" answer might call for is listed as "to check".
Issuers and arrival times in the catalogue are practical guidance, not rules.
Standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from tools.intake_logic import evaluate

ROOT = Path(__file__).resolve().parents[1]
STATUS_LABELS = {"received": "Received", "not applicable": "Not needed", "pending": "Still missing",
                 "to check": "To check"}
HOUSEHOLD = "Household"
YOU = "You"
PARTNER = "Your spouse or partner"


def load_catalog_file(root: Path = ROOT) -> dict[str, Any]:
    return json.loads((root / "modules" / "02-documents" / "document-catalog.json").read_text(encoding="utf-8"))


def _value(answers: Mapping[str, Any], question_id: str) -> Any:
    record = answers.get(question_id)
    return record.get("value") if record and record.get("status") == "answered" else None


def default_people(answers: Mapping[str, Any]) -> list[str]:
    """The adults the checklist is built for: you, plus a spouse or partner when the answers show one."""
    people = [YOU]
    spouse = _value(answers, "wt_spouse_status")
    if (_value(answers, "civil_status_dec31") in ("married", "registered_partnership")
            or spouse not in (None, "no_spouse")):
        people.append(PARTNER)
    return people


def _wanted(questions: Iterable[Mapping[str, Any]], answers: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Document id -> {'state': 'needed' or 'to check', 'questions': [ids]}."""
    wanted: dict[str, dict[str, Any]] = {}
    for question in questions:
        unsure = answers.get(question["id"], {}).get("status") == "pending"
        for trigger in question.get("triggers", []):
            if not trigger["target"].startswith("document:"):
                continue
            outcome = evaluate(trigger["when"], answers)
            state = "needed" if outcome is True else ("to check" if outcome is None and unsure else None)
            if state is None:
                continue
            entry = wanted.setdefault(trigger["target"][9:], {"state": state, "questions": []})
            if state == "needed":
                entry["state"] = "needed"
            if question["id"] not in entry["questions"]:
                entry["questions"].append(question["id"])
    return wanted


def build_checklist(questions: list[Mapping[str, Any]], catalog: Mapping[str, Any] | list[Mapping[str, Any]],
                    answers: Mapping[str, Any], documents: Mapping[str, Any] | None = None, *,
                    previous: Iterable[Mapping[str, Any]] = (), people: list[str] | None = None,
                    tax_year: int | None = None) -> dict[str, Any]:
    """Return the checklist as plain data plus a readable ``text``.

    ``documents`` are the saved statuses (as kept by the session); ``previous`` are the
    document rows of the previous year from the storage, used to pre-list recurring documents.
    """
    entries = catalog["documents"] if isinstance(catalog, Mapping) else list(catalog)
    topics = list(catalog.get("topics", [])) if isinstance(catalog, Mapping) else []
    by_id = {entry["id"]: entry for entry in entries}
    people = people or default_people(answers)
    saved = list((documents or {}).values())
    last_year = {row["document_id"] for row in previous
                 if row.get("status") == "received" and by_id.get(row["document_id"], {}).get("recurring")}
    wanted = _wanted(questions, answers)

    rows: list[dict[str, Any]] = []
    for entry in entries:
        doc_id = entry["id"]
        want = wanted.get(doc_id)
        if want is None and doc_id not in last_year:
            continue
        holders = people if entry["scope"] == "person" else [None]
        for holder in holders:
            records = [r for r in saved if r["document_id"] == doc_id and r.get("person") == holder]
            if not records and holder in (None, people[0]):
                records = [r for r in saved if r["document_id"] == doc_id and not r.get("person")]
            record = records[0] if records else None
            if record is not None:
                status = record["status"]
            else:
                status = "to check" if want and want["state"] == "to check" else "pending"
            if want is None:
                why_listed = "You had this last year."
            elif want["state"] == "to check":
                why_listed = "You were not sure about a question, so please check whether you need it."
            else:
                why_listed = "Your answers call for it."
            rows.append({
                "document_id": doc_id, "name_en": entry["name_en"], "name_de": entry["name_de"],
                "person": holder, "group": holder or HOUSEHOLD, "topic": entry["topic"],
                "requirement": entry["requirement"], "status": status, "status_label": STATUS_LABELS[status],
                "owner": (record or {}).get("owner") or "you", "reason": (record or {}).get("reason"),
                "issuer": entry["issuer"], "how_to_get": entry["how_to_get"],
                "usually_arrives": entry["usually_arrives"], "why_needed": entry["why_needed"],
                "if_missing": entry["if_missing"], "why_listed": why_listed,
                "from_last_year": doc_id in last_year, "questions": list(want["questions"]) if want else []})

    group_order = [*people, HOUSEHOLD]
    topic_order = {name: i for i, name in enumerate(topics)}
    catalog_order = {entry["id"]: i for i, entry in enumerate(entries)}
    rows.sort(key=lambda r: (group_order.index(r["group"]) if r["group"] in group_order else len(group_order),
                             topic_order.get(r["topic"], len(topic_order)), catalog_order[r["document_id"]]))
    groups: list[dict[str, Any]] = []
    for row in rows:
        if not groups or groups[-1]["group"] != row["group"]:
            groups.append({"group": row["group"], "topics": []})
        topic_list = groups[-1]["topics"]
        if not topic_list or topic_list[-1]["topic"] != row["topic"]:
            topic_list.append({"topic": row["topic"], "items": []})
        topic_list[-1]["items"].append(row)

    counts = {"total": len(rows),
              "received": sum(r["status"] == "received" for r in rows),
              "not needed": sum(r["status"] == "not applicable" for r in rows),
              "missing": sum(r["status"] == "pending" for r in rows),
              "to check": sum(r["status"] == "to check" for r in rows)}
    result = {"tax_year": tax_year, "people": people, "groups": groups, "items": rows, "counts": counts}
    result["text"] = checklist_text(result)
    return result


def checklist_text(checklist: Mapping[str, Any]) -> str:
    year = f" for {checklist['tax_year']}" if checklist.get("tax_year") else ""
    counts = checklist["counts"]
    lines = [f"Your document checklist{year}",
             f"{counts['received'] + counts['not needed']} of {counts['total']} done."]
    for group in checklist["groups"]:
        lines += ["", group["group"]]
        for topic in group["topics"]:
            lines.append(f"  {topic['topic']}")
            for item in topic["items"]:
                extra = " (from last year)" if item["from_last_year"] else ""
                need = "required" if item["requirement"] == "required" else "optional"
                lines.append(f"    [{item['status_label']}] {item['name_en']} ({item['name_de']}), {need}{extra}")
    return "\n".join(lines)
