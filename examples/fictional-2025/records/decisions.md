# Synthetic decisions and lever evaluation

The choices below are fixture assumptions; no real taxpayer approved them.
They are not a guarantee of the global minimum tax. Applied choices still
require a real review and a real taxpayer decision in a real case.

| Lever | Fixture status and reason | Evidence / rule | Illustrative effect |
| --- | --- | --- | --- |
| Other professional expenses | applied: choose supported flat 2,000; equipment costs 600 and is excluded from the flat | SAL-NET; WORK-EQUIPMENT; `professional.other.rate`, `.minimum`, `.maximum`; salary.md P1-L07; expenses.md P1-L05 | Synthetic scenario: 350 saved vs actual option, explained below |
| Pillar 3a | not eligible for a 2025 deduction: no contribution paid | facts.md P1-L08; `pillar3a` | no 2025 claim |
| Pillar 2 buy-in | not eligible: no buy-in | facts.md P1-L08; `pillar2` | no claim |
| Debt interest | not eligible: no debt | facts.md P1-L05; `debt_interest` | no claim |
| Property maintenance | not eligible: rented and no property | facts.md P1-L04–P1-L05; `property_maintenance` | no claim |
| Medical | not eligible: no qualifying out-of-pocket costs reported | facts.md P1-L08; `medical` | no claim |
| Donations | not eligible: none paid | facts.md P1-L08; `donations` | no claim |
| Two-earner deduction | not eligible: single household | facts.md P1-L02; `two_earner` | no claim |
| Childcare | not eligible: no children | facts.md P1-L02; `childcare` | no claim |
| Account allocation | not an elective saving: use evidenced 0.40 beneficial share | ownership.md P1-L03; CHF-JOINT | no separate tax-saving claim |
| Voluntary ordinary assessment | not applicable: ordinary taxation, no wage Quellensteuer | salary.md P1-L06; `nov` | no claim |
| Future timing | not a 2025 deduction: revisit with next-year rules and facts | carry-forward.yaml | no 2025 effect |

The invented projection `projection.md P1-L02` gives BASE-TAX of 9,500;
`P1-L03` gives ALT-TAX of 9,850 with the actual option. The difference is 350.
It also says the hypothetical marginal effect is 0.25 per CHF (`P1-L05`):
`(2,000 − 600) × 0.25 = 350`. These are synthetic scenario inputs, not a
statutory tax rate, measured tax effect or tax engine. The later fictional
gross provisional liabilities sum to the same 9,500; each is counted once in
the refund arithmetic. The selected choice is simulated only.
