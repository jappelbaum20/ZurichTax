# Fictional 2025 branch cases

These are bounded, mutually independent scenario calculations, not completed
married or property-owner tax returns. All household and property facts in
`sources/` are invented. The line references in `cases.json` identify those
fictional documents; a source label is not authenticated proof or a finding
that a real taxpayer qualifies. Official 2025 claim values and paper-field
references come from the separately reviewed rule bundle and its pinned sources.
The scenario date for the procedural examples is **9 November 2026**.

Run the scope check for a candidate and a blocked case:

```sh
python tools/check_case_scope.py examples/fictional-2025/branches/cases.json --case married_household_independent_branches
python tools/check_case_scope.py examples/fictional-2025/branches/cases.json --case blocked_broker_security_valuation
```

The first reports `candidate_for_manual_review`, not eligibility or permission
to file. The second exits with status 2 and identifies missing security-price
and daily-income-FX evidence. The scope checker validates simple input shape and
that a referenced local line exists; it does not authenticate documents, apply
all tax law, decide the meaning of a source, calculate tax liability, or check a
real taxpayer's facts. A user and independent reviewer must establish all
eligibility, amounts, source applicability and choices.

The formulas below use `claims` from `rules/2025/zh-2025.json`. Each claim contains
the official PDF URL, hash, PDF and printed page, year, jurisdiction, unit and
locator. Relevant sources include the 2025 Zürich Wegleitung, W25 pp. 15–16,
18, 20–21 and 29, Zürich forms 300 and 350, and, for the federal two-earner
boundary only, the official federal guidance in the Solothurn tax book p. 3.
The distinction between an income deduction and a calculated tax saving is
essential: no tax rate or liability is computed here.

## Married household alternatives

The fictional records identify an unseparated marriage, one child aged 10 in
the household, independent employment by both spouses and qualifying pension
contributions. The childcare and insurance inputs are illustrative, itemized
in `sources/married.txt` lines 1–6. Each remaining-earned-income row is a
separate hypothetical alternative with the other spouse at CHF 48,500; the
income is assumed already reduced by applicable work-related costs and pension
contributions. The zero row represents zero *remaining* income. Real
eligibility must be checked from original records.

For insurance, the fictional health premiums, accident premiums and savings
interest are CHF 6,740, CHF 210 and CHF 85, with CHF 200 premium reduction not
already netted. Thus eligible recorded cost is CHF 6,835. With the assumed
married/covered status and one qualifying child:

```text
eligible cost = 6740 + 210 + 85 - 200 = CHF 6835
ZH cap        = insurance.married.covered.zh + insurance.dependent_increment.zh = 5800 + 1300 = CHF 7100
DBST cap      = insurance.married.covered.dbst + insurance.dependent_increment.dbst = 3700 + 700 = CHF 4400
ZH deduction  = min(6835, 7100) = CHF 6835
DBST deduction= min(6835, 4400) = CHF 4400
```

The paper-form transfer is form 300 field 270 after the separate insurance
worksheet. Premium reductions must not be deducted twice. The caps and
eligibility differ where pension contributions, household or dependent status
differ.

For the two-earner deduction, let `L` be the lower *remaining* earned income.
Assuming both spouses independently earn and the documented conditions apply:

```text
ZH   = min(L, two_earner.zh.maximum)
DBST = L when L <= two_earner.federal.minimum
       otherwise min(max(L × two_earner.federal.rate,
                          two_earner.federal.minimum), two_earner.federal.maximum)
```

| Fictional L, CHF | ZH deduction, CHF | DBST deduction, CHF |
| ---: | ---: | ---: |
| 0 | 0 | 0 |
| 5,700 | 5,700 | 5,700 |
| 6,100 | 6,100 | 6,100 |
| 8,600 | 6,100 | 8,600 |
| 9,200 | 6,100 | 8,600 |
| 17,200 | 6,100 | 8,600 |
| 23,800 | 6,100 | 11,900 |
| 28,200 | 6,100 | 14,100 |
| 36,000 | 6,100 | 14,100 |

