"""Optional in-memory enforcement for the JSON pipeline.

This module uses only the Python standard library. It is a state validator, not
an identity provider, storage service, or tax preparation implementation. The
calling manager must bind role claims to actual people or independent review
sessions and include all material outputs in each artifact manifest.
"""

from __future__ import annotations

import copy
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


class PipelineError(ValueError):
    """A pipeline contract, state transition, or evidence check failed."""


_NAMES = (
    "intake", "documents", "extraction", "valuation", "deductions",
    "optimization", "schedule", "filing", "reconciliation", "archive",
)
_GATES = {1, 6, 8}
_STATES = [
    "not started", "in progress", "in review", "changes requested", "passed",
    "approved", "closed",
]
_WORKFLOW = {
    "states": _STATES,
    "initial_state": "not started",
    "transitions": {
        "not started": ["in progress"],
        "in progress": ["in review"],
        "in review": ["changes requested", "passed"],
        "changes requested": ["in progress"],
        "passed": ["approved", "closed"],
        "approved": ["closed"],
        "closed": ["in progress"],
    },
    "gated_close_path": ["passed", "approved", "closed"],
    "ungated_close_path": ["passed", "closed"],
    "review_policy": {
        "required_check_verdict": "pass",
        "require_evidence": True,
        "missing_or_unverified": "fail",
        "reviewer_distinct_from_worker": True,
        "failed_rounds_before_escalation": 2,
        "escalation_target": "taxpayer",
        "escalation_blocks_progress": True,
    },
    "approval_policy": {
        "actor": "taxpayer",
        "explicit": True,
        "scope": ["run_id", "run_kind", "module_id", "tax_year", "artifact_hash"],
        "invalidate_on_artifact_change": True,
        "synthetic_approval_real_run": False,
    },
    "reopen_policy": {
        "from": "closed",
        "target_state": "in progress",
        "downstream_state": "not started",
        "clear_review_and_approval": True,
        "preserve_failed_rounds": True,
        "artifact_change_also_invalidates": True,
    },
}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise PipelineError(f"duplicate object key: {key}")
        result[key] = value
    return result


