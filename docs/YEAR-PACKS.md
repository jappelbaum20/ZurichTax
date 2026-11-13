# Year packs: additional claim files

`rules/<year>/pack.json` names the main files (`files`: rules, field map, source lock, review receipt). Further
claim files, for example `extension-2025.json` or `withholding-2025.json`, are listed under `claim_files`:

```json
"claim_files": [
  {"id": "extension", "file": "extension-2025.json", "status": "candidate", "review_receipt": null},
  {"id": "withholding", "file": "withholding-2025.json", "status": "reviewed",
   "review_receipt": {"reviewer": "name", "date": "2026-11-12", "sha256": "<sha256 of the file, line ends as LF>"}}
]
```

A claim file holds `claims` (id to value, unit, jurisdictions, source with document, page and quoted sentence),
`tables`, `documents` (url, sha256, cache file name) and `candidate_only`.

Rules:

- Each file has its own status. `reviewed` counts only if `candidate_only` is false and the receipt's sha256
  matches the file on disk (`tools/year_pack.py`, `claim_files`). Otherwise the file is a `candidate`.
- A figure is labelled provisional when the pack is a candidate or when any claim or table it used came from a
  candidate file (`ClaimBook.label`, evaluated after use).
- Ids are unique across files; a later file replaces an earlier one with the same id, so avoid reuse.
- When a cached official file is checked (`TAX_SKILL_SOURCE_DIR`), a hash that differs from the pinned one stops
  all figures for that year; a file that is merely absent is reported but does not stop them.
- `tools/build_knowledge.py` adds every listed claim file to the public core.
- Every new claim and table is also listed in `rules/<year>/REVIEW-QUEUE.md` with page and quoted sentence.
- `tests/test_comparisons.py` checks that each quote is on its stated PDF page for claims and tables.

## Reviewed means a recorded review

The `status` line of `pack.json` alone never makes a pack reviewed. `year_pack.load_pack` treats a pack as `candidate`
(figures provisional, filing blocked) unless, for the rules, the field map and the source lock, `candidate_only` is
false in the file and the review receipt names a reviewer, a date and a scope and holds a sha256 that matches the
current file bytes. Each additional claim file is held to the same test on its own. A file edited after its review
falls back to candidate. A reviewer's findings are recorded in one command, which refuses while findings are open:

    python tools/record_review.py --year N --findings findings.json

(`findings.json`: reviewer, date, scope, verdict `pass`, evidence, the file names covered, `open_findings` empty.)
Set `candidate_only` to false in the reviewed files first (change nothing else); the receipt holds the hash of the final bytes. If the findings file has `reviewed_sha256` (the bytes the reviewer read), the tool checks that each file with `candidate_only` put back to true hashes to it, and refuses with "changed after the review" otherwise.

## Onboarding a new year

`tools/onboard_year.py --year N` carries the rules, the field map, every claim file listed in `claim_files` and the
screen map into the draft as candidate and unverified, records the document catalogue baseline (`document_catalogue`:
file and sha256) and writes a change report. A guide whose bytes did not change reports no changed claim; a claim
whose cited phrase is not a verbatim quote in an unchanged guide is listed as such, not as changed.
