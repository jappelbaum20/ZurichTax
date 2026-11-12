"""Regression tests for module contracts and the structured intake bank."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from intake_logic import evaluate


def load(path: str):
    # These contract files are plain JSON.
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def section(text: str, heading: str) -> str:
    pattern = r"(?ms)^" + re.escape(heading) + r"\n\n(.*?)(?=\n\n#{1,2} |\Z)"
    match = re.search(pattern, text)
    if not match:
        raise AssertionError(f"Missing section {heading!r}")
    return match.group(1).strip()


def predicate_leaves(predicate):
    if "any" in predicate or "all" in predicate:
        op = "any" if "any" in predicate else "all"
        if set(predicate) != {op} or not predicate[op]:
            raise AssertionError("Invalid compound condition")
        for member in predicate[op]:
            yield from predicate_leaves(member)
    else:
        yield predicate


class ModuleContractTests(unittest.TestCase):
    def test_exact_acceptance_rows_and_check_ids(self):
        rows = load("tests/cases/m2-source-contracts.json")
        directories = sorted(d for d in (ROOT / "modules").glob("[0-9][0-9]-*") if d.name != "00-setup")
        self.assertEqual(len(rows), 10)
        self.assertEqual(len(directories), 10)
        for row, directory in zip(rows, directories):
            with self.subTest(module=directory.name):
                module_number = row["number"].split()[0]
                self.assertTrue(directory.name.startswith(module_number + "-"))
                goal = (directory / "GOAL.md").read_text(encoding="utf-8")
                checks = (directory / "CHECKS.md").read_text(encoding="utf-8")
                self.assertEqual(section(goal, "# Goal"), row["goal"])
                self.assertEqual(section(goal, "## Definition of done"), row["definition"])
                self.assertEqual(section(goal, "## Metric"), row["metric"])
                self.assertEqual(section(checks, f'## Check ID `{module_number}-plan`'), row["reviewer"])
                self.assertTrue(section(checks, f'## Check ID `{module_number}-safety`'))
                self.assertTrue((directory / "INSTRUCTIONS.md").read_text(encoding="utf-8").strip())
                self.assertEqual(len(list(directory.glob("*.json"))), 1)
                json.loads(next(directory.glob("*.json")).read_text(encoding="utf-8"))

    @unittest.skipUnless(os.environ.get("ZURICH_TAX_BUILD_PLAN"), "optional external check: set ZURICH_TAX_BUILD_PLAN to the original build plan file")
    def test_fixture_against_original_acceptance_table(self):
        source = Path(os.environ["ZURICH_TAX_BUILD_PLAN"]).read_text(encoding="utf-8").splitlines()
        start = next(i for i, line in enumerate(source) if line.startswith("| # | Goal | Definition of done"))
        extracted = []
        for line in source[start + 2:]:
            if not line.startswith("|"):
                break
            number, goal, definition, reviewer, metric = [cell.strip() for cell in line.strip().strip("|").split("|")]
            extracted.append(dict(number=number, goal=goal, definition=definition, reviewer=reviewer, metric=metric))
        self.assertEqual(extracted, load("tests/cases/m2-source-contracts.json"))

    def test_exact_ledger_columns_and_source_locator(self):
        contract = load("modules/03-extraction/ledger-contract.json")
        self.assertEqual(contract["columns_in_order"], [
            "id", "section", "item", "amount_orig", "currency", "fx_rate", "fx_source",
            "amount_chf", "share", "chf_declared", "source_file", "page", "extracted_by",
            "reviewed_by", "status",
        ])
        self.assertEqual(contract["source_index"]["columns_in_order"][:4], ["ledger_id", "source_file", "page", "locator"])

    def test_core_module_prose_remains_platform_neutral(self):
        forbidden = ("chatgpt", "claude", "code interpreter", "artifact tool")
        for path in (ROOT / "modules").glob("*/*.md"):
            content = path.read_text(encoding="utf-8").lower()
            for term in forbidden:
                with self.subTest(path=path.name, term=term):
                    self.assertNotIn(term, content)


class IntakeBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = load("modules/01-intake/questions.json")
        cls.questions = cls.bank["questions"]
        cls.by_id = {question["id"]: question for question in cls.questions}
        cls.catalog = load("modules/02-documents/document-catalog.json")
        cls.documents = {item["id"]: item for item in cls.catalog["documents"]}

    def test_questions_are_complete_and_branches_resolve(self):
        self.assertEqual(len(self.questions), len(self.by_id))
        self.assertGreaterEqual(len(self.questions), 50)
        self.assertEqual(len(self.documents), len(self.catalog["documents"]))
        module_ids = {path.name for path in (ROOT / "modules").glob("[0-9][0-9]-*")}
        prior = set()
        actual_document_refs = {ident: set() for ident in self.documents}
        for item in self.questions:
            ident = item["id"]
            with self.subTest(question=ident):
                self.assertTrue({"id", "text", "why_it_matters", "answer_type", "triggers", "skip_if"} <= set(item))
                self.assertTrue(item["text"] and item["why_it_matters"] and item["triggers"])
                self.assertIn(item["answer_type"], {"boolean", "single_choice", "text", "integer", "list", "account_list", "money_list"})
                if item["answer_type"] == "single_choice":
                    self.assertGreaterEqual(len(item["options"]), 2)
                if item["skip_if"] is not None:
                    for leaf in predicate_leaves(item["skip_if"]):
                        self.assertIn(leaf["question"], prior, "skip conditions must reference earlier questions")
                        self.assertEqual(leaf["op"], "equals")
                        self.assertIn("value", leaf)
                for trigger in item["triggers"]:
                    kind, target = trigger["target"].split(":", 1)
                    self.assertIn(kind, {"module", "document"})
                    self.assertIn(target, module_ids if kind == "module" else self.documents)
                    if kind == "document":
                        actual_document_refs[target].add(ident)
                    for leaf in predicate_leaves(trigger["when"]):
                        self.assertIn(leaf["question"], self.by_id)
                        self.assertIn(leaf["op"], {"answered", "equals"})
                prior.add(ident)
        for ident, document in self.documents.items():
            with self.subTest(document=ident):
                self.assertTrue(actual_document_refs[ident])
                self.assertEqual(set(document["trigger_question_ids"]), actual_document_refs[ident])

    def test_required_scope_flags_reference_real_questions(self):
        flags = self.bank["scope_flags"]
        self.assertTrue({"married", "owner", "quellensteuer", "foreign_accounts", "moved", "cross_border_move", "foreign_property", "self_employment", "active_business_owner"} <= set(flags))
        for condition in flags.values():
            for leaf in predicate_leaves(condition):
                self.assertIn(leaf["question"], self.by_id)

    def test_unknown_and_compound_skip_conditions_fail_closed(self):
        skip = self.by_id["commute_details"]["skip_if"]
        answered = lambda value: {"status": "answered", "value": value}
        self.assertIsNone(evaluate(skip, {}))
        self.assertTrue(evaluate(skip, {"employed": answered(False)}))
        self.assertIsNone(evaluate(skip, {"employed": answered(True)}))
        self.assertTrue(evaluate(skip, {"employed": answered(True), "commute": answered(False)}))
        self.assertFalse(evaluate(skip, {"employed": answered(True), "commute": answered(True)}))
        self.assertFalse(evaluate({"question": "x", "op": "answered"}, {"x": {"status": "not applicable"}}))
        self.assertIsNone(evaluate({"question": "x", "op": "equals", "value": False}, {"x": {"status": "pending"}}))

    def test_only_matched_answers_activate_document_triggers(self):
        item = self.by_id["foreign_accounts"]
        trigger = next(trigger for trigger in item["triggers"] if trigger["target"] == "document:foreign-accounts")
        condition = trigger["when"]
        self.assertIsNone(evaluate(condition, {}))
        self.assertFalse(evaluate(condition, {"foreign_accounts": {"status": "answered", "value": False}}))
        self.assertTrue(evaluate(condition, {"foreign_accounts": {"status": "answered", "value": True}}))


if __name__ == "__main__":
    unittest.main()
