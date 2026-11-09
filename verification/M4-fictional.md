# M4 fictional main-case implementation evidence

The public main fixture under `examples/fictional-2025/` contains only invented
case facts, source documents and provisional amounts. It has a single,
full-year primary employee, an evidenced 40% share in a joint Swiss bank
deposit, and a separately documented foreign USD bank deposit. The foreign bank
also reports CHF-denominated, CHF-paid gross interest as an original CHF source
figure. The case does not infer a foreign-currency income quote or classify a
broker position as a bank balance.

The fixture includes all 58 intake answers or reasoned skips, 10 required mock
documents, 17 source-indexed monetary ledger rows, separate module 03 and 09
extraction snapshots, ownership and classification evidence, all 19 rule
definitions evaluated, all 12 catalog levers considered, a source-linked
versioned schedule (`records/20261109_ZurichTax_Working-Schedule_v1.md`),
decisions, 25 paper-field expectations, a synthetic export,
reconciliation, numbered mock Beilagen guide, German remarks and 32
unconfirmed carry-forward candidates. Source figures and derived figures are
distinguished. The hypothetical tax liabilities and marginal effect are
explicitly invented provisional-source inputs, not a statutory rate or tax
engine. Expected figures are manually specified in `expected/` and checked
against separately computed results.

Run the main replay with the locally cached pinned official PDFs and the
manager-recorded independent source-review receipt:

```sh
TAX_SKILL_SOURCE_DIR=/workspace/work/evidence/official-sources \
  python -m tools.run_fictional
TAX_SKILL_SOURCE_DIR=/workspace/work/evidence/official-sources \
  python -m unittest discover -s tests -p 'test_fictional.py' -v
TAX_SKILL_SOURCE_DIR=/workspace/work/evidence/official-sources \
  python -m unittest discover -s tests -p 'test_calculators.py' -v
```

The implementation run produced the hand-specified synthetic refund balance
and passed 11 fictional-case tests plus 25 calculator tests, including two
unpatched tests using actual cached PDF bytes and the genuine source-review
receipt. Tests reject an altered, missing or extra export field, changed
provisional liability, unknown gross/net basis, missing credit, duplicate
credit ID or underlying payment, altered source amount/currency/locator,
incomplete intake and broken schedule trace. Source-cache-dependent tests are
skipped if `TAX_SKILL_SOURCE_DIR` is not set; the replay itself requires that
directory and never downloads sources.

The replay is deterministic fixture validation, not a fresh Claude session,
fresh ChatGPT GPT, independently performed review, real portal entry, actual
taxpayer approval, submission, filing or assessment. Its optional pipeline
demonstration uses explicitly mocked review verdicts and approvals inside a
`synthetic` run; those records establish only state-machine mechanics and do
not satisfy the real-person requirements of modules 01, 06 or 08. Paper-form
IDs are sourced; digital ZHprivateTax screen IDs remain unverified. Other
workers' branch cases may demonstrate supported alternatives or explicitly
blocked situations, but the requested combined arrival/broker/home-office
shape is not a completed supported run. A fresh independent review and the
separate cross-platform acceptance tests remain necessary; implementation
test results here are not M4 acceptance.
