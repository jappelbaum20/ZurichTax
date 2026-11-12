# Worker instructions: 02-documents

1. Read the approved profile and triggered document references from intake and `document-catalog.json`; add requirements imposed by verified rules for the stated tax year. If the rules file or its authoritative sources are unavailable, record the missing dependency and block dependent completion.
2. Build the checklist with `tools/document_checklist.py` (or `RunSession.checklist`). It groups the documents by person and topic, shows a plain status for each (Received, Still missing, Not needed, To check) and pre-lists recurring documents from last year when the vault has them. Show it to the taxpayer one topic at a time, in plain English with the German name beside it, using the catalogue texts for who issues a document, how to get it, when it usually arrives, why it is needed and what to do if it is missing. Those arrival times and issuers are practical guidance, not legal deadlines; never state a deadline from the catalogue. Each item keeps an item id, person, year, reason, document category, responsible owner and status. Mark an item `received`, `not applicable` with a reason, or `[PENDING]` with owner. A skipped condition is not evidence of receipt.
3. For every received item, open the actual local file and confirm it belongs to the correct person and year and supports the stated purpose. Document any unreadable, missing, mismatched or duplicated file as `[PENDING]`.
4. Resolve every required pending item before module 03. Compute coverage as received required items divided by required items, excluding items established to be not applicable; if there are no required items, record why instead of dividing by zero.
5. Return the checklist, source locations and unresolved items for independent review without copying taxpayer documents into the shared repository.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
