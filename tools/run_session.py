"""Saved run state and the "where you left off" card.

A ``RunSession`` wraps a ``PipelineRun`` together with the intake answers and
document statuses and saves everything after every change: each answer, each
document status change, and each start, review, approval, reopen and other
step in the pipeline. The saved file carries a checksum and the previous good
copy is kept, so a damaged or half-written file never loses the last good
state. The tax years row of the vault (if a vault is given) mirrors status,
current step and next action. Standard library only.

Writes to the vault never get lost. Each one is first put in a queue that is saved
with the state, then sent; if the vault (Notion) cannot be reached, the change stays
queued, is tried again at the next save and when the session is resumed, and the
"where you left off" card says how many changes are not yet in Notion.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from tools import choice_lists
from tools.document_checklist import build_checklist, load_catalog_file
from tools.intake_logic import evaluate
from tools.pipeline_state import PipelineError, PipelineRun
from tools.question_ids import migrate_answers
from tools.storage.atomic import write_atomic
from tools.storage.consent import ConsentRequired, PLACEHOLDER, looks_masked
from tools.storage.notion_backend import ConnectorError, SensitiveValueError
from tools.triage import check_answers, load_triage, seed_answers, triage as sort_case

ROOT = Path(__file__).resolve().parents[1]
STATE_NAME = "run-state.json"
PREV_NAME = "run-state.prev.json"
FORMAT = "zurich-tax-run-state"

MOVE_DATE_REPLIES = {"wt_departure_date": "I'm staying", "wt_arrival_date": "I didn't arrive this year"}

DOC_STATUSES = ("received", "not applicable", "pending")

STEP_NAMES = {
    "intake": "Your details and answers",
    "documents": "Collecting your documents",
    "extraction": "Reading the figures from your documents",
    "valuation": "Working out values",
    "deductions": "Finding your deductions",
    "optimization": "Comparing your options",
    "schedule": "Planning the filing dates",
    "filing": "Preparing your tax return",
    "reconciliation": "Checking that everything adds up",
    "archive": "Saving your records",
}


class SessionError(ValueError):
    """The saved state is missing or damaged, or an action is not allowed."""


def load_bank(root: Path = ROOT) -> list[dict[str, Any]]:
    path = root / "modules" / "01-intake" / "questions.json"
    return json.loads(path.read_text(encoding="utf-8"))["questions"]


def load_stages(root: Path = ROOT) -> list[dict[str, Any]]:
    path = root / "modules" / "01-intake" / "guidance" / "stages.json"
    return json.loads(path.read_text(encoding="utf-8"))["stages"]


def stage_of(module_id: str, stages: list[dict[str, Any]]) -> dict[str, Any]:
    for stage in stages:
        if module_id in stage["modules"]:
            return stage
    raise SessionError(f"step {module_id} is not part of any stage")


def load_catalog(root: Path = ROOT) -> list[dict[str, Any]]:
    path = root / "modules" / "02-documents" / "document-catalog.json"
    return json.loads(path.read_text(encoding="utf-8"))["documents"]


def default_state_dir(repo_root: Path, tax_year: int) -> Path:
    return Path(repo_root) / "profile" / "state" / str(tax_year)


def _digest(payload: Mapping[str, Any]) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _read_valid(path: Path) -> dict[str, Any] | None:
    """Return the payload if the file exists and its checksum matches, else None."""
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        if (envelope["format"] == FORMAT and envelope["version"] == 1
                and envelope["sha256"] == _digest(envelope["payload"])):
            return envelope["payload"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


class RunSession:
    def __init__(self, pipeline: Mapping[str, Any], run: PipelineRun, state_dir: str | Path, *,
                 questions: list[dict[str, Any]] | None = None,
                 catalog: list[dict[str, Any]] | None = None,
                 storage: Any = None, answers: dict[str, Any] | None = None,
                 documents: dict[str, Any] | None = None, pack_status: str = "",
                 triage: dict[str, Any] | None = None, pending_writes: list[dict[str, Any]] | None = None,
                 mirrored: dict[str, Any] | None = None, rules_root: Any = None):
        self.pipeline = pipeline
        self.run = run
        self.state_dir = Path(state_dir)
        self.rules_root = rules_root
        # a question with a closed list (the municipality of the tax year) gets its choices from the year pack
        self.questions = choice_lists.resolve_choices(questions if questions is not None else load_bank(), run.tax_year, rules_root)
        self.catalog = catalog if catalog is not None else load_catalog()
        self.storage = storage
        self.answers: dict[str, dict[str, Any]] = answers or {}
        # Older sessions asked for months lived AND worked. Preserve an ambiguous answer for the follow-up.
        months = self.answers.get("wt_months_in_ch", {})
        if months.get("status") == "answered" and months.get("value") != 12 and not months.get("residence_only"):
            months.update(status="pending", previous_months=months.pop("value"))
        self.documents: dict[str, dict[str, Any]] = documents or {}
        self.pack_status = pack_status
        self.triage = triage
        self.pending_writes: list[dict[str, Any]] = pending_writes or []   # changes not yet in the vault
        self.refused_writes: list[dict[str, Any]] = []                       # changes the vault refused for good
        self._kept_row: dict[str, Any] | None = None                         # last tax years row read from the vault
        self._mirrored = mirrored                                            # last tax years row queued
        self.stages = load_stages()
        self.recovered_from_previous = False
        self._last_digest: str | None = None

    # ---- create / resume --------------------------------------------------
    @classmethod
    def start(cls, pipeline: Mapping[str, Any], state_dir: str | Path, *, tax_year: int,
              run_kind: str, taxpayer_id: str, **kwargs: Any) -> "RunSession":
        run = PipelineRun(pipeline, tax_year=tax_year, run_kind=run_kind, taxpayer_id=taxpayer_id)
        session = cls(pipeline, run, state_dir, **kwargs)
        session.save()
        if session.storage is not None:
            session.load_confirmed_answers()
        return session

    @classmethod
    def resume(cls, pipeline: Mapping[str, Any], state_dir: str | Path, **kwargs: Any) -> "RunSession":
        """Reload the last good state. If the newest file is damaged, use the previous copy."""
        folder = Path(state_dir)
        current, previous = folder / STATE_NAME, folder / PREV_NAME
        payload = _read_valid(current)
        recovered = False
        if payload is None:
            payload = _read_valid(previous)
            recovered = payload is not None
        if payload is None:
            if not current.exists() and not previous.exists():
                raise SessionError("no saved state found")
            raise SessionError("the saved state is damaged and no earlier good copy exists")
        try:
            run = PipelineRun.from_state(pipeline, payload["run"])
            session = cls(pipeline, run, folder, answers=migrate_answers(payload["answers"]),
                          documents=payload["documents"], pack_status=payload.get("pack_status", ""),
                          triage=payload.get("triage"), pending_writes=payload.get("pending_writes", []),
                          mirrored=payload.get("mirrored"), **kwargs)
        except (KeyError, TypeError, PipelineError) as exc:
            raise SessionError(f"saved state cannot be restored: {exc}") from exc
        session.recovered_from_previous = recovered
        session._last_digest = None if recovered else _digest(payload)
        session.flush_pending()
        return session

    # ---- saving -------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        """The complete saved state as plain data (used for saving and for tests)."""
        return copy.deepcopy({"run": self.run.to_state(), "answers": self.answers,
                              "documents": self.documents, "pack_status": self.pack_status,
                              "triage": self.triage, "pending_writes": self.pending_writes,
                              "mirrored": self._mirrored})

    def save(self) -> None:
        """Save the state, queue the tax years row if it changed, and send what is queued."""
        self._persist()
        self._mirror()
        self.flush_pending()

    def _persist(self) -> None:
        try:  # notice changed or missing files first, so the saved state includes the reopen
            self.run.status(self.pipeline["modules"][0]["id"])
        except PipelineError:
            pass
        payload = self.snapshot()
        digest = _digest(payload)
        if digest != self._last_digest:
            current = self.state_dir / STATE_NAME
            if _read_valid(current) is not None:  # never replace the good copy with a damaged one
                write_atomic(self.state_dir / PREV_NAME, current.read_text(encoding="utf-8"))
            envelope = {"format": FORMAT, "version": 1, "sha256": digest, "payload": payload}
            write_atomic(current, json.dumps(envelope, indent=1, sort_keys=True))
            self._last_digest = digest

    def _mirror(self) -> None:
        """Queue the tax years row, but only when it differs from the one queued last."""
        if self.storage is None:
            return
        card = resume_card(self)
        year = self.run.tax_year
        try:
            kept = self.storage.get("tax_years", str(year)) or {}
        except (ConnectorError, OSError):
            if self._kept_row is None:
                return                      # vault out of reach and nothing known yet: try at the next save
            kept = self._kept_row
        row = {"id": str(year), "tax_year": year, "status": card["status"],
               "current_step": card["step"], "total_steps": card["total_steps"],
               "current_step_name": card["step_name"], "next_action": card["next_action"],
               "pack_status": self.pack_status, "key_results": kept.get("key_results", "")}
        for name in ("filed_on", "assessment_on", "final_bill_on", "lessons", "reminders"):
            if kept.get(name):
                row[name] = kept[name]            # written by the archive step; never lost by a later save
        self._kept_row = {name: kept[name] for name in kept}
        if row != self._mirrored:
            self._mirrored = row
            self._queue("tax_years", row)
            self._persist()

    # ---- the queue of changes for the vault --------------------------------
    def _queue(self, collection: str, record: dict[str, Any]) -> None:
        """Put a change in the queue (a newer change to the same row replaces the older one)."""
        key = (collection, record["id"])
        self.pending_writes = [w for w in self.pending_writes if (w["collection"], w["record"]["id"]) != key]
        self.pending_writes.append({"collection": collection, "record": copy.deepcopy(record)})

    def flush_pending(self) -> int:
        """Send queued changes in order; stop at the first one the vault cannot take yet.

        Returns how many are still waiting. A change the vault refuses for good (for
        example text that looks like an AHV number when the taxpayer chose not to store
        it) is dropped from the queue and listed in ``refused_writes``.
        """
        if self.storage is None or not self.pending_writes:
            return len(self.pending_writes)
        before = len(self.pending_writes)
        while self.pending_writes:
            write = self.pending_writes[0]
            try:
                self._send(write["collection"], write["record"])
            except (ConnectorError, ConsentRequired, OSError):
                break                        # try again at the next save or when the session resumes
            except Exception as exc:         # refused for good: keep going with the rest
                self.refused_writes.append({"collection": write["collection"], "id": write["record"]["id"],
                                            "reason": str(exc)})
            self.pending_writes.pop(0)
        if len(self.pending_writes) != before:
            self._persist()
        return len(self.pending_writes)

    def _send(self, collection: str, record: dict[str, Any]) -> None:
        try:
            self.storage.upsert(collection, record)
        except SensitiveValueError:
            if collection != "answers" or self.storage.policy is None:
                raise
            # free text that looks like an AHV number or IBAN: keep it on this computer only
            value = record.get("value")
            self.storage.policy.keep(f"answer:{record['id']}", value if isinstance(value, str) else json.dumps(value))
            self.storage.upsert(collection, {**record, "value": PLACEHOLDER})

    # ---- pipeline actions (each one saves, even when it is refused) ---------
    def _act(self, name: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return getattr(self.run, name)(*args, **kwargs)
        finally:
            self.save()

    def begin(self, module_id: str, *, worker_id: str) -> None:
        self._act("begin", module_id, worker_id=worker_id)

    def submit_for_review(self, module_id: str, *, artifacts: Mapping[str, str | Path]) -> str:
        return self._act("submit_for_review", module_id, artifacts=artifacts)

    def review(self, module_id: str, **kwargs: Any) -> bool:
        return self._act("review", module_id, **kwargs)

    def resume_module(self, module_id: str, *, worker_id: str) -> None:
        self._act("resume", module_id, worker_id=worker_id)

    def resolve_escalation(self, module_id: str, **kwargs: Any) -> None:
        self._act("resolve_escalation", module_id, **kwargs)

    def approve(self, module_id: str, approval: Mapping[str, Any]) -> None:
        self._act("approve", module_id, approval)

    def close(self, module_id: str) -> None:
        self._act("close", module_id)

    def reopen(self, module_id: str) -> None:
        self._act("reopen", module_id)

    def status(self, module_id: str) -> dict[str, Any]:
        try:
            return self.run.status(module_id)
        finally:
            self.save()

    def approval_for(self, module_id: str) -> dict[str, Any]:
        """The exact approval record the taxpayer must give for a passed gated module."""
        record = self.status(module_id)
        return {"actor_id": self.run.taxpayer_id, "actor_role": "taxpayer", "explicit": True,
                "run_id": self.run.run_id, "run_kind": self.run.run_kind, "module_id": module_id,
                "tax_year": self.run.tax_year, "artifact_hash": record["artifact_hash"]}

    # ---- answers ------------------------------------------------------------
    def _question(self, question_id: str) -> dict[str, Any]:
        for question in self.questions:
            if question["id"] == question_id:
                return question
        raise SessionError("unknown question")

    def answer(self, question_id: str, value: Any = None, *, status: str = "answered",
               origin: str = "new", change: bool = False, source_item: str | None = None,
               sync_vault: bool = True) -> None:
        """Record an answer and save at once. An answered question is only changed on request."""
        question = self._question(question_id)
        if status == "answered" and question_id in MOVE_DATE_REPLIES and isinstance(value, str):
            reply = value.strip().replace("’", "'").casefold()
            if reply == MOVE_DATE_REPLIES[question_id].casefold():
                status = "not applicable"
            elif reply in ("i don't know yet", "not sure"):
                status = "pending"
        if status not in ("answered", "pending", "not applicable"):
            raise SessionError("invalid answer status")
        if origin not in ("new", "carried and confirmed", "changed"):
            raise SessionError("invalid answer origin")
        old = self.answers.get(question_id)
        if old is not None and old["status"] == "answered" and not change:
            raise SessionError("this question is already answered")
        if status == "answered":
            kind = question["answer_type"]
            if kind == "single_choice" and value not in question.get("options", []):
                listed = choice_lists.match_choice(question, value)       # another spelling of a listed value
                if listed is not None:
                    value = listed
            ok = {"boolean": isinstance(value, bool), "text": isinstance(value, str),
                  "integer": isinstance(value, int) and not isinstance(value, bool),
                  "single_choice": value in question.get("options", [])}.get(kind, value is not None)
            if not ok:
                if kind == "single_choice":
                    raise SessionError("Please pick one of the answers offered for this question.")
                raise SessionError(f"answer does not fit the question type {kind}")
        # A corrected household answer supersedes an earlier follow-up on the pay row.
        duplicate = {"children": "eligible_children", "wt_children_count": "eligible_children",
                     "wt_spouse_status": "spouse_worldwide_income"}.get(question_id)
        if duplicate and status == "answered" and old and old.get("value") != value:
            pay = self.answers.get("wt_gross_income", {}).get("value")
            stale = [duplicate, "eligible_children_elsewhere"]
            if question_id == "wt_spouse_status":
                stale.append("spouse_simplified_only")
            if isinstance(pay, list) and pay and isinstance(pay[0], dict) and any(k in pay[0] for k in stale):
                revised = copy.deepcopy(pay)
                for key in stale:
                    revised[0].pop(key, None)
                self.answer("wt_gross_income", revised, change=True, origin="changed", sync_vault=sync_vault)
        self.answers[question_id] = {"status": status, "origin": origin,
                                     **({"value": copy.deepcopy(value)} if status == "answered" else {})}
        if question_id == "wt_months_in_ch":
            record = self.answers[question_id]
            if old and "previous_months" in old:
                record["previous_months"] = old["previous_months"]
            if status == "answered":
                record["residence_only"] = True
        if self.storage is not None and sync_vault:
            row = {"id": f"{self.run.tax_year}:{question_id}", "tax_year": self.run.tax_year,
                   "question_id": question_id, "state": status, "origin": origin}
            if source_item:
                row["master_item_id"] = source_item
            if status == "answered":
                row["value"] = value
            self._queue("answers", row)
        self._drop_stale()
        self.save()

    def effective_answers(self) -> dict[str, dict[str, Any]]:
        """The answers that count now: an answer to a question that is skipped at the moment is left out."""
        by_id = {q["id"]: q for q in self.questions}
        return {qid: rec for qid, rec in self.answers.items() if qid not in by_id or not self._skipped(by_id[qid])}

    def _drop_stale(self) -> list[str]:
        """Remove carried answers whose question is now skipped (for example tax-at-source details once
        "tax at source" is unticked). The vault row becomes "not applicable" so nothing stale stays on file."""
        dropped: list[str] = []
        by_id = {q["id"]: q for q in self.questions}
        changed = True
        while changed:
            changed = False
            for qid, rec in list(self.answers.items()):
                question = by_id.get(qid)
                if (question is not None and (qid == "wt_children_count" or
                        (rec["status"] == "answered" and rec.get("origin") in ("carried and confirmed", "changed")))
                        and self._skipped(question)):
                    del self.answers[qid]
                    dropped.append(qid)
                    changed = True
                    if self.storage is not None:
                        self._queue("answers", {"id": f"{self.run.tax_year}:{qid}", "tax_year": self.run.tax_year,
                                                "question_id": qid, "state": "not applicable", "origin": rec["origin"]})
        return dropped

    def load_confirmed_answers(self) -> list[str]:
        """Bring the answers the taxpayer confirmed in "Confirm for N" into this run.

        Each confirmed or changed answer of this year in the vault becomes an answer of the
        run with its origin ("carried and confirmed" or "changed"), so intake does not ask
        it again. An identifier (AHV number, IBAN) is filled in from this computer; if it
        cannot be found there the question stays open. Returns the question ids loaded.
        """
        if self.storage is None:
            return []
        loaded = []
        policy = self.storage.policy
        for rec in self.storage.query("answers", tax_year=self.run.tax_year):
            qid = rec["question_id"]
            if rec["state"] != "answered" or rec["origin"] not in ("carried and confirmed", "changed"):
                continue
            if qid in self.answers and self.answers[qid]["status"] == "answered":
                continue
            if not any(q["id"] == qid for q in self.questions):
                continue
            value = rec.get("value")
            # A vault row alone has no record of which wording was confirmed.
            if qid == "wt_months_in_ch" and value != 12:
                self.answers[qid] = {"status": "pending", "origin": rec["origin"], "previous_months": value}
                continue
            if isinstance(value, str) and (looks_masked(value) or value.startswith("on file")):
                value = self._local_identifier(rec, policy)
                if value is None:
                    continue
            try:
                self.answer(qid, value, origin=rec["origin"], source_item=rec.get("master_item_id"), sync_vault=False)
            except SessionError:
                continue
            loaded.append(qid)
        self._drop_stale()
        self.save()
        return [q for q in loaded if q in self.answers]

    def _local_identifier(self, rec: dict[str, Any], policy: Any) -> Any:
        """The full value of a sensitive answer, from the local-only store (answer or master data version)."""
        if policy is None or policy.local_only is None:
            return None
        kept = policy.local_only.get(f"answer:{rec['id']}")
        if kept is not None:
            return kept
        item = rec.get("master_item_id")
        if item:
            versions = self.storage.master_versions(item)
            if versions:
                return policy.local_only.get(versions[-1]["id"]) or (
                    versions[-1].get("identifier_value") if not looks_masked(versions[-1].get("identifier_value")) else None)
        return None

    def _skipped(self, question: dict[str, Any]) -> bool:
        skip = question.get("skip_if")
        return bool(skip) and evaluate(skip, self.answers) is True

    def set_triage(self, triage_answers: Mapping[str, str]) -> dict[str, Any]:
        """Save the triage answers and result, and fill in intake answers they already settle."""
        check_answers(triage_answers)
        result = sort_case(triage_answers)
        self.triage = {"answers": dict(triage_answers), "result": result["result"], "complete": result["complete"]}
        self.save()
        if result["complete"] and result["result"] != "out_of_scope":
            for question_id, value in seed_answers(triage_answers).items():
                if question_id not in self.answers:
                    self.answer(question_id, value, origin="new")
        return result

    def triage_result(self) -> str | None:
        return self.triage["result"] if self.triage and self.triage.get("complete") else None

    def _applies(self, question: dict[str, Any]) -> bool:
        group = self.triage_result()
        if group is None:
            return True
        return group != "out_of_scope" and group in question.get("applies_to", ["simple", "standard", "complex"])

    def _deferred_move_date(self, qid: str) -> bool:
        """Keep unknown withholding dates pending for follow-up without asking in a loop."""
        if self.answers.get(qid, {}).get("status") != "pending":
            return False
        if qid in MOVE_DATE_REPLIES:
            return True
        if qid == "wt_months_in_ch" and "previous_months" not in self.answers[qid]:
            # The dates already give the bounds. Repeating the question cannot settle a partial month.
            from tools.withholding.routes import _date, facts_from_answers, partial_month_dates
            try:
                facts = facts_from_answers(self.effective_answers())
                return bool(partial_month_dates(_date(facts["arrival_date"]), _date(facts["departure_date"]),
                                                facts["arrival_from"], self.run.tax_year))
            except ValueError:
                return False
        # The earlier home question can ask for the very same missing date.
        return (qid == "cross_border_dates" and self.answers.get("quellensteuer", {}).get("value") is True
                and any(self.answers.get(key, {}).get("status") == "pending" and not self._skipped(self._question(key))
                        for key in MOVE_DATE_REPLIES))

    def open_questions(self) -> list[dict[str, Any]]:
        """Questions still to answer, in order: new ones first, then ones put off."""
        fresh, later = [], []
        for question in self.questions:
            if not self._applies(question):
                continue
            record = self.answers.get(question["id"])
            if record is not None and record["status"] in ("answered", "not applicable"):
                continue
            if (question["id"] in ("children", "wt_children_count")
                    and self.answers.get("quellensteuer", {}).get("value") is True
                    and (self.answers.get("children", {}).get("status") == "pending"
                         or (record and record["status"] == "pending"))):
                continue
            if self._skipped(question) or self._deferred_move_date(question["id"]):
                continue
            if record and "previous_months" in record:
                question = {**question, "text": f"You previously gave {record['previous_months']} months for living and working here. "
                            + question["text"]}
            (later if record is not None else fresh).append(question)
        return fresh + later

    def next_question(self) -> dict[str, Any] | None:
        pending = self.open_questions()
        return pending[0] if pending else None

    def question_progress(self) -> tuple[int, int]:
        """(number of the question being asked, number of questions that apply to this case)."""
        done = sum(1 for q in self.questions if self._applies(q) and self.answers.get(q["id"], {}).get("status") == "answered")
        total = done + len(self.open_questions())
        return min(done + 1, total), total

    def checklist(self, people: list[str] | None = None) -> dict[str, Any]:
        previous: list[dict[str, Any]] = []
        if self.storage is not None:
            previous = self.storage.query("documents", tax_year=self.run.tax_year - 1)
        return build_checklist(self.questions, {"documents": self.catalog, "topics": load_catalog_file()["topics"]}, self.answers, self.documents,
                               previous=previous, people=people, tax_year=self.run.tax_year)

    # ---- documents ----------------------------------------------------------
    @staticmethod
    def _doc_key(document_id: str, person: str | None) -> str:
        return f"{document_id}:{person}" if person else document_id

    def set_document(self, document_id: str, status: str, *, person: str | None = None,
                     owner: str | None = None, reason: str | None = None,
                     kept_locally_at: str | None = None) -> None:
        if status not in DOC_STATUSES:
            raise SessionError("invalid document status")
        if document_id not in {d["id"] for d in self.catalog}:
            raise SessionError("unknown document")
        if status == "pending" and not (owner and reason):
            raise SessionError("a pending document needs an owner and a reason")
        if status == "not applicable" and not reason:
            raise SessionError("a document that does not apply needs a reason")
        key = self._doc_key(document_id, person)
        self.documents[key] = {"document_id": document_id, "person": person, "status": status,
                               "owner": owner, "reason": reason,
                               **({"kept_locally_at": kept_locally_at} if kept_locally_at else {})}
        if self.storage is not None:
            self._queue("documents", {
                "id": f"{self.run.tax_year}:{key}", "tax_year": self.run.tax_year,
                "document_id": document_id, "person": person, "status": status,
                "owner": owner, "reason": reason, "kept_locally_at": kept_locally_at})
        self.save()

    def required_documents(self) -> list[dict[str, Any]]:
        """Documents the answers call for, with their current status."""
        wanted: list[str] = []
        for question in self.questions:
            for trigger in question.get("triggers", []):
                target = trigger["target"]
                if target.startswith("document:") and evaluate(trigger["when"], self.answers) is True:
                    if target[9:] not in wanted:
                        wanted.append(target[9:])
        described = {d["id"]: d["description"] for d in self.catalog}
        rows = []
        for document_id in wanted:
            records = [r for r in self.documents.values() if r["document_id"] == document_id]
            for record in records or [{"document_id": document_id, "person": None, "status": "pending",
                                       "owner": "taxpayer", "reason": "not provided yet"}]:
                rows.append({**record, "description": described.get(document_id, document_id)})
        return rows


# ---- the "where you left off" card -----------------------------------------
def _who(owner: str | None) -> str:
    if owner in (None, "", "taxpayer", "you"):
        return "you"
    return str(owner)


def resume_card(session: RunSession) -> dict[str, Any]:
    """Plain-language and structured "where you left off" for the current run."""
    run = session.run
    modules = session.pipeline["modules"]
    total = len(modules)
    states = {m["id"]: session.run.status(m["id"]) for m in modules}
    names = {m["id"]: STEP_NAMES[m["id"].split("-", 1)[1]] for m in modules}
    current = next((m for m in modules if states[m["id"]]["state"] != "closed"), None)
    done = [names[m["id"]] for m in modules if states[m["id"]]["state"] == "closed"]
    answered = sum(1 for a in session.answers.values() if a["status"] == "answered")
    if answered:
        done.append(f"{answered} question{'s' if answered != 1 else ''} answered")
    received = sum(1 for r in session.documents.values() if r["status"] == "received")
    if received:
        done.append(f"{received} document{'s' if received != 1 else ''} received")

    missing: list[dict[str, str]] = []
    if current is None:
        step, step_name, status = total, names[modules[-1]["id"]], "complete"
        next_action = "Nothing is left to do. Your return is prepared and your records are saved."
    else:
        step = modules.index(current) + 1
        step_name = names[current["id"]]
        record = states[current["id"]]
        state = record["state"]
        intake = current["id"].startswith("01-")
        waiting_for_review = False
        asking = False
        if record["escalation_required"]:
            missing.append({"what": "Your decision on how to proceed, because two checks found problems",
                            "who": "you"})
            next_action = "Please tell us how you want to proceed with this step."
        elif intake and state in ("not started", "in progress", "changes requested") and session.next_question() is not None:
            open_n = len(session.open_questions())          # while questions are open, the next action is the next question
            if state == "in progress" or session.answers:
                missing.append({"what": f"{open_n} answer{'s' if open_n != 1 else ''} to your intake questions",
                                "who": "you"})
            next_action = f"Please answer: {session.next_question()['text']}"
            asking = True
        elif state == "not started":
            next_action = "Your assistant starts this step."
        elif state == "in progress":
            next_action = "Your assistant continues with this step."
        elif state == "in review":
            waiting_for_review = True
            missing.append({"what": "An independent check of this step", "who": "a separate checker"})
            next_action = "Your assistant has this step checked independently."
        elif state == "changes requested":
            missing.append({"what": "Corrections after the check", "who": "your assistant"})
            next_action = "Your assistant corrects the points the check raised."
        elif state == "passed" and current["requires_taxpayer_approval"]:
            missing.append({"what": "Your approval of this step", "who": "you"})
            next_action = "Please read the result of this step and tell us whether you approve it."
        else:
            next_action = "Your assistant closes this step."
        for doc in session.required_documents():
            if doc["status"] == "pending":
                who = _who(doc.get("owner"))
                missing.append({"what": doc["description"], "who": who})
                if who == "you" and next_action.startswith("Your assistant") and not asking:
                    next_action = f"Please provide: {doc['description']}."
        if any(item["who"] == "you" for item in missing):
            status = "waiting for you"
        elif waiting_for_review:
            status = "waiting for review"
        elif state == "not started" and not session.answers:
            status = "not started"
        else:
            status = "in progress"

    if session.triage_result() == "out_of_scope":
        advice = sort_case(session.triage["answers"])
        missing = [{"what": "A different way to prepare your return: " + advice["reasons"][0], "who": "you"}]
        next_action = advice["what_to_do"]
        status = "waiting for you"

    pack_note = ""
    if session.pack_status == "missing":
        pack_note = ("The official guide for this tax year is not available yet, so no figures are produced. "
                     "Your documents and master data can be collected and confirmed now.")
        if current is not None and step >= 3:
            status = "waiting for you"
            missing = [{"what": "The official tax guide for this year to be published", "who": "the Canton Zürich tax office"}]
            next_action = "Come back when the Canton Zürich guide for this tax year is published; nothing else can be done yet."
    elif session.pack_status == "candidate":
        pack_note = ("The rules for this tax year have not had their independent source review yet, so every figure is "
                     "provisional and filing stays blocked until that review passes.")

    waiting = len(session.pending_writes)
    if waiting:
        missing.append({"what": f"{waiting} change{'s' if waiting != 1 else ''} not yet in Notion "
                                "(they are saved here and will be sent again)", "who": "your assistant"})

    stage = stage_of((current or modules[-1])["id"], session.stages)
    card = {"tax_year": run.tax_year, "step": step, "total_steps": total, "step_name": step_name,
            "stage": stage["name"], "stage_number": stage["number"], "total_stages": len(session.stages),
            "progress": _progress(session, stage, current),
            "status": status, "done": done, "missing": missing, "next_action": next_action,
            "changes_not_in_notion": waiting, "pack_note": pack_note}
    card["text"] = _card_text(card)
    return card


def _progress(session: RunSession, stage: Mapping[str, Any], current: Mapping[str, Any] | None) -> str:
    """Plain progress inside the stage, for example "About you, question 7 of 34"."""
    name = stage["name"]
    if current is None:
        return f"{name}, all done"
    if stage["unit"] == "question":
        number, total = session.question_progress()
        if session.next_question() is None:
            if any(session._deferred_move_date(key) for key in session.effective_answers()):
                return f"{name}, {total} questions answered, move dates to confirm"
            return f"{name}, all {total} questions answered"
        return f"{name}, question {number} of {total}"
    if stage["unit"] == "document":
        counts = session.checklist()["counts"]
        done, total = counts["received"] + counts["not needed"], counts["total"]
        if total == 0:
            return f"{name}, no documents needed yet"
        if done == total:
            return f"{name}, all {total} documents done"
        return f"{name}, document {done + 1} of {total}"
    position = stage["modules"].index(current["id"]) + 1
    return f"{name}, step {position} of {len(stage['modules'])}"


def _card_text(card: Mapping[str, Any]) -> str:
    lines = [f"Where you left off: tax year {card['tax_year']}",
             f"Stage {card['stage_number']} of {card['total_stages']}: {card['progress']}.",
             f"This is step {card['step']} of {card['total_steps']}: {card['step_name']}.", ""]
    lines.append("Done so far:")
    lines += [f"- {item}" for item in card["done"]] or ["- Nothing yet."]
    lines += ["", "Still missing:"]
    lines += [f"- {m['what']} (from {m['who']})" for m in card["missing"]] or ["- Nothing."]
    lines += ["", f"Next: {card['next_action']}"]
    if card.get("pack_note"):
        lines += ["", f"Note: {card['pack_note']}"]
    return "\n".join(lines)


def where_you_left_off(session: RunSession) -> str:
    return resume_card(session)["text"]
