# Worker instructions: 06-optimization

1. Read the reviewed profile, ledger, decisions and `lever-catalog.json`. Evaluate every listed lever for the stated year and facts; note inapplicable levers with a reason.
2. Compare only eligible alternatives supported by authoritative tax-year rules, source documents, and calculations. Missing facts, marginal rate, eligibility or a rule reference block a numerical claim; use `needs advisor` where appropriate. Never imply a guarantee of the global lowest possible tax.
2a. Each lever in `lever-catalog.json` lists the comparisons that answer it (`comparisons`) and the intake answers that switch them on (`intake_signals`). Run `tools.comparisons.triggered_comparisons(answers)` on the intake answers: `on` means run `run_comparison(id, **facts)`; `ask` means one more fact is needed first. Each comparison gives the options, the CHF deduction per option for canton and federal tax, the estimated tax effect, a recommendation, a short reason, the claims used and what blocks it. Never override a result that says it cannot quantify yet; ask for the missing fact or name the missing rule.
2b. For the tax effect use `tools.tax_estimate` (canton, municipality, church, federal; wealth tax for the state share only). All 2025 figures are candidate rules and stay labelled provisional; an estimate is not an assessment.
3. For each lever record `applied`, `not eligible`, `not worth it` or `needs advisor`, a reason, the rule and source, ledger inputs, alternatives and timing. For each applied lever quantify the supported CHF effect and its marginal rate or sourced tax-calculation method; state uncertainty and prevent double counting across overlapping levers.
4. Treat current-year deadlines and future-year opportunities separately. Any pension withdrawal restriction or property timing effect must be checked against the applicable source; do not infer eligibility or eligibility periods from general examples.
5. Present choices, supported savings, uncertainties and open advisor items to the taxpayer. Record explicit approval of the real taxpayer's choices before closure or module 07. A fictional approval is never approval for a real case.
6. Return a ranked supported-lever list, calculations, decisions and approval record for independent review.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
