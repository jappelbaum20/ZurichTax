"""Add only the selected year pack's byte-verified public files to release archives."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from tools.fetch_official_sources import pack_documents
from tools.year_pack import load_pack


def add_sources(skill: ZipFile, sources: ZipFile, cache: Path, documents: dict) -> None:
    for doc in documents.values():
        name = doc["cache_filename"]
        if Path(name).name != name or name in {"", ".", ".."} or "\\" in name:
            raise ValueError(f"invalid source filename: {name!r}")
        data = (cache / name).read_bytes()
        if len(data) != doc["size_bytes"] or hashlib.sha256(data).hexdigest() != doc["sha256"]:
            raise ValueError(f"{name} differs from the reviewed source")
        path = f"documents/official/{name}"
        for archive, member in ((sources, path), (skill, "zurich-tax-skill/" + path)):
            archive.writestr(ZipInfo(member), data, compress_type=ZIP_DEFLATED)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("year", type=int)
    parser.add_argument("skill", type=Path, help="temporary skill ZIP produced by git archive")
    parser.add_argument("sources", type=Path, help="temporary ZIP for the public source cache")
    parser.add_argument("cache", type=Path)
    args = parser.parse_args()
    documents = pack_documents(load_pack(args.year))
    with ZipFile(args.skill, "a") as skill, ZipFile(args.sources, "w") as sources:
        add_sources(skill, sources, args.cache, documents)
    print(f"Included {len(documents)} verified public sources for {args.year}.")


if __name__ == "__main__":
    main()
