"""Notion vault backend that talks to Notion only through an injected connector.

The skill has no Notion key. The assistant it runs inside reads and writes
Notion with its own connector tools. This module therefore never calls a
network: it turns storage calls into small, connector-neutral operations and
hands each one to ``connector.execute(operation)``, which returns a plain
dict. The operations, their results and how an assistant carries them out with
the tools it has are described in ``docs/STORAGE.md`` and the setup notes.

Operations (all dicts with an ``op`` key):

``find_vault``         {title, page_id?} -> {found, page_id, body, databases: {title: database_id}}
                       (with ``page_id`` the page is looked up directly, not searched by title)
``describe_database``  {database_id} -> {properties: {column: {type}}, views: [name]}
``create_page``        {title, body, parent_id?} -> {page_id}
``read_page``          {page_id} -> {title, body}
``archive_page``       {page_id} -> {}
``create_database``    {parent_id, title, title_column, properties} -> {database_id}
``add_relation``       {database_id, column, target_database_id} -> {}
``create_view``        {database_id, name, filter, sort, columns} -> {view_id}
``query_rows``         {database_id, filter?, cursor?} -> {rows: [{row_id, properties}], next_cursor}
                       (a page of at most 100 rows; ask again with ``next_cursor`` until it is empty)
``create_row``         {database_id, properties} -> {row_id}
``update_row``         {row_id, properties} -> {}

When writing, ``properties`` map a column name to a plain value: text as str,
number as int/float, checkbox as bool, select as the option text, relation as a
list of row ids, empty as None. When reading, a connector may return what
Notion itself returns (rich-text arrays, select objects, date objects,
relation lists); ``normalise_property`` turns each back into the plain value.
``filter`` for ``query_rows`` is ``{column, equals}``.

Temporary failures (rate limit, timeout) are retried with a bounded backoff.
Every write needs the taxpayer's completed consent (see ``StoragePolicy``).
"""

from __future__ import annotations

import copy
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Protocol

from .atomic import write_atomic
from .base import VaultStorage, content_hash
from .consent import ConsentRequired, StorageError, StoragePolicy, sensitive_kinds_in
from .schema import COLLECTIONS

MAPPING_PATH = Path(__file__).resolve().parents[2] / "schemas" / "notion-vault.json"
TEXT_LIMIT = 2000  # Notion rich text limit per cell


class ConnectorError(StorageError):
    """The assistant's Notion connector could not do an operation."""


class TemporaryConnectorError(ConnectorError):
    """Notion is busy or slow right now; the same operation may work a moment later."""


class RateLimited(TemporaryConnectorError):
    """Notion asked us to slow down."""


class TimedOut(TemporaryConnectorError):
    """Notion did not answer in time (the operation may or may not have been done)."""


class SensitiveValueError(StorageError):
    """A value that looks like an AHV number or IBAN was about to go to Notion against the taxpayer's choice."""


WRITE_OPS = ("create_page", "create_database", "add_relation", "create_view", "create_row", "update_row")
GIVE_UP_MESSAGE = ("Notion did not answer after several tries; it may be busy. Nothing is lost: your answers are "
                   "saved on this computer and are sent to Notion the next time it works.")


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


def humanise(key: str) -> str:
    return key.replace("_", " ").capitalize()


def readable(value: Any) -> str:
    """A person-readable text for a stored value: Yes/No, comma lists, 'Name: value' pairs."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ", ".join(readable(v) for v in value)
    if isinstance(value, dict):
        return "; ".join(f"{humanise(k)}: {readable(v)}" for k, v in value.items())
    return str(value)


def _short(text: str) -> str:
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT - 1] + "…"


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
                if col.get("readable_column"):
                    cells[col["readable_column"]] = None
            continue
        value = record[field]
        if kind == "title":
            cells[name] = str(value)
            continue
        if col.get("readable_column"):
            cells[col["readable_column"]] = _short(readable(value)) if value is not None else None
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
    for checkboxes and numbers (``__YES__``, ``"7"``)."""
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
        if field in nulls and value in (None, ""):
            record[field] = None          # (a value typed into the cell in Notion wins over the "empty" note)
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
    for col in spec["fields"].values():
        if col.get("readable_column"):
            props[col["readable_column"]] = {"type": "text"}
    for name, extra in spec.get("derived", {}).items():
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
    """The saved views that exist once per tax year (for example "Confirm for <year>")."""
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


