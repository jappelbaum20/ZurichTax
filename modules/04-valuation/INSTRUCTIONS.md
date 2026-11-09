# Worker instructions: 04-valuation

1. Read the reviewed ledger, local account register and `valuation-contract.yaml`. Confirm the tax year and the type and date of each asset, debt or income figure.
2. Obtain the applicable official ESTV exchange rate and its citation for the stated year and item. Use the rate type, date and method required by the verified source; do not substitute an unsupported placeholder or an assumed universal rate. Preserve original amount and currency.
3. Establish each ownership share from account title, owner proof or other authoritative evidence and record the reason. Marriage or a joint-account label alone does not establish a 50% share; an unsupported share blocks the affected result.
4. Compute and document CHF and declared amounts from the sourced amount, applicable rate and evidenced share, using the verified rounding policy. Check year-end figures against the relevant 31.12 source for the stated tax year.
5. A partial year, international allocation or other exceptional case remains `[PENDING]` and goes to an advisor unless a verified applicable method and necessary facts support treatment. Never apply blanket proration.
6. Hand off the revised ledger, rate citations, account register and unresolved items for an independent full recomputation.

## Manual securities and broker positions

The optional reference FX calculator does not price securities. A broker can
nevertheless be handled through this manual workflow when the required evidence
and an applicable method are available. Classify each position from the source:
a cash balance is not automatically a bank deposit, and an investment is not
cash. Keep cash balances and each security position separate in the ledger.

For every security, record the issuer or fund description, ISIN or Valor where
available, quantity and quantity unit, the applicable tax-year price or other
supported valuation basis, its currency and quoted unit, price date, and the
official source and page or exact locator. For 2025, the Zürich Wegleitung
pp. 24–25 explains the year-end valuation of listed securities and foreign
currency balances; p. 27 discusses foreign securities and their identifiers.
Use the year-specific ESTV ICTax tax value where applicable. Where only a
foreign listing is available, follow the applicable 2025 guide and document
the relevant December quotation. If the necessary price, classification,
quantity, or applicable valuation method is unavailable, leave the affected
line `[PENDING]`; do not invent a price.

For each position, establish the gross taxable income and its payment or due
date from the relevant 2025 evidence, separately from year-end principal and
asset value. Record its ledger ID, classification, gross amount, original
currency, payment or due date, and source file and page or locator. Record
Swiss investment withholding (Verrechnungssteuer) and
foreign-source withholding separately, with currency, source and locator;
neither is automatically a credit or reclaim. Confirm the applicable column,
relief route and proof before carrying an amount to later modules. Fund income,
professional-trading status and foreign tax credit questions that are not
supported by the evidence go to an advisor. Zürich's 2025 guide pp. 24–27 and
the 2025 Wertschriften- und Guthabenverzeichnis, form 340 pp. 2–3, describe
the securities schedule, gross income, and Swiss withholding columns.

Use the quote's actual unit: multiply quantity by the applicable unit price
only when the source shows a per-unit quotation. Do not multiply an already
totalled statement value or tax value by the quantity a second time. Apply FX
only to an amount actually stated in foreign currency, using the independently
verified rate type and date for that item; a CHF tax value does not need a
second conversion. For 2025, the Wegleitung p. 27 specifies a daily rate for
foreign-currency distributions on foreign securities. Record the distribution
date and the applicable daily quote, quote currency and quoted units, source,
source year, and page or exact locator. Record the reviewer-confirmed reason
the quote and basis apply to this item; without the required rate or basis,
block the affected income line. A supported gross income amount already stated
in CHF on a tax-reporting statement is retained as CHF rather than converted a
second time, subject to independent review of its source and treatment. Zürich's
general currency guidance discusses annual
averages for income, and the 2025 guide's surrounding wording also mentions
foreign balances. Resolve the applicable basis for the specific income item
with an authoritative source or advisor when it is unclear. The current optional
reference helper blocks foreign-income FX until the applicable basis is
resolved; it does not price securities or retrieve daily quotes. This helper
limit does not prevent a separately reviewed manual calculation supported by
the required source evidence. Then apply the
evidenced ownership share, retain unrounded intermediates, and trace every
figure and decision to the ledger. A blank securities register is available at
`templates/securities.example.csv`; copying it does not establish any fact.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
