"""Explanations of tax terms come from the year's glossary, name an official page and take amounts from the claims."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import explain as ex  # noqa: E402
from tools.comparisons._core import ClaimBook  # noqa: E402

SOURCE_DIR = Path(os.environ.get("TAX_SKILL_SOURCE_DIR", ROOT / "no-source-cache"))
GLOSSARY = json.loads((ROOT / "rules/2025/glossary-2025.json").read_text(encoding="utf8"))
RULES = json.loads((ROOT / "rules/2025/zh-2025.json").read_text(encoding="utf8"))


class GlossaryStructureTests(unittest.TestCase):
    def test_the_2025_glossary_has_no_structural_problem(self):
        self.assertEqual(ex.structure_problems(2025), [])
        self.assertGreaterEqual(len(GLOSSARY["entries"]), 30)

    def test_every_entry_cites_a_pinned_official_document_and_a_page(self):
        lock = json.loads((ROOT / "rules/2025/source-lock-2025.json").read_text(encoding="utf8"))["documents"]
        for entry in GLOSSARY["entries"]:
            source = entry["source"]
            self.assertIn(source["document_id"], lock, entry["id"])
            self.assertTrue(1 <= source["pdf_page"] <= lock[source["document_id"]]["pdf_pages"], entry["id"])

    def test_no_explanation_carries_an_amount(self):
        for entry in GLOSSARY["entries"]:
            self.assertNotRegex(entry["plain"], r"CHF|%|\d{3}", entry["id"])

    def test_a_broken_glossary_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "rules/2025", root / "2025")
            data = json.loads(json.dumps(GLOSSARY))
            data["entries"][0]["plain"] = "You can deduct CHF 7000."
            data["entries"][1]["source"]["pdf_page"] = 99
            data["entries"][2]["figures"] = [{"claim_id": "no.such.claim", "label": "x"}]
            data["entries"][3]["also"] = [data["entries"][4]["term"]]
            (root / "2025/glossary-2025.json").write_text(json.dumps(data), encoding="utf8")
            problems = "\n".join(ex.structure_problems(2025, root))
        for expected in ("must not carry an amount", "page 99 is not a page", "no.such.claim", "is also a name of"):
            self.assertIn(expected, problems)


class ExplainTests(unittest.TestCase):
    def test_journey_loads_claims_only_when_the_answer_uses_figures(self):
        from tools.journey import Journey
        journey = SimpleNamespace(year=2025, rules_root=None, source_dir=None, require_sources=False)
        with patch.object(ClaimBook, "load", wraps=ClaimBook.load) as load:
            self.assertFalse(Journey.explain(journey, "unknown topic")["found"])
            self.assertTrue(Journey.explain(journey, "Schuldzinsen")["source"]["url"])
            load.assert_not_called()
            self.assertTrue(Journey.explain(journey, "pillar 3a")["figures"])
            load.assert_called_once_with(2025, None, None, require_sources=False)

    def test_claims_from_another_year_cannot_supply_an_answer(self):
        with self.assertRaises(ex.GlossaryError):
            ex.explain("pillar 3a", 2025, book=ClaimBook.load(2031))

    def test_a_term_is_found_by_its_german_name_its_english_name_and_without_umlauts(self):
        for term in ("Säule 3a", "pillar 3a", "saeule 3a", "SAULE-3A", "third pillar"):
            self.assertEqual(ex.explain(term, 2025)["id"], "saeule-3a", term)
        self.assertEqual(ex.explain("imputed rental value", 2025)["id"], "eigenmietwert")
        self.assertEqual(ex.explain("Kinderdrittbetreuungskosten", 2025)["id"], "kinderbetreuung")

    def test_the_answer_names_the_year_the_guide_and_the_page(self):
        answer = ex.explain("Eigenmietwert", 2025)
        self.assertTrue(answer["found"])
        self.assertEqual(answer["source"]["page"], 28)
        self.assertIn("zh.ch", answer["source"]["url"])
        self.assertIn("tax year 2025", answer["text"])
        self.assertIn("page 28", answer["text"])

    def test_amounts_come_from_the_claims_with_their_own_page(self):
        answer = ex.explain("pillar 3a", 2025)
        by_id = {f["claim_id"]: f for f in answer["figures"]}
        claim = RULES["claims"]["pillar3a.covered.maximum"]
        figure = by_id["pillar3a.covered.maximum"]
        self.assertIn(f"{int(claim['value']):,}".replace(",", "'"), figure["amount"])
        self.assertEqual(figure["source"]["page"], claim["source"]["pdf_page"])
        self.assertEqual(by_id["pillar3a.uncovered.rate"]["amount"], "20%")
        self.assertIn(figure["amount"], answer["text"])

    def test_cantonal_and_federal_amounts_are_told_apart(self):
        figures = {f["claim_id"]: f for f in ex.explain("commute", 2025)["figures"]}
        self.assertEqual(figures["commute.cap.zh"]["applies_to"], "cantonal and municipal tax")
        self.assertEqual(figures["commute.cap.dbst"]["applies_to"], "federal tax")

    def test_an_unknown_term_gets_no_explanation_only_the_rule_for_answering(self):
        answer = ex.explain("gym membership", 2025)
        self.assertFalse(answer["found"])
        self.assertNotIn("plain", answer)
        for expected in ("official", "name the document", "Do not answer from memory", "advisor"):
            self.assertIn(expected, answer["text"])

    def test_a_vague_word_that_fits_several_terms_is_not_guessed(self):
        self.assertFalse(ex.explain("Abzug", 2025)["found"])
        self.assertFalse(ex.explain("", 2025)["found"])

    def test_a_year_without_a_glossary_says_so(self):
        answer = ex.explain("Eigenmietwert", 2031)
        self.assertFalse(answer["found"])
        self.assertIn("no glossary for tax year 2031", answer["text"])

    def test_a_candidate_pack_marks_its_amounts_provisional(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "rules/2025", root / "2025")
            pack = json.loads((root / "2025/pack.json").read_text(encoding="utf8"))
            pack["status"] = "candidate"
            (root / "2025/pack.json").write_text(json.dumps(pack), encoding="utf8")
            answer = ex.explain("pillar 3a", 2025, root=root, book=ClaimBook.load(2025, root))
        self.assertIn("provisional", answer["label"].lower())
        self.assertIn("provisional", answer["text"].lower())

    def test_the_command_line_prints_the_answer(self):
        run = subprocess.run([sys.executable, str(ROOT / "tools/explain.py"), "--year", "2025", "Fristerstreckung"],
                             capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("page 7", run.stdout)
        miss = subprocess.run([sys.executable, str(ROOT / "tools/explain.py"), "--year", "2025", "gym"],
                              capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(miss.returncode, 2)


class InstructionTests(unittest.TestCase):
    def test_the_main_instructions_bind_explanations_to_official_sources(self):
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf8")
        section = agents.split("## Answering the taxpayer's questions")[1].split("\n## ")[0]
        for expected in ("tools/explain.py", "official guide", "zh.ch", "estv.admin.ch", "Name", "memory are not sources",
                         "Do not guess", "tax year"):
            self.assertIn(expected, section)

    def test_the_journey_exposes_explain(self):
        from tools.journey import Journey
        self.assertTrue(callable(Journey.explain))
        self.assertIn("explain(term)", (ROOT / "docs/JOURNEY.md").read_text(encoding="utf8"))


@unittest.skipUnless((SOURCE_DIR / "zh-wegleitung-2025.pdf").is_file() and shutil.which("pdftotext"),
                     "needs TAX_SKILL_SOURCE_DIR (the pinned official PDF cache) and pdftotext on PATH (Poppler; Windows: scoop install poppler, Linux: apt install poppler-utils)")
class GlossarySourceTests(unittest.TestCase):
    def test_every_quote_is_on_its_cited_page_of_the_pinned_guide(self):
        self.assertEqual(ex.source_problems(2025, SOURCE_DIR), [])

    def test_a_wrong_page_and_a_changed_file_are_caught(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rules"
            shutil.copytree(ROOT / "rules/2025", root / "2025")
            data = json.loads(json.dumps(GLOSSARY))
            data["entries"][0]["source"]["pdf_page"] = 30
            (root / "2025/glossary-2025.json").write_text(json.dumps(data), encoding="utf8")
            problems = ex.source_problems(2025, SOURCE_DIR, root)
            self.assertEqual(len(problems), 1)
            self.assertIn("quote not found on page 30", problems[0])
            cache = Path(tmp) / "cache"
            cache.mkdir()
            with (cache / "zh-wegleitung-2025.pdf").open("wb") as out:
                out.write((SOURCE_DIR / "zh-wegleitung-2025.pdf").read_bytes() + b"x")
            self.assertTrue(all("does not match the pinned hash" in p for p in ex.source_problems(2025, cache)))


if __name__ == "__main__":
    unittest.main()
