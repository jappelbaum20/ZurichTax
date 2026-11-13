#!/usr/bin/env python3
"""Validate the local ledger data contract without reading taxpayer documents.

This verifies structural consistency and provenance references, not the truth
of an amount, tax rule, ownership claim, or source document. No third-party
packages are required. Messages identify rows and categories, never values.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sys
from typing import Any

LEDGER_COLUMNS = [
    'id', 'section', 'item', 'amount_orig', 'currency', 'fx_rate', 'fx_source',
    'amount_chf', 'share', 'chf_declared', 'source_file', 'page', 'extracted_by',
    'reviewed_by', 'status',
]
SOURCE_COLUMNS = ['ledger_id', 'source_file', 'page', 'locator', 'note']
OWNERSHIP_COLUMNS = ['ledger_id', 'share', 'source_file', 'page', 'locator', 'reason']
CLASSIFICATION_COLUMNS = ['ledger_id', 'aggregation_group', 'amount_role', 'include_in_totals']
STATUSES = {'extracted', 'valued', 'reviewed', 'blocked'}
ORIGINAL_FIELDS = ['amount_orig', 'currency', 'source_file', 'page']
VALUATION_FIELDS = ['fx_rate', 'fx_source', 'amount_chf', 'share', 'chf_declared']
SENTINELS = {'[pending]', 'pending', 'unknown', 'tbd', 'n/a', 'not applicable', 'placeholder'}
DECIMAL_PATTERN = re.compile(r'-?\d+(?:\.\d+)?\Z')


@dataclass(frozen=True)
class Issue:
    location: str
    message: str


@dataclass
class Entry:
    line: int
    data: dict[str, str]


class Validator:
    def __init__(self, root: Path):
        self.root = root
        self.issues: list[Issue] = []

    def issue(self, location: str, message: str) -> None:
        self.issues.append(Issue(location, message))

    @staticmethod
    def provided(value: str) -> bool:
        text = value.strip()
        return bool(text) and text.casefold() not in SENTINELS and not (text.startswith('<') and text.endswith('>'))

    def csv_rows(self, path: Path, columns: list[str], label: str) -> list[Entry]:
        try:
            with path.open('r', encoding='utf-8-sig', newline='') as stream:
                reader = csv.DictReader(stream, strict=True)
                if reader.fieldnames != columns:
                    self.issue(label, 'header must match the required columns in order')
                    return []
                records = []
                for number, raw in enumerate(reader, start=2):
                    if None in raw:
                        self.issue(f'{label} row {number}', 'too many columns')
                        continue
                    if any(value is None for value in raw.values()):
                        self.issue(f'{label} row {number}', 'too few columns')
                        continue
                    data = {key: value.strip() for key, value in raw.items()}
                    if not any(data.values()):
                        continue
                    records.append(Entry(number, data))
                return records
        except (OSError, UnicodeError, csv.Error):
            self.issue(label, 'file is unreadable or is not valid UTF-8 CSV')
            return []

    def required(self, entry: Entry, fields: list[str], label: str) -> None:
        for field in fields:
            if not self.provided(entry.data[field]):
                self.issue(f'{label} row {entry.line}', f'{field} is missing or unresolved')

    def decimal(self, value: str, location: str, field: str, precision: int) -> Decimal | None:
        if not DECIMAL_PATTERN.fullmatch(value):
            self.issue(location, f'{field} must be a finite plain decimal')
            return None
        try:
            number = Decimal(value)
        except InvalidOperation:
            self.issue(location, f'{field} must be a finite plain decimal')
            return None
        if not number.is_finite():
            self.issue(location, f'{field} must be finite')
            return None
        if max(0, -number.as_tuple().exponent) > precision:
            self.issue(location, f'{field} exceeds supported decimal precision')
            return None
        return number

    def source(self, file: str, page: str, location: str) -> None:
        if not re.fullmatch(r'[1-9]\d*', page):
            self.issue(location, 'page must be a positive integer')
        if not self.provided(file):
            return
        try:
            relative = Path(file)
            if relative.is_absolute() or not relative.parts:
                raise ValueError('not relative')
            resolved_root = self.root.resolve(strict=True)
            resolved_file = (resolved_root / relative).resolve(strict=True)
            if not resolved_file.is_relative_to(resolved_root) or not resolved_file.is_file():
                raise ValueError('outside source root or not a file')
        except (OSError, ValueError, RuntimeError):
            self.issue(location, 'source file does not exist within the document root')

    def validate(
        self, ledger_path: Path, source_index_path: Path, classification_path: Path,
        ownership_path: Path | None = None, previous_path: Path | None = None,
    ) -> list[Issue]:
        if not self.root.is_dir():
            self.issue('document root', 'directory does not exist')
        entries = self.csv_rows(ledger_path, LEDGER_COLUMNS, 'ledger')
        sources = self.csv_rows(source_index_path, SOURCE_COLUMNS, 'source index')
        classes = self.csv_rows(classification_path, CLASSIFICATION_COLUMNS, 'classification')
        ownership = self.csv_rows(ownership_path, OWNERSHIP_COLUMNS, 'ownership') if ownership_path else []
        previous = self.csv_rows(previous_path, LEDGER_COLUMNS, 'previous ledger') if previous_path else []
        if not entries:
            self.issue('ledger', 'no data rows; a blank template is not a completed ledger')
        by_id: dict[str, Entry] = {}
        semantic: set[tuple[str, str, str, str, str]] = set()
        needs_baseline = False
        shares: dict[str, Decimal] = {}
        for entry in entries:
            row = entry.data
            where = f'ledger row {entry.line}'
            self.required(entry, ['id', 'section', 'item', 'amount_orig', 'currency', 'source_file', 'page', 'extracted_by', 'status'], 'ledger')
            ident = row['id']
            if ident in by_id:
                self.issue(where, 'duplicate ledger id')
            elif self.provided(ident):
                by_id[ident] = entry
            key = (row['source_file'], row['page'], row['item'].casefold(), row['amount_orig'], row['currency'])
            if all(key):
                if key in semantic:
                    self.issue(where, 'possible duplicate source figure; distinguish and review the underlying items')
                semantic.add(key)
            if self.provided(row['amount_orig']):
                self.decimal(row['amount_orig'], where, 'amount_orig', 18)
            if self.provided(row['currency']) and not re.fullmatch(r'[A-Z][A-Z0-9]{2,7}', row['currency']):
                self.issue(where, 'currency must be an uppercase currency code')
            self.source(row['source_file'], row['page'], where)
            status = row['status']
            if status not in STATUSES:
                self.issue(where, 'status must be extracted, valued, reviewed or blocked')
            if status == 'blocked':
                self.issue(where, 'blocked status must be resolved before validation can pass')
            populated = [self.provided(row[field]) for field in VALUATION_FIELDS]
            if any(populated) and not all(populated):
                self.issue(where, 'valuation fields are partially filled')
            if status in {'valued', 'reviewed'}:
                needs_baseline = True
                self.required(entry, VALUATION_FIELDS, 'ledger')
            if status == 'extracted' and any(populated):
                self.issue(where, 'extracted status cannot claim completed valuation fields')
            if status == 'reviewed':
                if not self.provided(row['reviewed_by']):
                    self.issue(where, 'reviewed status requires reviewed_by')
                elif row['reviewed_by'] == row['extracted_by']:
                    self.issue(where, 'reviewer must be distinct from the extractor')
            for field, precision in [('fx_rate', 18), ('amount_chf', 2), ('share', 12), ('chf_declared', 2)]:
                if not self.provided(row[field]):
                    continue
                value = self.decimal(row[field], where, field, precision)
                if value is None:
                    continue
                if field == 'fx_rate' and value <= 0:
                    self.issue(where, 'fx_rate must be greater than zero')
                if field == 'share':
                    if not Decimal(0) <= value <= Decimal(1):
                        self.issue(where, 'share must be between zero and one')
                    else:
                        shares[ident] = value

        source_ties: set[tuple[str, str, str]] = set()
        seen_sources: set[tuple[str, str, str, str]] = set()
        seen_locators: dict[tuple[str, str, str], str] = {}
        for entry in sources:
            row = entry.data
            where = f'source index row {entry.line}'
            self.required(entry, ['ledger_id', 'source_file', 'page', 'locator'], 'source index')
            ident = row['ledger_id']
            if ident not in by_id:
                self.issue(where, 'ledger_id has no matching ledger row')
            self.source(row['source_file'], row['page'], where)
            if not all(self.provided(row[field]) for field in ['ledger_id', 'source_file', 'page', 'locator']):
                continue
            key = (ident, row['source_file'], row['page'], row['locator'])
            if key in seen_sources:
                self.issue(where, 'duplicate source-index reference')
            seen_sources.add(key)
            locator = key[1:]
            if locator in seen_locators and seen_locators[locator] != ident:
                self.issue(where, 'source locator is attached to multiple ledger figures')
            seen_locators[locator] = ident
            source_ties.add((ident, row['source_file'], row['page']))
        for ident, entry in by_id.items():
            row = entry.data
            if (ident, row['source_file'], row['page']) not in source_ties:
                self.issue(f'ledger row {entry.line}', 'no matching source-index file, page and locator')

        seen_classes: set[str] = set()
        groups: dict[str, dict[str, int]] = {}
        for entry in classes:
            row = entry.data
            where = f'classification row {entry.line}'
            self.required(entry, ['ledger_id', 'amount_role', 'include_in_totals'], 'classification')
            ident, role, include = row['ledger_id'], row['amount_role'], row['include_in_totals']
            if ident not in by_id:
                self.issue(where, 'ledger_id has no matching ledger row')
            if ident in seen_classes:
                self.issue(where, 'duplicate classification for ledger id')
            seen_classes.add(ident)
            if role not in {'standalone', 'total', 'component'}:
                self.issue(where, 'amount_role must be standalone, total or component')
            if include not in {'yes', 'no'}:
                self.issue(where, 'include_in_totals must be yes or no')
            if role in {'total', 'component'} and not self.provided(row['aggregation_group']):
                self.issue(where, 'total and component rows require an aggregation group')
            if role in {'total', 'component'} and include == 'yes' and self.provided(row['aggregation_group']):
                group = groups.setdefault(row['aggregation_group'], {'total': 0, 'component': 0})
                group[role] += 1
        for ident, entry in by_id.items():
            if ident not in seen_classes:
                self.issue(f'ledger row {entry.line}', 'missing aggregation classification')
        for group in groups.values():
            if group['total'] and group['component']:
                self.issue('classification', 'a total and its components are both included in the same aggregation group')
            if group['total'] > 1:
                self.issue('classification', 'multiple included totals exist in one aggregation group')

        seen_ownership: set[str] = set()
        for entry in ownership:
            row = entry.data
            where = f'ownership row {entry.line}'
            self.required(entry, OWNERSHIP_COLUMNS, 'ownership')
            ident = row['ledger_id']
            if ident not in by_id:
                self.issue(where, 'ledger_id has no matching ledger row')
            if ident in seen_ownership:
                self.issue(where, 'duplicate ownership evidence for ledger id')
            seen_ownership.add(ident)
            self.source(row['source_file'], row['page'], where)
            value = self.decimal(row['share'], where, 'share', 12) if self.provided(row['share']) else None
            if value is not None and not Decimal(0) <= value <= Decimal(1):
                self.issue(where, 'share must be between zero and one')
            if ident not in shares or value is None or shares[ident] != value:
                self.issue(where, 'ownership share does not match a valid ledger share')
        for ident in shares:
            if ident not in seen_ownership:
                self.issue(f'ledger row {by_id[ident].line}', 'share requires ownership evidence')

        if needs_baseline and previous_path is None:
            self.issue('previous ledger', 'valued or reviewed rows require an extraction snapshot')
        if previous_path is not None:
            if previous_path.resolve() == ledger_path.resolve():
                self.issue('previous ledger', 'the extraction snapshot must be a separate file')
            previous_by_id: dict[str, Entry] = {}
            for entry in previous:
                ident = entry.data['id']
                if not self.provided(ident):
                    self.issue(f'previous ledger row {entry.line}', 'id is missing')
                elif ident in previous_by_id:
                    self.issue(f'previous ledger row {entry.line}', 'duplicate ledger id')
                else:
                    previous_by_id[ident] = entry
                if entry.data['status'] != 'extracted':
                    self.issue(f'previous ledger row {entry.line}', 'snapshot must contain extraction-stage rows')
            if not previous:
                self.issue('previous ledger', 'snapshot has no data rows')
            for ident, entry in by_id.items():
                before = previous_by_id.get(ident)
                if before is None:
                    self.issue(f'ledger row {entry.line}', 'ledger id is absent from the extraction snapshot')
                    continue
                for field in ORIGINAL_FIELDS:
                    if before.data[field] != entry.data[field]:
                        self.issue(f'ledger row {entry.line}', f'original {field} differs from the extraction snapshot')
            if set(previous_by_id) - set(by_id):
                self.issue('previous ledger', 'a snapshot ledger id is missing from the current ledger')
        return self.issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger', required=True, type=Path)
    parser.add_argument('--source-index', required=True, type=Path)
    parser.add_argument('--source-root', required=True, type=Path)
    parser.add_argument('--classification', required=True, type=Path)
    parser.add_argument('--ownership', type=Path)
    parser.add_argument('--previous-ledger', type=Path)
    args = parser.parse_args(argv)
    validator = Validator(args.source_root)
    issues = validator.validate(args.ledger, args.source_index, args.classification, args.ownership, args.previous_ledger)
    if issues:
        print('Ledger validation blocked:', file=sys.stderr)
        for issue in issues:
            print(f'  {issue.location}: {issue.message}', file=sys.stderr)
        print('No figures, source contents or ownership claims were verified.', file=sys.stderr)
        return 1
    print('Ledger data contract passed. Source contents, amounts and legal claims still require independent review.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
