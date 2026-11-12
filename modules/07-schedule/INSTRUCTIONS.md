# Worker instructions: 07-schedule

1. Start only after the prior modules are closed, the year-specific rules and standard schedule layout are available, and material pending items have been resolved. Use `schedule-contract.json` and the later approved schedule template.
2. Assemble each standard section from the reviewed ledger and decisions without retyping independent figures. Each number must point to a ledger id and, through it, to its source and precise locator. Distinguish sourced values from calculated values and explain all transformations.
3. Record local file name, version, tax year, effective dates, source ledger version and decision references. Use the required versioned naming convention from the contract.
4. Reconcile totals, sections, account shares and deductions to reviewed inputs. An unexplained discrepancy, missing source, field or open item blocks closure; leave an explicit open-items section showing none only when verified.
5. Hand off the schedule and trace list for independent review. When fewer than 10 numerical entries exist, the reviewer traces all available entries and records that fact.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
