"""Atomic text writes: a reader sees the old file or the new file, never half."""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path


def write_atomic(path: str | Path, text: str) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(10):  # Windows can briefly lock the target (scanner, indexer)
            try:
                os.replace(temp, target)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except OSError:
                pass
