---
name: zurich-tax-skill
description: Help prepare or resume a Canton Zürich individual tax return. Use for Swiss tax documents, municipal rates, deductions, withholding tax or a filing entry sheet. Check the requested tax year before using figures.
---

# Zürich Tax Return Assistant

Resolve resource paths relative to this SKILL.md. Read `AGENTS.md` first; it is the canonical, model-neutral
method. Follow its module order, reviewer and taxpayer gates, source validation,
privacy rules and tax disclaimer. Drive the whole journey with `tools/journey.py` (`docs/JOURNEY.md`): five stages, a resume card at every point, three taxpayer approvals. Consult `BUILD_STATUS.md` for current limits.
On first use, ask the storage question in `modules/00-setup/USER-TEXTS.md` before collecting facts. If the taxpayer chooses their own computer, confirm that the runner can actually write there.
For a year with missing or provisional rules, follow the annual source lookup in `docs/JOURNEY.md` when the user asks for that year.
The taxpayer logs in and personally presses final submit; after the final entry sheet is approved you may fill the online return in their own browser session, but never submit or solicit credentials.

This wrapper requires the accompanying repository or public-core knowledge
bundle. It does not itself contain year-specific rules or authorize an output.
