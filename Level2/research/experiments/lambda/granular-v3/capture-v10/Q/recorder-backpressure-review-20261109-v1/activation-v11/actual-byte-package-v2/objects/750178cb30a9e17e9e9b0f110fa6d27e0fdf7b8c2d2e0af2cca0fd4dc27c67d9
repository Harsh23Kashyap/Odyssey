"""Hermetic regression tests for the production campaign historical-stress alias."""
import ast
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'config/campaign.json').is_file()
            and (parent / 'python/controller.py').is_file())
sys.path.insert(0, str(ROOT / 'python'))
import campaign

BASE_SHA256 = '3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
BASE_BYTES = 110982
BASE_OBJECT = ROOT / 'evidence/source/objects' / BASE_SHA256


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def _fn(tree, name):
    matches = [node for node in tree.body
               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
    if len(matches) != 1:
        raise AssertionError('expected one function: ' + name)
    return matches[0]


class QualificationStressAliasProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not BASE_OBJECT.is_file() or BASE_OBJECT.stat().st_size != BASE_BYTES or _sha(BASE_OBJECT) != BASE_SHA256:
            raise AssertionError('immutable 3e65 campaign baseline object missing or changed')
        cls.baseline_tree = ast.parse(BASE_OBJECT.read_bytes(), filename=str(BASE_OBJECT))
        cls.production_path = Path(campaign.__file__).resolve()
        cls.production_tree = ast.parse(cls.production_path.read_bytes(), filename=str(cls.production_path))

    def test_stress_proof_is_factored_without_changing_original_validation_block(self):
        old = _fn(self.baseline_tree, 'qualification_platform_evidence')
        helper = _fn(self.production_tree, '_platform_stress_evidence')
        self.assertEqual(ast.dump(ast.Module(body=old.body[4:9], type_ignores=[]), include_attributes=False),
                         ast.dump(ast.Module(body=helper.body[3:-1], type_ignores=[]), include_attributes=False))
        self.assertIn("'stress'", ast.dump(helper.body[2], include_attributes=False))
        qualification = _fn(self.production_tree, 'qualification_platform_evidence')
        self.assertEqual(sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                             and n.func.id == '_platform_stress_evidence' for n in ast.walk(qualification)), 1)

    def test_full_qualification_return_keeps_historical_module_reference(self):
        self._exercise_qualification(historical=True)

    def test_full_qualification_return_keeps_current_stress_mode(self):
        self._exercise_qualification(historical=False)

    def _exercise_qualification(self, historical):
        stress_ref = {'path': 'python/expected_failure_accounting.py', 'bytes': 17, 'sha256': 'a' * 64}
        fault_ref = {'path': 'python/expected_fault_accounting.py', 'bytes': 17, 'sha256': 'b' * 64}
        producer_ref = {'path': 'python/fault_capture_binding_producer_v3.py', 'bytes': 17, 'sha256': 'c' * 64}
        binding_ref = {'path': 'evidence/fault-capture/binding.json', 'bytes': 17, 'sha256': 'd' * 64}
        stress_accounting = {'module_ref': stress_ref, 'consumed_refs': []} if historical else None
        fault = SimpleNamespace(evaluate=lambda _root: {
            'status': 'FAULT_ACCOUNTING_VALIDATED', 'file_backed_fault_capture_verified': True,
            'scientific_sample_ids': [], 'platform_gate_eligible': False, 'platform_gate_written': False,
            'campaign_admission': False, 'full_platform_capture_claim': False,
            'module_ref': fault_ref, 'child_accounting_module_ref': producer_ref, 'consumed_refs': []})
        producer = SimpleNamespace(materialize_fault_capture_binding=lambda *_args: {
            'status': 'CAPTURE_EVIDENCE_BOUND', 'validation_status': 'FAULT_ACCOUNTING_VALIDATED',
            'written': False, 'binding_ref': binding_ref})
        proof = {'stress_mode': ('EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED'
                                 if historical else 'CURRENT_FULL_PLATFORM_CAPTURE_GATE'),
                 'stress_accounting': stress_accounting, 'stress_module_ref': stress_ref if historical else None,
                 'gate_raw': b'gate', 'gate_digest': 'e' * 64,
                 'receipt_raw': b'receipt' if historical else None}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(campaign, 'require_gate'), \
                 patch.object(campaign, '_platform_stress_evidence', return_value=proof), \
                 patch.object(campaign, '_load_pinned_qualification_accounting_module',
                              side_effect=[(fault, fault_ref), (producer, producer_ref)]), \
                 patch.object(campaign, '_validated_accounting_refs', side_effect=lambda _root, refs: refs):
                result = campaign.qualification_platform_evidence(root)
        self.assertEqual(result['stress_mode'], proof['stress_mode'])
        self.assertEqual(result['platform_gate_written'], False)
        if historical:
            self.assertEqual(result['source_refs'][0], stress_ref)
            self.assertIn(stress_ref, result['consumed_refs'])
        else:
            self.assertNotIn(stress_ref, result['source_refs'])

    def test_historical_alias_skips_redundant_child_but_runs_final_qualification(self):
        events = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            gate = root / 'evidence/gates/platform-stress.json'
            gate.parent.mkdir(parents=True)
            gate.write_bytes(b'exact-test-sentinel')
            sentinel = hashlib.sha256(gate.read_bytes()).hexdigest()
            def proof(selected_root):
                events.append(('proof', selected_root))
                return {'stress_mode': 'EXPECTED_FAILURES_ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED'}
            with patch.object(campaign, 'HISTORICAL_STRESS_GATE_SHA256', sentinel), \
                 patch.object(campaign, 'gate_path', return_value=gate), \
                 patch.object(campaign, 'digest', side_effect=lambda path: _sha(path)), \
                 patch.object(campaign, '_platform_stress_evidence', side_effect=proof), \
                 patch.object(campaign, 'require_gate', side_effect=lambda _root, name: events.append(('gate', name))):
                campaign._run_alias_commands(
                    [['stress'], ['platform', '--block', 'stress'], ['qualification']],
                    ['run', '--until', 'qualification'],
                    lambda command: events.append(('child', command[0]),), root)
        self.assertEqual([item[0:2] for item in events], [
            ('child', 'stress'), ('gate', 'stress'), ('proof', root.resolve()),
            ('child', 'qualification'), ('gate', 'qualification')])

    def test_bad_historical_proof_stops_before_any_later_child(self):
        events = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); gate = root / 'evidence/gates/platform-stress.json'
            gate.parent.mkdir(parents=True); gate.write_bytes(b'exact-test-sentinel')
            with patch.object(campaign, 'HISTORICAL_STRESS_GATE_SHA256', _sha(gate)), \
                 patch.object(campaign, 'gate_path', return_value=gate), \
                 patch.object(campaign, 'digest', side_effect=_sha), \
                 patch.object(campaign, '_platform_stress_evidence', side_effect=ValueError('proof rejected')):
                with self.assertRaisesRegex(ValueError, 'proof rejected'):
                    campaign._run_alias_commands(
                        [['platform', '--block', 'stress'], ['qualification']],
                        ['run', '--until', 'qualification'], lambda command: events.append(command), root)
        self.assertEqual(events, [])

    def test_current_stress_and_every_other_gate_keep_ordinary_child_path(self):
        events = []
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); gate = root / 'evidence/gates/platform-stress.json'
            gate.parent.mkdir(parents=True); gate.write_bytes(b'current-gate')
            with patch.object(campaign, 'HISTORICAL_STRESS_GATE_SHA256', 'f' * 64), \
                 patch.object(campaign, 'gate_path', return_value=gate), \
                 patch.object(campaign, 'digest', side_effect=_sha), \
                 patch.object(campaign, '_platform_stress_evidence', side_effect=AssertionError('must not use historical proof')), \
                 patch.object(campaign, 'require_gate', side_effect=lambda _root, name: events.append(('gate', name))):
                campaign._run_alias_commands(
                    [['platform', '--block', 'stress'], ['platform', '--block', 'overhead']],
                    ['run', '--until', 'qualification'], lambda command: events.append(('child', command[0])), root)
        self.assertEqual(events, [('child', 'platform'), ('gate', 'platform-stress'),
                                  ('child', 'platform'), ('gate', 'platform-overhead')])

    def test_other_gate_failure_blocks_next_child(self):
        events = []
        def fail(_root, name): raise ValueError('gate:' + name)
        with patch.object(campaign, 'require_gate', side_effect=fail):
            with self.assertRaisesRegex(ValueError, 'gate:platform-overhead'):
                campaign._run_alias_commands(
                    [['platform', '--block', 'overhead'], ['qualification']],
                    ['run', '--until', 'qualification'], lambda command: events.append(command), ROOT)
        self.assertEqual(events, [['platform', '--block', 'overhead']])

    def test_direct_dispatch_is_identical_to_pinned_baseline(self):
        old = _fn(self.baseline_tree, 'dispatch')
        current = _fn(self.production_tree, 'dispatch')
        def platform_branch(fn):
            return next(node for node in ast.walk(fn) if isinstance(node, ast.If)
                        and ast.unparse(node.test) == "command == 'platform'")
        self.assertEqual(ast.dump(platform_branch(old), include_attributes=False),
                         ast.dump(platform_branch(current), include_attributes=False))


if __name__ == '__main__':
    unittest.main()
