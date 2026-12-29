"""G12: a fictional household runs 2025 from first start to archive on the local backend, with an interruption in
the middle, then rolls over into a synthetic 2026 (pack missing first, then candidate). A second, shorter case is a
household taxed at source over CHF 120,000. The same 2025 journey also runs against the fake Notion connector.
Fictional data only."""
from __future__ import annotations

import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import archive  # noqa: E402
from tools import screen_map as smap  # noqa: E402
from tools import year_pack  # noqa: E402
from tools.journey import FilingBlocked, Journey, JourneyError, PackNotReady  # noqa: E402
from tools.mock_online_form import MockLiveForm  # noqa: E402
from tools.storage import Consent, LocalBackend  # noqa: E402
from tools.storage.fake_notion import FakeNotion  # noqa: E402
from tools.storage.consent import LocalOnlyStore  # noqa: E402

# Synthetic identifiers with deliberately invalid checksums for the storage tests.
AHV = ".".join(["756", "0" * 4, "0" * 4, "00"])
IBAN = "CH00 " + "0000 " * 3 + "1234 5"
DOC_SECRET = "FICTIONAL-DOCUMENT-CONTENT-DO-NOT-UPLOAD"
MAP = smap.load(year=2025)

ANSWERS = {
    "has_prior_return": True, "has_carry_forward": False, "carry_forward_review": "No carry-forward items.",
    "prior_year_changes": "Nothing changed.",
    "household_members": ["Alex Muster (fictional)", "Sam Muster (fictional)", "Mia Muster (fictional)"],
    "civil_status_dec31": "married", "married_during_year": False, "children": True,
    "children_details": ["Mia Muster (fictional)"], "childcare": False, "supported_persons": False,
    "date_of_birth": "01.01.1980", "ahv_number": AHV, "nationality": "Switzerland",
    "residence_permit": "swiss_citizen", "church_membership": True, "confession": "reformed",
    "refund_iban": IBAN, "resident_canton": "ZH", "municipality_dec31": "Zürich",
    "residence_address": "Beispielweg 1, Zürich", "moved_during_year": False, "cross_border_move": False,
    "home_tenure": "rented", "rooms": 4, "employed": True, "employer_name": "Acme AG (fictional)",
    "employers_periods": ["Acme AG (fictional): 1 January to 31 December"],
    "gross_salary": [{"employer": "Acme AG (fictional)", "chf": 100000}], "commute": True,
    "commute_details": "Train, 20 km", "work_meals": False, "home_office": False, "education": False,
    "quellensteuer": False, "accounts": True, "account_details": ["Main account", "Old savings account"],
    "joint_or_coowned": False, "foreign_accounts": False, "crypto": False, "pension_accounts": True,
    "vehicles": False, "owned_property": False, "loans_given": False, "debts": False, "health_premiums": True,
    "health_insurer": "Health insurer (fictional)", "medical_costs": False, "premium_reductions": False,
    "pillar_3a": True, "pillar_3a_provider": "Pillar 3a provider (fictional)",
    "pension_fund_name": "Pension fund (fictional)", "pillar_2_buyin": False, "pension_withdrawal": False,
    "donations": False, "alimony": False, "side_income": False, "self_employment": False,
    "active_business_owner": False, "rental_income": False, "inheritance_gift": False,
    "other_changes": "Nothing.",
}
TRIAGE = {"t_canton": "yes", "t_self_employed": "no", "t_household": "couple_children", "t_property": "no",
          "t_securities_abroad": "none", "t_home_office_commute": "commute", "t_withheld": "no",
          "t_permit": "swiss", "t_arrival_departure": "no"}
ENTRIES = {  # form field -> (CHF, where it comes from)
    "income.employment.person1": ("60000.00", "salary certificate, page 1, line 1"),
    "income.total": ("60200.00", "calculated by the form"),
    "professional.other_flat.person1": ("2000.00", "flat amount"),
    "professional.total.person1": ("2000.00", "calculated by the form"),
    "deduction.professional.person1": ("2000.00", "calculated by the form"),
    "insurance.health": ("1200.40", "premium statement, page 1"),
    "insurance.savings_interest": ("200.00", "bank statement, page 2"),
    "insurance.eligible_total": ("1400.00", "calculated by the form"),
    "securities.tax_value": ("10338.00", "bank statement of 31 December, page 3"),
}
CALCULATED = {"deduction.professional.person1": "2'000", "professional.total.person1": "2'000",
              "insurance.eligible_total": "1'400", "income.total": "60'200"}


def consent(backend="local", **choices):
    c = Consent(backend=backend, understood=True)
    for kind, default in (("ahv", "masked"), ("iban", "local_only"), ("policy", "store")):
        c.choose(kind, choices.get(kind, default))
    return c


from pack_helpers import candidate_pack  # noqa: E402


def reviewed_rules_root(folder: Path) -> Path:
    """A byte-for-byte copy of the shipped 2025 pack (reviewed, with its recorded receipt), so a test can add a 2026 pack
    next to it or damage a file without touching the shipped rules. No review is faked."""
    shutil.copytree(ROOT / "rules" / "2025", folder / "rules" / "2025")
    return folder / "rules"


def add_2026(rules_root: Path, status: str) -> None:
    """The synthetic 2026 pack of the fixtures with the given status (``missing`` means no folder at all)."""
    target = rules_root / "2026"
    if target.exists():
        shutil.rmtree(target)
    if status == "missing":
        return
    shutil.copytree(ROOT / "tests" / "fixtures" / "year-packs" / "rules" / "2026", target)
    manifest = json.loads((target / "pack.json").read_text(encoding="utf-8"))
    manifest["status"] = status
    (target / "pack.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")


class Recorder:
    """A browser stand-in that records every call, so a test can prove what was never done."""

    def __init__(self, form):
        self.form, self.calls = form, []

    def __getattr__(self, name):
        attr = getattr(self.form, name)
        if not callable(attr):
            return attr

        def call(*args, **kwargs):
            self.calls.append(name)
            return attr(*args, **kwargs)
        return call


def answer_all(journey: Journey, given=ANSWERS, limit=None) -> int:
    n = 0
    while (question := journey.next_question()) is not None and (limit is None or n < limit):
        journey.answer(question["id"], given[question["id"]])
        n += 1
    return n


class JourneyCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="tax-e2e-")
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.home = self.tmp / "profile"
        self.rules = reviewed_rules_root(self.tmp)

    def open(self, year=2025, **kw):
        kw.setdefault("run_kind", "synthetic")
        kw.setdefault("rules_root", self.rules)
        return Journey.open(self.home, year, **kw)

    def doc_file(self, name):
        path = self.tmp / "documents" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(DOC_SECRET + " " + name, encoding="utf-8")
        return str(path)

    def gather_documents(self, journey):
        for doc in journey.session.required_documents():
            journey.set_document(doc["document_id"], "received", kept_locally_at=self.doc_file(doc["document_id"] + ".pdf"))

    def run_2025(self, c, *, connector=None, notion_options=None, interrupt=True):
        """First start to archive. Returns the journey after archiving."""
        j = self.open(2025, consent=c, connector=connector, notion_options=notion_options)
        self.assertEqual(j.mode, "full")
        self.assertEqual(j.card()["step"], 1)
        self.assertIsNone(j.confirmation())                      # a first year has nothing to confirm
        j.triage(TRIAGE)
        self.assertEqual(j.session.triage_result(), "standard")
        asked = []
        asked.append(answer_all(j, limit=12))
        card_before = j.card()
        if interrupt:                                            # close everything, come back later
            del j
            j = self.open(2025, connector=connector, notion_options=notion_options)
            self.assertEqual(j.card(), card_before)
        first_next = j.next_question()["id"]
        self.assertNotIn(first_next, j.session.answers)         # nothing answered is asked again
        answer_all(j)
        r = j.submit_intake()
        self.assertTrue(r.ok, r.problems)
        self.assertTrue(r.awaiting_approval)
        with self.assertRaises(JourneyError):                    # gate 1: nothing proceeds without the approval
            j.submit_documents()
        with self.assertRaises(JourneyError):
            j.approve("01-intake", taxpayer_said_yes=False)
        j.approve("01-intake", taxpayer_said_yes=True)
        self.gather_documents(j)
        self.assertTrue(j.submit_documents().ok)
        if interrupt:
            del j
            j = self.open(2025, connector=connector, notion_options=notion_options)
            self.assertEqual(j.card()["stage_number"], 3)
        for key, (chf, source) in ENTRIES.items():
            j.record_figure(key, chf, source)
        results = j.submit_numbers()
        self.assertEqual([r.ok for r in results], [True, True, True], [r.problems for r in results])
        on = {c["comparison"] for c in j.comparisons() if c["switch"] == "on"}
        self.assertTrue({"professional_expenses", "commute", "two_earner", "asset_management"} <= on)
        pro = j.run_choice("professional_expenses", {"net_salary": 95000, "actual_other_costs": 4500}, taxable_income=80000)
        self.assertEqual(pro["recommendation"], "actual")
        com = j.run_choice("commute", {"public_transport_cost": 1200}, taxable_income=80000)
        self.assertIn(com["status"], ("ok", "partial"))
        j.choose("professional_expenses", "actual")
        j.choose("commute", "public_transport")
        est = j.estimate(80000, children_federal=1)
        self.assertIsNotNone(est["total_tax"])
        r = j.submit_choices()
        self.assertTrue(r.ok and r.awaiting_approval, r.problems)
        with self.assertRaises(JourneyError):                    # gate 2
            j.submit_schedule()
        j.approve("06-optimization", taxpayer_said_yes=True)
        self.assertTrue(j.submit_schedule().ok)
        r = j.submit_entry_sheet()
        self.assertTrue(r.ok and r.awaiting_approval, r.problems)
        sheet_text = Path(r.files["entry-sheet.txt"]).read_text(encoding="utf-8")
        self.assertIn("Haupterwerb Person 1", sheet_text)                # the German label and the form code are shown
        self.assertIn("Form 300, no. 100", sheet_text)
        for key in ENTRIES:
            self.assertNotIn(key, sheet_text)                            # internal keys stay in the machine-readable file
        self.assertIn("income.employment.person1", Path(r.files["entry-sheet.json"]).read_text(encoding="utf-8"))
        with self.assertRaises(JourneyError):                    # gate 3: no plan before the approval
            j.approved_fill_list()
        j.approve("08-filing", taxpayer_said_yes=True)
        return j

    def fill_and_file(self, j):
        mock = MockLiveForm.from_map(MAP, calculated=CALCULATED)
        rec = Recorder(mock)
        result = j.filler(rec, confirm=lambda _x: True, confirm_pairs=lambda _p: True).run()
        self.assertEqual(result.status, "completed", result.message)
        self.assertFalse({"press_submit", "upload", "type_credential"} & set(rec.calls))
        self.assertFalse(mock.submit_pressed or mock.uploads or mock.credential_requests)
        self.assertIn("submit it yourself", result.message)
        with self.assertRaises(JourneyError):
            j.mark_filed("2026-03-15", taxpayer_submitted=False)
        j.mark_filed("2026-03-15", taxpayer_submitted=True)
        self.assertTrue(j.submit_reconciliation().ok)
        res = j.archive_year(lessons=["Ask the bank for the year-end statement in January."],
                             reminders=["Order the salary certificate before 31 January."])
        self.assertTrue(res.ok, res.problems)
        return mock


