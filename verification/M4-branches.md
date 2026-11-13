# M4 fictional branch and manual-securities handoff

Status: worker implementation and worker tests complete; a fresh independent
review is still required. These are bounded fictional branch examples, not a
completed married/owner return, tax-liability model, platform-adapter run,
private benchmark, filing or a source-review receipt.

## Scope built

`examples/fictional-2025/branches/cases.json` and its text sources contain nine
separate illustrative scenarios. Three are bounded manual-review candidates:
one married household with twelve documented arithmetic branches across
insurance, two-earner, childcare and social deductions; and two independent
owner property-maintenance alternatives. The two-earner examples include zero,
the CHF 6,100 cantonal boundary, the CHF 8,600 federal equality, and the
CHF 17,200 and CHF 28,200 federal transitions. Owner cases compare 20% of the
sourced gross property yield to qualifying actual costs, with the unrelated
market value kept separate.

Six scenarios are explicitly blocked: partial-year immigration with
international allocation, unknown joint ownership, unresolved home-office
allocation, foreign security without an established price and daily income FX,
nonzero foreign-bank income with an unresolved FX basis, and a voluntary NOV
request considered after the ordinary 2025 deadline as of 9 November 2026.
The gate does not infer a 50% share, establish an official security price, or
reclassify broker cash as a bank deposit. `check_case_scope.py` checks fixture
shape and whether cited local text lines exist, then returns `blocked` or
`candidate_for_manual_review`. Its source labels are not authenticated fact
proof; it has no legal eligibility or tax-liability engine.

## Manual securities and income evidence

The core manual workflow in `modules/04-valuation/INSTRUCTIONS.md` and its
contract distinguish broker cash, bank deposits, and individual securities;
record instrument identity, quantity, applicable year-specific tax price or
other supported basis, quote currency/units/date, source, ownership and gross
income; and keep Swiss investment withholding separate from foreign-source
withholding. An already-totalled statement value is not multiplied by quantity
again. Missing evidence blocks the affected line, and uncertain fund income,
professional-trading status or foreign credit treatment goes to an advisor.
The header-only `templates/securities.example.csv` supplies a blank register.

For 2025, Zürich Wegleitung printed/PDF p. 24 discusses the relevant year-end
security value and currency conversion; p. 27 says foreign-currency income from
foreign securities is converted at the daily rate. That income line needs its
original ledger ID, gross amount, currency, distribution date, applicable
source-approved daily quote with units and date, source year/page/locator, and
reviewer-confirmed method. Missing daily quote or ambiguous applicability blocks
the affected line. The surrounding guide text also mentions foreign Guthaben,
whereas the current general Zürich currency page discusses annual averages for
income. The applicability to nonzero foreign-bank interest remains unresolved
here. Do not silently apply a universal rate or the optional helper. A CHF gross
amount explicitly supported by a CHF tax-reporting statement is kept in CHF,
subject to independent review of the source and tax treatment; it is not
converted again.

The optional reference helper does not price securities, obtain daily rates,
or authorize foreign-income FX. A separately source-supported and independently
reviewed manual securities/income calculation remains possible; broker and
foreign-bank positions are not categorically outside the core workflow. The
positive CHF evidence-presence test below is only a synthetic shape test and
contains no exchange quote or security price.

## Worker verification

With the actual official PDF cache and the previously reviewed 2025 source
bundle:

```sh
TAX_SKILL_SOURCE_DIR=/workspace/work/evidence/official-sources python -m unittest tests.test_branch_cases -v
```

Result: **14 tests passed**, no skips. Five source-bound tests read the actual
pinned source files and existing review record through `validate_rule_bundle`;
they independently recompute the fictional amounts against their cited claims
and check key paper fields. The remaining tests exercise scope blockers, missing
inputs, invalid year/flags, ambiguous ownership, missing source lines, broker
cash classification and a CHF evidence-presence-only case. The date test derives
31 March 2026 from the reviewed 2025 NOV day/month claims and checks that it
precedes the explicit fictional scenario date.

`tests.test_module_contracts` also passed all eight tests with the original
build-plan path supplied through `ZURICH_TAX_BUILD_PLAN`; this verifies that the
manual-workflow additions did not change the plan's exact GOAL/CHECKS rows. The
new securities register was checked as one header-only CSV row with 46 unique
columns. A direct worker check with the privacy identifier detector found no
sensitive-identifier matches in the new branch files, scope gate, tests,
securities template or modified module 04 files. These checks do not replace a
staged privacy scan or the required fresh repository review.
