"""Packaging and privacy checks; these do not simulate provider sessions."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build_knowledge import (BundleError, OUTPUT_NAME, PUBLIC_CORE_FILES,
                             build_bundle, write_bundle)


class AdapterTests(unittest.TestCase):
    def test_chatgpt_instructions_fit_limit_and_reference_canonical_method(self):
        text = (ROOT / 'adapters/chatgpt/instructions.md').read_text(encoding='utf-8')
        self.assertLess(len(text), 8000)
        for phrase in ('AGENTS.md', '01, 06 and 08', 'personally', 'not tax advice'):
            self.assertIn(phrase.lower(), text.lower())

    def test_root_skill_has_required_frontmatter_and_repository_pointer(self):
        text = (ROOT / 'SKILL.md').read_text(encoding='utf-8')
        lines = text.splitlines()
        self.assertEqual(lines[0], '---')
        self.assertIn('name: zurich-tax-skill', lines)
        self.assertTrue(any(line.startswith('description: ') for line in lines))
        self.assertGreater(lines.count('---'), 1)
        self.assertIn('AGENTS.md', text)
        self.assertIn('personally', text.lower())

    def test_adapters_reference_method_and_accurate_validation_limits(self):
        paths = ('adapters/claude/README.md', 'adapters/chatgpt/knowledge-files.md',
                 'adapters/generic/system-prompt.md', 'adapters/generic/README.md')
        for path in paths:
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding='utf-8').lower()
                self.assertTrue('agents.md' in text or 'root readme' in text)
                self.assertTrue('review' in text)
        readme = (ROOT / 'README.md').read_text(encoding='utf-8') + (ROOT / 'docs/SETUP.md').read_text(encoding='utf-8')
        self.assertIn('python3 tools/fetch_official_sources.py --year 2025 --download', readme)
        self.assertIn('python3 tools/validate_sources.py --year 2025 --accept --review-receipt rules/2025/source-review-2025.json', readme)
        self.assertIn('pdfinfo', readme)
        self.assertIn('pdftotext', readme)

    def test_adapters_describe_the_v2_journey(self):
        for path in ('adapters/claude/README.md', 'adapters/chatgpt/instructions.md',
                     'adapters/generic/system-prompt.md', 'adapters/generic/README.md'):
            with self.subTest(path=path):
                text = (ROOT / path).read_text(encoding='utf-8')
                for phrase in ('journey', 'Where you left off', 'candidate', 'Notion'):
                    self.assertIn(phrase.lower(), text.lower())
                self.assertNotIn('limited 2025', text)
        for name in ('claude', 'chatgpt', 'generic'):
            for part in ('BROWSER.md', 'NOTION-SETUP.md'):
                with self.subTest(adapter=name, part=part):
                    text = (ROOT / 'adapters' / name / part).read_text(encoding='utf-8').lower()
                    self.assertTrue('continue my tax return' in text or 'candidate' in text)
        for path in ('AGENTS.md', 'SKILL.md'):
            text = (ROOT / path).read_text(encoding='utf-8')
            self.assertIn('tools/journey.py', text)
            self.assertNotIn('limited 2025 method', text)

    def test_readme_quick_start_is_one_page_with_a_short_disclaimer(self):
        lines = (ROOT / 'README.md').read_text(encoding='utf-8').splitlines()
        self.assertLessEqual(len(lines), 60)
        text = chr(10).join(lines)
        self.assertIn('not tax advice', text.lower())
        tail = text.lower().split('## disclaimer')[1]
        self.assertLessEqual(len(tail.split()), 60)

    def test_the_checks_are_described_as_what_they_are(self):
        agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('Deterministic code checks', agents)
        self.assertIn('not an independent review', agents)
        self.assertIn('second reviewer pass', agents)
        journey = (ROOT / 'docs/JOURNEY.md').read_text(encoding='utf-8')
        self.assertIn('not an independent review', journey)
        self.assertNotIn('genuinely independent reviewer can pass', journey)

    def test_public_core_allowlist_covers_method_files_once(self):
        allowed_suffixes = {'.md', '.yaml', '.json', '.csv'}
        guides = {'AGENTS.md', 'BUILD_STATUS.md', 'docs/JOURNEY.md', 'docs/STORAGE.md'}
        for host in ('claude', 'chatgpt'):
            for guide in ('BROWSER', 'NOTION-SETUP', 'NOTION-BRIDGE'):
                guides.add(f'adapters/{host}/{guide}.md')
        expected = guides.copy()
        for directory in ('orchestration', 'modules', 'rules', 'templates'):
            for current, subdirectories, names in os.walk(ROOT / directory, followlinks=False):
                # Never traverse ignored user folders or symlinks during a packaging test.
                subdirectories[:] = [name for name in subdirectories
                    if not name.startswith('.') and name.lower() not in
                    {'profile', 'documents', 'output', 'private', 'personal'}
                    and '_private' not in name.lower() and not (Path(current) / name).is_symlink()]
                expected.update((Path(current) / name).relative_to(ROOT).as_posix() for name in names
                    if not name.startswith('.') and '_private' not in name.lower()
                    and not (Path(current) / name).is_symlink()
                    and Path(name).suffix.lower() in allowed_suffixes)
        self.assertEqual(len(PUBLIC_CORE_FILES), len(set(PUBLIC_CORE_FILES)))
        self.assertEqual(set(PUBLIC_CORE_FILES), expected)
        self.assertTrue(all(path in guides or path.split('/')[0] in
                            {'orchestration', 'modules', 'rules', 'templates'}
                            for path in PUBLIC_CORE_FILES))

    def test_bundle_is_deterministic_and_preserves_every_public_source(self):
        first = build_bundle(ROOT)
        self.assertEqual(first, build_bundle(ROOT))
        for name in PUBLIC_CORE_FILES:
            with self.subTest(path=name):
                data = (ROOT / name).read_bytes()
                self.assertIn(f'## SOURCE `{name}`\n\nSHA-256: `{hashlib.sha256(data).hexdigest()}`\n\n', first)
                self.assertIn(data.decode('utf-8'), first)

    def test_bundle_excludes_private_and_unlisted_files_and_uses_ignored_output(self):
        with tempfile.TemporaryDirectory(prefix='tax-knowledge-test-') as temp:
            root = Path(temp)
            for relative in PUBLIC_CORE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / relative, target)
            for relative in ('profile/facts.yaml', 'documents/source.pdf', 'output/other.md',
                             '.git/config', 'modules/01-intake/profile/facts.yaml',
                             'modules/01-intake/unlisted.md'):
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text('UNLISTED_PRIVATE_SENTINEL', encoding='utf-8')
            result = build_bundle(root)
            self.assertNotIn('UNLISTED_PRIVATE_SENTINEL', result)
            output = write_bundle(root)
            self.assertEqual(output, root / 'output' / OUTPUT_NAME)
            self.assertEqual(output.read_text(encoding='utf-8'), result)
        if (ROOT / '.git').exists() and shutil.which('git'):      # an exported copy or a machine without git has nothing to ask
            check = subprocess.run(['git', 'check-ignore', '-q', '--', 'output/' + OUTPUT_NAME],
                                   cwd=ROOT, capture_output=True, check=False)
            self.assertEqual(check.returncode, 0)

    def test_bundle_rejects_symlinked_public_sources_and_destinations(self):
        with tempfile.TemporaryDirectory(prefix='tax-knowledge-test-') as temp:
            root = Path(temp)
            for relative in PUBLIC_CORE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / relative, target)
            secret = root / 'private.txt'
            secret.write_text('UNLISTED_PRIVATE_SENTINEL', encoding='utf-8')
            path = root / 'templates' / 'README.md'
            path.unlink()
            path.symlink_to(secret)
            with self.assertRaises(BundleError):
                build_bundle(root)
            path.unlink()
            shutil.copy2(ROOT / 'templates/README.md', path)
            (root / 'output').symlink_to(root, target_is_directory=True)
            with self.assertRaises(BundleError):
                write_bundle(root)

    def test_bundle_does_not_overwrite_a_hardlinked_file(self):
        with tempfile.TemporaryDirectory(prefix='tax-knowledge-test-') as temp:
            root = Path(temp)
            for relative in PUBLIC_CORE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / relative, target)
            (root / 'output').mkdir()
            secret = root / 'private.txt'
            secret.write_text('UNLISTED_PRIVATE_SENTINEL', encoding='utf-8')
            os.link(secret, root / 'output' / OUTPUT_NAME)
            with self.assertRaises(BundleError):
                write_bundle(root)
            self.assertEqual(secret.read_text(encoding='utf-8'), 'UNLISTED_PRIVATE_SENTINEL')

    def test_bundle_refuses_common_sensitive_identifier_in_public_source(self):
        with tempfile.TemporaryDirectory(prefix='tax-knowledge-test-') as temp:
            root = Path(temp)
            for relative in PUBLIC_CORE_FILES:
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / relative, target)
            value = 'person' + '@' + 'sample' + '.com'
            (root / 'templates' / 'README.md').write_text(value, encoding='utf-8')
            with self.assertRaises(BundleError) as caught:
                build_bundle(root)
            self.assertNotIn(value, str(caught.exception))


if __name__ == '__main__':
    unittest.main()
