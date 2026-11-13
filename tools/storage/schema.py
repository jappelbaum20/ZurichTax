"""Load vault.schema.json and check records with a small stdlib validator.

The validator understands only the keywords the vault schema uses (type, enum,
const, required, properties, additionalProperties, items, $ref, minimum,
maximum, minLength). Tests cross-check it against the jsonschema package.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schemas" / "vault.schema.json"

COLLECTIONS = ("master_data", "tax_years", "answers", "documents", "deductions", "results", "confirmations")
_DEF_NAMES = {
    "master_data": "master_data_item", "tax_years": "tax_year", "answers": "answer",
    "documents": "document", "deductions": "deduction_choice", "results": "result",
    "confirmations": "confirmation",
}


class ValidationError(ValueError):
    """A record or export does not match the vault schema."""


_SCHEMA: dict[str, Any] | None = None


def load_schema() -> dict[str, Any]:
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return _SCHEMA


_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
}


def _check(value: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> None:
    if "$ref" in schema:
        node: Any = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node[part]
        _check(value, node, root, path)
        return
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        raise ValidationError(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and not any(value == item and type(value) is type(item) for item in schema["enum"]):
        raise ValidationError(f"{path}: {value!r} is not one of {schema['enum']}")
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_TYPES[t](value) for t in types):
            raise ValidationError(f"{path}: wrong type, expected {types}")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        raise ValidationError(f"{path}: must not be empty")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValidationError(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValidationError(f"{path}: above maximum")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise ValidationError(f"{path}: missing {key}")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                _check(item, props[key], root, f"{path}.{key}")
            elif extra is False:
                raise ValidationError(f"{path}: unknown property {key}")
            elif isinstance(extra, dict):
                _check(item, extra, root, f"{path}.{key}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _check(item, schema["items"], root, f"{path}[{index}]")


def validate_record(collection: str, record: Any) -> None:
    if collection not in _DEF_NAMES:
        raise ValidationError(f"unknown collection: {collection}")
    schema = load_schema()
    _check(record, {"$ref": f"#/$defs/{_DEF_NAMES[collection]}"}, schema, collection)


def validate_export(data: Any) -> None:
    schema = load_schema()
    _check(data, {k: v for k, v in schema.items() if k != "$defs"}, schema, "vault")
