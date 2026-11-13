"""A fake Notion connector for tests.

It understands the operations listed in ``notion_backend`` and keeps pages,
databases and rows in memory. It is deliberately strict, like the real thing:
a column that does not exist, a value of the wrong type, a select option that
is not defined, a relation to a row that does not exist and a cell longer than
2000 characters are all errors, so a wrong mapping fails in tests.

It also behaves like a real connector where that matters: it returns at most
``page_size`` (100) rows per query and a cursor for the rest, it returns rows
in the shapes Notion uses (rich-text arrays, select objects, date objects,
relation lists), it can fail temporarily (``fail_temporarily``), and a search
for the vault can come back empty although the page exists (``search_blind``).
"""

from __future__ import annotations

import copy
import itertools
from typing import Any

from .notion_backend import TEXT_LIMIT, ConnectorError, RateLimited, TimedOut


class FakeNotion:
    def __init__(self, fail_after: int | None = None, page_size: int = 100) -> None:
        self.pages: dict[str, dict[str, Any]] = {}
        self.databases: dict[str, dict[str, Any]] = {}
        self.rows: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.fail_after = fail_after  # raise once this many operations have run
        self._ids = itertools.count(1)
        self.page_size = page_size
        self.search_blind = False         # find_vault by title finds nothing (search index lag)
        self._temporary: list[dict[str, Any]] = []

    def fail_temporarily(self, times: int, kind: str = "rate_limit", op: str | None = None,
                         then_do_it: bool = False) -> None:
        """The next ``times`` matching operations raise a rate-limit or timeout error, then work.

        With ``then_do_it`` a timeout happens after the operation was carried out (the
        connection dropped before the answer arrived), as it can with a real service.
        """
        self._temporary.append({"left": times, "kind": kind, "op": op, "after": then_do_it})

    def _new(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids):04d}"

    def execute(self, operation: dict[str, Any]) -> dict[str, Any]:
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise ConnectorError("the connection to Notion was lost")
        flaky = next((f for f in self._temporary if f["left"] > 0 and f["op"] in (None, operation.get("op"))), None)
        handler = getattr(self, "_op_" + str(operation.get("op")), None)
        if handler is None:
            raise ConnectorError(f"unknown operation {operation.get('op')}")
        if flaky is not None:
            flaky["left"] -= 1
            error = RateLimited("Notion is rate limiting this connection") if flaky["kind"] == "rate_limit"                 else TimedOut("Notion did not answer in time")
            if flaky["after"]:
                self.calls.append(copy.deepcopy(operation))
                handler(operation)
            raise error
        self.calls.append(copy.deepcopy(operation))
        return copy.deepcopy(handler(operation))

    # ---- pages
    def _op_describe_database(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        return {"properties": {n: {"type": p["type"]} for n, p in db["properties"].items()},
                "views": [v["name"] for v in db["views"]]}

    def _op_find_vault(self, op: dict[str, Any]) -> dict[str, Any]:
        if self.search_blind and "page_id" not in op:
            return {"found": False}
        for page_id, page in self.pages.items():
            if op.get("page_id") not in (None, page_id):
                continue
            if page["title"] == op["title"] and page["parent_id"] is None and not page["archived"]:
                dbs = {d["title"]: db_id for db_id, d in self.databases.items() if d["parent_id"] == page_id}
                return {"found": True, "page_id": page_id, "body": page["body"], "databases": dbs}
        return {"found": False}

    def _op_create_page(self, op: dict[str, Any]) -> dict[str, Any]:
        page_id = self._new("page")
        self.pages[page_id] = {"title": op["title"], "body": op.get("body", ""),
                               "parent_id": op.get("parent_id"), "archived": False}
        return {"page_id": page_id}

    def _op_read_page(self, op: dict[str, Any]) -> dict[str, Any]:
        page = self._page(op["page_id"])
        return {"title": page["title"], "body": page["body"]}

    def _op_archive_page(self, op: dict[str, Any]) -> dict[str, Any]:
        self._page(op["page_id"])["archived"] = True
        return {}

    def _page(self, page_id: str) -> dict[str, Any]:
        if page_id not in self.pages:
            raise ConnectorError(f"no such page {page_id}")
        return self.pages[page_id]

    # ---- databases
    def _db(self, database_id: str) -> dict[str, Any]:
        if database_id not in self.databases:
            raise ConnectorError(f"no such database {database_id}")
        return self.databases[database_id]

    def _op_create_database(self, op: dict[str, Any]) -> dict[str, Any]:
        self._page(op["parent_id"])
        props = {op["title_column"]: {"type": "title"}}
        for name, spec in op["properties"].items():
            if spec["type"] not in ("text", "number", "select", "checkbox", "date"):
                raise ConnectorError(f"column type {spec['type']} is not allowed at creation")
            props[name] = copy.deepcopy(spec)
        db_id = self._new("db")
        self.databases[db_id] = {"title": op["title"], "parent_id": op["parent_id"],
                                 "title_column": op["title_column"], "properties": props, "views": []}
        return {"database_id": db_id}

    def _op_add_relation(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        self._db(op["target_database_id"])
        db["properties"][op["column"]] = {"type": "relation", "target": op["target_database_id"]}
        return {}

    def _op_create_view(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        used = [c["column"] for c in op["filter"]] + [s["column"] for s in op["sort"]] + list(op["columns"])
        for column in used:
            if column not in db["properties"]:
                raise ConnectorError(f"view '{op['name']}' uses unknown column {column}")
        if not op.get("plain_description"):
            raise ConnectorError("every view needs a plain description")
        view_id = self._new("view")
        db["views"].append({"view_id": view_id, "name": op["name"], "filter": op["filter"],
                            "sort": op["sort"], "columns": op["columns"]})
        return {"view_id": view_id}

    # ---- rows
    def _check_cells(self, db: dict[str, Any], cells: dict[str, Any]) -> None:
        for name, value in cells.items():
            spec = db["properties"].get(name)
            if spec is None:
                raise ConnectorError(f"unknown column {name}")
            if value is None:
                continue
            kind = spec["type"]
            if kind in ("text", "title"):
                if not isinstance(value, str):
                    raise ConnectorError(f"column {name} takes text")
                if len(value) > TEXT_LIMIT:
                    raise ConnectorError(f"column {name} is too long")
            elif kind == "number":
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ConnectorError(f"column {name} takes a number")
            elif kind == "checkbox":
                if not isinstance(value, bool):
                    raise ConnectorError(f"column {name} takes a checkbox value")
            elif kind == "select":
                if value not in spec["options"]:
                    raise ConnectorError(f"column {name} has no option '{value}'")
            elif kind == "date":
                if not isinstance(value, str) or len(value) != 10:
                    raise ConnectorError(f"column {name} takes a date like YYYY-MM-DD")
            elif kind == "relation":
                if not isinstance(value, list) or any(
                        r not in self.rows or self.rows[r]["database_id"] != spec["target"] for r in value):
                    raise ConnectorError(f"column {name} points at a row that does not exist")

    def _op_create_row(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        self._check_cells(db, op["properties"])
        row_id = self._new("row")
        self.rows[row_id] = {"database_id": op["database_id"], "properties": {}}
        for name in db["properties"]:
            self.rows[row_id]["properties"][name] = None
        self.rows[row_id]["properties"].update(copy.deepcopy(op["properties"]))
        return {"row_id": row_id}

    def _op_update_row(self, op: dict[str, Any]) -> dict[str, Any]:
        row = self.rows.get(op["row_id"])
        if row is None:
            raise ConnectorError(f"no such row {op['row_id']}")
        self._check_cells(self.databases[row["database_id"]], op["properties"])
        row["properties"].update(copy.deepcopy(op["properties"]))
        return {}

    def _shaped(self, db: dict[str, Any], properties: dict[str, Any]) -> dict[str, Any]:
        """Stored plain values -> the shapes Notion returns."""
        out: dict[str, Any] = {}
        for name, value in properties.items():
            kind = db["properties"][name]["type"]
            if kind in ("text", "title"):
                out[name] = [{"type": "text", "text": {"content": value}, "plain_text": value}] if value else []
            elif kind == "select":
                out[name] = {"name": value} if value is not None else None
            elif kind == "date":
                out[name] = {"start": value} if value is not None else None
            elif kind == "relation":
                out[name] = [{"id": r} for r in (value or [])]
            else:
                out[name] = value
        return out

    def _op_query_rows(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        flt = op.get("filter")
        if flt is not None and flt["column"] not in db["properties"]:
            raise ConnectorError(f"unknown column {flt['column']}")
        matching = []
        for row_id, row in self.rows.items():
            if row["database_id"] != op["database_id"]:
                continue
            if flt is None or row["properties"].get(flt["column"]) == flt["equals"]:
                matching.append((row_id, row))
        start = int(op.get("cursor") or 0)
        chunk = matching[start:start + self.page_size]
        more = start + self.page_size < len(matching)
        return {"rows": [{"row_id": r, "properties": self._shaped(db, row["properties"])} for r, row in chunk],
                "next_cursor": str(start + self.page_size) if more else None}