class TwentyTwentyFiveTests(JourneyCase):
    def test_first_start_to_archive_with_interruption_then_2026(self):
        c = consent()
        j = self.run_2025(c)
        self.assertEqual(j.vault.__class__, LocalBackend)
        self.fill_and_file(j)

        card = j.card()
        self.assertEqual(card["status"], "complete")
        self.assertEqual((card["step"], card["total_steps"]), (10, 10))
        # G10: what the vault holds for the year
        results = archive.results_for(j.vault, 2025)
        self.assertEqual(results["insurance.health"]["filed"], Decimal("1200.40"))
        self.assertIn("total_tax", results)
        choices = {d["topic"]: d for d in j.vault.query("deductions", tax_year=2025)}
        self.assertEqual(len(choices), 2)
        self.assertTrue(all(d["approved"] and d["choice"] for d in choices.values()))
        year_row = j.vault.get("tax_years", "2025")
        self.assertEqual(year_row["filed_on"], "2026-03-15")
        self.assertIn("salary certificate", year_row["reminders"])
        self.assertEqual(year_row["status"], "complete")
        # the read-only pack
        pack = j.pack_dir
        self.assertEqual(archive.verify_year_pack(pack), [])
        self.assertTrue(archive.is_read_only(pack))
        with self.assertRaises(PermissionError):
            (pack / "choices.json").write_text("changed", encoding="utf-8")
        listed = (pack / "documents.json").read_text(encoding="utf-8")
        self.assertIn("kept_locally_at", listed)
        self.assertEqual(list(pack.rglob("*.pdf")), [])         # originals are referenced, never copied
        # months later: the assessment and the final bill
        later = self.open(2025)
        v = later.record_assessment({"insurance.health": "1200.40", "total_tax": "9100.00"}, "2026-08-01")
        self.assertTrue(any(r["field"] == "total_tax" for r in v["rows"]))
        v = later.record_final_bill("9050.00", "2026-09-01")
        row = next(r for r in v["rows"] if r["field"] == "total_tax")
        self.assertEqual(row["assessment_vs_filed"], None)
        self.assertEqual(row["final_vs_assessment"], Decimal("-50"))
        self.assertEqual(archive.results_for(later.vault, 2025)["insurance.health"]["filed"], Decimal("1200.40"))
        del later, j

        self.rollover_2026()

    def rollover_2026(self):
        # ---- 2026, pack missing: collect and confirm only
        j26 = self.open(2026)
        self.assertEqual(j26.mode, "collect_only")
        sheet = j26.confirmation()
        self.assertIsNotNone(sheet)
        item_rows = [r for r in sheet["rows"] if r["row_type"] == "item"]
        answer_rows = [r for r in sheet["rows"] if r["row_type"] == "answer"]
        self.assertTrue(item_rows and answer_rows)
        old_home = next(r for r in item_rows if r["label"].startswith("Beispielweg"))
        for r in sheet["rows"]:
            r["still_correct"] = True                              # stable facts are pre-filled, the taxpayer confirms
        old_home["changed"] = {"label": "Neuweg 5, Zürich"}      # one changed address
        closed = next(r for r in item_rows if r["label"] == "Old savings account")
        closed["ended"], closed["still_correct"] = True, False   # one closed account
        done = j26.confirm(sheet)
        self.assertIn(old_home["item_id"], done["changed"])
        self.assertIn(closed["item_id"], done["ended"])
        vault = j26.vault
        versions = vault.master_versions(old_home["item_id"])
        self.assertEqual([v["label"] for v in versions], ["Beispielweg 1, Zürich", "Neuweg 5, Zürich"])  # old kept
        self.assertEqual(vault.master_versions(closed["item_id"])[-1]["ended_year"], 2026)             # ended, not deleted
        self.assertEqual(vault.master_data_for_year(2026) and
                         [i for i in vault.master_data_for_year(2026) if i["item_id"] == closed["item_id"]][0]["ended_year"], 2026)
        # stable facts are pre-filled, none is carried silently, events are asked in the checklist
        loaded = done["loaded_into_run"]
        self.assertGreaterEqual(len(loaded), 20)
        self.assertEqual(done["prefill"]["reusable_ratio"], 1.0, done["prefill"]["groups"]["reusable_not_on_file"])
        for qid in loaded:
            self.assertIn(j26.session.answers[qid]["origin"], ("carried and confirmed", "changed"))
        self.assertEqual(j26.session.answers["residence_address"]["value"], "Neuweg 5, Zürich")
        self.assertEqual(j26.session.answers["residence_address"]["origin"], "changed")
        self.assertEqual(j26.session.answers["account_details"]["value"], ["Main account"])
        events = j26.events()
        event_ids = set(events["question_ids"])
        self.assertTrue(events["heading"].startswith("What happened in 2026?"))
        self.assertFalse(event_ids & set(loaded))                # events are never carried
        j26.apply_events([])                                     # nothing ticked means no
        self.assertTrue(all(j26.session.answers[q]["value"] is False for q in event_ids))
        note = j26.carry_forward_note()
        self.assertIn("Order the salary certificate before 31 January.", note["reminders"])
        # documents: recurring ones are pre-listed from last year
        listed = j26.checklist()
        recurring = [i for i in listed["items"] if i["from_last_year"]]
        self.assertTrue(recurring, "recurring documents are pre-listed from 2025")
        self.assertTrue(all(i["status"] == "pending" for i in recurring))
        # nothing beyond collecting and confirming
        with self.assertRaises(PackNotReady):
            j26.record_figure("insurance.health", "100", "x")
        with self.assertRaises(PackNotReady):
            j26.estimate(50000)
        self.assertIn("not available yet", j26.card()["pack_note"])
        # 2025 stays readable from the 2026 session
        self.assertEqual(archive.results_for(vault, 2025)["insurance.health"]["filed"], Decimal("1200.40"))
        self.assertEqual(vault.get("tax_years", "2025")["filed_on"], "2026-03-15")
        self.assertTrue(vault.query("answers", tax_year=2025))
        del j26

        # ---- 2026, pack now a candidate: provisional figures, filing blocked
        add_2026(self.rules, "candidate")
        j = self.open(2026)
        self.assertEqual(j.mode, "provisional")
        self.assertIn("PROVISIONAL", j.label())
        ok, why = j.filing_gate()
        self.assertFalse(ok)
        self.assertIn("independent source review", why)
        self.assertEqual(j.card()["step"], 1)                    # the saved 2026 run came back as it was
        self.assertTrue(j.session.answers["residence_address"]["value"].startswith("Neuweg"))

    def test_candidate_pack_blocks_the_filing_gate_but_not_the_work(self):
        shutil.rmtree(self.rules / "2025")
        candidate_pack(self.rules)                              # the pack as it stood before its review was recorded
        real = Journey.open(self.home, 2025, consent=consent(), run_kind="synthetic", rules_root=self.rules)
        self.assertEqual(real.mode, "provisional")
        self.assertIn("PROVISIONAL", real.label())
        ok, why = real.filing_gate()
        self.assertFalse(ok)
        for key, (chf, source) in ENTRIES.items():
            real.record_figure(key, chf, source)
        real.triage(TRIAGE)
        answer_all(real)
        r = real.submit_intake()
        self.assertTrue(r.awaiting_approval, r.problems)
        real.approve("01-intake", taxpayer_said_yes=True)
        for doc in real.session.required_documents():
            real.set_document(doc["document_id"], "received")
        real.submit_documents()
        self.assertTrue(all(r.ok for r in real.submit_numbers()))
        real.run_choice("professional_expenses", {"net_salary": 95000, "actual_other_costs": 4500}, taxable_income=80000)
        real.choose("professional_expenses", "actual")
        self.assertIn("PROVISIONAL", real.estimate(80000)["label"])
        real.submit_choices()
        real.approve("06-optimization", taxpayer_said_yes=True)
        real.submit_schedule()
        sheet = real.submit_entry_sheet()
        self.assertTrue(sheet.awaiting_approval)
        self.assertIn("PROVISIONAL", Path(sheet.files["entry-sheet.txt"]).read_text(encoding="utf-8"))
        with self.assertRaises(FilingBlocked):
            real.approve("08-filing", taxpayer_said_yes=True)
        with self.assertRaises(FilingBlocked):
            real.approved_fill_list()
        self.assertNotEqual(real.card()["status"], "complete")


