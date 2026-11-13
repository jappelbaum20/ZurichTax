"""Vault storage: one interface, a local-folder backend and an in-memory fake."""

from .base import StorageError, VaultStorage, content_hash, mask_identifier, migrate
from .consent import Consent, LocalOnlyStore, StoragePolicy
from .local import LocalBackend
from .memory import MemoryBackend
from .notion_backend import ConnectorError, NotionBackend
from .schema import COLLECTIONS, ValidationError

__all__ = ["COLLECTIONS", "Consent", "ConnectorError", "LocalBackend", "LocalOnlyStore", "MemoryBackend",
           "NotionBackend", "StorageError", "StoragePolicy", "ValidationError", "VaultStorage",
           "content_hash", "mask_identifier", "migrate"]
