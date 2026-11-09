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

The final independent suite passed 140 tests with no skips; 55 independent
actual-commit probes and a clean full-source commit also passed. See `REVIEW.md`
for scope and limits. The license remains pending. No private benchmark or
release has occurred.
