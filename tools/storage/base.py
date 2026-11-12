"""One storage interface for the vault.

A backend implements five small primitives (``_init``, ``_name``, ``_put``,
``_fetch``, ``_list``). Everything else (validation, versioning of master
data, identifier choices, export, import) is written once here so every
backend behaves the same. Nothing in this module assumes files, paths or a
local machine.
"""

from __future__ import annotations

import copy
import json
from abc import ABC, abstractmethod
from typing import Any

from .schema import COLLECTIONS, ValidationError, validate_export, validate_record

FORMAT = "zurich-tax-vault"
VERSION = 1


class StorageError(RuntimeError):
    """A storage operation could not be done."""


def mask_identifier(value: str) -> str:
    """Hide all letters and digits except the last four; keep separators.

    Masking an already masked value gives the same value.
    """
    keep, out = 4, []
    for ch in reversed(value):
        if ch.isalnum():
            out.append(ch if keep > 0 else "*")
            keep -= 1
        else:
            out.append(ch)
    return "".join(reversed(out))


def _normalise_identifier(record: dict[str, Any]) -> None:
    """Apply the taxpayer's choice: store as is, store masked, or keep local."""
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
    """Abstract vault: six collections of plain JSON-compatible records."""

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

    # ---- public interface -----------------------------------------------
    def create_vault(self, name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise StorageError("vault name required")
        self._init(name.strip())

    def _require(self) -> None:
        if self._name() is None:
            raise StorageError("vault not created")

    def upsert(self, collection: str, record: dict[str, Any]) -> dict[str, Any]:
        self._require()
        validate_collection(collection)
        rec = json.loads(json.dumps(record))  # plain JSON copy; rejects non-JSON values
        if collection == "master_data":
            _normalise_identifier(rec)
        validate_record(collection, rec)
        if collection == "master_data":
            old = self._fetch(collection, rec["id"])
            if old is not None:
                for key, value in old.items():
                    if key not in ("ended_year", "last_confirmed_year") and rec.get(key) != value:
                        raise StorageError("master data versions are never overwritten; add a new version")
        self._put(collection, rec)
        return copy.deepcopy(rec)

    def get(self, collection: str, record_id: str) -> dict[str, Any] | None:
        self._require()
        validate_collection(collection)
        return copy.deepcopy(self._fetch(collection, record_id))

    def query(self, collection: str, **filters: Any) -> list[dict[str, Any]]:
        self._require()
        validate_collection(collection)
        rows = [r for r in self._list(collection)
                if all(r.get(k) == v for k, v in filters.items())]
        return copy.deepcopy(sorted(rows, key=lambda r: r["id"]))

    # ---- master data versions -------------------------------------------
    def master_versions(self, item_id: str) -> list[dict[str, Any]]:
        return sorted(self.query("master_data", item_id=item_id), key=lambda r: r["version"])

    def new_master_version(self, item_id: str, changes: dict[str, Any], valid_from_year: int) -> dict[str, Any]:
        """Add a version that supersedes the latest one; the old one stays as it was."""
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
            for rec in data["collections"][collection]:
                self.upsert(collection, rec)


def migrate(source: VaultStorage, target: VaultStorage) -> None:
    """Copy everything from one backend to another."""
    target.import_data(source.export())
