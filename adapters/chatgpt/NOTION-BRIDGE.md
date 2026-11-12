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

A host with no Notion tool cannot use the Notion vault; the local vault in `profile/` holds the same records.
The bridge has been tested with a scripted assistant over the fake connector only.