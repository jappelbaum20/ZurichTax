"""Meaningful synthetic tests for the local ledger data contract."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from validate_ledger import (CLASSIFICATION_COLUMNS, LEDGER_COLUMNS, OWNERSHIP_COLUMNS,
                             SOURCE_COLUMNS, Validator)


def row(**overrides):
    value = {column: '' for column in LEDGER_COLUMNS}
    value.update({
        'id': 'row-a', 'section': 'income', 'item': 'salary',
        'amount_orig': '10.00', 'currency': 'CHF', 'source_file': 'source.txt',
        'page': '1', 'extracted_by': 'worker', 'status': 'extracted',
    })
    value.update(overrides)
    return value


def source(**overrides):
    value = {'ledger_id': 'row-a', 'source_file': 'source.txt', 'page': '1',
             'locator': 'salary line', 'note': ''}
    value.update(overrides)
    return value


def classification(**overrides):
    value = {'ledger_id': 'row-a', 'aggregation_group': '', 'amount_role': 'standalone',
             'include_in_totals': 'yes'}
    value.update(overrides)
    return value


def ownership(**overrides):
    value = {'ledger_id': 'row-a', 'share': '0.5', 'source_file': 'ownership.txt',
             'page': '1', 'locator': 'ownership statement', 'reason': 'documented share'}
    value.update(overrides)
    return value


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tax-ledger-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.docs = self.root / 'documents'
        self.docs.mkdir()
        (self.docs / 'source.txt').write_text('Synthetic source document.\n', encoding='utf-8')
        (self.docs / 'ownership.txt').write_text('Synthetic ownership evidence.\n', encoding='utf-8')
        self.ledger_path = self.root / 'ledger.csv'
        self.index_path = self.root / 'source-index.csv'
        self.classification_path = self.root / 'classification.csv'
        self.ownership_path = self.root / 'ownership.csv'
        self.previous_path = self.root / 'previous.csv'
        self.write(LEDGER_COLUMNS, self.ledger_path, [row()])
        self.write(SOURCE_COLUMNS, self.index_path, [source()])
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [classification()])
        self.write(OWNERSHIP_COLUMNS, self.ownership_path, [])
        self.write(LEDGER_COLUMNS, self.previous_path, [row()])

    @staticmethod
    def write(columns, path, entries):
        with path.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(entries)

    def errors(self, *, with_ownership=False, with_previous=False):
        validator = Validator(self.docs)
        issues = validator.validate(
            self.ledger_path, self.index_path, self.classification_path,
            self.ownership_path if with_ownership else None,
            self.previous_path if with_previous else None,
        )
        return [issue.message for issue in issues]

    def valued(self, **overrides):
        values = {'status': 'valued', 'fx_rate': '2.5', 'fx_source': 'source citation',
                  'amount_chf': '25.00', 'share': '0.5', 'chf_declared': '12.50'}
        values.update(overrides)
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(**values)])
        self.write(OWNERSHIP_COLUMNS, self.ownership_path, [ownership()])

    def assert_has(self, errors, text):
        self.assertTrue(any(text in error for error in errors), errors)

    def test_extracted_row_and_ignored_blank_row_pass(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(), {}])
        self.assertEqual(self.errors(), [])

    def test_blank_template_and_partially_filled_row_fail(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [])
        self.assert_has(self.errors(), 'no data rows')
        self.write(LEDGER_COLUMNS, self.ledger_path, [{'id': 'incomplete'}])
        self.assert_has(self.errors(), 'missing or unresolved')

    def test_headers_must_be_exact_and_in_order(self):
        self.write(list(reversed(LEDGER_COLUMNS)), self.ledger_path, [row()])
        self.assert_has(self.errors(), 'header must match')

    def test_missing_source_bad_page_and_missing_locator_block(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(source_file='missing.txt', page='0')])
        self.write(SOURCE_COLUMNS, self.index_path, [source(source_file='missing.txt', page='0', locator='')])
        errors = self.errors()
        self.assert_has(errors, 'source file does not exist')
        self.assert_has(errors, 'page must be a positive integer')
        self.assert_has(errors, 'locator is missing or unresolved')
        self.assert_has(errors, 'no matching source-index')

    def test_source_index_must_tie_primary_file_page_and_ledger_id(self):
        self.write(SOURCE_COLUMNS, self.index_path, [source(ledger_id='other', page='2')])
        errors = self.errors()
        self.assert_has(errors, 'ledger_id has no matching ledger row')
        self.assert_has(errors, 'no matching source-index')

    def test_path_traversal_and_symlink_outside_document_root_are_blocked(self):
        outside = self.root / 'outside.txt'
        outside.write_text('Synthetic evidence.\n', encoding='utf-8')
        (self.docs / 'link.txt').symlink_to(outside)
        for path in ('../outside.txt', 'link.txt', str(outside)):
            with self.subTest(path=path):
                self.write(LEDGER_COLUMNS, self.ledger_path, [row(source_file=path)])
                self.write(SOURCE_COLUMNS, self.index_path, [source(source_file=path)])
                self.assert_has(self.errors(), 'source file does not exist within the document root')

    def test_duplicate_ids_and_semantic_duplicate_sources_fail(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(), row()])
        self.assert_has(self.errors(), 'duplicate ledger id')
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(), row(id='row-b')])
        self.write(SOURCE_COLUMNS, self.index_path, [source(), source(ledger_id='row-b', locator='second location')])
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [classification(), classification(ledger_id='row-b')])
        self.assert_has(self.errors(), 'possible duplicate source figure')

    def test_duplicate_source_locator_across_figures_fails(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(), row(id='row-b', item='bonus')])
        self.write(SOURCE_COLUMNS, self.index_path, [source(), source(ledger_id='row-b')])
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [classification(), classification(ledger_id='row-b')])
        self.assert_has(self.errors(), 'source locator is attached to multiple ledger figures')

    def test_duplicate_and_orphan_source_references_fail(self):
        self.write(SOURCE_COLUMNS, self.index_path, [source(), source(), source(ledger_id='other', locator='other')])
        errors = self.errors()
        self.assert_has(errors, 'duplicate source-index reference')
        self.assert_has(errors, 'ledger_id has no matching ledger row')

    def test_classification_detects_total_and_components_counted_together(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(), row(id='row-b', item='component')])
        self.write(SOURCE_COLUMNS, self.index_path, [source(), source(ledger_id='row-b', locator='component line')])
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [
            classification(aggregation_group='group-a', amount_role='total'),
            classification(ledger_id='row-b', aggregation_group='group-a', amount_role='component'),
        ])
        self.assert_has(self.errors(), 'total and its components are both included')
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [
            classification(aggregation_group='group-a', amount_role='total', include_in_totals='no'),
            classification(ledger_id='row-b', aggregation_group='group-a', amount_role='component'),
        ])
        self.assertEqual(self.errors(), [])

    def test_missing_or_duplicate_classification_fails(self):
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [])
        self.assert_has(self.errors(), 'missing aggregation classification')
        self.write(CLASSIFICATION_COLUMNS, self.classification_path, [classification(), classification()])
        self.assert_has(self.errors(), 'duplicate classification')

    def test_valued_row_requires_ownership_and_original_snapshot(self):
        self.valued()
        errors = self.errors()
        self.assert_has(errors, 'share requires ownership evidence')
        self.assert_has(errors, 'require an extraction snapshot')
        self.assertEqual(self.errors(with_ownership=True, with_previous=True), [])

    def test_original_amount_currency_source_and_page_cannot_silently_change(self):
        self.valued()
        changes = [
            {'amount_orig': '11.00'}, {'currency': 'EUR'},
            {'source_file': 'ownership.txt'}, {'page': '2'},
        ]
        for change in changes:
            with self.subTest(field=next(iter(change))):
                self.valued(**change)
                self.assert_has(self.errors(with_ownership=True, with_previous=True), 'differs from the extraction snapshot')

    def test_new_or_removed_ledger_ids_against_snapshot_fail(self):
        self.valued(id='new-id')
        errors = self.errors(with_ownership=True, with_previous=True)
        self.assert_has(errors, 'absent from the extraction snapshot')
        self.assert_has(errors, 'snapshot ledger id is missing')

    def test_previous_snapshot_must_be_separate_and_extraction_stage(self):
        self.valued()
        validator = Validator(self.docs)
        issues = validator.validate(self.ledger_path, self.index_path, self.classification_path,
                                    self.ownership_path, self.ledger_path)
        errors = [issue.message for issue in issues]
        self.assert_has(errors, 'snapshot must be a separate file')
        self.assert_has(errors, 'snapshot must contain extraction-stage rows')

    def test_share_requires_matching_documented_ownership(self):
        self.valued()
        self.write(OWNERSHIP_COLUMNS, self.ownership_path, [ownership(share='0.8')])
        self.assert_has(self.errors(with_ownership=True, with_previous=True), 'does not match a valid ledger share')
        self.write(OWNERSHIP_COLUMNS, self.ownership_path, [ownership(reason='', source_file='missing.txt')])
        errors = self.errors(with_ownership=True, with_previous=True)
        self.assert_has(errors, 'reason is missing or unresolved')
        self.assert_has(errors, 'source file does not exist')

    def test_fx_must_be_positive_but_can_exceed_one_and_share_is_bounded(self):
        self.valued(fx_rate='2.5')
        self.assertEqual(self.errors(with_ownership=True, with_previous=True), [])
        for fx in ('0', '-1', 'NaN', 'Infinity'):
            with self.subTest(fx=fx):
                self.valued(fx_rate=fx)
                self.assertTrue(self.errors(with_ownership=True, with_previous=True))
        for share in ('-0.1', '1.01', 'NaN'):
            with self.subTest(share=share):
                self.valued(share=share)
                self.assertTrue(self.errors(with_ownership=True, with_previous=True))

    def test_precision_and_nonfinite_values_are_rejected(self):
        self.valued(amount_chf='25.001')
        self.assert_has(self.errors(with_ownership=True, with_previous=True), 'exceeds supported decimal precision')
        for invalid in ('NaN', 'Infinity', '1e2'):
            with self.subTest(value=invalid):
                self.valued(chf_declared=invalid)
                self.assert_has(self.errors(with_ownership=True, with_previous=True), 'finite plain decimal')

    def test_partial_valuation_and_unresolved_status_fail(self):
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(fx_rate='1')])
        self.assert_has(self.errors(), 'valuation fields are partially filled')
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(status='blocked')])
        self.assert_has(self.errors(), 'blocked status must be resolved')

    def test_reviewed_rows_require_distinct_reviewer(self):
        self.valued(status='reviewed', reviewed_by='')
        self.assert_has(self.errors(with_ownership=True, with_previous=True), 'requires reviewed_by')
        self.valued(status='reviewed', reviewed_by='worker')
        self.assert_has(self.errors(with_ownership=True, with_previous=True), 'reviewer must be distinct')
        self.valued(status='reviewed', reviewed_by='independent-reviewer')
        self.assertEqual(self.errors(with_ownership=True, with_previous=True), [])

    def test_cli_fails_closed_without_printing_source_values(self):
        secret_path = 'synthetic-private-path.txt'
        self.write(LEDGER_COLUMNS, self.ledger_path, [row(source_file=secret_path)])
        self.write(SOURCE_COLUMNS, self.index_path, [source(source_file=secret_path)])
        result = subprocess.run([
            sys.executable, str(ROOT / 'tools' / 'validate_ledger.py'),
            '--ledger', str(self.ledger_path), '--source-index', str(self.index_path),
            '--source-root', str(self.docs), '--classification', str(self.classification_path),
        ], text=True, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Ledger validation blocked', result.stderr)
        self.assertNotIn(secret_path, result.stderr)

    def test_templates_have_exact_headers_and_are_deliberately_empty(self):
        templates = [('ledger.example.csv', LEDGER_COLUMNS),
                     ('source-index.example.csv', SOURCE_COLUMNS),
                     ('ledger-classification.example.csv', CLASSIFICATION_COLUMNS),
                     ('ownership-evidence.example.csv', OWNERSHIP_COLUMNS)]
        for name, columns in templates:
            with self.subTest(template=name):
                with (ROOT / 'templates' / name).open(encoding='utf-8', newline='') as stream:
                    reader = csv.reader(stream)
                    self.assertEqual(next(reader), columns)
                    self.assertEqual(list(reader), [])

    def test_blank_profile_covers_question_ids_without_invented_answers(self):
        bank = json.loads((ROOT / 'modules/01-intake/questions.yaml').read_text(encoding='utf-8'))
        profile = json.loads((ROOT / 'templates/profile.example.yaml').read_text(encoding='utf-8'))
        self.assertEqual(set(profile['answers']), {item['id'] for item in bank['questions']})
        self.assertTrue(all(value is None for value in profile['answers'].values()))
        self.assertTrue(all(value is None for value in profile['scope_flags'].values()))


if __name__ == '__main__':
    unittest.main()
