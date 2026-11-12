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
                    if isinstance(node.value, str) and re.search(r"20(2\d|3\d)", node.value):
                        offenders.append(f"{path.name}:{node.lineno}: {node.value[:50]!r}")
        self.assertEqual(offenders, [])

    def test_every_skip_message_names_the_variable(self):
        for path in sorted((ROOT / "tests").glob("test_*.py")):
            text = path.read_text(encoding="utf-8")
            for match in re.finditer(r"skipUnless\((.*?)\n?\s*\)\s*\n\s*(?:class|def)", text, re.S):
                self.assertIn("TAX_SKILL_SOURCE_DIR", match.group(1), f"{path.name}: skip message must name the variable")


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
