"""One entry point for the whole journey, driven by an assistant stage by stage.

The taxpayer sees five stages: About you, Documents, Numbers, Choices, File and archive
(``modules/01-intake/guidance/stages.json``). ``Journey`` wires the existing pieces together so an assistant
calls one object instead of ten tools, and so the rules that must hold at every point are in code:

* setup and consent come first (``Journey.open`` creates or opens the vault on the backend the taxpayer chose);
* the saved state and the "where you left off" card work at every point (``Journey.card``); coming back with
  ``Journey.open`` resumes where it stopped and a new year starts with the "Confirm for N" list;
* behaviour follows the pack status: ``reviewed`` gives figures, ``candidate`` gives figures labelled provisional
  and blocks the filing gate until a source review passes, ``missing`` collects documents and confirms master data
  only and says when to return;
* the three approvals (intake summary, deduction choices, final entry sheet) are the pipeline's gates: a later
  step cannot begin before they are given, and an approval is bound to the exact files;
* independent checks run silently (``automatic_checks``) and are shown only when one fails;
* the skill never presses the final submit button, never asks for or types credentials, and never uploads a document.

Standard library only. Every year comes from the run or the year pack.
"""
from __future__ import annotations

import functools
import hashlib
import inspect
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping

from tools import archive
from tools import form_filler as ff
from tools import form_matching as fm
from tools import screen_map as smap
from tools import setup_flow, tax_estimate, year_pack
from tools import yearly_confirmation as yc
from tools.comparisons import CANNOT, ClaimBook, MissingClaim, triggers
from tools.document_checklist import checklist_text
from tools.pipeline_state import PipelineError, load_pipeline
from tools.run_session import STATE_NAME, RunSession, SessionError, resume_card
from tools.storage import LocalOnlyStore, StorageError
from tools.storage.atomic import write_atomic
from tools.storage.consent import AHV_RE, IBAN_RE, Consent, load_sensitive_questions
from tools.withholding import arrival_facts, decide_route, facts_from_answers
from tools.withholding.compare import UnclearTariff, VoluntaryResult, _binding_with_dates, _comparison_period, compare_voluntary_nov
from tools.withholding.credit import credit_withheld

ROOT = Path(__file__).resolve().parents[1]
JOURNEY_NAME = "journey.json"
WORKER = "assistant"
CHECKER = "automatic-check"
INDEPENDENT_REVIEWER = "independent-reviewer"
AUTOMATIC_ONLY = "automatic checks only"
SECOND_REVIEW = "second reviewer and automatic checks"
FIGURE_MODULES = ("03-extraction", "04-valuation", "05-deductions")
CREDENTIAL = re.compile(r"password|passwort|passcode|access code|zugangscode|\btan\b|\bpin\b|token|login code", re.I)


def _required_facts(function: Callable[..., Any]) -> list[str]:
    """The keyword-only arguments of a comparison that have no default (the facts it cannot do without)."""
    return [name for name, p in inspect.signature(function).parameters.items()
            if p.kind is inspect.Parameter.KEYWORD_ONLY and p.default is inspect.Parameter.empty and name != "book"]


class JourneyError(ValueError):
    """An action is not allowed at this point; the message is plain language for the taxpayer."""


class PackNotReady(JourneyError):
    """The year pack is missing: only documents and master data can be collected."""


class FilingBlocked(JourneyError):
    """The filing gate is closed (the rules are candidates until a source review passes)."""


# What the saved run says when a step is out of order, in words a taxpayer can act on. Every message the
# pipeline can raise has an entry (tests/test_user_text.py checks this against pipeline_state.py).
PLAIN_ERRORS = (
    ("artifact changed", "A file changed after it was checked, so this step has to be checked again. Nothing is lost: send the step again."),
    ("dependencies must be closed", "An earlier step is not finished yet. Finish it first."),
    ("only a not started module may begin", "This step has already been started."),
    ("only work in progress may be submitted", "This step is not ready to be checked yet."),
    ("module is not in review", "This step is not being checked right now."),
    ("reviewer role", "The check has to be done by someone other than the person who prepared the step."),
    ("changes have not been requested", "Nothing has to be changed in this step."),
    ("failed review rounds", "The checks failed twice. Please look at this step yourself and decide how to go on."),
    ("no escalation is pending", "There is nothing waiting for your decision."),
    ("explicit taxpayer resolution", "This needs your decision, in your own words."),
    ("approval requires a passed", "This step has to pass its checks before you can approve it."),
    ("approval must be explicit", "Your approval does not match the files as they are now. Read the summary again and say yes once more."),
    ("must precede closure", "This step cannot be finished until its checks have passed and you have approved it."),
    ("taxpayer approval is missing", "This step cannot be finished before you have approved it."),
    ("only a closed module may be reopened", "This step is not finished, so it cannot be opened again."),
    ("unknown module", "That step does not exist."),
)
PLAIN_FALLBACK = "The saved progress of this step could not be used. Your answers are safe; try the step again."


def plain_error(exc: Exception) -> str:
    """The plain-language text for an error of the saved run."""
    text = str(exc).lower()
    for needle, plain in PLAIN_ERRORS:
        if needle in text:
            return plain
    return PLAIN_FALLBACK


# What filling the online return says when the approved entry sheet cannot be used (messages of tools/form_filler.py).
PLAIN_FILL_ERRORS = (
    ("approval cannot be checked", "The entry sheet changed after you approved it, so it has to be checked and approved again. Nothing is lost."),
    ("approved files cannot be read", "The approved entry sheet cannot be read any more. Prepare it again and approve it again."),
    ("changed after the taxpayer approved", "The entry sheet changed after you approved it, so it has to be checked and approved again. Nothing is lost."),
    ("has not been approved", "The entry sheet has not been approved by you yet."),
    ("not part of the approved", "The approved entry sheet is not among the files you approved. Prepare it again and approve it again."),
    ("different tax year", "The entry sheet and the online form are not for the same tax year."),
    ("no form field", "A figure in your entry sheet has no place on the online return yet. Do not fill it in until this is clear."),
    ("nothing to fill", "There is nothing to fill in yet."),
)
PLAIN_FILL_FALLBACK = "The entry sheet cannot be used for filling in the return. Prepare it again and approve it again."


def plain_fill_error(exc: Exception) -> str:
    """The plain-language text for a problem with the approved entry sheet."""
    text = str(exc).lower()
    for needle, plain in PLAIN_FILL_ERRORS:
        if needle in text:
            return plain
    return PLAIN_FILL_FALLBACK


@dataclass
class StepResult:
    """What an assistant gets back after a step. ``ok`` False means a check failed: show ``problems``."""
    ok: bool
    module: str
    awaiting_approval: bool = False
    problems: list[str] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    text: str = ""


