from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import hashlib
import shutil

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'config/campaign.json').is_file()
            and (parent / 'python/controller.py').is_file())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
import campaign
import expected_failure_accounting as stress
import expected_fault_accounting as faults


class AccountingSourcePinTests(unittest.TestCase):
    def test_campaign_loads_source_bytes_with_unique_origin_and_hash(self):
        source = Path(stress.__file__).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'python/expected_failure_accounting.py'
            target.parent.mkdir()
            shutil.copyfile(source, target)
            module, ref = campaign._load_pinned_qualification_accounting_module(
                tmp, 'python/expected_failure_accounting.py', campaign.EXPECTED_STRESS_ACCOUNTING_SHA256)
        self.assertEqual(ref['sha256'], campaign.EXPECTED_STRESS_ACCOUNTING_SHA256)
        self.assertTrue(module.__file__.endswith('/python/expected_failure_accounting.py'))
        self.assertEqual(module.evaluate.__code__.co_filename, module.__file__)

    def test_campaign_rejects_wrong_pinned_source_hash(self):
        source = Path(stress.__file__).resolve()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'python/expected_failure_accounting.py'
            target.parent.mkdir()
            shutil.copyfile(source, target)
            with self.assertRaisesRegex(ValueError, 'ACCOUNTING_SOURCE_PIN_MISMATCH'):
                campaign._load_pinned_qualification_accounting_module(
                    tmp, 'python/expected_failure_accounting.py', '0' * 64)

    def test_campaign_rejects_wrong_origin_cached_accounting_module(self):
        source = Path(stress.__file__).resolve()
        raw = source.read_bytes()
        module_sha = hashlib.sha256(raw).hexdigest()
        name = '_qualification_accounting_expected_failure_accounting_' + module_sha[:16]
        fake = types.ModuleType(name)
        fake.__file__ = '/tmp/not-the-pinned-stress-accounting.py'
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'python/expected_failure_accounting.py'
            target.parent.mkdir()
            shutil.copyfile(source, target)
            with patch.dict(sys.modules, {name: fake}):
                with self.assertRaisesRegex(ValueError, 'ACCOUNTING_SOURCE_CACHED_ORIGIN_MISMATCH'):
                    campaign._load_pinned_qualification_accounting_module(
                        tmp, 'python/expected_failure_accounting.py', module_sha)

    def test_stress_loader_rejects_wrong_origin_cached_controller(self):
        fake = types.ModuleType('controller')
        fake.__file__ = '/tmp/not-the-pinned-controller.py'
        with patch.dict(sys.modules, {'controller': fake}):
            with self.assertRaisesRegex(stress.AccountingError, 'CONTROLLER_CACHED_MODULE_ORIGIN_MISMATCH'):
                stress._load_controller(ROOT)

    def test_fault_child_loader_compiles_exact_pinned_bytes(self):
        module = faults._load_v2_accounting(ROOT)
        self.assertTrue(module.__file__.endswith('/python/expected_failure_accounting.py'))
        self.assertEqual(module.evaluate.__code__.co_filename, module.__file__)
        self.assertEqual(module.POLICY_SHA256, stress.POLICY_SHA256)

    def test_fault_child_loader_rejects_wrong_origin_cached_module(self):
        child = Path(faults.__file__).resolve().with_name('expected_failure_accounting.py')
        name = 'expected_failure_accounting_v2_pinned_' + hashlib.sha256(child.read_bytes()).hexdigest()[:16]
        fake = types.ModuleType(name)
        fake.__file__ = '/tmp/not-the-pinned-accounting-module.py'
        with patch.dict(sys.modules, {name: fake}):
            with self.assertRaisesRegex(faults.AccountingError, 'V2_ACCOUNTING_CACHED_ORIGIN_MISMATCH'):
                faults._load_v2_accounting(ROOT)


if __name__ == '__main__':
    unittest.main()
