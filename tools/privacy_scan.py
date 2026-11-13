#!/usr/bin/env python3
"""Check staged Git blobs and paths for common sensitive data.

This heuristic is an additional guardrail, not an anonymization guarantee.
It never prints matched values. No external Python packages are required.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata
from collections import defaultdict


MAX_BLOB_BYTES = 10 * 1024 * 1024
PRIVATE_DIRECTORIES = {"profile", "documents", "output", "private", "personal"}
PRIVATE_EXTENSIONS = {
    ".pdf", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".xlsm", ".odt",
    ".ods", ".ppt", ".pptx", ".eml", ".msg", ".tar", ".gz", ".rar",
    ".7z", ".db", ".sqlite", ".p12", ".pfx", ".pem", ".key",
}

# OCR can insert a blank line inside an identifier. Permit at most two line
# breaks at one separator; page/paragraph markers remain hard boundaries.
IDENTIFIER_SEPARATOR = r"[ -]{0,4}(?:\n[ -]{0,4}){0,2}"
AHV_SEPARATOR = r"[ .-]{0,4}(?:\n[ .-]{0,4}){0,2}"
IDENTIFIER_BOUNDARY = r"[^\W_]"  # Unicode alphanumeric, excluding underscore.

# Lengths identify plausible country-specific prefixes. Longer candidates are
# blocked as well: malformed identifiers may still be private. Checksums are
# deliberately not required. Compact, space- and hyphen-separated forms match.
IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20,
    "BE": 16, "BG": 22, "BH": 22, "BI": 16, "BR": 29, "BY": 28,
    "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DJ": 27,
    "DK": 18, "DO": 28, "EE": 20, "EG": 29, "ES": 24, "FI": 18,
    "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18,
    "GR": 27, "GT": 28, "HR": 21, "HU": 28, "IE": 22, "IL": 23,
    "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KZ": 20, "KW": 30,
    "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21,
    "LY": 25, "MC": 27, "MD": 24, "ME": 22, "MK": 19, "MN": 20,
    "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15, "OM": 23,
    "PK": 24, "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24,
    "RS": 22, "RU": 33, "SA": 24, "SC": 31, "SD": 18, "SE": 24,
    "SI": 19, "SK": 24, "SM": 27, "SO": 23, "ST": 25, "SV": 28,
    "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24,
    "XK": 20,
}


def make_iban_patterns() -> list[re.Pattern[str]]:
    by_length: dict[int, list[str]] = defaultdict(list)
    for country, length in IBAN_LENGTHS.items():
        by_length[length].append(country)
    return [
        re.compile(
            r"(?<!" + IDENTIFIER_BOUNDARY + r")(?:" + "|".join(countries) + r")"
            + IDENTIFIER_SEPARATOR + r"\d" + IDENTIFIER_SEPARATOR + r"\d(?:"
            + IDENTIFIER_SEPARATOR + r"[A-Za-z0-9]){" + str(length - 4)
            + r"}",
            re.IGNORECASE,
        )
        for length, countries in by_length.items()
    ]


IBAN_PATTERNS = make_iban_patterns()
SHA256_PATTERN = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{64}(?![0-9A-Za-z])")
AHV_PATTERN = re.compile(
    r"(?<!\d)7" + AHV_SEPARATOR + r"5" + AHV_SEPARATOR + r"6"
    + (AHV_SEPARATOR + r"\d") * 10 + r"(?!\d)"
)
EMAIL_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z0-9.!#$%&'*+/=?^_`{|}~-])"
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@\n{0,2}"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\n{0,2}\.\n{0,2}[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+"
)
# In the OCR email view, a marker preserves the distinction between an
# unusual Unicode space within a label and an ordinary word-separating space.
EMAIL_GAP = r"[ \x01]{0,2}(?:\n[ \x01]{0,2}){0,2}"
EMAIL_ATOM = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-](?:\x01?[A-Za-z0-9!#$%&'*+/=?^_`{|}~-])*"
EMAIL_LABEL = r"[A-Za-z0-9](?:(?:\x01?[A-Za-z0-9-]){0,61}\x01?[A-Za-z0-9])?"
OCR_EMAIL_PATTERN = re.compile(
    r"(?i)(?<![A-Za-z0-9.!#$%&'*+/=?^_`{|}~-])"
    + EMAIL_ATOM + r"(?:" + EMAIL_GAP + r"\.+" + EMAIL_GAP + EMAIL_ATOM + r")*"
    + EMAIL_GAP + r"@" + EMAIL_GAP + EMAIL_LABEL
    + r"(?:" + EMAIL_GAP + r"\." + EMAIL_GAP + EMAIL_LABEL + r")+"
)
# Account numbers cannot be reliably recognized by digits alone. Flag 4–17
# digits when associated with an account/acct label, plus routing numbers.
LABEL_DELIMITER = r"[ \t\"']*(?:[:#=][ \t\"']*){0,3}(?:\n[ \t\"']*){0,2}"
ACCOUNT_PATTERN = re.compile(
    r"(?i)\b(?:u\.?s\.?[ \t_-]*)?(?:bank[ \t_-]*)?"
    r"(?:account|acct)(?:[ \t_-]{0,4}(?:\n[ \t_-]{0,4}){0,2}(?:number|no\.?|num))?"
    + LABEL_DELIMITER + r"(?:\d"
    + IDENTIFIER_SEPARATOR + r"){3,16}\d(?!\d)"
)
ROUTING_PATTERN = re.compile(
    r"(?i)\b(?:routing|aba)(?:[ \t_-]{0,4}(?:\n[ \t_-]{0,4}){0,2}(?:number|no\.?|num))?"
    + LABEL_DELIMITER + r"\d(?:"
    + IDENTIFIER_SEPARATOR + r"\d){8}(?!\d)"
)


def normalize_identifier_whitespace(text: str) -> str:
    """Normalize OCR spacing while preserving line and paragraph boundaries."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    normalized = []
    for char in text:
        if char in {"\f", "\u2029"}:
            # Explicit page and paragraph separators are hard boundaries.
            normalized.append("\0")
        elif char in {"\u2028", "\u0085", "\v"}:
            normalized.append("\n")
        elif char == "\n":
            normalized.append(char)
        elif char.isspace() or unicodedata.category(char) in {"Zs", "Cf"}:
            normalized.append(" ")
        else:
            normalized.append(char)
    # Preserve runs of newlines, including whitespace-only lines.
    return re.sub(r" *\n *", "\n", re.sub(r" +", " ", "".join(normalized)))