class SecondReviewerTests(JourneyCase):
    """The host's second reviewer pass, wired through the documented entry point (``Journey.open(reviewer=...)``)."""

    def setUp(self):
        super().setUp()
        self.seen = []
        self.fail_step = None

    def reviewer(self, step, files, journey):
        self.seen.append((step, sorted(files)))
        if step == self.fail_step:
            return {"verdict": "fail", "evidence": "the summary says two employers but only one is listed"}
        return {"verdict": "pass", "evidence": "read the files and found nothing wrong"}

    def open(self, year=2025, **kw):
        if getattr(self, "use_reviewer", True):
            kw.setdefault("reviewer", self.reviewer)
        return super().open(year, **kw)

    def test_a_passing_second_reviewer_is_recorded_and_stays_silent(self):
        j = self.run_2025(consent())
        self.assertEqual([s for s, _ in self.seen], ["01-intake", "06-optimization", "08-filing"])   # only the approval steps
        record = j.review_record()
        for step in ("01-intake", "06-optimization", "08-filing"):
            self.assertEqual((record[step]["mode"], record[step]["verdict"], record[step]["reviewer_id"]),
                             ("second reviewer and automatic checks", "pass", "independent-reviewer"))
            self.assertEqual(record[step]["artifact_hash"], j.session.status(step)["artifact_hash"])    # what was reviewed
        for step in ("02-documents", "03-extraction"):
            self.assertNotEqual(record.get(step, {}).get("mode"), "second reviewer and automatic checks")

    def test_a_failing_second_reviewer_is_shown_in_plain_words_and_blocks_the_approval(self):
        self.fail_step = "01-intake"
        j = self.open(2025, consent=consent())
        j.triage(TRIAGE)
        answer_all(j)
        r = j.submit_intake()
        self.assertFalse(r.ok)
        self.assertFalse(r.awaiting_approval)
        self.assertEqual(len(r.problems), 1)
        self.assertIn("A second reviewer found a problem: the summary says two employers", r.problems[0])
        self.assertNotRegex(" ".join(r.problems), r"01-intake|artifact|module|ledger")
        with self.assertRaises(JourneyError):
            j.approve("01-intake", taxpayer_said_yes=True)
        self.assertEqual(j.review_record()["01-intake"]["verdict"], "fail")
        self.fail_step = None                                      # fixed: the next pass is silent and the step can be approved
        r = j.submit_intake()
        self.assertTrue(r.ok and r.awaiting_approval and not r.problems)

    def test_without_a_reviewer_the_record_says_automatic_checks_only(self):
        self.use_reviewer = False
        j = self.open(2025, consent=consent())
        j.triage(TRIAGE)
        answer_all(j)
        self.assertTrue(j.submit_intake().ok)
        self.assertEqual(j.review_record()["01-intake"]["mode"], "automatic checks only")
        self.assertEqual(self.seen, [])

    def test_a_reviewer_that_cannot_be_reached_is_recorded_not_trusted(self):
        def broken(step, files, journey):
            raise RuntimeError("no session")
        j = self.open(2025, consent=consent(), reviewer=broken)
        j.triage(TRIAGE)
        answer_all(j)
        self.assertTrue(j.submit_intake().ok)
        record = j.review_record()["01-intake"]
        self.assertEqual(record["mode"], "automatic checks only")
        self.assertIn("could not be reached", record["note"])


class ShippedPackTests(JourneyCase):
    def test_the_shipped_2025_pack_runs_to_the_archive_with_the_filing_gate_open(self):
        self.rules = None                                       # the real files under rules/2025, no copy and no double
        j = self.run_2025(consent())
        self.assertEqual(j.mode, "full")
        self.assertNotIn("PROVISIONAL", j.label())
        self.assertEqual(j.filing_gate()[0], True)
        self.fill_and_file(j)
        self.assertEqual(j.card()["status"], "complete")
        self.assertEqual(json.loads((j.pack_dir / "sources.json").read_text(encoding="utf-8"))["pack_status"], "reviewed")


class NotionRunTests(JourneyCase):
    def test_2025_journey_against_fake_notion_keeps_local_values_local(self):
        fake = FakeNotion()
        c = consent("notion", ahv="local_only", iban="local_only", policy="local_only")
        j = self.run_2025(c, connector=fake, notion_options={"sleep": lambda s: None}, interrupt=True)
        self.fill_and_file(j)
        everything = json.dumps({"pages": fake.pages, "databases": fake.databases, "rows": fake.rows, "calls": fake.calls},
                                ensure_ascii=False)
        self.assertGreater(len(fake.rows), 50)                   # the journey did reach Notion
        self.assertNotIn(AHV, everything)
        self.assertNotIn(AHV.replace(".", ""), everything)
        self.assertNotIn("0000 0000 0000 1234", everything)
        self.assertNotIn(DOC_SECRET, everything)                 # no document content is uploaded
        self.assertFalse([c for c in fake.calls if "upload" in str(c.get("op", "")).lower() or "file" in str(c.get("op", "")).lower()])
        # the full values are still on this computer for filing
        kept = LocalOnlyStore(self.home / "vault")
        self.assertTrue(any(AHV == v for v in kept._all().values()))
        # the year row in Notion shows the filing
        rows = [r for r in fake.rows.values() if str(r["properties"].get("Tax year")) == "2025"]
        self.assertTrue(rows)


