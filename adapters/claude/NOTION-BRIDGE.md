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
store. Before each run of a task delete `profile/notion-vault.json` unless the task has finished. Day-to-day work
(answers, documents, choices) goes to the local vault; the move to Notion is the task above. Never put a Notion
password or key in a request, an answer or the chat.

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
The bridge has been tested with a scripted assistant over the fake connector; it has not been run against the real
Notion connector (see `docs/NOTION-WALKTHROUGH.md`).