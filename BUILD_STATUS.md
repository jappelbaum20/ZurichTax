# Build status

Version 2 (guided, multi-year, Canton Zürich) is on `main`. This file says
what was run, on which platform, with what result, and what is still open. Goal by goal evidence is in
[docs/GOAL-EVIDENCE.md](docs/GOAL-EVIDENCE.md); the goals are in [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md).

## 2025.2.2 source list

The pack lists 25 public files. The fourth claim file covers only the federal collection warning. An independent AI reviewer checked it against the federal act on 28 December 2026.

## 2025.1 install files

The private native skill ZIP includes all 24 public source files for 2025. Each matches the size and SHA-256 recorded in the reviewed year pack. The Project knowledge file supports the guided method. The native skill includes the executable runner and public source files for calculations. [Release files](https://github.com/jappelbaum20/ZurichTax/releases/tag/tax-2025.1) · [Source provenance](docs/2025-PUBLIC-SOURCES.md)

## What works

- A journey runner (`tools/journey.py`, see `docs/JOURNEY.md`) for five stages: About you, Documents, Numbers, Choices,
  File and archive. It resumes at every point, enforces three approvals, runs silent checks and never submits, logs
  in, types a credential or uploads a document.
- Year packs in `rules/<year>/` with status `reviewed`, `candidate` or `missing`, and behaviour to match.
- A vault on a local folder or on Notion (tested with a fake connector), with consent and a choice per identifier.
- Yearly confirmation, document checklist, deduction comparisons, tax estimate, withholding route, form filler with a
  local mock, and a read-only yearly archive with a checksum manifest.

## Known limits

- The 2025 pack is `reviewed`. The original six files (rules, field map, source lock, extension, withholding, withholding tariff)
  carry a recorded review of 13 November 2026. The review was done by an independent AI reviewer against the pinned official documents. It was not done by a tax professional or the tax office, and the disclaimer still applies. Figures are no longer labelled provisional and the
  filing gate opens after the three approvals. A taxpayer's own facts, the screen map and open interpretations (church
  rate derivation, rounding of Zürich taxable income, municipal and church share of the wealth tax) are not settled by
  it: they stay "cannot quantify yet" or labelled as before. The reviewer's cosmetic notes are in
  `rules/2025/REVIEW-QUEUE.md` for the next review.
- The online return is filled in matching mode: the assistant reads the live page and `tools/form_matching.py` matches what it
  sees to the approved figures by form code, then by label; each confirmed match is saved as a verified entry in the
  taxpayer's own data folder (`profile/`, ignored by Git). The 123 fields in `rules/2025/screen-map.json` stay unverified
  and need no separate verification session. It has only run against the local mock, including a variant with other pages,
  order and labels (scripted assistant); no live form has been read.
- Explanations of terms (`tools/explain.py`, `rules/2025/glossary-2025.json`, 33 terms): each entry's quote is
  machine-checked on its cited page of the pinned 2025 guide, and amounts are read from the reviewed claims. The
  wording of the explanations has had no independent source review. For a term outside the glossary the assistant is
  instructed to answer from official sources only; that is an instruction, and no test can enforce it in a live chat.
- The real-Notion walk-through (`docs/NOTION-WALKTHROUGH.md`) was run in part on 14 November 2026 with fictional
  data: connection test, vault creation (7 tables, 18 views), five records and their read-back, through the bridge
  with a real Notion connector. A whole journey, stop and resume during setup, changes to existing rows and the
  roll-over to the next year have not been run against a real Notion; those are tested against a fake connector only.
- On 4 December 2026 the full Linux pre-release baseline passed 751 tests and 1,949 subtests with all 24 public source files and Poppler. All 22 previously cache-dependent tests passed. The release notes record verification of the final tagged package.
- `pdftotext` (Poppler) is still needed by the tests that read the official PDF bytes. They skip with a message that
  names the tool and how to get it (Windows: `scoop install poppler`, Linux: `apt install poppler-utils`).
- The Notion bridge (`tools/storage/notion_bridge.py`, `adapters/*/NOTION-BRIDGE.md`) was tested with a scripted
  assistant only. Tasks that can be re-run from the start (vault creation, migration) run through `notion_bridge`; a
  whole journey runs call by call through `tools/storage/bridge_journey.py` (the profile folder is put back before each
  replay). `notion_bridge` has run against a real Notion tool for vault creation and a few records (see above);
  `bridge_journey` has run against the fake connector only.
- The silent checks are deterministic code checks plus an optional second reviewer pass. They are not an independent
  review.
- Fresh-platform runs of the Claude, ChatGPT and generic adapters have not been done.
- Open interpretations of the sources are listed in `rules/2025/REVIEW-QUEUE.md`.
- The license is undecided. The owner’s private benchmark is pending. The 2025.1 install files are distributed in the private repository.

## Test runs actually performed

| Date | Platform | Command | Result |
| --- | --- | --- | --- |
| 9 November 2026 | Independent reviewer (older build, v1) | full suite | 140 passed, 0 skipped (reviewer's report) |
| 12 November 2026 | Windows 11, Python 3.12.10, `core.autocrlf=true`, `TAX_SKILL_SOURCE_DIR` set to the pinned PDF cache | `python -m pytest -q -p no:cacheprovider` before this work package | 549 passed, 0 failed, 0 skipped (581 s) |
| 12 November 2026 | same | same, at the end of this work package | 581 passed, 0 failed, 0 xfail, 0 skipped, 1173 subtests passed (625 s) at commit 0608c5b |

| 12 November 2026 | Windows 11, Python 3.12.10, PDF cache set | `python -m pytest -q -p no:cacheprovider`, after the coordinator review fixes (commit dbf9080) | 628 passed, 0 failed, 0 skipped, 1189 subtests passed (965 s) |
| 12 November 2026 | Linux: WSL Ubuntu, Python 3.14.4, standard `unittest` (no pytest installed, nothing installed), no Poppler, no PDF cache, copy of commit 822c511 under the WSL home | `python3 -m unittest discover -s tests` | 628 tests OK, 18 skipped (the source-byte tests), 124 s |
| 12 November 2026 | same copy | privacy hook installed with `tools/install-hooks.sh`; staged a fictional Swiss AHV number and ran a real commit | commit blocked with "AHV number"; a clean staged file passed |

Without the PDF cache the tests that need the official bytes skip, and each skip message names `TAX_SKILL_SOURCE_DIR`.

## Promotion of the 2025 pack (13 November 2026)

The only change between the reviewed bytes and the shipped bytes is `candidate_only` set to false in the six files. The
check that each file hashes to the reviewer's sha256 with that one value put back is kept in the owner's evidence
folder; `tools/record_review.py` repeats it before it records anything and refuses with "changed after the review"
otherwise. The pack status, as reported by `tools/year_pack.py`, is `reviewed` with the filing gate not blocked.

## Milestones

| Milestone | Status |
| --- | --- |
| M1 to M3 (skeleton, module contracts, rules and templates) | Locally accepted in v1 after independent review |
| v2 build (packs, storage, intake, comparisons, withholding, form filler, journey, archive) | Implemented and tested locally; not independently reviewed |
| Independent source review of the 2025 pack | Passed 13 November 2026 by an independent AI reviewer; recorded with `tools/record_review.py` (`rules/2025/source-review-2025.json`) |
| Real-Notion walk-through | Partly run 14 November 2026 (setup, five records, read-back); the rest not run |
| Private benchmark and release | Private 2025.1 install release. Owner’s private benchmark pending. |
