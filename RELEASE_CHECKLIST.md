# Release checklist

This is a work list, not authority to publish, file a return or use private data.

- [x] v1 milestones M1 to M3 locally accepted after independent review.
- [x] Full suite on Windows with the PDF cache: 0 failures, 0 skipped (see `BUILD_STATUS.md`).
- [x] Goal evidence table for G1 to G14 written and its test ids checked (`docs/GOAL-EVIDENCE.md`).
- [x] Linux run in WSL without the PDF cache: 628 OK, 18 skipped, privacy hook blocked a staged identifier.
- [x] Linux with Poppler and all 24 verified public files, 4 December 2026. The full pre-release baseline passed 751 tests and 1,949 subtests with zero skips. The release notes record the suite for the final tagged build.
- [x] Independent source review of the 2025 pack and its claim files (AI reviewer, not a tax professional), recorded; pack status `reviewed`.
- [ ] Next review: clear the cosmetic items listed in `rules/2025/REVIEW-QUEUE.md`.
- [ ] Verify the screen map against the live online form (123 fields unverified) or keep the entry guide as the only
  route.
- [ ] Run the Notion bridge with a real assistant and Notion tools (`adapters/*/NOTION-BRIDGE.md`); it was tested with
  a scripted assistant only.
- [x] Real Notion, fictional data: vault setup, five records and read-back through the bridge (14 November 2026).
- [ ] Run the rest of `docs/NOTION-WALKTHROUGH.md` (whole journey, stop and resume, roll-over) against a real Notion
  workspace and keep the evidence.
- [ ] Fresh-platform runs of the Claude, ChatGPT and generic adapters on the fictional household.
- [ ] Resolve or accept each open interpretation in `rules/2025/REVIEW-QUEUE.md`.
- [ ] Review the exact staged material for private data; run the privacy hook.
- [ ] Obtain the owner's license decision and add the chosen terms.
- [ ] The owner runs the private benchmark locally and signs off; private documents never enter the repository.
- [x] Owner authorized the private GitHub release of Claude and ChatGPT install files on 4 December 2026.


## Linux source-byte verification, 1 December 2026

The [latest main CI run](https://github.com/jappelbaum20/ZurichTax/actions/runs/45536805007/job/138945301394)
passed 723 tests with 22 skips and 1,926 passing subtests. The workflow calls pytest without configuring
`TAX_SKILL_SOURCE_DIR` or provisioning Poppler. Its result leaves the source-byte checklist item open.

On Debian 13 with Python 3.13.5, pytest 9.2.0 and Poppler 25.03.0, the local public cache
contained 22 of 24 distinct pinned files. The ESTV annual-average PDF republished by Aargau
matches its pin. The ICTax year-end PDF download returned HTTP 403, and the available
year-end copies had different hashes. The current Zürich municipal CSV also had a
different hash. The two missing pins were left out of the cache.

With `TAX_SKILL_SOURCE_DIR` set, the 22 source-dependent tests yielded 6 passed, 9 failed,
7 setup errors and 0 skipped. The missing year-end PDF caused six failures and all
seven setup errors. The missing municipal CSV caused one failure. Two existing
quote assertions failed on the pinned guide and Form 360 because Poppler extracted
different whitespace. The six passing tests covered the glossary, the unchanged-guide
comparison, the raw withholding records and the withholding-tariff source quotes.
