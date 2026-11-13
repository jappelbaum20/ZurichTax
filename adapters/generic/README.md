# Generic framework setup

Give the framework repository access and use `system-prompt.md` as a thin
adapter. Map each module to a worker node and `NN-plan`/`NN-safety` to a fresh
reviewer gate; use `orchestration/pipeline.json` and `roles.md` for state,
dependencies, approvals and reopening. Supply source and local-file access
through the runtime without copying taxpayer data into the repository.

An optional standard-library `tools/pipeline_state.py` provides a reference
state implementation; `rules/FORMULAS.md` defines the arithmetic and
`tools/calculators.py` provides optional helpers. Validate exact official source
files and the review record first, as described in the root README. A framework
without those files or validation capability must keep the affected result
pending. The generic adapter has not been demonstrated as a fresh-platform run.

## Guided journey (v2)

Drive the work with `tools/journey.py` (`docs/JOURNEY.md`), not by hand. The taxpayer sees five stages (About you,
Documents, Numbers, Choices, File and archive), "step n of N" and, when coming back, the "Where you left off" card
(say "continue my tax return"). Year rules come from `rules/<year>/`: reviewed (figures allowed), candidate (figures
labelled provisional, filing blocked until an independent source review passes) or missing (documents and master data
only). Checks run silently and are shown only when one fails. The taxpayer approves three things: the summary of
answers (01), the deduction choices (06) and the final entry sheet (08), and presses submit personally.

## Notion and choices

First start asks "Do you have Notion?". Yes: the taxpayer connects it in the product's own settings (see
`NOTION-SETUP.md`); never ask for a password or key in chat. No: the local `profile/` folder is used and everything
works. A consent screen then asks, for the AHV number, IBAN and policy numbers: store, store masked or keep local.
Offer every multiple-choice question as selectable options where the product has them (Claude and ChatGPT do), and
as a numbered list otherwise. Original documents never go to Notion.
