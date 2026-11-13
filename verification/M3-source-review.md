# Independent M1–M3 review

Recorded by the build manager from the verdict of a new GPT-6.1 Sol reviewer
at extra-high reasoning, started without worker conversation or reasoning.
The reviewer inspected the repository, original build specification and original
official source PDFs. It did not repair artifacts or write this record.

**Verdict: PASS for M1–M3**, 2026-11-09. Scope: local candidate `128b52c` plus
the independently verified privacy corrections. This is local build acceptance,
not approval of a taxpayer's return or release acceptance.

The reviewer independently verified all 80 numeric claims and all 123 paper
field mappings against cited original PDF pages. All 13 pinned PDFs matched
their hashes and metadata. No numerical, unit, jurisdiction, year or paper-person
mapping discrepancy remained. Digital ZHprivateTax UI identifiers remain
unverified. Module acceptance-table fidelity, actual JSON Schema validation,
approval scoping, reopening, ledger provenance and calculator guards passed.

The initial review found Unicode/OCR whitespace and line-wrap bypasses in the
privacy hook. A subsequent verification found an overlength placeholder-boundary
bypass. The worker corrected both; the reviewer then independently verified
44 actual Git commit probes across ordinary files and examples, both staged
versus working-tree directions, and a clean full-source commit. Exact synthetic
placeholders remained allowed, while the tested sensitive and extended forms
were blocked. The final reviewed scanner SHA-256 is
`f62642090d6c1605820d95942acd90c0b9a302ab21f1f546ed399ff6e3289cd8`.

The final required suite passed 101 tests, no skips, in 6.310 seconds, with
the original build plan supplied for exact table comparison and the actual
official source cache supplied for integrity checks. Candidate source inspection
passed; accepted issuance without a review record correctly failed. The manager
records the source-review receipt separately after this verdict.

Limits: taxpayer eligibility, actual payment-credit applicability, live filing,
cross-platform runs and M4/M5 were not verified. Unsupported home-office and
allocation branches remain blocked. This record and its associated receipt are
editable workflow evidence, not cryptographic proof or tax advice.
