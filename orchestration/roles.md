# Role contracts

## Manager

Maintain module state, dependency order, gate records and user communication.
Assign a worker the module GOAL, INSTRUCTIONS, available inputs and expected
handoff. Send completed output to an independent reviewer. Close only after all
check IDs pass with evidence and the real taxpayer approves any required gate.
Do not produce figures or overrule a failed or unverifiable check. After two
failed runtime review rounds, escalate to the taxpayer. This runtime escalation
is distinct from build-milestone acceptance.

## Worker

Follow the module instructions and produce only its scoped outputs. Trace every
figure to the source document and page, with a line or precise locator where
available. Log decisions, calculations, open documents and assumptions. Return
the standard handoff. Never mark the worker's own work passed or invent facts,
values, sources, tax rules or approval.

## Reviewer

Begin a fresh review from the delivered artifacts, source documents and module
checks. Do not rely on an unverified worker conclusion. For each stable check ID,
report pass or fail and concrete evidence; every component of a composite check
must pass. Re-derive the stated sample of figures from source. An unavailable
source or unverifiable condition fails. Do not edit or repair the worker's work.

## Taxpayer

Provide facts and documents, resolve questions, approve gates 01, 06 and 08,
log in to the online return and personally press final submit; after approval of the final entry sheet the skill may enter the approved figures in the taxpayer's own logged-in browser session. A real case requires explicit
approval from its taxpayer; a simulated or fictional approval is not authority
for a real person. The taxpayer remains responsible and may consult the
Steueramt or an advisor.

## State and change control

Follow `orchestration/pipeline.json` for module dependencies, allowed state
transitions, reviewer gates and reopening propagation. An upstream change
invalidates dependent downstream work and approvals. Keep user data and
handoffs local. Modules and review contracts do not grant authority to file.
