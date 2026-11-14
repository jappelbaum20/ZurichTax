# How the skill reaches Notion (the bridge)

The skill holds no Notion key and calls no Notion server. Its Python code writes each Notion operation as a JSON
request into a queue folder; the assistant performs the request with its own Notion tools and hands the answer back.
The commands are in `tools/storage/notion_bridge.py`:

    python tools/storage/notion_bridge.py next   --dir profile/notion-queue      # the oldest open request (JSON)
    python tools/storage/notion_bridge.py result --dir profile/notion-queue --id N --file answer.json
    python tools/storage/notion_bridge.py result --dir profile/notion-queue --id N --error "what Notion said"
    python tools/storage/notion_bridge.py status --dir profile/notion-queue
    python tools/storage/notion_bridge.py reset  --dir profile/notion-queue      # before the next task

A task (create the vault, move a local vault to Notion) is run again after every answer; answered requests are
replayed from the file `requests.json`, so an interrupted session continues where it stopped. The consent screen and
the AHV/IBAN guard run before a request is written, so a request never carries a value the taxpayer chose not to
store. Before each run of a task delete `profile/notion-vault.json` unless the task has finished. The tasks above
(create the vault, move a local vault to Notion) can be replayed from the start; a whole journey uses `bridge_journey` below. Never put a Notion
password or key in a request, an answer or the chat.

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


Claude's Notion connector tools for each operation (the request names the operation in `op`):

| Operation (`op`) | What to do | Claude Notion tool | Answer to hand back |
| --- | --- | --- | --- |
| `find_vault` | find the page titled "Zurich Tax" (or the given `page_id`) and its databases | `notion-search`, then `notion-fetch` | `{"found": true, "page_id": "...", "body": "...", "databases": {"title": "id"}}` or `{"found": false}` |
| `create_page` | create a page with `title` and `body` | `notion-create-pages` | `{"page_id": "..."}` |
| `read_page` | read the page back | `notion-fetch` | `{"title": "...", "body": "..."}` |
| `archive_page` | move the temporary test page to the trash | `notion-delete-pages` | `{}` |
| `create_database` | create the database under `parent_id` with its columns | `notion-create-database` | `{"database_id": "..."}` |
| `add_relation` | add a relation column to a database | `notion-update-data-source` | `{}` |
| `create_view` | create the saved view with its filter, sort and columns | `notion-create-view` | `{"view_id": "..."}` |
| `describe_database` | list columns (with types) and view names | `notion-fetch` | `{"properties": {"Column": {"type": "text"}}, "views": ["name"]}` |
| `create_row` | create a row (page in the database) with `properties` | `notion-create-pages` | `{"row_id": "..."}` |
| `update_row` | change only the listed columns of the row | `notion-update-page` | `{}` |
| `query_rows` | rows where `filter.column` equals `filter.equals`, at most 100, with `next_cursor` | `notion-query-data-sources` | `{"rows": [{"row_id": "...", "properties": {...}}], "next_cursor": null}` |

Property shapes in a `query_rows` answer are the ones Notion returns (text as rich-text arrays, select as `{"name": ...}`,
date as `{"start": ...}`, relation as `[{"id": ...}]`). If Notion refuses an operation, hand back `--error` with its message.
The bridge is tested with a scripted assistant over the fake connector. Vault creation, five records and their
read-back have also been run once against the real Notion connector with fictional data (see `docs/NOTION-WALKTHROUGH.md`).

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

With Claude's Notion connector the view text for `notion-create-view` is, for example,
`FILTER "Approved" = TRUE; FILTER "Ended year" IS EMPTY; FILTER "Status" != "Complete"; SORT BY "Tax year" DESC;
SHOW "Name", "Status"` (`is_unchecked` is `= FALSE`). Pass the data source id as `data_source_id` and the
`database_page_id` from `context` as `database_id`. For `query_rows` use `notion-query-data-sources` in rows mode
and hand its output back with `--connector-rows`. `notion-delete-pages` needs the taxpayer's confirmation.
