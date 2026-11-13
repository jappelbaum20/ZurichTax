# Worker instructions: 05-deductions

1. Load the reviewed ledger and the verified `rules/YYYY/zh-YYYY.json` for the tax year. If a rule, cap, threshold, authoritative citation or page is missing, do not calculate or close the affected result.
2. For every rule in that year file, record an evaluation as `applied`, `not eligible` or `needs advisor`, with the applicable rule reference, evidence, and reason. A zero or not-eligible result still needs a supported rationale.
3. For each applicable deduction, show the formula, ledger ids and inputs, year-specific cap or threshold with its source page, any relevant limitation, and the resulting amount. Put decisions and supporting comparisons in the local decisions log.
4. Keep any calculation or eligibility requiring an unsupported rule or advisor decision `[PENDING]`; resolve material pending results before closure. Do not use invented caps, prior-year rates or unsupported partial-year proration.
5. Return the evaluation register, computations, decisions and sources for independent recomputation against the ledger and the applicable Wegleitung.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
