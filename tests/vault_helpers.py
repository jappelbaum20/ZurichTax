"""Shared helpers for the storage tests: consent, policy and ready-made vaults (fictional data only)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.storage import (Consent, LocalBackend, LocalOnlyStore, MemoryBackend, NotionBackend,
                           StoragePolicy)
from tools.storage.fake_notion import FakeNotion

FICTIONAL_AHV = "756.0000.0000.00"
FICTIONAL_IBAN = "CH00 0000 0000 0000 1234 5"


def consent(backend="notion", **choices) -> Consent:
    """A completed consent; every identifier kind is "store" unless a choice is given."""
    c = Consent(backend=backend, understood=True)
    for kind in ("ahv", "iban", "policy"):
        c.choose(kind, choices.get(kind, "store"))
    return c


class TempCase(unittest.TestCase):
    """A test case with a temporary folder and helpers to build vaults inside it."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def policy(self, c=None, **choices) -> StoragePolicy:
        return StoragePolicy(c or consent(**choices), LocalOnlyStore(self.folder))

    @staticmethod
    def policy_for(c: Consent) -> StoragePolicy:
        """A policy whose local-only store lives in a throw-away folder (for tests that never keep values)."""
        return StoragePolicy(c, LocalOnlyStore(tempfile.mkdtemp()))

    def notion(self, fake=None, c=None, **kwargs):
        """A Notion vault on a fake connector with a completed consent; no real waiting."""
        fake = fake or FakeNotion()
        kwargs.setdefault("sleep", lambda seconds: None)
        vault = NotionBackend(fake, self.policy(c), config_path=self.folder / "notion-vault.json",
                              mirror=self.folder, **kwargs)
        vault.create_vault("Fictional vault")
        return fake, vault

    def local(self, c=None, **choices):
        vault = LocalBackend(self.folder / "vault")
        vault.set_policy(self.policy(c, backend="local", **choices))
        vault.create_vault("Fictional vault")
        return vault

    def memory(self, c=None, **choices):
        vault = MemoryBackend()
        vault.set_policy(self.policy(c, backend="local", **choices))
        vault.create_vault("Fictional vault")
        return vault


def person_item(item_id, name, value, year=2025, kind="person", **extra):
    rec = {"id": f"{item_id}@v1", "item_id": item_id, "version": 1, "kind": kind, "label": "Alex (fictional)",
           "identifier_name": name, "identifier_value": value, "valid_from_year": year,
           "ended_year": None, "last_confirmed_year": None, "supersedes": None}
    rec.update(extra)
    return rec
