"""Notion vault backend that talks to Notion only through an injected connector.

The skill has no Notion key. The assistant it runs inside reads and writes
Notion with its own connector tools. This module therefore never calls a
network: it turns storage calls into small, connector-neutral operations and
hands each one to ``connector.execute(operation)``, which returns a plain
dict. The operations, their results and how an assistant carries them out with
the tools it has are described in ``docs/STORAGE.md`` and the setup notes.

Operations (all dicts with an ``op`` key):

``find_vault``         {title} -> {found, page_id, body, databases: {title: database_id}}
``create_page``        {title, body, parent_id?} -> {page_id}
``read_page``          {page_id} -> {title, body}
``archive_page``       {page_id} -> {}
``create_database``    {parent_id, title, title_column, properties} -> {database_id}
``add_relation``       {database_id, column, target_database_id} -> {}
``create_view``        {database_id, name, filter, sort, columns} -> {view_id}
``query_rows``         {database_id, filter?} -> {rows: [{row_id, properties}]}
``create_row``         {database_id, properties} -> {row_id}
``update_row``         {row_id, properties} -> {}

``properties`` map a column name to a plain value: text as str, number as
int/float, checkbox as bool, select as the option text, relation as a list of
row ids, empty as None. ``filter`` for ``query_rows`` is ``{column, equals}``.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from .base import StorageError, VaultStorage
from .schema import COLLECTIONS

MAPPING_PATH = Path(__file__).resolve().parents[2] / "schemas" / "notion-vault.json"
TEXT_LIMIT = 2000  # Notion rich text limit per cell


class ConnectorError(StorageError):
    """The assistant's Notion connector could not do an operation."""


class Connector(Protocol):
    def execute(self, operation: dict[str, Any]) -> dict[str, Any]: ...


@lru_cache(maxsize=1)
def load_mapping() -> dict[str, Any]:
    return json.loads(MAPPING_PATH.read_text(encoding="utf-8"))


# ---- value conversion ---------------------------------------------------
def _dump_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(", ", ": "))


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "__yes__", "checked", "1")
    return bool(value)


def _to_number(value: Any, kind: str) -> int | float | None:
    if value is None or value == "":
        return None
    number = float(value) if isinstance(value, str) else value
    return int(number) if kind == "int" else number


def _title(spec: dict[str, Any], record: dict[str, Any]) -> str:
    class _Blank(dict):
        def __missing__(self, key: str) -> str:
            return ""
    values = _Blank({k: ("" if v is None else v) for k, v in record.items()})
    return " ".join(spec["title_template"].format_map(values).split()) or record["id"]


def record_to_cells(collection: str, record: dict[str, Any]) -> dict[str, Any]:
    """One vault record -> Notion column values (derived columns not included)."""
    mapping = load_mapping()
    spec = mapping["databases"][collection]
    cells: dict[str, Any] = {spec["title_column"]: _title(spec, record)}
    absent: list[str] = []
    nulls: list[str] = []
    for field, col in spec["fields"].items():
        name, kind = col["column"], col["type"]
        if field not in record:
            absent.append(field)
            if kind != "title":
                cells[name] = None
            continue
        value = record[field]
        if kind == "title":
            cells[name] = str(value)
            continue
        if col.get("json"):
            cells[name] = _dump_json(value)
        elif value is None:
            nulls.append(field)
            cells[name] = None
        elif kind == "select":
            cells[name] = col["options"].get(value, str(value))
        elif kind == "checkbox":
            cells[name] = bool(value)
        elif kind == "number":
            cells[name] = value
        else:
            cells[name] = str(value)
        if isinstance(cells[name], str) and len(cells[name]) > TEXT_LIMIT:
            raise StorageError(f"{name} is too long for one Notion cell ({len(cells[name])} characters)")
    blank = {}
    if absent:
        blank["absent"] = sorted(absent)
    if nulls:
        blank["null"] = sorted(nulls)
    cells[mapping["blank_fields_column"]] = _dump_json(blank) if blank else None
    return cells


