# The journey runner

`tools/journey.py` is the one entry point an assistant drives, stage by stage. It wraps the saved run
(`tools/run_session.py`), the vault (`tools/storage/`), the yearly confirmation, the document checklist, the
comparisons and estimate, the withholding route, the form filler and the archive. It adds no tax rule.

```python
from tools.journey import Journey
j = Journey.open(home, year, consent=consent, connector=notion_or_None)   # first start or resume
j.card_text()                                                              # "Where you left off"
```

`Journey.open` creates the vault on the chosen backend after the consent screen, or resumes the saved run for that
year. `home` is the ignored `profile/` folder: `vault/`, `state/<year>/`, `output/<year>/`, `archive/<year>/`.

| Stage | Calls | Gate |
| --- | --- | --- |
| About you | `triage`, `confirmation` and `confirm` (year 2 on), `events` and `apply_events`, `next_question` and `answer`, `withholding_route`, `submit_intake` | approval 1: `approve("01-intake", taxpayer_said_yes=True)` |
| Documents | `checklist`, `set_document`, `submit_documents` | none |
| Numbers | `record_figure` (needs a source), `submit_numbers` | none |
| Choices | `comparisons`, `run_choice`, `run_voluntary_assessment`, `choose`, `estimate`, `credit_withheld_tax`, `submit_choices` | approval 2: `approve("06-optimization", ...)` |
| File and archive | `submit_schedule`, `submit_entry_sheet`, `fill_options` (dry run and entry guide), `filler(driver, confirm=...)`, `mark_filed`, `submit_reconciliation`, `archive_year` | approval 3: `approve("08-filing", ...)` |

Later: `record_assessment`, `record_final_bill`.

At any stage: `explain(term)` answers "what does this mean?" from the year's glossary
(`rules/<year>/glossary-<year>.json`, `tools/explain.py`): a plain explanation, the year's amounts read from the
claims, and the page of the official guide. It changes nothing in the run. For a term that is not in the glossary it
returns `found: False` and the rule for answering (official sources only, named; see `AGENTS.md`).

## Rules the runner enforces

- **Pack status** (`mode`): `full` (reviewed), `provisional` (candidate: every figure labelled provisional, and
  `approve("08-filing")` and `fill_options` raise `FilingBlocked` until a source review passes) or `collect_only`
  (missing: documents and master data only; figure steps raise `PackNotReady`; the card says when to return).
- For a real return using a reviewed pack, the runner checks the source cache before returning rule amounts or opening the filing gate. Supply `source_dir`, set `TAX_SKILL_SOURCE_DIR`, or use the repository’s `documents/official/` folder. Missing or changed pins leave the figures pending. Intake and document collection remain available.
- **Approvals** are the pipeline gates. A later step cannot begin before the earlier one is closed, an approval is
  bound to the exact files, and a changed file cancels it. `approve` needs the literal `True`.
- **Silent checks.** Each step is checked by `automatic_checks` (reviewer id `automatic-check`): deterministic code
  checks, not an independent review. A step returns a `StepResult`; show `problems` only when `ok` is false. Where the
  host can start a separate reviewer, pass its `reviewer=` function to `Journey`; only that pass is independent.
  The independent source review of a year pack is separate again (`tools/record_review.py`).
- **Never** submits, logs in, types a credential or uploads a document. `mark_filed` records only the taxpayer's own
  statement that they pressed submit.
- A skipped question's carried answer is dropped (for example tax-at-source details after "tax at source" is
  unticked); `effective_answers()` is what every route, comparison and summary reads.

## Finding the sources for a new tax year

When someone asks for 2026 or any later year, check the pack for **the tax year they named**. If a reviewed pack is available, validate its sources. If the pack is absent, marked missing, or awaiting review, start the following check during the conversation. Repeat on a later visit while publications are outstanding. An installed ZIP does this on use. It has no background schedule.

1. Look for the requested year's full *Wegleitung* and numbered forms on the canton’s tax-return page. Check the edition printed on the document. A partial-year guide marked *unterjährige Steuerpflicht* or *UJ* covers a different case. [Zürich tax forms and guides](https://www.zh.ch/de/steuern-finanzen/steuern/steuern-natuerliche-personen/steuererklaerung-natuerliche-personen.html)
2. With Python, network access and a writable working copy, run `python -m tools.onboard_year --year 2026 --source-dir documents/official/2026`, substituting the requested year in both places. It discovers the cantonal guide and forms and compares them with the preceding year's pack. If intermediate years are missing, prepare them in order. Keep an existing candidate and work through its change report. In a knowledge-only chat, use browsing if available and report the publisher, edition, link and outstanding items. If browsing is unavailable, give the official links and say which sources still need checking.
3. Check each additional source required by the return. For municipal rates, select the tax year and municipality in Zürich’s dataset. For cantonal withholding, use the year tab and follow its federal references. [Zürich municipal rates](https://datenkatalog.statistik.zh.ch/datasets/711%40statistisches-amt-kanton-zuerich/distributions/1776) · [Zürich withholding tariffs](https://www.zh.ch/de/steuern-finanzen/steuern/quellensteuer/quellensteuer-tarife.html)
4. For federal income tax, find the *Direkte Bundessteuer* tariff (Form 58c) applicable to the year. Check withholding circulars, calculation parameters, record formats and the Zürich payroll table for the relevant tax period. For currencies, choose the requested year in ICTax Publications and distinguish annual averages from 31 December rates. Check effective dates for federal ordinances. [Federal Tax Administration](https://www.estv.admin.ch/) · [Federal payroll tariffs](https://www.estv.admin.ch/de/quellensteuertarife-import-in-lohnbuchhaltungssysteme) · [ICTax](https://www.ictax.admin.ch/) · [Fedlex](https://www.fedlex.admin.ch/)
5. Record the publisher URL, applicable year or effective period, download date, byte count and SHA-256 for the edition found. A prior year's PDF, link or checksum is a search clue only. When a page moves, follow the publisher's current catalogue. An archive or another canton can supply a copy of an already pinned edition if the bytes match. Distinguish an unpublished edition from a failed download or an inconclusive search. Tell the taxpayer exactly what you found and what is still pending.
6. With no pack, continue collecting documents and confirming household details. With a candidate, keep figures provisional and filing blocked. Independent review of the new year's claims, tables and sources is required before filing. Maintainers record the review, validate the sources, then publish an updated ZIP for subsequent installations. See `docs/YEAR-PACKS.md` for the review procedure.
