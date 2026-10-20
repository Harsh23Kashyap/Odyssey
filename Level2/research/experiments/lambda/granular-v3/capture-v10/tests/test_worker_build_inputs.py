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

    def test_source_outside_package_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'package'
            with self.assertRaises(ValueError):
                requires_worker_rebuild(root, Path(directory) / 'other.rs')
