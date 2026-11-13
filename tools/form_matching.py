"""Matching mode: fill the online return by reading the live form, not by a pre-verified map.

The assistant reads the page it is looking at with its browser tool and reports
the fields it sees. This module decides, per field, what happens and never
assumes a screen order:

* ``build_fill_list``  : one item per approved figure, in the terms of the paper form
  (form, code, German label, section heading, whose figure, amount as the form
  expects it, synonyms)
* ``match_page``       : observed fields -> fill with amount X, leave (calculated by the
  form), no approved figure, ambiguous (ask the taxpayer), or unexpected (untouched)
* ``MatchSession``     : preview before typing, read-back after each page with a stop on
  any mismatch, progress saved per page, list of figures not yet placed
* ``LearnedMap``       : every confirmed match is written to the taxpayer's own data
  folder as a verified entry and used directly next time
* ``MatchingRunner``   : drives a scripted or real assistant through all of it

Safety rules kept here: only approved figures are typed; the tool never invents a
value; a calculated field is never overwritten; a driver has no submit, upload
or login action. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # direct execution: python tools/form_matching.py
    sys.path.insert(0, str(ROOT))

from tools import form_filler as ff  # noqa: E402
from tools import screen_map as smap  # noqa: E402
from tools.storage.atomic import write_atomic  # noqa: E402

LEARNED_NAME = "screen-map-learned.json"
PAGES_NAME = "fill-pages.json"
LEARNED_VERSION = 1


def default_data_dir() -> Path:
    """The taxpayer's local data folder (ignored by Git), never the repository pack."""
    return ROOT / "profile"


# ---- text helpers ----------------------------------------------------------------

def norm(text: Any) -> str:
    s = unicodedata.normalize("NFKC", str(text or "")).casefold()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_code(code: Any) -> str:
    """'Ziff. 601' -> '601'. Empty when the page shows no code."""
    m = re.search(r"\d{3,4}", str(code or ""))
    return m.group(0) if m else ""


def _person_hint(text: str) -> str:
    t = norm(text)
    if re.search(r"person 1|1 person|partner 1|ehemann|person a", t):
        return "person_1"
    if re.search(r"person 2|2 person|partner 2|ehefrau|person b", t):
        return "person_2"
    return ""


def page_id_of(obs: Mapping[str, Any]) -> str:
    base = norm(obs.get("page_title") or obs.get("path") or "")
    return re.sub(r"\s+", "-", base)[:80] or "page"


# ---- fill list -------------------------------------------------------------------

@dataclass
class FillContext:
    tax_year: int
    items: dict[str, dict[str, Any]]      # approved figures, by key
    universe: dict[str, dict[str, Any]]   # every known field (approved or not), by key
    run_id: str
    sheet_sha256: str
    run_kind: str = ""

    def as_json(self) -> dict[str, Any]:
        return {"tax_year": self.tax_year, "run_id": self.run_id, "sheet_sha256": self.sheet_sha256,
                "run_kind": self.run_kind, "count": len(self.items), "items": list(self.items.values()),
                "never": ["press final submit", "upload documents without separate confirmation",
                          "type credentials or access codes", "type into a field marked calculated"]}


def _form_names(data: Mapping[str, Any]) -> dict[str, str]:
    names: dict[str, str] = {}
    for s in data["screens"]:
        names.setdefault(s["paper_form"], s["title"].split(":")[0].strip())
    return names


def _heading(data: Mapping[str, Any]) -> dict[str, str]:
    return {s["id"]: s["title"] for s in data["screens"]}


def _paper_pages(data: Mapping[str, Any], root: Path) -> dict[str, str]:
    try:
        fm = json.loads((root / "rules" / str(data["tax_year"]) / "field-map-zh.json").read_text(encoding="utf-8"))
        return {k: v.get("section", "") for k, v in fm["fields"].items()}
    except (OSError, ValueError, KeyError):
        return {}


def build_fill_list(sheet: ff.ApprovedSheet, data: Mapping[str, Any], learned: "LearnedMap | None" = None,
                    root: Path = ROOT) -> FillContext:
    """One item per approved figure. Only approved figures get an amount."""
    if sheet.tax_year != data["tax_year"]:
        raise ff.FillError("screen map is for a different tax year")
    by_key = {f["key"]: f for f in data["fields"]}
    unknown = sorted(set(sheet.entries) - set(by_key))
    if unknown:
        raise ff.FillError(f"no form field for approved figure(s): {', '.join(unknown[:5])}")
    forms, heads, pages = _form_names(data), _heading(data), _paper_pages(data, root)
    universe: dict[str, dict[str, Any]] = {}
    for key, f in by_key.items():
        extra = learned.labels_for(key) if learned else []
        syn = [s for s in [*f.get("synonyms", []), *extra] if s and norm(s) != norm(f["label"])]
        universe[key] = {"key": key, "form": f["form"], "form_name": forms.get(f["form"], f"Formular {f['form']}"),
                         "code": f["paper_id"], "label": f["label"], "section": heads.get(f["screen_id"], ""),
                         "paper_page": pages.get(key, ""), "person": f["person"], "mode": f["mode"],
                         "rounding": f["rounding"], "synonyms": list(dict.fromkeys(syn))}
    items: dict[str, dict[str, Any]] = {}
    for key in sorted(sheet.entries, key=lambda k: (by_key[k]["form"], by_key[k]["paper_id"], k)):
        u = dict(universe[key])
        value = sheet.entries[key]
        note = ""
        if u["rounding"] == "whole_francs" and value != ff.round_francs(value):
            note = f"rounded to whole francs from {ff.format_amount(value, 'none')}"
        u.update({"amount": ff.format_amount(value, u["rounding"]), "note": note,
                  "hint": " / ".join([u["label"], *u["synonyms"]])})
        items[key] = u
    if not items:
        raise ff.FillError("nothing to fill")
    return FillContext(sheet.tax_year, items, universe, sheet.run_id, sheet.sheet_sha256, sheet.run_kind)