def load_pipeline(path: str | Path) -> dict[str, Any]:
    """Load the JSON file and fail closed on a malformed contract."""
    try:
        with Path(path).open(encoding="utf-8") as stream:
            pipeline = json.load(stream, object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PipelineError(f"cannot load pipeline: {exc}") from exc
    validate_pipeline(pipeline)
    return pipeline


def validate_pipeline(pipeline: Any) -> None:
    """Enforce runtime invariants without requiring a JSON Schema library.

    Development tests also validate the file against the published schema. This
    independent check prevents a malformed file from changing safety policy at
    runtime even on installations with no third-party Python packages.
    """
    if not isinstance(pipeline, dict) or set(pipeline) != {
        "contract", "version", "workflow", "modules"
    }:
        raise PipelineError("invalid pipeline root")
    if pipeline["contract"] != "zurich-tax-module-pipeline" or type(pipeline["version"]) is not int or pipeline["version"] != 1:
        raise PipelineError("unsupported pipeline contract or version")
    # JSON equality alone accepts true == 1; compare serialized values as well.
    if json.dumps(pipeline["workflow"], sort_keys=True) != json.dumps(_WORKFLOW, sort_keys=True):
        raise PipelineError("workflow policies or transitions do not match the contract")
    modules = pipeline["modules"]
    if not isinstance(modules, list) or len(modules) != len(_NAMES):
        raise PipelineError("pipeline must contain exactly ten modules")
    for index, (module, name) in enumerate(zip(modules, _NAMES), 1):
        code = f"{index:02}"
        module_id = f"{code}-{name}"
        expected = {
            "id": module_id,
            "depends_on": [] if index == 1 else [f"{index - 1:02}-{_NAMES[index - 2]}"],
            "goal": f"modules/{module_id}/GOAL.md",
            "instructions": f"modules/{module_id}/INSTRUCTIONS.md",
            "checks": f"modules/{module_id}/CHECKS.md",
            "check_ids": [f"{code}-plan", f"{code}-safety"],
            "requires_taxpayer_approval": index in _GATES,
        }
        if json.dumps(module, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise PipelineError(f"invalid module contract at position {index}")


def _actor(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PipelineError(f"{label} must be a nonempty actor identifier")
    return value.strip()


def artifact_hash(artifacts: Mapping[str, str | Path]) -> str:
    """Hash a named manifest of actual files and their contents.

    Names are relative logical identifiers; paths remain local. All material
    files must be supplied by the caller. The hash is deterministic across
    machines when logical names and file contents match.
    """
    if not isinstance(artifacts, Mapping) or not artifacts:
        raise PipelineError("at least one material artifact is required")
    entries = []
    for name, path in artifacts.items():
        if not isinstance(name, str) or not name or "\\" in name:
            raise PipelineError("artifact names must be nonempty relative POSIX paths")
        logical_path = PurePosixPath(name)
        if logical_path.is_absolute() or any(part in (".", "..") for part in name.split("/")) or str(logical_path) != name:
            raise PipelineError("artifact names must be normalized relative paths")
        try:
            digest = hashlib.sha256()
            with Path(path).open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
        except (OSError, TypeError, ValueError) as exc:
            raise PipelineError(f"cannot read artifact {name}") from exc
        entries.append({"name": name, "sha256": digest.hexdigest()})
    manifest = json.dumps(sorted(entries, key=lambda item: item["name"]), ensure_ascii=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(manifest.encode("ascii")).hexdigest()


@dataclass
class _ModuleState:
    state: str = "not started"
    worker_id: str | None = None
    artifacts: dict[str, Path] = field(default_factory=dict)
    artifact_hash: str | None = None
    review: dict[str, Any] | None = None
    approval: dict[str, Any] | None = None
    failed_rounds: int = 0
    total_failed_rounds: int = 0
    escalation_required: bool = False


class PipelineRun:
    """Manage one local run; role and approval records are supplied by its manager."""

    def __init__(self, pipeline: Mapping[str, Any], *, tax_year: int, run_kind: str, taxpayer_id: str):
        validate_pipeline(pipeline)
        if type(tax_year) is not int or not 1000 <= tax_year <= 9999:
            raise PipelineError("tax year must be a four-digit integer")
        if run_kind not in ("real", "synthetic"):
            raise PipelineError("run kind must be real or synthetic")
        self._pipeline = copy.deepcopy(pipeline)
        self._tax_year = tax_year
        self._run_kind = run_kind
        self._taxpayer_id = _actor(taxpayer_id, "taxpayer")
        self._run_id = uuid.uuid4().hex
        self._modules = {module["id"]: module for module in self._pipeline["modules"]}
        self._records = {module_id: _ModuleState() for module_id in self._modules}
        self._events: list[dict[str, Any]] = []

    def to_state(self) -> dict[str, Any]:
        """Return the complete run state as plain JSON data (for saving)."""
        return copy.deepcopy({
            "run_id": self._run_id, "tax_year": self._tax_year, "run_kind": self._run_kind,
            "taxpayer_id": self._taxpayer_id, "events": self._events,
            "modules": {
                module_id: {
                    "state": r.state, "worker_id": r.worker_id,
                    "artifacts": {name: str(path) for name, path in r.artifacts.items()},
                    "artifact_hash": r.artifact_hash, "review": r.review, "approval": r.approval,
                    "failed_rounds": r.failed_rounds, "total_failed_rounds": r.total_failed_rounds,
                    "escalation_required": r.escalation_required,
                } for module_id, r in self._records.items()
            },
        })

    @classmethod
    def from_state(cls, pipeline: Mapping[str, Any], state: Mapping[str, Any]) -> "PipelineRun":
        """Rebuild a run from ``to_state`` data. Fails closed on anything malformed."""
        try:
            run = cls(pipeline, tax_year=state["tax_year"], run_kind=state["run_kind"],
                      taxpayer_id=state["taxpayer_id"])
            if not isinstance(state["run_id"], str) or not state["run_id"]:
                raise PipelineError("invalid run id")
            run._run_id = state["run_id"]
            saved = state["modules"]
            if set(saved) != set(run._records):
                raise PipelineError("saved modules do not match the pipeline")
            for module_id, item in saved.items():
                if item["state"] not in _STATES:
                    raise PipelineError("invalid saved module state")
                run._records[module_id] = _ModuleState(
                    state=item["state"], worker_id=item["worker_id"],
                    artifacts={name: Path(path) for name, path in item["artifacts"].items()},
                    artifact_hash=item["artifact_hash"], review=copy.deepcopy(item["review"]),
                    approval=copy.deepcopy(item["approval"]), failed_rounds=item["failed_rounds"],
                    total_failed_rounds=item["total_failed_rounds"],
                    escalation_required=item["escalation_required"])
            if not isinstance(state["events"], list):
                raise PipelineError("invalid saved events")
            run._events = copy.deepcopy(state["events"])
        except (KeyError, TypeError, AttributeError) as exc:
            raise PipelineError(f"cannot restore run state: {exc}") from exc
        return run

    @property
    def tax_year(self) -> int:
        return self._tax_year

    @property
    def run_kind(self) -> str:
        return self._run_kind

    @property
    def taxpayer_id(self) -> str:
        return self._taxpayer_id

    @property
    def run_id(self) -> str:
        return self._run_id

    def _get(self, module_id: str) -> tuple[dict[str, Any], _ModuleState]:
        try:
            return self._modules[module_id], self._records[module_id]
        except (KeyError, TypeError) as exc:
            raise PipelineError("unknown module") from exc

    def _log(self, event: str, module_id: str, **details: Any) -> None:
        self._events.append({"event": event, "module_id": module_id, **details})

    def _reset_from(self, module_id: str, reason: str) -> None:
        ids = list(self._modules)
        index = ids.index(module_id)
        for offset, current_id in enumerate(ids[index:]):
            record = self._records[current_id]
            record.state = "in progress" if offset == 0 else "not started"
            if offset:
                record.worker_id = None
            record.artifacts = {}
            record.artifact_hash = None
            record.review = None
            record.approval = None
            # Failed-round and unresolved escalation history survives reopens.
        self._log("reopened", module_id, reason=reason, downstream=ids[index + 1:])

    def _check_artifacts(self) -> None:
        for module_id, record in self._records.items():
            if record.state not in ("in review", "passed", "approved", "closed"):
                continue
            try:
                unchanged = artifact_hash(record.artifacts) == record.artifact_hash
            except PipelineError:
                unchanged = False
            if not unchanged:
                self._reset_from(module_id, "artifact changed or became unavailable")
                raise PipelineError(f"artifact changed or is unavailable; reopened {module_id} and downstream modules")

    @staticmethod
    def _unblocked(record: _ModuleState) -> None:
        if record.escalation_required:
            raise PipelineError("two failed review rounds require taxpayer escalation and resolution")

    def status(self, module_id: str) -> dict[str, Any]:
        """Return a defensive copy of state and evidence after integrity checks."""
        self._check_artifacts()
        _, record = self._get(module_id)
        return copy.deepcopy({
            "state": record.state, "worker_id": record.worker_id,
            "artifact_hash": record.artifact_hash, "review": record.review,
            "approval": record.approval, "failed_rounds": record.failed_rounds,
            "total_failed_rounds": record.total_failed_rounds,
            "escalation_required": record.escalation_required,
        })

    def events(self) -> list[dict[str, Any]]:
        self._check_artifacts()
        return copy.deepcopy(self._events)

    def begin(self, module_id: str, *, worker_id: str) -> None:
        self._check_artifacts()
        module, record = self._get(module_id)
        self._unblocked(record)
        if record.state != "not started":
            raise PipelineError("only a not started module may begin")
        if any(self._records[dependency].state != "closed" for dependency in module["depends_on"]):
            raise PipelineError("all dependencies must be closed")
        record.worker_id = _actor(worker_id, "worker")
        record.state = "in progress"
        self._log("began", module_id, worker_id=worker_id)

    def submit_for_review(self, module_id: str, *, artifacts: Mapping[str, str | Path]) -> str:
        self._check_artifacts()
        _, record = self._get(module_id)
        self._unblocked(record)
        if record.state != "in progress":
            raise PipelineError("only work in progress may be submitted for review")
        digest = artifact_hash(artifacts)
        # Keep original absolute paths: re-reading the symlink path detects a
        # retargeted symlink, while logical names determine the manifest hash.
        record.artifacts = {name: Path(path).absolute() for name, path in artifacts.items()}
        record.artifact_hash = digest
        record.review = None
        record.approval = None
        record.state = "in review"
        self._log("submitted for review", module_id, artifact_hash=digest)
        return digest

    def review(self, module_id: str, *, reviewer_id: str, reviewer_role: str, checks: Mapping[str, Any]) -> bool:
        self._check_artifacts()
        module, record = self._get(module_id)
        self._unblocked(record)
        if record.state != "in review":
            raise PipelineError("module is not in review")
        reviewer_id = _actor(reviewer_id, "reviewer")
        if reviewer_role != "reviewer" or reviewer_id == record.worker_id:
            raise PipelineError("reviewer role and a reviewer distinct from the worker are required")
        valid = isinstance(checks, Mapping) and set(checks) == set(module["check_ids"])
        if valid:
            for item in checks.values():
                if not isinstance(item, Mapping) or set(item) != {"verdict", "evidence"} or item["verdict"] != "pass" or not isinstance(item["evidence"], str) or not item["evidence"].strip():
                    valid = False
                    break
        record.review = {"reviewer_id": reviewer_id, "reviewer_role": reviewer_role,
                         "artifact_hash": record.artifact_hash, "checks": copy.deepcopy(checks), "passed": valid}
        if valid:
            record.state = "passed"
        else:
            record.failed_rounds += 1
            record.total_failed_rounds += 1
            record.state = "changes requested"
            if record.failed_rounds >= self._pipeline["workflow"]["review_policy"]["failed_rounds_before_escalation"]:
                record.escalation_required = True
        self._log("reviewed", module_id, passed=valid, reviewer_id=reviewer_id,
                  artifact_hash=record.artifact_hash, checks=copy.deepcopy(checks),
                  escalation_required=record.escalation_required)
        return valid

    def resume(self, module_id: str, *, worker_id: str) -> None:
        self._check_artifacts()
        _, record = self._get(module_id)
        self._unblocked(record)
        if record.state != "changes requested":
            raise PipelineError("changes have not been requested")
        record.worker_id = _actor(worker_id, "worker")
        record.state = "in progress"
        record.review = None
        record.approval = None
        self._log("resumed", module_id, worker_id=worker_id)

    def resolve_escalation(self, module_id: str, *, actor_id: str, actor_role: str,
                           explicit: bool, resolution: str) -> None:
        self._check_artifacts()
        _, record = self._get(module_id)
        if not record.escalation_required:
            raise PipelineError("no escalation is pending")
        if actor_id != self.taxpayer_id or actor_role != "taxpayer" or explicit is not True or not isinstance(resolution, str) or not resolution.strip():
            raise PipelineError("explicit taxpayer resolution is required")
        record.escalation_required = False
        record.failed_rounds = 0
        self._log("escalation resolved", module_id, actor_id=actor_id, resolution=resolution)

    def approve(self, module_id: str, approval: Mapping[str, Any]) -> None:
        self._check_artifacts()
        module, record = self._get(module_id)
        self._unblocked(record)
        if not module["requires_taxpayer_approval"] or record.state != "passed":
            raise PipelineError("approval requires a passed gated module")
        expected = {
            "actor_id": self.taxpayer_id,
            "actor_role": "taxpayer",
            "explicit": True,
            "run_id": self.run_id,
            "run_kind": self.run_kind,
            "module_id": module_id,
            "tax_year": self.tax_year,
            "artifact_hash": record.artifact_hash,
        }
        if not isinstance(approval, Mapping) or json.dumps(approval, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise PipelineError("approval must be explicit and match the taxpayer, run, module, year and current artifact hash")
        record.approval = copy.deepcopy(dict(approval))
        record.state = "approved"
        self._log("approved", module_id, actor_id=self.taxpayer_id, artifact_hash=record.artifact_hash)

    def close(self, module_id: str) -> None:
        self._check_artifacts()
        module, record = self._get(module_id)
        self._unblocked(record)
        expected_state = "approved" if module["requires_taxpayer_approval"] else "passed"
        if (record.state != expected_state or record.review is None or not record.review["passed"]
                or record.review["artifact_hash"] != record.artifact_hash):
            raise PipelineError("full reviewer pass and any required taxpayer approval must precede closure")
        if module["requires_taxpayer_approval"] and record.approval is None:
            raise PipelineError("taxpayer approval is missing")
        record.state = "closed"
        self._log("closed", module_id)

    def reopen(self, module_id: str) -> None:
        self._check_artifacts()
        _, record = self._get(module_id)
        if record.state != "closed":
            raise PipelineError("only a closed module may be reopened")
        self._reset_from(module_id, "manager reopened closed module")