def cells_to_record(collection: str, cells: dict[str, Any]) -> dict[str, Any]:
    """Notion column values -> one vault record. Tolerates what hosts return
    for checkboxes and numbers (``__YES__``, ``"2025"``)."""
    mapping = load_mapping()
    spec = mapping["databases"][collection]
    raw_blank = cells.get(mapping["blank_fields_column"])
    blank = json.loads(raw_blank) if raw_blank else {}
    absent, nulls = set(blank.get("absent", [])), set(blank.get("null", []))
    record: dict[str, Any] = {}
    for field, col in spec["fields"].items():
        if field in absent:
            continue
        name, kind = col["column"], col["type"]
        value = cells.get(name)
        if field in nulls:
            record[field] = None
        elif col.get("json"):
            record[field] = json.loads(value) if value not in (None, "") else None
        elif kind == "select":
            reverse = {display: raw for raw, display in col["options"].items()}
            record[field] = None if value in (None, "") else reverse.get(value, value)
        elif kind == "checkbox":
            record[field] = _to_bool(value)
        elif kind == "number":
            record[field] = _to_number(value, col.get("number_kind", "int"))
        else:
            record[field] = "" if value is None else str(value)
    return record


# ---- setup plan -----------------------------------------------------------
def _property_spec(col: dict[str, Any]) -> dict[str, Any]:
    spec: dict[str, Any] = {"type": col["type"]}
    if col["type"] == "select":
        spec["options"] = list(col["options"].values())
    return spec


def database_properties(collection: str) -> dict[str, dict[str, Any]]:
    """Every non-relation column of a database, including derived and confirmation columns."""
    mapping = load_mapping()
    spec = mapping["databases"][collection]
    props = {col["column"]: _property_spec(col) for col in spec["fields"].values() if col["type"] != "title"}
    for name, extra in {**spec.get("derived", {}), **spec.get("confirmation_columns", {})}.items():
        props[name] = {"type": extra["type"]}
    props[mapping["blank_fields_column"]] = {"type": "text"}
    return props


def view_operation(database_ref: Any, collection: str, view: dict[str, Any], year: int | None = None) -> dict[str, Any]:
    """The ``create_view`` operation for one saved view (``{year}`` filled in)."""
    def fill(text: Any) -> Any:
        if isinstance(text, str) and "{year}" in text:
            if year is None:
                raise StorageError("this view needs a year")
            return year if text == "{year}" else text.replace("{year}", str(year))
        return text
    return {"op": "create_view", "database_id": database_ref, "name": fill(view["name"]),
            "plain_description": fill(view["plain_description"]),
            "filter": [{**c, **({"value": fill(c["value"])} if "value" in c else {})} for c in view["filter"]],
            "sort": view["sort"], "columns": view["columns"]}


def year_view_operations(database_ids: dict[str, Any], year: int) -> list[dict[str, Any]]:
    """The saved views that exist once per tax year (for example "Confirm for 2026")."""
    ops = []
    for collection in COLLECTIONS:
        for view in load_mapping()["databases"][collection]["views"]:
            if view.get("per_year"):
                ops.append(view_operation(database_ids[collection], collection, view, year))
    return ops


def setup_plan(vault_name: str, year: int | None = None) -> list[dict[str, Any]]:
    """The whole vault as one ordered list of operations.

    An operation may carry ``ref`` (name its result) and use ``"$ref.key"``
    strings in later operations. ``run_plan`` resolves these; an assistant that
    cannot run Python does the same by hand.
    """
    mapping = load_mapping()
    page = mapping["parent_page"]
    plan: list[dict[str, Any]] = [{
        "op": "create_page", "ref": "vault", "title": page["title"],
        "body": f"{page['name_line_prefix']}{vault_name}\n{page['intro']}"}]
    for collection in COLLECTIONS:
        spec = mapping["databases"][collection]
        plan.append({"op": "create_database", "ref": f"db_{collection}", "parent_id": "$vault.page_id",
                     "title": spec["title"], "title_column": spec["title_column"],
                     "properties": database_properties(collection)})
    for collection in COLLECTIONS:
        for rel in mapping["databases"][collection]["relations"]:
            plan.append({"op": "add_relation", "database_id": f"$db_{collection}.database_id",
                         "column": rel["column"], "target_database_id": f"$db_{rel['target']}.database_id"})
    for collection in COLLECTIONS:
        for view in mapping["databases"][collection]["views"]:
            if not view.get("per_year"):
                plan.append(view_operation(f"$db_{collection}.database_id", collection, view))
    if year is not None:
        for collection in COLLECTIONS:
            for view in mapping["databases"][collection]["views"]:
                if view.get("per_year"):
                    plan.append(view_operation(f"$db_{collection}.database_id", collection, view, year))
    return plan


