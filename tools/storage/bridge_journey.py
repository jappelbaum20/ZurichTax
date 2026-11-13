"""Run a whole journey with Notion as the live store, one call at a time, through the bridge (standard library only).

``notion_bridge.run`` replays a *program* from its start. A journey cannot simply be replayed: each call changes local
state, and a repeat would repeat that change. This module makes one journey call a *turn* that can be replayed safely:

1. At the start of a turn the local profile folder (``home``) is copied to ``<queue_dir>/turn-start``.
2. The call runs with ``BridgeConnector(queue_dir)`` as the Notion connector. When it needs Notion, the request is
   queued and the call stops (``BridgeWaiting``).
3. The assistant performs the request with its own Notion tool and answers it (``notion_bridge.py result``).
4. The same turn is run again: the profile folder is put back to the copy, the journey is opened again and the call
   repeats. Answered requests are replayed from the log in the same order, so it reaches the request that is still open.
5. When the call finishes, the copy and the log are removed and its value is returned. The next call is a new turn.

So the taxpayer's whole journey (questions, documents, figures, choices, entry sheet, filing, archive) runs against the
real Notion, and nothing is repeated twice: every turn starts from the state the last finished turn left. Between
turns nothing is waiting, so a closed session resumes from the files. ``queue_dir`` must be outside ``home``.

The assistant's script for one turn::

    outcome = bridge_journey.run_turn(HOME, YEAR, QUEUE, "answer", "has_prior_return", True)
    # {"done": True, "value": ...}  or  {"done": False, "waiting_for": {"id": 3, "op": {...}, "how": {...}}}

While ``waiting_for`` is returned, the assistant performs the request, answers it with ``notion_bridge.py result`` and
calls ``run_turn`` again with the same method and arguments. Asking for a different call while a turn is open is
refused: finish the open one first (``open_turn`` tells which).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any, Callable, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.storage.atomic import write_atomic  # noqa: E402
from tools.storage.notion_backend import ConnectorError  # noqa: E402
from tools.storage.notion_bridge import BridgeConnector, BridgeError, BridgeWaiting  # noqa: E402

TURN_FILE = "turn.json"
SNAPSHOT = "turn-start"
SETUP_DONE = "vault-ready"


def _writable(function, path, _info) -> None:
    os.chmod(path, stat.S_IWRITE)            # an archived year is read-only; a turn may have to put it back
    function(path)


def _remove(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onerror=_writable)


def _call_key(method: str, args: tuple, kwargs: Mapping[str, Any]) -> str:
    text = json.dumps([method, list(args), dict(kwargs)], sort_keys=True, default=repr, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _finish(queue: Path, snapshot: Path, bridge: BridgeConnector) -> None:
    """The call is over (a value or an error): drop the copy and the log. The next call is a new turn."""
    _remove(snapshot)
    bridge.reset()
    (queue / TURN_FILE).unlink(missing_ok=True)


def open_turn(queue_dir: str | Path) -> dict[str, Any] | None:
    """The call whose turn is still open (it is waiting for an answer), or ``None``."""
    path = Path(queue_dir) / TURN_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def run_turn(home: str | Path, year: int, queue_dir: str | Path, method: str, *args: Any,
             open_kwargs: Mapping[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
    """Run ``Journey.<method>(*args, **kwargs)`` once through the bridge: ``{"done": True, "value": ...}`` or
    ``{"done": False, "waiting_for": request}``. ``open_kwargs`` go to ``Journey.open`` (consent on the first start,
    ``rules_root``, ``notion_options`` and so on); ``connector`` is always the bridge."""
    from tools.journey import Journey          # local import: the journey imports the storage package
    home, queue = Path(home).resolve(), Path(queue_dir).resolve()
    if home == queue or home in queue.parents or queue in home.parents:
        raise BridgeError("the queue folder must be outside the profile folder")
    queue.mkdir(parents=True, exist_ok=True)
    if method.startswith("_") or not callable(getattr(Journey, method, None)):
        raise BridgeError(f"'{method}' is not a journey call")
    key, snapshot, bridge = _call_key(method, args, kwargs), queue / SNAPSHOT, BridgeConnector(queue)
    current = open_turn(queue)
    if current is None:                                                  # a new turn: remember where it starts
        bridge.reset()
        _remove(snapshot)
        shutil.copytree(home, snapshot) if home.exists() else snapshot.mkdir()
        write_atomic(queue / TURN_FILE, json.dumps({"method": method, "key": key}))
    elif current["key"] != key:
        raise BridgeError(f"finish the open call first: '{current['method']}' is still waiting for Notion")
    elif bridge.log():                                                   # a replay: the folder goes back to the start
        _remove(home)
        shutil.copytree(snapshot, home)
    try:
        again = (queue / SETUP_DONE).exists()           # the vault was set up by an earlier finished call
        journey = Journey.open(home, year, **{**dict(open_kwargs or {}), "connector": bridge, "resume_vault": again})
        value = getattr(journey, method)(*args, **kwargs)
    except BridgeWaiting as waiting:
        return {"done": False, "waiting_for": waiting.request}
    except BaseException:                                # the call ended with an error, as it would without the bridge
        _finish(queue, snapshot, bridge)
        raise
    _finish(queue, snapshot, bridge)
    write_atomic(queue / SETUP_DONE, "1")
    return {"done": True, "value": value}


def drive_turn(home: str | Path, year: int, queue_dir: str | Path, method: str, *args: Any,
               answerer: Callable[[dict[str, Any]], dict[str, Any]], open_kwargs: Mapping[str, Any] | None = None,
               limit: int = 2000, **kwargs: Any) -> Any:
    """``run_turn`` until done, with a scripted assistant: ``answerer(operation)`` returns the answer or raises
    ``ConnectorError``. For tests; a real assistant answers each request with its own Notion tool."""
    for _ in range(limit):
        outcome = run_turn(home, year, queue_dir, method, *args, open_kwargs=open_kwargs, **kwargs)
        if outcome["done"]:
            return outcome["value"]
        request, bridge = outcome["waiting_for"], BridgeConnector(queue_dir)
        try:
            bridge.answer(request["id"], answerer(request["op"]))
        except ConnectorError as exc:
            bridge.answer(request["id"], error=str(exc))
    raise BridgeError("too many requests for one call")