def fill_list_text(ctx: FillContext) -> str:
    """Plain-language listing of everything that will be entered. Touches nothing."""
    lines = [f"Here is what I will enter in your {ctx.tax_year} online tax return. Nothing has been typed yet.", ""]
    last = None
    for it in ctx.items.values():
        head = f"{it['form_name']} (paper form {it['form']})"
        if head != last:
            lines += [head]
            last = head
        who = {"person_1": " (person 1)", "person_2": " (person 2)"}.get(it["person"], "")
        what = "I read this and compare" if it["mode"] == "calculated" else "I type"
        extra = f" ({it['note']})" if it["note"] else ""
        lines.append(f"  - {it['label']}{who}, form code {it['code']}: {what} CHF {it['amount']}{extra}")
    lines += ["", "I look at each page of the form before I type, and I show you what I will enter on that page first.",
              "I will not press the final submit button, upload documents, or type any password or code.",
              "When everything is placed, please review the return and submit it yourself."]
    return "\n".join(lines)


def entry_guide_text(ctx: FillContext) -> str:
    """Click-by-click guide for a taxpayer who types the values personally. Grouped by paper form,
    in the order of the form's numbers; the online form decides the order of its own pages."""
    lines = [f"Entry guide for your {ctx.tax_year} online tax return",
             "Log in yourself and open your return. The online form decides the order of its pages, so follow the "
             "form and find each figure below where it belongs. Nothing here is typed by me.", ""]
    n = 0
    last = None
    for it in ctx.items.values():
        head = f"{it['form_name']} (paper form {it['form']})"
        if head != last:
            n += 1
            lines += [f"Part {n}: {head}"]
            last = head
        who = {"person_1": " (person 1)", "person_2": " (person 2)"}.get(it["person"], "")
        where = f" under '{it['section']}'" if it["section"] else ""
        if it["mode"] == "calculated":
            lines.append(f"  - Check that '{it['label']}'{who} (code {it['code']}){where} shows CHF {it['amount']}. "
                         "The form calculates it; do not type it.")
        else:
            lines.append(f"  - Click '{it['label']}'{who} (code {it['code']}){where} and type {it['amount']}.")
    lines += ["", "Compare each value on screen with this list before you go on. When every figure matches, review "
              "the whole return and press submit yourself."]
    return "\n".join(lines)


# ---- learned entries -------------------------------------------------------------

class LearnedMap:
    """Matches the taxpayer confirmed on the live form, kept in the taxpayer's own data folder."""

    def __init__(self, path: str | Path | None, tax_year: int):
        self.path = Path(path) if path else None
        self.tax_year = tax_year
        self.entries: list[dict[str, Any]] = []
        if self.path:
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(saved.get("entries"), list):
                    self.entries = [e for e in saved["entries"] if isinstance(e, dict) and e.get("key")]
            except (OSError, ValueError, AttributeError):
                pass

    def _current(self, e: Mapping[str, Any]) -> bool:
        return e.get("verified") is True and e.get("tax_year") == self.tax_year

    def lookup(self, page_title: str, label: str, code: str, heading: str = "", context: str = "") -> str | None:
        """A verified entry of this year, used directly. Page title, label, code, heading and nearby text
        must all agree. The caller only asks for a field that nothing else on the page looks identical to:
        a position in the page list never identifies a field."""
        t, l, c = norm(page_title), norm(label), norm_code(code)
        h, x = norm(heading), norm(context)
        for e in self.entries:
            if self._current(e) and norm(e.get("page_title")) == t and norm(e.get("label")) == l \
                    and norm_code(e.get("code")) == c and norm(e.get("heading")) == h and norm(e.get("context")) == x:
                return e["key"]
        return None

    def labels_for(self, key: str) -> list[str]:
        """Labels seen on the live form in any year: extra synonyms for matching."""
        return [e["label"] for e in self.entries if e.get("key") == key and e.get("label")]

    def learn(self, rows: list[Mapping[str, Any]], today: date) -> int:
        added = 0
        for r in rows:
            entry = {"key": r["key"], "page_title": r["page_title"], "path": r.get("path", ""), "label": r["label"],
                     "code": norm_code(r.get("code")), "heading": r.get("heading", ""),
                     "context": r.get("context", ""), "mode": r["mode"], "verified": True,
                     "tax_year": self.tax_year, "observed_on": today.isoformat()}
            same = [i for i, e in enumerate(self.entries)
                    if e.get("tax_year") == self.tax_year and e.get("key") == r["key"]
                    and norm(e.get("page_title")) == norm(r["page_title"]) and norm(e.get("label")) == norm(r["label"])
                    and norm(e.get("heading")) == norm(r.get("heading")) and norm(e.get("context")) == norm(r.get("context"))]
            if same:
                self.entries[same[0]] = entry
            else:
                self.entries.append(entry)
                added += 1
        if rows:
            self.save()
        return added

    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(self.path, json.dumps({"schema_version": LEARNED_VERSION, "entries": self.entries},
                                           indent=1, ensure_ascii=False))


