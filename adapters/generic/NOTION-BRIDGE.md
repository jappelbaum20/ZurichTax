# How the skill reaches Notion (the bridge)

The skill holds no Notion key. Its Python code writes each Notion operation as a JSON request into a queue folder
(`python tools/storage/notion_bridge.py next --dir profile/notion-queue`); the assistant performs it with whatever
Notion tools its host offers and hands back the answer (`result --id N --file answer.json`, or `--error "message"`;
`status` and `reset` also exist). A task (create the vault, move a local vault to Notion) is run again after every
answer and replays answered requests from `requests.json`, so it survives an interrupted session. The consent screen
and the AHV/IBAN guard run before a request is written. Delete `profile/notion-vault.json` before each run of an
unfinished task, and run `reset` before a new task. Day-to-day work goes to the local vault.

For each operation (`op` in the request) use the host's equivalent tool and answer in the shape shown:

- `find_vault`: find the top-level page "Zurich Tax" and its databases. Answer `{"found": true, "page_id": "...", "body": "...", "databases": {"title": "id"}}` or `{"found": false}`.
- `create_page`: create a page with `title` and `body`. Answer `{"page_id": "..."}`.
- `read_page`: read it back. Answer `{"title": "...", "body": "..."}`.
- `archive_page`: trash the temporary test page. Answer `{}`.
- `create_database`: create the database under `parent_id` with the listed columns. Answer `{"database_id": "..."}`.
- `add_relation`: add a relation column pointing at `target_database_id`. Answer `{}`.
- `create_view`: create the saved view (filter, sort, columns). Answer `{"view_id": "..."}`.
- `describe_database`: list columns with types and view names. Answer `{"properties": {"Column": {"type": "text"}}, "views": ["name"]}`.
- `create_row`: create a row with `properties`. Answer `{"row_id": "..."}`.
- `update_row`: change only the listed columns. Answer `{}`.
- `query_rows`: rows where `filter.column` equals `filter.equals` (at most 100, with `next_cursor`). Answer `{"rows": [{"row_id": "...", "properties": {...}}], "next_cursor": null}`.

## A whole journey with Notion as the live store

For the taxpayer's day-to-day work (every answer, document, figure, choice, approval and the archive) use
`tools/storage/bridge_journey.py`. Each journey call is a turn: the profile folder is copied at the start of the turn,
the call runs, and when it needs Notion the request is queued and the call stops. After you answer the request, run the
same call again: the folder is put back to the copy, the answered requests are replayed from `requests.json`, and the
call reaches the request that is still open. When the call finishes, its value is returned and the next call starts
from the state it left, so nothing is done twice. Between calls nothing is waiting, so a closed session resumes from the files.

    from tools.storage import bridge_journey
    out = bridge_journey.run_turn(HOME, 2025, QUEUE, "answer", "has_prior_return", True)
    # {"done": True, "value": ...}   or   {"done": False, "waiting_for": {"id": 3, "op": {...}, "how": {...}}}

While `done` is false, perform `waiting_for` with the host's tool for that operation (listed on this page), hand back the answer
(`notion_bridge.py result --dir QUEUE --id N ...`) and call `run_turn` again with the same method and arguments. Use a
queue folder outside the profile folder (for example `QUEUE = HOME + "-notion-queue"`). The first call sets the vault up
and costs many requests; later calls cost a handful. The first start needs `open_kwargs={"consent": ...}`.


A host with no Notion tool cannot use the Notion vault; the local vault in `profile/` holds the same records.
The bridge is tested with a scripted assistant over the fake connector. Against a real Notion it has run once, on another host, for vault creation and a few records.

## What a real Notion showed (run with fictional data)

These points come from the first run against a real Notion workspace. Follow them; they are not optional.

- **Find the page exactly.** Notion's search is fuzzy. For `find_vault` compare the title yourself and answer
  `{"found": false}` unless a top-level page is titled exactly "Zurich Tax".
- **Two ids per database.** Notion gives a database a page id and a data source id. Answer `create_database` with the
  data source id as `database_id` and add `"database_page_id": "<the other id>"`. Every later request for that database
  then carries both: `database_id` in `op` and `database_page_id` under `context`. For `find_vault` add
  `"database_page_ids": {"<database id>": "<page id>"}` in the same way.
- **Rows come back escaped.** A Notion tool may return rows as flat objects with a backslash before `_ * [ ] { }`, with
  checkboxes as `__YES__` or `__NO__` and a date as `date:<column>:start`. Do not retype such rows. Save the tool's own
  output to a file and hand it back with `result --dir QUEUE --id N --connector-rows rows.json`; the tool converts it.
  A masked IBAN and the technical columns are read wrongly otherwise.
- **The trash step may need the taxpayer.** If your host moves a page to the trash only after the taxpayer confirms
  it, ask them once to confirm the test page. If they decline, hand back `--error "not confirmed"`; the connection test
  still passes and the test page stays, so tell them its title.
- **Views.** The filter operations are `equals`, `does_not_equal`, `is_empty`, `is_not_empty`, `is_checked` and
  `is_unchecked`; several filters all apply. Notion may add the title column to a view.
- **Cost.** Setting the records up takes about 50 requests; saving one record takes one lookup and one write.
