"""Record an independent source review of a year pack in one command (standard library only).

    python tools/record_review.py --year 2025 --findings findings.json

The findings file is written by the reviewer, not by the person who built the rules::

    {"reviewer": "name", "date": "2026-12-01", "scope": "what was checked", "verdict": "pass",
     "evidence": "where the review notes are", "files": ["zh-2025.json", "extension-2025.json"],
     "open_findings": []}

The command refuses while any finding is open, when the verdict is not "pass", when a named file still says
``candidate_only`` (set it to false after the review, then record: the receipt holds the sha256 of the final bytes),
or when a file is not part of the pack. It writes the receipt for each named file (main files into the pack's
review receipt, claim files into their ``pack.json`` entry) and sets the pack status to ``reviewed`` only when the rules, field map and source lock pass ``year_pack.review_problems``.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools import year_pack  # noqa: E402


class ReviewRefused(ValueError):
    """The findings do not allow a receipt."""


def _write(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def record_review(year: int, findings_path, root=None) -> dict:
    findings = json.loads(Path(findings_path).read_text(encoding="utf-8"))
    if not isinstance(findings, dict):
        raise ReviewRefused("the findings file must be a JSON object")
    for key in ("reviewer", "date", "scope", "evidence"):
        if not isinstance(findings.get(key), str) or not findings[key].strip():
            raise ReviewRefused(f"the findings file names no {key}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", findings["date"]):
        raise ReviewRefused("the date must be written YYYY-MM-DD")
    if findings.get("verdict") != "pass":
        raise ReviewRefused("the verdict is not pass")
    if findings.get("open_findings"):
        raise ReviewRefused(f"{len(findings['open_findings'])} finding(s) are still open")
    names = findings.get("files")
    if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names):
        raise ReviewRefused("the findings file must list the files it covers")
    pack = year_pack.load_pack(year, root)
    if pack.status == "missing":
        raise ReviewRefused(f"there is no pack for {year}")
    manifest = json.loads((pack.directory / "pack.json").read_text(encoding="utf-8"))
    main = {pack.file(kind).name: kind for kind in ("rules", "field_map", "source_lock")}
    claim = {entry["file"]: entry for entry in manifest.get("claim_files", [])}
    for name in names:
        if name not in main and name not in claim:
            raise ReviewRefused(f"{name} is not part of the pack for {year}")
        data = json.loads((pack.directory / name).read_text(encoding="utf-8"))
        if data.get("candidate_only") is not False:
            raise ReviewRefused(f"{name} still says candidate_only; set it to false after the review, then record")
    receipt_path = pack.file("review_receipt")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    for name in names:
        sha = year_pack.claim_file_digest(pack.directory / name)
        if name in main:
            receipt.setdefault("reviewed_files", {})[f"rules/{year}/{name}"] = sha
        else:
            claim[name]["status"] = "reviewed"
            claim[name]["review_receipt"] = {"reviewer": findings["reviewer"], "date": findings["date"],
                                             "sha256": sha, "scope": findings["scope"]}
    if any(name in main for name in names):
        receipt.update({"verdict": "pass", "reviewer": findings["reviewer"], "reviewed_at": findings["date"],
                        "scope": findings["scope"], "review_evidence": findings["evidence"]})
        _write(receipt_path, receipt)
    problems = year_pack.review_problems(year_pack.Pack(year, "reviewed", pack.directory, manifest))
    manifest["status"] = "reviewed" if not problems else manifest["status"]
    _write(pack.directory / "pack.json", manifest)
    return {"year": year, "recorded": names, "status": manifest["status"], "still_open": problems}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--findings", required=True, help="the reviewer's findings file (JSON)")
    parser.add_argument("--rules-root", default=None)
    args = parser.parse_args(argv)
    try:
        result = record_review(args.year, args.findings, args.rules_root)
    except (ReviewRefused, year_pack.YearPackError, OSError, ValueError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    print(f"Recorded review for {', '.join(result['recorded'])}. Pack {args.year} is now {result['status']}.")
    for problem in result["still_open"]:
        print(f"  still open: {problem}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
