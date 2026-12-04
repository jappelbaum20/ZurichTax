# Claude setup

The repository-root `SKILL.md` is the skill wrapper; `AGENTS.md` remains the
canonical method. Preserve the repository tree so the wrapper can actually
reach the modules, rules and orchestration files. Availability, upload controls
and file limits depend on the Claude product and account.

For the uploadable ZIP and Claude menu steps, see [Install the skill](../../docs/SETUP.md#install-the-skill).

## Claude Code

Place a copy of the complete repository in a supported project skill location,
for example `.claude/skills/zurich-tax-skill/`, with its root `SKILL.md` and
`AGENTS.md` together. Alternatively, use the repository directly and instruct
the session to read `AGENTS.md`. Keep local taxpayer files out of any shared
copy and install the local privacy hook as documented in the root README.

## Claude.ai and Projects

If the product supports uploading a skill, use its supported packaging controls
with the public method and root wrapper. Otherwise create a Project, generate
the single public-core bundle described in the root README and add that file as
Project knowledge. Check current file and size limits and that relevant sections
are retrievable. If they are not, use a repository-capable environment.
Uploading taxpayer documents sends them to the provider; review the root privacy
guidance before doing so.

## Roles and source evidence

Where native subagents are available, a manager assigns each module to a worker
and then a fresh independent reviewer. Role-separated passes can prepare work,
but a role switch alone does not establish independence. If no distinct
reviewer is available, leave the review pending; an unverified check fails.
The taxpayer must approve gates 01, 06 and 08 and personally file.

The knowledge bundle includes the recorded review receipt. Official PDFs and executable tools require the repository or skill package and a separate source cache. Run source validation locally as described in the root README. If the
runtime cannot verify that a result is bound to the exact reviewed rules,
sources and receipt, keep the affected result pending. This setup is documented
but has not yet passed the required fresh-platform fictional-run test.

## Guided journey (v2)

When Python and the skill tree are available, drive the work with `tools/journey.py` (see `docs/JOURNEY.md`). With Project knowledge alone, use the bundled guide for intake and checklists, offer a resume card, and keep calculations pending. The taxpayer sees five stages (About you,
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

Second reviewer in the journey runner: where you can start a separate reviewer (a fresh session that has not seen the
worker's reasoning), pass it as `Journey.open(..., reviewer=fn)`. `fn(step, files, journey)` returns
`{"verdict": "pass" or "fail", "evidence": "one plain sentence"}`. It runs on the intake summary, the choices and the
entry sheet before the taxpayer is asked to approve; the journey records reviewer id, files hash and verdict
(`journey.review_record()`). A failed verdict is shown to the taxpayer in plain words, a pass stays silent. Without a
separate reviewer leave `reviewer` out: the record then says "automatic checks only", and you do not call that independent.
