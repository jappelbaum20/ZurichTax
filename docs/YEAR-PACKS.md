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
- A wrong checksum stops all figures, and real runs with a reviewed pack also require every source except those pinned exclusively by a single `display_only: true` file.
- Display-only claims cannot enter calculations. If an exclusive source is missing, the file's messages are omitted, so the older 24-file cache still supports all figures.
- `tools/build_knowledge.py` adds every listed claim file to the public core.
- Before each release, confirm that year's direct federal tax collection limit (CHF 25 in 2025) against the applicable act. The fourth 2025 claim file, `collection-2025.json`, has its own review of 28 December 2026. The warning requires both the pack and the file to be reviewed.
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
Set `candidate_only` to false in the reviewed files first (change nothing else); the receipt holds the hash of the final bytes. `reviewed_sha256` is required: it names, for every covered file, the sha256 of the bytes the reviewer read. The tool checks that each file with `candidate_only` put back to true hashes to it and refuses with "changed after the review" otherwise. The loader checks the same thing every time the pack is opened, so editing a rule and the one receipt hash that sits next to it no longer opens the gate (that was the gap: the gate used to compare only the shipped-bytes hash).

### What a receipt guarantees, and what it does not

- The receipt is an unsigned record inside the repository. Anyone who can change the repository can rewrite a rule file
  and both hashes in the receipt together, and the gate cannot tell. A test (`test_rewriting_both_hashes_is_not_detected_because_the_receipt_is_unsigned`) states that limit.
- It protects against accidental drift (a file edited, reformatted or regenerated after the review), not against
  deliberate rewriting of both receipt and file. Tamper resistance needs a signature or a protected branch outside this repository.
- What was reviewed: the six rule files under `rules/2025` (rules, field map, source lock, and the three original claim files)
  against the pinned official documents, by an independent AI reviewer; and `collection-2025.json` separately on 28 December 2026.
- What was not reviewed: the screen map, the question bank, the code and the texts. It is not a tax professional's sign-off.

## The glossary of a year

`rules/<year>/glossary-<year>.json` explains the terms a taxpayer meets, each with a page of a pinned official document
and a short quote from that page. `python tools/explain.py --year <year> --verify` checks that the pinned file has the
bytes of the source lock and that every quote is on its page. The explanations hold no amounts; amounts come from the
year's claims. The wording of the explanations has had no independent source review, and the file is not part of the
pack's review receipt. Onboarding does not carry the glossary into a new year, because pages move between editions:
a new year has no glossary until one is written and verified against that year's guide, and until then the assistant
answers from the official guide directly.

## Onboarding a new year

Follow the [annual publisher list and first-use procedure](JOURNEY.md#finding-the-sources-for-a-new-tax-year) whenever someone requests a year whose rules are missing or still provisional.

`tools/onboard_year.py --year N` carries the rules, the field map, every claim file listed in `claim_files` and the
screen map into the draft as candidate and unverified, records the document catalogue baseline (`document_catalogue`:
file, sha256 and a copy `document-catalogue-N.json` in the pack, which a test compares with the hash) and writes a change report. The report compares the claims and tables of every claim file as well as the main file, and lists sentences with a figure that no claim explains as candidates for new claims (a heuristic list for the reviewer). A guide whose bytes did not change reports no changed claim; a claim
whose cited phrase is not a verbatim quote in an unchanged guide is listed as such, not as changed.
