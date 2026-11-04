import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from campaign import requires_worker_rebuild


class WorkerBuildInputTests(unittest.TestCase):
    def test_embedded_config_dependencies_and_toolchain_require_rebuild(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in (
                'src/lib.rs', 'crates/granular-trace/src/lib.rs',
                'vendor/lambda_runtime-0.14.4/src/requests.rs',
                'config/campaign.json', 'config/dataset-manifest.json',
                'config/sql/Q6.sql', '.cargo/config.toml',
                'Cargo.toml', 'Cargo.lock', 'tools/zig/zig',
                'evidence/dependencies/index.json',
            ):
                with self.subTest(relative=relative):
                    self.assertTrue(requires_worker_rebuild(root, root / relative))

    def test_only_root_controller_and_tests_are_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertFalse(requires_worker_rebuild(root, root / 'python/controller.py'))
            self.assertFalse(requires_worker_rebuild(root, root / 'tests/test_campaign.py'))
            self.assertTrue(requires_worker_rebuild(root, root / 'vendor/engine/python/code.py'))
            self.assertTrue(requires_worker_rebuild(root, root / 'vendor/engine/tests/source.rs'))

    def test_root_reviewed_current_auditor_admission_is_exact_controller_dependency(self):
        root = Path(__file__).resolve().parents[1]
        relative = "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
        self.assertFalse(requires_worker_rebuild(root, root / relative))

    def test_admission_exclusion_requires_exact_policy_and_body_hashes(self):
        root = Path(__file__).resolve().parents[1]
        policy_source = root / "python/current_generation_archive_auditor_policy.json"
        admission_source = root / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            policy_path = fixture / "python/current_generation_archive_auditor_policy.json"
            policy_path.parent.mkdir()
            policy_path.write_bytes(policy_source.read_bytes())
            admission_path = fixture / "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py"
            admission_path.parent.mkdir(parents=True)
            admission_path.write_bytes(admission_source.read_bytes())
            self.assertFalse(requires_worker_rebuild(fixture, admission_path))
            admission_path.write_bytes(admission_path.read_bytes() + b"\n# changed\n")
            self.assertTrue(requires_worker_rebuild(fixture, admission_path))
            admission_path.write_bytes(admission_source.read_bytes())
            policy = policy_path.read_text().replace("ROOT_REVIEWED_STATIC_POLICY", "PROPOSED_STATIC_POLICY_NOT_ROOT_APPROVED")
            policy_path.write_text(policy)
            self.assertTrue(requires_worker_rebuild(fixture, admission_path))
            unrelated = fixture / "evidence/qualification/unrelated/admission.py"
            unrelated.parent.mkdir(parents=True)
            unrelated.write_text("pass\n")
            self.assertTrue(requires_worker_rebuild(fixture, unrelated))

    def test_source_outside_package_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'package'
            with self.assertRaises(ValueError):
                requires_worker_rebuild(root, Path(directory) / 'other.rs')
