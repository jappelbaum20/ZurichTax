"""What the taxpayer agreed to, and the rules that follow from it.

The consent object lives here (not in the setup flow) so the storage layer
itself can refuse a write that the taxpayer did not agree to. Sensitive
identifiers (AHV number, IBAN, policy numbers) each get one choice: ``store``
(kept as given), ``masked`` (the vault shows only the last four characters; the
full value stays in the local-only store so it is available at filing) or
``local_only`` (the vault holds a placeholder; the value stays on the
computer).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .atomic import write_atomic

IDENTIFIER_KINDS = ("ahv", "iban", "policy")
CHOICES = ("store", "masked", "local_only")
LABELS = {"ahv": "AHV number", "iban": "IBAN (bank account number)", "policy": "Insurance policy numbers"}
PLACEHOLDER = "(kept on this computer)"
STRICTNESS = {"store": 0, "masked": 1, "local_only": 2}

AHV_RE = re.compile(r"(?<!\d)756[ .\-]?\d{4}[ .\-]?\d{4}[ .\-]?\d{2}(?!\d)")
IBAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?(?![A-Za-z0-9])")


class StorageError(RuntimeError):
    """A storage operation could not be done."""


class ConsentRequired(StorageError):
    """Nothing may be stored until the consent screen is completed (the write can be tried again later)."""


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


def sensitive_kinds_in(text: str) -> set[str]:
    """Which sensitive kinds a piece of free text looks like (AHV number, IBAN)."""
    found = set()
    if AHV_RE.search(text):
        found.add("ahv")
    if IBAN_RE.search(text):
        found.add("iban")
    return found


def looks_masked(value: Any) -> bool:
    return isinstance(value, str) and (value == PLACEHOLDER or "*" in value or value.startswith("on file"))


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


def load_sensitive_questions(bank_path: str | Path | None = None) -> dict[str, str]:
    """Question id -> identifier name, for the questions the bank marks as sensitive identifiers."""
    path = Path(bank_path) if bank_path else Path(__file__).resolve().parents[2] / "modules" / "01-intake" / "questions.json"
    questions = json.loads(path.read_text(encoding="utf-8"))["questions"]
    return {q["id"]: q["master_data"]["identifier_name"] for q in questions
            if (q.get("master_data") or {}).get("sensitive") and q["master_data"].get("identifier_name")}


class LocalOnlyStore:
    """Values the taxpayer chose to keep local. Never part of the vault or an export.

    Keys are version ids for master data (``alex@v2``) and ``answer:<answer id>``
    for answers, so every version keeps its own value.
    """

    def __init__(self, folder: str | Path) -> None:
        self.path = Path(folder) / "local-only.json"

    def _all(self) -> dict[str, str]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def put(self, key: str, value: str) -> None:
        data = self._all()
        data[key] = value
        write_atomic(self.path, json.dumps(data, indent=2, sort_keys=True))

    def get(self, key: str) -> str | None:
        return self._all().get(key)


@dataclass
class StoragePolicy:
    """Consent, the local-only store and the sensitive questions, as the storage layer needs them."""
    consent: Consent
    local_only: LocalOnlyStore | None = None
    sensitive_questions: dict[str, str] = field(default_factory=load_sensitive_questions)

    def require_complete(self) -> None:
        if not self.consent.complete():
            raise ConsentRequired("nothing can be stored before the consent screen is completed")

    def choice(self, identifier_name: str | None, requested: str | None = None) -> str:
        """The consent choice, or a stricter one the record already carries."""
        chosen = self.consent.choice_for(identifier_name)
        if requested in STRICTNESS and STRICTNESS[requested] > STRICTNESS[chosen]:
            return requested
        return chosen

    def keep(self, key: str, value: str) -> None:
        if self.local_only is None:
            raise StorageError("a local-only store is needed to keep values on this computer")
        self.local_only.put(key, value)

    def full_value(self, key: str, stored: str | None) -> str | None:
        kept = self.local_only.get(key) if self.local_only is not None else None
        return kept if kept is not None else stored
