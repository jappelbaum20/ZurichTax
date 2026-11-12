"""Map old question ids to current ones.

``id_aliases`` in the question bank lists every renamed id. Answers saved under
an old id are moved to the new id before they are used. Standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]


def load_aliases(root: Path = ROOT) -> dict[str, str]:
    bank = json.loads((root / "modules" / "01-intake" / "questions.json").read_text(encoding="utf-8"))
    return dict(bank.get("id_aliases", {}))


def resolve_id(question_id: str, aliases: Mapping[str, str] | None = None) -> str:
    aliases = load_aliases() if aliases is None else aliases
    return aliases.get(question_id, question_id)


def migrate_answers(answers: Mapping[str, Any], aliases: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Return the answers keyed by current ids. Two answers for one id are refused."""
    aliases = load_aliases() if aliases is None else aliases
    moved: dict[str, Any] = {}
    for old_id, record in answers.items():
        new_id = resolve_id(old_id, aliases)
        if new_id in moved:
            raise ValueError(f"two saved answers map to {new_id}")
        moved[new_id] = record
    return moved
