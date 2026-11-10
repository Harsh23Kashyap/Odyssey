import types
from unittest.mock import patch
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import shutil
import tempfile
import unittest

def find_cap_root(start):
    for candidate in (Path(start).resolve(), *Path(start).resolve().parents):
        if (candidate / 'config/campaign.json').is_file() and (candidate / 'python/controller.py').is_file():
            return candidate
    raise AssertionError('CAP_ROOT_NOT_FOUND')


CAP = find_cap_root(__file__)
sys.path.insert(0, str(CAP / 'python'))
STAGED_PYTHON = CAP / 'Q/runtime99-v8-controller-transition-v1/source-contract/staged/python'
if STAGED_PYTHON.is_dir():
    sys.path.insert(0, str(STAGED_PYTHON))
import auxiliary_schema
import workloads
import auxiliary_roles
import t_witness
from actions import digest


def schema(native='Decimal128(38, 6)', name='amount'):
    return 'Schema { fields: [Field { name: ' + json.dumps(name) + ', data_type: ' + native + ', nullable: false, dict_id: 0, dict_is_ordered: false, metadata: {} }], metadata: {} }'


def load_production_auxiliary_roles_for_bound_test():
    source = (CAP / 'python/auxiliary_roles.py').resolve()
    spec = importlib.util.spec_from_file_location(
        'capture_v10_production_auxiliary_roles_bound_test', source)
    if spec is None or spec.loader is None:
        raise AssertionError('PRODUCTION_AUXILIARY_ROLES_IMPORT_SPEC_MISSING')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(module.__file__).resolve() != source:
        raise AssertionError('PRODUCTION_AUXILIARY_ROLES_IMPORT_ORIGIN_CHANGED')
    return module


