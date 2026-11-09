# Calculation formulas and evidence boundaries

This file specifies arithmetic for optional helpers. It is not a tax rule file,
an eligibility decision, or tax advice. Apply a rule only for its stated tax
year and jurisdiction after checking the relevant official source and an
independent source-review receipt. The source validator must read the actual
source bytes and receipt; a textual `verified` label alone is insufficient.
Input facts, source locators, applicability and final figures require fresh
review. No formula below rounds a figure or establishes a rounding policy.

The examples below use entirely invented numbers, rates and caps to illustrate
arithmetic. They are not the rates, limits or amounts applicable to any tax
year. The fixtures use the year 2025 only to exercise year matching.

## Foreign currency and ownership

For a quote stated in CHF per `q` units of currency, with an evidenced share
from zero to one:

```text
amount_chf = amount_orig × quote_chf / q
declared_chf = amount_chf × evidenced_share
```

For illustration, 12,500 units at an invented CHF 0.65 per 100 units give
CHF 81.25. An evidenced 0.40 share would give CHF 32.50. This quote is invented;
it is not an ESTV rate. The distinction between a quote per 1 and per 100 is
essential and is recorded with the result.

For a rule-based result, use the year-specific source claim for the exact
currency, jurisdiction and rate basis. The helper accepts a year-end claim for
a bank balance or debt only with that year's 31 December valuation date.
The optional Python helper blocks foreign-currency income conversion: the 2025 Zürich guide
(Wegleitung p. 27) describes daily rates for certain foreign securities and
mentions bank balances in the adjacent wording, while general guidance refers
to annual averages. The scope for foreign-bank interest needs an independently
verified case-specific basis. Do not apply an annual average to security
distributions or infer a daily rate. A manual calculation remains possible when
the applicable treatment and an authoritative payment-date quote are
independently verified for the case; retain the date, quote source, units and
ownership evidence. Directly sourced CHF income needs no invented FX conversion.
The helper also does not value physical
foreign cash or securities. Unsupported bases and partial-year or
international allocation remain pending. Preserve source document, locator,
ledger ID, original amount, position ID, and matching year-specific evidence
for ownership and the reason for the share. Never infer 50% from marriage or a
joint-account label. An independent reviewer must verify those claims.

## Professional expenses: other expenses only

For an eligible, evidenced primary employment case with a full year of
employment and residency, and the applicable year/jurisdiction-specific claims:

```text
uncapped_flat = net_employment_income × verified_fraction
flat_other = min(max(uncapped_flat, verified_minimum), verified_maximum)
actual_other = sum(evidenced, classified other-professional-expense items)
comparison = higher of flat_other and actual_other, or a tie
```

The actual alternative includes only items classified as other professional
expenses, each traced to a unique ledger ID and supported classification.
Commute and meals are separate categories and are not added into this
comparison. Home-office-related items remain blocked, as does an unknown
reimbursement status. The caller documents the reimbursement treatment,
basis and completeness of the items. Do
not infer eligibility, annualize or prorate short employment, or make the
taxpayer's choice. A flat or actual amount above employment income is blocked
until the applicable loss treatment is independently verified. Unknown
treatment is pending or needs an advisor.

For illustration, an invented CHF 40,000 net salary, rate 0.05, minimum
CHF 500 and maximum CHF 3,000 give an uncapped and flat amount of CHF 2,000. If
the separately classified actual-other amount is CHF 2,200, the latter is
the higher arithmetic alternative. None of these invented inputs are tax rules.

## Home office

The legally applicable allocation and eligibility method are not implemented.
The helper refuses to produce a deductible home-office amount. A separate
illustration may multiply an evidenced expense by an explicitly supplied and
evidenced allocation share, solely to show arithmetic; it must not be entered
as a deduction without an independently verified applicable method. For
example, an invented expense of CHF 1,800 multiplied by an invented supplied
share of 0.10 produces CHF 180 in illustrative allocation arithmetic only.
No room or area formula is assumed.

## Refund or payment estimate

Start with the actual provisional calculation and supporting payment and
withholding records. Establish whether each cantonal/municipal and federal tax
amount is gross before credits or net of identified credits. Register each
credit once with a unique credit ID, underlying payment ID, kind, amount, year,
source and evidence of applicability. Distinguish wage Quellensteuer from
Swiss investment withholding (Verrechnungssteuer); identify prepayments and
other supported credits separately.

```text
balance = sum(credits not embedded in a net liability)
          - sum(gross or documented net liabilities)
```

A positive balance is an estimated refund; a negative balance is an estimated
payment. A net liability can be negative if the cited statement explicitly
shows a balance in the taxpayer's favor. For a net liability, every embedded
credit must be identified, appear in the credit inventory, and be excluded
from added credits. A credit cannot be embedded in multiple liabilities or
duplicated under another credit ID with the same underlying payment ID. Unknown
basis, missing credit inventory, unclear allocation, or duplicate payments block
the estimate. A split of one payment across several net liabilities needs an
evidenced allocation method and is not implemented by this helper.

For a synthetic gross-basis example, withholding of 11,000, investment
withholding of 250 and a prepayment of 1,000 less canton/municipal tax of
10,000 and federal tax of 2,000 give a provisional refund of 250. For another
synthetic example, if a 9,000 wage withholding is already included in a net
cantonal/municipal liability of 1,000, add only the separate 250 and 1,000
credits, then subtract the net liability of 1,000 and federal gross liability
of 2,000: the balance is −1,750, an estimated payment. Both examples are purely
illustrative. A provisional balance is not the final assessment.

## Scope of arithmetic and rounding

Inputs and outputs use exact finite decimals within the helper's supported
precision; binary floating-point inputs are rejected. The helpers do not
compute tax liability from a tax rate, assess deduction eligibility, authenticate
documents or decide which figures can be entered. Preserve unrounded amounts
until an independently verified rounding rule is shown to apply to that
specific figure. A rounding rule for securities, income and Swiss investment
withholding must not be applied automatically to all intermediate amounts or
to wage withholding. Rounding negative ties is unsupported unless separately
sourced. Apply reviewed return-specific treatment outside these helpers.
