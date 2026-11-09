# 2025 source bundle: candidate and review procedure

The 2025 values and paper-form field map received independent semantic source review; see `verification/M3-source-review.md` and the manager-recorded `verification/source-review-2025.json`. The worker who assembled them did not approve them. Passing structural or byte checks is not a tax opinion and does not establish taxpayer eligibility. Taxpayer-specific facts, actual documents, calculations and output remain local. The repository does not contain the source PDFs.

`rules/zh-2025.yaml`, `rules/field-map-zh.yaml`, and `rules/source-lock-2025.json` are JSON-compatible YAML/JSON. They contain tax-year-specific claims, limits, eligibility summaries, explicit blocked branches, paper-form IDs, and a single source registry. Each numeric claim carries jurisdiction, unit, original URL, applicable tax year, document hash, one-based PDF page, printed page where verified, and a German locator. Fields identify the paper form, person/property, jurisdiction and source; no ZHprivateTax UI field mapping has been verified. Source lock and claim metadata were authored together and must not be described as independent review of each other.

## Obtaining the source files

The source-cache helper is offline unless `--download` is explicitly provided:

```sh
python tools/fetch_official_sources.py
python tools/fetch_official_sources.py --download
python tools/validate_sources.py
```

The second command fetches missing PDFs over HTTPS from the official URLs in the source lock into the git-ignored `documents/official/` folder. It verifies size and SHA-256 before writing, refuses to overwrite mismatched existing files, and uses the caller's normal proxy and CA trust. A later update by the authority can change the bytes at an identical URL: a mismatch blocks rather than silently replacing the pinned evidence. `--source-dir` overrides the cache directory. Fetching or matching a hash does not mean the rule is legally correct or independently reviewed.

`python tools/validate_sources.py --structure-only` checks candidate data and references without checking original PDF bytes. `python tools/validate_sources.py` checks the local bytes, page counts and applicable year evidence as well, but reports `candidate_not_authorized`. These commands make no network requests. Both `pdfinfo` and `pdftotext` from Poppler are required for source-byte checks. Earlier generally applicable forms and instructions are linked to the year-specific 2025 Wegleitung in the source lock; the validator checks the stated basis and source identity but cannot establish legal temporal applicability by itself.

Before an accepted calculation, a genuinely independent reviewer must inspect the source documents and their actual passages, including the original page and context. This review is a human judgment. The manager may then record the review verdict and scope locally in a plain editable receipt (for example, `profile/source-review-2025.json`). The record must include the current exact file/source hashes from candidate inspection. After that:

```sh
python tools/validate_sources.py --accept --review-receipt profile/source-review-2025.json
```

Accepted mode requires the exact cached PDFs, PDF page counts, consistent citations and a review record for the exact source bundle, rules and field map. The record is editable and is a workflow gate, not a cryptographic signature or independent verification mechanism. Any changes to the reviewed rules, field map, source lock, receipt, or cached PDFs block subsequent use until revalidated and, where appropriate, independently reviewed again. The caller is responsible for deciding whether a source review actually qualifies as independent and sufficient.

## Review record format

The following is a *pending template*, not a review pass. The values of `reviewed_files` and `reviewed_documents` must be copied exactly from the output of candidate source-byte inspection after the independent source reviewer has completed the review. A manager records the actual verdict only after receiving it. A `pending` record deliberately fails accepted validation.

```json
{
  "schema_version": 1,
  "tax_year": 2025,
  "verdict": "pending",
  "reviewer": "PENDING",
  "reviewed_at": "PENDING",
  "review_evidence": "PENDING: location of the independent source-review verdict",
  "reviewed_files": {},
  "reviewed_documents": {}
}
```

For programmatic use, `validate_rule_bundle(rules_path, fieldmap_path, source_dir, review_receipt=None)` returns a read-only `RuleBundle` only after byte, source scope and review-record checks. `bundle.require_verified()` rechecks them; `bundle.claim(id)` provides a decimal value and source/unit/jurisdiction/basis metadata, and `bundle.field(id)` provides paper-field metadata. Missing evidence, changed bytes, inconsistent year, invalid page, missing review, an unsupported claim, or an unmapped field raise `SourceValidationError`. The accepted bundle itself does not decide whether a taxpayer is eligible for a particular rule.

## Important limits for source review

- Eligibility and full proof of other professional expenses must be evaluated separately. A home-office amount cannot be added to the other-expense flat amount. The 2025 Wegleitung recognizes a private workroom within this category; actual home-office eligibility and allocation remain blocked pending source and fact review.
- The private vehicle and meal formulas have eligibility and reimbursement conditions. The 240-day figure in the worksheet is a usual guideline, not an unconditional legal ceiling. The 2025 year-end FX PDF distinguishes foreign exchange from banknote rates. Quotes use their printed currency unit, including 100 units for JPY.
- Childcare, child/social deductions, disability, insurance, debt interest, property maintenance and married two-earner deductions have explicit fact conditions. The federal two-earner equality case at CHF 8,600 is corroborated by the Solothurn source solely for direct federal tax; it is not a Solothurn cantonal rule. No rule or result implies that every fact pattern is supported.
- A 2025 Zürich withholding-tax taxpayer's compulsory NOV threshold is **at least** CHF 120,000 of the relevant gross employment income for one person; other income, wealth and status conditions can also trigger NOV. For eligible residents, a properly filed voluntary NOV request is irrevocable and can affect later years. For the 2025 period the ordinary request date was 31 March 2026, subject to the earlier-departure rule; an ordinary assessment can result in a further payment. Taxpayer-specific deadline and procedure remain to be determined from current authority and facts.
- Partial-year immigration or emigration, international allocation, foreign property valuation, unverified ownership, unsupported currencies/rate bases, source-tax credits, special property/energy/pension cases and unverified home-office allocation do not produce an accepted answer. Six 2025 FX quotes are present as explicit examples; additional currency quotes require independently verified source evidence, not substitution with a current-year or banknote rate.
- CHF rounding on the official 2025 securities worksheet PDF page 4 applies to securities tax values and income (commercial whole-franc examples) and to the Swiss investment withholding-tax claim (commercial CHF 0.05 examples). It does not establish a universal rule for all tax intermediates, negative values, or wage Quellensteuer.

## Verification performed by the worker

The local official-source cache was checked against the pinned SHA-256 and length for all 13 PDFs. Candidate validation checked their actual PDF page counts and year evidence where directly present. Source cache and validator do not download by default. The worker-run source tests cover missing source bytes, a modified PDF, wrong tax year, invalid PDF/printed page, missing source hash or locator, invalid jurisdiction, inconsistent FX unit, duplicate JSON key, missing field, pending review and missing review receipt. These are structural and integrity checks only. The subsequent fresh independent semantic review is recorded separately in `verification/M3-source-review.md`.