# ---- reading what Notion returns --------------------------------------------
def _plain_text(value: Any) -> str | None:
    """Rich-text array (or plain str) -> text; empty -> None."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        text = "".join(part.get("plain_text", part.get("text", {}).get("content", "")) if isinstance(part, dict) else str(part)
                       for part in value)
        return text or None
    return str(value)


def normalise_property(kind: str, value: Any) -> Any:
    """One value as a connector returned it -> the plain value the backend works with."""
    if kind in ("text", "title"):
        return _plain_text(value)
    if kind == "select":
        return value.get("name") if isinstance(value, dict) else value
    if kind == "date":
        return value.get("start") if isinstance(value, dict) else value
    if kind == "relation":
        if value is None:
            return None
        return [item["id"] if isinstance(item, dict) else item for item in value]
    return value


def column_types(collection: str) -> dict[str, str]:
    """Every column of a database with its Notion type (relations included)."""
    spec = load_mapping()["databases"][collection]
    types = {spec["title_column"]: "title"}
    for name, prop in database_properties(collection).items():
        types[name] = prop["type"]
    for rel in spec["relations"]:
        types[rel["column"]] = "relation"
    return types


def verify_connection(connector: Connector, token: str = "check-1") -> bool:
    """Write a test page, read it back, then remove it. Raises if anything differs.

    The test page is removed whether or not the check worked.
    """
    test = load_mapping()["connection_test"]["title"]
    probe = connector.execute({"op": "create_page", "title": test, "body": f"test {token}"})
    try:
        back = connector.execute({"op": "read_page", "page_id": probe["page_id"]})
    finally:
        try:
            connector.execute({"op": "archive_page", "page_id": probe["page_id"]})
        except Exception:  # a leftover test page is harmless; the check itself is what matters
            pass
    if not (back.get("body") == f"test {token}" and back.get("title") == test):
        raise ConnectorError("the test page could not be read back as written")
    return True


class LocalMirror:
    """The last version of each master data record as the skill wrote it, kept on this computer.

    It lets the skill tell a row that was edited directly in Notion from the
    original, and put the original back when its fingerprint still matches.
    """

    def __init__(self, folder: str | Path) -> None:
        self.path = Path(folder) / "master-mirror.json"

    def _all(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def put(self, record: dict[str, Any]) -> None:
        data = self._all()
        data[record["id"]] = record
        write_atomic(self.path, json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False))

    def get(self, record_id: str) -> dict[str, Any] | None:
        return self._all().get(record_id)


# ---- the backend ------------------------------------------------------------
class NotionBackend(VaultStorage):
    """``VaultStorage`` on top of a connector (see the module docstring).

    ``policy``       consent and local-only store; without a completed consent nothing is written.
    ``config_path``  small local file that remembers the vault page and table ids, so the
                     vault is never searched for by title again after it was created.
    ``mirror``       a ``LocalMirror`` (or folder) used to restore a row edited directly in Notion.
    ``sleep``        injected so tests need not wait; ``retries`` bounds the backoff.
    """

    def __init__(self, connector: Connector, policy: StoragePolicy | None = None, *,
                 config_path: str | Path | None = None, mirror: "LocalMirror | str | Path | None" = None,
                 sleep: Callable[[float], None] = time.sleep, retries: int = 4) -> None:
        self.connector = connector
        self.policy = policy
        self._mapping = load_mapping()
        self._found: dict[str, Any] | None = None
        self._config = Path(config_path) if config_path else None
        self.mirror = mirror if isinstance(mirror, LocalMirror) or mirror is None else LocalMirror(mirror)
        self._sleep = sleep
        self._retries = retries

    # -- calls to the connector
    def _guard(self, operation: dict[str, Any]) -> None:
        if operation.get("op") not in WRITE_OPS:
            return
        if self.policy is None or not self.policy.consent.complete():
            raise ConsentRequired("nothing can be sent to Notion before the consent screen is completed")
        if operation["op"] in ("create_row", "update_row"):
            self._scan(operation.get("properties", {}))

    def _scan(self, value: Any) -> None:
        """Refuse text that looks like an AHV number or IBAN unless the taxpayer chose to store that kind."""
        if isinstance(value, str):
            for kind in sensitive_kinds_in(value):
                if self.policy is None or self.policy.consent.choices.get(kind) != "store":
                    label = "AHV number" if kind == "ahv" else "IBAN"
                    raise SensitiveValueError(
                        f"A {label} appears in text that would go to Notion, but you chose not to store it there. "
                        "It was not sent.")
        elif isinstance(value, dict):
            for item in value.values():
                self._scan(item)
        elif isinstance(value, list):
            for item in value:
                self._scan(item)

    def _check_outgoing(self, collection: str, record: dict[str, Any]) -> None:
        if self.policy is None or not self.policy.consent.complete():
            raise ConsentRequired("nothing can be sent to Notion before the consent screen is completed")
        self._scan(record)

    def _call(self, operation: dict[str, Any],
              already_done: Callable[[], dict[str, Any] | None] | None = None) -> dict[str, Any]:
        """Run one operation; retry temporary failures with a bounded backoff.

        ``already_done`` is asked before a retry after a timeout, because the
        operation may have worked before the connection dropped.
        """
        self._guard(operation)
        if operation.get("op") != "query_rows":
            self._last_row = None            # a write may change the row that was looked up last
        delay = 0.5
        for attempt in range(self._retries + 1):
            try:
                return self.connector.execute(operation)
            except (TemporaryConnectorError, TimeoutError) as exc:
                if attempt >= self._retries:
                    raise ConnectorError(GIVE_UP_MESSAGE) from exc
                self._sleep(delay)
                delay = min(delay * 2, 8.0)
                if already_done is not None and not isinstance(exc, RateLimited):
                    done = already_done()
                    if done is not None:
                        return done
            except ConnectorError:
                raise
            except Exception as exc:  # connector failures come in many shapes
                raise ConnectorError(f"Notion operation {operation.get('op')} failed: {exc}") from exc
        raise ConnectorError(GIVE_UP_MESSAGE)  # pragma: no cover

    # -- where the vault is
    def _load_config(self) -> dict[str, Any] | None:
        if self._config is None or not self._config.exists():
            return None
        try:
            return json.loads(self._config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _remember(self, page_id: str, body: str, databases: dict[str, str]) -> None:
        self._found = {"found": True, "page_id": page_id, "body": body, "databases": dict(databases)}
        if self._config is not None:
            write_atomic(self._config, json.dumps(
                {"page_id": page_id, "body": body, "databases": databases}, indent=2, sort_keys=True) + "\n")

    def _vault(self) -> dict[str, Any] | None:
        if self._found is not None:
            return self._found
        title = self._mapping["parent_page"]["title"]
        config = self._load_config()
        if config and config.get("page_id"):
            out = self._call({"op": "find_vault", "title": title, "page_id": config["page_id"]})
            databases = {**config.get("databases", {}), **(out.get("databases") or {})}
            self._found = {"found": True, "page_id": config["page_id"],
                           "body": out.get("body") or config.get("body", ""), "databases": databases}
            return self._found
        out = self._call({"op": "find_vault", "title": title})
        if not out.get("found"):
            return None
        self._remember(out["page_id"], out.get("body") or "", out.get("databases") or {})
        return self._found

    def resume_from_config(self) -> bool:
        """Use the ids kept in the local folder without asking Notion (the vault was set up and checked earlier).
        False when the folder holds no complete set of ids; then the vault is created or checked in the usual way."""
        config = self._load_config()
        titles = {self._mapping["databases"][c]["title"] for c in COLLECTIONS}
        if config and config.get("page_id") and titles <= set(config.get("databases") or {}):
            self._found = {"found": True, "page_id": config["page_id"], "body": config.get("body", ""),
                           "databases": dict(config["databases"])}
            return True
        return False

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

    # -- rows
    def _rows(self, collection: str, column: str | None = None, equals: Any = None) -> list[dict[str, Any]]:
        """Every matching row, following the connector's paging cursor to the end."""
        op: dict[str, Any] = {"op": "query_rows", "database_id": self._db(collection)}
        if column is not None:
            op["filter"] = {"column": column, "equals": equals}
        types = column_types(collection)
        rows: list[dict[str, Any]] = []
        cursor, seen = None, set()
        while True:
            page = self._call({**op, **({"cursor": cursor} if cursor else {})})
            for raw in page["rows"]:
                props = {name: normalise_property(types.get(name, "text"), value)
                         for name, value in raw["properties"].items()}
                rows.append({"row_id": raw["row_id"], "properties": props})
            cursor = page.get("next_cursor")
            if not cursor:
                return rows
            if cursor in seen:
                raise ConnectorError("Notion returned the same page of rows twice")
            seen.add(cursor)

    def _row(self, collection: str, record_id: str) -> dict[str, Any] | None:
        """The row of one record. Saving a record looks the same row up twice in a row (once to compare, once to
        write); the second lookup is answered from the first, as long as nothing was written in between."""
        last = getattr(self, "_last_row", None)
        if last is not None and last[0] == (collection, record_id):
            return copy.deepcopy(last[1])
        rows = self._rows(collection, self._mapping["databases"][collection]["fields"]["id"]["column"], record_id)
        row = rows[0] if rows else None
        self._last_row = ((collection, record_id), copy.deepcopy(row))
        return row

    def _pushdown(self, collection: str, filters: dict[str, Any]) -> tuple[str, Any, str] | None:
        """One filter the connector can apply itself: (column, value, field)."""
        fields = self._mapping["databases"][collection]["fields"]
        for field, value in filters.items():
            col = fields.get(field)
            if col is None or col.get("json") or value is None or col["type"] == "title":
                continue
            if col["type"] == "select":
                return col["column"], col["options"].get(value, str(value)), field
            if col["type"] in ("number", "checkbox"):
                return col["column"], value, field
            return col["column"], str(value), field
        return None

    # -- primitives
    def _init(self, name: str) -> None:
        """Create what is missing, in order; running it again after an interruption finishes the job."""
        mapping = self._mapping
        page = mapping["parent_page"]
        vault = self._vault()
        if vault is None:
            body = f"{page['name_line_prefix']}{name}\n{page['intro']}"
            out = self._call({"op": "create_page", "title": page["title"], "body": body})
            self._remember(out["page_id"], body, {})
            vault = self._found
        databases = dict(vault["databases"])
        for collection in COLLECTIONS:
            spec = mapping["databases"][collection]
            if spec["title"] in databases:
                continue
            out = self._call({"op": "create_database", "parent_id": vault["page_id"], "title": spec["title"],
                              "title_column": spec["title_column"], "properties": database_properties(collection)})
            databases[spec["title"]] = out["database_id"]
            self._remember(vault["page_id"], vault["body"], databases)
        ids = {c: databases[mapping["databases"][c]["title"]] for c in COLLECTIONS}
        described = {c: self._call({"op": "describe_database", "database_id": ids[c]}) for c in COLLECTIONS}
        for collection in COLLECTIONS:
            for rel in mapping["databases"][collection]["relations"]:
                if rel["column"] not in described[collection]["properties"]:
                    self._call({"op": "add_relation", "database_id": ids[collection], "column": rel["column"],
                                "target_database_id": ids[rel["target"]]})
        for collection in COLLECTIONS:
            for view in mapping["databases"][collection]["views"]:
                if not view.get("per_year") and view["name"] not in described[collection]["views"]:
                    self._call(view_operation(ids[collection], collection, view))
        self._remember(vault["page_id"], vault["body"], databases)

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
        spec = self._mapping["databases"][collection]
        if collection == "master_data":
            cells["Content hash"] = content_hash(record)
            if self.mirror is not None:
                self.mirror.put(record)
        existing = self._row(collection, record["id"])
        cells.update(self._relation_cells(collection, record))
        if existing is not None:
            self._call({"op": "update_row", "row_id": existing["row_id"], "properties": cells})
            return
        for name, extra in spec.get("derived", {}).items():
            if name == "Current version":
                cells[name] = True
            elif extra["type"] == "date":
                cells[name] = f"{record[extra['from']]}-01-01" if record.get(extra["from"]) is not None else None

        def created_already() -> dict[str, Any] | None:
            row = self._row(collection, record["id"])
            return {"row_id": row["row_id"]} if row else None
        self._call({"op": "create_row", "database_id": self._db(collection), "properties": cells},
                   already_done=created_already)
        if collection == "master_data" and record.get("supersedes"):
            earlier = self._row("master_data", record["supersedes"])
            if earlier is not None:
                self._call({"op": "update_row", "row_id": earlier["row_id"],
                            "properties": {"Current version": False}})

    def _fetch(self, collection: str, record_id: str) -> dict[str, Any] | None:
        row = self._row(collection, record_id)
        return None if row is None else cells_to_record(collection, row["properties"])

    def _master_rows(self) -> list[dict[str, Any]]:
        """Master data rows. If two rows of one item claim to be the current version
        (an interrupted two-step write), the newest wins and the other is repaired."""
        rows = self._rows("master_data")
        by_item: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            if row["properties"].get("Current version"):
                by_item.setdefault(row["properties"].get("Item ID"), []).append(row)
        for claimants in by_item.values():
            if len(claimants) > 1:
                claimants.sort(key=lambda r: (r["properties"].get("Version") or 0))
                for stale in claimants[:-1]:
                    self._call({"op": "update_row", "row_id": stale["row_id"],
                                "properties": {"Current version": False}})
                    stale["properties"]["Current version"] = False
        return rows

    def _list(self, collection: str) -> list[dict[str, Any]]:
        rows = self._master_rows() if collection == "master_data" else self._rows(collection)
        return [cells_to_record(collection, row["properties"]) for row in rows]

    def _list_filtered(self, collection: str, filters: dict[str, Any]) -> list[dict[str, Any]]:
        push = self._pushdown(collection, filters)
        if push is None or collection == "master_data":
            return super()._list_filtered(collection, filters)
        column, value, field = push
        rows = [cells_to_record(collection, r["properties"]) for r in self._rows(collection, column, value)]
        rest = {k: v for k, v in filters.items() if k != field}
        return [r for r in rows if all(r.get(k) == v for k, v in rest.items())]

    # -- rows edited directly in Notion
    def direct_edits(self) -> list[dict[str, Any]]:
        """Master data rows whose content no longer matches the fingerprint the skill wrote."""
        edits = []
        for row in self._master_rows():
            stored = row["properties"].get("Content hash")
            if not stored:
                continue
            record = cells_to_record("master_data", row["properties"])
            if content_hash(record) != stored:
                edits.append({"record_id": record["id"], "item_id": record["item_id"], "record": record,
                              "stored_hash": stored})
        return edits

    def verified_original(self, edit: dict[str, Any]) -> dict[str, Any] | None:
        """The record as the skill wrote it, if this computer holds a copy whose fingerprint matches."""
        if self.mirror is None:
            return None
        original = self.mirror.get(edit["record_id"])
        if original is not None and content_hash(original) == edit["stored_hash"]:
            return original
        return None

    # -- year views
    def add_year_views(self, year: int) -> None:
        """Create the saved views that exist once per tax year, for example "Confirm for <year>" (once)."""
        self._require()
        for operation in year_view_operations(self.database_ids(), year):
            have = self._call({"op": "describe_database", "database_id": operation["database_id"]})["views"]
            if operation["name"] not in have:
                self._call(operation)
