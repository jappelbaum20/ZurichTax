# M3 calculator implementation evidence

Run from the repository root:

```sh
python -m unittest discover -s tests -p 'test_calculators.py' -v
```

The implementation run passed 23 tests. Synthetic golden cases cover an FX
quote per 1 and per 100 units; professional-expense minimum, maximum and tie;
illustrative home-office allocation; and gross and net refund arithmetic.
Boundary tests cover nonfinite and floating-point inputs, invalid rates and
shares, mismatched year/basis/currency/unit/jurisdiction, absent or unresolved
ownership and classification, short employment, foreign cash or securities,
partial years and international allocation, missing evidence, and duplicate
credit or underlying-payment identifiers. They verify that home-office amounts
do not enter the other-professional-expense comparison and that an allowance or
actual other expenses above salary are blocked without a verified loss method.

Four explicitly isolated unit tests patch the bundle trust gate to check the
calculator's wiring with invented claims. They do not validate any source,
create a source-review receipt, or authorize a tax result. Other tests verify
that a missing bundle, a plain `verified` flag, missing source bytes or a
missing independent review receipt cannot issue a usable rule bundle. The
fixture values are synthetic, even though 2025 is used for matching tests.

As an additional local integration check, the following command was run with
the pinned official PDFs present. It succeeded only because validation read the
cached sources and then rejected the absent independent review receipt:

```sh
python - <<'PY'
from tools.validate_sources import SourceValidationError, validate_rule_bundle
try:
    validate_rule_bundle('rules/zh-2025.yaml', 'rules/field-map-zh.yaml',
                         '/workspace/work/evidence/official-sources')
except SourceValidationError as exc:
    if 'receipt' not in str(exc).lower():
        raise
    print('Official cached source bytes checked; missing independent review receipt blocked bundle issuance.')
else:
    raise SystemExit('ERROR: missing review receipt was accepted')
PY
```

That source directory is a local cache, not a shipped source or a receipt.
Source validation also depends on the system PDF utilities documented by
`tools/validate_sources.py`. At this handoff no independently authored source
review receipt exists, so a positive calculation using a real validated
`RuleBundle` remains pending; rerun integration with actual source bytes and
the fresh scoped receipt once available. Candidate inspection, synthetic
fixtures, and a worker-authored assertion cannot substitute for that review.

`rules/FORMULAS.md` is the arithmetic specification. Optional standard-library
`tools/calculators.py` implements it with finite `Decimal` inputs and no
rounding. The verified FX and professional comparison paths require the source
validator's `RuleBundle`; the helper rechecks its sources and receipt before
using claims. Input evidence, ownership, classification and credit applicability
still require a reviewer to inspect the underlying taxpayer documents. Returned
figures carry review or illustration status, not an approval to file. Home
office deduction and unsupported cases remain blocked. Refund arithmetic uses
provisional liabilities supplied by the caller; it does not calculate tax
liability or infer that a credit is legally available. These results are
implementation evidence, not independent review or milestone acceptance.
