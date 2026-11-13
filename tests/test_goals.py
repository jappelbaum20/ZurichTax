"""Checks for the goals that had no test of their own: G1 (no hard-coded year, skip messages), G7 (master data
questions), G8 (catalogue fields) and G11 (safety kept). Fictional data only."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import form_filler as ff  # noqa: E402
from tools.journey import CREDENTIAL, Journey, JourneyError  # noqa: E402
from tools.mock_online_form import MockOnlineForm  # noqa: E402
from tools import screen_map as smap  # noqa: E402


def load(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class G1Tests(unittest.TestCase):
    def test_no_hard_coded_tax_year_in_tools(self):
        """`grep -rn 2025 tools/` finds nothing, and no tax-year-looking number is coded in a tool."""
        import ast
        offenders = []
        for path in sorted((ROOT / "tools").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            offenders += [f"{path.name}:{n}" for n, line in enumerate(text.splitlines(), 1) if "2025" in line]
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.Constant):
                    if isinstance(node.value, int) and not isinstance(node.value, bool) and 2020 <= node.value <= 2040:
                        offenders.append(f"{path.name}:{node.lineno}: {node.value}")
                    if isinstance(node.value, str) and re.search(r"\b20(2\d|3\d)\b", node.value):
                        offenders.append(f"{path.name}:{node.lineno}: {node.value[:50]!r}")
        self.assertEqual(offenders, [])

    def test_every_skip_message_names_the_variable(self):
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"skipUnless\((.*?)\n?\s*\)\s*\n\s*(?:class|def)", text, re.S):
                if re.search(r"SOURCE_DIR|CACHE|pdftotext", match.group(1)):
                    self.assertIn("TAX_SKILL_SOURCE_DIR", match.group(1), f"{path.name}: skip message must name the variable")
                else:                                  # a skip for another tool must name that tool
                    self.assertRegex(match.group(1), r"needs a POSIX sh", f"{path.name}: skip message must name the tool")

    def test_a_skip_that_needs_pdftotext_names_the_variable_too(self):
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"skipUnless\((.*?)\n?\s*\)\s*\n\s*(?:class|def)", text, re.S):
                if "pdftotext" in match.group(1):
                    self.assertIn("TAX_SKILL_SOURCE_DIR", match.group(1), f"{path.name}: name the variable and the tool")

    def test_a_skip_that_needs_pdftotext_says_where_to_get_it(self):
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"skipUnless\((.*?)\n?\s*\)\s*\n\s*(?:class|def)", text, re.S):
                if "pdftotext" in match.group(1):
                    self.assertIn("Poppler", match.group(1), f"{path.name}: the skip message must say how to get pdftotext")

    def test_gitattributes_pins_lf(self):
        text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("* text=auto eol=lf", text)

    def test_no_yaml_file_holds_json(self):
        skip = {".git", "profile", "documents", "output", "__pycache__", "node_modules"}
        bad = []
        for path in ROOT.rglob("*"):
            if path.suffix.lower() in (".yaml", ".yml") and path.is_file()                     and not skip & set(path.relative_to(ROOT).parts):
                try:
                    json.loads(path.read_text(encoding="utf-8"))
                    bad.append(path.relative_to(ROOT).as_posix())
                except ValueError:
                    pass
        self.assertEqual(bad, [])

    def test_one_lean_ci_workflow(self):
        files = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
        self.assertEqual([f.name for f in files], ["tests.yml"])
        text = files[0].read_text(encoding="utf-8")
        self.assertIn("cancel-in-progress: true", text)
        self.assertIn("pull_request.draft == false", text)
        self.assertIn("branches: [main]", text)
        self.assertEqual(text.count("paths-ignore:"), 2)
        self.assertEqual(len(re.findall(r"^  [a-z0-9_-]+:\s*$", text.split("jobs:")[1], re.M)), 1)


class G7Tests(unittest.TestCase):
    def test_master_data_questions_exist(self):
        ids = {q["id"] for q in load("modules/01-intake/questions.json")["questions"]}
        for qid in ("ahv_number", "date_of_birth", "refund_iban", "employer_name", "health_insurer", "pension_fund_name",
                    "pillar_3a_provider", "municipality_dec31", "confession"):
            self.assertIn(qid, ids)


class G8Tests(unittest.TestCase):
    def test_every_catalogue_entry_has_all_eight_fields(self):
        docs = load("modules/02-documents/document-catalog.json")["documents"]
        self.assertGreaterEqual(len(docs), 40)
        for doc in docs:
            with self.subTest(doc["id"]):
                for key in ("name_de", "name_en", "issuer", "how_to_get", "usually_arrives", "requirement", "scope",
                            "why_needed", "if_missing"):
                    self.assertTrue(str(doc.get(key, "")).strip(), key)
                self.assertIn(doc["requirement"], ("required", "optional"))
                self.assertIn(doc["scope"], ("person", "household"))


class G11Tests(unittest.TestCase):
    def test_no_code_path_asks_for_or_types_credentials(self):
        for path in sorted((ROOT / "tools").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"\binput\(|getpass", f"{path.name} must not prompt")
        # the filler's driver has no way to type a credential or submit
        for name in ("press_submit", "submit", "type_credential", "upload"):
            self.assertFalse(hasattr(ff.FillRunner, name))
        self.assertFalse({"submit", "press_submit", "type_credential"} & set(ff.Driver.__dict__))
        source = (ROOT / "tools" / "form_filler.py").read_text(encoding="utf-8")
        self.assertNotIn("type_credential", source)
        self.assertNotIn("press_submit", source)

    def test_credential_words_in_a_source_are_refused(self):
        self.assertTrue(CREDENTIAL.search("my password is x"))
        self.assertTrue(CREDENTIAL.search("Zugangscode"))
        bad = json.loads(json.dumps(smap.load(year=2025)))
        bad["fields"][0]["label"] = "Access code"
        with self.assertRaises(smap.ScreenMapError):
            smap.validate(bad)


if __name__ == "__main__":
    unittest.main()


class GoalEvidenceTests(unittest.TestCase):
    def test_every_test_id_exists(self):
        text = (ROOT / "docs" / "GOAL-EVIDENCE.md").read_text(encoding="utf-8")
        ids = set(re.findall(r"`(tests/[\w./]+::\w+::\w+)`", text))
        self.assertGreater(len(ids), 40)
        missing = []
        for item in sorted(ids):
            path, cls, name = item.split("::")
            source = (ROOT / path).read_text(encoding="utf-8") if (ROOT / path).is_file() else ""
            if not (re.search(rf"^class {cls}\b", source, re.M) and re.search(rf"def {name}\(", source)):
                missing.append(item)
        self.assertEqual(missing, [])

    def test_every_goal_has_rows(self):
        text = (ROOT / "docs" / "GOAL-EVIDENCE.md").read_text(encoding="utf-8")
        for n in range(1, 15):
            self.assertIn(f"| G{n} |", text)
        for row in text.splitlines():
            if re.match(r"\| G\d+ \|", row):
                self.assertRegex(row, r"\| (met|partly|not met) \|")
