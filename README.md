# Zurich Tax Skill

`zurich-tax-skill` is a model-neutral method in the `ZurichTax` repository for
organizing and checking a Canton Zürich tax return from source documents. It
uses a traceable ledger, explicit decisions, independent review and taxpayer
approval. The taxpayer personally enters and files the return.

The 2025 rules, paper-field references, contracts and privacy guardrails have
been locally accepted after independent review. Implementation and automated
checks cover the supported fictional main case, branch cases and adapter
packaging. A separate fresh final reviewer passed the documented supported local
implementation. Fresh Claude and ChatGPT acceptance runs, the private benchmark
and release have not been completed. A combined arrival-from-abroad,
foreign-broker and home-office case is not a completed supported run. **Do not
treat this repository as a release-ready filing service.** See
[BUILD_STATUS.md](BUILD_STATUS.md) and [REVIEW.md](REVIEW.md).

## Scope and limits

The intended first version covers individual or married Canton Zürich residents
with employment, accounts, housing and standard deductions. The reviewed 2025
core primarily addresses full-year residence and, where relevant, full-year
employment, and supports only the fact patterns and conditions explicitly
documented in its rules. Apply a rule only after verifying its source, year,
applicability and the taxpayer's evidence. The method does not promise a
globally lowest tax.

Broker accounts are within the intended scope. Each security needs verified,
position-specific official tax price or other applicable valuation evidence;
missing or unsupported evidence blocks that position. The optional FX helper
supports documented bank and debt balance cases; it does not perform automatic
security pricing. Use the manual security workflow in
`modules/04-valuation/INSTRUCTIONS.md` and the blank securities template.
The optional Python helper does not choose an income FX basis. The manual core
can process directly documented CHF income or an independently verified
applicable payment-date/rate method; a missing or ambiguous basis or quote
blocks the affected line. Illustrative arithmetic is not an accepted tax result,
and an annual average is not a substitute for missing daily-rate evidence.

Unverified home-office allocation, partial-year or international allocation,
foreign property valuation, unsupported currency/rate bases, particular
securities cases and unclear source-tax credit applicability stay pending until
an applicable method and evidence are independently verified; seek an advisor
where needed. Self-employment bookkeeping, active business owners, inheritance
or gift tax and other cantons are outside the first-version scope. Other tax
years need their own verified rules. Paper form IDs are **not** verified
ZHprivateTax screen IDs. The screen map (`rules/2025/screen-map.json`) marks every
screen and field verified or unverified; unverified entries are checked on the live
form with the taxpayer before anything is typed.

## Prepare a local copy

1. Use Python 3.10 or later and Git. For source integrity checks, install Poppler
   so both `pdfinfo` and `pdftotext` are on `PATH`. The optional calculator and
   ledger helpers use the Python standard library.
2. Keep real taxpayer material in local `profile/`, `documents/` and `output/`
   folders, which are Git-ignored. Copy blank files from `templates/` into those
   folders only when needed; never overwrite an existing case. These blank files
   are not completed profiles, calculations, approvals or returns.
3. Install the privacy hook once per clone:

   ```sh
   ./tools/install-hooks.sh
   ```

   Before sharing, review `git diff --cached` and run
   `python3 tools/privacy_scan.py`. The hook inspects staged blobs, including
   forced additions and examples. It blocks common sensitive patterns and
   private paths, but is local, can be bypassed, and cannot recognize every
   sensitive fact. Independently review all material before sharing.
4. For the 2025 year pack (`rules/2025/`, status in its `pack.json`), inspect the pinned official-source list and
   explicitly fetch the official PDFs into ignored local storage, then validate
   those exact bytes and the existing independent review record:

   ```sh
   python3 tools/fetch_official_sources.py --year 2025
   python3 tools/fetch_official_sources.py --year 2025 --download
   python3 tools/validate_sources.py --year 2025 --accept --review-receipt rules/2025/source-review-2025.json
   ```

   The first command is offline; only `--download` makes network requests. The
   source helper refuses mismatched replacements. A changed source, rule,
   field map or review record must be revalidated and, where appropriate,
   independently reviewed again. An editable review record and passing hashes
   are workflow evidence, not a legal opinion or proof of taxpayer eligibility.
   `--structure-only` or candidate inspection does not authorize a result. See
   [verification/M3-sources.md](verification/M3-sources.md).