# ---- matching --------------------------------------------------------------------

def _cands_for(f: Mapping[str, Any], ctx: FillContext) -> list[str]:
    """Keys in the whole known form that this observed field could be: code first, then label."""
    label, code = norm(f.get("label")), norm_code(f.get("code"))
    pool = list(ctx.universe.values())
    if code:
        found = [u for u in pool if norm_code(u["code"]) == code]
        if len(found) > 1:   # the same code exists on two paper forms: the label and the heading decide
            exact = [u for u in found if label in {norm(u["label"]), *map(norm, u["synonyms"])}]
            found = exact or found
        return [u["key"] for u in found]
    return [u["key"] for u in pool if label and label in {norm(u["label"]), *map(norm, u["synonyms"])}]


def _narrow(keys: list[str], f: Mapping[str, Any], page_title: str, ctx: FillContext) -> list[str]:
    """Use the heading (whose figure, which section) to tell candidates apart; never a guess."""
    if len(keys) < 2:
        return keys
    ctxt = " ".join([str(f.get("heading") or ""), str(f.get("context") or ""), str(f.get("label") or "")])
    who = _person_hint(ctxt)
    if who:
        by_person = [k for k in keys if ctx.universe[k]["person"] == who]
        if by_person:
            keys = by_person
    if len(keys) > 1:
        text = norm(" ".join([str(f.get("heading") or ""), str(f.get("context") or ""), page_title]))
        by_section = [k for k in keys if norm(ctx.universe[k]["section"]) and norm(ctx.universe[k]["section"]) in text]
        if len(by_section) == 1:
            keys = by_section
    return keys


def _current_text(f: Mapping[str, Any]) -> str:
    return str(f.get("value") if f.get("value") is not None else "").strip()


def _is_empty(text: str) -> bool:
    if not text:
        return True
    try:
        return ff.parse_amount(text) == 0
    except ff.FillError:
        return False


