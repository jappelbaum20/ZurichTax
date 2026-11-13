"""Load and check the screen map of the online tax return.

The screen map (rules/<year>/screen-map.json) lists every online screen and
field, the paper form code it matches, the approved figure it takes, and
whether the entry was seen on the live form (verified) or not. Standard
library only.

A taxpayer-confirmed overlay can update labels, screens and the verified flag
for one filing without changing the shipped file. The filler itself learns
confirmed matches into the taxpayer's data folder (tools/form_matching.py,
docs/SCREEN-MAP-VERIFICATION.md).
"""

from __future__ import annotations

import copy
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
INPUT_TYPES = ("amount_chf", "text", "choice")
MODES = ("enter", "calculated")
# Anything that looks like a login or identity field must never be in the map.
CREDENTIAL_WORDS = re.compile(
    r"passwort|password|zugangscode|zugangs-code|access ?code|agov|\bpin\b|\btan\b|mtan|"
    r"authenticator|sicherheitsschl|ahv-?nummer|ahv-?nr|kennwort|benutzername|username", re.I)


def _latest_year() -> int:
    if str(ROOT) not in sys.path:  # direct execution: python tools/screen_map.py
        sys.path.insert(0, str(ROOT))
    from tools import year_pack
    return year_pack.latest_year()


class ScreenMapError(ValueError):
    """The screen map or an overlay is malformed or unsafe."""


def default_path(year: int | None = None, root: Path = ROOT) -> Path:
    year = _latest_year() if year is None else year
    return Path(root) / "rules" / str(year) / "screen-map.json"


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ScreenMapError(f"duplicate key: {key}")
        out[key] = value
    return out