def normalize_email_whitespace(text: str) -> str:
    """Retain bounded OCR gaps inside email labels without merging paragraphs."""
    marked = []
    for char in text:
        category = unicodedata.category(char)
        if category == "Cf" or (category == "Zs" and char != " "):
            marked.append("\x01")
        else:
            marked.append(char)
    return normalize_identifier_whitespace("".join(marked))


def identifier_kinds(text: str) -> set[str]:
    """Return categories only; never return the potentially private matches."""
    email_text = normalize_email_whitespace(text)
    text = normalize_identifier_whitespace(text)
    kinds = set()
    if AHV_PATTERN.search(text):
        kinds.add("AHV number")
    # A SHA-256 digest (64 hex digits) can start like an IBAN by chance (for example "ee52..."); it is not an identifier.
    iban_text = SHA256_PATTERN.sub(" ", text)
    for pattern in IBAN_PATTERNS:
        for match in pattern.finditer(iban_text):
            compact = re.sub(r"[ \t\n-]", "", match.group()).upper()
            # One intentionally invalid synthetic Swiss placeholder only;
            # reject a placeholder-shaped prefix followed by more account data.
            tail_continues = re.match(r"(?:[^\W_]|[ _-]+[^\W_]|[ _-]*(?:\n[ _-]*){1,2}[^\W_])", iban_text[match.end():])
            if compact != "CH00" + "0" * 17 or tail_continues:
                kinds.add("IBAN")
                break
    for pattern, candidate in ((EMAIL_PATTERN, text), (OCR_EMAIL_PATTERN, email_text)):
        for match in pattern.finditer(candidate):
            domain = re.sub(r"[ \n\x01]", "", match.group().rsplit("@", 1)[1]).lower()
            # One reserved domain is accepted for synthetic examples.
            tail_continues = re.match(r"[ \x01]*(?:\n[ \x01]*){0,2}\.[ \x01]*(?:\n[ \x01]*){0,2}[A-Za-z0-9]", candidate[match.end():])
            if domain != "example.invalid" or tail_continues:
                kinds.add("email address")
    if ACCOUNT_PATTERN.search(text) or ROUTING_PATTERN.search(text):
        kinds.add("US-style account or routing number")
    return kinds


