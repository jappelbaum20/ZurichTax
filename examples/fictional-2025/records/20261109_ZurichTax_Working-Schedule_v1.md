# Synthetic 2025 working schedule — 9 November 2026, fixture v1

All amounts, taxpayers and provisional statements are invented. The source
documents and exact line locators are in `source-index.csv`; references below
are ledger IDs. Rule IDs identify the independently reviewed official 2025
source bundle. This is an expected calculation, not a filed return or real
taxpayer approval.

## Income and withholding

| Line | ZH and DBST, CHF each | Ledger input IDs | Calculation / source |
| --- | ---: | --- | --- |
| Net primary salary | 60,000.00 | SAL-NET | Source salary amount |
| Bank interest | 200.00 | CHF-INTEREST, FOREIGN-CHF-INTEREST | Foreign interest is reported and paid directly in CHF; no income FX is inferred |
| Total income | 60,200.00 | SAL-NET, CHF-INTEREST, FOREIGN-CHF-INTEREST | Salary plus interest |
| Wage Quellensteuer | 0.00 | WAGE-WITHHOLDING | Synthetic payroll source |
| Swiss investment withholding | 0.00 | CHF-VST | Synthetic account source at evidenced share |

## Deductions and supported choices

| Line | ZH and DBST, CHF each | Ledger input IDs | Calculation / rule |
| --- | ---: | --- | --- |
| Other professional expenses, selected flat | 2,000.00 | SAL-NET | `professional.other.rate`, `.minimum`, `.maximum`; compare separately with WORK-EQUIPMENT |
| Insurance and eligible savings interest | 1,400.00 | HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST | Net supported premiums plus savings interest, limited by `insurance.other.covered.zh` and `.dbst` |
| Total deductions | 3,400.00 | SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST | Flat plus insurance; no overlapping effective work costs |
| Net and taxable income | 56,800.00 | SAL-NET, HEALTH-PREMIUM, PREMIUM-REDUCTION, CHF-INTEREST, FOREIGN-CHF-INTEREST | Income less deductions; no additional special or social deductions in this synthetic household |

The ZH and DBST values happen to coincide in this fixture because the
evidenced insurance amount is below both separately sourced caps. They are
not assumed equal for other taxpayers or years. The unsupported home-office
branch and the other unclaimed categories are documented in `decisions.md` and
`rule-evaluation.json`.

## Assets and ownership

| Line | ZH, CHF | Ledger input IDs | Calculation / evidence |
| --- | ---: | --- | --- |
| Joint Swiss bank deposit, supported share | 4,000.00 | CHF-JOINT | Source balance × documented 0.40 ownership share |
| Foreign bank deposit | 6,338.00 | USD-BANK | 8,000 USD × `fx.USD.year_end` per one USD × documented share 1.00 |
| Total assets and wealth before any tax calculation | 10,338.00 | CHF-JOINT, USD-BANK | Sum supported shares; no debts in source facts |

## Debts and debt interest

Not applicable for this synthetic case: the facts source records no loans,
overdrafts, mortgages or other debts. No debt or debt-interest amount is
claimed.

## Other standard sections

No owned property, vehicles, crypto, securities, business interests, pension
buy-ins, pension withdrawals, childcare, alimony, medical expense or donations
are reported in this fictional case. Their reviewed applicability is recorded
in `rule-evaluation.json`; inapplicable fields are left unpopulated.

## Provisional comparison and reconciliation

The simulated provisional statement supplies gross cantonal/municipal liability
of 8,000 and gross federal liability of 1,500; the sole documented synthetic
prepayment is 10,000. The resulting provisional refund arithmetic is 500.
These amounts are source facts for the fixture, not outputs from a tax-rate
engine. No statutory marginal rate is implied. Formula details, the alternative
scenario and limitations are in `decisions.md` and `reconciliation.md`.

## Open items

None for the defined synthetic arithmetic and source-fixture checks. The real
digital UI, taxpayer review, filing and assessment are outside this fixture and
remain unverified.
