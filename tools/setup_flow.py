"""First start: choose where the vault lives, record what the taxpayer agreed to,
and create the vault.

The wording the taxpayer reads is in ``modules/00-setup/USER-TEXTS.md``. This
module holds the logic behind it and never asks for or stores a password or
token: Notion is reached only through the assistant's own connection.

Sensitive identifiers (AHV number, IBAN, policy numbers) each get one choice:
``store`` (kept as given in the vault), ``masked`` (only the last four
characters are stored; the full value stays in ``LocalOnlyStore`` for filing) or
``local_only`` (never leaves the computer; kept in ``LocalOnlyStore``). Nothing is
stored before the choices are made. The choices are enforced inside the storage layer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

try:
    from .storage import (COLLECTIONS, ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend, StorageError,
                          StoragePolicy, VaultStorage, mask_identifier)
    from .storage.consent import CHOICES, IDENTIFIER_KINDS, LABELS, PLACEHOLDER, Consent, identifier_kind
    from .storage.notion_backend import verify_connection
except ImportError:  # run from the tools directory
    from storage import (COLLECTIONS, ConnectorError, LocalBackend, LocalOnlyStore, NotionBackend, StorageError,
                         StoragePolicy, VaultStorage, mask_identifier)
    from storage.consent import CHOICES, IDENTIFIER_KINDS, LABELS, PLACEHOLDER, Consent, identifier_kind
    from storage.notion_backend import verify_connection

VAULT_NAME = "Zurich Tax vault"
__all__ = ["CHOICES", "IDENTIFIER_KINDS", "LABELS", "VAULT_NAME", "Consent", "change_identifier_choice", "create_vault",
           "identifier_kind", "migrate_to_notion", "next_step", "reveal_answer", "reveal_identifier", "save_master_item"]


def _policy(consent: Consent, local_only: LocalOnlyStore) -> StoragePolicy:
    return StoragePolicy(consent, local_only)


def save_master_item(vault: VaultStorage, local_only: LocalOnlyStore, consent: Consent,
                     record: dict[str, Any]) -> dict[str, Any]:
    """Store one master data version, applying the taxpayer's identifier choice.

    The choice is applied by the storage layer itself (see ``StoragePolicy``), so
    a new version, an import and a migration follow it too. A ``local_only`` value
    goes to the local-only store under the version id and is dropped from the
    vault record; a masked value is stored masked and its full value is kept in
    the local-only store, so the refund IBAN is available at filing.
    """
    if not consent.complete():
        raise StorageError("nothing can be stored before the consent screen is completed")
    vault.set_policy(_policy(consent, local_only))
    return vault.upsert("master_data", dict(record))


def reveal_identifier(vault: VaultStorage, local_only: LocalOnlyStore, item_id: str) -> str | None:
    """The identifier as the taxpayer can use it: the local value of the latest version, else what the vault holds."""
    versions = vault.master_versions(item_id)
    if not versions:
        return None
    latest = versions[-1]
    kept = local_only.get(latest["id"])
    return kept if kept is not None else latest.get("identifier_value")


def reveal_answer(vault: VaultStorage, local_only: LocalOnlyStore, answer_id: str) -> Any:
    """An answer as given: the full local value of a sensitive answer, else what the vault holds."""
    kept = local_only.get(f"answer:{answer_id}")
    if kept is not None:
        return kept
    row = vault.get("answers", answer_id)
    return None if row is None else row.get("value")


_RANK = {"store": 0, "masked": 1, "local_only": 2}


def change_identifier_choice(vault: VaultStorage, local_only: LocalOnlyStore, consent: Consent, kind: str,
                             new_choice: str, folder: str | Path | None = None) -> dict[str, int]:
    """Remove an already stored identifier later: switch a kind to ``masked`` or ``local_only``.

    Every version and every sensitive answer of that kind already in the vault is
    rewritten (in Notion too): the full value is first copied to the local-only
    store, then the row shows the masked value or a placeholder. New entries follow
    the new choice from now on. Moving to ``store`` needs the consent screen again.
    Notion may keep earlier versions of a page in its own page history for a while.
    """
    if kind not in IDENTIFIER_KINDS:
        raise StorageError(f"unknown identifier group: {kind}")
    if new_choice not in ("masked", "local_only"):
        raise StorageError("only masked or local_only can be chosen here; showing more needs the consent screen")
    if not consent.complete():
        raise StorageError("the consent screen must be completed first")
    vault.set_policy(_policy(consent, local_only))
    counts = {"versions": 0, "answers": 0}
    for rec in vault.query("master_data"):
        if identifier_kind(rec.get("identifier_name")) != kind:
            continue
        have = rec.get("identifier_choice")
        if have is not None and _RANK[have] >= _RANK[new_choice]:
            continue                                  # already at least as hidden
        full = local_only.get(rec["id"]) or rec.get("identifier_value")
        if full and "*" not in full:
            local_only.put(rec["id"], full)
        shown = None if new_choice == "local_only" or not full else mask_identifier(full)
        vault.rewrite("master_data", {**rec, "identifier_choice": new_choice, "identifier_value": shown})
        counts["versions"] += 1
    names = {q for q, name in vault.policy.sensitive_questions.items() if identifier_kind(name) == kind}  # type: ignore[union-attr]
    for rec in vault.query("answers"):
        value = rec.get("value")
        if rec["question_id"] not in names or rec["state"] != "answered" or not isinstance(value, str) or not value:
            continue
        if value == PLACEHOLDER or (new_choice == "masked" and "*" in value):
            continue
        if "*" not in value and not value.startswith("on file"):
            local_only.put(f"answer:{rec['id']}", value)
        if new_choice == "local_only":
            shown = PLACEHOLDER if not value.startswith("on file") else value
        else:
            shown = value if value.startswith("on file") else mask_identifier(value)
        vault.rewrite("answers", {**rec, "value": shown})
        counts["answers"] += 1
    consent.choose(kind, new_choice)
    if folder is not None:
        consent.save(folder)
    return counts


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


def _notion_backend(consent: Consent, local_folder: str | Path, connector: Any, **options: Any) -> NotionBackend:
    folder = Path(local_folder)
    return NotionBackend(connector, StoragePolicy(consent, LocalOnlyStore(folder)),
                         config_path=folder / "notion-vault.json", mirror=folder, **options)


def create_vault(consent: Consent, local_folder: str | Path, connector: Any = None,
                 year: int | None = None, name: str = VAULT_NAME, *, resume: bool = False, **options: Any) -> VaultStorage:
    """Create the vault in one step on the backend the taxpayer chose.

    Notion needs a connector (the assistant's connection); it is tested with a
    write-then-read page first. Declining Notion uses the local folder. The ids
    of the Notion page and tables are kept in the local folder, so the vault is
    found again without searching. ``options`` (``sleep``, ``retries``) go to the Notion backend. ``resume`` says the
    vault was already created and its connection tested in this profile, so the connection test and the yearly
    views are not repeated (a session that runs one call at a time through the bridge opens the vault for every call).
    """
    if not consent.complete():
        raise StorageError("the consent screen must be completed first")
    Path(local_folder).mkdir(parents=True, exist_ok=True)
    consent.save(local_folder)
    if consent.backend == "local":
        vault: VaultStorage = LocalBackend(local_folder)
        vault.set_policy(StoragePolicy(consent, LocalOnlyStore(local_folder)))
        vault.create_vault(name)
        return vault
    if connector is None:
        raise ConnectorError("Notion is not connected to the assistant yet")
    if not resume:
        verify_connection(connector)
    vault = _notion_backend(consent, local_folder, connector, **options)
    if resume and vault.resume_from_config():            # type: ignore[attr-defined]
        return vault
    vault.create_vault(name)
    if year is not None and not resume:
        vault.add_year_views(year)  # type: ignore[attr-defined]
    return vault


def migrate_to_notion(local: VaultStorage, notion_consent: Consent, local_folder: str | Path, connector: Any,
                      year: int | None = None, local_only: LocalOnlyStore | None = None,
                      **options: Any) -> NotionBackend:
    """Later move from the local backend to Notion.

    The taxpayer sees the Notion consent screen again and chooses again for each
    identifier; the local choices are not reused. Those new choices are applied
    to every version and every sensitive answer before anything is sent, with the
    full values taken from the local vault or the local-only store.
    """
    if notion_consent.backend != "notion" or not notion_consent.complete():
        raise StorageError("the taxpayer must agree to the Notion consent screen, and choose for each "
                           "identifier again, before data moves")
    folder = Path(local_folder)
    local_only = local_only or LocalOnlyStore(folder)
    verify_connection(connector)
    target = _notion_backend(notion_consent, folder, connector, **options)
    target.create_vault(local._name() or VAULT_NAME)
    for collection in COLLECTIONS:
        for rec in local.query(collection):
            rec = dict(rec)
            if collection == "master_data" and rec.get("identifier_name"):
                full = local_only.get(rec["id"]) or rec.get("identifier_value")
                rec["identifier_value"] = full
                rec["identifier_choice"] = notion_consent.choice_for(rec["identifier_name"])
            elif collection == "answers":
                full = local_only.get(f"answer:{rec['id']}")
                if full is not None:
                    rec["value"] = full
            target.upsert(collection, rec)
    notion_consent.save(folder)
    if year is not None:
        target.add_year_views(year)
    return target
