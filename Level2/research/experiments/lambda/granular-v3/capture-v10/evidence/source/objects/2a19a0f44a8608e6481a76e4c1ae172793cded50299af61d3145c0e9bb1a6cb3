"""Synthetic-only contract tests for the staged current-confirmation closure path.

These fixtures exercise closure boundaries and never claim native qualification.
"""
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

CANDIDATE = Path(__file__).resolve().parents[1] / 'python/model_production_adapter/population_assembler.py'
spec = importlib.util.spec_from_file_location('candidate_population_assembler', CANDIDATE)
assembler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assembler)

CAMPAIGN = 'lambda-granular-v3-capture-r10'
LEDGER = 'evidence/raw/confirmation.jsonl'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_bytes(root, relative, raw):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path


def write_json(root, relative, value):
    return write_bytes(root, relative, json.dumps(value, sort_keys=True, separators=(',', ':')).encode() + b'\n')


def ref(root, path, allow_confirmation=False):
    return assembler.reference(root, path, allow_confirmation=allow_confirmation)


class ConfirmationClosureContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.ledger_rows = []
        self.records = []
        self.attempt_inputs = {}
        self.ledger_ref = None
        self.artifacts = None

        freeze_path = write_json(self.root, 'evidence/source/freeze.json', {'schema': 'synthetic-test-only'})
        freeze_ref = ref(self.root, freeze_path)
        write_json(self.root, 'evidence/qualification/admission.json', {
            'status': 'ADMITTED', 'campaign_id': CAMPAIGN,
            'source_freeze_sha256': freeze_ref['sha256']})
        mapping_path = write_json(self.root, 'evidence/qualification/mapping.json', {'fixture': True})
        protocol_path = write_json(self.root, 'python/model_production_adapter/analysis/model-protocol.json', {'fixture': True})
        self.common = {
            'mapping': ref(self.root, mapping_path),
            'admission': ref(self.root, 'evidence/qualification/admission.json'),
            'source_freeze': freeze_ref,
            'protocol': ref(self.root, protocol_path),
        }
        self._add_attempt('a-confirm-pass', 'Q1-sf1-m6144-n1', True)
        self._add_attempt('b-confirm-excluded', 'Q2-sf1-m6144-n1', False)
        ledger_raw = b''.join(json.dumps(row, sort_keys=True, separators=(',', ':')).encode() + b'\n'
                              for row in self.ledger_rows)
        write_bytes(self.root, LEDGER, ledger_raw)
        self.ledger_ref = ref(self.root, LEDGER, allow_confirmation=True)
        self.artifacts = dict(self.common, ledger=self.ledger_ref)

    def tearDown(self):
        self.temp.cleanup()

    def _add_attempt(self, aid, cell, eligible):
        expected = {}
        identity_refs = {}
        for role in ('build', 'config', 'sql', 'data', 'reference'):
            path = write_bytes(self.root, f'evidence/identity/{aid}/{role}.bin', (role + aid).encode())
            identity_refs[role] = ref(self.root, path)
            expected[role] = identity_refs[role]['sha256']
        request_path = write_json(self.root, f'evidence/attempts/confirmation/{cell}/{aid}/request.json', {
            'attempt_id': aid, 'block': 'confirmation', 'cell_id': cell, 'campaign_id': CAMPAIGN,
            'spec': {'query': cell[:2]}, 'expected_identities': expected})
        request_ref = ref(self.root, request_path, allow_confirmation=True)
        self.ledger_rows.extend([
            {'record_type': 'DISPATCH', 'attempt_id': aid, 'block': 'confirmation', 'cell_id': cell,
             'request_path': request_ref['path'], 'request_sha256': request_ref['sha256']},
            {'record_type': 'OUTCOME', 'attempt_id': aid, 'block': 'confirmation', 'cell_id': cell,
             'qualification': {'benchmark_eligible': eligible}},
        ])
        self.records.append({
            'attempt_id': aid, 'block': 'confirmation', 'cell_id': cell, 'campaign_id': CAMPAIGN,
            'source_ledger': LEDGER, 'source_sha256': None, 'benchmark_eligible': eligible,
            'cohort': 'retained' if eligible else 'excluded'})
        self.attempt_inputs[aid] = {
            'request': request_ref, 'identity_artifacts': identity_refs, 'bound_evidence_refs': [],
            'issuer_inputs': ({'block': 'confirmation', 'ledger_relative': LEDGER} if eligible
                              else {'ledger_ref': self.ledger_ref})}

    def _bind_after_ledger(self):
        raw = (self.root / LEDGER).read_bytes()
        ledger_sha = sha(raw)
        for record in self.records:
            record['source_sha256'] = ledger_sha
        for row in self.ledger_rows:
            if row['record_type'] == 'OUTCOME':
                row['qualification']['benchmark_eligible'] = row['qualification']['benchmark_eligible']
        # Rebuild ledger and request bindings after fixture rows exist.
        raw = b''.join(json.dumps(row, sort_keys=True, separators=(',', ':')).encode() + b'\n'
                       for row in self.ledger_rows)
        write_bytes(self.root, LEDGER, raw)
        self.ledger_ref = ref(self.root, LEDGER, allow_confirmation=True)
        self.artifacts['ledger'] = self.ledger_ref
        for aid, row_inputs in self.attempt_inputs.items():
            row_inputs['issuer_inputs'] = ({'block': 'confirmation', 'ledger_relative': LEDGER}
                                           if row_inputs['issuer_inputs'].get('block') == 'confirmation'
                                           else {'ledger_ref': self.ledger_ref})
        for record in self.records:
            record['source_sha256'] = self.ledger_ref['sha256']
        feasibility = {'source_sha256': self.ledger_ref['sha256'],
                       'cells': {r['cell_id']: {'spec': {'query': r['cell_id'][:2]}} for r in self.records}}
        feasibility_path = write_json(self.root, 'evidence/qualification/confirmation-feasibility.json', feasibility)
        self.records_ref = None
        self.artifacts['feasibility'] = ref(self.root, feasibility_path, allow_confirmation=True)

    def _call_assemble(self, records=None, block='confirmation_current', allow_confirmation=True,
                       ledger_ref_override=None, output=None, exporter_override=None):
        self._bind_after_ledger()
        selected = records if records is not None else self.records
        artifacts = dict(self.artifacts)
        if ledger_ref_override is not None:
            artifacts['ledger'] = ledger_ref_override
        calls = {'native': [], 'excluded': []}

        def exporter(block_arg, out):
            self.assertEqual(block_arg, 'confirmation')
            out.parent.mkdir(parents=True, exist_ok=True)
            actual = []
            by_id = {r['attempt_id']: r for r in selected}
            for row in self.ledger_rows:
                if row['record_type'] == 'OUTCOME' and row['attempt_id'] in by_id:
                    actual.append(by_id[row['attempt_id']])
            out.write_bytes(b''.join(json.dumps(r, sort_keys=True, separators=(',', ':')).encode() + b'\n'
                                     for r in actual))
            cells = self.root / LEDGER
            cells_path = out.with_suffix('.cells.json')
            cells_path.write_text(json.dumps({'source_sha256': sha(cells.read_bytes()),
                                              'cells': {r['cell_id']: {'spec': {'query': r['cell_id'][:2]}}
                                                        for r in actual}}, sort_keys=True))
            return {'records': ref(self.root, out), 'feasibility': ref(self.root, cells_path)}

        def issue_native(record, inputs):
            calls['native'].append((record['block'], inputs.get('block'), inputs.get('ledger_relative')))
            return {'record_sha256': sha(json.dumps(record, sort_keys=True).encode()),
                    'native_issuer': {'schema': 'NATIVE_QUALIFICATION_SIDECAR_V2', 'fixture_only': True}}

        def issue_excluded(record, inputs):
            calls['excluded'].append((record['block'], inputs.get('ledger_ref', {}).get('path')))
            return {'record_sha256': sha(json.dumps(record, sort_keys=True).encode()),
                    'native_issuer': {'schema': 'EXCLUDED_NATIVE_RECORD_V2', 'fixture_only': True}}

        def sign(value, field):
            signed = dict(value)
            signed[field] = sha(assembler.canonical(value))
            return signed

        verified = []
        def verify(value):
            verified.append(value)
            self.assertEqual(value['block'], 'confirmation_current')
            self.assertEqual({r['block'] for r in selected}, {'confirmation'})
            return True

        manifest = assembler.assemble(
            self.root, block=block, artifacts=artifacts,
            catalog_sha256='a' * 64, campaign_id=CAMPAIGN,
            target_boundary='application-future-wall-v1', repetitions=1,
            attempt_inputs=self.attempt_inputs, exporter=exporter_override or exporter,
            native_issuer=issue_native, excluded_issuer=issue_excluded,
            verify_authority=verify, sign=sign,
            output=output or 'evidence/qualification/model-inputs4/current-evaluation-inputs/manifest.json',
            allow_confirmation=allow_confirmation)
        return manifest, calls

    def test_current_manifest_preserves_confirmation_rows_and_all_attempts(self):
        manifest, calls = self._call_assemble()
        self.assertEqual(manifest['block'], 'confirmation_current')
        self.assertEqual(set(manifest['attempts']), {'a-confirm-pass', 'b-confirm-excluded'})
        self.assertEqual({r['block'] for r in self.records}, {'confirmation'})
        self.assertEqual(calls['native'], [('confirmation', 'confirmation', LEDGER)])
        self.assertEqual(calls['excluded'], [('confirmation', LEDGER)])
        self.assertEqual(manifest['schema'], 'STAGED_MODEL_INPUT_CLOSURE_V1')

    def test_confirmation_paths_require_explicit_opt_in_and_still_reject_reserve(self):
        req = self.root / 'evidence/attempts/confirmation/Q1/attempt/request.json'
        write_json(self.root, str(req.relative_to(self.root)), {'ok': True})
        with self.assertRaisesRegex(ValueError, 'PROTECTED_REFERENCE'):
            assembler.reference(self.root, req)
        self.assertEqual(assembler.reference(self.root, req, True)['path'],
                         'evidence/attempts/confirmation/Q1/attempt/request.json')
        sealed = write_json(self.root, 'evidence/sealed-reserve/attempt/request.json', {'secret': True})
        with self.assertRaisesRegex(ValueError, 'PROTECTED_REFERENCE'):
            assembler.reference(self.root, sealed, True)

    def test_current_manifest_requires_explicit_scope_opt_in(self):
        with self.assertRaisesRegex(ValueError, 'CONFIRMATION_SCOPE_OPT_IN'):
            self._call_assemble(allow_confirmation=False)

    def test_current_ledger_must_be_exact_confirmation_source(self):
        wrong = write_bytes(self.root, 'evidence/qualification/copied-ledger.jsonl',
                            (self.root / LEDGER).read_bytes())
        with self.assertRaisesRegex(ValueError, 'CONFIRMATION_CANONICAL_LEDGER'):
            self._call_assemble(ledger_ref_override=ref(self.root, wrong, True))

    def test_records_cannot_be_relabelled_to_current_block(self):
        changed = [dict(r, block='confirmation_current') for r in self.records]
        with self.assertRaisesRegex(ValueError, 'RECORD_SUBJECT'):
            self._call_assemble(records=changed)

    def test_protected_output_namespaces_fail_before_export_or_directory_creation(self):
        for relative in (
            'evidence/reserve/output/manifest.json',
            'evidence/sealed-review/output/manifest.json',
            'evidence/confirmation/output/manifest.json',
        ):
            with self.subTest(relative=relative):
                called = []
                output = self.root / relative
                def exporter(block, path):
                    called.append((block, path))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text('{}\n')
                    return {}
                with self.assertRaisesRegex(ValueError, 'PROTECTED_OUTPUT'):
                    self._call_assemble(output=relative, exporter_override=exporter)
                self.assertEqual(called, [])
                self.assertFalse(output.parent.exists())


    def test_binding_operation_requires_frozen_confirmation_gates_before_source_check(self):
        import importlib.util
        import sys
        import types
        package_name = 'candidate_model_production_adapter'
        package = types.ModuleType(package_name)
        package.__path__ = [str(CANDIDATE.parents[0])]
        sys.modules[package_name] = package
        pipeline = types.ModuleType(package_name + '.pipeline')
        sys.modules[pipeline.__name__] = pipeline
        subpath = CANDIDATE.parents[0] / 'population.py'
        module_spec = importlib.util.spec_from_file_location(package_name + '.population', subpath)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_spec.name] = module
        module_spec.loader.exec_module(module)
        seen = []
        class StopAfterGates(Exception):
            pass
        def require_gate(root, gate):
            seen.append(gate)
        def verify_sources(root):
            raise StopAfterGates()
        spec = {
            'schema': 'NATIVE_MODEL_POPULATION_BINDING_V1', 'evidence_mode': 'NATIVE_CAPTURE',
            'block': 'confirmation_current', 'artifacts': {'ledger': {'path': LEDGER}},
            'catalog_sha256': 'a' * 64, 'campaign_id': CAMPAIGN, 'target_boundary': 'native-v1',
            'repetitions': 1, 'attempt_inputs': {}, 'output': 'evidence/qualification/model-inputs4/current/manifest.json'
        }
        try:
            with self.assertRaises(StopAfterGates):
                module.execute_binding_spec(self.root, spec, {'campaign_id': CAMPAIGN}, require_gate, verify_sources)
            self.assertEqual(seen, ['freeze-source', 'build', 'qualification', 'operator-mapping',
                                    'freeze', 'confirmation', 'platform-confirmation'])
        finally:
            sys.modules.pop(module_spec.name, None)
            sys.modules.pop(pipeline.__name__, None)
            sys.modules.pop(package_name, None)

    def test_standalone_api_cannot_bypass_confirmation_campaign_gates(self):
        import importlib.util
        import sys
        import types
        package_name = 'candidate_model_production_adapter'
        package = types.ModuleType(package_name)
        package.__path__ = [str(CANDIDATE.parents[0])]
        sys.modules[package_name] = package
        subpath = CANDIDATE.parents[0] / 'population.py'
        module_spec = importlib.util.spec_from_file_location(package_name + '.population', subpath)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_spec.name] = module
        module_spec.loader.exec_module(module)
        try:
            with self.assertRaisesRegex(ValueError, 'CONFIRMATION_REQUIRES_GATED_CAMPAIGN_OPERATION'):
                module.native_assemble(self.root, block='confirmation_current')
        finally:
            sys.modules.pop(module_spec.name, None)
            sys.modules.pop(package_name, None)


if __name__ == '__main__':
    unittest.main(verbosity=2)
