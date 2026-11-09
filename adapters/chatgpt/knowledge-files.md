# ChatGPT knowledge files

1. From the repository root, run `python3 tools/build_knowledge.py`.
2. Review `output/zurich-tax-public-core.md`, then upload that **single** file
   as Project or Custom GPT knowledge. Paste `instructions.md` into the
   instruction field. No personal profile, documents, output, Git metadata,
   source PDFs or review receipt are included in the generated bundle.
3. Check the current product's file, size and retrieval limits; they may change.
   Ask the session to find a specific module and rule in the bundle. A single
   upload does not guarantee complete indexing or correct retrieval. If the
   file is too large or relevant sections are unavailable, use a Project or
   agent environment that can read the repository tree directly.
4. Perform the official source-cache and reviewed-receipt validation locally
   as described in the root README. The generated bundle does not itself enable
   that check. To perform it within a capable runtime, provide the exact pinned
   official PDFs, `verification/source-review-2025.json`, the source validator
   and the reviewed rule, field-map and lock files at their expected relative
   paths; that runtime also needs Poppler's `pdfinfo` and `pdftotext`. Check
   the product's current upload limits and code/file capabilities. If the
   active runtime cannot validate the exact reviewed files, source bytes and
   receipt, rule-based accepted outputs remain pending.

Taxpayer documents are deliberately absent. Uploading any document to an AI
provider transmits it to that provider; make the privacy decision separately.
The required fresh ChatGPT fictional-run acceptance test has not yet occurred.
