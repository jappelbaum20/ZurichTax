# Review status

## v1 (9 November 2026)

M1 to M3 received a fresh independent source and build review. A separate final reviewer passed the documented
supported local implementation of v1 on 9 November 2026 (140 tests, no skips, on the platform and commit the reviewer
used). The review verified the cited numeric claims and paper field mappings, 55 Git commit probes of the privacy
hook, replay, and the workflow controls. See `verification/M3-source-review.md`.

## v2 (this branch)

The 2025 rule pack has had an independent source review (13 November 2026, all six files, no open findings).
The review was done by an independent AI reviewer against the pinned official documents. It was not done by a tax professional or the tax office, and the disclaimer still applies. The review covers the claims, tables and field map against the pinned documents, not the whole v2 build; no
independent review of the build itself has taken place. What exists besides is the work package's own checking:

- `docs/GOAL-EVIDENCE.md` gives one row per bullet of the acceptance goals with the file, the test id and an honest
  status. A test checks that every listed test id exists.
- The silent step checks in the journey runner are deterministic code checks plus an optional second reviewer pass
  that a host can supply. They are not an independent review and the documents do not claim one.
- `reviewed` now needs a recorded review: `candidate_only` false, plus a receipt naming reviewer, date and scope whose
  hashes match the file bytes. `tools/record_review.py` writes it and refuses while findings are open. It records a
  review; it does not perform one.
- The 2025 pack is `reviewed`. The receipt (`rules/2025/source-review-2025.json`) names the reviewer, date and scope and
  holds the hash of each file as shipped plus the hash the reviewer read; the two differ only by `candidate_only`, and the
  tool checked that before recording.
- A coordinator review of this branch found 12 code-fixable items; they were fixed with tests (see `BUILD_STATUS.md`
  and `docs/GOAL-EVIDENCE.md`). That is still the work package's own checking, not an independent review.
- The receipt is an unsigned record inside the repository. It protects against accidental drift (a rule file edited
  after the review, a hash edited on its own), not against deliberate rewriting of both receipt and file. The loader now
  also checks the reviewer's own hash (`reviewed_sha256`, required by `tools/record_review.py`) against each file.
- The review covered the six rule files against the pinned official documents, by an independent AI reviewer. It did
  not cover the screen map, the question bank or the code, and it is not a tax professional's sign-off.
- Open interpretations are in `rules/2025/REVIEW-QUEUE.md`.

The paper field numbers are not verified screen identifiers of the online return; all 123 screen-map entries are
unverified. This record is workflow evidence, not a legal opinion or approval of a taxpayer's return.