class AuxiliarySchemaTests(unittest.TestCase):

    def test_bound_accepts_hash_only_and_exact_size_references(self):
        bound = load_production_auxiliary_roles_for_bound_test().bound
        relative = 'evidence/references/auxiliary/ref.json'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b'{"fixture":"reference"}'
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()

        self.assertEqual(bound(self.root, {'path': relative, 'sha256': digest}), path)
        self.assertEqual(bound(self.root, {'path': relative, 'sha256': digest,
                                          'bytes': len(payload)}), path)

    def test_bound_size_is_a_nonnegative_exact_integer_and_zero_is_valid(self):
        bound = load_production_auxiliary_roles_for_bound_test().bound
        relative = 'evidence/references/auxiliary/empty.json'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'')
        digest = hashlib.sha256(b'').hexdigest()
        self.assertEqual(bound(self.root, {'path': relative, 'sha256': digest, 'bytes': 0}), path)

        for invalid_size in (True, False, 0.0, 1.5, -1):
            with self.subTest(invalid_size=invalid_size):
                with self.assertRaisesRegex(ValueError, 'T_REFERENCE_SIZE_INVALID'):
                    bound(self.root, {'path': relative, 'sha256': digest,
                                      'bytes': invalid_size})

    def test_bound_rejects_declared_size_mismatch_and_extra_reference_fields(self):
        bound = load_production_auxiliary_roles_for_bound_test().bound
        relative = 'evidence/references/auxiliary/ref.json'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b'bound-size-check'
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()

        with self.assertRaisesRegex(ValueError, 'T_REFERENCE_SIZE_CHANGED'):
            bound(self.root, {'path': relative, 'sha256': digest, 'bytes': len(payload) + 1})
        with self.assertRaisesRegex(ValueError, 'T_REFERENCE_FIELDS'):
            bound(self.root, {'path': relative, 'sha256': digest, 'bytes': len(payload),
                              'unexpected': 'not part of the reference contract'})

    def test_bound_rejects_absolute_traversal_reserve_and_confirmation_paths(self):
        bound = load_production_auxiliary_roles_for_bound_test().bound
        relative = 'evidence/references/auxiliary/ref.json'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b'path-scope-check'
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        unsafe_paths = (
            str(path),
            '../outside.json',
            'evidence/reserve/object.json',
            'evidence/confirmation/object.json',
        )
        for unsafe_path in unsafe_paths:
            with self.subTest(unsafe_path=unsafe_path):
                with self.assertRaisesRegex(ValueError, 'T_REFERENCE_SCOPE'):
                    bound(self.root, {'path': unsafe_path, 'sha256': digest})

    def test_bound_rejects_wrong_or_malformed_sha256(self):
        bound = load_production_auxiliary_roles_for_bound_test().bound
        relative = 'evidence/references/auxiliary/ref.json'
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = b'hash-binding-check'
        path.write_bytes(payload)

        for incorrect_sha in ('0' * 64, 'not-a-sha256', None):
            with self.subTest(incorrect_sha=incorrect_sha):
                with self.assertRaisesRegex(ValueError, 'T_REFERENCE_CHANGED'):
                    bound(self.root, {'path': relative, 'sha256': incorrect_sha})

    def test_qualification_artifacts_uses_operation_generation_for_auxiliary(self):
        auxiliary = load_production_auxiliary_roles_for_bound_test()

        class StopAtResolver(Exception):
            pass

        for mode, expected_layer_calls in (('cloudwatch_only', 0), ('external_layer', 1)):
            with self.subTest(mode=mode):
                calls = {'build': [], 'resolver': []}
                worker_path = object()
                layer_path = object()
                controller = types.ModuleType('controller')
                controller.build_artifact_path = lambda root, key, legacy: (
                    calls['build'].append((root, key, legacy)) or
                    (worker_path if key == 'worker_package_path' else layer_path))
                controller.platform_capture_mode = lambda config: mode

                def record_resolver(name):
                    def resolve(root, config, worker, layer, *args, **kwargs):
                        calls['resolver'].append((root, config, worker, layer, name, kwargs))
                        raise StopAtResolver()
                    return resolve

                controller.resolve_operation_generation = record_resolver('resolve_operation_generation')
                controller.resolve_controller_generation = record_resolver('resolve_controller_generation')
                deployment_generation = types.ModuleType('deployment_generation')
                deployment_generation.resolve_generation = lambda *a, **k: self.fail('unexpected generation resolver')
                deployment_generation.load_generation_index = lambda *a, **k: self.fail('generation index read')
                worker_roles = types.ModuleType('worker_roles')
                worker_roles.load_output_role = lambda *a, **k: self.fail('worker evidence read')
                worker_roles.select_worker_role = lambda *a, **k: self.fail('worker selector used')
                config = object()
                expected_build = [(self.root, 'worker_package_path', 'worker.zip')]
                expected_layer = None
                if expected_layer_calls:
                    expected_build.append((self.root, 'telemetry_layer_path', 'telemetry-layer.zip'))
                    expected_layer = layer_path

                with patch.dict(sys.modules, {
                    'controller': controller,
                    'deployment_generation': deployment_generation,
                    'worker_roles': worker_roles,
                }):
                    with self.assertRaises(StopAtResolver):
                        auxiliary.qualification_artifacts(
                            self.root, config, Path(auxiliary.T_MANIFEST))

                self.assertEqual(calls['build'], expected_build)
                self.assertEqual(calls['resolver'], [(
                    self.root, config, worker_path, expected_layer,
                    'resolve_operation_generation', {'purpose': 'auxiliary'})])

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


