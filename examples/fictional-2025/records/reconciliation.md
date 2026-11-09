# Synthetic reconciliation

Every compared output below is an invented paper-field export. Difference is exported amount minus expected amount. No real submission or actual portal export is asserted.

| Field key | Expected CHF | Simulated export CHF | Difference CHF |
| --- | ---: | ---: | ---: |
| income.employment.person1 | 60000.00 | 60000.00 | 0.00 |
| income.securities | 200.00 | 200.00 | 0.00 |
| income.total | 60200.00 | 60200.00 | 0.00 |
| professional.other_flat.person1 | 2000.00 | 2000.00 | 0.00 |
| professional.total.person1 | 2000.00 | 2000.00 | 0.00 |
| deduction.professional.person1 | 2000.00 | 2000.00 | 0.00 |
| insurance.health | 1200.00 | 1200.00 | 0.00 |
| insurance.savings_interest | 200.00 | 200.00 | 0.00 |
| insurance.subsidy | 0.00 | 0.00 | 0.00 |
| insurance.eligible_total | 1400.00 | 1400.00 | 0.00 |
| insurance.subtotal | 1400.00 | 1400.00 | 0.00 |
| insurance.deduction | 1400.00 | 1400.00 | 0.00 |
| deduction.insurance | 1400.00 | 1400.00 | 0.00 |
| deduction.total | 3400.00 | 3400.00 | 0.00 |
| income.net | 56800.00 | 56800.00 | 0.00 |
| income.after_special | 56800.00 | 56800.00 | 0.00 |
| income.taxable.total | 56800.00 | 56800.00 | 0.00 |
| income.taxable.zh_or_ch | 56800.00 | 56800.00 | 0.00 |
| securities.tax_value | 10338.00 | 10338.00 | 0.00 |
| securities.gross_income | 200.00 | 200.00 | 0.00 |
| securities.withholding_claim | 0.00 | 0.00 | 0.00 |
| wealth.securities | 10338.00 | 10338.00 | 0.00 |
| wealth.assets.total | 10338.00 | 10338.00 | 0.00 |
| wealth.taxable.total | 10338.00 | 10338.00 | 0.00 |
| wealth.taxable.zh | 10338.00 | 10338.00 | 0.00 |

No fixture variance is unexplained. The direct source for simulated gross
cantonal/municipal liability is PROV-ZH; federal is PROV-DBST. PREPAYMENT is
the sole nonzero credit and is identified by credit ID `prepayment-A` and
underlying payment ID `payment-A`. Wage Quellensteuer and Swiss investment
withholding are each zero (WAGE-WITHHOLDING and CHF-VST); they are not silently
combined with or added to the prepayment. The projected alternate tax ALT-TAX
is an alternative scenario, not an extra liability or credit.

`PREPAYMENT − PROV-ZH − PROV-DBST = 10,000 − 8,000 − 1,500 = 500`.
This is a positive provisional arithmetic balance in the fictional source,
not evidence of a real refund, return, assessment or filing. Any missing,
changed or extra field, changed source liability, duplicate payment ID or
unexplained difference must block a successful replay.
