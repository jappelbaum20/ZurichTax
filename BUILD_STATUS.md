# Build status

Version 2 (guided, multi-year, Canton Zürich) is built on branch `wp8/proof` and has not been pushed. This file says
what was run, on which platform, with what result, and what is still open. Goal by goal evidence is in
[docs/GOAL-EVIDENCE.md](docs/GOAL-EVIDENCE.md); the goals are in [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md).

## What works

- A journey runner (`tools/journey.py`, see `docs/JOURNEY.md`) for five stages: About you, Documents, Numbers, Choices,
  File and archive. It resumes at every point, enforces three approvals, runs silent checks and never submits, logs
  in, types a credential or uploads a document.
- Year packs in `rules/<year>/` with status `reviewed`, `candidate` or `missing`, and behaviour to match.
- A vault on a local folder or on Notion (tested with a fake connector), with consent and a choice per identifier.
- Yearly confirmation, document checklist, deduction comparisons, tax estimate, withholding route, form filler with a
  local mock, and a read-only yearly archive with a checksum manifest.

## Known limits

- The 2025 pack and every added claim file are status `candidate`: the independent source review was not repeated
  after the claims were added. Figures are provisional and the filing gate is blocked until a review is recorded.
- All 123 online screen-map fields are unverified; the form filler has only run against the local mock.
- The real-Notion walk-through (`docs/NOTION-WALKTHROUGH.md`) has not been run. Notion is tested against a fake
  connector only.
- Linux was run once locally (WSL Ubuntu, see the table) without the PDF cache and without Poppler, so 18 tests skipped.
  The CI workflow has never run because nothing has been pushed.
- `pdftotext` (Poppler) is still needed by the tests that read the official PDF bytes. They skip with a message that
  names the tool and how to get it (Windows: `scoop install poppler`, Linux: `apt install poppler-utils`).
- The Notion bridge (`tools/storage/notion_bridge.py`, `adapters/*/NOTION-BRIDGE.md`) was tested with a scripted
  assistant only. It suits tasks that can be re-run from the start (vault creation, migration), not a whole journey.
- The silent checks are deterministic code checks plus an optional second reviewer pass. They are not an independent
  review.
- Fresh-platform runs of the Claude, ChatGPT and generic adapters have not been done.
- Open interpretations of the sources are listed in `rules/2025/REVIEW-QUEUE.md`.
- The license is undecided. No private benchmark or release has taken place.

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

## Milestones

| Milestone | Status |
| --- | --- |
| M1 to M3 (skeleton, module contracts, rules and templates) | Locally accepted in v1 after independent review |
| v2 build (packs, storage, intake, comparisons, withholding, form filler, journey, archive) | Implemented and tested locally; not independently reviewed |
| Independent source review of the 2025 pack | Not done; required before filing is unblocked |
| Real-Notion walk-through | Not run |
| Private benchmark and release | Not started |
