# Storage and saved state

## Schema

`schemas/vault.schema.json` is the single data schema. One export is
`{format, version, name, collections}` with seven collections (G5):

| Collection | One record is | Key properties |
| --- | --- | --- |
| `master_data` | one version of a reusable fact | `item_id`, `version`, `kind`, `label`, `valid_from_year`, `ended_year`, `last_confirmed_year`, `supersedes`, identifier fields |
| `tax_years` | one tax year | `status`, `current_step`, `total_steps`, `next_action`, `pack_status`, `key_results` |
| `answers` | one answer for one year | `question_id`, `value`, `state`, `origin` |
| `documents` | one required document for one year | `document_id`, `person`, `status`, `owner`, `kept_locally_at` |
| `deductions` | one comparison for one year | `topic`, `options`, `choice`, `approved` |
| `results` | one figure for one year | `field`, `kind`, `amount_chf` |
| `confirmations` | one line of a yearly list (an item or an answer) | `year`, `kind`, `ref_id`, `still_correct`, `changed`, `ended` |

Property names are lowercase words with underscores so each can become one
database column later. Master data is never overwritten: a change adds a
version (`id` = `item@v2`) whose `supersedes` points at the earlier one; only
`ended_year` and `last_confirmed_year` may be filled in on an existing version.
A sensitive identifier carries `identifier_choice`: `store` (kept as given),
`masked` (all but the last four characters hidden before saving) or
`local_only` (value is dropped; the skill keeps it in `LocalOnlyStore`, which is
never part of the vault or an export).

The identifier choice is enforced in the storage layer, not by the caller.
`StoragePolicy(consent, local_only, sensitive_questions)` is applied in
`VaultStorage.upsert`: no write happens before `Consent.complete()`, a master
data record takes the stricter of the consent choice and its own choice, and an
answer to a question the bank marks sensitive (AHV number, IBAN, policy number)
follows the same choice. The full value is kept in `LocalOnlyStore`, keyed by
the version id (`alex@v2`) or `answer:<id>`; `masked` keeps the full value there
too. `mask_identifier` hides short values completely (fewer than 8 significant
characters). A text guard, `SensitiveValueError`, refuses an AHV-like or
IBAN-like string in any free-text field on the way to Notion when the choice is
not `store`; the run session then writes the placeholder "(kept on this
computer)" and keeps the text locally. Later changes of mind go through
`change_identifier_choice` in `tools/setup_flow.py`: it copies the full value to
the local store, rewrites every earlier version and every answer holding the
number (`rewrite`, which does not re-apply versioning) and sets the new choice.
Notion keeps its own page history; the taxpayer text says how to delete it.

## Interface

`tools/storage/base.py` defines `VaultStorage`. Public methods: `create_vault`,
`upsert`, `get`, `query` (equality filters), `new_master_version`, `end_item`,
`confirm_item`, `master_data_for_year`, `export`, `import_data`, `rewrite`, `set_policy`, `save_confirmation_sheet`, `load_confirmation_sheet`, `direct_edits`, plus
`migrate(source, target)`. Validation, versioning, identifier choices, export
and import are written once in the base class.

## Backends

- `LocalBackend(folder)`: one JSON file per collection in the ignored
  `profile/vault/` folder (`LocalBackend.in_profile(repo_root)`), every write
  atomic (temporary file, flush, replace).
- `MemoryBackend`: in-memory backend for tests.
- `NotionBackend(connector)`: the Notion vault, see below. `FakeNotion` is the
  test connector.

Round-trip tests show all of them give the same export and that data migrates
in both directions (local to Notion and back).

## The Notion backend

The skill has no Notion key. It runs inside an assistant, and the assistant
reads and writes Notion with its own connector tools. So the Notion backend is
four things:

