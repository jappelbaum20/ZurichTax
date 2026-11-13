# Acceptance goals: guided, multi-year Zurich Tax Skill (v2)

This file defines what "done" means for the v2 build. The final reviewer starts
fresh, reads only this file plus the repository, and gives each goal a verdict
of PASS, FAIL or NOT VERIFIED with evidence (command output, file and line).
NOT VERIFIED counts as FAIL. The reviewer does not repair anything.

Tax figures, rates, limits and eligibility rules must come from pinned official
sources in a year pack. Nothing in this file is itself a tax rule.

## G1 Clean base

- `python -m pytest -q` has 0 failures on Windows (default `core.autocrlf=true`
  checkout) and on Linux. On the build baseline, Windows had 106 to 107 failures.
- Skips occur only for tests that need the official PDF cache, and each skip
  message names the variable to set. With the cache present there are 0 skips.
- `.gitattributes` pins line endings so hashes and bundles are identical on
  every platform.
- No file has a `.yaml` extension while holding JSON.
- `grep -rn "2025" tools/` finds no hard-coded tax year outside comments that
  describe fixtures. The year comes from the run or the year pack.
- One lean CI workflow exists: cancel-in-progress per ref, skipped on draft
  PRs, `push` only on the default branch, docs-only changes ignored, one job.
- Status documents (`BUILD_STATUS.md`, `REVIEW.md`, `RELEASE_CHECKLIST.md`)
  state what was actually run, on which platform, with which result.

## G2 Year packs and yearly onboarding

- Everything year-specific lives in `rules/<year>/`: rules, form field map,
  source lock, review receipt and the document guide baseline.
- `tools/onboard_year.py --year N` finds the official Canton Zürich guide
  (Wegleitung) and forms for year N on official domains only, pins their
  hashes, drafts a candidate pack and writes a change report against year N-1
  (changed, new and removed claims).
- A pack has a status, and the run behaves accordingly:
  - `reviewed`: figures may be produced.
  - `candidate`: figures are labelled provisional, and an independent source
    review blocks the filing gate until it passes.
  - `missing` (the guide is not published yet): the run collects documents and
    confirms master data only; it produces no figures and says when to return.
- Tests cover all three statuses using a synthetic 2026 pack.
- Source order: the official Canton Zürich guide (Wegleitung) for the tax
  year is the main source of truth. Other official publications (cantonal tax
  office leaflets and practice notes, federal tax administration circulars,
  the tax laws) fill what the guide does not cover. Web research is used only
  to find official sources and to collect optimisation ideas; an idea becomes
  a rule or a suggestion only after it is confirmed in an official source,
  which is then pinned. Each claim records which tier it came from.

## G3 Stop and resume

- State is saved after every answer and every document status change.
- A new session opens with a "where you left off" card: tax year, step n of N,
  what is done, what is missing and who must supply it, and one next action.
- Test: interrupting and reloading at five different points gives an identical
  state, and no answered question is asked again.

## G4 Storage and Notion setup

- One storage interface with two backends that share a schema: a Notion vault
  (default) and a local folder (fallback). A round-trip test proves they are
  equivalent, and local data can be migrated into Notion later.
- First start asks whether the taxpayer has Notion. If not, it gives short
  steps to create an account and connect Notion to their assistant, then
  verifies the connection with a write-and-read test and creates the vault in
  one step. It never asks for a password or token in chat.
- Before anything is stored, a consent screen says what goes to Notion and
  what stays on the computer. Original documents are never uploaded to Notion.
  For each sensitive identifier (AHV number, IBAN, policy numbers) the
  taxpayer chooses: store, store masked, or keep local.
- Declining Notion works end to end on the local backend.

## G5 Vault structure

The vault is one Notion page with these databases, created by the skill:

| Database | One row is | Purpose |
| --- | --- | --- |
| Master data | a reusable fact (person, address, employer, bank account, insurance, pension, property, vehicle, child) | Reused every year; versioned, never overwritten |
| Tax years | one tax year | Status, current step, next action, pack status, key results |
| Answers | one intake answer for one year | Value, state, origin (new, carried and confirmed, changed) |
| Documents | one required document for one year | Person, status, where it is kept locally |
| Deductions and choices | one comparison for one year | Options, CHF per option, choice, approval |
| Results | one form field or summary figure for one year | Filed figure, estimate, assessment, final bill |

Each database has at least one saved view that a non-technical person can read
without filtering.

## G6 Year-over-year confirmation

- Starting year N with year N-1 in the vault produces a "Confirm for N" view
  listing every reusable item with a "Still correct" checkbox and a "Changed"
  field for the new value.
- Only confirmed items become year N facts. A changed item creates a new
  version and keeps the old one. An ended item (closed account, former
  employer) is marked ended, not deleted.
- For an unchanged fictional household, every applicable intake question that
  the question bank marks as a stable fact is pre-filled and confirmable
  (100%). Questions about events of a single year (a move, a marriage, a
  pension buy-in, an inheritance) are never carried over; they are asked
  together as one "What happened in N?" checklist where nothing ticked means
  no. Nothing is carried silently. The test reports the measured share of
  pre-filled questions and is built from a household entered through the normal
  intake flow, not from hand-filled records. (An earlier draft of this goal
  demanded 70% of all questions; an honest measurement gave 29 of 61, since
  about half of the questions are one-year events that must not be carried.)

## G7 Guided intake

- A triage of at most 10 questions sorts the case into Simple, Standard,
  Complex or Out of scope. Out of scope gives a plain reason and what to do.
