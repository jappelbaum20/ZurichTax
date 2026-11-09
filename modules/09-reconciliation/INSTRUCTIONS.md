# Worker instructions: 09-reconciliation

1. Obtain the taxpayer's actual exported SteuererklärungKompakt and ProvisorischeSteuerberechnung locally; distinguish an entered, submitted, provisional and finally assessed return. If an export or submission evidence is missing, mark the applicable result `[PENDING]`.
2. Compare exported figures against each ledger-linked schedule and entry-sheet line. Record every variance, source, explanation, correction owner and status; an unexplained difference blocks closure and may require upstream reopening.
3. For the plan's withholding-minus-cantonal/municipal-minus-federal estimate, determine whether tax amounts are gross liabilities or already net of withholding and other credits. Identify each verified payment or credit once; never subtract or add withholding, credits, or prepayments twice. If the necessary treatment is unclear, do not assert a numeric refund and seek the authoritative source or advisor.
4. Recompute the estimate using documented amounts and sources, identify whether the result is an estimated refund or payment, and distinguish it from the final assessment. Document any additional verified credits or payments rather than assuming them.
5. Hand off exports, variance table, estimate and source references for independent recomputation; do not state a return was filed without taxpayer evidence.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
