# Storage and saved state

## Schema

`schemas/vault.schema.json` is the single data schema. One export is
`{format, version, name, collections}` with six collections (G5):

| Collection | One record is | Key properties |
| --- | --- | --- |
| `master_data` | one version of a reusable fact | `item_id`, `version`, `kind`, `label`, `valid_from_year`, `ended_year`, `last_confirmed_year`, `supersedes`, identifier fields |
| `tax_years` | one tax year | `status`, `current_step`, `total_steps`, `next_action`, `pack_status`, `key_results` |
| `answers` | one answer for one year | `question_id`, `value`, `state`, `origin` |
| `documents` | one required document for one year | `document_id`, `person`, `status`, `owner`, `kept_locally_at` |
| `deductions` | one comparison for one year | `topic`, `options`, `choice`, `approved` |
| `results` | one figure for one year | `field`, `kind`, `amount_chf` |

Property names are lowercase words with underscores so each can become one
database column later. Master data is never overwritten: a change adds a
version (`id` = `item@v2`) whose `supersedes` points at the earlier one; only
`ended_year` and `last_confirmed_year` may be filled in on an existing version.
A sensitive identifier carries `identifier_choice`: `store` (kept as given),
`masked` (all but the last four characters hidden before saving) or
`local_only` (value is dropped; the skill keeps it in `LocalOnlyStore`, which is
never part of the vault or an export).

## Interface

`tools/storage/base.py` defines `VaultStorage`. Public methods: `create_vault`,
`upsert`, `get`, `query` (equality filters), `new_master_version`, `end_item`,
`confirm_item`, `master_data_for_year`, `export`, `import_data`, plus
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
   six databases (Master data, Tax years, Answers, Documents, Deductions and
   choices, Results), each field as one plainly named column (text, number,
   select, checkbox; nested values as JSON text), relations that make it easy
   to click through (earlier version, tax year, master data item) and at least
   one readable saved view per database ("Current items", "All years",
   "Still to answer", "Missing documents", "To decide", "Filed figures",
   and per year "This year" and "Confirm for <year>"). The ID columns hold the
   exact keys; relations are a convenience only. A "Blank fields" column keeps
   the difference between a missing value and an empty one so an export
   round-trips exactly.
2. **Python** in `tools/storage/notion_backend.py`: `NotionBackend` implements
   the same five primitives as every other backend and turns each into
   connector-neutral operations passed to `connector.execute(operation)`.
   `setup_plan` builds the whole vault as one ordered operation list;
   `verify_connection` writes a test page, reads it back and archives it.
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
| `query_rows` (database_id, filter?: {column, equals}) | rows [{row_id, properties}] | query the database, following every page of results |
| `create_row` (database_id, properties) | row_id | create pages in the database |
| `update_row` (row_id, properties) | | update page |

`setup_plan(name, year)` is the list to run for first start; later operations
refer to earlier results as `"$ref.key"`. Run it in order, one connector call
per operation. A host with no connector for an operation stops and says so;
the taxpayer can continue on the local backend.

Row properties come back normalised: checkboxes as true/false (the backend
also accepts `__YES__`/`__NO__`), numbers as numbers (or numeric text), selects
as their option text, empty as null.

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
needs year N-1 in the vault and saves a "Confirm for N" list: every item still
on file with `still_correct`, `changed` and `ended` empty. In Notion the list is
the columns "Confirm year", "Current value", "Still correct", "Changed value"
and "Ended" on the Master data rows, shown by the "Confirm for N" view; the
local backends keep it in `confirm-N.json`. `apply_saved_confirmation(vault, N)`
reads it back: ticked items are confirmed for N, changed items get a new
version (the old one stays), ended items are marked ended, and untouched items
stay unconfirmed with their questions asked again. `answers` for year N are
written only from confirmed or changed items (origin "carried and confirmed"
or "changed"). Items map to intake questions in `proposed_answers` (people and
children to the household, address to address, municipality and canton,
employers, accounts, insurance, pension and 3a, property, vehicles) and any
`details` key named like a question id pre-fills that question. `prefill_report`
returns the share of applicable questions that have a proposed answer. Besides
the fixed mapping, every question the intake bank marks `master_data.reusable`
is pre-filled from the items of its `category` (identifier questions such as
the AHV number and IBAN only record how the identifier is kept, never the
number). A question is applicable unless its `skip_if` is already true or it is
about this year only: the "Last year" questions (prior return, carry-forwards,
what changed) are asked fresh and listed separately under `asked_fresh`, not
counted against the reusable ratio. The fictional household test requires at
least 70% and reaches about 82%.

## Adding another backend

Subclass `VaultStorage` and implement five small primitives: `_init(name)`,
`_name()`, `_put(collection, record)` (insert or replace by `id`),
`_fetch(collection, id)` and `_list(collection)`. Records are plain JSON
objects with flat, plainly named properties; map each property to a column.
Do not add file or path assumptions. Optionally add `save_confirmation_sheet`
and `load_confirmation_sheet`. Run the shared tests in `tests/test_storage.py`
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
mirrors status, current step and next action after each save, and answers and
documents are mirrored as rows.

`resume_card(session)` returns the structured "where you left off" (tax year,
step n of N, done, missing and who supplies it, one next action, status and a
plain-language `text`); `where_you_left_off(session)` returns the text only.