class CurrentT01WitnessIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_cap = Path(__import__('os').environ.get('EDINBURGH_TEST_SOURCE_ROOT') or find_cap_root(__file__)).resolve()
        cls.fixture_tmp = tempfile.TemporaryDirectory(prefix='historical-t01-physical-fixture-')
        cls.addClassCleanup(cls.fixture_tmp.cleanup)
        cls.cap = Path(cls.fixture_tmp.name) / 'fixture-root'
        cls.cap.mkdir()
        def copy_ref(ref, *, source=None):
            rel = Path(ref['path'])
            if rel.is_absolute() or '..' in rel.parts or any('reserve' in part for part in rel.parts):
                raise AssertionError('UNSAFE_HISTORICAL_TEST_FIXTURE_REF')
            from_path = (source or cls.source_cap) / rel
            if rel.as_posix() == 'evidence/source/freeze.json':
                from_path = cls.source_cap / 'Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json'
            raw = from_path.read_bytes()
            if ('bytes' in ref and len(raw) != ref['bytes']) or hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise AssertionError('HISTORICAL_TEST_FIXTURE_REF_MISMATCH:' + rel.as_posix())
            target = cls.cap / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            return target
        qsrc = cls.source_cap / 'Q/current-t01-bootstrap-witness-v7'
        qdst = cls.cap / 'Q/current-t01-bootstrap-witness-v7'
        shutil.copytree(qsrc, qdst, symlinks=False)
        review_src = qsrc / 'root-review-v7.json'
        review = json.loads(review_src.read_bytes())
        contract = json.loads((qsrc / 'contract-v7.json').read_bytes())
        refrows = list(review['pinned_files'].values())
        refrows.extend(contract['current_w_build'][name] for name in ('worker_zip_ref', 'build_manifest_ref', 'layer_zip_ref'))
        refrows.append(t_witness.CURRENT_RAW_AUDIT_REF)
        refrows.extend(t_witness.FIXED_WITNESS_REFS.values())
        refrows.append({'path': t_witness.REFERENCE['path'], 'bytes': (cls.source_cap / t_witness.REFERENCE['path']).stat().st_size,
                        'sha256': t_witness.REFERENCE['sha256']})
        preservation_ref = {'path': 'Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json',
                            'bytes': 1502,
                            'sha256': 'f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b'}
        preservation = json.loads((cls.source_cap / preservation_ref['path']).read_bytes())
        stored_freeze = next(row['preserved_ref'] for row in preservation['files']
                             if row['historical_ref']['path'] == 'evidence/source/freeze.json')
        refrows.extend((preservation_ref, stored_freeze))
        for ref in refrows:
            copy_ref(ref)
        # Confirm the old root-freeze pin is served from the retained immutable snapshot, not current CAP freeze.
        freeze_pin = review['pinned_files']['worker_source_freeze']
        copied_freeze = cls.cap / freeze_pin['path']
        if hashlib.sha256(copied_freeze.read_bytes()).hexdigest() != freeze_pin['sha256']:
            raise AssertionError('HISTORICAL_FREEZE_SNAPSHOT_NOT_RESTORED')
        cls.run_root = cls.cap / 'Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677'
        cls.review = cls.cap / 'Q/current-t01-bootstrap-witness-v7/root-review-v7.json'
        cls.audit = cls.cap / 'Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json'

    def ref(self, path):
        raw = path.read_bytes()
        return {'path': path.relative_to(self.cap).as_posix(), 'bytes': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest()}

    def current_qualification(self):
        names = {
            'contract': self.cap / 'Q/current-t01-bootstrap-witness-v7/contract-v7.json',
            'request_plan': self.cap / 'Q/current-t01-bootstrap-witness-v7/request-plan-v7.json',
            'witness': self.run_root / 'witness-v1.json',
            'terminal': self.run_root / 'terminal.json',
            'root_review': self.review,
            'input_fetch_receipt': self.run_root / 'input-fetch.json',
            'image_fetch_receipt': self.run_root / 'image-fetch.json',
            'overlay_fetch_receipt': self.run_root / 'overlay-fetch.json',
            'hosted_run_receipt': self.run_root / 'hosted-run-provenance.json',
        }
        return {
            'scope': 'LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY',
            'bootstrap_helper_memory_qualified': False,
            'local_t_witness_chain': dict(t_witness.FIXED_WITNESS_REFS),
            'legacy_t_witness_identity': {'source_freeze_sha256': t_witness.FIXED_WITNESS_REFS['worker_source_freeze']['sha256']},
            'current_w_t01_bootstrap_chain': {key: self.ref(path) for key, path in names.items()},
            'current_w_t01_raw_audit': self.ref(self.audit),
        }

    def load_production_t_witness_candidate(self):
        candidate_path = Path(__file__).resolve().parents[1] / 'python/t_witness.py'
        spec = importlib.util.spec_from_file_location('production_t_witness_historical_binding_candidate', candidate_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_production_candidate_binds_preserved_freeze_and_returns_closure_provenance(self):
        candidate = self.load_production_t_witness_candidate()
        qualification = self.current_qualification()
        identity = {'package_sha256': candidate.CURRENT_W['worker_zip_sha256'],
                    'telemetry_layer_sha256': candidate.CURRENT_W['telemetry_layer_sha256'],
                    'source_freeze_sha256': candidate.CURRENT_W['source_manifest_sha256']}
        # Emulate the advanced mutable CAP freeze while preserving the historical review's exact bytes under Q.
        shutil.copyfile(self.source_cap / 'evidence/source/freeze.json', self.cap / 'evidence/source/freeze.json')
        refs = candidate.validate(self.cap, qualification, identity, auxiliary_roles.bound)
        by_path = {row['path']: row for row in refs}
        self.assertEqual(by_path[candidate.HISTORICAL_T01_PRESERVED_FREEZE_REF['path']],
                         candidate.HISTORICAL_T01_PRESERVED_FREEZE_REF)
        self.assertEqual(by_path[candidate.HISTORICAL_T01_PRESERVATION_RECEIPT_REF['path']],
                         candidate.HISTORICAL_T01_PRESERVATION_RECEIPT_REF)
        self.assertNotIn('evidence/source/freeze.json', by_path)
        self.assertIn(qualification['current_w_t01_bootstrap_chain']['root_review']['path'], by_path)
        self.assertIn(qualification['current_w_t01_raw_audit']['path'], by_path)
        self.assertNotEqual(hashlib.sha256((self.cap / 'evidence/source/freeze.json').read_bytes()).hexdigest(),
                            candidate.HISTORICAL_T01_FREEZE_PIN['sha256'])

    def test_production_candidate_rejects_changed_preserved_freeze_and_receipt(self):
        candidate = self.load_production_t_witness_candidate()
        qualification = self.current_qualification()
        identity = {'package_sha256': candidate.CURRENT_W['worker_zip_sha256'],
                    'telemetry_layer_sha256': candidate.CURRENT_W['telemetry_layer_sha256'],
                    'source_freeze_sha256': candidate.CURRENT_W['source_manifest_sha256']}
        snapshot = self.cap / candidate.HISTORICAL_T01_PRESERVED_FREEZE_REF['path']
        snapshot_raw = snapshot.read_bytes(); snapshot.write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'T_REFERENCE_CHANGED'):
            candidate.validate(self.cap, qualification, identity, auxiliary_roles.bound)
        snapshot.write_bytes(snapshot_raw)
        receipt = self.cap / candidate.HISTORICAL_T01_PRESERVATION_RECEIPT_REF['path']
        receipt_raw = receipt.read_bytes(); receipt.write_bytes(receipt_raw + b' ')
        with self.assertRaisesRegex(ValueError, 'T_REFERENCE_CHANGED'):
            candidate.validate(self.cap, qualification, identity, auxiliary_roles.bound)
        receipt.write_bytes(receipt_raw)

    def test_actual_root_audited_current_t01_and_legacy_257_paths_both_validate(self):
        candidate = self.load_production_t_witness_candidate()
        qualification = self.current_qualification()
        identity = {'package_sha256': candidate.CURRENT_W['worker_zip_sha256'],
                    'telemetry_layer_sha256': candidate.CURRENT_W['telemetry_layer_sha256'],
                    'source_freeze_sha256': candidate.CURRENT_W['source_manifest_sha256']}
        refs = candidate.validate(self.cap, qualification, identity, auxiliary_roles.bound)
        paths = {row['path'] for row in refs}
        self.assertIn(self.audit.relative_to(self.cap).as_posix(), paths)
        self.assertIn(self.run_root.joinpath('witness-v1.json').relative_to(self.cap).as_posix(), paths)
        self.assertIn(candidate.FIXED_WITNESS_REFS['verified_result']['path'], paths)
        review = json.loads(self.review.read_bytes())
        for name, code_ref in review['pinned_files'].items():
            if name == 'worker_source_freeze':
                self.assertEqual(code_ref, candidate.HISTORICAL_T01_FREEZE_PIN)
                self.assertIn(candidate.HISTORICAL_T01_PRESERVED_FREEZE_REF['path'], paths)
                self.assertIn(candidate.HISTORICAL_T01_PRESERVATION_RECEIPT_REF['path'], paths)
                self.assertNotIn(code_ref['path'], paths)
            else:
                self.assertIn(code_ref['path'], paths)
        self.assertEqual(len(paths), len(refs))

    def test_current_t01_requires_exact_root_raw_audit_not_only_pre_run_approval(self):
        qualification = self.current_qualification()
        qualification['current_w_t01_raw_audit']['sha256'] = '0' * 64
        identity = {'package_sha256': t_witness.CURRENT_W['worker_zip_sha256'],
                    'telemetry_layer_sha256': t_witness.CURRENT_W['telemetry_layer_sha256']}
        with self.assertRaisesRegex(ValueError, 'CURRENT_W_T01_RAW_AUDIT_REF_REQUIRED'):
            t_witness.validate(self.cap, qualification, identity, auxiliary_roles.bound)

    def test_current_t01_worker_identity_must_match_role_worker(self):
        qualification = self.current_qualification()
        wrong_identity = {'package_sha256': '0' * 64,
                          'telemetry_layer_sha256': t_witness.CURRENT_W['telemetry_layer_sha256'],
                          'source_freeze_sha256': t_witness.CURRENT_W['source_manifest_sha256']}
        with self.assertRaisesRegex(ValueError, 'CURRENT_W_T01_NOT_THE_SHARED_DEPLOYED_WORKER'):
            t_witness.validate(self.cap, qualification, wrong_identity, auxiliary_roles.bound)

    def test_current_t01_requires_caller_shared_identity_and_legacy_witness(self):
        qualification = self.current_qualification()
        identity = {'package_sha256': t_witness.CURRENT_W['worker_zip_sha256'],
                    'telemetry_layer_sha256': t_witness.CURRENT_W['telemetry_layer_sha256'],
                    'source_freeze_sha256': t_witness.CURRENT_W['source_manifest_sha256']}
        with self.assertRaisesRegex(ValueError, 'CURRENT_W_T01_SHARED_IDENTITY_REQUIRED'):
            t_witness.validate(self.cap, qualification, None, auxiliary_roles.bound)
        qualification.pop('local_t_witness_chain')
        with self.assertRaisesRegex(ValueError, 'CURRENT_T01_LEGACY_WITNESS_REQUIRED'):
            t_witness.validate(self.cap, qualification, identity, auxiliary_roles.bound)

    def test_legacy_only_call_still_requires_its_original_shared_identity(self):
        qualification = self.current_qualification()
        legacy_only = {'scope': qualification['scope'],
                       'bootstrap_helper_memory_qualified': False,
                       'local_t_witness_chain': qualification['local_t_witness_chain']}
        with self.assertRaisesRegex(ValueError, 'T_WITNESS_WORKER_SOURCE_CHANGED'):
            t_witness.validate(self.cap, legacy_only,
                               {'source_freeze_sha256': '0' * 64}, auxiliary_roles.bound)

    def test_qualification_artifact_closure_keeps_legacy_and_current_audit_refs(self):
        refs = auxiliary_roles.t_witness_artifact_refs(self.current_qualification())
        paths = {row['path'] for row in refs}
        self.assertIn(t_witness.FIXED_WITNESS_REFS['verified_result']['path'], paths)
        self.assertIn('Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json', paths)
        self.assertIn(self.ref(self.run_root / 'witness-v1.json')['path'], paths)

    def test_qualification_artifact_closure_refuses_missing_current_audit(self):
        qualification = self.current_qualification()
        qualification.pop('current_w_t01_raw_audit')
        with self.assertRaisesRegex(ValueError, 'CURRENT_W_T01_RAW_AUDIT_REF_REQUIRED'):
            auxiliary_roles.t_witness_artifact_refs(qualification)
