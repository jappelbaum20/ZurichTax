# Worker instructions: 01-intake

1. Establish the tax year, the person or married household, and whether the case is in scope. Read the question bank, and, only if supplied, the prior return and carry-forward. Keep material local.
2. Ask every applicable core question. Record an answer, or `not applicable` with a reason; record missing evidence as `[PENDING]`. Evaluate a `skip_if` only from a resolved answer, and do not treat an unknown answer as false.
3. Apply each trigger whose condition is met to the named document or module. Record all applicable scope flags, including marital status, owner/renter, Quellensteuer, foreign accounts and moves. Use the supported, year-specific rule before asserting an ordinary-assessment obligation.
4. Identify changes from the prior year and unresolved source documents. Do not assume a marital ownership share or partial-year allocation.
5. Present a summary of answers, flags, changes and assumptions to the taxpayer. Record the taxpayer's explicit approval before closing this gated module or starting module 02. A fictional approval never approves a real taxpayer's case.
6. Hand off the local profile path, question resolution, triggers and pending items for independent review. No tax return has been filed.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
