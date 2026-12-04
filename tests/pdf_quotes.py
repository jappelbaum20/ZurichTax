"""Check a literal citation against Poppler's two text layouts of the same page."""

from functools import lru_cache
from pathlib import Path
import re
import subprocess
import unicodedata


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("‘", "'")
    text = re.sub(r"\u00ad\s*|-\s*\n\s*", "", text)
    return " ".join(text.split())


@lru_cache(maxsize=128)
def page_text(path: Path, page: int, layout: str) -> str:
    result = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-f", str(page), "-l", str(page), layout, str(path), "-"],
        stdout=subprocess.PIPE, check=True,
    )
    return normalize(result.stdout.decode("utf-8"))


def page_contains(path: Path, page: int, quote: str) -> bool:
    # Raw order preserves many table rows. Layout mode can recover printed word spacing.
    target = normalize(quote)
    return bool(target) and any(target in page_text(path, page, mode) for mode in ("-raw", "-layout"))
