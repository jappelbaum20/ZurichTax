"""Check that source-enabled upload files contain only exact pinned bytes."""
import hashlib
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from tools.package_sources import add_sources


class SourcePackageTests(unittest.TestCase):
    def test_only_pinned_files_are_packaged_and_changed_bytes_fail(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            data = b"Official test fixture."
            doc = {"cache_filename": "guide.txt", "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}
            (cache / "guide.txt").write_bytes(data)
            (cache / "unlisted.txt").write_bytes(b"unlisted fixture")
            with ZipFile(BytesIO(), "w") as skill, ZipFile(BytesIO(), "w") as sources:
                add_sources(skill, sources, cache, {"GUIDE": doc})
                self.assertEqual(sources.namelist(), ["documents/official/guide.txt"])
                self.assertEqual(skill.namelist(), ["zurich-tax-skill/documents/official/guide.txt"])
                self.assertEqual(skill.read(skill.namelist()[0]), data)
                (cache / "guide.txt").write_bytes(b"x" * len(data))
                with self.assertRaisesRegex(ValueError, "differs from the reviewed source"):
                    add_sources(skill, sources, cache, {"GUIDE": doc})
