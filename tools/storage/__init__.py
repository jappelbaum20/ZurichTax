"""Vault storage: one interface, a local-folder backend and an in-memory fake."""

from .base import StorageError, VaultStorage, mask_identifier, migrate
from .local import LocalBackend, LocalOnlyStore
from .memory import MemoryBackend
from .notion_backend import ConnectorError, NotionBackend
from .schema import COLLECTIONS, ValidationError

__all__ = ["COLLECTIONS", "ConnectorError", "LocalBackend", "LocalOnlyStore", "MemoryBackend", "NotionBackend",
           "StorageError", "ValidationError", "VaultStorage", "mask_identifier", "migrate"]
