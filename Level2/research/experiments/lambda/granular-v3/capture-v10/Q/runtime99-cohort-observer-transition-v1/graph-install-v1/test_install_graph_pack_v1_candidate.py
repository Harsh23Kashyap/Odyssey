from __future__ import annotations
import importlib.util
import tempfile
import unittest
from unittest.mock import patch
import contextlib
import io
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / 'install_graph_pack_v1_candidate.py'
spec = importlib.util.spec_from_file_location('cohort_installer_test', SCRIPT)
installer = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(installer)

class InstallerSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.before_rel = 'Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json'
        self.target = 'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v6.json'
        self.bootstrap = b'{"schema":"test-v6"}\n'
        p = self.root / self.before_rel
        p.parent.mkdir(parents=True); p.write_bytes(self.bootstrap)
        self.before = {'path': self.before_rel, 'bytes': len(self.bootstrap), 'sha256': installer.sha(self.bootstrap)}
        self.row = {'canonical_path': self.target, 'package_member': 'Q/pack/proposed/cap.json'}
        self.descriptor = {'planned_targets': {'cap_candidate': self.row}}
        self.members = {self.row['package_member']: b'{"schema":"candidate-v6"}\n'}
    def tearDown(self): self.tmp.cleanup()
    def test_absent_target_is_permitted_for_separate_install_decision(self):
        installer.check_targets_before_write(self.root, self.descriptor, self.before, self.members)
        self.assertFalse((self.root / self.target).exists())
    def test_exact_bootstrap_target_can_be_replaced(self):
        p = self.root / self.target; p.parent.mkdir(parents=True); p.write_bytes(self.bootstrap)
        installer.check_targets_before_write(self.root, self.descriptor, self.before, self.members)
    def test_existing_target_drift_refuses(self):
        p = self.root / self.target; p.parent.mkdir(parents=True); p.write_bytes(b'{}')
        with self.assertRaisesRegex(installer.Refusal, 'CAP_BOOTSTRAP_TARGET_MISMATCH'):
            installer.check_targets_before_write(self.root, self.descriptor, self.before, self.members)
    def test_bootstrap_tamper_refuses(self):
        (self.root / self.before_rel).write_bytes(b'{"tampered":true}')
        with self.assertRaisesRegex(installer.Refusal, 'BOOTSTRAP_BEFOREIMAGE_CHANGED'):
            installer.check_targets_before_write(self.root, self.descriptor, self.before, self.members)
    def test_unsafe_parent_symlink_refuses(self):
        p = self.root / 'evidence'; p.symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(installer.Refusal, 'PATH_SYMLINK'):
            installer.check_targets_before_write(self.root, self.descriptor, self.before, self.members)
    def test_invalid_root_decision_digest_refuses_before_write(self):
        path = 'Q/decision.json'; p = self.root / path; p.parent.mkdir(parents=True, exist_ok=True); p.write_text('{}')
        with self.assertRaisesRegex(installer.Refusal, 'ROOT_INSTALL_DECISION_SHA'):
            installer.validate_review_decision(self.root, path, '0'*64, {}, self.before, {})
        self.assertEqual(p.read_text(), '{}')
    def test_parent_traversal_reference_refuses(self):
        with self.assertRaisesRegex(installer.Refusal, 'PATH_INVALID'):
            installer.safe_path(self.root, '../outside')
    def test_descriptor_target_substitution_refuses(self):
        targets = {name: {'canonical_path': path} for name, path in installer.EXPECTED_TARGETS.items()}
        targets['cap_candidate']['canonical_path'] = 'evidence/elsewhere.json'
        with self.assertRaisesRegex(installer.Refusal, 'PACK_CANONICAL_TARGETS'):
            installer.validate_target_map(targets)
    def test_missing_decision_refuses_without_mutation(self):
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*'))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = installer.main(['--root', str(self.root), '--install'])
        after = sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*'))
        self.assertEqual(code, 2)
        self.assertEqual(after, before)
    def test_pinned_finalizer_load_sets_module_file(self):
        root = SCRIPT.parents[3]
        module = installer.load_v9_finalizer(root, '_finalizer_path_regression_test')
        self.assertEqual(Path(module.__file__), root / installer.V9_FINALIZER_REL)
        try:
            result = module.validate(root)
        except module.FinalizeError as exc:
            self.assertEqual(str(exc), 'PROGRESS_BINDING')
        else:
            self.assertEqual(result.get('source_freeze_sha256'), installer.SUCCESSOR_FREEZE_SHA)
            self.assertEqual(result.get('build_manifest_sha256'), installer.SUCCESSOR_BUILD_SHA)
    def test_current_pinned_source_bootstrap_and_native_inputs_are_read_only(self):
        root = SCRIPT.parents[3]
        expected = {
            'evidence/source/freeze.json': '7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1',
            'evidence/build/manifest.json': '20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811',
            installer.V9_FINALIZER_REL: installer.V9_FINALIZER_SHA,
        }
        for rel, digest in expected.items():
            self.assertEqual(installer.sha((root / rel).read_bytes()), digest, rel)
        bootstrap = root / installer.CAP_BOOT_REL
        self.assertTrue(bootstrap.is_file())
        self.assertFalse((root / installer.EXPECTED_TARGETS['cap_candidate']).exists())
        bridge = root / 'python/runtime99_controller_bridge.py'
        cap = root / 'python/readiness_cell_cap_extension.py'
        self.assertTrue(bridge.is_file() and cap.is_file())
        self.assertEqual(installer.sha(bootstrap.read_bytes()), 'fd674865461a0c5ca73289bbc5f71d8411980ef520ee639746c6168ffe9ac889')

if __name__ == '__main__': unittest.main()
