# Local templates

All files here are blank starting points, not completed profiles, calculations,
approvals or filed returns. Copy only the files needed for the case into ignored
local `profile/`, `documents/` and `output/` folders. Do not overwrite existing
case data. Use the tax-year rule and field-map source validation supplied with
those files before relying on any value or mapping.

Run `python3 tools/validate_sources.py --help` for the source-validation
workflow. `python3 tools/validate_sources.py --structure-only` inspects
structure without checking source files. `python3 tools/validate_sources.py`
also checks the pinned sources in `documents/official`, but candidate inspection
does not authorize rules or mappings. Acceptance requires the documented
independent review and scoped review record. Taxpayer documents and ownership
still need their own evidence and review.

The blank profile lists the current intake question ids. Replace a null answer
only with a record containing `status` and, for an answered question, `value`;
use the intake contract's unresolved and not-applicable rules. Null means
unresolved, not `false`. Recompute scope flags from confirmed answers.

The ledger, source index, ownership evidence and classification CSVs contain
headers only. Do not fill the shared examples with real data. For local use,
name the copies `profile/ledger.csv`, `profile/source-index.csv`,
`profile/ownership-evidence.csv` and `profile/ledger-classification.csv`.
The ledger has the required 15 columns in the specified order; line-level
locators remain in the separate source index.

For each ledger row, `source_file` is a path relative to the document root;
the source index must tie the row to the same file/page and a precise locator.
Ownership evidence must support each recorded share. In the classification
file, use `standalone`, `total` or `component` and `yes` or `no` for inclusion;
use an aggregation group for totals and components. Do not include both a
group's total and its components in totals.

Validate the copied records locally with:

```sh
python3 tools/validate_ledger.py \
  --ledger profile/ledger.csv \
  --source-index profile/source-index.csv \
  --source-root documents \
  --classification profile/ledger-classification.csv \
  --ownership profile/ownership-evidence.csv \
  --previous-ledger profile/ledger-extracted.csv
```

Provide the unchanged extraction snapshot as `--previous-ledger` for valued or
reviewed rows. The snapshot is a separate file containing extraction-stage rows;
keep it unchanged when progressing to valuation. For an initial extracted-only ledger, omit that argument and
ownership evidence when no share has been recorded. An empty template is not
a valid completed ledger. The technical precision limits are 18 decimal places
for original amounts and FX rates, 12 for ownership shares and two for CHF
amounts; the validator does not choose a tax rounding policy. Passing checks the
stated data contract; it does not prove that a figure, source, legal rule or
ownership claim is true, or that the supplied snapshot is authentic.

For broker holdings, `securities.example.csv` is a separate blank register for
position-specific price, unit, income, withholding, ownership and applicable
FX evidence. Complete it locally using the manual valuation instructions;
missing price or applicable rate evidence blocks the affected position.