def clean_observation(obs: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(obs, Mapping) or not isinstance(obs.get("fields"), list):
        raise ff.FillError("the page report needs a list of fields")
    fields = []
    for n, raw in enumerate(obs["fields"]):
        if not isinstance(raw, Mapping) or not str(raw.get("label") or "").strip():
            raise ff.FillError(f"field {n + 1} in the page report has no label")
        fields.append({"ref": str(raw.get("ref") or f"f{n + 1}"), "label": str(raw["label"]).strip(),
                       "code": norm_code(raw.get("code")), "value": _current_text(raw),
                       "editable": raw.get("editable", True) is not False, "heading": str(raw.get("heading") or ""),
                       "context": str(raw.get("context") or "")})
    if len({f["ref"] for f in fields}) != len(fields):
        raise ff.FillError("the page report lists the same field reference twice")
    title = str(obs.get("page_title") or "").strip()
    path = str(obs.get("path") or "").strip()
    if not (title or path):
        raise ff.FillError("the page report needs the page title or the way to the page")
    return {"page_title": title, "path": path, "fields": fields}


def match_page(ctx: FillContext, obs: Mapping[str, Any], *, learned: LearnedMap | None = None,
               resolved: Mapping[str, Any] | None = None, placed: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Decide for every field on the page. Pure: nothing is typed and nothing is saved."""
    obs = clean_observation(obs)
    pid = page_id_of(obs)
    resolved, placed = dict(resolved or {}), dict(placed or {})
    fields = obs["fields"]
    ident = {f["ref"]: (norm(f["label"]), f["code"], norm(f["heading"]), norm(f["context"])) for f in fields}
    unique = {ref: sum(1 for i in ident.values() if i == mine) == 1 for ref, mine in ident.items()}
    cand: dict[str, list[str]] = {}
    direct: dict[str, str] = {}      # ref -> key, confirmed by the taxpayer or learned
    source: dict[str, str] = {}
    left: dict[str, str] = {}        # ref -> reason, decided not to use
    for f in fields:
        ref = f["ref"]
        if smap.CREDENTIAL_WORDS.search(f["label"]):
            left[ref] = "login or identity detail: never touched"
            continue
        rk = f"{pid}|{ref}"
        if rk in resolved:
            if resolved[rk]:
                direct[ref], source[ref] = resolved[rk], "taxpayer"
            else:
                left[ref] = "you told me to leave it"
            continue
        key = (learned.lookup(obs["page_title"] or obs["path"], f["label"], f["code"], f["heading"], f["context"])
               if learned and unique[ref] else None)
        if key and key in ctx.universe:
            direct[ref], source[ref] = key, "learned"
            continue
        cand[ref] = _narrow(_cands_for(f, ctx), f, obs["page_title"], ctx)
    claimed = set(direct.values())
    for ref in cand:     # a figure already settled elsewhere on this page is not up for grabs
        rest = [k for k in cand[ref] if k not in claimed]
        if cand[ref] and not rest:
            left[ref] = "this figure is already settled on another field of this page"
        cand[ref] = rest
    inverse: dict[str, list[str]] = {}
    for ref, keys in cand.items():
        for k in keys:
            inverse.setdefault(k, []).append(ref)
    by_ref = {f["ref"]: f for f in fields}
    rows: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    asked: set[Any] = set()

    def label_of(k: str) -> str:
        u = ctx.universe[k]
        who = {"person_1": ", person 1", "person_2": ", person 2"}.get(u["person"], "")
        return f"{u['label']} (form {u['form']}, code {u['code']}{who})"

    def row(ref: str, action: str, key: str | None = None, **extra: Any) -> None:
        f = by_ref[ref]
        r = {"ref": ref, "label": f["label"], "code": f["code"], "current": f["value"], "editable": f["editable"],
             "action": action, "key": key, "heading": f["heading"], "context": f["context"],
             "distinct": unique[ref], **extra}
        rows.append(r)

    for f in fields:
        ref = f["ref"]
        if ref in left:
            row(ref, "unexpected", reason=left[ref])
            continue
        key, how = (direct[ref], source[ref]) if ref in direct else (None, "")
        if key is None:
            keys = cand[ref]
            if not keys:
                row(ref, "unexpected", reason="not a field of the approved list")
                continue
            if len(keys) > 1:
                qid = ("field", ref)
                if qid not in asked:
                    asked.add(qid)
                    questions.append({"id": f"q{len(questions) + 1}", "kind": "field", "ref": ref,
                                      "text": f"The field '{f['label']}' could be more than one figure. Which one is it?",
                                      "options": [{"ref": ref, "key": k, "label": label_of(k)} for k in keys]})
                row(ref, "ambiguous", candidates=keys, reason="more than one figure could belong here")
                continue
            key = keys[0]
            rivals = inverse[key]
            if len(rivals) > 1:
                rivals = _narrow_rivals(rivals, key, by_ref, ctx)
            if len(rivals) > 1:
                qid = ("figure", key)
                if qid not in asked:
                    asked.add(qid)
                    questions.append({"id": f"q{len(questions) + 1}", "kind": "figure", "key": key, "refs": rivals,
                                      "text": f"{len(rivals)} fields on this page could hold '{label_of(key)}'. Which one is it?",
                                      "options": [{"ref": r, "key": key, "label": by_ref[r]["label"]
                                                   + (f" ({' / '.join(x for x in (by_ref[r]['heading'], by_ref[r]['context']) if x)})"
                                                        if by_ref[r]["heading"] or by_ref[r]["context"] else "")}
                                                  for r in rivals]})
                row(ref, "ambiguous", candidates=[key], reason="more than one field could hold this figure")
                continue
            if ref not in rivals:
                row(ref, "unexpected", reason="a similar field on this page fits the figure better")
                continue
        if key not in ctx.items:
            row(ref, "no_figure", key, reason="the form has this field but no approved figure was given for it")
            continue
        if key in placed and placed[key] != pid:
            row(ref, "unexpected", key, reason=f"this figure was already placed on page '{placed[key]}'")
            continue
        it = ctx.items[key]
        if not f["editable"] or it["mode"] == "calculated":
            shown = f["value"]
            agrees = None if _is_empty(shown) else ff._same_amount(ff.parse_amount(it["amount"]), shown, it["rounding"])
            row(ref, "leave_calculated", key, amount=it["amount"], agrees=agrees, matched_by=how or "code_or_label")
        else:
            replaces = "" if _is_empty(f["value"]) else f["value"]
            row(ref, "fill", key, amount=it["amount"], replaces=replaces, matched_by=how or "code_or_label")
    seen_keys = {r["key"] for r in rows if r["action"] in ("fill", "leave_calculated")}
    pairs = _swap_checks(rows, ctx)
    return {"page_id": pid, "page_title": obs["page_title"], "path": obs["path"], "fields": rows,
            "questions": questions[:1],   # one at a time: an answer can settle the next one "observation": obs,
            "not_on_page": [k for k in ctx.items if k not in seen_keys and k not in placed], "pairs": pairs}


def _swap_checks(rows: list[dict[str, Any]], ctx: FillContext) -> list[dict[str, Any]]:
    """Fields with the same label that take different approved figures. If the two were swapped the
    read-back would still show the right numbers, so the taxpayer sees both before anything is typed."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["action"] == "fill":
            groups.setdefault(norm(r["label"]), []).append(r)
    out = []
    for rs in groups.values():
        if len({r["key"] for r in rs}) > 1:
            out.append({"label": rs[0]["label"], "refs": [r["ref"] for r in rs],
                        "items": [{"ref": r["ref"], "key": r["key"], "amount": r["amount"], "heading": r["heading"],
                                   "context": r["context"], "code": ctx.items[r["key"]]["code"],
                                   "person": ctx.items[r["key"]]["person"]} for r in rs]})
    return out


def _narrow_rivals(refs: list[str], key: str, by_ref: Mapping[str, Any], ctx: FillContext) -> list[str]:
    who = ctx.universe[key]["person"]
    keep = [r for r in refs if _person_hint(" ".join([by_ref[r]["heading"], by_ref[r]["context"], by_ref[r]["label"]])) == who]
    return keep if keep else refs


def decisions_hash(decisions: Mapping[str, Any]) -> str:
    core = [[r["ref"], r["action"], r["key"], r.get("amount")] for r in decisions["fields"]]
    return hashlib.sha256(json.dumps([decisions["page_id"], core]).encode("utf-8")).hexdigest()


def preview_text(decisions: Mapping[str, Any], ctx: FillContext) -> str:
    """What will be typed on this page, in plain words. Shown before anything is typed."""
    lines = [f"Page: {decisions['page_title'] or decisions['path']}", "Here is what I will enter on this page:"]
    fills = [r for r in decisions["fields"] if r["action"] == "fill"]
    calc = [r for r in decisions["fields"] if r["action"] == "leave_calculated"]
    for r in fills:
        u = ctx.items[r["key"]]
        extra = f" (replaces {r['replaces']})" if r.get("replaces") else ""
        note = f" ({u['note']})" if u["note"] else ""
        lines.append(f"  - {r['label']}, form code {u['code']}: type CHF {r['amount']}{extra}{note}")
    if not fills:
        lines.append("  - nothing to type on this page")
    if calc:
        lines.append("The form calculates these. I only read them and compare:")
        for r in calc:
            lines.append(f"  - {r['label']}: should be CHF {r['amount']}")
    for pair in decisions.get("pairs", []):
        lines.append(f"Please check this pair. Two fields are both called '{pair['label']}':")
        for it in pair["items"]:
            where = " / ".join(x for x in (it["heading"], it["context"]) if x) or "no heading shown"
            who = {"person_1": "person 1's figure", "person_2": "person 2's figure"}.get(it["person"], "figure")
            lines.append(f"  - the field under '{where}' (code {it['code']}) gets {who}: CHF {it['amount']}")
    amb = [r for r in decisions["fields"] if r["action"] == "ambiguous"]
    if amb:
        lines.append("I need you to tell me which figure belongs to these fields, so I leave them for now:")
        lines += [f"  - {r['label']}" for r in amb]
    other = [r for r in decisions["fields"] if r["action"] in ("unexpected", "no_figure")]
    if other:
        lines.append("I leave these fields untouched:")
        lines += [f"  - {r['label']}" for r in other]
    lines.append("Afterwards I read every value back and compare it with your approved entry sheet.")
    return "\n".join(lines)


def question_text(q: Mapping[str, Any]) -> str:
    lines = [q["text"]]
    lines += [f"  {n}. {o['label']}" for n, o in enumerate(q["options"], 1)]
    lines.append(f"  {len(q['options']) + 1}. None of these: leave it for now")
    return "\n".join(lines)


# ---- read-back -------------------------------------------------------------------

def verify_page(ctx: FillContext, before: Mapping[str, Any], after_obs: Mapping[str, Any], *,
                learned: LearnedMap | None, resolved: Mapping[str, Any], placed: Mapping[str, str]) -> list[dict[str, Any]]:
    """Compare the page after typing with the approved figures. Any not-ok row means stop."""
    after = match_page(ctx, after_obs, learned=learned, resolved=resolved, placed=placed)
    rows = []
    got = {r["key"]: r for r in after["fields"] if r["action"] in ("fill", "leave_calculated")}
    for old in before["fields"]:
        if old["action"] not in ("fill", "leave_calculated"):
            continue
        it = ctx.items[old["key"]]
        now = got.get(old["key"])
        observed = None if now is None else now["current"]
        ok = observed is not None and ff._same_amount(ff.parse_amount(it["amount"]), observed, it["rounding"])
        rows.append({"field": old["key"], "label": it["label"], "code": it["code"], "expected": it["amount"],
                     "observed": observed, "ok": ok, "calculated": old["action"] == "leave_calculated"})
    was = {r["ref"]: r for r in before["fields"]}
    for r in after["fields"]:   # untouched editable fields must be unchanged
        b = was.get(r["ref"])
        if r["action"] in ("unexpected", "no_figure", "ambiguous") and r["editable"] and b is not None \
                and b["current"] != r["current"]:
            rows.append({"field": r["ref"], "label": r["label"], "code": r["code"],
                         "expected": f"unchanged ({b['current'] or 'empty'})", "observed": r["current"],
                         "ok": False, "calculated": False})
    return rows


def difference_text(results: list[Mapping[str, Any]]) -> str:
    bad = [r for r in results if not r["ok"]]
    lines = ["I stopped. The form calculated a value that is different from your approved figure. "
             "I did not change anything; this is a difference for you to resolve:"]
    for r in bad:
        shown = "nothing yet" if not r["observed"] else r["observed"]
        lines.append(f"  - {r['label']} (code {r['code']}): approved {r['expected']}, the form shows {shown}")
    lines.append("Please check the figures that feed this value, or tell me how you want to proceed.")
    return "\n".join(lines)


# ---- session (progress per page) ---------------------------------------------------

class MatchSession:
    """State of one fill, saved after every page. A different entry sheet starts over."""

    def __init__(self, ctx: FillContext, state_path: str | Path, learned: LearnedMap, *,
                 today: Callable[[], date] = date.today):
        self.ctx, self.path, self.learned, self.today = ctx, Path(state_path), learned, today
        self.pages: dict[str, dict[str, Any]] = {}
        self.placed: dict[str, str] = {}
        self.resolved: dict[str, Any] = {}
        self.notes: dict[str, str] = {}
        self.last_stop: dict[str, Any] | None = None
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if saved.get("run_id") == ctx.run_id and saved.get("sheet_sha256") == ctx.sheet_sha256:
                self.pages = dict(saved.get("pages", {}))
                self.placed = dict(saved.get("placed", {}))
                self.resolved = dict(saved.get("resolved", {}))
                self.notes = dict(saved.get("notes", {}))
                self.last_stop = saved.get("last_stop")
        except (OSError, ValueError, AttributeError):
            pass

    def save(self) -> None:
        write_atomic(self.path, json.dumps({"run_id": self.ctx.run_id, "sheet_sha256": self.ctx.sheet_sha256,
                                            "pages": self.pages, "placed": self.placed, "resolved": self.resolved,
                                            "notes": self.notes, "last_stop": self.last_stop}, indent=1,
                                           ensure_ascii=False))

    @property
    def done(self) -> list[str]:
        return [p for p, rec in self.pages.items() if rec.get("status") == "done"]

    def observe(self, obs: Mapping[str, Any]) -> dict[str, Any]:
        """Match the page and save it as 'previewed'. Typing is not allowed yet."""
        pid = page_id_of(clean_observation(obs))
        if self.pages.get(pid, {}).get("status") == "done":
            return {"page_id": pid, "already_done": True, "fields": [], "questions": [], "not_on_page": [],
                    "page_title": self.pages[pid]["title"], "path": self.pages[pid].get("path", "")}
        d = self.peek(obs)
        for r in d["fields"]:
            if r["action"] == "ambiguous":
                for k in r.get("candidates", []):
                    if k in self.ctx.items:
                        self.notes[k] = "not placed: the field could not be matched with certainty"
        self.pages[pid] = {"status": "previewed", "title": d["page_title"], "path": d["path"],
                           "decisions": decisions_hash(d), "before": d["fields"]}
        self.last_stop = None
        self.save()
        return d

    def peek(self, obs: Mapping[str, Any]) -> dict[str, Any]:
        """Match the page without changing the saved state (used to compare with what was previewed)."""
        d = match_page(self.ctx, obs, learned=self.learned, resolved=self.resolved, placed=self.placed)
        d["preview"] = preview_text(d, self.ctx)
        return d

    def answer(self, pid: str, question: Mapping[str, Any], option: int | None) -> None:
        """Record the taxpayer's answer to an ambiguity question (option is 0-based; None = leave it)."""
        if question["kind"] == "field":
            ref = question["ref"]
            self.resolved[f"{pid}|{ref}"] = None if option is None else question["options"][option]["key"]
        else:
            for r in question["refs"]:
                self.resolved[f"{pid}|{r}"] = None
            if option is not None:
                self.resolved[f"{pid}|{question['options'][option]['ref']}"] = question["key"]
        self.save()

    def confirm(self, pid: str, decisions: Mapping[str, Any], *, pairs_confirmed: bool = False) -> list[dict[str, Any]]:
        """The taxpayer said yes to the preview. Returns exactly what may be typed."""
        if decisions.get("pairs") and not pairs_confirmed:
            raise ff.FillStop("pair_not_confirmed", "Two fields on this page have the same name. I need your yes for "
                              "which figure goes into which one before I type anything.")
        rec = self.pages.get(pid)
        if rec is None or rec["status"] != "previewed" or rec["decisions"] != decisions_hash(decisions):
            raise ff.FillStop("not_previewed", "This page has not been shown to you in this form yet, so nothing is typed.")
        rec["status"] = "confirmed"
        rec["confirmed_on"] = self.today().isoformat()
        self.save()
        return [{"ref": r["ref"], "label": r["label"], "amount": r["amount"]}
                for r in decisions["fields"] if r["action"] == "fill"]

    def readback(self, obs_after: Mapping[str, Any]) -> dict[str, Any]:
        """Read-back after the page. Any mismatch stops; a clean page is marked done and learned."""
        clean = clean_observation(obs_after)
        pid = page_id_of(clean)
        rec = self.pages.get(pid)
        if rec is None or rec["status"] not in ("confirmed", "stopped"):
            raise ff.FillStop("not_previewed", "This page was not shown to you and confirmed, so I cannot check it.")
        before = {"page_id": pid, "fields": rec["before"]}
        results = verify_page(self.ctx, before, clean, learned=self.learned, resolved=self.resolved, placed=self.placed)
        ok = all(r["ok"] for r in results)
        if not ok:
            only_calc = all(r.get("calculated") for r in results if not r["ok"])
            kind = "difference" if only_calc else "mismatch"
            text = difference_text(results) if only_calc else ff.mismatch_text(results)
            rec["status"] = "stopped"
            self.last_stop = {"kind": kind, "message": text}
            for r in results:
                if not r["ok"] and r["field"] in self.ctx.items:
                    self.notes[r["field"]] = f"not placed: form shows {r['observed'] or 'nothing'}, approved {r['expected']}"
            self.save()
            return {"page_id": pid, "ok": False, "kind": kind, "results": results, "message": text}
        learn_rows = []
        for r in rec["before"]:
            if r["action"] in ("fill", "leave_calculated") and r["key"]:
                self.placed[r["key"]] = pid
                self.notes.pop(r["key"], None)
                if not r.get("distinct", True):
                    continue   # look-alikes are told apart by the taxpayer each time; a position is never learned
                learn_rows.append({"key": r["key"], "page_title": rec["title"] or rec["path"], "path": rec["path"],
                                   "label": r["label"], "code": r["code"],
                                   "heading": r["heading"], "context": r["context"],
                                   "mode": "calculated" if r["action"] == "leave_calculated" else "enter"})
        rec["status"] = "done"
        self.last_stop = None
        self.save()
        self.learned.learn(learn_rows, self.today())
        return {"page_id": pid, "ok": True, "kind": "ok", "results": results,
                "message": f"Page '{rec['title'] or rec['path']}' matches your approved entry sheet.",
                "learned": len(learn_rows)}

    def unplaced(self) -> list[dict[str, Any]]:
        """Every approved figure not yet placed, with the reason."""
        out = []
        for key, it in self.ctx.items.items():
            if key not in self.placed:
                out.append({"key": key, "label": it["label"], "form": it["form"], "code": it["code"],
                            "amount": it["amount"], "reason": self.notes.get(key, "not seen on any page yet")})
        return out

    def status(self) -> dict[str, Any]:
        return {"done": self.done, "placed": len(self.placed), "total": len(self.ctx.items),
                "unplaced": self.unplaced(), "last_stop": self.last_stop}


def unplaced_text(rows: list[Mapping[str, Any]]) -> str:
    if not rows:
        return "Every approved figure has been placed and checked."
    lines = [f"{len(rows)} approved figure(s) are not placed yet. Nothing was entered for them:"]
    for r in rows:
        lines.append(f"  - {r['label']}, form {r['form']} code {r['code']}: CHF {r['amount']} ({r['reason']})")
    return "\n".join(lines)


# ---- runner for a scripted or real assistant ---------------------------------------------

class Driver(Protocol):
    """What the runner may ask of the assistant's browser. There is deliberately no submit."""

    def next_page(self) -> bool: ...                       # open the next page the assistant wants to look at
    def read_page(self) -> dict[str, Any]: ...             # report the page: title, path, fields
    def set_value(self, ref: str, text: str) -> None: ...  # type into one reported field


@dataclass
class MatchResult:
    status: str                      # "completed" | "stopped"
    pages_done: list[str] = field(default_factory=list)
    stop: ff.FillStop | None = None
    unplaced: list[dict[str, Any]] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)

    @property
    def message(self) -> str:
        if self.stop is not None:
            return self.stop.message
        return unplaced_text(self.unplaced) if self.unplaced else \
            "All figures are placed and checked. Please review the return and submit it yourself."


class MatchingRunner:
    """Pages in whatever order the form offers them. ``confirm`` is the taxpayer's yes to a preview,
    ``ask`` the taxpayer's answer to an ambiguity question (a 0-based option, or None to leave it)."""

    def __init__(self, session: MatchSession, driver: Driver, *, confirm: Callable[[str], bool],
                 ask: Callable[[Mapping[str, Any]], int | None], confirm_pairs: Callable[[list], bool] | None = None,
                 confirm_mode: str = "each", max_pages: int = 100):
        if confirm_mode not in ("each", "all"):
            raise ff.FillError("confirm mode must be 'each' or 'all'")
        self.s, self.driver, self.confirm, self.ask = session, driver, confirm, ask
        self.confirm_mode, self.max_pages, self.confirm_pairs = confirm_mode, max_pages, confirm_pairs
        self.asked: list[str] = []

    def run(self) -> MatchResult:
        try:
            if self.confirm_mode == "all" and not self.confirm(fill_list_text(self.s.ctx)):
                raise ff.FillStop("not_confirmed", "You did not confirm, so nothing was entered.")
            for _ in range(self.max_pages):
                if not self.driver.next_page():
                    break
                self._page()
        except ff.FillStop as stop:
            self.s.last_stop = {"kind": stop.kind, "message": stop.message}
            self.s.save()
            return MatchResult("stopped", self.s.done, stop, self.s.unplaced(), self.asked,
                               stop.details if isinstance(stop.details, list) else [])
        return MatchResult("completed", self.s.done, None, self.s.unplaced(), self.asked)

    def _page(self) -> None:
        obs = self.driver.read_page()
        d = self.s.observe(obs)
        for _ in range(20):   # one question at a time: an answer can settle the next one
            if not d["questions"]:
                break
            q = d["questions"][0]
            self.asked.append(q["text"])
            self.s.answer(d["page_id"], q, self.ask(q))
            d = self.s.observe(obs)
        if d["questions"]:
            raise ff.FillStop("ambiguous", "I could not settle which fields on this page are which, so I stopped.")
        if d.get("already_done"):
            return
        has_work = any(r["action"] in ("fill", "leave_calculated") for r in d["fields"])
        if not has_work:
            return
        if self.confirm_mode == "each" and not self.confirm(d["preview"]):
            raise ff.FillStop("not_confirmed", f"You did not confirm page '{d['page_title'] or d['path']}', so I stopped.")
        pairs_ok = False
        if d["pairs"]:
            pairs_ok = bool(self.confirm_pairs and self.confirm_pairs(d["pairs"]))
            if not pairs_ok:
                raise ff.FillStop("pair_not_confirmed", "You did not confirm which figure goes into which of the fields "
                                  "with the same name, so nothing was typed on this page.")
        for item in self.s.confirm(d["page_id"], d, pairs_confirmed=pairs_ok):
            self.driver.set_value(item["ref"], item["amount"])
        out = self.s.readback(self.driver.read_page())
        if not out["ok"]:
            raise ff.FillStop(out["kind"], out["message"], out["results"])


# ---- command line (for the assistant) ----------------------------------------------------

def _load(args: Mapping[str, Any]) -> tuple[FillContext, MatchSession, LearnedMap]:
    from tools.pipeline_state import load_pipeline
    from tools.run_session import RunSession
    if not args.get("--state-dir"):
        raise ff.FillError("--state-dir is required")
    session = RunSession.resume(load_pipeline(ROOT / "orchestration/pipeline.json"), args["--state-dir"])
    sheet = ff.check_approval(session, ff.approved_artifacts(session), args.get("--sheet-name") or ff.SHEET_NAME)
    data = smap.load(year=int(args["--year"]) if args.get("--year") else session.run.tax_year, overlay=args.get("--overlay"))
    data_dir = Path(args["--data-dir"]) if args.get("--data-dir") else default_data_dir()
    learned = LearnedMap(data_dir / LEARNED_NAME, sheet.tax_year)
    ctx = build_fill_list(sheet, data, learned)
    return ctx, MatchSession(ctx, Path(args["--state-dir"]) / PAGES_NAME, learned), learned


def _read_json(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ff.FillError(f"cannot read {path}: {exc}") from exc


COMMANDS = ("fill-list", "match", "answer", "confirm-page", "check-page", "unplaced", "guide")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in COMMANDS:
        print("usage: form_matching.py fill-list|match|answer|confirm-page|check-page|unplaced|guide --state-dir DIR "
              "[--data-dir DIR] [--page FILE] [--question ID --option N|none] [--pairs-confirmed yes]")
        return 2
    command, rest = args[0], args[1:]
    opts: dict[str, Any] = {}
    it = iter(rest)
    for a in it:
        if a.startswith("--"):
            opts[a] = next(it, None)
    try:
        ctx, session, _ = _load(opts)
        if command == "fill-list":
            print(json.dumps(ctx.as_json(), indent=1, ensure_ascii=False) if opts.get("--format") == "json"
                  else fill_list_text(ctx))
        elif command == "guide":
            print(entry_guide_text(ctx))
        elif command == "unplaced":
            print(unplaced_text(session.unplaced()))
        else:
            if not opts.get("--page"):
                raise ff.FillError(f"{command} needs --page FILE (the page report as JSON)")
            obs = _read_json(opts["--page"])
            if command == "match":
                d = session.observe(obs)
                if d.get("already_done"):
                    print(json.dumps({"page_id": d["page_id"], "already_done": True}, indent=1))
                else:
                    out = {k: d[k] for k in ("page_id", "page_title", "path", "fields", "questions", "not_on_page", "pairs")}
                    out["preview"] = d["preview"]
                    out["questions_text"] = [question_text(q) for q in d["questions"]]
                    print(json.dumps(out, indent=1, ensure_ascii=False))
            elif command == "answer":
                d = session.peek(obs)
                q = next((q for q in d["questions"] if q["id"] == opts.get("--question")), None)
                if q is None:
                    raise ff.FillError("no such question on this page")
                choice = opts.get("--option")
                option = None if choice in (None, "none") else int(choice) - 1
                if option is not None and not 0 <= option < len(q["options"]):
                    raise ff.FillError("that option does not exist")
                session.answer(d["page_id"], q, option)
                print("Noted. Run match again for this page.")
            elif command == "confirm-page":
                d = session.peek(obs)
                print(json.dumps({"page_id": d["page_id"], "type": session.confirm(
                    d["page_id"], d, pairs_confirmed=opts.get("--pairs-confirmed") == "yes")},
                                 indent=1, ensure_ascii=False))
            else:
                out = session.readback(obs)
                print(out["message"])
                if not out["ok"]:
                    return 1
    except ff.FillStop as stop:
        print(stop.message)
        return 1
    except (ff.FillError, OSError, ValueError, smap.ScreenMapError) as exc:
        print(f"Cannot continue: {exc}")
        return 1
    except Exception as exc:  # approval and state errors from the pipeline
        if exc.__class__.__name__ == "PipelineError":
            print(f"Cannot continue: {exc}")
            return 1
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
