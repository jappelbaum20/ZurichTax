"""No internal terms in anything the taxpayer reads. Fictional data only."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.pipeline_state import load_pipeline  # noqa: E402
from tools.run_session import STEP_NAMES, RunSession, load_stages, resume_card  # noqa: E402

INTERNAL = re.compile(r"module|ledger|predicate|\[PENDING\]|handoff|worker|reviewer", re.I)
PIPELINE = load_pipeline(ROOT / "orchestration/pipeline.json")


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def pick(item, keys):
    return {k: item[k] for k in keys if k in item}


class UserTextTests(unittest.TestCase):
    def assert_clean(self, label, text):
        found = INTERNAL.search(text)
        self.assertIsNone(found, f"{label}: internal term {found and found.group()!r} in {text!r}")

    def test_question_texts(self):
        bank = load("modules/01-intake/questions.json")
        for q in bank["questions"]:
            shown = pick(q, ("text", "term_de", "example", "why_it_matters", "choices", "unsure", "input_hint"))
            if "master_data" in q:
                shown["identifier_name"] = q["master_data"].get("identifier_name")
            for text in strings(shown):
                self.assert_clean(q["id"], text)
        for section in bank["sections"]:
            for text in strings(pick(section, ("label", "intro"))):
                self.assert_clean(section["id"], text)

    def test_triage_texts(self):
        triage = load("modules/01-intake/guidance/triage.json")
        shown = {"questions": [{k: v for k, v in q.items() if k not in ("signals", "ask_if", "seeds", "id", "unsure_signal")}
                               for q in triage["questions"]],
                 "signals": [s["reason"] for q in triage["questions"] for s in [*q["signals"].values(), q["unsure_signal"]]],
                 "results": triage["results"]}
        for text in strings(shown):
            self.assert_clean("triage", text)

    def test_stage_texts_and_step_names(self):
        for stage in load_stages():
            for text in strings(pick(stage, ("name", "summary"))):
                self.assert_clean(stage["id"], text)
        for name in STEP_NAMES.values():
            self.assert_clean("step name", name)

    def test_catalogue_texts(self):
        catalog = load("modules/02-documents/document-catalog.json")
        for doc in catalog["documents"]:
            shown = pick(doc, ("name_de", "name_en", "description", "issuer", "how_to_get", "usually_arrives",
                               "topic", "why_needed", "if_missing"))
            for text in strings(shown):
                self.assert_clean(doc["id"], text)
        for text in strings([catalog["topics"], catalog["statuses_plain"]]):
            self.assert_clean("catalogue", text)

    def test_resume_cards_and_checklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = RunSession.start(PIPELINE, Path(tmp) / "s", tax_year=2025, run_kind="synthetic", taxpayer_id="t-1")
            texts = []
            for step in (lambda s: None, lambda s: s.begin("01-intake", worker_id="w-1"),
                         lambda s: s.answer("employed", True), lambda s: s.answer("quellensteuer", status="pending"),
                         lambda s: s.set_document("salary", "pending", owner="Alex (fictional)", reason="not received")):
                step(session)
                card = resume_card(session)
                texts += [card["text"], card["progress"], card["stage"], card["next_action"],
                          *(m["what"] for m in card["missing"]), *card["done"]]
                texts.append(session.checklist()["text"])
            other = RunSession.start(PIPELINE, Path(tmp) / "o", tax_year=2025, run_kind="synthetic", taxpayer_id="t-1")
            other.set_triage({"t_canton": "no"})
            texts.append(resume_card(other)["text"])
        for text in texts:
            self.assert_clean("card", text)

    def test_withholding_texts_and_route_output(self):
        for path in ("modules/01-intake/USER-TEXTS.md", "modules/06-optimization/USER-TEXTS.md", "modules/08-filing/USER-TEXTS.md",
                     "modules/10-archive/USER-TEXTS.md", "modules/00-setup/USER-TEXTS.md"):
            self.assert_clean(path, (ROOT / path).read_text(encoding="utf-8"))
        from decimal import Decimal as D
        from tools.withholding import decide_route
        from tools.withholding.compare import compare_voluntary_nov
        facts = {"permit": "permit_b", "withheld": True, "civil_status": "single", "gross_income": D(130000), "other_income": D(0),
                 "wealth": D(0), "self_employment": False, "vst_refund": False, "previously_in_nov": False, "months_liable": 12}
        self.assert_clean("route", decide_route(facts).text())
        self.assert_clean("route needs facts", decide_route({"permit": "permit_b", "withheld": True}).text())
        self.assert_clean("comparison", compare_voluntary_nov(net_salary=80000, withheld_tax=9000, municipality="Zürich").text())
        for item in load("modules/06-optimization/lever-catalog.json")["levers"]:
            for suggestion in item.get("suggestions", []):
                self.assert_clean(suggestion["id"], suggestion["title"] + " " + suggestion["text"])

    def test_archive_and_journey_texts(self):
        import re as _re
        from decimal import Decimal as D
        from tools import archive
        rows = [{"field": "total_tax", "filed": D(9000), "estimate": D(9000), "assessment": D(9100), "final_bill": D(9120),
                 "assessment_vs_filed": D(100), "final_vs_estimate": D(120), "final_vs_assessment": D(20)}]
        self.assert_clean("variance", archive.variance_text(2025, rows))
        self.assert_clean("variance empty", archive.variance_text(2025, []))
        source = (ROOT / "tools" / "journey.py").read_text(encoding="utf-8")
        messages = _re.findall(r'(?:JourneyError|FilingBlocked|PackNotReady)\(\s*f?"([^"]+)"', source)
        self.assertGreater(len(messages), 8)
        for message in messages:
            self.assert_clean("journey message", message)

    def test_every_message_the_journey_can_show_is_plain(self):
        """Every JourneyError, gate and blocked text, and every message of the saved run, in a taxpayer's words."""
        import ast
        from tools.journey import PLAIN_ERRORS, PLAIN_FALLBACK, plain_error
        strict = re.compile(r"module|ledger|predicate|PENDING|handoff|worker|reviewer|artifact|downstream|dependenc|"
                            r"reopen|escalat|gated|pipeline|hash|\b\d\d-[a-z]|_[a-z]+\(|\w+_\w+|mark_|sha256|json", re.I)

        def check(label, text):
            found = strict.search(text)
            self.assertIsNone(found, f"{label}: internal term {found and found.group()!r} in {text!r}")

        tree = ast.parse((ROOT / "tools" / "journey.py").read_text(encoding="utf-8"))
        texts = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("JourneyError", "FilingBlocked", "PackNotReady"):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant) and isinstance(part.value, str):
                        texts.append(part.value)
        self.assertGreater(len(texts), 12)
        for text in texts:
            check("journey error", text)
        # every message the saved run can raise maps to its own plain text (or the plain fallback), never to itself
        run_tree = ast.parse((ROOT / "tools" / "pipeline_state.py").read_text(encoding="utf-8"))
        raised = [part.value for node in ast.walk(run_tree) if isinstance(node, ast.Call)
                  and getattr(node.func, "id", "") == "PipelineError"
                  for part in ast.walk(node) if isinstance(part, ast.Constant) and isinstance(part.value, str)]
        self.assertGreater(len(raised), 30)
        mapped = 0
        for message in raised:
            plain = plain_error(ValueError(message))
            check("saved run message", plain)
            mapped += plain != PLAIN_FALLBACK
        self.assertGreaterEqual(mapped, 14)
        for _, plain in PLAIN_ERRORS:
            check("plain error", plain)
        check("fallback", PLAIN_FALLBACK)

    def test_the_paths_that_used_to_show_saved_run_messages_now_show_plain_ones(self):
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "tests"))
        from test_end_to_end import JourneyCase, consent
        from tools.journey import JourneyError

        class Case(JourneyCase):
            def runTest(self):
                pass
        case = Case()
        case.setUp()
        j = case.open(2025, consent=consent())
        seen = []
        for call in (lambda: j.approve("06-optimization", taxpayer_said_yes=True),
                     lambda: j.approve("01-intake", taxpayer_said_yes=True),
                     lambda: j.approve("08-filing", taxpayer_said_yes=True)):
            with self.assertRaises(JourneyError) as caught:
                call()
            seen.append(str(caught.exception))
            self.assert_clean("journey path", seen[-1])
            self.assertNotRegex(seen[-1], r"\d\d-[a-z]|artifact|dependenc")
        self.assertEqual(len(seen), 3)

    def test_an_edited_approved_sheet_and_the_other_fill_problems_show_plain_words(self):
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "tests"))
        from test_end_to_end import JourneyCase, consent
        from tools.journey import JourneyError, plain_fill_error

        from tools import form_filler as ff

        class Case(JourneyCase):
            def runTest(self):
                pass
        case = Case()
        case.setUp()
        j = case.run_2025(consent())
        sheet = j.out_dir / "entry-sheet.json"
        original = sheet.read_text(encoding="utf-8")
        seen = []

        def attempt(label):
            with self.assertRaises(JourneyError) as caught:
                j.approved_fill_list()
            seen.append(str(caught.exception))
            self.assert_clean(label, seen[-1])
            self.assertNotRegex(seen[-1], r"cannot be checked|artifact|reopened|08-filing|downstream|FillError")
        sheet.write_text(original.replace('"chf": "', '"chf": "1'), encoding="utf-8")      # the sheet is edited by hand
        attempt("edited sheet")
        sheet.write_text("{ this is not json", encoding="utf-8")
        attempt("damaged sheet")
        sheet.unlink()
        attempt("missing sheet")
        self.assertGreaterEqual(len(set(seen)), 1)
        # the messages of the filler itself, each triggered through its own check, are plain too
        for message in ("entry sheet lists a twice", "entry sheet is malformed: x", "screen map is for a different tax year",
                        "no form field for approved figure(s): a", "nothing to fill", "the final entry sheet has not been approved by the taxpayer",
                        "the entry sheet is not part of the approved files"):
            self.assert_clean("fill message", plain_fill_error(ff.FillError(message)))

    def test_the_reconciliation_names_fields_like_the_entry_sheet(self):
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "tests"))
        from test_end_to_end import ENTRIES, JourneyCase, consent

        class Case(JourneyCase):
            def runTest(self):
                pass
        case = Case()
        case.setUp()
        j = case.run_2025(consent())
        result = j.submit_reconciliation()
        text = Path(result.files["reconciliation.txt"]).read_text(encoding="utf-8")
        self.assertIn("Form ", text)
        self.assertIn(", no. ", text)
        for key in ENTRIES:
            self.assertNotIn(key, text)                       # internal keys stay in the files
        self.assertIn("the figure kept as filed", text)
        self.assert_clean("reconciliation", text)

    def test_messages_that_come_back_from_the_calculations_are_plain_for_missing_and_odd_facts(self):
        import sys as _sys
        _sys.path.insert(0, str(ROOT / "tests"))
        from test_end_to_end import consent, reviewed_rules_root
        from tools.comparisons import REGISTRY
        from tools.journey import Journey

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        j = Journey.open(folder / "p", 2025, consent=consent(), rules_root=reviewed_rules_root(folder), run_kind="synthetic")
        technical = re.compile(r"Decimal|TypeError|KeyError|keyword|argument|Traceback|None|_[a-z]+_")
        odd = [None, "", "abc", -1, [], {}, True, 3.5]
        shown = []
        for value in odd:
            for estimate in (j.estimate(value), j.estimate(80000, None, value)):
                shown.append(str(estimate.get("message") or estimate.get("reason") or "ok"))
        for cid in REGISTRY:
            shown.append(j.run_choice(cid, {})["text"])
            for value in odd:
                shown.append(j.run_choice(cid, {"public_transport_cost": value, "net_salary": value, "children": value})["text"])
        shown.append(j.run_voluntary_assessment()["text"])
        shown.append(j.run_voluntary_assessment(net_salary="abc")["text"])
        shown.append(j.run_voluntary_assessment(net_salary=[])["text"])
        for text in shown:
            self.assertTrue(text.strip())
            self.assert_clean("calculation message", text)
            self.assertIsNone(technical.search(text), text)

    def test_the_check_catches_internal_terms(self):
        for bad in ("the module list", "see the Ledger", "a predicate", "[PENDING] item", "handoff", "worker", "reviewer"):
            with self.assertRaises(AssertionError):
                self.assert_clean("self-test", bad)


if __name__ == "__main__":
    unittest.main()
