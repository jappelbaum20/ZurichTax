# Release checklist

This is a work list, not authority to publish, file a return or use private
data. The manager records a review result only after the reviewer returns it.

- [x] M1–M3 locally accepted after fresh independent source/build review;
  privacy corrections rechecked by the reviewer.
- [ ] Complete the remaining fictional full-run acceptance and review every
  expected output and unresolved limitation, including the combined
  arrival-from-abroad, foreign-broker and home-office shape.
- [ ] Complete fresh Claude and fresh ChatGPT runs of modules 01–09 on the
  fictional example, with no unexplained variances and evidence of the sessions.
- [x] Obtain a new independent whole-repository review and resolve its findings
  for the documented supported local implementation; see `REVIEW.md`.
- [ ] Verify the current source files, rules, field map and scoped independent
  review receipt; re-review if the pinned material has changed.
- [ ] Review the exact staged material for private data; run the privacy hook
  and the full applicable test suite. Recorded so far: Windows, Python 3.12.10,
  12 November 2026, 127 passed, 13 skipped, 0 failed without the PDF cache. Still
  to record: a run with `TAX_SKILL_SOURCE_DIR` set to the pinned PDF cache (0
  skips expected apart from the optional `ZURICH_TAX_BUILD_PLAN` check) and a
  Linux or CI run.
- [ ] Obtain the owner's license decision and add the chosen license terms.
- [ ] The owner runs the private benchmark locally and signs off; private
  documents and figures never enter the repository or release evidence.
- [ ] Obtain explicit owner authorization for any publication or release tag;
  perform the approved release only after all preceding gates are satisfied.
