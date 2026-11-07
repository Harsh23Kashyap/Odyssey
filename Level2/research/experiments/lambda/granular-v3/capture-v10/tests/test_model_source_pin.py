"""Regression tests for the staged production source-pin fix; no AWS or Rust."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if ((parent / 'Cargo.toml').is_file()
                and (parent / 'config/campaign.json').is_file()
                and (parent / 'python').is_dir()):
            return parent
    raise RuntimeError('could not locate capture root from Cargo.toml and config/campaign.json')


REPO_ROOT = find_repo_root()
REPO_PYTHON = REPO_ROOT / 'python'
STAGED_PYTHON = Path(__file__).resolve().parents[1] / 'python'
sys.path.insert(0, str(REPO_PYTHON))
if (STAGED_PYTHON / 'campaign.py').is_file():
    sys.path.insert(0, str(STAGED_PYTHON))
import campaign
import models
from workloads import digest as semantic_digest

SOURCE_PATHS = (
    'vendor/datafusion-physical-plan-50.3.0/src/metrics/value.rs',
    'vendor/datafusion-datasource-parquet-50.3.0/src/metrics.rs',
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ModelSourcePinTests(unittest.TestCase):
    def make_root(self, parent: Path) -> tuple[Path, dict[str, str]]:
        root = parent / 'campaign'
        frozen = []
        hashes = {}
        for relative in SOURCE_PATHS:
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            data = ('approved frozen bytes: ' + relative).encode()
            path.write_bytes(data)
            hashes[relative] = sha(data)
            frozen.append({'path': relative, 'bytes': len(data), 'sha256': hashes[relative]})
        freeze = root / 'evidence/source/freeze.json'
        freeze.parent.mkdir(parents=True, exist_ok=True)
        freeze.write_text(json.dumps({'status': 'FROZEN', 'artifacts': frozen}))
        (root / 'config').mkdir(parents=True, exist_ok=True)
        (root / 'config/campaign.json').write_text('{}')
        build_path = root / 'evidence/build/manifest.json'
        build_path.parent.mkdir(parents=True, exist_ok=True)
        build_path.write_text(json.dumps({'package_sha256': 'b' * 64,
                                          'source_freeze_sha256': sha(freeze.read_bytes())},
                                         sort_keys=True) + '\n')
        for name, artifact in (('readiness', freeze), ('freeze-source', freeze), ('build', build_path)):
            receipt = campaign.run_action(
                root, name, ['synthetic-gate'],
                lambda _directory, output=artifact: {'artifact_paths': [output]},
                inputs=[root / 'config/campaign.json'],
            )
            campaign.mark_gate(root, name, receipt)
        return root, hashes

    def mapping_document(self, root: Path, hashes: dict[str, str]) -> dict:
        mapping = {
            'schema_version': 3,
            'status': 'VALIDATED_NATIVE_EXTRACTION',
            'build_sha256': 'b' * 64,
            'mapping_version': 'datafusion50.3-native-work-v1',
            'source_identities': self.identities(root, hashes),
            'supported_operators': {},
            'operators_without_supported_metric': [],
            'examples': [],
        }
        mapping['mapping_sha256'] = semantic_digest(mapping)
        return mapping

    def install_mapping_gate(self, root: Path, hashes: dict[str, str]) -> Path:
        written = {}
        def create_mapping(directory):
            mapping_path = Path(directory) / 'operator-mapping.json'
            mapping_path.parent.mkdir(parents=True, exist_ok=True)
            mapping_path.write_text(json.dumps(self.mapping_document(root, hashes), sort_keys=True) + '\n')
            written['path'] = mapping_path
            return {'artifact_paths': [mapping_path]}
        receipt = campaign.run_action(
            root, 'operator-mapping', ['synthetic-mapping-gate'], create_mapping,
            inputs=[root / 'config/campaign.json'],
        )
        campaign.mark_gate(root, 'operator-mapping', receipt)
        return written['path']

    def identities(self, root: Path, hashes: dict[str, str]) -> list[dict[str, str]]:
        return [{'path': str(root / relative), 'sha256': hashes[relative]} for relative in SOURCE_PATHS]

    def test_production_mapping_rejects_source_changed_after_readiness(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, frozen_hashes = self.make_root(Path(temporary))
            changed = root / SOURCE_PATHS[0]
            changed.write_bytes(b'changed after readiness source check')
            actual_hashes = dict(frozen_hashes)
            actual_hashes[SOURCE_PATHS[0]] = sha(changed.read_bytes())
            seen = {}

            def write_mapping(argv, _root, _directory, _name):
                seen['argv'] = argv
                output = Path(argv[argv.index('--output') + 1])
                target = root / output
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(self.mapping_document(root, actual_hashes), sort_keys=True) + '\n')

            with patch.object(campaign, 'verify_sources'), \
                 patch.object(campaign, 'export_block'), \
                 patch.object(campaign, 'read_records', return_value=[]), \
                 patch.object(campaign, 'atomic_create'), \
                 patch.object(campaign, 'subprocess_checked', side_effect=write_mapping):
                with self.assertRaisesRegex(ValueError, 'OPERATOR_MAPPING_SOURCE_NOT_FROZEN'):
                    campaign.dispatch(SimpleNamespace(command='operator-mapping'), root, {}, root / 'action')
            self.assertEqual(seen, {})


    def test_production_mapping_rechecks_if_source_changes_during_generation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, frozen_hashes = self.make_root(Path(temporary))
            seen = {}

            def write_wrong_mapping(argv, _root, _directory, _name):
                changed = root / SOURCE_PATHS[0]
                changed.write_bytes(b'changed during mapping generation')
                current = dict(frozen_hashes)
                current[SOURCE_PATHS[0]] = sha(changed.read_bytes())
                output = Path(argv[argv.index('--output') + 1])
                target = root / output
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(self.mapping_document(root, current), sort_keys=True) + '\n')
                seen['subprocess_reached'] = True

            with patch.object(campaign, 'verify_sources'), \
                 patch.object(campaign, 'export_block'), \
                 patch.object(campaign, 'read_records', return_value=[]), \
                 patch.object(campaign, 'atomic_create'), \
                 patch.object(campaign, 'subprocess_checked', side_effect=write_wrong_mapping):
                with self.assertRaisesRegex(ValueError, 'OPERATOR_MAPPING_SOURCE_NOT_FROZEN'):
                    campaign.dispatch(SimpleNamespace(command='operator-mapping'), root, {}, root / 'action')
            self.assertTrue(seen.get('subprocess_reached'))

    def test_model_freeze_rejects_wrong_mapping_identity_after_source_restored(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, frozen_hashes = self.make_root(Path(temporary))
            wrong_hashes = dict(frozen_hashes)
            wrong_hashes[SOURCE_PATHS[0]] = '0' * 64
            self.install_mapping_gate(root, wrong_hashes)
            # Current files are restored to their frozen bytes; mapping provenance remains wrong.
            real_require_gate = campaign.require_gate
            def gate(_root, name):
                if name in ('freeze-source', 'build', 'operator-mapping'):
                    return real_require_gate(_root, name)
                return {}
            with patch.object(campaign, 'require_gate', side_effect=gate), \
                 patch.object(campaign, 'verify_sources'), \
                 patch.object(campaign, 'export_block'), \
                 patch.object(campaign, 'subprocess_checked') as model_freeze:
                with self.assertRaisesRegex(ValueError, 'OPERATOR_MAPPING_SOURCE_NOT_FROZEN'):
                    campaign.dispatch(SimpleNamespace(command='freeze'), root, {}, root / 'action')
            model_freeze.assert_not_called()

    def test_freeze_rejects_source_changed_after_valid_mapping(self):
        with tempfile.TemporaryDirectory() as temporary:
            root, frozen_hashes = self.make_root(Path(temporary))
            self.install_mapping_gate(root, frozen_hashes)
            (root / SOURCE_PATHS[1]).write_bytes(b'changed after mapping creation')
            real_require_gate = campaign.require_gate
            def gate(_root, name):
                if name in ('freeze-source', 'build', 'operator-mapping'):
                    return real_require_gate(_root, name)
                return {}
            with patch.object(campaign, 'require_gate', side_effect=gate), \
                 patch.object(campaign, 'verify_sources'), \
                 patch.object(campaign, 'export_block'), \
                 patch.object(campaign, 'subprocess_checked') as model_freeze:
                with self.assertRaisesRegex(ValueError, 'OPERATOR_MAPPING_SOURCE_NOT_FROZEN'):
                    campaign.dispatch(SimpleNamespace(command='freeze'), root, {}, root / 'action')
            model_freeze.assert_not_called()

    def test_mapping_helper_rejects_malformed_sha_and_duplicate_identity(self):
        record = {
            'identities': {'build': 'build-a'},
            'query_success': True,
            'correctness_success': True,
            'block': 'calibration',
            'nodes': [{'node_id': 0, 'name': 'unknown', 'family': 'other', 'metrics': []}],
        }
        with self.assertRaisesRegex(ValueError, 'lowercase SHA256'):
            models.validate_operator_mapping([record], [{'path': 'x', 'sha256': 'test-source'}])
        with self.assertRaisesRegex(ValueError, 'paths must be unique'):
            valid = {'path': 'x', 'sha256': 'a' * 64}
            models.validate_operator_mapping([record], [valid, dict(valid)])


if __name__ == '__main__':
    unittest.main()
