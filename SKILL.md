---
name: zurich-tax-skill
description: Guide a Canton Zürich taxpayer through setup, intake, documents, numbers, deduction choices, filing and archive, year after year, with sourced rules, independent checks and taxpayer-controlled filing.
---

# Zurich Tax Skill entry point

Read the repository's `AGENTS.md` first; it is the canonical, model-neutral
method. Follow its module order, reviewer and taxpayer gates, source validation,
privacy rules and tax disclaimer. Drive the whole journey with `tools/journey.py` (`docs/JOURNEY.md`): five stages, a resume card at every point, three taxpayer approvals. Consult `BUILD_STATUS.md` for current limits.
The taxpayer logs in and personally presses final submit; after the final entry sheet is approved you may fill the online return in their own browser session, but never submit or solicit credentials.

This wrapper requires the accompanying repository or public-core knowledge
bundle. It does not itself contain year-specific rules or authorize an output.
