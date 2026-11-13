"""Print the pinned source list, or explicitly download missing official PDFs.

No requests are sent without --download. Inherited proxy and CA settings are
used. Mismatched files are never silently overwritten, and a fetch does not
constitute semantic or independent review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, build_opener

ALLOWED_HOSTS = frozenset({"www.zh.ch", "www.ictax.admin.ch", "steuerbuch.so.ch"})


def allowed(url: str) -> bool:
    parts = urlparse(url)
    return parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS and not parts.username and not parts.password


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise URLError("redirect outside allowed official HTTPS hosts")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="List pinned source PDFs; --download explicitly fetches missing files.")
    parser.add_argument("--source-lock", default=None, help="Source lock file (default: rules/<year>/source-lock-<year>.json; with no --year, the only pack)")
    parser.add_argument("--year", type=int, default=None, help="Tax year; the lock must declare it (default: the lock's own tax_year)")
    parser.add_argument("--source-dir", default="documents/official")
    parser.add_argument("--download", action="store_true", help="Allow HTTPS downloads for missing source files")
    args = parser.parse_args()
    try:
        lock_path = args.source_lock
        if lock_path is None:
            found = sorted(Path("rules").glob("[0-9][0-9][0-9][0-9]/source-lock-[0-9][0-9][0-9][0-9].json")) if args.year is None else [Path(f"rules/{args.year}/source-lock-{args.year}.json")]
            if len(found) != 1:
                raise ValueError("pass --year or --source-lock: no single default source lock")
            lock_path = found[0]
        lock = json.loads(Path(lock_path).read_text(encoding="utf8"), object_pairs_hook=unique_pairs)
        lock_year = lock.get("tax_year")
        if type(lock_year) is not int or (args.year is not None and lock_year != args.year) or not isinstance(lock.get("documents"), dict):
            raise ValueError("invalid source lock or year")
        documents = lock["documents"]
        dest = Path(args.source_dir)
        for key, doc in documents.items():
            name, url, sha, size = doc["cache_filename"], doc["url"], doc["sha256"], doc["size_bytes"]
            if (not isinstance(name, str) or Path(name).name != name or not allowed(url)
                or not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha)
                or type(size) is not int or size <= 0 or size > 32 * 1024 * 1024):
                raise ValueError(f"invalid source entry {key}")
            print(f"{key}: {name} sha256={sha}")
            if not args.download:
                continue
            path = dest / name
            if path.exists():
                data = path.read_bytes()
                if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                    raise ValueError(f"existing file has different bytes: {path}; preserve or move it before retrying")
                print("  existing bytes match; skipped")
                continue
            dest.mkdir(parents=True, exist_ok=True)
            opener = build_opener(OfficialRedirects())
            with opener.open(url, timeout=60) as response:
                if not allowed(response.geturl()):
                    raise ValueError(f"unexpected download destination for {key}")
                data = response.read(size + 1)
            if len(data) != size or not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != sha:
                raise ValueError(f"downloaded bytes do not match pinned PDF for {key}")
            temp_name = None
            try:
                with tempfile.NamedTemporaryFile(dir=dest, prefix=".official-source-", delete=False) as tmp:
                    temp_name = tmp.name
                    tmp.write(data)
                if path.exists():
                    raise ValueError(f"destination appeared during download: {path}")
                os.replace(temp_name, path)
                temp_name = None
            finally:
                if temp_name:
                    Path(temp_name).unlink(missing_ok=True)
            print("  downloaded and hash matched; review remains pending")
        if not args.download:
            print("Dry run only: no network requests were sent. Add --download to fetch missing files.")
        return 0
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError, URLError) as exc:
        parser.exit(2, f"Official source fetch blocked: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
