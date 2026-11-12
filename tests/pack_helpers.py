"""Test helper: record a review for a pack copy through the real tool (the way a later independent review would be)."""
from __future__ import annotations

import json
from pathlib import Path

from tools import year_pack
from tools.record_review import record_review


def review_pack(rules_root: Path, year: int, *, claim_files: bool = True, reviewer: str = "test reviewer") -> dict:
    """Mark the rules, field map, source lock (and claim files) of a pack copy as reviewed, with a real receipt."""
    directory = Path(rules_root) / str(year)
    manifest = json.loads((directory / "pack.json").read_text(encoding="utf-8"))
    names = [manifest["files"][kind] for kind in ("rules", "field_map", "source_lock")]
    if claim_files:
        names += [entry["file"] for entry in manifest.get("claim_files", [])]
    receipt = directory / manifest["files"]["review_receipt"]
    if not receipt.exists():
        receipt.write_text("{}\n", encoding="utf-8", newline="\n")
    for name in names:
        path = directory / name
        data = json.loads(path.read_text(encoding="utf-8"))
        data["candidate_only"] = False
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    findings = directory / "findings-test.json"
    findings.write_text(json.dumps({"reviewer": reviewer, "date": "2026-11-12", "scope": "test copy", "verdict": "pass",
                                    "evidence": "test", "files": names, "open_findings": []}), encoding="utf-8")
    try:
        return record_review(year, findings, rules_root)
    finally:
        findings.unlink()
