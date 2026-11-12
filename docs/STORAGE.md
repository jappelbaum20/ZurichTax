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
- `MemoryBackend`: in-memory fake connector for tests. Round-trip tests show
  both give the same export and that data migrates in both directions.

## Adding a backend (for example Notion)

Subclass `VaultStorage` and implement five small primitives: `_init(name)`,
`_name()`, `_put(collection, record)` (insert or replace by `id`),
`_fetch(collection, id)` and `_list(collection)`. Records are plain JSON
objects with flat, plainly named properties; map each property to a column.
Do not add file or path assumptions. Run the shared tests in
`tests/test_storage.py` against the new class; the export must equal the local
one for the same inputs.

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