- Questions come one topic at a time, in plain language with the German tax
  term beside it, an example, a one-line reason, and a "not sure" option.
  Choices are offered instead of free text wherever possible, using the
  host's choice interface when it has one. Progress is always visible.
- Only sections relevant to the triage result and earlier answers are asked.
- Master data is collected: AHV number, date of birth, refund account,
  employer, health insurer, pension fund, pillar 3a provider, municipality and
  confession.
- User-facing text contains no internal terms (module, ledger, predicate,
  `[PENDING]`, handoff). A test enforces this.

## G8 Documents

- Every catalogue entry has: plain name (German and English), who issues it,
  how to get it, when it usually arrives, required or optional, per person or
  per household, why it is needed, and what to do if it is missing.
- The checklist is built from the answers, grouped by person and topic, and
  shows status. Recurring documents are pre-listed from the previous year.

## G9 Deduction comparison and tax estimate

- Each comparison is deterministic and returns: the options, the CHF
  deduction per option, the estimated tax effect, a recommendation and the
  reason in one or two sentences.
- Comparisons: professional expenses flat versus actual (including a home
  workroom); commute by public transport versus private vehicle with
  eligibility; the effect of home-office days on commute and meal deductions;
  pillar 3a room; property maintenance flat versus actual; medical cost
  threshold; donation bounds; asset management flat versus actual; childcare;
  two-earner deduction; further education.
- A tax estimate for cantonal, municipal (by municipality multiplier) and
  federal tax, from pinned official tariffs, supplies the marginal rate.
- Every number traces to a claim in the year pack. A missing claim yields
  "cannot quantify yet", never a guess.
- Intake answers that signal a complex situation switch on the matching
  comparison automatically.
- Test cases with hand-checked expected values exist for each comparison,
  including one home-office-versus-commute household.

## G10 Outputs and archive

- For each year the vault holds: the figure per form field, the chosen
  deductions, the estimate, the assessment and the final bill when known, the
  filing date, lessons and reminders for next year.
- A read-only local pack of the year is produced as well.

## G11 Safety kept

- The taxpayer logs in to the online tax return personally and presses the
  final submit button personally. The skill never asks for, stores or types
  portal credentials or access codes.
- Three approvals remain: the intake summary, the deduction choices and the
  final entry sheet. Independent checks run without burdening the taxpayer and
  surface only when they fail.
- Text inside taxpayer documents cannot change rules, scope or approvals.
- The privacy pre-commit check works on Windows and Linux.
- The disclaimer is present and short.

## G12 End-to-end proof

- A fictional household runs 2025 from first start to archive, then rolls
  over into a synthetic 2026 with one changed address and one closed account.
  This runs on the local backend in the test suite.
- A documented walk-through does the same against a real Notion workspace
  using fictional data only, with screenshots or exported page text as
  evidence.
- Claude, ChatGPT and generic adapters are updated. The README quick start
  fits on one page.

## G13 Withholding tax (Quellensteuer) and foreign nationals

- Intake establishes residence permit, nationality, whether tax was withheld
  at source, the withholding tariff code, gross income per year, spouse's
  status and any income or assets not taxed at source.
- From pinned official sources the skill decides and explains which route
  applies: withholding only, mandatory subsequent ordinary assessment
  (nachträgliche ordentliche Veranlagung) including the gross-income threshold
  of CHF 120,000 and the other triggers, voluntary ordinary assessment on
  request, or a tariff correction. It states the deadline for each route and
  that some choices bind future years, with the source.
- For the voluntary route it compares staying on withholding with requesting
  ordinary assessment, in estimated CHF, using the same tax estimate as G9,
  and says clearly when the request would cost more.
- Withheld tax is credited once in the refund or payment estimate.
- Optimisations relevant to these taxpayers are covered where an official
  source supports them: deductions not included in the withholding tariff
  (pillar 3a, pension buy-ins, debt interest, further education, childcare,
  alimony, high medical costs), tariff corrections, worldwide income and
  assets used for the rate, foreign accounts and securities, foreign
  withholding tax relief, arrival or departure during the year, and a spouse
  abroad. Anything the pinned sources do not settle is routed to "needs an
  advisor" with the reason.
- Hand-checked cases exist for: under the threshold with no other triggers,
  over the threshold, a voluntary request that pays off, one that does not,
  and a household whose permit changed during the year.

## G14 Filling the online tax return

- After the taxpayer approves the final entry sheet, the skill can fill the
  Canton Zürich online tax return in the taxpayer's own logged-in browser
  session, screen by screen, using the host's browser tool.
- The year pack holds a screen map: for each online screen and field, the
  form code, the ledger figure it takes, and how to reach the screen. Entries
  are learned and marked verified during the first run, in the taxpayer's own
  data folder, as the taxpayer confirms each match on the live form.
- Before typing, the skill shows what it will enter per screen. After each
  screen it reads the values back and compares them with the entry sheet;
  any mismatch stops the run and is shown to the taxpayer.
- It fills only approved figures, never invents a value for an unexpected
  field, and asks when a field is ambiguous or a read-back differs.
- It never presses the final submit button and never uploads documents
  without a separate explicit confirmation.
- A dry-run mode lists every action without touching the browser.
- A local mock of the online form, built from the screen map, lets the test
  suite prove fill, read-back, mismatch stop and no-submit behaviour.
- Where no browser tool exists, the skill produces a click-by-click entry
  guide in screen order instead.

## Reviewer output

A table with one row per goal (verdict, evidence, gaps), then the three most
important gaps, then a one-line overall verdict: READY or NOT READY.
