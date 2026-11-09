# Worker instructions: 02-documents

1. Read the approved profile and triggered document references from intake and `document-catalog.yaml`; add requirements imposed by verified rules for the stated tax year. If the rules file or its authoritative sources are unavailable, record the missing dependency and block dependent completion.
2. Build a personal local checklist with an item id, person, year, reason, document category, responsible owner and status. Mark an item `received`, `not applicable` with a reason, or `[PENDING]` with owner. A skipped condition is not evidence of receipt.
3. For every received item, open the actual local file and confirm it belongs to the correct person and year and supports the stated purpose. Document any unreadable, missing, mismatched or duplicated file as `[PENDING]`.
4. Resolve every required pending item before module 03. Compute coverage as received required items divided by required items, excluding items established to be not applicable; if there are no required items, record why instead of dividing by zero.
5. Return the checklist, source locations and unresolved items for independent review without copying taxpayer documents into the shared repository.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
