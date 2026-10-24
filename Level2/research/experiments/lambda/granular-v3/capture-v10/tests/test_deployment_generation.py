import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from deployment_generation import load_generation_index, resolve_generation, validate_generation_index


class DeploymentGenerationTests(unittest.TestCase):
    def setUp(self):
        self.config = {'aws': {'function_prefix': 'harsh-lambda-granular-v3-r10', 'account': '123456789012', 'region': 'us-west-1'},
                       'matrix': {'memory_mb': [1769, 10240]}}

    def fixture(self, root, worker=b'worker-a', build_marker='build-a'):
        freeze = root / 'evidence/source/freeze.json'
        freeze.parent.mkdir(parents=True, exist_ok=True)
        freeze.write_text('{"status":"FROZEN"}\n')
        manifest = root / 'evidence/build/manifest.json'
        manifest.parent.mkdir(parents=True, exist_ok=True)
        package = root / 'evidence/build/worker.zip'
        package.write_bytes(worker)
        manifest.write_text(json.dumps({'source_freeze_sha256': sha(freeze), 'package_sha256': sha(package),
                                        'telemetry_layer_sha256': None, 'build_marker': build_marker}))
        return resolve_generation(root, self.config, package), package, manifest

    def test_changed_builds_have_distinct_generation_paths_and_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, package, manifest = self.fixture(root)
            first_generation = first.directory
            package.write_bytes(b'worker-b')
            manifest.write_text(json.dumps({'source_freeze_sha256': first.source_freeze_sha256,
                                            'package_sha256': sha(package), 'telemetry_layer_sha256': None,
                                            'build_marker': 'build-b'}))
            second = resolve_generation(root, self.config, package)
            self.assertNotEqual(first_generation, second.directory)
            self.assertNotEqual(first.function_prefix, second.function_prefix)
            self.assertLessEqual(len(second.function_prefix + '-m10240'), 64)

    def test_index_is_bound_to_all_local_generation_identities_and_cannot_be_tampered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, _, _ = self.fixture(root)
            index = {'schema_version': 1, 'account': '123456789012', 'generation': {
                'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256,
                'worker_package_sha256': generation.worker_package_sha256,
                'telemetry_layer_sha256': None, 'function_prefix': generation.function_prefix},
                'functions': [{'memory_mb': memory, 'version': '1',
                    'function_name': f'{generation.function_prefix}-m{memory}',
                    'source_freeze_sha256': generation.source_freeze_sha256,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'package_sha256': generation.worker_package_sha256,
                    'telemetry_layer_sha256': None, 'configuration': {
                        'FunctionName': f'{generation.function_prefix}-m{memory}',
                        'CodeSha256': __import__('base64').b64encode(bytes.fromhex(generation.worker_package_sha256)).decode()}}
                    for memory in self.config['matrix']['memory_mb']],
                'telemetry_layer': None}
            validate_generation_index(index, generation, self.config)
            generation.directory.mkdir(parents=True)
            (generation.directory / 'index.json').write_text(json.dumps(index))
            loaded = load_generation_index(generation, self.config)
            self.assertEqual([row['function_name'] for row in loaded['functions']],
                             [f'{generation.function_prefix}-m{memory}' for memory in self.config['matrix']['memory_mb']])
            index['functions'][0]['function_name'] = 'legacy-name'
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_FUNCTION_IDENTITY_MISMATCH'):
                validate_generation_index(index, generation, self.config)
            index['functions'] = [None]
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_FUNCTION_SET_MISMATCH'):
                validate_generation_index(index, generation, self.config)

    def test_layer_identity_binds_manifest_package_arn_and_function_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            freeze = root / 'evidence/source/freeze.json'; freeze.parent.mkdir(parents=True); freeze.write_text('{"status":"FROZEN"}\n')
            worker = root / 'evidence/build/worker.zip'; worker.parent.mkdir(parents=True); worker.write_bytes(b'worker')
            layer_package = root / 'evidence/build/layer.zip'; layer_package.write_bytes(b'layer')
            manifest = root / 'evidence/build/manifest.json'
            manifest.write_text(json.dumps({'source_freeze_sha256': sha(freeze), 'package_sha256': sha(worker),
                'telemetry_layer_sha256': sha(layer_package)}))
            generation = resolve_generation(root, self.config, worker, layer_package)
            layer_version = 7
            layer_arn = (f"arn:aws:lambda:{self.config['aws']['region']}:{self.config['aws']['account']}"
                         f":layer:{generation.function_prefix}-telemetry:{layer_version}")
            layer = {'layer_name': generation.function_prefix + '-telemetry', 'version': layer_version,
                'arn': layer_arn, 'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256,
                'package_sha256': generation.telemetry_layer_sha256}
            code_sha = __import__('base64').b64encode(bytes.fromhex(generation.worker_package_sha256)).decode()
            rows = [{'memory_mb': memory, 'version': '1', 'function_name': f'{generation.function_prefix}-m{memory}',
                'source_freeze_sha256': generation.source_freeze_sha256,
                'build_manifest_sha256': generation.build_manifest_sha256,
                'package_sha256': generation.worker_package_sha256,
                'telemetry_layer_sha256': generation.telemetry_layer_sha256,
                'telemetry_layer_arn': layer_arn,
                'configuration': {'FunctionName': f'{generation.function_prefix}-m{memory}',
                    'CodeSha256': code_sha, 'Layers': [{'Arn': layer_arn}]}}
                for memory in self.config['matrix']['memory_mb']]
            index = {'schema_version': 1, 'account': self.config['aws']['account'],
                'generation': {'source_freeze_sha256': generation.source_freeze_sha256,
                    'build_manifest_sha256': generation.build_manifest_sha256,
                    'worker_package_sha256': generation.worker_package_sha256,
                    'telemetry_layer_sha256': generation.telemetry_layer_sha256,
                    'function_prefix': generation.function_prefix}, 'functions': rows, 'telemetry_layer': layer}
            validate_generation_index(index, generation, self.config)
            del layer['version']
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_LAYER_REFERENCE_MISMATCH'):
                validate_generation_index(index, generation, self.config)
            layer['version'] = None
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_LAYER_REFERENCE_MISMATCH'):
                validate_generation_index(index, generation, self.config)
            layer['version'] = layer_version
            rows[0]['configuration']['Layers'] = [{'Arn': 'arn:wrong'}]
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_CONFIGURATION_LAYER_MISMATCH'):
                validate_generation_index(index, generation, self.config)
            rows[0]['configuration']['Layers'] = [{'Arn': layer_arn}]
            layer['arn'] = 'arn:wrong'
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_LAYER_REFERENCE_MISMATCH'):
                validate_generation_index(index, generation, self.config)

    def test_symlinked_package_parent_is_rejected_before_resolving(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, package, _ = self.fixture(root)
            real = root / 'real'; real.mkdir(); (real / 'worker.zip').write_bytes(package.read_bytes())
            alias = root / 'alias'; alias.symlink_to(real, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_WORKER_PACKAGE_SYMLINK'):
                resolve_generation(root, self.config, alias / 'worker.zip')

    def test_malformed_build_manifest_and_layer_rows_raise_value_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, manifest = self.fixture(root)
            manifest.write_text('[]')
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_BUILD_MANIFEST_INVALID'):
                resolve_generation(root, self.config, root / 'evidence/build/worker.zip')

    def test_missing_current_generation_index_does_not_fall_back_to_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generation, _, _ = self.fixture(root)
            legacy = root / 'evidence/deployment/index.json'
            legacy.parent.mkdir(parents=True)
            legacy.write_text('{"functions":[],"telemetry_layer":null}')
            with self.assertRaisesRegex(ValueError, 'DEPLOYMENT_GENERATION_INDEX_MISSING'):
                load_generation_index(generation, self.config)


def sha(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


if __name__ == '__main__':
    unittest.main()