The official 2025 Zürich guide describes values above and below CHF 8,600; the
separately cited official Solothurn guidance clarifies the inclusive equality
case for **direct federal tax**, not Solothurn cantonal tax. Substantial
assistance in a spouse's business and unclear income-replacement cases are not
covered. The paper-form transfer is form 300 field 290.

For the assumed qualifying child and care, documented fictional childcare costs
are CHF 10,000 + CHF 16,300 = CHF 26,300:

```text
ZH childcare   = min(26300, childcare.cap.zh)   = CHF 25000
DBST childcare = min(26300, childcare.cap.dbst) = CHF 25800
```

The fictional child is under the `childcare.age_limit`, lives in the household
and the care was needed while both parents worked. Form 300 field 376 holds
the deduction. With one assumed full child deduction and a legally and actually
unseparated marriage, the separate social deductions are:

```text
ZH:   child.full.zh + no separate spouse deduction = 9300 + 0 = CHF 9300
DBST: child.full.dbst + spouse.social.dbst = 6800 + 2800 = CHF 9600
```

Form 300 fields 370 and 365 respectively are the in-household child and federal
spouse deductions. Actual custody, support, age, care connection and allocation
are case-specific; partial or shared deductions are not silently inferred.

## Independent owner alternatives

In each fictional property scenario, the independent title record asserts an
owned, predominantly private dwelling and an established share of 1. The
fictional authority record gives the imputed rental value as CHF 24,600 and the
property market value as CHF 890,000. The two cases are alternatives, not two
claims for one property's same-year costs. Actual expenses are assumed to have
been separately classified as deductible and unreimbursed; evidence and legal
classification of real work require review.

The W25 p. 29 `property.maintenance.flat_rate` claim is 20% of the applicable
gross rental yield, not the market value:

```text
flat = 24600 × 0.20 = CHF 4920
case A: actual CHF 3950 → select flat CHF 4920; net property yield CHF 19680
case B: actual CHF 6800 → select actual CHF 6800; net property yield CHF 17800
```

This is an arithmetic comparison, not a finding that a deduction is approved.
For the first property, form 350 fields 5731 and 5741 distinguish flat and
actual expenses, field 5751 is remaining yield, and field 3953 transfers the
aggregate to form 300 field 188. Buildings used predominantly for business,
building-right interest, energy measures, subsidies, carryforwards and foreign
property allocation require their own sourced treatment.

## Deliberately blocked examples

`cases.json` includes explicit blocked scenarios rather than treating them as
completed branches:

- Arrival partway through 2025 and international allocation have no supported
  annualization or allocation method in these fixtures.
- A joint account without ownership proof has no default 50% share.
- A requested home-office deduction has no verified eligible method or amount.
- A foreign security lacks an applicable tax price/valuation basis. Its separate
  foreign-currency distribution also lacks the required 2025 daily FX quote;
  W25 p. 27 discusses that daily basis. No price or rate is invented.
- A nonzero foreign-bank-interest item has an unresolved 2025 income FX basis.
  The optional reference helper blocks automated foreign-income FX. A manual
  line may proceed only after the item's applicable rate and basis, original
  amount/currency/date, quoted units, official or otherwise source-approved
  quote, provenance and independent review are established. A separately
  sourced CHF gross tax-reporting amount must not be converted again. The core
  manual evidence workflow is in `modules/04-valuation/INSTRUCTIONS.md`;
  foreign brokers or bank deposits are not categorically excluded.
- As of 9 November 2026, the ordinary voluntary NOV request deadline for 2025
  had passed on 31 March 2026; earlier-departure rules can apply. The scenario
  does not assume a late request will be accepted, that an earlier request was
  filed, or that a voluntary request produces savings.

For securities, W25 p. 24 supports recording the applicable year-end tax price
and quote units, and p. 27 describes gross income and foreign securities. The
scope gate can identify missing evidence but cannot authenticate a claimed
source or automatically value a position. Swiss investment withholding and
foreign-source withholding remain distinct; neither is silently credited.
