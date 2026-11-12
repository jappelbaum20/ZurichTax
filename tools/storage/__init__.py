"""Vault storage: one interface, a local-folder backend and an in-memory fake."""

from .base import StorageError, VaultStorage, mask_identifier, migrate
from .local import LocalBackend, LocalOnlyStore
from .memory import MemoryBackend
from .schema import COLLECTIONS, ValidationError

__all__ = ["COLLECTIONS", "LocalBackend", "LocalOnlyStore", "MemoryBackend",
           "StorageError", "ValidationError", "VaultStorage", "mask_identifier", "migrate"]
