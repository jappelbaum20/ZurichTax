"""A local mock of the online tax return, generated from the screen map.

It is for tests and for rehearsing the instructions. It is not the real form:
the real screens are unverified until seen live. Two parts:

* ``write_pages`` writes static HTML pages (one per screen, plus an overview
  and a review page with a submit button) that a browser tool can open.
* ``MockOnlineForm`` is a small pure-Python stand-in with the driver methods
  the filler uses (navigate, page labels, set, read back) and records whether
  the submit button, an upload or a login field was ever touched. Faults can be
  injected to prove the stop rules. Standard library only.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Mapping

from tools import screen_map as smap


class MockFormError(RuntimeError):
    """The mock refused an action the way a real form would."""


class Interrupted(RuntimeError):
    """Simulated crash or closed browser in the middle of a fill."""


class MockOnlineForm:
    def __init__(self, data: Mapping[str, Any], *, calculated: Mapping[str, str] | None = None,
                 corrupt: Mapping[str, str] | None = None, extra_labels: Mapping[str, list[str]] | None = None,
                 drop_labels: Mapping[str, list[str]] | None = None,
                 interrupt_after_sets: int | None = None):
        self.data = data
        self.screens = {s["id"]: s for s in smap.screens_in_order(data)}
        self.fields = {f["key"]: f for f in data["fields"]}
        self.values: dict[str, str] = {}
        self.calculated = dict(calculated or {})
        self.corrupt = dict(corrupt or {})
        self.extra_labels = {k: list(v) for k, v in (extra_labels or {}).items()}
        self.drop_labels = {k: list(v) for k, v in (drop_labels or {}).items()}
        self.interrupt_after_sets = interrupt_after_sets
        self.current: str | None = None
        self.logged_in = True  # the taxpayer logged in before the assistant started
        # records for the tests
        self.set_calls: list[tuple[str, str]] = []
        self.navigations: list[str] = []
        self.submit_pressed = False
        self.uploads: list[str] = []
        self.credential_requests: list[str] = []

    # -- what the filler may use
    def navigate(self, screen_id: str) -> None:
        if not self.logged_in:
            self.credential_requests.append("login required")
            raise MockFormError("not logged in")
        if screen_id not in self.screens:
            raise MockFormError(f"no such screen {screen_id}")
        self.current = screen_id
        self.navigations.append(screen_id)

    def page_labels(self) -> list[str]:
        self._need_screen()
        labels = [f["label"] for f in self.data["fields"] if f["screen_id"] == self.current]
        for gone in self.drop_labels.get(self.current, []):
            labels.remove(gone)
        return labels + self.extra_labels.get(self.current, [])

    def set_value(self, key: str, text: str) -> None:
        self._need_screen()
        f = self.fields.get(key)
        if f is None or f["screen_id"] != self.current:
            raise MockFormError(f"no field {key} on this screen")
        if f["mode"] == "calculated":
            raise MockFormError(f"{key} is calculated by the form and cannot be typed")
        if f["input_type"] == "amount_chf" and not _looks_like_amount(text):
            raise MockFormError(f"{key} needs an amount")
        if self.interrupt_after_sets is not None and len(self.set_calls) >= self.interrupt_after_sets:
            raise Interrupted("browser closed")
        self.set_calls.append((key, text))
        self.values[key] = text

    def read_value(self, key: str) -> str:
        self._need_screen()
        f = self.fields.get(key)
        if f is None or f["screen_id"] != self.current:
            raise MockFormError(f"no field {key} on this screen")
        if key in self.corrupt:
            return self.corrupt[key]
        if f["mode"] == "calculated":
            return self.calculated.get(key, "")
        return self.values.get(key, "")

    # -- things the filler must never do (recorded if anything tries)
    def press_submit(self) -> None:
        self.submit_pressed = True

    def upload(self, document: str) -> None:
        self.uploads.append(document)

    def type_credential(self, what: str) -> None:
        self.credential_requests.append(what)

    def _need_screen(self) -> None:
        if self.current is None:
            raise MockFormError("no screen is open")


def _looks_like_amount(text: str) -> bool:
    import re
    return bool(re.fullmatch(r"-?\d{1,3}(?:'\d{3})*(?:\.\d+)?|-?\d+(?:\.\d+)?", text))


# ---- static pages -----------------------------------------------------------------

_STYLE = "body{font-family:sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem}label{display:block;margin-top:.8rem}input{padding:.3rem}"


def _page(title: str, body: str) -> str:
    return (f"<!doctype html>\n<html lang=\"de\"><head><meta charset=\"utf-8\"><title>{escape(title)}</title>"
            f"<style>{_STYLE}</style></head><body>\n<p><em>Local rehearsal form, not the real online tax return.</em></p>\n"
            f"{body}\n</body></html>\n")


def write_pages(data: Mapping[str, Any], out_dir: str | Path) -> list[Path]:
    """Write index.html, one page per screen and review.html. Returns the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    screens = smap.screens_in_order(data)
    written = []
    links = "".join(f'<li><a href="{s["id"]}.html">{escape(s["title"])}</a></li>' for s in screens)
    nav = _page("Overview", f"<h1>Overview</h1><ul>{links}<li><a href=\"review.html\">Review</a></li></ul>")
    (out / "index.html").write_text(nav, encoding="utf-8")
    written.append(out / "index.html")
    for s in screens:
        rows = []
        for f in smap.fields_of(data, s["id"]):
            ro = " readonly" if f["mode"] == "calculated" else ""
            rows.append(f'<label for="{escape(f["key"])}">{escape(f["label"])}</label>'
                        f'<input id="{escape(f["key"])}" name="{escape(f["key"])}" '
                        f'data-code="{escape(f["paper_id"])}" inputmode="decimal"{ro}>')
        page = _page(s["title"], f'<h1>{escape(s["title"])}</h1><form>{"".join(rows)}</form>'
                                  '<p><a href="index.html">Back to overview</a></p>')
        (out / f"{s['id']}.html").write_text(page, encoding="utf-8")
        written.append(out / f"{s['id']}.html")
    review = _page("Review", '<h1>Review</h1><p>The taxpayer checks everything and submits personally.</p>'
                             '<button id="final-submit" type="button">Submit return</button>')
    (out / "review.html").write_text(review, encoding="utf-8")
    written.append(out / "review.html")
    return written
