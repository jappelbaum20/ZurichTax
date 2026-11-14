# Release checklist

This is a work list, not authority to publish, file a return or use private data.

- [x] v1 milestones M1 to M3 locally accepted after independent review.
- [x] Full suite on Windows with the PDF cache: 0 failures, 0 skipped (see `BUILD_STATUS.md`).
- [x] Goal evidence table for G1 to G14 written and its test ids checked (`docs/GOAL-EVIDENCE.md`).
- [x] Linux run in WSL without the PDF cache: 628 OK, 18 skipped, privacy hook blocked a staged identifier.
- [ ] Run the full suite on Linux with Poppler and the PDF cache (locally or through CI) and record the result.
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
- [ ] Obtain explicit owner authorization for any publication or release tag.
