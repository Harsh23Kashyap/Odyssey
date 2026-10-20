import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import auxiliary_schema
import workloads
from actions import digest


def schema(native='Decimal128(38, 6)', name='amount'):
    return 'Schema { fields: [Field { name: ' + json.dumps(name) + ', data_type: ' + native + ', nullable: false, dict_id: 0, dict_is_ordered: false, metadata: {} }], metadata: {} }'


class AuxiliarySchemaTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.workload = workloads.catalog()
        self.write('config/workloads.json', self.workload)
        self.manifest = {'files': [dict(table=t, scale_factor=s, sha256=('a' if t == 'lineitem' else 'b') * 64, size_bytes=42)
                                   for s in (1, 10) for t in ('lineitem', 'orders')]}
        self.write('config/dataset-manifest.json', self.manifest)
        templates = {t['template_id']: t for t in self.workload['operator_templates']}
        data_sha = digest(self.root / 'config/dataset-manifest.json')
        workload_sha = digest(self.root / 'config/workloads.json')
        cells = {}
        for cell in self.workload['operator_cells'] + self.workload['output_cells']:
            template = templates.get(cell.get('template_id'))
            sql = template['sql'] if template else cell['fixture_sql']
            sql_sha = hashlib.sha256(sql.encode()).hexdigest()
            ordered = template['result_policy'] == 'ordered' if template else True
            refname = template['template_id'] + '-SF' + str(cell['scale_factor']) if template else 'W' + str(cell['row_count'])
            tables = template['tables'] if template else ['lineitem']
            ref = {'identity': refname, 'scale_factor': cell['scale_factor'], 'ordered': ordered,
                   'sql_sha256': sql_sha, 'input_manifest_sha256': data_sha,
                   'inputs': [{'table': f['table'], 'sha256': f['sha256'], 'bytes': f['size_bytes']}
                              for f in self.manifest['files'] if f['table'] in tables and f['scale_factor'] == cell['scale_factor']],
                   'oracle': {'engine': 'DuckDB', 'source': 'actual_streamed_local_execution', 'version': 'fixture-only'},
                   'native_types': ['DECIMAL(18,6)'], 'digest': {'algorithm': 'v3-typed-row-v1', 'rows': 1,
                       'schema': [{'name': 'amount', 'family': 'decimal'}],
                       **{k: 'd' * 64 for k in auxiliary_schema._DIGEST_FIELDS}}}
            self.write('evidence/references/auxiliary/' + refname + '.json', ref)
            nodes = [{'node_id': 0, 'parent_ids': [], 'schema': schema()}]
            snap = {'query_executed': False, 'catalog_preinvoke': True, 'nodes': nodes, 'sql_sha256': sql_sha,
                    'manifest_sha256': data_sha, 'workload_catalog_sha256': workload_sha,
                    'catalog_binary_sha256': 'c' * 64, 'logical_plan': 'Decimal128(38,6)', 'physical_plan': 'Decimal128(38,6)'}
            path = 'snapshots/' + cell['cell_id'] + '.json'
            self.write(path, snap)
            cells[cell['cell_id']] = {'nodes': nodes, 'snapshot': {'path': path, 'sha256': digest(self.root / path)},
                'identities': {'sql': sql_sha, 'data': data_sha, 'workloads': workload_sha, 'catalog_binary': 'c' * 64}}
        self.write('config/auxiliary-preinvoke-catalog.json', {'cells': cells})

    def write(self, relative, value):
        p = self.root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, sort_keys=True))

    def mutate_snapshot(self, cell, change):
        p = self.root / 'config/auxiliary-preinvoke-catalog.json'
        catalog = json.loads(p.read_text())
        entry = catalog['cells'][cell]
        snap = json.loads((self.root / entry['snapshot']['path']).read_text())
        change(snap)
        self.write(entry['snapshot']['path'], snap)
        entry['nodes'] = snap['nodes']
        entry['snapshot']['sha256'] = digest(self.root / entry['snapshot']['path'])
        self.write('config/auxiliary-preinvoke-catalog.json', catalog)

    def test_all_124_current_schema_contracts(self):
        report = auxiliary_schema.require_compatible(self.root)
        self.assertEqual(report['cells_checked'], 124)
        self.assertEqual(report['references_checked'], 31)
        self.assertFalse(report['query_execution_performed'])

    def test_original_t07_float_is_rejected_in_all_eight_settings(self):
        for cell in self.workload['operator_cells']:
            if cell['template_id'] == 'T07':
                self.mutate_snapshot(cell['cell_id'], lambda s: s['nodes'][0].update(schema=schema('Float64')))
        report = auxiliary_schema.audit(self.root)
        self.assertEqual(len(report['incompatible_cells']), 8)
        self.assertTrue(all(c.startswith('T07-') for c in report['incompatible_cells']))
        with self.assertRaisesRegex(ValueError, 'AUXILIARY_SCHEMA_INCOMPATIBLE'):
            auxiliary_schema.require_compatible(self.root)

    def test_final_decimal_cast_does_not_hide_t07_intermediate_float(self):
        cid = 'T07-sf1-m1769-n1'
        self.mutate_snapshot(cid, lambda s: s.update(physical_plan='CAST(Float64(0.125) AS Decimal128(38,6))'))
        row = next(r for r in auxiliary_schema.audit(self.root)['cells'] if r['cell_id'] == cid)
        self.assertIn('T07_INTERMEDIATE_FLOAT_ARITHMETIC', row['errors'])

    def test_supported_native_representations_and_dictionary_rejection(self):
        for native, family in [('Decimal128(38,6)', 'decimal'), ('Decimal256(60,6)', 'decimal'),
                               ('LargeUtf8', 'string'), ('Utf8View', 'string'), ('Date32', 'date'),
                               ('Int32', 'integer'), ('Int64', 'integer'), ('Float32', 'float'),
                               ('Dictionary(Int32, Utf8)', 'unsupported')]:
            with self.subTest(native=native):
                self.assertEqual(auxiliary_schema.schema_fields(schema(native))[0]['family'], family)

    def test_schema_name_or_family_mismatch_fails(self):
        self.mutate_snapshot('T01-sf1-m1769-n1', lambda s: s['nodes'][0].update(schema=schema(name='renamed')))
        self.assertEqual(auxiliary_schema.audit(self.root)['status'], 'INCOMPATIBLE')

    def test_snapshot_mutation_without_hash_update_fails(self):
        self.write('snapshots/T01-sf1-m1769-n1.json', {'changed': True})
        report = auxiliary_schema.audit(self.root)
        self.assertIn('SNAPSHOT_SHA_MISMATCH', report['cells'][2]['errors'] if report['cells'][2]['cell_id'] == 'T01-sf1-m1769-n1' else next(r for r in report['cells'] if r['cell_id'] == 'T01-sf1-m1769-n1')['errors'])

    def test_stale_sql_reference_and_missing_digest_fail(self):
        p = self.root / 'evidence/references/auxiliary/T07-SF1.json'
        ref = json.loads(p.read_text()); ref['sql_sha256'] = '0' * 64
        del ref['digest']['sorted_row_hashes_sha256']
        self.write(str(p.relative_to(self.root)), ref)
        report = auxiliary_schema.audit(self.root)
        self.assertEqual(len(report['incompatible_cells']), 4)
        for row in report['cells']:
            if row['cell_id'] in report['incompatible_cells']:
                self.assertIn('SQL_IDENTITY_MISMATCH', row['errors'])
                self.assertIn('INCOMPLETE_REFERENCE_DIGEST', row['errors'])

    def test_missing_setting_cannot_shrink_denominator(self):
        p = self.root / 'config/auxiliary-preinvoke-catalog.json'
        c = json.loads(p.read_text()); c['cells'].pop('T07-sf1-m1769-n1')
        self.write(str(p.relative_to(self.root)), c)
        with self.assertRaisesRegex(ValueError, 'EXACT_124'):
            auxiliary_schema.audit(self.root)

    def test_t07_keeps_all_rows_and_only_decimal_literals(self):
        item = next(t for t in workloads.catalog()['operator_templates'] if t['template_id'] == 'T07')
        self.assertIn("CAST('0.125' AS DECIMAL(4,3))", item['sql'])
        self.assertEqual(item['sql'].count("CAST('1.00' AS DECIMAL(3,2))"), 2)
        self.assertNotIn('LIMIT', item['sql'])
        self.assertNotIn('WHERE', item['sql'])
        self.assertEqual(item['sql_sha256'], hashlib.sha256(item['sql'].encode()).hexdigest())


if __name__ == '__main__':
    unittest.main()
