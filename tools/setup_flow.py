"""First start: choose where the vault lives, record what the taxpayer agreed to,
and create the vault.

The wording the taxpayer reads is in ``modules/00-setup/USER-TEXTS.md``. This
module holds the logic behind it and never asks for or stores a password or
token: Notion is reached only through the assistant's own connection.

Sensitive identifiers (AHV number, IBAN, policy numbers) each get one choice:
``store`` (kept as given in the vault), ``masked`` (only the last four
characters are stored) or ``local_only`` (never leaves the computer; kept in
``LocalOnlyStore``). Nothing is stored before the choices are made.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    from .storage import (ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend,
                          StorageError, VaultStorage, migrate)
    from .storage.atomic import write_atomic
    from .storage.notion_backend import verify_connection
except ImportError:  # run from the tools directory
    from storage import (ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend,
                         StorageError, VaultStorage, migrate)
    from storage.atomic import write_atomic
    from storage.notion_backend import verify_connection

IDENTIFIER_KINDS = ("ahv", "iban", "policy")
CHOICES = ("store", "masked", "local_only")
LABELS = {"ahv": "AHV number", "iban": "IBAN (bank account number)", "policy": "Insurance policy numbers"}
VAULT_NAME = "Zurich Tax vault"


def identifier_kind(identifier_name: str | None) -> str:
    """Which consent group an identifier belongs to; anything else is ``other``."""
    name = (identifier_name or "").lower()
    if "ahv" in name or "avs" in name:
        return "ahv"
    if "iban" in name:
        return "iban"
    if "policy" in name or "police" in name:
        return "policy"
    return "other"


@dataclass
class Consent:
    """What the taxpayer agreed to on the consent screen."""
    backend: str = "local"                      # "notion" or "local"
    understood: bool = False                    # saw the screen and agreed
    choices: dict[str, str] = field(default_factory=dict)  # kind -> store / masked / local_only

    def choose(self, kind: str, choice: str) -> None:
        if kind not in IDENTIFIER_KINDS:
            raise StorageError(f"unknown identifier group: {kind}")
        if choice not in CHOICES:
            raise StorageError("the choice must be store, masked or local_only")
        self.choices[kind] = choice

    def choice_for(self, identifier_name: str | None) -> str:
        kind = identifier_kind(identifier_name)
        if kind == "other":
            return "local_only"          # anything not listed on the screen stays on the computer
        if kind not in self.choices:
            raise StorageError(f"ask the taxpayer how to handle the {LABELS[kind]} first")
        return self.choices[kind]

    def complete(self) -> bool:
        return self.understood and self.backend in ("notion", "local") and all(k in self.choices for k in IDENTIFIER_KINDS)

    def save(self, folder: str | Path) -> None:
        write_atomic(Path(folder) / "consent.json", json.dumps(
            {"backend": self.backend, "understood": self.understood, "choices": self.choices}, indent=2, sort_keys=True) + "\n")

    @classmethod
    def load(cls, folder: str | Path) -> "Consent":
        path = Path(folder) / "consent.json"
        if not path.exists():
            return cls()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["backend"], data["understood"], dict(data["choices"]))


def save_master_item(vault: VaultStorage, local_only: LocalOnlyStore, consent: Consent,
                     record: dict[str, Any]) -> dict[str, Any]:
    """Store one master data version, applying the taxpayer's identifier choice.

    A ``local_only`` value goes to the local-only store under the item id and
    is dropped from the vault record. A masked value is stored masked and the
    full value is not kept anywhere.
    """
    if not consent.complete():
        raise StorageError("nothing can be stored before the consent screen is completed")
    rec = dict(record)
    if rec.get("identifier_value") is not None:
        choice = consent.choice_for(rec.get("identifier_name"))
        rec["identifier_choice"] = choice
        if choice == "local_only":
            local_only.put(rec["item_id"], rec["identifier_value"])
    return vault.upsert("master_data", rec)


def reveal_identifier(vault: VaultStorage, local_only: LocalOnlyStore, item_id: str) -> str | None:
    """The identifier as the taxpayer can use it: the local value, else what the vault holds."""
    kept = local_only.get(item_id)
    if kept is not None:
        return kept
    versions = vault.master_versions(item_id)
    return versions[-1].get("identifier_value") if versions else None


def next_step(state: dict[str, Any]) -> str:
    """Which question or action comes next. ``state`` keys: has_notion (True/False/None),
    connected, consent_done, vault_created. Returns a step id used in USER-TEXTS.md."""
    if not state.get("consent_done") and state.get("has_notion") is None:
        return "ask_notion"
    if state.get("has_notion") is False and not state.get("declined_notion_choice"):
        return "offer_account_or_local"
    if state.get("has_notion") and not state.get("connected"):
        return "connect"
    if not state.get("consent_done"):
        return "consent"
    if not state.get("vault_created"):
        return "create_vault"
    return "done"


def create_vault(consent: Consent, local_folder: str | Path, connector: Any = None,
                 year: int | None = None, name: str = VAULT_NAME) -> VaultStorage:
    """Create the vault in one step on the backend the taxpayer chose.

    Notion needs a connector (the assistant's connection); it is tested with a
    write-then-read page first. Declining Notion uses the local folder.
    """
    if not consent.complete():
        raise StorageError("the consent screen must be completed first")
    Path(local_folder).mkdir(parents=True, exist_ok=True)
    consent.save(local_folder)
    if consent.backend == "local":
        vault: VaultStorage = LocalBackend(local_folder)
        vault.create_vault(name)
        return vault
    if connector is None:
        raise ConnectorError("Notion is not connected to the assistant yet")
    verify_connection(connector)
    vault = NotionBackend(connector)
    vault.create_vault(name)
    if year is not None:
        vault.add_year_views(year)
    return vault


def migrate_to_notion(local: VaultStorage, consent: Consent, local_folder: str | Path, connector: Any,
                      year: int | None = None) -> NotionBackend:
    """Later move from the local backend to Notion. The taxpayer agrees again first;
    what moves follows the identifier choices already applied in the local vault."""
    if not consent.understood:
        raise StorageError("the taxpayer must agree to the Notion consent screen before data moves")
    consent.backend = "notion"
    consent.save(local_folder)
    verify_connection(connector)
    target = NotionBackend(connector)
    migrate(local, target)
    if year is not None:
        target.add_year_views(year)
    return target
