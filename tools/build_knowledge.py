#!/usr/bin/env python3
"""Build one deterministic, public-core-only knowledge file in output/."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys

try:
    from .check_case_scope import default_tax_year
    from .privacy_scan import MAX_BLOB_BYTES, identifier_kinds
except ImportError:  # Direct execution from the tools directory.
    from check_case_scope import default_tax_year
    from privacy_scan import MAX_BLOB_BYTES, identifier_kinds

TAX_YEAR = default_tax_year()  # year declared by the shipped rules file
MODULE_COMPANIONS = {
    '01-intake': 'questions.json',
    '02-documents': 'document-catalog.json',
    '03-extraction': 'ledger-contract.json',
    '04-valuation': 'valuation-contract.json',
    '05-deductions': 'evaluation-contract.json',
    '06-optimization': 'lever-catalog.json',
    '07-schedule': 'schedule-contract.json',
    '08-filing': 'filing-contract.json',
    '09-reconciliation': 'reconciliation-contract.json',
    '10-archive': 'archive-contract.json',
}
TEMPLATE_FILES = (
    'README.md', 'profile.example.json', 'accounts.example.csv', 'ledger.example.csv',
    'source-index.example.csv', 'ownership-evidence.example.csv', 'securities.example.csv',
    'ledger-classification.example.csv', 'decisions.example.md', 'working-schedule.md',
    'bemerkungen.md', 'deduction-evaluation.md', 'entry-sheet.md',
    'variance-and-refund.md', 'approval.md', 'carry-forward.md',
)
def _claim_file_paths() -> list[str]:
    """Additional claim files listed in the year pack manifest (see docs/YEAR-PACKS.md)."""
    import json
    manifest = json.loads((Path(__file__).resolve().parents[1] / 'rules' / str(TAX_YEAR) / 'pack.json').read_text(encoding='utf-8'))
    return [f'rules/{TAX_YEAR}/{entry["file"]}' for entry in manifest.get('claim_files', [])]


PUBLIC_CORE_FILES = (
    'AGENTS.md', 'docs/JOURNEY.md', 'docs/STORAGE.md', 'BUILD_STATUS.md',
    *(f'adapters/{host}/{guide}.md' for host in ('claude', 'chatgpt')
      for guide in ('BROWSER', 'NOTION-SETUP', 'NOTION-BRIDGE')),
    *(f'modules/00-setup/{name}' for name in ('GOAL.md', 'INSTRUCTIONS.md', 'USER-TEXTS.md')),
    'orchestration/roles.md', 'orchestration/pipeline.json', 'orchestration/handoff-template.md',
    *(f'modules/{module}/{name}' for module, companion in MODULE_COMPANIONS.items()
      for name in ('GOAL.md', 'INSTRUCTIONS.md', 'CHECKS.md', companion)),
    'modules/08-filing/USER-TEXTS.md', 'modules/10-archive/USER-TEXTS.md', 'modules/01-intake/USER-TEXTS.md', 'modules/06-optimization/USER-TEXTS.md',
    'modules/01-intake/guidance/triage.json', 'modules/01-intake/guidance/stages.json',
    'rules/FORMULAS.md', f'rules/{TAX_YEAR}/pack.json', f'rules/{TAX_YEAR}/zh-{TAX_YEAR}.json', f'rules/{TAX_YEAR}/field-map-zh.json', f'rules/{TAX_YEAR}/screen-map.json', f'rules/{TAX_YEAR}/online-form-sources.json',
    *_claim_file_paths(), f'rules/{TAX_YEAR}/REVIEW-QUEUE.md', f'rules/{TAX_YEAR}/document-catalogue-{TAX_YEAR}.json', f'rules/{TAX_YEAR}/glossary-{TAX_YEAR}.json',f'rules/{TAX_YEAR}/source-lock-{TAX_YEAR}.json', f'rules/{TAX_YEAR}/source-review-{TAX_YEAR}.json',
    *(f'templates/{name}' for name in TEMPLATE_FILES),
)
OUTPUT_NAME = 'zurich-tax-public-core.md'


class BundleError(ValueError):
    pass


def _read_public_file(root: Path, relative: str) -> tuple[str, str]:
    candidate = root
    for component in Path(relative).parts:
        candidate = candidate / component
        if candidate.is_symlink():
            raise BundleError(f'Public source is a symlink: {relative}')
    try:
        if not candidate.is_file():
            raise BundleError(f'Required public source is missing: {relative}')
        if candidate.stat().st_size > MAX_BLOB_BYTES:
            raise BundleError(f'Public source exceeds the privacy size limit: {relative}')
        # Normalise CRLF so the bundle and its hashes are identical on every platform.
        raw = candidate.read_bytes().replace(b'\r\n', b'\n')
        content = raw.decode('utf-8')
    except (OSError, UnicodeError) as exc:
        raise BundleError(f'Cannot read public source as UTF-8: {relative}') from exc
    if any(ord(char) < 32 and char not in '\t\n\r\f' for char in content):
        raise BundleError(f'Public source contains binary control characters: {relative}')
    kinds = identifier_kinds(content)
    if kinds:
        raise BundleError(f'Possible sensitive identifier in public source: {relative} ({", ".join(sorted(kinds))})')
    return content, hashlib.sha256(raw).hexdigest()


def build_bundle(root: Path) -> str:
    """Return the public-only source bundle; no dynamic folders are traversed."""
    root = Path(root).resolve()
    parts = [
        '# Zurich Tax Skill — public-core knowledge bundle\n\n'
        'This deterministic bundle contains only the explicitly listed public method '
        'files. Each source path and SHA-256 identifies its original bytes; hashes '
        'alone do not prove review or accuracy. No taxpayer profile, personal '
        'documents, output, source PDFs, executable tools, examples or Git '
        'metadata are included. Use the repository for those referenced resources '
        'and current build status. Official source validation and taxpayer-specific '
        'review remain required.\n'
    ]
    for relative in PUBLIC_CORE_FILES:
        content, digest = _read_public_file(root, relative)
        parts.append(f'\n---\n\n## SOURCE `{relative}`\n\nSHA-256: `{digest}`\n\n')
        parts.append(content)
        if not content.endswith('\n'):
            parts.append('\n')
    return ''.join(parts)


def write_bundle(root: Path) -> Path:
    """Write only to the ignored output folder and reject symlink destinations."""
    root = Path(root).resolve()
    bundle = build_bundle(root)  # Fail before writing if any source is missing or unsafe.
    output_dir = root / 'output'
    if output_dir.is_symlink():
        raise BundleError('The output directory must not be a symlink')
    try:
        output_dir.mkdir(exist_ok=True)
        if not output_dir.is_dir():
            raise BundleError('The output path is not a directory')
        target = output_dir / OUTPUT_NAME
        if target.is_symlink():
            raise BundleError('The bundle destination must not be a symlink')
        if target.exists() and (not target.is_file() or target.stat().st_nlink != 1):
            raise BundleError('The bundle destination must be a regular, unshared file')
        target.write_text(bundle, encoding='utf-8', newline='\n')
    except OSError as exc:
        raise BundleError('Cannot write the local knowledge bundle') from exc
    return target


def main() -> int:
    try:
        target = write_bundle(Path(__file__).resolve().parents[1])
    except BundleError as exc:
        print(f'Knowledge bundle not created: {exc}', file=sys.stderr)
        return 1
    print(f'Created local public-core bundle: {target}')
    print('Review the content before uploading; a privacy scan cannot identify every sensitive fact.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
