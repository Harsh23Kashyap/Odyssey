"""Independent bounded tests of the staged admission module; no active imports."""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'calibration-epoch-native-integration-v1/calibration_epoch_admission.py'
spec = importlib.util.spec_from_file_location('reviewed_admission', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def contained(root, path):
    root = Path(root).resolve()
    candidate = (root / path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError('ESCAPES_ROOT')
    return candidate


class AdmissionContract(unittest.TestCase):
    def test_static_policy_rejects_hash_cycle(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            target = root / module.POLICY
            target.parent.mkdir()
            value = {'schema_version': 1, 'block': 'calibration',
                     'adapter_ref': {'path': module.ADAPTER_PATH, 'sha256': module.ADAPTER_SHA}}
            with patch.dict(sys.modules, {'archive': types.SimpleNamespace(contained=contained)}):
                target.write_text(json.dumps(value))
                self.assertEqual(module.policy(root), value)
                for key in ('creation_intent_ref', 'epoch_manifest_ref', 'native_equivalence_ref'):
                    target.write_text(json.dumps(dict(value, **{key: {}})))
                    with self.assertRaisesRegex(ValueError, 'DERIVED_HASH_CYCLE'):
                        module.policy(root)

    def test_runtime_outputs_are_generation_scoped_and_not_source_policy(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            generation = types.SimpleNamespace(directory=root / 'evidence/deployment/generations/source/build')
            generation.directory.mkdir(parents=True)
            (generation.directory / 'creation-intent.json').write_bytes(b'{}')
            with patch.dict(sys.modules, {'archive': types.SimpleNamespace(contained=contained)}):
                ref = module.runtime_ref(root, generation, 'creation-intent.json')
                self.assertEqual(ref['bytes'], 2)
                self.assertEqual(ref['path'], 'evidence/deployment/generations/source/build/creation-intent.json')
                with self.assertRaisesRegex(ValueError, 'RUNTIME_ROLE'):
                    module.runtime_ref(root, generation, 'other.json')

    def test_locked_dispatch_rejects_carried_before_budget(self):
        fake = types.SimpleNamespace(read_records=lambda path: [], ledger_path=lambda *args: Path('unused'),
                                     assert_dispatch_budget=lambda *args: self.fail('Budget reached after carried cell'))
        view = types.SimpleNamespace(carried={'carried'}, states={})
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'evidence/orders').mkdir(parents=True)
            (root / 'evidence/orders/calibration.json').write_text('[]')
            with patch.dict(sys.modules, {'controller': fake}), patch.object(module, 'load_admitted_epoch', return_value=view):
                with self.assertRaisesRegex(ValueError, 'CARRIED_CELL_DISPATCH'):
                    module.admit_dispatch(root, {}, {'cell_id': 'carried'}, {})


if __name__ == '__main__':
    unittest.main()
