"""Where the external tools the tests need can be found (standard library only)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def find_sh() -> str | None:
    """A POSIX ``sh``: on PATH, or the one Git for Windows ships (next to ``git.exe``, or from ``git --exec-path``).

    ``bash.exe`` in the Windows apps folder is only a launcher for another system, so it is not used."""
    found = shutil.which("sh")
    if found:
        return found
    roots = []
    git = shutil.which("git")
    if git:
        roots.append(Path(git).resolve().parent.parent)            # ...\Git\cmd\git.exe -> ...\Git
    try:
        exec_path = subprocess.run(["git", "--exec-path"], capture_output=True, text=True, timeout=20).stdout.strip()
        if exec_path:
            roots.append(Path(exec_path).resolve().parents[2])      # ...\Git\mingw64\libexec\git-core -> ...\Git
    except (OSError, subprocess.SubprocessError, IndexError):
        pass
    for root in roots:
        for relative in ("usr/bin/sh.exe", "bin/sh.exe", "usr/bin/sh", "bin/sh"):
            candidate = root / relative
            if candidate.is_file():
                return str(candidate)
    return None


SH = find_sh()