def _resolve(value: Any, results: dict[str, dict[str, Any]]) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        ref, _, key = value[1:].partition(".")
        try:
            return results[ref][key]
        except KeyError as exc:
            raise ConnectorError(f"plan refers to {value}, which was not produced") from exc
    if isinstance(value, dict):
        return {k: _resolve(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, results) for v in value]
    return value


def run_plan(connector: Connector, plan: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Run a plan in order; returns the named results."""
    results: dict[str, dict[str, Any]] = {}
    for step in plan:
        operation = {k: v for k, v in step.items() if k != "ref"}
        out = connector.execute(_resolve(operation, results))
        if "ref" in step:
            results[step["ref"]] = out
    return results


def connection_test_plan(token: str) -> list[dict[str, Any]]:
    title = load_mapping()["connection_test"]["title"]
    return [{"op": "create_page", "ref": "probe", "title": title, "body": f"test {token}"},
            {"op": "read_page", "ref": "back", "page_id": "$probe.page_id"}]


def verify_connection(connector: Connector, token: str = "check-1") -> bool:
    """Write a test page, read it back, then archive it. Raises if anything differs."""
    results = run_plan(connector, connection_test_plan(token))
    back = results["back"]
    ok = back.get("body") == f"test {token}" and back.get("title") == load_mapping()["connection_test"]["title"]
    try:
        connector.execute({"op": "archive_page", "page_id": results["probe"]["page_id"]})
    except ConnectorError:
        pass  # a leftover test page is harmless; the check itself is what matters
    if not ok:
        raise ConnectorError("the test page could not be read back as written")
    return True


# ---- the backend ------------------------------------------------------------
class NotionBackend(VaultStorage):
    """``VaultStorage`` on top of a connector (see the module docstring)."""

    def __init__(self, connector: Connector) -> None:
        self.connector = connector
        self._mapping = load_mapping()
        self._found: dict[str, Any] | None = None

    # -- helpers
    def _call(self, operation: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.connector.execute(operation)
        except ConnectorError:
            raise
        except Exception as exc:  # connector failures come in many shapes
            raise ConnectorError(f"Notion operation {operation.get('op')} failed: {exc}") from exc

    def _vault(self) -> dict[str, Any] | None:
        if self._found is None:
            out = self._call({"op": "find_vault", "title": self._mapping["parent_page"]["title"]})
            if not out.get("found"):
                return None
            self._found = out
        return self._found

    def _db(self, collection: str) -> str:
        vault = self._vault()
        if vault is None:
            raise StorageError("vault not created")
        title = self._mapping["databases"][collection]["title"]
        try:
            return vault["databases"][title]
        except KeyError as exc:
            raise StorageError(f"the Notion table '{title}' is missing from the vault page") from exc

    def database_ids(self) -> dict[str, str]:
        return {c: self._db(c) for c in COLLECTIONS}

    def _rows(self, collection: str, column: str | None = None, equals: Any = None) -> list[dict[str, Any]]:
        op: dict[str, Any] = {"op": "query_rows", "database_id": self._db(collection)}
        if column is not None:
            op["filter"] = {"column": column, "equals": equals}
        return self._call(op)["rows"]

    def _row(self, collection: str, record_id: str) -> dict[str, Any] | None:
        rows = self._rows(collection, self._mapping["databases"][collection]["fields"]["id"]["column"], record_id)
        return rows[0] if rows else None

    # -- primitives
    def _init(self, name: str) -> None:
        if self._vault() is None:
            run_plan(self.connector, setup_plan(name))
            self._found = None  # read it back from Notion on next use

    def _name(self) -> str | None:
        vault = self._vault()
        if vault is None:
            return None
        prefix = self._mapping["parent_page"]["name_line_prefix"]
        for line in (vault.get("body") or "").splitlines():
            if line.startswith(prefix):
                return line[len(prefix):].strip()
        raise StorageError("the vault page has no name line")

    def _relation_cells(self, collection: str, record: dict[str, Any]) -> dict[str, Any]:
        cells: dict[str, Any] = {}
        for rel in self._mapping["databases"][collection]["relations"]:
            value = record.get(rel["from_field"])
            if value is None:
                continue
            target = rel["target"]
            match_col = self._mapping["databases"][target]["fields"][rel["match_field"]]["column"]
            rows = self._rows(target, match_col, value)
            if target == "master_data" and len(rows) > 1:
                rows = [r for r in rows if r["properties"].get("Current version")] or rows[-1:]
            if rows:
                cells[rel["column"]] = [rows[0]["row_id"]]
        return cells

    def _put(self, collection: str, record: dict[str, Any]) -> None:
        cells = record_to_cells(collection, record)
        existing = self._row(collection, record["id"])
        cells.update(self._relation_cells(collection, record))
        if existing is not None:
            self._call({"op": "update_row", "row_id": existing["row_id"], "properties": cells})
            return
        spec = self._mapping["databases"][collection]
        for name, extra in spec.get("derived", {}).items():
            if name == "Current version":
                cells[name] = True
            elif extra["type"] == "date":
                cells[name] = f"{record[extra['from']]}-01-01" if record.get(extra["from"]) is not None else None
        self._call({"op": "create_row", "database_id": self._db(collection), "properties": cells})
        if collection == "master_data" and record.get("supersedes"):
            earlier = self._row("master_data", record["supersedes"])
            if earlier is not None:
                self._call({"op": "update_row", "row_id": earlier["row_id"],
                            "properties": {"Current version": False}})

    def _fetch(self, collection: str, record_id: str) -> dict[str, Any] | None:
        row = self._row(collection, record_id)
        return None if row is None else cells_to_record(collection, row["properties"])

    def _list(self, collection: str) -> list[dict[str, Any]]:
        return [cells_to_record(collection, row["properties"]) for row in self._rows(collection)]

    # -- extras used by the yearly confirmation
    def add_year_views(self, year: int) -> None:
        """Create the saved views that exist once per tax year, for example "Confirm for 2026"."""
        self._require()
        for operation in year_view_operations(self.database_ids(), year):
            self._call(operation)

    def save_confirmation_sheet(self, sheet: dict[str, Any]) -> None:
        """Write the "Confirm for N" columns onto the master data rows."""
        self._require()
        year = sheet["year"]
        for row in sheet["rows"]:
            existing = self._row("master_data", row["record_id"])
            if existing is None:
                raise StorageError(f"unknown master data record {row['record_id']}")
            changed = row.get("changed")
            if isinstance(changed, dict):
                changed = _dump_json(changed)
            self._call({"op": "update_row", "row_id": existing["row_id"], "properties": {
                "Confirm year": year, "Current value": row["current"],
                "Still correct": bool(row.get("still_correct")), "Changed value": changed or None,
                "Ended": bool(row.get("ended"))}})

    def load_confirmation_sheet(self, year: int) -> dict[str, Any] | None:
        """Read the "Confirm for N" columns back; None if no sheet was saved for that year."""
        self._require()
        rows = []
        for raw in self._rows("master_data", "Confirm year", year):
            props = raw["properties"]
            record = cells_to_record("master_data", props)
            changed = props.get("Changed value")
            if isinstance(changed, str):
                changed = changed.strip() or None
                if changed and changed.startswith("{"):
                    try:
                        changed = json.loads(changed)
                    except ValueError:
                        pass
            rows.append({"record_id": record["id"], "item_id": record["item_id"], "kind": record["kind"],
                         "label": record["label"], "current": props.get("Current value") or "",
                         "still_correct": _to_bool(props.get("Still correct")),
                         "changed": changed, "ended": _to_bool(props.get("Ended"))})
        if not rows:
            return None
        return {"year": year, "rows": sorted(rows, key=lambda r: r["record_id"])}
