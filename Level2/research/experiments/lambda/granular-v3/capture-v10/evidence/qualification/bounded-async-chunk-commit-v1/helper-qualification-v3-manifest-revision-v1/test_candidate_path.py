import hashlib, importlib.util, json, shutil, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PKG = ROOT / 'evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-manifest-revision-v1'
SPEC = importlib.util.spec_from_file_location('phase_b_orchestrator_v31', PKG / 'phase_b_orchestrator.py')
ORCH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ORCH)
DRIVER = ORCH.phase_b_driver

class CandidateSelectionTests(unittest.TestCase):
    def test_rejects_predecessor_candidate_without_fallback(self):
        with self.assertRaisesRegex(ORCH.Refusal, 'CANDIDATE_PATH_NOT_ALLOWLISTED'):
            ORCH.selected_candidate(ROOT, ROOT / 'evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-runner-v1/candidate.json')

    def test_clean_clone_without_bytecode_passes_source_rows_to_next_missing_reviewed_input(self):
        manifest_path = PKG / 'source-manifest.json'
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw)
        candidate_raw = (PKG / 'candidate-v2.json').read_bytes()
        candidate = json.loads(candidate_raw)
        with tempfile.TemporaryDirectory() as tmp:
            clone = Path(tmp)
            old_candidate_path = ORCH.CANDIDATE
            try:
                candidate_path = clone / 'evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-manifest-revision-v1/candidate-v2.json'
                candidate_path.parent.mkdir(parents=True)
                candidate_path.write_bytes(candidate_raw)
                ORCH.CANDIDATE = candidate_path
                (candidate_path.parent / 'source-manifest.json').write_bytes(manifest_raw)
                for row in manifest['files']:
                    source = ROOT / row['path']
                    target = clone / row['path']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read_bytes())
                review = {
                    'schema': 'phase-b-root-reviewed-input-set-v3',
                    'status': 'ROOT_REVIEWED_PHASE_B_INPUT_SET_V3',
                    'execution_allowed': True,
                    'scope': 'LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD',
                    'candidate_sha256': hashlib.sha256(candidate_raw).hexdigest(),
                    'source_manifest': {
                        'path': candidate['source_manifest_path'],
                        'sha256': candidate['source_manifest_sha256'],
                        'bytes': candidate['source_manifest_bytes'],
                    },
                }
                review_path = clone / 'draft-review.json'
                review_path.write_text(json.dumps(review))
                selected = ORCH.selected_candidate(clone, candidate_path)
                self.assertEqual(selected, candidate_path.resolve())
                self.assertEqual(len(manifest['files']), 25)
                self.assertFalse(any('__pycache__' in row['path'] or row['path'].endswith('.pyc') for row in manifest['files']))
                with self.assertRaisesRegex(DRIVER.Refusal, 'REVIEW_REF_MISSING:source_generation'):
                    DRIVER.validate_reviewed_inputs(clone, selected, review_path)
                self.assertFalse(any(path.name == '__pycache__' for path in clone.rglob('__pycache__')))
            finally:
                ORCH.CANDIDATE = old_candidate_path

if __name__ == '__main__':
    unittest.main()