Uploading tax documents to an AI platform sends them to that provider, even if
local folders are ignored by Git. Redact AHV numbers and full IBANs when not
needed, consider the provider's available no-training settings, and choose what
to upload deliberately. The generated knowledge bundle contains public method
files only; it cannot guarantee that arbitrary edited public files are anonymous.

## Five-minute platform setup

Prepare the repository and official sources first. Product capabilities and
file limits may change; these are setup instructions, not evidence that a fresh
platform run has succeeded.

### Claude and Claude Code

1. For Claude Code, place the repository tree in a supported skill location,
   such as `.claude/skills/zurich-tax-skill/`, or open the repository directly.
   The root [SKILL.md](SKILL.md) points to canonical [AGENTS.md](AGENTS.md).
2. For Claude.ai Projects, build the single public-core bundle with
   `python3 tools/build_knowledge.py` and add the reviewed output as Project
   knowledge, or use the product's supported skill packaging where available.
3. Ask the session to read `AGENTS.md`, then start module 01. Where native
   subagents are available, use a worker and a fresh independent reviewer.
   See [Claude setup](adapters/claude/README.md).

### ChatGPT Project or Custom GPT

1. Run `python3 tools/build_knowledge.py`, review
   `output/zurich-tax-public-core.md`, and upload that **one** file as knowledge.
2. Paste [the ChatGPT instructions](adapters/chatgpt/instructions.md) into the
   instruction field. Check current product size and retrieval limits and that
   the session can retrieve a chosen module and rule; use a repository-capable
   environment if it cannot. See [knowledge files](adapters/chatgpt/knowledge-files.md).
3. Start module 01 and arrange a reviewer genuinely independent from the worker;
   a role switch alone is only a preliminary pass. The bundle excludes official
   PDFs, the review record and code. If the runtime cannot validate the exact
   reviewed sources, rules and receipt, keep affected rule-based results pending;
   a pasted status is not that validation.

### Generic agent framework

1. Give the framework access to the repository, load
   [the generic system prompt](adapters/generic/system-prompt.md), and point it
   to `AGENTS.md` and `orchestration/pipeline.json`.
2. Map each module to a worker and an independent reviewer gate. Provide the
   local official-source cache and reviewed receipt to the source validator.
3. Ask for module 01; proceed only after each dependency, review and taxpayer
   gate closes. See [generic setup](adapters/generic/README.md).

## Method, verification and tests

The ten modules cover intake, document collection, extraction, valuation,
deductions, optimization, schedule, filing guidance, reconciliation and
archive. Every figure is traceable to a ledger id, source, page and locator.
The real taxpayer must explicitly approve modules 01, 06 and 08; a fictional
approval never authorizes a real case. The taxpayer logs in to ZHprivateTax and
submits personally. After the final entry sheet is approved, the assistant may fill
the return in the taxpayer's own browser session (`tools/form_filler.py`), reading
back every screen; it never presses submit. Do not provide credentials to the agent.

`rules/FORMULAS.md` specifies the arithmetic. `tools/calculators.py` contains
optional standard-library helpers; it does not decide eligibility, authenticate
source facts or choose a rounding policy. `tools/validate_ledger.py` checks the
local ledger data contract but cannot prove that a document or amount is true.
Source, rule, document, eligibility and reviewer checks remain necessary.

For development tests, install `requirements-dev.txt`, then run:

```sh
python3 -m unittest discover -s tests -v
```

Some source tests require the local official cache (`TAX_SKILL_SOURCE_DIR`);
without it those tests skip. The build evidence and remaining
release steps are in [REVIEW.md](REVIEW.md) and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## Tax disclaimer and license

This project is not tax advice. Rules apply only to their stated year, and the
taxpayer remains responsible for the return and any advice sought from the
Steueramt or a qualified advisor. The license decision is pending; [LICENSE](LICENSE)
grants no reuse license.