class WithholdingCase(JourneyCase):
    def _withholding_answers(self):
        return {**ANSWERS, "quellensteuer": True, "residence_permit": "permit_b", "civil_status_dec31": "single",
                 "children": False, "church_membership": False, "household_members": ["Nora Muster (fictional)"],
                 "wt_tariff_code": "A0", "wt_gross_income": [{"employer": "Acme AG (fictional)", "swiss_payer": True, "taxable_gross_correct": True, "rate_gross_correct": True, "amount": 130000}],
                 "wt_spouse_status": "no_spouse", "wt_untaxed": "none", "wt_months_withheld": 12, "wt_months_in_ch": 12,
                 "wt_withheld_total": [{"employer": "Acme AG (fictional)", "amount": 14000}],
                 "wt_gross_income_spouse": [], "wt_gross_irregular": [], "wt_spouse_swiss_c": False,
                 "wt_residence_type": "lives_zurich", "wt_permit_change": "none", "wt_permit_change_date": "",
                 "wt_arrival_date": "", "wt_departure_date": "", "wt_previous_nov": False,
                 "wt_untaxed_income_amount": [], "wt_untaxed_wealth_amount": [], "wt_vst_refund": False,
                 "wt_foreign_tax_paid": False, "wt_wants_nov": False, "wt_children_count": 0, "wt_untaxed_details": []}

    def _finish_move_intake(self, arrival, departure, *, moved=True, unknown=False, saved=False, months=6):
        j = self.open(2025, consent=consent())
        j.triage({**TRIAGE, "t_household": "alone", "t_withheld": "yes", "t_permit": "foreign_other",
                  "t_gross_over": "no", "t_home_office_commute": "none", "t_arrival_departure": "yes" if moved else "no"})
        given = {**self._withholding_answers(), "wt_gross_income": [{"swiss_payer": True, "taxable_gross_correct": True, "rate_gross_correct": True, "amount": 40000}], "wt_wants_nov": True,
                 "moved_during_year": moved, "move_details": ["Moved to Zürich (fictional)"],
                 "cross_border_dates": [date for date in (arrival, departure) if date and date[0].isdigit()],
                 "wt_moved_from": "canton" if arrival == "I didn't arrive this year" else "abroad",
                 "wt_months_in_ch": months if moved else 12, "wt_months_withheld": months if moved else 12,
                 "wt_arrival_date": arrival, "wt_departure_date": departure}
        seen = set()
        while (q := j.next_question()) is not None:
            key = q["id"]
            self.assertNotIn(key, seen)
            seen.add(key)
            if key in ("wt_arrival_date", "wt_departure_date"):
                self.assertIn("I don't know yet", q["input_hint"])
            if unknown and (key == "cross_border_dates" or (saved and key in ("wt_arrival_date", "wt_departure_date"))):
                j.answer(key, status="pending")
            else:
                j.answer(key, given[key])
            if saved and key == "wt_departure_date":
                j = self.open(2025)  # reopen the existing answered or pending record without re-entering either date
        self.assertIn("wt_departure_date", seen)
        self.assertEqual("wt_arrival_date" in seen, moved)
        result = j.submit_intake()
        self.assertTrue(result.awaiting_approval, result.problems)
        summary = Path(j.out_dir / "intake-summary.txt").read_text(encoding="utf-8")
        self.assertIn("send the request before you deregister", summary)
        j.approve("01-intake", taxpayer_said_yes=True)
        return j.session.answers, summary

    def test_staying_closes_departure_without_an_unknown_summary_row(self):
        answers, summary = self._finish_move_intake(None, "I'm staying", moved=False)
        self.assertEqual(answers["wt_departure_date"]["status"], "not applicable")
        self.assertNotIn("Datum der Abmeldung", summary)

    def test_unknown_departure_after_a_year_without_a_move(self):
        answers, summary = self._finish_move_intake(None, "I don't know yet", moved=False)
        self.assertEqual(answers["wt_departure_date"]["status"], "pending")
        self.assertIn("(Datum der Abmeldung) Not sure yet.", summary)
        self.assertIn("31 March 2026", summary)

    def test_leaving_without_arrival_closes_both_questions(self):
        answers, summary = self._finish_move_intake("I didn't arrive this year", "30.09.2025")
        self.assertEqual(answers["wt_arrival_date"]["status"], "not applicable")
        self.assertNotIn("Datum der Einreise", summary)
        self.assertIn("30 September 2025 at the latest", summary)

    def test_arriving_and_staying_closes_both_questions(self):
        answers, summary = self._finish_move_intake("01.07.2025", "I'm staying")
        self.assertEqual(answers["wt_arrival_date"]["value"], "01.07.2025")
        self.assertNotIn("Datum der Abmeldung", summary)

    def test_unknown_move_dates_can_be_confirmed_later(self):
        answers, summary = self._finish_move_intake("I don't know yet", "I don't know yet", unknown=True)
        for key in ("wt_departure_date", "wt_arrival_date", "cross_border_dates"):
            self.assertEqual(answers[key]["status"], "pending")
            self.assertNotIn("value", answers[key])
        for term in ("Datum der Einreise", "Datum der Abmeldung"):
            self.assertIn(f"({term}) Not sure yet.", summary)

    def test_saved_pending_move_dates_do_not_reopen(self):
        answers, summary = self._finish_move_intake(None, None, unknown=True, saved=True)
        self.assertEqual(answers["wt_arrival_date"]["status"], "pending")
        self.assertEqual(answers["wt_departure_date"]["status"], "pending")
        self.assertIn("31 March 2026", summary)

    def test_saved_dates_still_reach_the_summary(self):
        answers, summary = self._finish_move_intake("01.04.2025", "30.09.2025", saved=True)
        self.assertEqual(answers["wt_arrival_date"]["value"], "01.04.2025")
        self.assertEqual(answers["wt_departure_date"]["value"], "30.09.2025")
        self.assertIn("30 September 2025 at the latest", summary)

    def test_saved_empty_dates_still_allow_intake(self):
        answers, summary = self._finish_move_intake("", "", saved=True)
        self.assertEqual(answers["wt_arrival_date"]["value"], "")
        self.assertEqual(answers["wt_departure_date"]["value"], "")
        self.assertIn("31 March 2026", summary)

    def _ready_for_comparison(self, departure, expected_months):
        self._finish_move_intake("01.04.2025", departure, saved=True, months=expected_months)
        j = self.open(2025)
        self.gather_documents(j)
        self.assertTrue(j.submit_documents().ok)
        for key in ("income.employment.person1", "income.total"):
            j.record_figure(key, "35000.00", "fictional wage statement, page 1")
        self.assertTrue(all(step.ok for step in j.submit_numbers()))
        return j

    def _compare_through_archive(self, departure, expected_months):
        j = self._ready_for_comparison(departure, expected_months)
        result = j.run_voluntary_assessment(net_salary=35000, withheld_tax=14000, municipality="Zürich")
        self.assertEqual(result["status"], "ok", result["text"])
        self.assertIn(f"liability lasted {expected_months} month", result["text"])
        self.assertIn("wh.part_year.annualise_for_rate", result["claims_used"])
        j.choose("voluntary_nov", "voluntary_nov")
        choices = j.submit_choices()
        self.assertTrue(choices.awaiting_approval, choices.problems)
        self.assertIn(f"liability lasted {expected_months} month", choices.text)
        self.assertIn("cannot take the request back", choices.text)
        self.assertIn("every following year", choices.text)
        j.approve("06-optimization", taxpayer_said_yes=True)
        self.assertTrue(j.submit_schedule().ok)
        self.assertTrue(j.submit_entry_sheet().awaiting_approval)
        j.approve("08-filing", taxpayer_said_yes=True)
        j.mark_filed("2026-03-15", taxpayer_submitted=True)
        self.assertTrue(j.submit_reconciliation().ok)
        self.assertTrue(j.archive_year().ok)

    def test_old_chosen_result_reopens_but_needs_a_new_comparison(self):
        j = self._ready_for_comparison("I'm staying", 9)
        args = dict(net_salary=35000, withheld_tax=14000, municipality="Zürich")
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        self.assertTrue(j.submit_choices().awaiting_approval)
        # Simulate the saved formats before residence-only answers and comparison bases.
        j.session.answers["wt_months_in_ch"].pop("residence_only")
        j.session.save()
        j.data.pop("choice_bases", None)
        j.data.pop("choices_submitted", None)
        j._save()
        j = self.open(2025)
        self.assertEqual(j.next_question()["id"], "wt_months_in_ch")
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.submit_choices()
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.approve("06-optimization", taxpayer_said_yes=True)
        j.answer("wt_months_in_ch", 9)
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.submit_choices()
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        self.assertTrue(j.submit_choices().awaiting_approval)
        j.approve("06-optimization", taxpayer_said_yes=True)

    def test_changed_departure_requires_recalculation_and_resubmission(self):
        j = self._ready_for_comparison("I'm staying", 9)
        args = dict(net_salary=35000, withheld_tax=14000, municipality="Zürich")
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        self.assertTrue(j.submit_choices().awaiting_approval)
        j.answer("wt_departure_date", "30.09.2025", change=True)
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.submit_choices()
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.approve("06-optimization", taxpayer_said_yes=True)
        for key in ("wt_months_in_ch", "wt_months_withheld"):
            j.answer(key, 6, change=True)
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        with self.assertRaisesRegex(JourneyError, "submit"):
            j.approve("06-optimization", taxpayer_said_yes=True)
        updated = j.submit_choices()
        self.assertTrue(updated.awaiting_approval)
        self.assertIn("liability lasted 6 months", updated.text)
        self.open(2025).approve("06-optimization", taxpayer_said_yes=True)

    def test_an_approved_request_needs_a_new_approval_after_a_changed_departure(self):
        j = self._ready_for_comparison("I'm staying", 9)
        args = dict(net_salary=35000, withheld_tax=14000, municipality="Zürich")
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        j.submit_choices()
        j.approve("06-optimization", taxpayer_said_yes=True)
        self.assertTrue(j.submit_schedule().ok)
        j.answer("wt_departure_date", "30.09.2025", change=True)
        for key in ("wt_months_in_ch", "wt_months_withheld"):
            j.answer(key, 6, change=True)
        j = self.open(2025)
        for step in (j.submit_schedule, j.submit_entry_sheet):
            with self.assertRaisesRegex(JourneyError, "not approved for your current"):
                step()
        j.run_voluntary_assessment(**args)
        j.choose("voluntary_nov", "voluntary_nov")
        with self.assertRaisesRegex(JourneyError, "not approved for your current"):
            j.submit_schedule()
        self.assertTrue(j.submit_choices().awaiting_approval)     # works at the first attempt
        j.approve("06-optimization", taxpayer_said_yes=True)
        self.assertTrue(j.submit_schedule().ok)
        self.assertTrue(j.submit_entry_sheet().awaiting_approval)

    def test_april_arrival_through_archive(self):
        self._compare_through_archive("I'm staying", 9)

    def test_april_arrival_and_september_departure_through_archive(self):
        self._compare_through_archive("30.09.2025", 6)

    def test_taxed_at_source_over_120000_goes_to_the_entry_sheet(self):
        j = self.open(2025, consent=consent(), rules_root=None)        # the shipped pack, reviewed
        j.triage({**TRIAGE, "t_household": "alone", "t_withheld": "yes", "t_permit": "foreign_other", "t_gross_over": "yes",
                  "t_home_office_commute": "none"})
        self.assertEqual(j.session.triage_result(), "complex")
        given = self._withholding_answers()
        while (q := j.next_question()) is not None:
            j.answer(q["id"], given[q["id"]])
        route = j.withholding_route()
        self.assertEqual(route["route"], "mandatory_nov")        # gross CHF 130,000 is over the CHF 120,000 limit
        self.assertIn("120", route["text"])
        self.assertTrue(route["deadline_text"] or route["what_to_do"])
        self.assertTrue(j.submit_intake().awaiting_approval)
        j.approve("01-intake", taxpayer_said_yes=True)
        self.assertIn("Tax taken at source", Path(j.out_dir / "intake-summary.txt").read_text(encoding="utf-8"))
        for doc in j.session.required_documents():
            j.set_document(doc["document_id"], "received")
        self.assertTrue(j.submit_documents().ok)
        for key in ("income.employment.person1", "income.total"):
            j.record_figure(key, "130000.00", "wage statement, page 1")
        self.assertTrue(all(r.ok for r in j.submit_numbers()))
        credit = j.credit_withheld_tax("9000", "1200", [{"id": "stmt-1", "amount": 14000}])   # credited once
        self.assertEqual(credit["credited_total"], "14000")
        with self.assertRaises(Exception):                       # the same statement twice is refused
            j.credit_withheld_tax("9000", "1200", [{"id": "stmt-1", "amount": 14000}, {"id": "stmt-1", "amount": 14000}])
        j.estimate(100000)
        j.submit_choices()
        j.approve("06-optimization", taxpayer_said_yes=True)
        j.submit_schedule()
        sheet = j.submit_entry_sheet()
        self.assertTrue(sheet.ok and sheet.awaiting_approval)
        entries = json.loads(Path(sheet.files["entry-sheet.json"]).read_text(encoding="utf-8"))["entries"]
        self.assertEqual({e["field"] for e in entries}, {"income.employment.person1", "income.total"})
        self.assertNotIn("PROVISIONAL", Path(sheet.files["entry-sheet.txt"]).read_text(encoding="utf-8"))  # shipped pack: reviewed