1. **A mapping**, `schemas/notion-vault.json`: one parent page "Zurich Tax",
   seven databases (Master data, Tax years, Answers, Documents, Deductions and
   choices, Results, Yearly confirmations), each field as one plainly named
   column (text, number, select, checkbox), relations that make it easy to
   click through (earlier version, tax year, master data item) and at least one
   readable saved view per database ("Current items", "All years", "Still to
   answer", "Missing documents", "To decide", "Filed figures", "Not confirmed
   yet", and per year "This year" and "Confirm for <year>"). The ID columns hold
   the exact keys; relations are a convenience only. Columns people read
   ("Answer", "Details", "Options") hold plain text (Yes/No, comma lists, one
   line per detail); the exact machine value sits in a hidden "(data)" column
   that the skill reads, so editing the readable text changes nothing. An
   "Empty values (technical)" column keeps the difference between a missing value
   and an empty one so an export round-trips exactly. Master data rows carry a
   hidden "Content hash".
2. **Python** in `tools/storage/notion_backend.py`: `NotionBackend` implements
   the same five primitives as every other backend and turns each into
   connector-neutral operations passed to `connector.execute(operation)`.
   `setup_plan` builds the whole vault as one ordered operation list;
   `verify_connection` writes a test page, reads it back and archives it (also
   when the check fails). Setup is resumable: `describe_database` shows which
   columns, relations and views exist, so running `create_vault` again after an
   interruption only adds what is missing. The page id and database ids are
   kept in `notion-vault.json` (local folder); a later session uses them and
   never creates a second vault when a title search comes back empty.
3. **Instructions for the assistant** (below, plus `modules/00-setup/` and
   `adapters/<host>/NOTION-SETUP.md`).
4. **A fake connector**, `tools/storage/fake_notion.py`, for tests. It is strict
   (unknown column, wrong type, undefined select option, cell over 2000
   characters and a dangling relation are errors).

### Operations and how an assistant carries them out

Every operation is a dict with an `op` key. Values in `properties` are plain:
text as string, number as number, checkbox as true/false, select as the option
text, relation as a list of row ids, empty as null.

| Operation (inputs) | Result | With the host's Notion tools |
| --- | --- | --- |
| `find_vault` (title) | found, page_id, body, databases {title: id} | search for the page "Zurich Tax" at the top level, fetch it, list its child databases |
| `create_page` (title, body, parent_id?) | page_id | create pages |
| `read_page` (page_id) | title, body | fetch |
| `archive_page` (page_id) | | update page / delete page |
| `create_database` (parent_id, title, title_column, properties) | database_id | create database under the page |
| `add_relation` (database_id, column, target_database_id) | | update the database to add a relation column |
| `create_view` (database_id, name, filter, sort, columns, plain_description) | view_id | create view (table) with the filter and sort; the description goes in the view's name or note |
| `describe_database` (database_id) | properties {column: type}, views [name] | fetch the database |
| `query_rows` (database_id, filter?: {column, equals}, cursor?) | rows [{row_id, properties}], next_cursor | query the database with the filter pushed down; pages of 100 rows, follow `next_cursor` until it is empty |
| `create_row` (database_id, properties) | row_id | create pages in the database |
| `update_row` (row_id, properties) | | update page |

`setup_plan(name, year)` is the list to run for first start; later operations
refer to earlier results as `"$ref.key"`. Run it in order, one connector call
per operation. A host with no connector for an operation stops and says so;
the taxpayer can continue on the local backend.

Row properties may come back in Notion's own shapes (rich-text arrays, select
objects, date objects, relation lists); the backend normalises them
(`normalise_property`): checkboxes as true/false (also `__YES__`/`__NO__`),
numbers as numbers (or numeric text), selects as their option text, empty as
null. The fake connector returns these shapes on purpose.

Failures: `RateLimited` and `TimedOut` are retried up to four times with
bounded backoff (0.5, 1, 2, 4 seconds; `sleep` is injectable). After a timeout
on `create_row` the backend first checks whether the row already exists. When it
gives up it raises `ConnectorError` with a plain message that the answers are
saved on this computer.

Direct edits: the backend keeps a local mirror (`master-mirror.json`) of the last
master data records it wrote and a "Content hash" per row. A row whose hash no
longer matches was edited in Notion by hand; `direct_edits()` reports it, the
yearly confirmation treats it as a change, and the old version is restored from
the hash-verified mirror where it exists, otherwise it is flagged. If two rows
claim "Current version", the newest wins on read and the other is repaired.

## Choosing where the vault lives

`tools/setup_flow.py` holds the first-start logic described in
`modules/00-setup/`: `Consent` (backend choice plus one choice per sensitive
identifier group: AHV number, IBAN, policy numbers), `save_master_item`,
`reveal_identifier`, `create_vault` and `migrate_to_notion`. The choices per
identifier are `store`, `masked` (last four characters) and `local_only`
(`LocalOnlyStore` holds the value; it is not in the vault or any export).
Identifiers not named on the consent screen stay local. Nothing is stored
before the consent is complete. The consent is saved beside the local vault as
`consent.json` and is not part of an export. Declining Notion uses
`LocalBackend` for everything; `migrate_to_notion` moves it later after the
taxpayer sees the consent screen again.

## Year-over-year confirmation

`tools/yearly_confirmation.py` works on any backend. `start_year(vault, N)`
needs year N-1 in the vault and saves the list "Confirm for N" in the
`confirmations` collection: one line per item still on file and one line per
carried answer, each with `still_correct`, `changed` and `ended` empty. In
Notion this is the database "Yearly confirmations" with a view "Confirm for N"
per year (so the list for N stays usable after N+1 starts); the local backends
keep the same records. Each line shows the question in plain wording and a
readable current value. `apply_saved_confirmation(vault, N)` reads it back:
ticked lines are confirmed for N, changed lines get a new version (the old one
stays), ended items are marked ended, and untouched lines stay unconfirmed and
are asked again. Answers for year N are written only from confirmed or changed
lines (origin "carried and confirmed" or "changed") and `RunSession.start` loads
them into the year-N run.

