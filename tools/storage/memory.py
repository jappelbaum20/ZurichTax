"""In-memory fake connector.

It keeps no files and stands in for a remote backend (such as the later Notion
one) so tests can prove that backends are interchangeable.
"""

from __future__ import annotations

import copy
from typing import Any

from .base import VaultStorage
from .schema import COLLECTIONS


class MemoryBackend(VaultStorage):
    def __init__(self) -> None:
        self._vault_name: str | None = None
        self._data: dict[str, dict[str, dict[str, Any]]] = {c: {} for c in COLLECTIONS}
        self._sheets: dict[int, dict[str, Any]] = {}

    def _init(self, name: str) -> None:
        if self._vault_name is None:
            self._vault_name = name

    def _name(self) -> str | None:
        return self._vault_name

    def _put(self, collection: str, record: dict[str, Any]) -> None:
        self._data[collection][record["id"]] = copy.deepcopy(record)

    def _fetch(self, collection: str, record_id: str) -> dict[str, Any] | None:
        return copy.deepcopy(self._data[collection].get(record_id))

    def _list(self, collection: str) -> list[dict[str, Any]]:
        return copy.deepcopy(list(self._data[collection].values()))

    def save_confirmation_sheet(self, sheet: dict[str, Any]) -> None:
        self._sheets[sheet["year"]] = copy.deepcopy(sheet)

    def load_confirmation_sheet(self, year: int) -> dict[str, Any] | None:
        return copy.deepcopy(self._sheets.get(year))
