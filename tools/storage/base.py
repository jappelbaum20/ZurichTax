"""One storage interface for the vault.

A backend implements five small primitives (``_init``, ``_name``, ``_put``,
``_fetch``, ``_list``). Everything else (validation, versioning of master
data, identifier choices, export, import) is written once here so every
backend behaves the same. Nothing in this module assumes files, paths or a
local machine.

When a ``StoragePolicy`` is set, the consent the taxpayer gave is enforced
here, for every write: the consent must be complete, identifiers follow the
choice made for them (also when they appear in an answer), and the full value
of a masked or local-only identifier goes to the local-only store under the id
of the version or answer it belongs to.
"""

from __future__ import annotations

import copy
import hashlib
import json
from abc import ABC, abstractmethod
from typing import Any

from .consent import PLACEHOLDER, StorageError, StoragePolicy, looks_masked
from .schema import COLLECTIONS, ValidationError, validate_export, validate_record

FORMAT = "zurich-tax-vault"
VERSION = 1
# Master data fields that may change on an existing version without making a new one.
MUTABLE_FIELDS = ("ended_year", "last_confirmed_year")

__all__ = ["FORMAT", "VERSION", "StorageError", "VaultStorage", "content_hash", "mask_identifier", "migrate"]


def content_hash(record: dict[str, Any]) -> str:
    """Fingerprint of one master data version, ignoring the fields that may change in place."""
    body = {k: v for k, v in record.items() if k not in MUTABLE_FIELDS}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def mask_identifier(value: str) -> str:
    """Hide all letters and digits except the last four; keep separators.

    A value of fewer than eight characters is hidden completely, because four
    visible characters would be too much of it. Masking an already masked value
    gives the same value.
    """
    significant = sum(1 for ch in value if ch.isalnum() or ch == "*")
    keep, out = (4 if significant >= 8 else 0), []
    for ch in reversed(value):
        if ch.isalnum():
            out.append(ch if keep > 0 else "*")
            keep -= 1
        else:
            out.append(ch)
    return "".join(reversed(out))


def _normalise_identifier(record: dict[str, Any]) -> None:
    """Without a policy: apply the choice the record itself carries."""
    choice = record.get("identifier_choice")
    value = record.get("identifier_value")
    if choice == "local_only":
        record["identifier_value"] = None
    elif choice == "masked" and value is not None:
        record["identifier_value"] = mask_identifier(value)
    elif choice is None and value is not None:
        raise ValidationError("identifier_value needs an identifier_choice")


def validate_collection(collection: str) -> None:
    if collection not in COLLECTIONS:
        raise ValidationError(f"unknown collection: {collection}")


