"""The two install routes must deliver identical skill resources."""
import json
import tempfile
import unittest
from pathlib import Path
from subprocess import check_output
from zipfile import ZipFile

from tools.package_plugin import build_plugin


class PluginPackageTests(unittest.TestCase):
    def test_release_plugin_wraps_the_complete_skill_and_versioned_manifests(self):
        revision = check_output(["git", "rev-parse", "HEAD"]).strip()
        with tempfile.TemporaryDirectory() as tmp:
            skill, plugin = (Path(tmp) / name for name in ("skill.zip", "plugin.zip"))
            entry = "zurich-tax-skill/SKILL.md"
            source = "zurich-tax-skill/documents/official/example.txt"
            with ZipFile(skill, "w") as archive:
                archive.comment = revision
                archive.writestr(entry, "test skill")
                archive.writestr(source, "test public source")
            build_plugin(skill, plugin)
            with ZipFile(plugin) as archive:
                self.assertEqual(revision, archive.comment)
                self.assertEqual(archive.read("skills/" + entry), b"test skill")
                self.assertEqual(archive.read("skills/" + source), b"test public source")
                versions = set()
                for path in ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
                    manifest = json.loads(archive.read(path))
                    self.assertEqual("zurich-tax", manifest["name"])
                    versions.add(manifest["version"])
                self.assertEqual(1, len(versions))
