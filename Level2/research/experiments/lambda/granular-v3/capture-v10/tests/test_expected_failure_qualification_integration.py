import json
from pathlib import Path
import sys
import tempfile
import shutil
import unittest
from unittest.mock import patch

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'config/campaign.json').is_file()
            and (parent / 'python/controller.py').is_file())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import campaign
import expected_failure_accounting as stress_accounting_module
import expected_fault_accounting as fault_accounting_module


class ExpectedFailureQualificationIntegrationTests(unittest.TestCase):
    def test_exact_historical_stress_gate_is_accounted_without_completeness_promotion(self):
        inert_fault_account = {
            'file_backed_fault_capture_verified': True,
            'scientific_sample_ids': [], 'platform_gate_eligible': False,
            'platform_gate_written': False, 'campaign_admission': False,
            'full_platform_capture_claim': False, 'status': 'STUB_VALIDATED',
        }
        gate_raw = (ROOT / 'evidence/gates/platform-stress.json').read_bytes()
        receipt_raw = (ROOT / campaign.HISTORICAL_STRESS_RECEIPT_PATH).read_bytes()
        self.assertEqual(__import__('hashlib').sha256(gate_raw).hexdigest(), campaign.HISTORICAL_STRESS_GATE_SHA256)
        self.assertEqual(__import__('hashlib').sha256(receipt_raw).hexdigest(), campaign.HISTORICAL_STRESS_RECEIPT_SHA256)
        stress = stress_accounting_module.evaluate(ROOT)
        self.assertEqual(stress['status'], 'ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED')
        self.assertEqual(len(stress['scientific_accepted_attempt_ids']), 14)
        self.assertEqual(len(stress['expected_failure_attempts']), 4)
        self.assertEqual(len(stress['historical_excluded_attempt_ids']), 18)
        self.assertFalse(stress['platform_gate_eligible'])
        self.assertFalse(stress['gate_written'])
        self.assertFalse(stress['platform_gate_eligible'])

    def test_modified_historical_gate_falls_back_to_strict_current_gate(self):
        inert_fault_account = {
            'file_backed_fault_capture_verified': True,
            'scientific_sample_ids': [], 'platform_gate_eligible': False,
            'platform_gate_written': False, 'campaign_admission': False,
            'full_platform_capture_claim': False, 'status': 'STUB_VALIDATED',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gate = json.loads((ROOT / 'evidence/gates/platform-stress.json').read_text())
            gate['tampered'] = True
            target = root / 'evidence/gates/platform-stress.json'
            target.parent.mkdir(parents=True)
            target.write_text(json.dumps(gate))
            fake_module = type('PinnedModuleStub', (), {'evaluate': staticmethod(lambda _root: inert_fault_account),
                                                        '__file__': '/tmp/stub-expected-fault.py'})()
            fake_producer = type('PinnedProducerStub', (), {
                'materialize_fault_capture_binding': staticmethod(lambda *_args: {
                    'status': 'CAPTURE_EVIDENCE_BOUND',
                    'binding_ref': {'path': 'stub-binding.json', 'bytes': 1, 'sha256': '0' * 64},
                    'validation_status': 'STUB_VALIDATED', 'written': True}),
                '__file__': '/tmp/stub-fault-binding-producer.py'})()
            def source_loader(_root, relative, _sha):
                if relative == 'python/expected_fault_accounting.py':
                    return fake_module, {'path': 'stub-fault.py', 'bytes': 1, 'sha256': '0' * 64}
                return fake_producer, {'path': 'stub-producer.py', 'bytes': 1, 'sha256': '1' * 64}
            with patch('campaign.require_gate') as strict_gate, \
                 patch('campaign._load_pinned_qualification_accounting_module',
                       side_effect=source_loader), \
                 patch('campaign._validated_accounting_refs', return_value=[]):
                result = campaign.qualification_platform_evidence(root)
            self.assertEqual(result['stress_mode'], 'CURRENT_FULL_PLATFORM_CAPTURE_GATE')
            strict_gate.assert_any_call(root, 'platform-stress')
            self.assertIsNone(result['stress_accounting'])

    def test_exact_historical_branch_accounts_stress_without_platform_gate_bypass(self):
        class ExpectedFaultLedgerAbsent(Exception):
            pass

        fake_fault_module = type('FaultModuleStub', (), {
            'evaluate': staticmethod(lambda _root: (_ for _ in ()).throw(ExpectedFaultLedgerAbsent()))})()
        fake_producer = type('ProducerModuleStub', (), {
            'materialize_fault_capture_binding': staticmethod(lambda *_args: {
                'status': 'CAPTURE_EVIDENCE_BOUND',
                'binding_ref': {'path': 'stub-binding.json', 'bytes': 1, 'sha256': '0' * 64},
                'validation_status': 'UNUSED', 'written': True})})()

        def source_loader(_root, relative, _sha):
            if relative == 'python/expected_failure_accounting.py':
                return stress_accounting_module, {
                    'path': 'Q/t7-w-output-role-operator-map-integration-v7/staged/python/expected_failure_accounting.py',
                    'bytes': Path(stress_accounting_module.__file__).stat().st_size,
                    'sha256': __import__('hashlib').sha256(Path(stress_accounting_module.__file__).read_bytes()).hexdigest(),
                }
            if relative == 'python/expected_fault_accounting.py':
                return fake_fault_module, {'path': 'python/expected_fault_accounting.py', 'bytes': 1, 'sha256': '0' * 64}
            return fake_producer, {'path': 'python/fault_capture_binding_producer_v3.py', 'bytes': 1, 'sha256': '1' * 64}

        with patch('campaign.require_gate') as strict_gate, \
             patch('campaign._load_pinned_qualification_accounting_module', side_effect=source_loader), \
             patch.object(stress_accounting_module, 'evaluate', wraps=stress_accounting_module.evaluate) as evaluate:
            with self.assertRaises(ExpectedFaultLedgerAbsent):
                campaign.qualification_platform_evidence(ROOT)
        evaluate.assert_called_once_with(ROOT)
        self.assertFalse(any(call.args == (ROOT, 'platform-stress')
                             for call in strict_gate.call_args_list))

    def test_real_fault_accounting_refuses_when_fault_ledger_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            isolated_root = Path(tmp)
            for relative in ('config/campaign.json', 'evidence/orders/faults.json',
                             'python/controller.py', 'python/expected_failure_accounting.py'):
                source = ROOT / relative
                target = isolated_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
            sys_path_before = list(sys.path)
            cached_controller = sys.modules.pop('controller', None)
            controller_alias = '_expected_failure_accounting_controller_' + fault_accounting_module.CONTROLLER_REF[1][:16]
            cached_controller_alias = sys.modules.pop(controller_alias, None)
            try:
                with self.assertRaisesRegex(fault_accounting_module.AccountingError, 'FAULT_LEDGER_MISSING'):
                    fault_accounting_module.evaluate(isolated_root)
            finally:
                sys.path[:] = sys_path_before
                sys.modules.pop('controller', None)
                sys.modules.pop(controller_alias, None)
                if cached_controller is not None:
                    sys.modules['controller'] = cached_controller
                if cached_controller_alias is not None:
                    sys.modules[controller_alias] = cached_controller_alias


if __name__ == '__main__':
    unittest.main()
