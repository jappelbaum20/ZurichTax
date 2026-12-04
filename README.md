# Zurich Tax Skill

A model-neutral skill that guides a Canton Zürich taxpayer through a tax return with an AI assistant, year after year.

## Quick start

**What it is.** Instructions, small Python tools (standard library only) and a year pack of sourced rules in
`rules/<year>/`. Your assistant asks short questions, builds your document checklist, reads your figures, compares
deduction options, prepares the entry sheet and saves your records. You see five stages: About you, Documents,
Numbers, Choices, File and archive. It always shows "step n of N" and where you left off.

**What it does not do.** It does not give tax advice, log in for you, hold or type your passwords or access codes,
press the final submit button, or upload your documents. You approve three things yourself: the summary of your
answers, your deduction choices and the final entry sheet. It does not promise the lowest possible tax.

**First start.**
1. Download the [ready-to-upload skill](https://github.com/jappelbaum20/ZurichTax/releases/download/tax-2025.1/zurich-tax-skill.zip) and follow the [Claude](adapters/claude/INSTALL-CLAUDE.md) or [ChatGPT](adapters/chatgpt/INSTALL-CHATGPT.md) instructions. For a local run, open the checkout in Claude Code or a repository-capable assistant and run `./tools/install-hooks.sh` once.
2. Say **“Use the Zürich Tax Skill to start my 2025 Zürich return. Ask me one question at a time.”** Substitute the tax year you actually need.
3. Answer "Do you have Notion?". Yes: connect it in the assistant's own settings (never type a password or key into
   the chat). For local storage, run the skill on your device and keep the ignored `profile/` folder between sessions.
4. Read the consent screen. For the AHV number, IBAN and policy numbers choose: store, store masked, or keep local.
5. Follow the stages. Your assistant checks its own work silently and only tells you when a check fails.

**Coming back later.** Say "continue my tax return". You get a "Where you left off" card: tax year, stage and step,
what is done, what is missing and who must supply it, and one next action. Nothing you answered is asked again.
Months after filing, tell the assistant when the assessment and the final bill arrive; it shows the difference
against what you filed.

**Next year.** You see "Confirm for the new year": tick "Still correct" or write the new value. A changed address
or insurer becomes a new version and the old one stays; a closed account is marked ended, not deleted. What happened
in one year (a move, a marriage, an inheritance) is asked in one "What happened in the new year?" checklist.
If the official guide for the new year is not published yet, the skill only collects documents and confirms your
details, and tells you when to return. Until the rules of a year have had their independent source review, figures
are marked provisional and filing stays blocked. The 2025 rules have that review (see BUILD_STATUS.md).

**Where your data lives.** In Notion (if you chose it) and in `profile/`, `documents/` and `output/` on your
computer. Both are ignored by Git. Original documents are never uploaded to Notion. Values you chose to keep local
(`profile/vault/local-only.json`) never leave the computer. Your read-only yearly pack is in `profile/archive/<year>/`.

**Status.** Read [BUILD_STATUS.md](BUILD_STATUS.md) before trusting any figure: the 2025 rules passed an independent AI source
review (not a tax professional, not the tax office), and the online form map is unverified.

**More.** [docs/SETUP.md](docs/SETUP.md) (setup and method), [docs/JOURNEY.md](docs/JOURNEY.md) (the runner),
[docs/STORAGE.md](docs/STORAGE.md), [docs/YEAR-PACKS.md](docs/YEAR-PACKS.md), [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md),
[docs/GOAL-EVIDENCE.md](docs/GOAL-EVIDENCE.md), [REVIEW.md](REVIEW.md), [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).
Tests: `python -m pytest -q` (set `TAX_SKILL_SOURCE_DIR` to the official PDF cache to avoid skips).

## Disclaimer and license

This is not tax advice. You remain responsible for your return and for any advice you seek from the Steueramt or a
qualified advisor. The license is undecided; [LICENSE](LICENSE) grants no reuse license.