Only questions the bank marks `master_data.reusable` are pre-filled. They are
stable facts (members, birth date, address, employer, accounts, insurer, pension
provider, and for people taxed at source the tariff code, the spouse's status
and the residence type), carried from the item or from last year's answer, and
derived yes/no questions (children, employed, accounts, pension accounts,
vehicles, owned property, health premiums, pillar 3a) that are backed by an item
on file. Nothing is carried silently: each line is confirmed on its own.

One-year events (a move, a marriage, a pension buy-in, an inheritance, expenses
such as donations or medical costs) are never carried. The bank marks them with
an `event` entry (topic and plain wording). `event_checklist(session.answers,
year)` returns the ones that apply, grouped by topic, as one "What happened in
N?" checklist (`event_checklist_text` renders it; the taxpayer text is
`what_happened_checklist` in `modules/01-intake/USER-TEXTS.md`).
`apply_event_checklist(session, ticked)` records a tick as yes (which switches on
that question's follow-ups) and everything else offered as no, both as answers
with origin "new", so intake does not ask them one by one. Amounts, dates and
free text about the year stay follow-up questions and are asked fresh.

`prefill_report` returns the numerator, the denominator and the groups
`stable_facts`, `same_as_last_year`, `reusable_not_on_file`, `events` and
`asked_fresh`; `reusable_ratio` is the G6 measure (applicable stable-fact
questions that are pre-filled). For the fictional household entered through
`RunSession` in year N-1 it is 29 of 29 (100%); 26 events go to the checklist and
6 follow-ups are asked fresh. Of all 61 applicable questions, 29 (47.5%) are
pre-filled, because about half of the questions are one-year events.

## Adding another backend

Subclass `VaultStorage` and implement five small primitives: `_init(name)`,
`_name()`, `_put(collection, record)` (insert or replace by `id`),
`_fetch(collection, id)` and `_list(collection)`. Records are plain JSON
objects with flat, plainly named properties; map each property to a column.
Do not add file or path assumptions. Optionally override `_list_filtered` (filter
pushdown) and `_check_outgoing` (a guard on what leaves the machine). Run the shared tests in `tests/test_storage.py`
and `tests/test_notion_backend.py` against the new class; the export must equal
the local one for the same inputs.

## Saved run state

`tools/run_session.py` wraps `PipelineRun`. `RunSession.start` and
`RunSession.resume` create and reload a run; every answer, document status
change, begin, submit, review, approval, close, reopen and escalation saves at
once (also when the action is refused, because a refused check can reopen a
step). The file `run-state.json` (default `profile/state/<year>/`) holds the
run, the answers and the document statuses with a SHA-256 checksum. Each save
first copies the last good file to `run-state.prev.json`, then replaces the
file atomically. On load a damaged or half-written file is detected and the
previous good copy is used (`recovered_from_previous` is set); if both are
damaged, loading fails with a clear message. With a vault, the `tax_years` row
mirrors status, current step and next action after each save (only when
something changed), and answers and documents are mirrored as rows. A vault
write that fails does not stop the run: it is added to a queue (`pending_writes`
in the saved state), sent again at the next save and when the session resumes,
and the resume card says "n changes not yet in Notion" until it is empty. A
newer change replaces an older queued write for the same row.

`resume_card(session)` returns the structured "where you left off" (tax year,
step n of N, done, missing and who supplies it, one next action, status and a
plain-language `text`); `where_you_left_off(session)` returns the text only.

## Reaching Notion: the bridge

`tools/storage/notion_bridge.py` is the connector the Notion backend uses in a real session. Each operation becomes a
JSON request in a queue folder (`next`), the assistant performs it with its own Notion tools and answers (`result`),
and the task is run again; answered requests are replayed from `requests.json`, so an interrupted session continues.
`status` and `reset` complete the commands. The consent check and the AHV/IBAN guard run before a request is written.
The mapping of each operation to the Claude Notion connector tools, and generic instructions for other hosts, are in
`adapters/*/NOTION-BRIDGE.md`. It suits tasks that can be run again from the start (creating the vault, moving a local
vault to Notion); day-to-day work stays on the local vault. Tested with a scripted assistant over the fake connector
(`tests/test_notion_bridge.py`: the setup and round-trip tests run through the queue). Vault creation and a few
records were also run once against a real Notion with fictional data (`docs/NOTION-WALKTHROUGH.md`); what that run
showed is in each adapter's `NOTION-BRIDGE.md`.

