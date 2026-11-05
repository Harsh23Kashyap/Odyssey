import importlib.util, unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name('regenerate_manifest.py')
SPEC = importlib.util.spec_from_file_location('regenerate_manifest', MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class ManifestExclusionTests(unittest.TestCase):
    def test_excludes_every_cache_directory_and_pyc_suffix(self):
        for path in (
            'a/__pycache__/module.py',
            'a/b/__pycache__/cpython-314.pyc',
            'module.pyc',
            'a/b/c.pyc',
        ):
            with self.subTest(path=path):
                self.assertTrue(MODULE.excluded_cache_path(path))

    def test_keeps_regular_python_sources(self):
        for path in ('a/module.py', 'a/fixture.py', 'src/bin/probe.rs'):
            with self.subTest(path=path):
                self.assertFalse(MODULE.excluded_cache_path(path))

    def test_current_draft_is_25_rows_without_bytecode(self):
        manifest, details = MODULE.build_documents(MODULE.ROOT)
        self.assertEqual(manifest['file_count'], 25)
        self.assertEqual(len(manifest['files']), 25)
        self.assertTrue(all(not MODULE.excluded_cache_path(row['path']) for row in manifest['files']))
        self.assertEqual(details['candidate']['source_manifest_file_count'], 25)
        self.assertFalse(details['candidate']['execution_allowed'])

if __name__ == '__main__':
    unittest.main()