def private_path_reason(path: str) -> str | None:
    parts = path.replace("\\", "/").split("/")
    lowered = [part.lower() for part in parts]
    if any(part in PRIVATE_DIRECTORIES for part in lowered[:-1]):
        return "private directory"
    if any("_private" in part for part in lowered):
        return "private-name pattern"
    name = lowered[-1]
    if any(name.endswith(extension) for extension in PRIVATE_EXTENSIONS):
        return "private file extension"
    return None


def git(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=True,
    ).stdout


def display_path(raw: bytes) -> str:
    path = os.fsdecode(raw)
    # Filenames can themselves contain identifiers. Do not echo those.
    return "<redacted path>" if identifier_kinds(path) else repr(path)


def scan_index() -> list[tuple[bytes, str]]:
    """Inspect index objects selected by the staged diff, never worktree files."""
    changed_raw = git(
        "diff", "--cached", "--no-ext-diff", "--name-only", "-z",
        "--diff-filter=ACMRTU", "--no-renames", "--",
    )
    changed = [path for path in changed_raw.split(b"\0") if path]
    entries: dict[bytes, tuple[str, str]] = {}
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, oid, stage = metadata.split(b" ")
        if stage == b"0":
            entries[path] = (mode.decode("ascii"), oid.decode("ascii"))

    findings: list[tuple[bytes, str]] = []
    for raw_path in changed:
        path = os.fsdecode(raw_path)
        for kind in sorted(identifier_kinds(path)):
            findings.append((raw_path, "sensitive identifier in path: " + kind))
        path_reason = private_path_reason(path)
        if path_reason:
            findings.append((raw_path, path_reason))

        entry = entries.get(raw_path)
        if not entry:
            findings.append((raw_path, "missing or unmerged staged blob"))
            continue
        mode, oid = entry
        if mode not in {"100644", "100755"}:
            findings.append((raw_path, "symlink, submodule or unsupported file mode"))
            continue
        if int(git("cat-file", "-s", oid).strip()) > MAX_BLOB_BYTES:
            findings.append((raw_path, "file exceeds size limit"))
            continue
        raw_blob = git("cat-file", "blob", oid)
        try:
            content = raw_blob.decode("utf-8")
        except UnicodeDecodeError:
            findings.append((raw_path, "binary or non-UTF-8 content"))
            continue
        if any(ord(char) < 32 and char not in "\t\n\r\f" for char in content):
            findings.append((raw_path, "binary or control-character content"))
            continue
        for kind in sorted(identifier_kinds(content)):
            findings.append((raw_path, kind))
    return findings


def main() -> int:
    try:
        # A Git error, including execution outside a repository, fails closed.
        repo_root = os.fsdecode(git("rev-parse", "--show-toplevel")).removesuffix("\n")
        os.chdir(repo_root)
        findings = scan_index()
    except (OSError, subprocess.CalledProcessError, ValueError):
        print("Privacy check could not inspect the Git index; commit blocked.", file=sys.stderr)
        return 2
    if findings:
        print("Privacy check blocked staged content:", file=sys.stderr)
        for path, kind in findings:
            print(f"  {display_path(path)}: {kind}", file=sys.stderr)
        print("Remove sensitive content from the index and review before committing.", file=sys.stderr)
        return 1
    print("Privacy check passed for staged content.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