class VaultStorage(ABC):
    """Abstract vault: collections of plain JSON-compatible records."""

    policy: StoragePolicy | None = None

    # ---- primitives a backend must provide ------------------------------
    @abstractmethod
    def _init(self, name: str) -> None:
        """Create the empty vault (idempotent; keep existing data)."""

    @abstractmethod
    def _name(self) -> str | None:
        """Vault name, or None if the vault was not created."""

    @abstractmethod
    def _put(self, collection: str, record: dict[str, Any]) -> None:
        """Insert or replace the record with the same ``id``."""

    @abstractmethod
    def _fetch(self, collection: str, record_id: str) -> dict[str, Any] | None:
        """Return one record or None."""

    @abstractmethod
    def _list(self, collection: str) -> list[dict[str, Any]]:
        """Return every record of the collection."""

    def _list_filtered(self, collection: str, filters: dict[str, Any]) -> list[dict[str, Any]]:
        """Records matching the filters. A backend may hand the filter to its service."""
        return [r for r in self._list(collection) if all(r.get(k) == v for k, v in filters.items())]

    def _check_outgoing(self, collection: str, record: dict[str, Any]) -> None:
        """Hook: a backend that sends data off this computer refuses what it must not send."""

    # ---- public interface -----------------------------------------------
    def create_vault(self, name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise StorageError("vault name required")
        self._init(name.strip())

    def _require(self) -> None:
        if self._name() is None:
            raise StorageError("vault not created")

    def set_policy(self, policy: StoragePolicy | None) -> None:
        self.policy = policy

    def upsert(self, collection: str, record: dict[str, Any]) -> dict[str, Any]:
        self._require()
        validate_collection(collection)
        rec = json.loads(json.dumps(record))  # plain JSON copy; rejects non-JSON values
        if self.policy is not None:
            self.policy.require_complete()
        keep: list[tuple[str, str]] = []
        if collection == "master_data":
            keep = self._apply_identifier_policy(rec)
        elif collection == "answers":
            keep = self._apply_answer_policy(rec)
        validate_record(collection, rec)
        if collection == "master_data":
            old = self._fetch(collection, rec["id"])
            if old is not None:
                for key, value in old.items():
                    if key not in MUTABLE_FIELDS and rec.get(key) != value:
                        raise StorageError("master data versions are never overwritten; add a new version")
        self._check_outgoing(collection, rec)
        for key, value in keep:           # the local copy comes first, so a value is never lost
            self.policy.keep(key, value)  # type: ignore[union-attr]
        self._put(collection, rec)
        return copy.deepcopy(rec)

    def rewrite(self, collection: str, record: dict[str, Any]) -> dict[str, Any]:
        """Replace one record as it is: used to change how an identifier is kept and to repair
        a row. The consent choice is not applied again; the outgoing guard still is."""
        self._require()
        validate_collection(collection)
        rec = json.loads(json.dumps(record))
        validate_record(collection, rec)
        self._check_outgoing(collection, rec)
        self._put(collection, rec)
        return copy.deepcopy(rec)

    def _apply_identifier_policy(self, rec: dict[str, Any]) -> list[tuple[str, str]]:
        policy = self.policy
        if policy is None:
            _normalise_identifier(rec)
            return []
        value = rec.get("identifier_value")
        if value is None and rec.get("identifier_choice") is None:
            return []
        choice = policy.choice(rec.get("identifier_name"), rec.get("identifier_choice"))
        rec["identifier_choice"] = choice
        keep: list[tuple[str, str]] = []
        if value is not None:
            if not looks_masked(value) and choice != "store":
                keep.append((rec["id"], value))        # the full value stays on this computer
            if choice == "local_only":
                rec["identifier_value"] = None
            elif choice == "masked":
                rec["identifier_value"] = mask_identifier(value)
        return keep

    def _apply_answer_policy(self, rec: dict[str, Any]) -> list[tuple[str, str]]:
        policy = self.policy
        name = policy.sensitive_questions.get(rec.get("question_id")) if policy is not None else None
        value = rec.get("value")
        if (name is None or rec.get("state") != "answered" or not isinstance(value, str)
                or not value or looks_masked(value)):
            return []
        choice = policy.choice(name)  # type: ignore[union-attr]
        if choice == "store":
            return []
        rec["value"] = mask_identifier(value) if choice == "masked" else PLACEHOLDER
        return [(f"answer:{rec['id']}", value)]

    def get(self, collection: str, record_id: str) -> dict[str, Any] | None:
        self._require()
        validate_collection(collection)
        return copy.deepcopy(self._fetch(collection, record_id))

    def query(self, collection: str, **filters: Any) -> list[dict[str, Any]]:
        self._require()
        validate_collection(collection)
        rows = self._list_filtered(collection, filters)
        return copy.deepcopy(sorted(rows, key=lambda r: r["id"]))

    # ---- master data versions -------------------------------------------
    def master_versions(self, item_id: str) -> list[dict[str, Any]]:
        return sorted(self.query("master_data", item_id=item_id), key=lambda r: r["version"])

    def new_master_version(self, item_id: str, changes: dict[str, Any], valid_from_year: int) -> dict[str, Any]:
        """Add a version that supersedes the latest one; the old one stays as it was.

        The new version goes through the same path as any other write, so a
        masked or local-only identifier keeps its full value (under the new
        version's id) and the old version keeps its own.
        """
        versions = self.master_versions(item_id)
        if not versions:
            raise StorageError("unknown master data item")
        latest = versions[-1]
        if latest["ended_year"] is not None:
            raise StorageError("item has ended; it cannot get a new version")
        if valid_from_year < latest["valid_from_year"]:
            raise StorageError("a new version cannot start before the previous one")
        if {"id", "item_id", "version", "supersedes", "valid_from_year", "ended_year"} & set(changes):
            raise StorageError("these properties are set by the vault")
        new = {**latest, **changes}
        if latest.get("identifier_name") and "identifier_value" not in changes and self.policy is not None:
            new["identifier_value"] = self.policy.full_value(latest["id"], latest.get("identifier_value"))
        number = latest["version"] + 1
        new.update(version=number, id=f"{item_id}@v{number}", supersedes=latest["id"],
                   valid_from_year=valid_from_year, last_confirmed_year=valid_from_year, ended_year=None)
        return self.upsert("master_data", new)

    def end_item(self, item_id: str, ended_year: int) -> dict[str, Any]:
        """Mark the item as ended (closed account, former employer); nothing is deleted."""
        versions = self.master_versions(item_id)
        if not versions:
            raise StorageError("unknown master data item")
        latest = versions[-1]
        if latest["valid_from_year"] > ended_year:
            raise StorageError("an item cannot end before it starts")
        return self.upsert("master_data", {**latest, "ended_year": ended_year})

    def confirm_item(self, item_id: str, year: int) -> dict[str, Any]:
        """Record that the taxpayer confirmed the latest version is still correct for ``year``."""
        versions = self.master_versions(item_id)
        if not versions:
            raise StorageError("unknown master data item")
        return self.upsert("master_data", {**versions[-1], "last_confirmed_year": year})

    def master_data_for_year(self, year: int) -> list[dict[str, Any]]:
        """The version of each item that applies in ``year``; ended items are left out."""
        best: dict[str, dict[str, Any]] = {}
        for rec in self.query("master_data"):
            if rec["valid_from_year"] <= year and (rec["ended_year"] is None or rec["ended_year"] >= year):
                current = best.get(rec["item_id"])
                if current is None or rec["version"] > current["version"]:
                    best[rec["item_id"]] = rec
        return [best[key] for key in sorted(best)]

    # ---- the yearly "Confirm for N" list ----------------------------------
    def save_confirmation_sheet(self, sheet: dict[str, Any]) -> None:
        """Save one record per row of the list (``confirmations``), so every year keeps its own."""
        year = sheet["year"]
        for row in sheet["rows"]:
            changed = row.get("changed")
            if isinstance(changed, dict):
                changed = json.dumps(changed, sort_keys=True, ensure_ascii=False)
            key = f"item:{row['item_id']}" if row["row_type"] == "item" else f"answer:{row['question_id']}"
            self.upsert("confirmations", {
                "id": f"{year}:{key}", "tax_year": year, "row_type": row["row_type"],
                "item_id": row.get("item_id"), "question_id": row.get("question_id"),
                "record_id": row.get("record_id"), "label": row["label"], "current": row["current"],
                "machine_value": row.get("machine_value"), "still_correct": bool(row.get("still_correct")),
                "changed": changed or None, "ended": bool(row.get("ended"))})

    def load_confirmation_sheet(self, year: int) -> dict[str, Any] | None:
        rows = []
        for rec in self.query("confirmations", tax_year=year):
            changed = rec.get("changed")
            if isinstance(changed, str):
                changed = changed.strip() or None
                if changed and changed.startswith("{"):
                    try:
                        changed = json.loads(changed)
                    except ValueError:
                        pass
            rows.append({"row_type": rec["row_type"], "item_id": rec.get("item_id"),
                         "question_id": rec.get("question_id"), "record_id": rec.get("record_id"),
                         "label": rec["label"], "current": rec.get("current") or "",
                         "machine_value": rec.get("machine_value"), "still_correct": rec["still_correct"],
                         "changed": changed, "ended": rec["ended"]})
        if not rows:
            return None
        return {"year": year, "rows": rows}

    def direct_edits(self) -> list[dict[str, Any]]:
        """Master data rows edited outside the skill. Only a backend that can tell reports any."""
        return []

    # ---- export / import -------------------------------------------------
    def export(self) -> dict[str, Any]:
        self._require()
        return {"format": FORMAT, "version": VERSION, "name": self._name(),
                "collections": {c: self.query(c) for c in COLLECTIONS}}

    def import_data(self, data: dict[str, Any]) -> None:
        """Load an export into this vault (created if needed); records are added or updated."""
        validate_export(data)
        if self._name() is None:
            self._init(data["name"])
        for collection in COLLECTIONS:
            for rec in data["collections"].get(collection, []):
                self.upsert(collection, rec)


def migrate(source: VaultStorage, target: VaultStorage) -> None:
    """Copy everything from one backend to another."""
    target.import_data(source.export())