class ArrivalOriginJourneyTests(JourneyCase):
    """The journey gives the route and the comparison the same arrival facts."""

    def start(self, **answers):
        j = self.open(2025, consent=consent())
        j.triage({**TRIAGE, "t_household": "alone", "t_withheld": "yes", "t_permit": "foreign_other", "t_gross_over": "no",
                  "t_home_office_commute": "none"})
        j.session.answer("quellensteuer", True, change=True, origin="new")
        base = {"residence_permit": "permit_b", "civil_status_dec31": "single", "wt_spouse_status": "no_spouse",
                "wt_gross_income": [{"employer": "Acme AG (fictional)", "swiss_payer": True, "taxable_gross_correct": True, "rate_gross_correct": True, "amount": 60000}], "wt_untaxed": "none",
                "wt_previous_nov": False, "wt_permit_change": "none", "wt_vst_refund": False, "self_employment": False,
                "foreign_property": False, "wt_residence_type": "lives_zurich", "wt_months_withheld": 12}
        for key, value in {**base, **answers}.items():
            j.session.answer(key, value, origin="new", change=True)
        return j

    def _family(self, code, status, **checks):
        j = self.start(civil_status_dec31="married", wt_spouse_status=status, wt_tariff_code=code,
                       children=False, church_membership=False, municipality_dec31="Zürich")
        if status == "spouse_withheld":
            j.answer("wt_gross_income_spouse", [{"amount": 1000}], change=True)
        j.answer("wt_gross_income", [dict(amount=96000, swiss_payer=True, taxable_gross_correct=True,
                                          rate_gross_correct=True, simple_rate=True, **checks)], change=True)
        return j

    def _check_open_tariff(self, j, message):
        from tools.withholding.routes import facts_from_answers
        from tools.withholding.tariff import suggest_code
        j = self.open(2025)
        facts = facts_from_answers(j.effective_answers())
        self.assertIsNone(suggest_code(facts))
        self.assertEqual(j.withholding_route()["route"], "withholding_only")
        self.assertIn(message, j.intake_summary_text())
        for extra in ({}, {"tariff_code": facts["tariff_code"], "correct_code": "C1Y"},
                      {"tariff_code": "A0N", "correct_code": "C1Y"}):
            result = j.run_voluntary_assessment(net_salary=80000, gross_salary=96000, withheld_tax=5000,
                                                 municipality="Zürich", spouse_part_year=False, spouse_earns=True, **extra)
            self.assertFalse(result["tax_by_option_chf"])
            self.assertIsNone(result["recommendation"])
            self.assertIn(message, result["text"])
        estimate = j.estimate(80000)
        self.assertIsNone(estimate["total_tax"])
        self.assertIn(message, estimate["message"])

    def test_c_needs_worldwide_income_before_challenge(self):
        j = self._family("C0N", "spouse_no_income")
        self._check_open_tariff(j, "Does your spouse have work or replacement income anywhere")
        row = j.effective_answers()["wt_gross_income"]["value"][0]
        j.answer("wt_gross_income", [dict(row, spouse_worldwide_income=None)], change=True)
        self._check_open_tariff(j, "Not sure whether code C is right. Ask the tax office.")
        for income, route in ((True, "withholding_only"), (False, "tariff_correction")):
            j.answer("wt_gross_income", [dict(row, spouse_worldwide_income=income)], change=True)
            self.assertEqual(j.withholding_route()["route"], route)
            self.assertNotIn("Does your spouse", j.withholding_route()["text"])

    def test_child_count_reasked_after_no_then_yes(self):
        j = self._family("B2N", "spouse_no_income")
        j.answer("children", True, change=True)
        j.answer("wt_children_count", 0, change=True)
        j.answer("children", False, change=True)
        j.answer("children", True, change=True)
        self.assertNotIn("wt_children_count", j.effective_answers())
        self._check_open_tariff(j, "How many children live with you now?")
        j.answer("wt_children_count", status="pending", change=True)
        self._check_open_tariff(j, "Not sure how many children count. Ask the tax office.")
        self.assertNotIn("wt_children_count", [q["id"] for q in j.session.open_questions()])
        j.answer("wt_children_count", 2, change=True)
        row = j.effective_answers()["wt_gross_income"]["value"][0]
        j.answer("wt_gross_income", [dict(row, eligible_children=2, eligible_children_elsewhere=0)], change=True)
        self.assertEqual(j.withholding_route()["route"], "withholding_only")
        self.assertIsNotNone(j.estimate(80000)["total_tax"])

    def test_contradictory_simplified_and_worldwide_pay(self):
        j = self._family("C0N", "spouse_withheld", spouse_simplified_only=True, spouse_worldwide_income=True)
        self._check_open_tariff(j, "contradict each other. Not sure which code applies. Ask the tax office.")
        j.answer("wt_wants_nov", True, change=True)
        self.assertIn("Clarify the tariff", j.withholding_route()["text"])

    def test_pending_children_overrides_stored_count(self):
        j = self._family("B2N", "spouse_no_income")
        j.answer("children", True, change=True)
        j.answer("wt_children_count", 1, change=True)
        row = j.effective_answers()["wt_gross_income"]["value"][0]
        j.answer("wt_gross_income", [dict(row, eligible_children=1)], change=True)
        j.answer("children", status="pending", change=True)
        self._check_open_tariff(j, "Not sure how many children count. Ask the tax office.")
        self.assertNotIn("children", [q["id"] for q in j.session.open_questions()])

    def test_b_with_unknown_simplified_pay_explains_exception(self):
        j = self._family("B0N", "spouse_withheld", spouse_simplified_only=None)
        self._check_open_tariff(j, "Not sure whether code B is right. It only applies here if your spouse has nothing but "
                                   "simplified pay. Ask the tax office.")

    def test_correction_recommendation_requires_a_choice_and_approval(self):
        pay = dict(amount=80000, swiss_payer=True, taxable_gross_correct=True, rate_gross_correct=True,
                   simple_rate=True, eligible_children=1)
        j = self.start(children=True, wt_children_count=1, church_membership=False, wt_tariff_code="A0N", wt_gross_income=[pay])
        result = j.run_voluntary_assessment(net_salary=68000, gross_salary=80000, tariff_code="A0N",
                                             withheld_tax=6216, municipality="Zürich", marital="single_parent", children_federal=1)
        self.assertEqual(result["recommendation"], "tariff_correction")
        entry = j.data["choices"]["voluntary_nov"]
        self.assertIsNone(entry["choice"])
        self.assertFalse(entry["approved"])
        j.choose("voluntary_nov", "tariff_correction")
        self.assertEqual(entry["choice"], "tariff_correction")
        self.assertFalse(entry["approved"])

    def test_correcting_children_removes_stale_refund_after_reopening(self):
        pay = dict(amount=80000, swiss_payer=True, taxable_gross_correct=True, rate_gross_correct=True,
                   simple_rate=True, eligible_children=1, spouse_worldwide_income=None)
        j = self.start(children=True, wt_children_count=1, church_membership=False, wt_tariff_code="A0N", wt_gross_income=[pay])
        self.assertEqual(j.withholding_route()["route"], "tariff_correction")
        j.answer("children", False, change=True)
        j = self.open(2025)
        self.assertEqual(j.withholding_route()["route"], "withholding_only")
        summary = j.intake_summary_text()
        self.assertNotIn("Swiss payer", summary)
        self.assertIn("Not sure", summary)
        result = j.run_voluntary_assessment(net_salary=70000, gross_salary=80000, tariff_code="A0N",
                                             withheld_tax=5000, municipality="Zürich")
        self.assertNotEqual(result["recommendation"], "tariff_correction")
        self.assertNotIn("H1N", result["text"])

    def test_correcting_only_the_household_count_reopens_eligibility(self):
        pay = dict(amount=80000, swiss_payer=True, eligible_children=1, eligible_children_elsewhere=2,
                   spouse_worldwide_income=False)
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_no_income", children=True,
                       wt_children_count=1, wt_tariff_code="B3N")
        j.answer("wt_gross_income", [pay], change=True)
        self.assertNotIn("How many children", j.withholding_route()["text"])
        j.answer("wt_children_count", 3, change=True)
        j = self.open(2025)
        self.assertEqual(j.effective_answers()["wt_gross_income"]["value"],
                         [dict(amount=80000, swiss_payer=True, spouse_worldwide_income=False)])
        self.assertIn("How many children", j.withholding_route()["text"])

    def test_correcting_children_elsewhere_and_moving_home(self):
        pay = dict(amount=80000, swiss_payer=True, spouse_worldwide_income=False, eligible_children_elsewhere=2)
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_abroad", children=True,
                       wt_children_count=0, wt_tariff_code="B0N", wt_gross_income=[pay])
        j.answer("children", False, change=True)
        j = self.open(2025)
        route = j.withholding_route()
        self.assertEqual(route["route"], "withholding_only")
        self.assertNotIn("How many children", route["text"])
        j.answer("children", True, change=True)
        self.assertIn("How many children", j.withholding_route()["text"])
        j.answer("wt_gross_income", [pay], change=True)
        j.answer("wt_spouse_status", "spouse_no_income", change=True)
        self.assertNotIn("eligible_children_elsewhere", j.effective_answers()["wt_gross_income"]["value"][0])
        j.answer("wt_children_count", 2, change=True)
        j.answer("wt_tariff_code", "B2N", change=True)
        j.answer("wt_gross_income", [dict(amount=80000, swiss_payer=True, eligible_children=2,
                                           eligible_children_elsewhere=0)], change=True)
        self.assertEqual(self.open(2025).withholding_route()["route"], "withholding_only")

    def test_married_with_children_in_germany_or_only_simplified_spouse_pay(self):
        pay = dict(amount=80000, swiss_payer=True, eligible_children_elsewhere=2, spouse_worldwide_income=False)
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_abroad", wt_tariff_code="B2N",
                       wt_gross_income=[pay], wt_children_count=0)
        self.assertEqual(self.open(2025).withholding_route()["route"], "withholding_only")
        j.answer("wt_spouse_status", "spouse_withheld", change=True)
        j.answer("wt_gross_income_spouse", [{"amount": 1000}], change=True)
        j.answer("wt_gross_income", [dict(pay, spouse_simplified_only=True)], change=True)
        j.answer("wt_tariff_code", "C2N", change=True)
        self.assertEqual(self.open(2025).withholding_route()["route"], "tariff_correction")

    def test_household_tariff_answers(self):
        from tools.withholding.routes import _tariff_mismatch, facts_from_answers
        from tools.withholding.tariff import suggest_code, tariff_children, tariff_questions

        # B or C is settled, ? asks once, - refers an explicit unknown.
        extras = ({}, {"spouse_worldwide_income": True}, {"spouse_worldwide_income": False},
                  {"spouse_worldwide_income": None}, {"spouse_worldwide_income": False, "spouse_simplified_only": True})
        statuses = (("spouse_no_income", "BCBBB"), ("spouse_withheld", "?C?-B"),
                    ("spouse_abroad", "?CB-B"), ("spouse_ordinary", "?CB-B"))
        # Children, at home, elsewhere, expected count, one-earner and two-earner codes.
        children = ((False, 0, 0, 0, "B0N", "C0N"), (True, 2, 0, 2, "B2N", "C2N"),
                    (True, 0, 2, 2, "B2N", "C2N"), (True, 1, 2, 3, "B3N", "C3N"))
        j = self.start(civil_status_dec31="married", church_membership=False)
        book = j.book()
        for has_children, home, away, count, one, two in children:
            j.answer("children", has_children, change=True)
            j.answer("wt_children_count", home, change=True)
            for status, expected in statuses:
                j.answer("wt_spouse_status", status, change=True)
                for extra, outcome in zip(extras, expected):
                    with self.subTest(home=home, away=away, status=status, extra=extra):
                        row = dict(amount=80000, swiss_payer=True, eligible_children=home,
                                   eligible_children_elsewhere=away, **extra)
                        j.answer("wt_gross_income", [row], change=True)
                        code = two if outcome == "C" else one
                        j.answer("wt_tariff_code", code, change=True)
                        facts = facts_from_answers(j.effective_answers())
                        self.assertEqual(tariff_children(facts), count)
                        self.assertEqual(suggest_code(facts), code if outcome in "BC" else None)
                        self.assertEqual(_tariff_mismatch(facts, book), [])
                        notes = " ".join(tariff_questions(facts))
                        self.assertEqual("?" in notes, outcome == "?")
                        self.assertEqual("tax office" in notes, outcome == "-")

    def test_mixed_household_wrong_codes_and_unknown_count(self):
        from tools.withholding.routes import facts_from_answers
        from tools.withholding.tariff import suggest_code, tariff_children

        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_abroad", children=True,
                       wt_children_count=1, church_membership=False)
        # One qualifying child at home and two abroad. Change only one part of the code at a time.
        for income, applied, expected, reason in (
                (True, "B3N", "C3N", "code B"), (False, "C3N", "B3N", "code C"),
                (False, "B1N", "B3N", "counts 1"), (True, "C2N", "C3N", "counts 2")):
            with self.subTest(applied=applied):
                row = dict(amount=80000, swiss_payer=True, eligible_children=1, eligible_children_elsewhere=2,
                           spouse_worldwide_income=income)
                j.answer("wt_gross_income", [row], change=True)
                j.answer("wt_tariff_code", applied, change=True)
                self.assertEqual(suggest_code(facts_from_answers(j.effective_answers())), expected)
                route = j.withholding_route()
                self.assertEqual(route["route"], "tariff_correction")
                self.assertIn(reason, route["reason"])

        j.answer("wt_tariff_code", "C3N", change=True)
        j.answer("wt_gross_income", [dict(amount=80000, swiss_payer=True, eligible_children=1,
                                           eligible_children_elsewhere=None, spouse_worldwide_income=True)], change=True)
        j = self.open(2025)
        facts = facts_from_answers(j.effective_answers())
        self.assertIsNone(tariff_children(facts))
        self.assertIsNone(suggest_code(facts))
        route = j.withholding_route()
        self.assertEqual(route["route"], "withholding_only")
        self.assertIn("Ask the tax office about eligible children", route["text"])
        self.assertNotIn("How many children", route["text"])

    def test_withheld_spouse_can_have_only_simplified_pay_after_correction(self):
        pay = dict(amount=80000, swiss_payer=True, simple_rate=True, taxable_gross_correct=True, rate_gross_correct=True)
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_no_income", children=False,
                       wt_tariff_code="B0N", church_membership=False,
                       wt_gross_income=[dict(pay, spouse_worldwide_income=False, spouse_simplified_only=True)])
        j.answer("wt_spouse_status", "spouse_withheld", change=True)
        j.answer("wt_gross_income_spouse", [{"amount": 1000}], change=True)
        j = self.open(2025)
        route = j.withholding_route()
        self.assertEqual(route["route"], "withholding_only")
        self.assertIn("only pay taxed under the simplified procedure", route["text"])
        self.assertIn("employer can tell you", route["text"])
        result = j.run_voluntary_assessment(net_salary=70000, gross_salary=80000, tariff_code="B0N",
                                             spouse_earns=True, spouse_part_year=False, withheld_tax=5000, municipality="Zürich")
        self.assertIsNone(result["tax_by_option_chf"]["tariff_correction"])
        self.assertIn("simplified procedure", result["text"])
        for answer, expected in ((None, "withholding_only"), (True, "withholding_only"), (False, "tariff_correction")):
            j.answer("wt_gross_income", [dict(pay, spouse_simplified_only=answer)], change=True)
            result = j.withholding_route()
            self.assertEqual(result["route"], expected)
            self.assertNotIn("Does your spouse", result["text"])

    def test_correcting_spouse_status_removes_old_income_answer(self):
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_withheld", wt_tariff_code="B0N",
                       wt_gross_income=[dict(amount=60000, swiss_payer=True, spouse_worldwide_income=True)])
        j.answer("wt_spouse_status", "spouse_no_income", change=True)
        self.assertEqual(self.open(2025).withholding_route()["route"], "withholding_only")

    def test_married_but_separated_from_swiss_spouse(self):
        pay = dict(amount=72000, swiss_payer=True, previous_spouse_exempt=True)
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_ordinary", wt_spouse_swiss_c=True,
                       wt_permit_change="separated_or_divorced", wt_gross_income=[pay])
        self.assertIn("living separately", j.withholding_route()["text"])
        for answer, route in ((None, "needs_advisor"), (True, "mandatory_nov")):
            j.answer("wt_gross_income", [dict(pay, living_separately=answer)], change=True)
            self.assertEqual(self.open(2025).withholding_route()["route"], route)

    def test_saved_pay_without_payer_and_mixed_employers(self):
        j = self.start(wt_gross_income=[{"amount": 60000}])
        for amount in (60000, 130000):
            j.answer("wt_gross_income", [{"amount": amount}], change=True)
            j = self.open(2025)
            route = j.withholding_route()
            self.assertEqual(route["status"], "needs_facts")
            self.assertIn("each employer", route["text"])
            if amount == 130000:
                self.assertIn("full return", route["text"])
            result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=3000, municipality="Zürich")
            self.assertIn("each employer", result["text"])
        j.answer("wt_gross_income", [{"amount": 130000, "swiss_payer": True}, {"amount": 5000, "swiss_payer": False}], change=True)
        self.assertEqual(j.withholding_route()["route"], "mandatory_nov")
        j.answer("wt_gross_income", [{"amount": 60000, "swiss_payer": None}], change=True)
        self.assertEqual(self.open(2025).withholding_route()["route"], "needs_advisor")

    def test_part_year_filing_duty_with_unresolved_employer(self):
        j = self.start(cross_border_move=True, wt_arrival_date="01.07.2025", wt_months_in_ch=6, wt_months_withheld=6)
        for row in ({"amount": 75000}, {"amount": 75000, "swiss_payer": None}):
            j.answer("wt_gross_income", [row], change=True)
            route = self.open(2025).withholding_route()
            self.assertIn("You must file a full return", route["text"])
            self.assertEqual(route["route"], "needs_advisor" if "swiss_payer" in row else None)
        j.answer("wt_gross_irregular", [{"amount": 40000}], change=True)
        self.assertNotIn("You must file a full return", j.withholding_route()["text"])

    def test_statement_compares_even_when_payroll_rate_is_unknown(self):
        from tools.withholding.compare import standard_deductions
        j = self.start()
        deductions = standard_deductions(j.book(), net_salary=80000, insurance_paid=3000,
                                         subsidy_remaining=0, pillar_3a_paid=7258)
        for checks in ({}, {"rate_gross_correct": None}, {"rate_gross_correct": True, "simple_rate": None}):
            row = dict(amount=90000, swiss_payer=True, taxable_gross_correct=True, **checks)
            j.answer("wt_gross_income", [row], change=True)
            j = self.open(2025)
            args = dict(net_salary=80000, gross_salary=90000, tariff_code="A0N", correct_code="A0Y",
                        municipality="Zürich", deductions=deductions)
            result = j.run_voluntary_assessment(**args, withheld_tax=9000)
            self.assertEqual(result["status"], "ok", result["text"])
            self.assertIsNone(result["recommendation"])
            self.assertEqual(result["tax_by_option_chf"]["voluntary_nov"], "8207.15")
            self.assertIsNone(result["tax_by_option_chf"]["tariff_correction"])
            self.assertIn("31 March 2026", result["text"])
            self.assertIsNone(j.run_voluntary_assessment(**args)["recommendation"])

    def test_divorce_from_b_spouse_does_not_restart_withholding(self):
        j = self.start(wt_permit_change="separated_or_divorced", civil_status_dec31="divorced")
        self.assertEqual(j.withholding_route()["status"], "needs_facts")
        j.answer("wt_gross_income", [dict(amount=60000, swiss_payer=True, previous_spouse_exempt=False)], change=True)
        self.assertEqual(self.open(2025).withholding_route()["route"], "withholding_only")

    def test_survivor_always_needs_two_periods_but_not_always_a_return(self):
        j = self.start(wt_permit_change="spouse_died", wt_permit_change_date="10.06.2025", municipality_dec31="Zürich")
        self.assertEqual(j.withholding_route()["status"], "needs_facts")
        for answer, amount, route in ((True, 60000, "needs_advisor"), (None, 60000, "needs_advisor"),
                                      (False, 60000, "withholding_only"), (False, 130000, "mandatory_nov")):
            j.answer("wt_gross_income", [{"amount": amount, "swiss_payer": True, "previous_spouse_exempt": answer,
                                           "taxable_gross_correct": True, "rate_gross_correct": True}], change=True)
            result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=3000, municipality="Zürich")
            self.assertEqual(j.withholding_route()["route"], route)
            self.assertIsNone(result["recommendation"])
            self.assertFalse(result["tax_by_option_chf"])
            self.assertIn("periods before and after", result["text"])
            estimate = j.estimate(50000)
            self.assertIsNone(estimate["total_tax"])
            self.assertIn("Ask the tax office to assess the periods before and after", estimate["message"])
        j.answer("wt_gross_income", [dict(amount=60000, swiss_payer=True, previous_spouse_exempt=False)], change=True)
        j.answer("wt_wants_nov", True, change=True)
        result = j.withholding_route()
        self.assertEqual(result["route"], "voluntary_nov")
        self.assertIn("Ask the tax office to assess", result["text"])
        self.assertNotIn("Let me compare", result["text"])

    def test_changed_answers_also_invalidate_commute_and_stored_estimate(self):
        j = self.start(cross_border_move=False, municipality_dec31="Zürich", wt_departure_date="I'm staying")
        j.run_choice("commute", {"public_transport_cost": 1200}, taxable_income=80000)
        j.choose("commute", "public_transport")
        self.assertIsNotNone(j.estimate(80000)["total_tax"])
        self.assertIn("estimated tax", j._key_results())
        j.answer("cross_border_move", True, change=True)
        j.answer("wt_departure_date", "30.09.2025", change=True)
        self.assertNotIn("estimated tax", j._key_results())
        with self.assertRaisesRegex(JourneyError, "new comparison"):
            j.submit_choices()
        self.assertIsNone(self.open(2025).data["estimate"])

    def test_arrival_with_no_later_departure_date_can_continue(self):
        j = self.start(cross_border_move=True, wt_arrival_date="01.04.2025", wt_departure_date="I don't know yet",
                       wt_months_in_ch=9, wt_months_withheld=9)
        args = dict(net_salary=40000, withheld_tax=3000, municipality="Zürich")
        pending = j.run_voluntary_assessment(**args)
        self.assertIsNone(pending["recommendation"])
        self.assertIn("31 December 2025", pending["text"])
        self.assertIn("I'm staying", pending["text"])
        j.answer("wt_departure_date", "I'm staying")
        current = j.run_voluntary_assessment(**args)
        self.assertIn("liability lasted 9 months", current["text"])
        self.assertIn("before you deregister", current["text"])

    def test_unreadable_arrival_never_replaces_known_departure_with_march(self):
        j = self.start(cross_border_move=True, moved_during_year=False, wt_arrival_date="1 April 2025",
                       wt_departure_date="30.09.2025")
        args = dict(net_salary=40000, withheld_tax=3000, municipality="Zürich")
        blocked = j.run_voluntary_assessment(**args)
        self.assertIsNone(blocked["recommendation"])
        self.assertNotIn("31 March 2026", blocked["text"])
        j.answer("wt_arrival_date", "01.04.2025", change=True)
        self.assertIn("30 September 2025", j.run_voluntary_assessment(**args)["text"])
        conflict = j.run_voluntary_assessment(**args, facts={"departure_date": "31.08.2025"})
        self.assertNotIn("Voluntary ordinary assessment deadline", conflict["text"])
        j.answer("wt_departure_date", "30 September 2025", change=True)
        self.assertNotIn("31 March 2026", j.run_voluntary_assessment(**args)["text"])

    def test_unknown_arrival_even_when_no_house_move_was_reported(self):
        j = self.start(moved_during_year=False, cross_border_move=True, wt_arrival_date="I don't know yet")
        result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich")
        self.assertIsNone(result["recommendation"])
        self.assertIn("arrival date", result["text"])
        self.assertFalse(result["tax_by_option_chf"])

    def test_unknown_departure_depends_on_this_year_move(self):
        j = self.start(moved_during_year=False, cross_border_move=True, wt_departure_date="I don't know yet")
        result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich")
        self.assertIsNone(result["recommendation"])
        self.assertIn("departure date", result["text"])
        self.assertFalse(result["tax_by_option_chf"])
        j.answer("cross_border_move", False, change=True)
        full = j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich")
        self.assertEqual(full["status"], "ok")
        self.assertNotIn("wh.part_year.annualise_for_rate", full["claims_used"])

        self.assertIn("before you deregister", full["text"])
        j.answer("wt_departure_date", "I'm staying")
        self.assertEqual(j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich")["status"], "ok")

    def test_swiss_arrival_and_cantonal_move_need_clarification(self):
        j = self.start(cross_border_move=True, moved_during_year=True, wt_moved_from="canton",
                       wt_arrival_date="01.04.2025", wt_months_in_ch=12)
        self.assertEqual(j.withholding_route()["status"], "needs_facts")
        result = j.run_voluntary_assessment(net_salary=40000, withheld_tax=2700, municipality="Zürich")
        self.assertIsNone(result["recommendation"])

    def test_prior_year_arrival_and_september_departure(self):
        j = self.start(cross_border_move=True, moved_during_year=False, wt_arrival_date="01.11.2019",
                       wt_departure_date="30.09.2025", wt_months_in_ch=9, wt_months_withheld=9)
        result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich")
        self.assertIn("liability lasted 9 months", result["text"])

    def test_marriage_from_intake_requires_spouse_period(self):
        j = self.start(civil_status_dec31="married", wt_spouse_status="spouse_withheld")
        result = j.run_voluntary_assessment(net_salary=60000, spouse_net_salary=30000, spouse_earns=True,
                                            withheld_tax=9000, municipality="Zürich")
        self.assertIsNone(result["recommendation"])
        self.assertIn("spouse lived", result["text"])

    def test_legacy_work_months_are_preserved_and_reasked(self):
        j = self.start(cross_border_move=False, moved_during_year=False, wt_months_in_ch=8, wt_months_withheld=8,
                       wt_gross_income=[{"swiss_payer": True, "taxable_gross_correct": True, "rate_gross_correct": True, "amount": 85000}], wt_wants_nov=False)
        j.session.answers["wt_months_in_ch"].pop("residence_only")
        j.session.save()
        j = self.open(2025)
        question = next(q for q in j.session.open_questions() if q["id"] == "wt_months_in_ch")
        self.assertIn("previously gave 8", question["text"])
        self.assertIn("worked only part", question["example"])
        self.assertEqual(j.withholding_route()["status"], "needs_facts")
        args = dict(net_salary=70000, withheld_tax=7000, municipality="Zürich")
        self.assertIsNone(j.run_voluntary_assessment(**args)["recommendation"])
        j.answer("wt_months_in_ch", 12)
        j = self.open(2025)
        self.assertEqual(j.session.answers["wt_months_in_ch"]["previous_months"], 8)
        route = j.withholding_route()
        self.assertEqual(route["status"], "decided", route["missing"])
        self.assertNotEqual(route["route"], "mandatory_nov")
        self.assertNotIn("wh.nov.mandatory.annualise_part_year", route["claims"])
        full = j.run_voluntary_assessment(**args)
        self.assertEqual(full["status"], "ok")
        self.assertNotIn("wh.part_year.annualise_for_rate", full["claims_used"])

    def test_part_year_has_no_separate_annual_estimate_or_tax_effect(self):
        j = self.start(cross_border_move=True, wt_arrival_date="01.04.2025", wt_departure_date="30.09.2025",
                       wt_months_in_ch=6, wt_months_withheld=6, municipality_dec31="Zürich")
        self.assertIsNone(j.estimate(33721, 34271)["total_tax"])
        self.assertIsNone(j.data["estimate"]["total_tax"])
        choice = j.run_choice("commute", {"public_transport_cost": 1200}, taxable_income=33721)
        self.assertTrue(choice["options"])
        for option in choice["options"]:
            self.assertIsNone((option["tax_effect_chf"] or {}).get("total"))

    def test_september_departure_without_an_arrival(self):
        j = self.start(cross_border_move=True, moved_during_year=False, wt_arrival_date="I didn't arrive this year",
                       wt_departure_date="30.09.2025", wt_months_in_ch=9, wt_months_withheld=9)
        args = dict(net_salary=50000, withheld_tax=4000, municipality="Zürich")
        self.assertIn("liability lasted 9 month", j.run_voluntary_assessment(**args)["text"])
        self.assertIsNone(j.run_voluntary_assessment(**args, part_year=False)["recommendation"])

    def test_following_february_departure_reaches_the_comparison(self):
        j = self.start(moved_during_year=False, cross_border_move=False, wt_departure_date="15.02.2026", wt_wants_nov=True)
        self.assertEqual(j.withholding_route()["deadline"], "2026-02-15")
        result = j.run_voluntary_assessment(net_salary=50000, withheld_tax=4000, municipality="Zürich",
                                            facts={"civil_status": "single"})
        self.assertEqual(result["status"], "ok")
        self.assertNotIn("wh.part_year.annualise_for_rate", result["claims_used"])
        self.assertIn("15 February 2026 at the latest", result["text"])
        self.assertIn("send the request before you deregister", result["text"])
        self.assertIn("Tariff correction deadline: 31 March 2026", result["text"])

    def test_from_abroad_the_route_scales_and_the_comparison_gets_the_arrival_facts(self):
        from unittest import mock
        j = self.start(moved_during_year=True, cross_border_move=True, wt_arrival_date="16.03.2025")
        self.assertEqual(j.withholding_route()["status"], "decided", j.withholding_route()["missing"])
        with mock.patch("tools.journey.compare_voluntary_nov") as compare:
            compare.return_value.to_dict.return_value = {}
            compare.return_value.text.return_value = "x"
            compare.return_value.claims_used = []
            j.run_voluntary_assessment(net_salary=50000)
        seen = compare.call_args.kwargs
        self.assertEqual((seen["arrived_in_year"], seen["arrival_from"], seen["entry_exit_days"]), (True, "abroad", 16))

    def test_from_another_canton_and_unknown_origin(self):
        from unittest import mock
        j = self.start(moved_during_year=True, cross_border_move=False, wt_moved_from="canton")
        route = j.withholding_route()
        self.assertEqual(route["status"], "decided", route["missing"])
        self.assertIn("wh.part_year.arrival_from_canton_whole_year", route["claims"])
        with mock.patch("tools.journey.compare_voluntary_nov") as compare:
            compare.return_value.to_dict.return_value = {}
            compare.return_value.text.return_value = "x"
            compare.return_value.claims_used = []
            j.run_voluntary_assessment(net_salary=50000)
        self.assertEqual((compare.call_args.kwargs["arrived_in_year"], compare.call_args.kwargs["arrival_from"]), (True, "canton"))

    def test_unknown_origin_gives_the_plain_question(self):
        unknown = self.start(moved_during_year=True)
        asked = unknown.withholding_route()
        self.assertEqual(asked["status"], "needs_facts")
        self.assertIn("where you lived before", " ".join(asked["missing"]))


class CarriedWithholdingAnswersTests(JourneyCase):
    def test_carried_tax_at_source_answers_are_dropped_when_unticked(self):
        """Reported open point: when 'tax at source' is unticked for the new year, the carried details leave the run."""
        j = self.open(2025, consent=consent())
        j.triage({**TRIAGE, "t_household": "alone", "t_withheld": "yes", "t_permit": "foreign_other", "t_gross_over": "no",
                  "t_home_office_commute": "none"})
        j.session.answer("quellensteuer", True, change=True, origin="carried and confirmed")
        j.session.answer("wt_tariff_code", "A0", origin="carried and confirmed")
        j.session.answer("wt_months_in_ch", 12, origin="carried and confirmed")
        self.assertIn("wt_tariff_code", j.effective_answers())
        j.session.answer("quellensteuer", False, change=True, origin="changed")
        self.assertNotIn("wt_tariff_code", j.session.answers)
        self.assertNotIn("wt_months_in_ch", j.effective_answers())
        row = j.vault.get("answers", "2025:wt_tariff_code")
        self.assertEqual(row["state"], "not applicable")
        self.assertIsNone(j.withholding_route())


if __name__ == "__main__":
    unittest.main()


class MissingTariffTests(JourneyCase):
    def test_a_missing_tariff_gives_cannot_quantify_yet_not_an_error(self):
        path = self.rules / "2025" / "extension-2025.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data["tables"]["tariff.dbst.income.2025"]
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        j = self.open(2025, consent=consent())
        j.triage(TRIAGE)
        answer_all(j)
        out = j.estimate(80000, children_federal=1)
        self.assertEqual(out["status"], "cannot quantify yet")
        self.assertIsNone(out["total_tax"])
        self.assertIn("not in the rules", out["reason"])
        self.assertNotIn("tariff.", out["reason"])