def load(path: str | Path | None = None, *, year: int | None = None, overlay: str | Path | None = None,
         root: Path = ROOT) -> dict[str, Any]:
    """Load the map (and an optional confirmed overlay) and validate it."""
    target = Path(path) if path else default_path(year, root)
    try:
        data = json.loads(target.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScreenMapError(f"cannot load screen map: {exc}") from exc
    if overlay is not None:
        data = apply_overlay(data, load_overlay(overlay))
    validate(data, root=root)
    return data


def load_overlay(path: str | Path) -> dict[str, Any]:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScreenMapError(f"cannot load overlay: {exc}") from exc


_FIELD_OVERLAY_KEYS = {"label", "screen_id", "mode", "verified", "online_source_ids", "note"}
_SCREEN_OVERLAY_KEYS = {"title", "reach", "verified", "online_source_ids", "note"}


def apply_overlay(data: Mapping[str, Any], overlay: Mapping[str, Any]) -> dict[str, Any]:
    """Apply only the overlay entries the taxpayer has confirmed."""
    result = copy.deepcopy(dict(data))
    fields = {f["key"]: f for f in result["fields"]}
    screens = {s["id"]: s for s in result["screens"]}
    for key, change in (overlay.get("fields") or {}).items():
        if change.get("confirmed_by_taxpayer") is not True:
            continue
        if key not in fields:
            raise ScreenMapError(f"overlay names an unknown field: {key}")
        unknown = set(change) - _FIELD_OVERLAY_KEYS - {"confirmed_by_taxpayer", "observed_on"}
        if unknown:
            raise ScreenMapError(f"overlay field {key} has unsupported keys: {sorted(unknown)}")
        target = fields[key]
        for name in _FIELD_OVERLAY_KEYS & set(change):
            if name == "online_source_ids":
                target["source"]["online_source_ids"] = list(change[name])
            elif name == "note":
                target["source"]["note"] = change[name]
            else:
                target[name] = change[name]
        if "label" in change:
            target["label_verified"] = change.get("verified") is True
        if "mode" in change:
            target["mode_verified"] = change.get("verified") is True
    for sid, change in (overlay.get("screens") or {}).items():
        if change.get("confirmed_by_taxpayer") is not True:
            continue
        if sid not in screens:
            raise ScreenMapError(f"overlay names an unknown screen: {sid}")
        unknown = set(change) - _SCREEN_OVERLAY_KEYS - {"confirmed_by_taxpayer", "observed_on"}
        if unknown:
            raise ScreenMapError(f"overlay screen {sid} has unsupported keys: {sorted(unknown)}")
        target = screens[sid]
        for name in _SCREEN_OVERLAY_KEYS & set(change):
            if name == "reach":
                target["reach"] = {**target["reach"], "instruction": change["reach"],
                                   "verified": change.get("verified") is True}
            elif name == "title":
                target["title"] = change["title"]
                target["title_verified"] = change.get("verified") is True
            elif name == "online_source_ids":
                target["source"]["online_source_ids"] = list(change[name])
            elif name == "note":
                target["source"]["note"] = change[name]
            else:
                target[name] = change[name]
    return result


def _check_verified(label: str, verified: bool, source_ids: Any) -> None:
    if verified and not source_ids:
        raise ScreenMapError(f"{label} is marked verified without a source")


def validate(data: Mapping[str, Any], *, field_map: Mapping[str, Any] | None = None,
             root: Path = ROOT) -> None:
    """Fail closed on anything the filler could not safely use."""
    for name in ("schema_version", "tax_year", "screens", "fields", "entry_points"):
        if name not in data:
            raise ScreenMapError(f"missing {name}")
    screens = data["screens"]
    ids = [s.get("id") for s in screens]
    if len(ids) != len(set(ids)) or not all(isinstance(i, str) and i for i in ids):
        raise ScreenMapError("screen ids must be unique and nonempty")
    if sorted(s.get("order") for s in screens) != list(range(1, len(screens) + 1)):
        raise ScreenMapError("screen order must be 1..n without gaps")
    for s in screens:
        for name in ("title", "reach", "verified", "title_verified", "source"):
            if name not in s:
                raise ScreenMapError(f"screen {s['id']} lacks {name}")
        if not isinstance(s["verified"], bool) or not isinstance(s["reach"].get("instruction"), str) \
                or not s["reach"]["instruction"].strip():
            raise ScreenMapError(f"screen {s['id']} has an invalid reach or flag")
        _check_verified(f"screen {s['id']}", s["verified"], s["source"].get("online_source_ids"))
    seen: set[str] = set()
    for f in data["fields"]:
        key = f.get("key")
        if key in seen:
            raise ScreenMapError(f"duplicate field {key}")
        seen.add(key)
        for name in ("screen_id", "label", "form", "paper_id", "entry_figure", "input_type", "mode",
                     "verified", "source", "rounding"):
            if name not in f:
                raise ScreenMapError(f"field {key} lacks {name}")
        if f["screen_id"] not in ids:
            raise ScreenMapError(f"field {key} is on an unknown screen")
        if f["input_type"] not in INPUT_TYPES or f["mode"] not in MODES:
            raise ScreenMapError(f"field {key} has an unsupported input type or mode")
        if f["rounding"] not in ("whole_francs", "none"):
            raise ScreenMapError(f"field {key} has an unsupported rounding")
        if not isinstance(f["verified"], bool):
            raise ScreenMapError(f"field {key} verified must be true or false")
        if CREDENTIAL_WORDS.search(f["label"]) or CREDENTIAL_WORDS.search(key):
            raise ScreenMapError(f"field {key} looks like a login or identity field")
        _check_verified(f"field {key}", f["verified"], f["source"].get("online_source_ids"))
    if field_map is None:
        path = Path(root) / "rules" / str(data["tax_year"]) / "field-map-zh.json"
        try:
            field_map = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            field_map = None
    if field_map is not None:
        paper = field_map["fields"]
        missing = sorted(set(paper) - seen)
        extra = sorted(seen - set(paper))
        if missing or extra:
            raise ScreenMapError(
                f"fields differ from the paper field map: missing {missing[:3]}, extra {extra[:3]}")
        for f in data["fields"]:
            if paper[f["key"]]["paper_id"] != f["paper_id"] or paper[f["key"]]["form"] != f["form"]:
                raise ScreenMapError(f"field {f['key']} form code differs from the paper field map")


def screens_in_order(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    return sorted(data["screens"], key=lambda s: s["order"])


def fields_of(data: Mapping[str, Any], screen_id: str) -> list[dict[str, Any]]:
    return [f for f in data["fields"] if f["screen_id"] == screen_id]


def field(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    for f in data["fields"]:
        if f["key"] == key:
            return f
    raise ScreenMapError(f"unknown field {key}")


def counts(data: Mapping[str, Any]) -> dict[str, int]:
    c = Counter(f["verified"] for f in data["fields"])
    return {"fields": len(data["fields"]), "verified": c[True], "unverified": c[False],
            "screens": len(data["screens"]), "screens_verified": sum(s["verified"] for s in data["screens"])}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    overlay = None
    if "--overlay" in args:
        i = args.index("--overlay")
        overlay = args[i + 1]
        del args[i:i + 2]
    try:
        data = load(args[0] if args else None, overlay=overlay)
    except ScreenMapError as exc:
        print(f"Screen map is not usable: {exc}")
        return 1
    c = counts(data)
    print(f"Screen map {data['tax_year']}: {c['fields']} fields on {c['screens']} screens; "
          f"{c['verified']} verified, {c['unverified']} unverified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