def _money(value: Any, label: str) -> str:
    try:
        number = Decimal(str(value).replace("'", "").strip())
    except Exception as exc:  # noqa: BLE001
        raise JourneyError(f"{label}: an amount in CHF is needed") from exc
    if not number.is_finite():
        raise JourneyError(f"{label}: an amount in CHF is needed")
    return f"{number:.2f}"


class Journey:
    def __init__(self, session: RunSession, vault: Any, home: Path, *, rules_root: Any = None, source_dir: Any = None,
                 reviewer: Callable[[str, Mapping[str, Path], "Journey"], dict[str, Any]] | None = None,
                 reviewer_id: str = INDEPENDENT_REVIEWER):
        self.session = session
        self.vault = vault
        self.home = Path(home)
        self.rules_root = rules_root
        self.require_sources = session.run.run_kind == "real"
        self.source_dir = source_dir
        self.year = session.run.tax_year
        self.out_dir = self.home / "output" / str(self.year)
        self.pack_dir = self.home / "archive" / str(self.year)
        self.reviewer = reviewer              # the host's second reviewer (optional); the automatic checks always run
        self.reviewer_id = reviewer_id
        self.policy = year_pack.figure_policy(self.year, rules_root)
        session.pack_status = self.policy.status
        self.data = self._load()
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.session.save()

    # ---- start and come back ------------------------------------------------------------------------
    @classmethod
    def open(cls, home: str | Path, year: int, *, consent: Consent | None = None, connector: Any = None,
             taxpayer_id: str = "taxpayer-1", run_kind: str = "real", rules_root: Any = None, source_dir: Any = None,
             notion_options: Mapping[str, Any] | None = None,
             reviewer: Callable[[str, Mapping[str, Path], "Journey"], dict[str, Any]] | None = None,
             reviewer_id: str = INDEPENDENT_REVIEWER, resume_vault: bool = False) -> "Journey":
        """Start year ``year`` the first time, or resume it. ``consent`` is needed on the very first start only.

        ``reviewer`` is the host's second reviewer: a function ``(step, files, journey)`` run by a separate reviewer
        session. It returns ``{"verdict": "pass" or "fail", "evidence": "..."}`` or one such entry per check. Before the
        taxpayer is asked to approve the intake summary, the choices or the entry sheet, its verdict is recorded with
        ``reviewer_id`` and the hash of what was reviewed (``review_record``). Without one, only the automatic checks
        run and the record says so.

        ``resume_vault`` says the Notion vault was set up and tested earlier in this profile (the bridge runs one call
        at a time and opens the journey for each): the ids kept in the profile folder are used, with no Notion request."""
        home = Path(home)
        folder = home / "vault"
        saved = Consent.load(folder)
        consent = saved if saved.complete() else consent
        if consent is None or not consent.complete():
            raise JourneyError("The consent screen has to be completed first: say what may go to Notion and what stays on this computer.")
        vault = setup_flow.create_vault(consent, folder, connector, year, resume=resume_vault, **dict(notion_options or {}))
        pipeline = load_pipeline(ROOT / "orchestration" / "pipeline.json")
        state_dir = home / "state" / str(year)
        kwargs = {"storage": vault, "rules_root": rules_root}
        if (state_dir / STATE_NAME).exists():
            session = RunSession.resume(pipeline, state_dir, **kwargs)
        else:
            session = RunSession.start(pipeline, state_dir, tax_year=year, run_kind=run_kind, taxpayer_id=taxpayer_id,
                                       pack_status=year_pack.pack_status(year, rules_root), **kwargs)
        return cls(session, vault, home, rules_root=rules_root, source_dir=source_dir, reviewer=reviewer, reviewer_id=reviewer_id)

    # ---- journey state (small, saved at once) --------------------------------------------------------
    def _path(self) -> Path:
        return self.session.state_dir / JOURNEY_NAME

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self._path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"figures": {}, "claims_used": [], "choices": {}, "estimate": None, "filed_on": None, "files": {}}

    def _save(self) -> None:
        write_atomic(self._path(), json.dumps(self.data, indent=1, sort_keys=True, ensure_ascii=False))

    def _use(self, claims: Any) -> None:
        self.data["claims_used"] = sorted(set(self.data["claims_used"]) | set(claims or []))

    # ---- where you left off ----------------------------------------------------------------------------
    def card(self) -> dict[str, Any]:
        return resume_card(self.session)

    def card_text(self) -> str:
        return self.card()["text"]

    @property
    def mode(self) -> str:
        """``full`` (reviewed pack), ``provisional`` (candidate pack) or ``collect_only`` (no pack yet)."""
        return {"reviewed": "full", "candidate": "provisional", "missing": "collect_only"}[self.policy.status]

    def require_figures(self) -> None:
        if not self.policy.figures_allowed:
            raise PackNotReady(self.policy.message)

    def book(self) -> ClaimBook:
        self.require_figures()
        return self._claim_book()

    def _claim_book(self) -> ClaimBook:
        return ClaimBook.load(self.year, self.rules_root, self.source_dir, require_sources=self.require_sources)

    def label(self) -> str:
        """The label every figure carries ('' for a reviewed pack)."""
        return self.policy.label if self.policy.status != "reviewed" else ""

    def explain(self, term: str) -> dict[str, Any]:
        """A term explained from this year's official guide, with the page (``tools/explain.py``). Works at every
        stage and changes nothing. ``found`` False means: answer from an official source and name it, or say it is
        not covered."""
        from tools.explain import explain
        return explain(term, self.year, root=self.rules_root, source_dir=self.source_dir, require_sources=self.require_sources)

    def filing_gate(self) -> tuple[bool, str]:
        """``(open, reason)``. Closed while the pack or any claim file a figure used is a candidate."""
        if not self.policy.figures_allowed:
            return False, self.policy.message
        reasons = []
        if self.policy.filing_blocked:
            reasons.append(self.policy.message)
        else:
            book = self._claim_book()
            if not book.figures_allowed:
                return False, book.provisional_note
            for claim_id in self.data["claims_used"]:      # replay what the figures used, then read the label
                try:
                    book.claim(claim_id)
                except MissingClaim:
                    try:
                        book.table(claim_id)
                    except MissingClaim:
                        reasons.append(f"A rule used for a figure is missing from this year’s pack: {claim_id}.")
            if "provisional" in book.label.lower():
                reasons.append(f"Some figures rest on rules that have not been reviewed yet: {book.label}.")
        if not reasons and (issue := self._residence_issue()):
            return False, issue
        return (not reasons, " ".join(reasons))

    # ---- stage 1: About you ---------------------------------------------------------------------------
    def triage(self, answers: Mapping[str, str]) -> dict[str, Any]:
        return self.session.set_triage(answers)

    def confirmation(self) -> dict[str, Any] | None:
        """The "Confirm for N" list when the vault holds an earlier year, else None (a first year)."""
        try:
            return yc.start_year(self.vault, self.year)
        except StorageError:
            return None

    def confirm(self, sheet: Mapping[str, Any]) -> dict[str, Any]:
        """Apply the taxpayer's filled-in list: stable facts become year-N answers, changes make new versions."""
        sheet = dict(sheet)
        self.vault.save_confirmation_sheet(sheet)
        result = yc.apply_confirmation(self.vault, sheet)
        result["loaded_into_run"] = self.session.load_confirmed_answers()
        return result

    def events(self) -> dict[str, Any]:
        """The "What happened in N?" checklist: nothing ticked means no."""
        checklist = yc.event_checklist(self.session.answers, self.year)
        checklist["text"] = yc.event_checklist_text(checklist)
        return checklist

    def apply_events(self, ticked: list[str]) -> dict[str, list[str]]:
        return yc.apply_event_checklist(self.session, ticked)

    def carry_forward_note(self) -> dict[str, Any] | None:
        """Lessons and reminders written when the year before was archived."""
        if not self.vault.query("tax_years", tax_year=self.year - 1):
            return None
        return archive.carry_forward(self.vault, self.year - 1)

    def next_question(self) -> dict[str, Any] | None:
        return self.session.next_question()

    def answer(self, question_id: str, value: Any = None, **kwargs: Any) -> None:
        self.session.answer(question_id, value, **kwargs)
        if kwargs.get("status", "answered") == "answered":
            self._remember(question_id, value)

    def _remember(self, question_id: str, value: Any) -> None:
        """Keep a fact that stays the same from year to year as master data, so next year it can be confirmed."""
        mark = next((q.get("master_data") for q in self.session.questions if q["id"] == question_id), None) or {}
        category = mark.get("category")
        if not mark.get("reusable") or not category:
            return
        kept = LocalOnlyStore(self.home / "vault")
        consent = Consent.load(self.home / "vault")

        def save(item_id: str, kind: str, label: str, **extra: Any) -> None:
            slug = re.sub(r"[^a-z0-9]+", "-", item_id.lower()).strip("-")[:40] or "item"
            if self.vault.master_versions(slug):
                return
            setup_flow.save_master_item(self.vault, kept, consent, {
                "id": f"{slug}@v1", "item_id": slug, "version": 1, "kind": kind, "label": label,
                "valid_from_year": self.year, "ended_year": None, "last_confirmed_year": self.year,
                "supersedes": None, **extra})

        if question_id == "ahv_number" and isinstance(value, str):
            save("taxpayer", "person", "You", identifier_name="AHV number", identifier_value=value)
        elif question_id == "household_members" and isinstance(value, list):
            for name in value:
                save(f"person {name}", "person", name)
        elif question_id == "children_details" and isinstance(value, list):
            for name in value:
                save(f"child {name}", "child", name)
        elif question_id == "residence_address" and isinstance(value, str):
            details = {}
            muni = self.session.answers.get("municipality_dec31", {}).get("value")
            canton = self.session.answers.get("resident_canton", {}).get("value")
            if muni:
                details["municipality"] = muni
            if canton:
                details["canton"] = canton
            save("home address", "address", value, details=details)
        elif question_id == "employer_name" and isinstance(value, str):
            save(f"employer {value}", "employer", value)
        elif question_id == "refund_iban" and isinstance(value, str):
            self.data["pending_iban"] = value                # attached to the first account once accounts are known
            self._save()
            self._attach_refund_account(save)
        elif question_id == "account_details" and isinstance(value, list):
            for i, name in enumerate(value):
                extra = {}
                if i == 0 and self.data.get("pending_iban"):
                    extra = {"identifier_name": "IBAN", "identifier_value": self.data.pop("pending_iban")}
                    self._save()
                save(f"bank account {name}", "bank_account", str(name), **extra)
        elif question_id == "health_insurer" and isinstance(value, str):
            save(f"insurer {value}", "insurance", value)
        elif question_id == "pillar_3a_provider" and isinstance(value, str):
            save(f"pillar 3a {value}", "pension", value, details={"pillar": "3a"})
        elif question_id == "pension_fund_name" and isinstance(value, str):
            save(f"pension fund {value}", "pension", value, details={"pillar": "2"})

    def _attach_refund_account(self, save: Callable[..., None]) -> None:
        names = self.session.answers.get("account_details", {}).get("value")
        if isinstance(names, list) and names and self.data.get("pending_iban"):
            self._remember("account_details", names)

    def effective_answers(self) -> dict[str, dict[str, Any]]:
        """The answers that count now: an answer to a question that is skipped (for example tax-at-source details
        after 'tax at source' was unticked) never feeds a route, a comparison or a summary."""
        return self.session.effective_answers()

    def withholding_route(self) -> dict[str, Any] | None:
        """For a taxpayer taxed at source: the route (from pinned rules), its reason, deadline and what to do."""
        answers = self.effective_answers()
        if answers.get("quellensteuer", {}).get("value") is not True:
            return None
        decision = decide_route(facts_from_answers(answers), book=self._claim_book(),
                                tax_year=self.year)
        self._use(decision.claims)
        self._save()
        return {**decision.to_dict(), "text": decision.text()}

    def _shareable_answers(self) -> dict[str, Any]:
        """The answers without the sensitive identifiers (AHV number, IBAN, policy numbers): those stay out of every file."""
        hidden = load_sensitive_questions()
        return {q: ({**rec, "value": "(kept on this computer)"} if q in hidden and "value" in rec else rec)
                for q, rec in self.effective_answers().items()}

    def intake_summary_text(self) -> str:
        bank = json.loads((ROOT / "modules" / "01-intake" / "questions.json").read_text(encoding="utf-8"))
        sensitive = load_sensitive_questions()
        answers = self.effective_answers()
        lines = [f"Summary of your answers, tax year {self.year}"]
        if self.label():
            lines.append(f"({self.label()}.)")
        triage = self.session.triage_result()
        if triage:
            lines.append(f"Your return is sorted as: {triage.replace('_', ' ')}.")
        for section in bank["sections"]:
            rows = []
            for q in bank["questions"]:
                if q.get("section") != section["id"] or q["id"] not in answers:
                    continue
                rec = answers[q["id"]]
                if rec["status"] == "not applicable":
                    continue
                if rec["status"] != "answered":
                    rows.append(f"- {q['text']} Not sure yet.")
                    continue
                shown = "kept on this computer" if q["id"] in sensitive else yc.display_value(q, rec["value"])
                rows.append(f"- {q['text']} {shown} ({rec.get('origin', 'new')})")
            if rows:
                lines += ["", section["label"]] + rows
        route = self.withholding_route()
        if route:
            lines += ["", "Tax taken at source", route["text"]]
            if (answers.get("wt_departure_date", {}).get("status") == "pending"
                    and route["route"] not in ("voluntary_nov", "withholding_only", "mandatory_nov", "ordinary")):
                lines.append("If you are leaving and want a voluntary assessment, send the request before you deregister.")
        if self.mode == "collect_only":
            lines += ["", self.policy.message]
        return "\n".join(lines) + "\n"

    def submit_intake(self) -> StepResult:
        """Write the summary and have it checked. The taxpayer then approves it (``approve``)."""
        if self.data.get("pending_iban"):                    # no account list: keep the refund account on its own
            iban = self.data.pop("pending_iban")
            self._save()
            kept = LocalOnlyStore(self.home / "vault")
            setup_flow.save_master_item(self.vault, kept, Consent.load(self.home / "vault"), {
                "id": "refund-account@v1", "item_id": "refund-account", "version": 1, "kind": "bank_account",
                "label": "Refund account", "valid_from_year": self.year, "ended_year": None,
                "last_confirmed_year": self.year, "supersedes": None, "identifier_name": "IBAN", "identifier_value": iban})
        text = self.intake_summary_text()
        files = {"intake-summary.txt": self._write("intake-summary.txt", text),
                 "intake-answers.json": self._write("intake-answers.json", json.dumps(self._shareable_answers(), indent=1, sort_keys=True, default=str))}
        return self._advance("01-intake", files, summary=text)

    # ---- stage 2: Documents --------------------------------------------------------------------------
    def checklist(self) -> dict[str, Any]:
        return self.session.checklist()

    def set_document(self, document_id: str, status: str, **kwargs: Any) -> None:
        self.session.set_document(document_id, status, **kwargs)

    def submit_documents(self) -> StepResult:
        text = checklist_text(self.checklist())
        files = {"document-checklist.txt": self._write("document-checklist.txt", text)}
        return self._advance("02-documents", files)

    # ---- stage 3: Numbers ----------------------------------------------------------------------------
    def record_figure(self, key: str, chf: Any, source: str) -> None:
        """A figure for one form field, with where it comes from (document, page, line). Nothing is invented."""
        self.require_figures()
        if not source or not str(source).strip():
            raise JourneyError("Every figure needs its source: which document, page and line it comes from.")
        if CREDENTIAL.search(str(source)):
            raise JourneyError("A source must not contain passwords or codes.")
        data = smap.load(year=self.year)
        if key not in {f["key"] for f in data["fields"]}:
            raise JourneyError(f"There is no field '{key}' on the online return.")
        self.data["figures"][key] = {"chf": _money(chf, key), "source": str(source)}
        self._save()

    def submit_numbers(self) -> list[StepResult]:
        """Run the three steps that read, value and sort the figures (each checked silently)."""
        self.require_figures()
        results = []
        for module in FIGURE_MODULES:
            files = {"figures.json": self._write("figures.json", json.dumps(self.data["figures"], indent=1, sort_keys=True)),
                     f"{module}.txt": self._write(f"{module}.txt", self._numbers_note(module))}
            result = self._advance(module, files)
            results.append(result)
            if not result.ok:
                break
        return results

    def _numbers_note(self, module: str) -> str:
        lines = [f"Figures for tax year {self.year}" + (f" ({self.label()})" if self.label() else "")]
        lines += [f"- {k}: CHF {v['chf']} (from {v['source']})" for k, v in sorted(self.data["figures"].items())]
        return "\n".join(lines) + "\n"

    # ---- stage 4: Choices ----------------------------------------------------------------------------
    def comparisons(self) -> list[dict[str, Any]]:
        """The comparisons the answers switch on (``on``) or still need an answer for (``ask``)."""
        return triggers.triggered_comparisons(self.effective_answers())

    def _choice_basis(self, *, figures: bool = True) -> str:
        """Compare effective answers and recorded amounts without copying private answers into the choices."""
        answers = {key: (row.get("status"), row.get("value")) for key, row in self._shareable_answers().items()}
        amounts = {key: row["chf"] for key, row in self.data["figures"].items()} if figures else {}
        return hashlib.sha256(json.dumps([answers, amounts], sort_keys=True, default=str).encode()).hexdigest()

    def _residence_issue(self) -> str:
        answers = self.effective_answers()
        if answers.get("quellensteuer", {}).get("value") is True and any(
                answers.get(key, {}).get("value") for key in ("wt_arrival_date", "wt_departure_date")):
            result = decide_route(facts_from_answers(answers), book=self._claim_book())
            if "check_residence_months" in result.flags:
                return result.text()
        return ""

    def _check_approved_request(self) -> None:
        """A request cannot be withdrawn, so the filing steps need an approval for the current answers."""
        if issue := self._residence_issue():
            raise FilingBlocked(issue)
        if "voluntary_nov" in self.data["choices"] and self.data.get("approved_answers") != self._choice_basis(figures=False):
            raise JourneyError("The comparison of staying at source with an ordinary assessment is not approved for your current "
                               "answers. Please run it again, then submit and approve your choices. Do not send a request before that.")

    def _save_comparison(self, key: str, entry: dict) -> None:
        self.data["choices"][key] = {"result": entry, "choice": None, "approved": False}
        self.data.setdefault("choice_bases", {})[key] = self._choice_basis()
        self.data.pop("choices_submitted", None)
        self.data.pop("approved_answers", None)
        self._record_choice(key)
        self._save()

    def _estimate_current(self) -> bool:
        return self.data.get("estimate_basis") == self._choice_basis() and self._full_year_basis()

    def _check_choices(self, *, approving: bool = False) -> None:
        if issue := self._residence_issue():
            raise JourneyError(issue)
        if self.data.get("estimate") and not self._estimate_current():
            self.data["estimate"] = None
            self.data.pop("choices_submitted", None)
            self._save()
        basis = self._choice_basis()
        for key, entry in self.data["choices"].items():
            if self.data.get("choice_bases", {}).get(key) != basis:
                title = entry["result"].get("title") or "this comparison"
                raise JourneyError(f"Your current answers and figures need a new comparison. Please run “{title}” again before deciding.")
        if approving and not self.data.get("choices_submitted"):
            raise JourneyError("Please submit the current choices for checking before approving them.")

    def _full_year_basis(self) -> bool:
        try:
            facts = facts_from_answers(self.effective_answers())
            return not _comparison_period(self.year, facts, None, None, None, None, voluntary=False)[0]
        except ValueError:
            return False

    def tax_basis(self, taxable_income: Any) -> dict[str, Any]:
        answers = self.effective_answers()
        value = lambda q: answers.get(q, {}).get("value")  # noqa: E731
        married = value("civil_status_dec31") in ("married", "registered_partnership")
        church = value("confession") if value("church_membership") else "none"
        return {"taxable_income_cantonal": taxable_income, "marital": "married" if married else "single",
                "municipality": value("municipality_dec31"), "church": church if church in tax_estimate.CHURCH_KEYS else "none"}

    def run_choice(self, comparison_id: str, facts: Mapping[str, Any], *, taxable_income: Any = None) -> dict[str, Any]:
        """Run one comparison with the facts the taxpayer supplied. Nothing is guessed: a missing fact says what is needed."""
        book = self.book()
        extra = {}
        if self._full_year_basis():
            if taxable_income is not None:
                extra["tax"] = self.tax_basis(taxable_income)
        else:
            facts = {k: v for k, v in facts.items() if k != "tax"}
        try:
            result = triggers.run_comparison(comparison_id, **facts, **extra, book=book)
        except tax_estimate.NeedsInput as exc:
            return {"comparison": comparison_id, "status": "needs input", "message": str(exc)}
        except ValueError as exc:
            if comparison_id not in triggers.REGISTRY:
                raise JourneyError(f"There is no comparison called '{comparison_id}'.") from exc
            raise
        entry = {"comparison": comparison_id, **result.to_dict(), "text": result.text()}
        self._use(result.claims_used)
        self._save_comparison(comparison_id, entry)
        return entry

    def run_voluntary_assessment(self, **facts: Any) -> dict[str, Any]:
        """For a taxpayer taxed at source: stay at source or ask for an ordinary assessment, in estimated CHF."""
        missing = [name.replace("_", " ") for name in _required_facts(compare_voluntary_nov) if name not in facts]
        deadline_facts = None
        try:
            intake = facts_from_answers(self.effective_answers())
            supplied = dict(facts.get("facts") or {})
            # Never lose an earlier date on an error path, including a date supplied outside intake.
            if not (intake.get("departure_date") and supplied.get("departure_date")
                    and intake["departure_date"] != supplied["departure_date"]):
                deadline_facts = {**supplied, "departure_date": intake.get("departure_date") or supplied.get("departure_date")}
            if missing:
                raise tax_estimate.NeedsInput("A fact is missing or unclear: still needed: " + ", ".join(missing) + ".")
            if intake.get("civil_status") in ("married", "registered_partnership"):
                if facts.get("marital", "married") != "married":
                    raise tax_estimate.NeedsInput("Please check your marital status against your intake answer.")
                facts["marital"] = "married"
            arrival = arrival_facts(intake, self.year)
            if arrival["arrived_in_year"]:
                facts = {**{key: value for key, value in arrival.items() if value is not None}, **facts}
            for key in ("children_unsure", "children_count_missing", "tariff_code", "payer_unasked", "swiss_payer", "event", "permit", "spouse_swiss_or_c", "living_separately", "previous_spouse_exempt", "taxable_gross_correct", "rate_gross_correct", "simple_rate", "eligible_children",
                        "other_dependants", "children_elsewhere_unasked", "eligible_children_elsewhere", "spouse_simplified_only", "spouse_worldwide_income", "children_count", "spouse_status", "church_member", "civil_status"):
                if key in intake and (intake[key] is not None or key not in supplied or key in (
                        "swiss_payer", "previous_spouse_exempt", "taxable_gross_correct", "rate_gross_correct",
                        "spouse_simplified_only", "spouse_worldwide_income", "eligible_children", "eligible_children_elsewhere")):
                    supplied[key] = intake[key]
            for key in ("arrival_date", "departure_date", "arrival_date_status", "departure_date_status",
                        "arrival_from", "cross_border_move", "confirm_residence_months", "months_liable", "months_withheld", "gross_irregular"):
                if intake.get(key) in (None, ""):
                    continue
                if supplied.get(key) not in (None, "", intake[key]):
                    raise tax_estimate.NeedsInput(f"Please check the {key.replace('_', ' ')}. It differs from your intake answer.")
                supplied[key] = intake[key]
            # For the filing warning only. The comparison still uses its own income input.
            if intake.get("other_income") is not None:
                supplied["other_income"] = intake["other_income"]
            facts["facts"] = supplied
            result = compare_voluntary_nov(**facts, book=self._claim_book())
        except (TypeError, ValueError, KeyError, ArithmeticError) as exc:
            reason = str(exc) if isinstance(exc, tax_estimate.NeedsInput) else "Please check the facts given for this comparison."
            result = VoluntaryResult("voluntary_nov", "Stay taxed at source, correct the tariff or request an ordinary assessment?",
                                     CANNOT, reason=reason, blocked=[reason])
            book = self._claim_book()
            if deadline_facts is not None and book.figures_allowed:
                try:
                    result.binding = _binding_with_dates(book, deadline_facts)
                    result.claims_used = list(book.used)
                except (MissingClaim, tax_estimate.NeedsInput):
                    pass
        entry = {"comparison": "voluntary_nov", **result.to_dict(), "text": result.text()}
        self._use(result.claims_used)
        self._save_comparison("voluntary_nov", entry)
        return entry

    def credit_withheld_tax(self, cantonal_municipal_tax: Any, federal_tax: Any, statements: list[Mapping[str, Any]]) -> dict[str, Any]:
        """Tax withheld at source is credited once in the refund or payment estimate."""
        credit = credit_withheld(tax_year=self.year, cantonal_municipal_tax=cantonal_municipal_tax, federal_tax=federal_tax,
                                 withheld_statements=statements)
        return {"credited_total": str(credit.credited_total), "federal_share": str(credit.federal_share),
                "cantonal_municipal_share": str(credit.cantonal_municipal_share), "note": credit.note,
                "balance": str(credit.estimate.net_credit_minus_liability), "result_kind": credit.estimate.result_kind}

    def _record_choice(self, key: str) -> None:
        entry = self.data["choices"][key]
        options = []
        for o in entry["result"].get("options", []):
            chf = o.get("deduction_cantonal_chf")
            options.append({"option": o.get("label") or o.get("id"), "chf": float(chf) if chf not in (None, "") else 0.0})
        archive.record_choices(self.vault, self.year, [{
            "topic": entry["result"].get("title") or key, "options": options,
            "choice": entry["choice"], "approved": entry["approved"], "reason": entry["result"].get("reason", "")}])

    def choose(self, comparison_id: str, option_id: str) -> None:
        """The taxpayer's choice for one comparison (not approved until the choices are approved)."""
        entry = self.data["choices"].get(comparison_id)
        if entry is None:
            raise JourneyError("That comparison has not been run yet.")
        ids = {o.get("id") for o in entry["result"].get("options", [])}
        if option_id not in ids:
            raise JourneyError("That is not one of the options.")
        self.data.pop("choices_submitted", None)
        self.data.pop("approved_answers", None)
        entry["choice"], entry["approved"] = option_id, False
        self._record_choice(comparison_id)
        self._save()

    def estimate(self, taxable_income_cantonal: Any, taxable_income_federal: Any = None, children_federal: int = 0, supported_federal: int = 0) -> dict[str, Any]:
        """Cantonal, municipal and federal income tax from the pinned tariffs; kept as the year's estimate."""
        book = self.book()
        self.data.pop("choices_submitted", None)
        self.data["estimate"] = None
        self.data["estimate_basis"] = self._choice_basis()
        if not self._full_year_basis():
            message = "This estimate needs a full year of Swiss residence. Check your move dates and months before using it."
            try:
                _comparison_period(self.year, facts_from_answers(self.effective_answers()), None, None, None, None, voluntary=False)
            except tax_estimate.NeedsInput as exc:
                event = self.effective_answers().get("wt_permit_change", {}).get("value")
                if event == "spouse_died":
                    message = "Ask the tax office to assess the periods before and after your spouse's death."
                elif isinstance(exc, UnclearTariff):
                    message = str(exc)
                elif event == "separated_or_divorced":
                    message = f"Before estimating, please check {exc}."
            except ValueError:
                pass
            self.data["estimate"] = {"status": "needs input", "total_tax": None, "message": message}
            self._save()
            return self.data["estimate"]
        basis = self.tax_basis(taxable_income_cantonal)
        try:
            out = tax_estimate.estimate_income_tax(**basis, taxable_income_federal=taxable_income_federal,
                                                   children_federal=children_federal, supported_federal=supported_federal, book=book)
        except MissingClaim:
            self.data["estimate"] = {"status": CANNOT, "total_tax": None, "label": book.label, "blocked": True,
                                     "reason": f"The official figures for this estimate are not in the rules for tax year "
                                               f"{self.year} yet. Nothing is guessed; the estimate is left out."}
            self._save()
            return self.data["estimate"]
        except tax_estimate.NeedsInput as exc:
            self._save()
            return {"status": "needs input", "total_tax": None, "message": str(exc)}
        self._use(out["claims_used"])
        figures = {k: out[k] for k in ("cantonal_municipal_tax", "federal_tax", "total_tax") if out.get(k) is not None}
        if figures:
            archive.record_estimate(self.vault, self.year, figures)
        self.data["estimate"] = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in out.items()
                                 if k in ("cantonal_municipal_tax", "federal_tax", "total_tax", "marginal_rate_total", "label", "status", "blocked", "federal_warning")}
        self._save()
        return self.data["estimate"]

    def submit_choices(self) -> StepResult:
        """Write the choices and the estimate and have them checked. The taxpayer then approves them (``approve``)."""
        self.require_figures()
        had_estimate = (self.data.get("estimate") or {}).get("total_tax") is not None
        self._check_choices()
        pending = self.session.status("06-optimization")["state"] in ("passed", "closed")
        text = ["Your choices for tax year " + str(self.year) + (f" ({self.label()})" if self.label() else "")]
        if self.data.get("estimate") is None and (had_estimate or (
                self.data.get("estimate_basis") and self.data["estimate_basis"] != self._choice_basis())):
            text.append("I left out the previous tax estimate because I could not confirm it matches your current answers and figures.")
        for key, entry in sorted(self.data["choices"].items()):
            res = entry["result"]
            text.append(f"- {res.get('title', key)}: your choice: {entry['choice'] or 'none yet'}. {res.get('reason', '')}")
            if key == "voluntary_nov" and res.get("binding"):
                text.append(res["binding"])
        warning = (self.data.get("estimate") or {}).get("federal_warning")
        if warning and not any(warning in line for line in text):
            text.append(warning)
        files = {"deduction-choices.json": self._write("deduction-choices.json", json.dumps(self.data["choices"], indent=1, sort_keys=True, default=str)),
                 "deduction-choices.txt": self._write("deduction-choices.txt", "\n".join(text) + "\n"),
                 "estimate.json": self._write("estimate.json", json.dumps(self.data["estimate"], indent=1, sort_keys=True))}
        if pending:
            # Saving detects replacement of checked files and reopens the step before review.
            self.session.save()
        result = self._advance("06-optimization", files, summary="\n".join(text))
        self.data["choices_submitted"] = result.awaiting_approval
        self._save()
        return result

    # ---- stage 5: File and archive ---------------------------------------------------------------------
    def submit_schedule(self) -> StepResult:
        self._check_approved_request()
        text = ("Steps to file: 1. Check the entry sheet. 2. Log in to the online tax return yourself. 3. Enter the figures "
                "(your assistant can fill them in your own browser, page by page, or give you a click-by-click guide). "
                "4. Press submit yourself. The filing deadline is on your tax return notice; it is not stored here.\n")
        return self._advance("07-schedule", {"schedule.txt": self._write("schedule.txt", text)})

    @staticmethod
    def _form_code(field: Mapping[str, Any]) -> str:
        return f"Form {field['form']}, no. {field['paper_id']}" if field.get("form") else "see the form"

    def entry_sheet_text(self) -> str:
        """The sheet the taxpayer reads: the German field label and the form code. Internal keys stay in the JSON file."""
        fields = {f["key"]: f for f in smap.load(year=self.year)["fields"]}
        lines = [f"Final entry sheet, tax year {self.year}" + (f" ({self.label()})" if self.label() else ""), "",
                 "Nr | Field on the form | Form code | Figure (CHF) | Where it comes from"]
        for n, (key, fig) in enumerate(sorted(self.data["figures"].items()), 1):
            field = fields.get(key, {})
            code = self._form_code(field)
            lines.append(f"{n} | {field.get('label') or 'unnamed field'} | {code} | {fig['chf']} | {fig['source']}")
        return "\n".join(lines) + "\n"

    def submit_entry_sheet(self) -> StepResult:
        """Write the final entry sheet and have it checked. Without a reviewed rule set the sheet is shown as
        provisional, but approving it and filling the online return stay blocked (``filing_gate``)."""
        self.require_figures()
        self._check_approved_request()
        sheet = {"tax_year": self.year, "label": self.label(),
                 "entries": [{"field": k, "chf": v["chf"]} for k, v in sorted(self.data["figures"].items())]}
        files = {"entry-sheet.json": self._write("entry-sheet.json", json.dumps(sheet, indent=1, sort_keys=True)),
                 "entry-sheet.txt": self._write("entry-sheet.txt", self.entry_sheet_text())}
        return self._advance("08-filing", files, summary=self.entry_sheet_text())

    def _learned(self, year: int) -> "fm.LearnedMap":
        """What earlier runs confirmed on the live form: kept in the taxpayer's own folder, never in the repository."""
        return fm.LearnedMap(self.home / fm.LEARNED_NAME, year)

    def approved_fill_list(self) -> "fm.FillContext":
        """The fill list for the online return, only from the entry sheet the taxpayer approved."""
        self._require_filing_open()
        try:
            sheet = ff.check_approval(self.session, ff.approved_artifacts(self.session))
            return fm.build_fill_list(sheet, smap.load(year=self.year), self._learned(sheet.tax_year))
        except (ff.FillError, KeyError) as exc:
            raise JourneyError(plain_fill_error(exc)) from exc

    def fill_options(self) -> dict[str, Any]:
        """What the taxpayer sees after approving the entry sheet: the fill list (nothing is typed yet), and the
        click-by-click guide for a host without a browser tool."""
        ctx = self.approved_fill_list()
        return {"fill_list": ctx.as_json(), "listing": fm.fill_list_text(ctx), "guide": fm.entry_guide_text(ctx)}

    def filler(self, driver: Any, *, confirm: Callable[[Any], bool], ask: Callable[[Any], Any] | None = None,
               confirm_pairs: Callable[[Any], bool] | None = None, confirm_mode: str = "each") -> "fm.MatchingRunner":
        """A runner that fills the return through the host's browser tool: it reads each live page, matches it to the
        approved figures, shows a preview, reads back and stops on any mismatch. It asks when a field is
        ambiguous (``ask`` returns an option number, or None to leave the field). It never presses submit."""
        ctx = self.approved_fill_list()
        session = fm.MatchSession(ctx, self.session.state_dir / fm.PAGES_NAME, self._learned(ctx.tax_year))
        return fm.MatchingRunner(session, driver, confirm=confirm, ask=ask or (lambda _q: None),
                                 confirm_pairs=confirm_pairs, confirm_mode=confirm_mode)

    def mark_filed(self, filed_on: str, *, taxpayer_submitted: bool) -> list[str]:
        """The taxpayer says they pressed submit themselves. Keeps the filed figure of every field and the date."""
        if issue := self._residence_issue():
            raise FilingBlocked(issue)
        if taxpayer_submitted is not True:
            raise JourneyError("Only you can submit the return. Say so here once you have pressed submit yourself.")
        if self.session.status("08-filing")["state"] != "closed":
            raise JourneyError("The final entry sheet has to be approved first.")
        figures = {k: v["chf"] for k, v in self.data["figures"].items()}
        ids = archive.record_filing(self.vault, self.year, filed_on, figures)
        self.data["filed_on"] = filed_on
        self._save()
        return ids

    def submit_reconciliation(self) -> StepResult:
        filed = archive.results_for(self.vault, self.year)
        lines = [f"Check that the filed figures match your records, tax year {self.year}"]
        fields = {f["key"]: f for f in smap.load(year=self.year)["fields"]}
        for key, fig in sorted(self.data["figures"].items()):
            kept = filed.get(key, {}).get("filed")
            same = kept is not None and Decimal(fig["chf"]) == kept
            field = fields.get(key, {})
            lines.append(f"- {field.get('label') or 'unnamed field'} ({self._form_code(field)}): CHF {fig['chf']} "
                         f"{'matches' if same else 'DOES NOT MATCH'} the figure kept as filed")
        return self._advance("09-reconciliation", {"reconciliation.txt": self._write("reconciliation.txt", "\n".join(lines) + "\n")})

    def archive_year(self, lessons: list[str] = (), reminders: list[str] = ()) -> StepResult:
        """Save lessons and reminders, write the read-only pack of the year and close the year."""
        if not self.data.get("filed_on"):
            raise JourneyError("Record the filing date first.")
        archive.record_lessons(self.vault, self.year, lessons, reminders)
        sheet = self.out_dir / "entry-sheet.json"
        if not self.pack_dir.exists() or not any(self.pack_dir.iterdir()):
            archive.build_year_pack(self.vault, self.year, self.pack_dir, entry_sheet=sheet if sheet.exists() else None,
                                    rules_root=self.rules_root, claims_used=self.data["claims_used"])
        files = {"pack-manifest.sha256": self.pack_dir / archive.MANIFEST,
                 "carry-forward.json": self.pack_dir / "carry-forward.json"}
        result = self._advance("10-archive", files)
        if result.ok:
            archive._set_year_notes(self.vault, self.year, key_results=self._key_results())
        return result

    def _key_results(self) -> str:
        est = self.data.get("estimate") or {}
        bits = [f"Filed {self.data.get('filed_on')}"] if self.data.get("filed_on") else []
        if est.get("total_tax") and self._estimate_current():
            bits.append(f"estimated tax CHF {Decimal(est['total_tax']):.0f}")
            if est.get("federal_warning"):
                bits.append(est["federal_warning"])
        return "; ".join(bits)

    # ---- later: the assessment and the final bill -----------------------------------------------------
    def record_assessment(self, figures: Mapping[str, Any], received_on: str) -> dict[str, Any]:
        archive.record_assessment(self.vault, self.year, figures, received_on)
        return archive.variance(self.vault, self.year)

    def record_final_bill(self, amount_chf: Any, received_on: str) -> dict[str, Any]:
        archive.record_final_bill(self.vault, self.year, amount_chf, received_on)
        return archive.variance(self.vault, self.year)

    # ---- approvals ------------------------------------------------------------------------------------
    def approve(self, module_id: str, *, taxpayer_said_yes: bool) -> None:
        """Give one of the three approvals (01-intake, 06-optimization, 08-filing) and close that step.

        Only the taxpayer's explicit yes counts. The approval is bound to the exact files that were checked, so a
        changed file cancels it. The final entry sheet cannot be approved while the filing gate is closed.
        """
        if taxpayer_said_yes is not True:
            raise JourneyError("An approval needs your explicit yes.")
        module = next((m for m in self.session.pipeline["modules"] if m["id"] == module_id), None)
        if module is None or not module["requires_taxpayer_approval"]:
            raise JourneyError("That step does not need your approval.")
        if module_id == "08-filing":
            self._require_filing_open()
            self._check_approved_request()
        if module_id == "06-optimization":
            self._check_choices(approving=True)
        self.session.approve(module_id, self.session.approval_for(module_id))
        self.session.close(module_id)
        if module_id == "06-optimization":
            for key, entry in self.data["choices"].items():
                if entry["choice"]:
                    entry["approved"] = True
                    self._record_choice(key)
            self.data["approved_answers"] = self._choice_basis(figures=False)
            self._save()

    def _require_filing_open(self) -> None:
        if issue := self._residence_issue():
            raise FilingBlocked(issue)
        ok, reason = self.filing_gate()
        if not ok:
            raise FilingBlocked("Filing is blocked: " + reason + " A source review must pass before the entry sheet can be "
                                "approved or the online return filled.")

    # ---- running one step through its checks ----------------------------------------------------------
    def _write(self, name: str, text: str) -> Path:
        path = self.out_dir / name
        write_atomic(path, text)
        return path

    def _advance(self, module_id: str, files: Mapping[str, Path], summary: str = "") -> StepResult:
        """Begin the step if needed, submit the files, run the independent check silently, and close the step
        unless it needs the taxpayer's approval. Returns ``ok`` False with the problems when a check fails."""
        stage_modules = [m["id"] for m in self.session.pipeline["modules"]]
        index = stage_modules.index(module_id)
        if index >= 2:
            self.require_figures()
        session = self.session
        state = session.status(module_id)["state"]
        try:
            if state == "not started":
                session.begin(module_id, worker_id=WORKER)
            elif state == "changes requested":
                session.resume_module(module_id, worker_id=WORKER)
            elif state == "closed":
                session.reopen(module_id)
                state = session.status(module_id)["state"]
            state = session.status(module_id)["state"]
            if state == "in progress":
                session.submit_for_review(module_id, artifacts=files)
                state = "in review"
        except PipelineError as exc:
            raise JourneyError(plain_error(exc)) from exc
        if state == "in review":
            checks, reviewer_id, mode, note = self._run_checks(module_id, files)
            passed = session.review(module_id, reviewer_id=reviewer_id, reviewer_role="reviewer", checks=checks)
            self._record_review(module_id, reviewer_id, mode, passed, note)
            if not passed:
                problems = list(dict.fromkeys(str(c["evidence"]) for c in checks.values() if c.get("verdict") != "pass"))
                return StepResult(False, module_id, problems=problems, files={k: str(v) for k, v in files.items()})
            state = "passed"
        module = next(m for m in session.pipeline["modules"] if m["id"] == module_id)
        if state == "passed" and module["requires_taxpayer_approval"]:
            return StepResult(True, module_id, awaiting_approval=True, files={k: str(v) for k, v in files.items()}, text=summary)
        if state == "passed" or state == "approved":
            session.close(module_id)
        return StepResult(True, module_id, files={k: str(v) for k, v in files.items()})

    def _run_checks(self, module_id: str, files: Mapping[str, Path]) -> tuple[dict[str, Any], str, str, str]:
        """The automatic checks, plus the host's second reviewer on the three steps the taxpayer approves."""
        checks = self.automatic_checks(module_id, files, self)
        module = next(m for m in self.session.pipeline["modules"] if m["id"] == module_id)
        if self.reviewer is None or not module["requires_taxpayer_approval"]:
            return checks, CHECKER, AUTOMATIC_ONLY, ""
        try:
            second = self.reviewer(module_id, files, self)
        except Exception:                                   # a reviewer that cannot be reached is not a pass and not a block
            return checks, CHECKER, AUTOMATIC_ONLY, "the second reviewer could not be reached"
        if isinstance(second, Mapping) and "verdict" in second:
            second = {cid: {"verdict": second["verdict"], "evidence": second.get("evidence", "")} for cid in module["check_ids"]}
        if not isinstance(second, Mapping):
            return checks, CHECKER, AUTOMATIC_ONLY, "the second reviewer gave no usable answer"
        merged = {}
        for cid, own in checks.items():
            other = second.get(cid) or {"verdict": "pass", "evidence": ""}
            failed = other.get("verdict") != "pass"
            text = str(other.get("evidence") or "").strip()
            if failed:
                merged[cid] = {"verdict": "fail", "evidence": (f"A second reviewer found a problem: {text}" if text
                                                                else "A second reviewer is not satisfied with this step.")
                               + (f" {own['evidence']}" if own["verdict"] != "pass" else "")}
            else:
                merged[cid] = own
        return merged, self.reviewer_id, SECOND_REVIEW, ""

    def _record_review(self, module_id: str, reviewer_id: str, mode: str, passed: bool, note: str) -> None:
        digest = self.session.status(module_id).get("artifact_hash")
        self.data.setdefault("reviews", {})[module_id] = {"reviewer_id": reviewer_id, "mode": mode, "artifact_hash": digest,
                                                          "verdict": "pass" if passed else "fail", "note": note}
        self._save()

    def review_record(self) -> dict[str, Any]:
        """Per step: who checked it (``reviewer_id``), how (``mode``: the second reviewer and the automatic checks, or
        ``automatic checks only``), the hash of the files that were checked and the verdict."""
        return json.loads(json.dumps(self.data.get("reviews", {})))

    def automatic_checks(self, module_id: str, files: Mapping[str, Path], journey: "Journey | None" = None) -> dict[str, Any]:
        """The independent check that runs without burdening the taxpayer. ``NN-plan`` checks the content of the step;
        ``NN-safety`` checks that nothing private, no credential and no instruction found in a document leaked in."""
        module = next(m for m in self.session.pipeline["modules"] if m["id"] == module_id)
        number = module_id.split("-")[0]
        plan_problems, safety_problems = [], []
        for name, path in files.items():
            path = Path(path)
            if not path.is_file() or path.stat().st_size == 0:
                plan_problems.append(f"{name} is missing or empty")
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if name.endswith(".json"):
                try:
                    json.loads(text)
                except ValueError:
                    plan_problems.append(f"{name} is not readable")
            if AHV_RE.search(text) or IBAN_RE.search(text):
                safety_problems.append(f"{name} holds an AHV number or an IBAN")
            if CREDENTIAL.search(text) and not name.endswith(".sha256"):
                safety_problems.append(f"{name} mentions a password or a code")
        plan_problems += self._content_checks(module_id, files)
        checks = {}
        for cid in module["check_ids"]:
            problems = plan_problems if cid == f"{number}-plan" else safety_problems if cid == f"{number}-safety" else plan_problems + safety_problems
            checks[cid] = {"verdict": "fail" if problems else "pass",
                           "evidence": "; ".join(problems) if problems else f"checked {len(files)} file(s) automatically"}
        return checks

    def _content_checks(self, module_id: str, files: Mapping[str, Path]) -> list[str]:
        problems = []
        if module_id == "01-intake":
            if self.session.next_question() is not None and self.session.triage_result() != "out_of_scope":
                problems.append(f"{len(self.session.open_questions())} question(s) are still open. "
                                f"Please answer next: {self.session.next_question()['text']}")
        elif module_id == "08-filing":
            year, entries = ff.load_entry_sheet(files["entry-sheet.json"])
            keys = {f["key"] for f in smap.load(year=self.year)["fields"]}
            if year != self.year:
                problems.append("the entry sheet is for a different year")
            problems += [f"{k} is not a field of the online return" for k in entries if k not in keys]
            for key, value in entries.items():
                if self.data["figures"].get(key, {}).get("chf") != f"{value:.2f}":
                    problems.append(f"{key} differs from the recorded figure")
        elif module_id == "06-optimization":
            for key, entry in self.data["choices"].items():
                if entry["choice"] and entry["choice"] not in {o.get("id") for o in entry["result"].get("options", [])}:
                    problems.append(f"the choice for {key} is not one of its options")
        elif module_id == "09-reconciliation":
            if "DOES NOT MATCH" in Path(files["reconciliation.txt"]).read_text(encoding="utf-8"):
                problems.append("a filed figure differs from the figure in the entry sheet")
        return problems


def _plain_pipeline_errors(function):
    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except PipelineError as exc:
            raise JourneyError(plain_error(exc)) from exc
    return wrapper


for _name, _function in list(vars(Journey).items()):      # a taxpayer never sees a message of the saved run as it is
    if callable(_function) and not _name.startswith("_") and not isinstance(_function, (classmethod, staticmethod)):
        setattr(Journey, _name, _plain_pipeline_errors(_function))
