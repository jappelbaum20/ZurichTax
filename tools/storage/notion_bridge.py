"""The bridge between the Notion backend and the assistant's own Notion tools (standard library only).

The skill holds no Notion key and makes no network call. ``NotionBackend`` talks to a *connector* that has one
method, ``execute(operation)``. In a real session that connector is this bridge:

1. The program (the journey, a script) runs with ``BridgeConnector(queue_dir)`` as its connector.
2. When the backend needs Notion, the bridge writes the operation as a JSON request into ``queue_dir`` and stops the
   program with ``BridgeWaiting``.
3. The assistant reads the request (``notion_bridge.py next``), performs it with its own Notion tools (the mapping is in
   ``TOOL_HINTS`` and in ``adapters/*/NOTION-SETUP.md``) and hands the answer back (``notion_bridge.py result``).
4. The program runs again from the start. Requests already answered are replayed from the log in the same order, so
   the program reaches the same point and issues the next request. This is why the queue survives an interrupted
   session: the log is a file, and nothing depends on a process staying alive.

The consent check and the AHV/IBAN guard of ``NotionBackend`` run *before* an operation is written, so a request never
carries a value the taxpayer chose not to store in Notion.

Use it for a task that can be run again from the start without side effects other than the vault: creating the vault
(``tools/setup_flow.create_vault``), moving a local vault to Notion (``migrate_to_notion``), or a script that saves
and reads records. A task is one run to completion; ``reset`` before the next task, because replayed answers are
old answers. A whole journey is run with ``tools/storage/bridge_journey.py``: each journey call is a turn whose local
state is put back before every replay, so nothing is repeated and Notion is the live store.

Commands (all take ``--dir``, the queue folder, which is ignored by Git and holds only vault content)::

    python tools/storage/notion_bridge.py status --dir DIR
    python tools/storage/notion_bridge.py next   --dir DIR            # the oldest open request as JSON
    python tools/storage/notion_bridge.py result --dir DIR --id N --file answer.json   # or --json '{...}'
    python tools/storage/notion_bridge.py result --dir DIR --id N --error "what Notion said"
    python tools/storage/notion_bridge.py reset  --dir DIR            # start a new task (drops the log)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.storage.atomic import write_atomic  # noqa: E402
from tools.storage.notion_backend import ConnectorError  # noqa: E402

LOG_NAME = "requests.json"

# What the assistant does for each operation with the Claude Notion connector, and what it must hand back.
# Other hosts use their own equivalents (a create-page tool, a create-database tool, a query tool, a fetch tool).
TOOL_HINTS: dict[str, dict[str, Any]] = {
    "find_vault": {
        "claude_tools": ["notion-search", "notion-fetch"],
        "do": "Search for a top-level page with this exact title (or fetch page_id if it is given). Fetch it and its child databases.",
        "return": {"found": "bool", "page_id": "id of the page", "body": "the page text", "databases": "{database title: database id}"}},
    "create_page": {
        "claude_tools": ["notion-create-pages"],
        "do": "Create one page with this title and body text (under parent_id if given, otherwise at the top level of the page the taxpayer shared).",
        "return": {"page_id": "id of the new page"}},
    "read_page": {
        "claude_tools": ["notion-fetch"],
        "do": "Fetch the page and read back its title and text.",
        "return": {"title": "text", "body": "text"}},
    "archive_page": {
        "claude_tools": ["notion-delete-pages"],
        "do": "Move the page to the trash (only the temporary test page is ever archived).",
        "return": {}},
    "create_database": {
        "claude_tools": ["notion-create-database"],
        "do": "Create a database on the parent page with this title. The title column is title_column; add the listed properties "
              "(types text, number, select with the listed options, checkbox, date).",
        "return": {"database_id": "id of the new database (its data source)"}},
    "add_relation": {
        "claude_tools": ["notion-update-data-source"],
        "do": "Add a relation property with this column name to the database, pointing at target_database_id.",
        "return": {}},
    "create_view": {
        "claude_tools": ["notion-create-view"],
        "do": "Create a view with this name, the listed filter, sort and visible columns on the database.",
        "return": {"view_id": "id of the new view"}},
    "describe_database": {
        "claude_tools": ["notion-fetch"],
        "do": "Fetch the database and list its columns with their types and the names of its views.",
        "return": {"properties": "{column: {type}}", "views": "[view names]"}},
    "create_row": {
        "claude_tools": ["notion-create-pages"],
        "do": "Create one row (a page whose parent is the database) with these property values.",
        "return": {"row_id": "id of the new row"}},
    "update_row": {
        "claude_tools": ["notion-update-page"],
        "do": "Update the row's properties with these values (only the listed columns).",
        "return": {}},
    "query_rows": {
        "claude_tools": ["notion-query-data-sources"],
        "do": "Query the database for rows (filter: column equals value, if given). Return at most 100 rows and a cursor if there are more.",
        "return": {"rows": "[{row_id, properties: {column: value as Notion returns it}}]", "next_cursor": "text or null"}},
}
REQUIRED = {"find_vault": ("found",), "create_page": ("page_id",), "read_page": ("title", "body"), "create_database": ("database_id",),
            "create_view": ("view_id",), "describe_database": ("properties", "views"), "create_row": ("row_id",),
            "query_rows": ("rows",)}


class BridgeWaiting(BaseException):
    """Raised to stop the program until the assistant has answered ``request``. Not an ``Exception`` on purpose:
    no backend code may swallow it. Catch it at the top of the program (see :func:`run`)."""

    def __init__(self, request: dict[str, Any]) -> None:
        super().__init__(f"waiting for request {request['id']} ({request['op']['op']})")
        self.request = request


class BridgeError(ValueError):
    """The log does not fit the program that is running (the task changed) or an answer is malformed."""


def _key(operation: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(operation, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


class BridgeConnector:
    """A connector (``execute``) that queues requests for the assistant and replays answered ones in order."""

    def __init__(self, queue_dir: str | Path) -> None:
        self.dir = Path(queue_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.cursor = 0

    @property
    def path(self) -> Path:
        return self.dir / LOG_NAME

    def log(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BridgeError("the request log cannot be read; run reset to start the task again") from exc
        return data["requests"]

    def _save(self, entries: list[dict[str, Any]]) -> None:
        write_atomic(self.path, json.dumps({"format": "notion-bridge", "version": 1, "requests": entries}, indent=1,
                                           ensure_ascii=False))

    def execute(self, operation: dict[str, Any]) -> dict[str, Any]:
        entries = self.log()
        seq, key = self.cursor, _key(operation)
        if seq < len(entries):
            entry = entries[seq]
            if entry["key"] != key:
                raise BridgeError("the program no longer issues the requests in the log; run reset to start the task again")
            if entry["status"] == "pending":
                raise BridgeWaiting(entry)
            self.cursor += 1
            if entry["status"] == "failed":
                raise ConnectorError(entry["error"])
            return json.loads(json.dumps(entry["result"]))
        entry = {"id": seq, "key": key, "op": operation, "status": "pending",
                 "how": TOOL_HINTS.get(operation.get("op"), {})}
        self._save(entries + [entry])
        raise BridgeWaiting(entry)

    # -- the assistant's side
    def pending(self) -> dict[str, Any] | None:
        return next((e for e in self.log() if e["status"] == "pending"), None)

    def answer(self, request_id: int, result: dict[str, Any] | None = None, *, error: str | None = None) -> None:
        entries = self.log()
        if not 0 <= request_id < len(entries) or entries[request_id]["status"] != "pending":
            raise BridgeError(f"request {request_id} is not waiting for an answer")
        entry = entries[request_id]
        if error is not None:
            entry.update(status="failed", error=str(error))
        else:
            if not isinstance(result, dict):
                raise BridgeError("the answer must be a JSON object")
            missing = [k for k in REQUIRED.get(entry["op"]["op"], ()) if k not in result]
            if missing:
                raise BridgeError(f"the answer for {entry['op']['op']} lacks: {', '.join(missing)}")
            entry.update(status="done", result=result)
        self._save(entries)

    def status(self) -> dict[str, Any]:
        entries = self.log()
        counts = {s: sum(e["status"] == s for e in entries) for s in ("done", "failed", "pending")}
        return {"requests": len(entries), **counts, "next": next((e["id"] for e in entries if e["status"] == "pending"), None)}

    def reset(self) -> None:
        if self.path.exists():
            self.path.unlink()
        self.cursor = 0


def run(program: Callable[[BridgeConnector], Any], queue_dir: str | Path,
        before: Callable[[], None] | None = None) -> dict[str, Any]:
    """Run ``program(connector)`` once. ``{"done": True, "value": ...}`` or ``{"done": False, "waiting_for": request}``.

    ``before`` runs first on every start: it puts local state back to where the task began (for example it removes
    the small file that remembers the vault ids), because a replay must issue the same requests in the same order."""
    if before is not None:
        before()
    connector = BridgeConnector(queue_dir)
    try:
        return {"done": True, "value": program(connector)}
    except BridgeWaiting as waiting:
        return {"done": False, "waiting_for": waiting.request}


def drive(program: Callable[[BridgeConnector], Any], queue_dir: str | Path, answerer: Callable[[dict[str, Any]], dict[str, Any]],
          limit: int = 5000, before: Callable[[], None] | None = None) -> Any:
    """Run ``program`` to the end with a scripted assistant: ``answerer(operation)`` returns the result (or raises
    ``ConnectorError``). Used by the tests; a real assistant does the same with its Notion tools, one request at a time."""
    for _ in range(limit):
        outcome = run(program, queue_dir, before)
        if outcome["done"]:
            return outcome["value"]
        request = outcome["waiting_for"]
        connector = BridgeConnector(queue_dir)
        try:
            connector.answer(request["id"], answerer(request["op"]))
        except ConnectorError as exc:
            connector.answer(request["id"], error=str(exc))
    raise BridgeError("too many requests for one task")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=("status", "next", "result", "reset"))
    parser.add_argument("--dir", required=True)
    parser.add_argument("--id", type=int)
    parser.add_argument("--file")
    parser.add_argument("--json")
    parser.add_argument("--error")
    args = parser.parse_args(argv)
    bridge = BridgeConnector(args.dir)
    try:
        if args.command == "status":
            print(json.dumps(bridge.status(), indent=1))
        elif args.command == "next":
            request = bridge.pending()
            print(json.dumps(request if request else {"pending": False}, indent=1, ensure_ascii=False))
        elif args.command == "reset":
            bridge.reset()
            print("The request log was cleared.")
        else:
            if args.id is None:
                raise BridgeError("--id is needed")
            if args.error is not None:
                bridge.answer(args.id, error=args.error)
            else:
                text = Path(args.file).read_text(encoding="utf-8") if args.file else args.json
                if text is None:
                    raise BridgeError("give the answer with --file or --json, or the failure with --error")
                bridge.answer(args.id, json.loads(text))
            print(f"Answer for request {args.id} saved.")
    except (BridgeError, OSError, ValueError) as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
