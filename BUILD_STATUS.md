# Build status

This repository is under construction. M1–M3 have been locally accepted after
independent review. M4 implementation and automated checks cover the supported
fictional main case, branch cases and adapter packaging. A separate fresh final
reviewer passed the supported local implementation; fresh Claude and ChatGPT
acceptance runs remain unperformed. A combined
arrival-from-abroad, foreign-broker and home-office case is not a completed
supported run. The private benchmark and release have not occurred. Source
review does not establish taxpayer-specific eligibility or authorize filing.
See `verification/M3-source-review.md` and `REVIEW.md`.

The optional Python helper does not choose an income FX basis. The manual core
can process directly documented CHF income or an independently verified
applicable payment-date/rate method; missing or ambiguous evidence blocks the
affected line. The final review included changes made after M3 acceptance.

| Milestone | Status |
| --- | --- |
| M1: skeleton and guardrails | Locally accepted |
| M2: module contracts | Locally accepted |
| M3: rules, field map and templates | Locally accepted after fresh independent source/build review |
| M4: fictional example and adapters | Implemented, tested and independently reviewed locally; platform acceptance pending |
| M5: private benchmark and release | Not started; blocked by M4 acceptance |

## Test runs actually performed

| Date | Platform | Command | Result |
| --- | --- | --- | --- |
| 9 November 2026 | Independent reviewer, pinned official PDFs and the original build plan supplied | full suite | 140 passed, 0 skipped (reviewer's report; see `REVIEW.md`) |
| 12 November 2026 | Windows 11, Python 3.12.10, default `core.autocrlf=true`, no PDF cache | `python -m pytest -q -p no:cacheprovider` | 127 passed, 13 skipped, 0 failed (628 subtests passed) |

Before the clean-base package the same Windows checkout had 106 to 107 failures
(privacy hook executed directly, CRLF knowledge bundle); those are fixed.
The 13 Windows skips are:

- 12 tests that need the pinned official PDF cache. Set `TAX_SKILL_SOURCE_DIR`
  to the directory holding the pinned PDFs; each skip message names it. They
  cover source-byte checks, the sourced branch cases, the sourced calculator
  checks and the fictional replay. With the cache present they do not skip.
- The optional build-plan comparison test was removed (12 November 2026); the
  plan is not part of the repository.

Because those tests were skipped, the fictional replay (`tools/run_fictional.py`)
and the source-byte validation were not exercised on this Windows run after the
tax-year parameter and `.json` rename changes. A Linux run and a run with the PDF
cache are still to be done and recorded here. The independent source-review
receipt names the renamed rule files; its pinned file hashes are unchanged
because the file bytes are unchanged, but the receipt was not re-issued by a
reviewer.

Year packs (12 November 2026): all year-specific files now live in `rules/<year>/`
with a `pack.json` manifest (status `reviewed`, `candidate` or `missing`) and are
read through `tools/year_pack.py`. The 2025 pack is `candidate`: `zh-2025.json`
was amended after the 9 November review (a non-numeric `source_tier` field on each
claim), the receipt hashes were refreshed mechanically (see its `amendments`
entry) and a fresh independent source review is needed to upgrade it. A new year
is taken on with `python -m tools.onboard_year --year N`. The license remains pending. No private benchmark or release has
occurred.
