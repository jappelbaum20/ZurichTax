"""Local-folder backend: one JSON file per collection under a vault folder
(normally the ignored ``profile/vault``), written atomically."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .atomic import write_atomic
from .base import StorageError, VaultStorage
from .schema import COLLECTIONS


class LocalBackend(VaultStorage):
    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    @classmethod
    def in_profile(cls, repo_root: str | Path) -> "LocalBackend":
        return cls(Path(repo_root) / "profile" / "vault")

    def _read(self, name: str, default: Any) -> Any:
        path = self.folder / name
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise StorageError(f"vault file {name} is damaged: {exc}") from exc

    def _write(self, name: str, data: Any) -> None:
        write_atomic(self.folder / name, json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")

    def _init(self, name: str) -> None:
        if self._name() is None:
            self._write("vault.json", {"name": name})
        for collection in COLLECTIONS:
            if not (self.folder / f"{collection}.json").exists():
                self._write(f"{collection}.json", {})

    def _name(self) -> str | None:
        meta = self._read("vault.json", None)
        return meta["name"] if meta else None

    def _put(self, collection: str, record: dict[str, Any]) -> None:
        rows = self._read(f"{collection}.json", {})
        rows[record["id"]] = record
        self._write(f"{collection}.json", rows)

    def _fetch(self, collection: str, record_id: str) -> dict[str, Any] | None:
        return self._read(f"{collection}.json", {}).get(record_id)

    def _list(self, collection: str) -> list[dict[str, Any]]:
        return list(self._read(f"{collection}.json", {}).values())


    def save_confirmation_sheet(self, sheet: dict[str, Any]) -> None:
        self._write(f"confirm-{sheet['year']}.json", sheet)

    def load_confirmation_sheet(self, year: int) -> dict[str, Any] | None:
        return self._read(f"confirm-{year}.json", None)


class LocalOnlyStore:
    """Values the taxpayer chose to keep local. Never part of the vault or an export."""

    def __init__(self, folder: str | Path) -> None:
        self.path = Path(folder) / "local-only.json"

    def _all(self) -> dict[str, str]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def put(self, item_id: str, value: str) -> None:
        data = self._all()
        data[item_id] = value
        write_atomic(self.path, json.dumps(data, indent=2, sort_keys=True))

    def get(self, item_id: str) -> str | None:
        return self._all().get(item_id)
