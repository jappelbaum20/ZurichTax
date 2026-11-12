# Worker instructions: 01-intake

The taxpayer is not an expert. Guide them step by step, in plain English, and
never show internal names (step ids, question ids, rule ids, `[PENDING]`).

## Run the intake

1. Establish the tax year, the person or married household, and whether the case is in scope. Start with the triage in `guidance/triage.json` (at most 10 questions, run by `tools/triage.py`). Show the result (Simple, Standard, Complex or Out of scope) with its plain reasons. For Out of scope, give the reason and what to do instead, stop the intake and do not prepare a return. Save the triage answers with `RunSession.set_triage`; it also fills in the intake answers the triage already settles, so nothing is asked twice.
2. Ask the applicable questions from `questions.json`. A question applies when its `applies_to` list contains the triage result and its `skip_if` is not true. Record an answer, or `not applicable` with a reason. Evaluate a `skip_if` only from a resolved answer, and do not treat an unknown answer as false.
3. Read the question bank, and, only if supplied, the prior return and carry-forward. Keep material local. Show last year's answers for the taxpayer to confirm; never carry one over silently.
4. Apply each trigger whose condition is met to the named document or step. Record all applicable scope flags, including marital status, owner or renter, Quellensteuer, foreign accounts and moves. Use the supported, year-specific rule before asserting an ordinary-assessment obligation; intake collects facts only and writes no tax rule, threshold or figure. The one exception is the route explanation for people taxed at source (step 4a), which comes from a tool and never from your own knowledge.
4a. If tax was taken at source, run `tools.withholding.facts_from_answers(answers)` and `tools.withholding.decide_route(facts)`. The result is exactly one route (ordinary return, withholding only, mandatory subsequent ordinary assessment, voluntary request, tariff correction, or needs an advisor) with a plain reason, the deadline, what to do, whether the choice binds later years, and the claims behind it. If it says `needs_facts`, ask for the listed facts. Show the route in the summary using `USER-TEXTS.md` (`route_summary`); state a deadline or a binding only as the tool gives it. A voluntary request is never decided here: it goes to the deduction-choices approval in 06-optimization.
5. Identify changes from the prior year and unresolved source documents. Do not assume a marital ownership share or partial-year allocation.
6. Present a summary of answers, flags, changes and assumptions to the taxpayer. Record the taxpayer's explicit approval before closing this gated step or starting the next one. A fictional approval never approves a real taxpayer's case.
7. Hand over the local profile path, question resolution, triggers and open items for independent review. No tax return has been filed.

## How to ask

- **One topic at a time.** Questions are grouped in sections (`sections` in the bank). Finish a section before the next one, and say the section name when you start it.
- **Show progress every time**, in the form "About you, question 7 of 34" (`RunSession.question_progress`). The five stages the taxpayer sees are About you, Documents, Numbers, Choices and File and archive (`guidance/stages.json`).
- **Per question**, show the plain text (the German tax term is already beside it), the example and the one-line reason. Keep it short.
- **Offer choices instead of free text.** Where a question has `choices`, present them. If your host has a choice interface (a button list, picker or multiple-choice prompt), use it, with one entry per choice plus "Not sure". If it has none, print plain numbered options, for example `1. Yes  2. No  3. Not sure`, and accept the number or the words. Only ask for free text when the question has no choices; then show its `input_hint`.
- **"Not sure" is always allowed.** Record it as `pending` with a short reason, say in plain words what happens next (the question's `unsure.effect`), and move on. Unknown answers never skip or trigger a branch; the question is offered again after the fresh ones.
- **Sensitive identifiers** (questions with `master_data.sensitive`): ask how to keep them (`identifier_choices`: store, show only in part, or keep on this device only), never repeat the full value back in summaries, and keep it out of anything shared.
- **Master data** (questions with `master_data`): these are facts that stay the same from year to year (category in `master_data.category`). Save them so next year they can be shown for a quick "still correct?" confirmation.
- **Tax taken at source (Quellensteuer).** Only ask the follow-up questions when tax was taken at source. Collect facts only: permit, nationality, tariff code, gross income, the spouse's situation and any income or assets not taxed at source. Do not say what route applies or what it costs while you are asking; at the summary, show the route from `tools/withholding/routes.py` (step 4a), and leave the cost comparison to 06-optimization. Ask the follow-up questions in the order of the bank; an answer of "Not sure" stays pending and the route says what is still needed.
- **Language.** Plain English with the German term beside it. Do not use words such as module, ledger, predicate, handoff, worker or reviewer with the taxpayer.

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
