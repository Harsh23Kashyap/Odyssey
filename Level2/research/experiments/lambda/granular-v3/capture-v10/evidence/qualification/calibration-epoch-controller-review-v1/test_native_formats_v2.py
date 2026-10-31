"""Actual native ActionReceipt/index round trips against staged successors."""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from actions import artifact, atomic_create_json, digest, run_action
from deployment_generation import validate_generation_index


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


admission = load('review_admission_v2', HERE.parent / 'calibration-epoch-native-integration-v2/calibration_epoch_admission.py')
adapter = load('review_adapter_v4', HERE.parent / 'calibration-epoch-controller-candidate-v4/epoch_candidate.py')


class NativeFormats(unittest.TestCase):
    def test_finite_classifier_preserves_native_inputs_and_build_tools(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / 'python').mkdir()
            (root / 'config').mkdir()
            policy_path = root / 'python/calibration_epoch_binding.json'

            def classify(paths):
                policy_path.write_text(json.dumps({'schema_version': 1, 'block': 'calibration',
                    'historical_source_refs': [{'path': path} for path in paths]}, sort_keys=True))
                return admission.controller_only_historical_paths(root)

            archived = 'evidence/source/objects/' + 'a' * 64
            proof = 'evidence/qualification/original-proof/module.py'
            self.assertEqual(classify([archived, proof]), frozenset([archived, proof]))
            for canonical in ('config/campaign.json', 'src/main.rs', 'vendor/parquet/lib.rs', 'Cargo.toml'):
                with self.assertRaisesRegex(ValueError, 'NATIVE_INPUT_FORBIDDEN'):
                    classify([canonical])
            tool = 'evidence/qualification/build-tools/rustc'
            (root / 'config/build-toolchain.json').write_text(json.dumps({'tools': {'rustc': {'path': tool}}}))
            with self.assertRaisesRegex(ValueError, 'BUILD_TOOL_FORBIDDEN'):
                classify([tool])

    def test_actual_run_action_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            refs = {}
            for name in ('freeze', 'build', 'index'):
                path = root / (name + '.json')
                atomic_create_json(path, {'fixture': name})
                refs[name] = artifact(path, root)
            output = root / 'equivalence.json'
            equivalence = {'status': 'PASS', 'fixture': 'actual-run-action-format'}

            def execute(directory):
                atomic_create_json(output, equivalence)
                return dict(equivalence, artifact_paths=[output])

            terminal = run_action(root, 'calibration-epoch-native-equivalence', ['local-format-test'], execute,
                                  inputs=[root / refs[name]['path'] for name in ('freeze', 'build', 'index')])
            manifest = {'source_freeze_ref': refs['freeze'], 'build_manifest_ref': refs['build'],
                        'deployment_index_ref': refs['index'], 'native_equivalence_ref': artifact(output, root),
                        'native_equivalence_action_ref': artifact(root / 'evidence/actions' / terminal['action_id'] / 'terminal.json', root)}
            self.assertTrue(all(Path(item['path']).is_absolute() and 'bytes' not in item for item in terminal['inputs']))
            self.assertTrue(admission.validate_equivalence_action(root, manifest, equivalence)['native_action_receipt_verified'])
            (root / refs['build']['path']).write_text('{}')
            with self.assertRaisesRegex(ValueError, 'REFERENCE_CHANGED'):
                admission.validate_equivalence_action(root, manifest, equivalence)

    def test_actual_native_index_validates_then_empty_suffix(self):
        paths = list((ROOT / 'evidence/deployment/generations').glob('8e9c080*/223b10*/index.json'))
        self.assertEqual(len(paths), 1)
        index = json.loads(paths[0].read_bytes())
        generation = types.SimpleNamespace(**index['generation'])
        config = json.loads((ROOT / 'config/campaign.json').read_bytes())
        self.assertIs(validate_generation_index(index, generation, config), index)
        self.assertNotIn('worker_package_sha256', index)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            atomic_create_json(root / 'config.json', config)
            atomic_create_json(root / 'freeze.json', {'status': 'fixture'})
            atomic_create_json(root / 'build.json', {'source_freeze_sha256': digest(root / 'freeze.json'),
                               'package_sha256': index['generation']['worker_package_sha256']})
            refs = {name: artifact(root / (name + '.json'), root) for name in ('config', 'freeze', 'build')}
            result = adapter.verify_suffix_requests(root, [], set(), config_ref=refs['config'], freeze_ref=refs['freeze'],
                build_ref=refs['build'], deployment_index=index, order=[])
            self.assertEqual(result['verified_suffix_request_ids'], [])


if __name__ == '__main__':
    unittest.main()
