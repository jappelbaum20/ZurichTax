"""Validate the pipeline schema and exercise real state-machine safeguards."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from tools.pipeline_state import PipelineError, PipelineRun, artifact_hash, load_pipeline, validate_pipeline


ROOT = Path(__file__).resolve().parents[1]
PIPELINE_FILE = ROOT / "orchestration/pipeline.yaml"
SCHEMA_FILE = ROOT / "schemas/pipeline.schema.json"


class PipelineSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pipeline = load_pipeline(PIPELINE_FILE)
        cls.schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def test_published_pipeline_validates_and_references_contract_files(self):
        self.validator.validate(self.pipeline)
        for module in self.pipeline["modules"]:
            for key in ("goal", "instructions", "checks"):
                self.assertTrue((ROOT / module[key]).is_file(), module[key])
            check_text = (ROOT / module["checks"]).read_text(encoding="utf-8")
            for check_id in module["check_ids"]:
                self.assertIn(check_id, check_text)

    def test_invalid_contracts_rejected_by_schema_and_runtime(self):
        cases = []
        modified = copy.deepcopy(self.pipeline)
        modified["modules"][1]["depends_on"] = []
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["modules"][0], modified["modules"][1] = modified["modules"][1], modified["modules"][0]
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["modules"][5]["requires_taxpayer_approval"] = False
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["modules"][7]["check_ids"].pop()
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["workflow"]["review_policy"]["failed_rounds_before_escalation"] = 3
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["workflow"]["approval_policy"]["synthetic_approval_real_run"] = True
        cases.append(modified)
        modified = copy.deepcopy(self.pipeline)
        modified["modules"].append(copy.deepcopy(modified["modules"][-1]))
        cases.append(modified)
        for candidate in cases:
            with self.subTest(candidate=candidate):
                self.assertFalse(self.validator.is_valid(candidate))
                with self.assertRaises(PipelineError):
                    validate_pipeline(candidate)

    def test_duplicate_keys_are_rejected_by_loader(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.yaml"
            path.write_text('{"contract": 1, "contract": 2}', encoding="utf-8")
            with self.assertRaises(PipelineError):
                load_pipeline(path)


class PipelineStateTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = load_pipeline(PIPELINE_FILE)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.paths = {}
        for module in self.pipeline["modules"]:
            module_id = module["id"]
            path = self.directory / f"{module_id}.txt"
            path.write_text(f"Synthetic output for {module_id}", encoding="utf-8")
            self.paths[module_id] = path
        self.run = self.new_run()

    def new_run(self, kind="synthetic"):
        return PipelineRun(self.pipeline, tax_year=2030, run_kind=kind, taxpayer_id="taxpayer-actor")

    def checks(self, module_id, verdict="pass", evidence="Source and criterion independently checked"):
        module = next(module for module in self.pipeline["modules"] if module["id"] == module_id)
        return {check_id: {"verdict": verdict, "evidence": evidence} for check_id in module["check_ids"]}

    def submit(self, run, module_id):
        run.begin(module_id, worker_id="worker-session")
        return run.submit_for_review(module_id, artifacts={"module-output.txt": self.paths[module_id]})

    def pass_review(self, run, module_id):
        return run.review(module_id, reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks(module_id))

    def approval(self, run, module_id):
        return {
            "actor_id": run.taxpayer_id,
            "actor_role": "taxpayer",
            "explicit": True,
            "run_id": run.run_id,
            "run_kind": run.run_kind,
            "module_id": module_id,
            "tax_year": run.tax_year,
            "artifact_hash": run.status(module_id)["artifact_hash"],
        }

    def finish(self, run, module_id):
        self.submit(run, module_id)
        self.assertTrue(self.pass_review(run, module_id))
        module = next(m for m in self.pipeline["modules"] if m["id"] == module_id)
        if module["requires_taxpayer_approval"]:
            run.approve(module_id, self.approval(run, module_id))
        run.close(module_id)

    def test_dependency_closure_and_gate(self):
        with self.assertRaises(PipelineError):
            self.run.begin("02-documents", worker_id="worker-session")
        self.submit(self.run, "01-intake")
        with self.assertRaises(PipelineError):
            self.run.close("01-intake")
        self.assertTrue(self.pass_review(self.run, "01-intake"))
        with self.assertRaises(PipelineError):
            self.run.close("01-intake")
        with self.assertRaises(PipelineError):
            self.run.begin("02-documents", worker_id="worker-session")
        self.run.approve("01-intake", self.approval(self.run, "01-intake"))
        self.run.close("01-intake")
        self.run.begin("02-documents", worker_id="worker-session")
        self.assertEqual(self.run.status("02-documents")["state"], "in progress")

    def test_all_three_gates_require_approval_before_close(self):
        for module in self.pipeline["modules"]:
            module_id = module["id"]
            self.submit(self.run, module_id)
            self.assertTrue(self.pass_review(self.run, module_id))
            if module["requires_taxpayer_approval"]:
                with self.subTest(module=module_id), self.assertRaises(PipelineError):
                    self.run.close(module_id)
                self.run.approve(module_id, self.approval(self.run, module_id))
            self.run.close(module_id)

    def test_review_requires_distinct_reviewer_and_every_evidenced_check(self):
        self.submit(self.run, "01-intake")
        with self.assertRaises(PipelineError):
            self.run.review("01-intake", reviewer_id=" worker-session ", reviewer_role="reviewer", checks=self.checks("01-intake"))
        with self.assertRaises(PipelineError):
            self.run.review("01-intake", reviewer_id="reviewer-session", reviewer_role="worker", checks=self.checks("01-intake"))
        self.assertEqual(self.run.status("01-intake")["state"], "in review")
        for bad in (
            {"01-plan": {"verdict": "pass", "evidence": "verified"}},
            self.checks("01-intake", verdict="unverified"),
            self.checks("01-intake", evidence=" "),
            {**self.checks("01-intake"), "extra": {"verdict": "pass", "evidence": "x"}},
        ):
            with self.subTest(checks=bad):
                run = self.new_run()
                self.submit(run, "01-intake")
                self.assertFalse(run.review("01-intake", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=bad))
                self.assertEqual(run.status("01-intake")["state"], "changes requested")
                with self.assertRaises(PipelineError):
                    run.close("01-intake")

    def test_two_failed_rounds_escalate_and_block_until_taxpayer_resolution(self):
        self.submit(self.run, "01-intake")
        for round_no in (1, 2):
            self.assertFalse(self.run.review("01-intake", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks("01-intake", verdict="fail")))
            self.assertEqual(self.run.status("01-intake")["failed_rounds"], round_no)
            if round_no == 1:
                self.run.resume("01-intake", worker_id="worker-session")
                self.run.submit_for_review("01-intake", artifacts={"module-output.txt": self.paths["01-intake"]})
        self.assertTrue(self.run.status("01-intake")["escalation_required"])
        with self.assertRaises(PipelineError):
            self.run.resume("01-intake", worker_id="worker-session")
        with self.assertRaises(PipelineError):
            self.run.resolve_escalation("01-intake", actor_id="other", actor_role="taxpayer", explicit=True, resolution="Proceed")
        with self.assertRaises(PipelineError):
            self.run.resolve_escalation("01-intake", actor_id="taxpayer-actor", actor_role="taxpayer", explicit=False, resolution="Proceed")
        self.run.resolve_escalation("01-intake", actor_id="taxpayer-actor", actor_role="taxpayer", explicit=True, resolution="Review the corrected work")
        self.assertEqual(self.run.status("01-intake")["total_failed_rounds"], 2)
        self.run.resume("01-intake", worker_id="worker-session")
        self.run.submit_for_review("01-intake", artifacts={"module-output.txt": self.paths["01-intake"]})
        self.assertTrue(self.pass_review(self.run, "01-intake"))

    def test_approval_scope_and_synthetic_approval_replay(self):
        synthetic = self.run
        self.submit(synthetic, "01-intake")
        self.pass_review(synthetic, "01-intake")
        valid = self.approval(synthetic, "01-intake")
        for key, bad_value in (
            ("actor_id", "other"), ("actor_role", "worker"), ("explicit", False),
            ("run_id", "other-run"), ("run_kind", "real"), ("module_id", "06-optimization"),
            ("tax_year", 2031), ("artifact_hash", "sha256:" + "0" * 64),
        ):
            with self.subTest(field=key):
                bad = {**valid, key: bad_value}
                with self.assertRaises(PipelineError):
                    synthetic.approve("01-intake", bad)
        synthetic.approve("01-intake", valid)
        replay = synthetic.status("01-intake")["approval"]
        real = self.new_run("real")
        self.submit(real, "01-intake")
        self.pass_review(real, "01-intake")
        self.assertEqual(replay["artifact_hash"], real.status("01-intake")["artifact_hash"])
        with self.assertRaises(PipelineError):
            real.approve("01-intake", replay)
        with self.assertRaises(PipelineError):
            real.approve("01-intake", {**replay, "run_id": real.run_id})
        with self.assertRaises(PipelineError):
            real.approve("01-intake", {**replay, "run_kind": "real"})
        for attribute, value in (("run_kind", "real"), ("run_id", real.run_id),
                                 ("tax_year", 2031), ("taxpayer_id", "other")):
            with self.assertRaises(AttributeError):
                setattr(synthetic, attribute, value)

    def test_reopen_cascades_transitively_and_clears_approvals(self):
        for module in self.pipeline["modules"]:
            self.finish(self.run, module["id"])
        self.run.reopen("04-valuation")
        self.assertEqual(self.run.status("04-valuation")["state"], "in progress")
        for module in self.pipeline["modules"][4:]:
            state = self.run.status(module["id"])
            self.assertEqual(state["state"], "not started")
            self.assertIsNone(state["review"])
            self.assertIsNone(state["approval"])
        self.assertEqual(self.run.status("03-extraction")["state"], "closed")
        self.assertIsNotNone(self.run.status("01-intake")["approval"])

    def test_changed_or_missing_artifacts_invalidate_review_and_downstream(self):
        self.finish(self.run, "01-intake")
        self.finish(self.run, "02-documents")
        self.paths["01-intake"].write_text("Changed material output", encoding="utf-8")
        with self.assertRaises(PipelineError):
            self.run.begin("03-extraction", worker_id="worker-session")
        self.assertEqual(self.run.status("01-intake")["state"], "in progress")
        self.assertIsNone(self.run.status("01-intake")["approval"])
        self.assertEqual(self.run.status("02-documents")["state"], "not started")

        another = self.new_run()
        self.submit(another, "01-intake")
        self.paths["01-intake"].unlink()
        with self.assertRaises(PipelineError):
            self.pass_review(another, "01-intake")
        self.assertEqual(another.status("01-intake")["state"], "in progress")

    def test_changed_artifact_prevents_approval_or_closure(self):
        self.submit(self.run, "01-intake")
        self.pass_review(self.run, "01-intake")
        valid = self.approval(self.run, "01-intake")
        self.paths["01-intake"].write_text("Changed after review", encoding="utf-8")
        with self.assertRaises(PipelineError):
            self.run.approve("01-intake", valid)
        self.assertEqual(self.run.status("01-intake")["state"], "in progress")

        another = self.new_run()
        self.submit(another, "01-intake")
        self.pass_review(another, "01-intake")
        another.approve("01-intake", self.approval(another, "01-intake"))
        self.paths["01-intake"].write_text("Changed after approval", encoding="utf-8")
        with self.assertRaises(PipelineError):
            another.close("01-intake")
        self.assertIsNone(another.status("01-intake")["approval"])

    def test_reopening_preserves_previous_failed_rounds(self):
        self.submit(self.run, "01-intake")
        self.assertFalse(self.run.review("01-intake", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks("01-intake", verdict="fail")))
        self.run.resume("01-intake", worker_id="worker-session")
        self.run.submit_for_review("01-intake", artifacts={"module-output.txt": self.paths["01-intake"]})
        self.pass_review(self.run, "01-intake")
        self.run.approve("01-intake", self.approval(self.run, "01-intake"))
        self.run.close("01-intake")
        self.run.reopen("01-intake")
        self.assertEqual(self.run.status("01-intake")["failed_rounds"], 1)
        prior = [event for event in self.run.events() if event["event"] == "reviewed"]
        self.assertEqual(prior[0]["checks"]["01-plan"]["verdict"], "fail")
        self.run.submit_for_review("01-intake", artifacts={"module-output.txt": self.paths["01-intake"]})
        self.assertFalse(self.run.review("01-intake", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks("01-intake", verdict="fail")))
        self.assertTrue(self.run.status("01-intake")["escalation_required"])

    def test_upstream_reopen_preserves_downstream_failed_round_count(self):
        self.finish(self.run, "01-intake")
        self.submit(self.run, "02-documents")
        self.assertFalse(self.run.review("02-documents", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks("02-documents", verdict="fail")))
        self.run.resume("02-documents", worker_id="worker-session")
        self.run.submit_for_review("02-documents", artifacts={"module-output.txt": self.paths["02-documents"]})
        self.pass_review(self.run, "02-documents")
        self.run.close("02-documents")
        self.run.reopen("01-intake")
        self.run.submit_for_review("01-intake", artifacts={"module-output.txt": self.paths["01-intake"]})
        self.pass_review(self.run, "01-intake")
        self.run.approve("01-intake", self.approval(self.run, "01-intake"))
        self.run.close("01-intake")
        self.assertEqual(self.run.status("02-documents")["failed_rounds"], 1)
        self.submit(self.run, "02-documents")
        self.assertFalse(self.run.review("02-documents", reviewer_id="reviewer-session", reviewer_role="reviewer", checks=self.checks("02-documents", verdict="fail")))
        self.assertTrue(self.run.status("02-documents")["escalation_required"])

    def test_manifest_hash_binds_names_and_contents(self):
        path = self.paths["01-intake"]
        first = artifact_hash({"out.txt": path})
        self.assertNotEqual(first, artifact_hash({"other.txt": path}))
        path.write_text("Changed", encoding="utf-8")
        self.assertNotEqual(first, artifact_hash({"out.txt": path}))
        for bad in ({}, {"../out.txt": path}, {"/absolute": path}, {"out.txt": self.directory / "missing"}):
            with self.subTest(manifest=bad), self.assertRaises(PipelineError):
                artifact_hash(bad)


if __name__ == "__main__":
    unittest.main()
