"""A fake Notion connector for tests.

It understands the operations listed in ``notion_backend`` and keeps pages,
databases and rows in memory. It is deliberately strict, like the real thing:
a column that does not exist, a value of the wrong type, a select option that
is not defined, a relation to a row that does not exist and a cell longer than
2000 characters are all errors, so a wrong mapping fails in tests.
"""

from __future__ import annotations

import copy
import itertools
from typing import Any

from .notion_backend import TEXT_LIMIT, ConnectorError


class FakeNotion:
    def __init__(self, fail_after: int | None = None) -> None:
        self.pages: dict[str, dict[str, Any]] = {}
        self.databases: dict[str, dict[str, Any]] = {}
        self.rows: dict[str, dict[str, Any]] = {}
        self.calls: list[dict[str, Any]] = []
        self.fail_after = fail_after  # raise once this many operations have run
        self._ids = itertools.count(1)

    def _new(self, prefix: str) -> str:
        return f"{prefix}-{next(self._ids):04d}"

    def execute(self, operation: dict[str, Any]) -> dict[str, Any]:
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise ConnectorError("the connection to Notion was lost")
        self.calls.append(copy.deepcopy(operation))
        handler = getattr(self, "_op_" + str(operation.get("op")), None)
        if handler is None:
            raise ConnectorError(f"unknown operation {operation.get('op')}")
        return copy.deepcopy(handler(operation))

    # ---- pages
    def _op_find_vault(self, op: dict[str, Any]) -> dict[str, Any]:
        for page_id, page in self.pages.items():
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
                    raise ConnectorError(f"column {name} takes a date like 2025-01-01")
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

    def _op_query_rows(self, op: dict[str, Any]) -> dict[str, Any]:
        db = self._db(op["database_id"])
        flt = op.get("filter")
        if flt is not None and flt["column"] not in db["properties"]:
            raise ConnectorError(f"unknown column {flt['column']}")
        out = []
        for row_id, row in self.rows.items():
            if row["database_id"] != op["database_id"]:
                continue
            if flt is None or row["properties"].get(flt["column"]) == flt["equals"]:
                out.append({"row_id": row_id, "properties": row["properties"]})
        return {"rows": out}
