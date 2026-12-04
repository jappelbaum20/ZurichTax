"""The two install routes must deliver identical skill resources."""
import json
import tempfile
import unittest
from pathlib import Path
from subprocess import check_output
from zipfile import ZipFile, ZipInfo

from tools.package_plugin import build_plugin


class PluginPackageTests(unittest.TestCase):
    def test_skill_descriptions_fit_claude_upload_and_match(self):
        root = Path(__file__).resolve().parents[1]
        descriptions = []
        for file in ("SKILL.md", "skills/zurich-tax-skill/SKILL.md"):
            lines = (root / file).read_text(encoding="utf-8").splitlines()
            description = next(line.removeprefix("description: ") for line in lines if line.startswith("description: "))
            self.assertTrue(0 < len(description) <= 200, file)
            descriptions.append(description)
        self.assertEqual(*descriptions)

    def test_release_plugin_wraps_the_complete_skill_and_versioned_manifests(self):
        revision = check_output(["git", "rev-parse", "HEAD"]).strip()
        with tempfile.TemporaryDirectory() as tmp:
            skill, plugin = (Path(tmp) / name for name in ("skill.zip", "plugin.zip"))
            entry = "zurich-tax-skill/SKILL.md"
            source = "zurich-tax-skill/documents/official/example.txt"
            with ZipFile(skill, "w") as archive:
                archive.comment = revision
                directory = ZipInfo("zurich-tax-skill/")
                directory.create_system = 0
                directory.external_attr = 0x10
                archive.writestr(directory, b"")
                archive.writestr(entry, "test skill")
                archive.writestr(source, "test public source")
            versions = set()
            for host, manifests in (
                ("claude", {".claude-plugin/plugin.json"}),
                ("chatgpt", {"plugin.json", ".codex-plugin/plugin.json"}),
            ):
                with self.subTest(host=host):
                    build_plugin(skill, plugin, host)
                    with ZipFile(plugin) as archive:
                        self.assertEqual(revision, archive.comment)
                        wrapped = archive.getinfo("skills/zurich-tax-skill/")
                        self.assertEqual(directory.create_system, wrapped.create_system)
                        self.assertEqual(directory.external_attr, wrapped.external_attr)
                        self.assertEqual(archive.read("skills/" + entry), b"test skill")
                        self.assertEqual(archive.read("skills/" + source), b"test public source")
                        self.assertEqual(manifests, {n for n in archive.namelist() if n.endswith("plugin.json")})
                        for path in manifests:
                            manifest = json.loads(archive.read(path))
                            self.assertEqual("zurich-tax", manifest["name"])
                            versions.add(manifest["version"])
            self.assertEqual(1, len(versions))
