# Review status

## v1 (9 November 2026)

M1 to M3 received a fresh independent source and build review. A separate final reviewer passed the documented
supported local implementation of v1 on 9 November 2026 (140 tests, no skips, on the platform and commit the reviewer
used). The review verified the cited numeric claims and paper field mappings, 55 Git commit probes of the privacy
hook, replay, and the workflow controls. See `verification/M3-source-review.md`.

## v2 (this branch)

No independent review of the v2 build has taken place. What exists is the work package's own checking:

- `docs/GOAL-EVIDENCE.md` gives one row per bullet of the acceptance goals with the file, the test id and an honest
  status. A test checks that every listed test id exists.
- The silent step checks in the journey runner use a separate automatic reviewer id. They are a check by code, not a
  second model, and are not an independent review. A host with a real second reviewer can pass one.
- The 2025 pack and every claim file added in v2 are status `candidate`. The earlier review receipt
  (`rules/2025/source-review-2025.json`) predates those additions, and its file names and hashes were refreshed
  mechanically without a reviewer re-issuing it. A fresh independent source review is required before any figure is
  treated as reviewed and before the filing gate opens.
- Open interpretations are in `rules/2025/REVIEW-QUEUE.md`.

The paper field numbers are not verified screen identifiers of the online return; all 123 screen-map entries are
unverified. This record is workflow evidence, not a legal opinion or approval of a taxpayer's return.
