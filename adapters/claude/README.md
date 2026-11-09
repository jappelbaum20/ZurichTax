# Claude setup

The repository-root `SKILL.md` is the skill wrapper; `AGENTS.md` remains the
canonical method. Preserve the repository tree so the wrapper can actually
reach the modules, rules and orchestration files. Availability, upload controls
and file limits depend on the Claude product and account.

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

The knowledge bundle intentionally excludes official PDFs, review receipts and
code. Run source validation locally as described in the root README. If the
runtime cannot verify that a result is bound to the exact reviewed rules,
sources and receipt, keep the affected result pending. This setup is documented
but has not yet passed the required fresh-platform fictional-run test.
