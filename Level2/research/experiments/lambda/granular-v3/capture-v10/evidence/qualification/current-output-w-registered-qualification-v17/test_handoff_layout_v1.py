from __future__ import annotations
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]

def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module

reader = load_module(HERE / 'qualification_driver_v1.py', 'w_qualification_driver_v9')
writer = load_module(CAP / 'evidence/qualification/current-output-w-hosted-v5/hosted_w_driver_v5.py', 'w_build_writer_v5')

class HandoffLayoutTests(unittest.TestCase):
    def make_writer_tree(self, base: Path):
        stage = base / 'stage'
        artifact = stage / 'results'
        files = {
            'binaries/bootstrap': b'ELF-like worker bytes',
            'binaries/telemetry-extension': b'helper',
            'binaries/telemetry-limit-launcher': b'launcher',
            'tools/fixture_runner.py': b'runner',
            'tools/compat.py': b'compat',
            'tools/fixture-plan.json': b'{"cases":[],"negative_cases":[]}\n',
            'source/SOURCE-CANDIDATE-MANIFEST.json': json.dumps({'parent_main_source_sha256': 'a' * 64, 'main_build_sha256': 'b' * 64, 'qualification_issued': False}).encode() + b'\n',
            'source/config/model-protocol.json': b'{"protocol": 1}\n',
            'source/fixtures/f.dat': b'fixture',
            'image.tar': b'image object',
            'overlay.tar.gz': b'overlay object',
            'results/fixture-derivation.json': b'{}\n',
            'results/telemetry-layer.zip': b'layer zip',
        }
        for rel, body in files.items():
            path = stage / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        source = stage / 'source'
        rows = []
        for path in sorted(p for p in source.rglob('*') if p.is_file() and p.name != 'SOURCE-CANDIDATE-MANIFEST.json'):
            body = path.read_bytes()
            rows.append({'path': str(path.relative_to(source)), 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(), 'mode': path.stat().st_mode & 0o777})
        (source / 'SOURCE-CANDIDATE-MANIFEST.json').write_text(json.dumps({
            'parent_main_source_sha256': 'a' * 64,
            'main_build_sha256': 'b' * 64,
            'qualification_issued': False,
            'files': rows,
        }, sort_keys=True) + '\n')
        return stage, artifact

    def test_actual_v5_writer_layout_and_v9_reader_bind_outer_compiled_files(self):
        with tempfile.TemporaryDirectory(dir=CAP) as td:
            base = Path(td)
            root = base / 'repo'
            root.mkdir()
            stage, artifact = self.make_writer_tree(base)
            bootstrap = (stage / 'binaries/bootstrap').read_bytes()
            worker_sha = hashlib.sha256(bootstrap).hexdigest()
            source_sha = hashlib.sha256((stage / 'source/SOURCE-CANDIDATE-MANIFEST.json').read_bytes()).hexdigest()
            layer_sha = hashlib.sha256((stage / 'results/telemetry-layer.zip').read_bytes()).hexdigest()
            objects = {
                'fixture_data': {'fixture_local_path': 'fixtures/f.dat'},
                'image': {'filename': 'image.tar', 'bytes': len(b'image object'), 'sha256': hashlib.sha256(b'image object').hexdigest()},
                'python_overlay': {'filename': 'overlay.tar.gz', 'bytes': len(b'overlay object'), 'sha256': hashlib.sha256(b'overlay object').hexdigest()},
            }
            contract = {
                'fixture_source_refs': [{'path': 'config/model-protocol.json'}],
                'objects': objects,
            }
            contract_path = root / 'source-build-contract.json'
            contract_bytes = json.dumps(contract, sort_keys=True).encode()
            contract_path.write_bytes(contract_bytes)
            source_ref = {'path': 'source-build-contract.json', 'bytes': len(contract_bytes), 'sha256': hashlib.sha256(contract_bytes).hexdigest()}
            elf = {'machine': 'test-fixture', 'class': 64}
            build = {
                'schema': 'isolated-current-output-w-build-v1',
                'status': 'BUILT_TESTED_NOT_QUALIFIED',
                'parent_main_source_sha256': 'a' * 64,
                'parent_main_build_sha256': 'b' * 64,
                'output_source_manifest_sha256': source_sha,
                'overlay_sha256': reader.OVERLAY,
                'worker_elf': elf,
                'worker_sha256': worker_sha,
                'worker_zip_sha256': '',
                'helper_sha256': hashlib.sha256(b'helper').hexdigest(),
                'launcher_sha256': hashlib.sha256(b'launcher').hexdigest(),
                'layer_sha256': layer_sha,
                'toolchain_manifest_ref': {'path': 'toolchain.json'},
                'helper_recompiled': False,
                'main_source_mutated': False,
            }
            worker_zip = stage / 'results/worker.zip'
            with zipfile.ZipFile(worker_zip, 'w', compression=zipfile.ZIP_STORED) as zf:
                zf.writestr('bootstrap', bootstrap)
            build['worker_zip_sha256'] = hashlib.sha256(worker_zip.read_bytes()).hexdigest()
            (stage / 'results/build-manifest.json').write_text(json.dumps(build, sort_keys=True) + '\n')
            compiled_receipt = {
                'status': 'NATIVE_TESTS_PASSED_ELF_BUILT_PACKAGING_PENDING_NOT_QUALIFIED',
                'worker_elf': elf,
                'worker_sha256': worker_sha,
                'source_manifest_sha256': source_sha,
                'native_tests_precede_worker_build': True,
                'qualification_issued': False,
            }
            (artifact / 'compiled-bootstrap').write_bytes(bootstrap)
            (artifact / 'compiled-bootstrap-receipt.json').write_text(json.dumps(compiled_receipt, sort_keys=True) + '\n')
            writer_inputs = dict(contract, _contract_sha256=source_ref['sha256'], _review_sha256='d' * 64)
            with patch.dict('os.environ', {'GITHUB_RUN_ID': str(reader.BUILD_RUN), 'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_SHA': reader.HEAD_SHA}):
                writer.export_handoff(root, stage, writer_inputs, stage / 'source')
            handoff = json.loads((artifact / 'handoff.json').read_text())
            with __import__('tarfile').open(artifact / 'build-fixture-handoff.tar.gz', 'r:gz') as tf:
                first = tf.next()
                self.assertEqual(first.name, 'handoff-manifest.json')
                manifest = json.loads(tf.extractfile(first).read())
            member_paths = {row['path'] for row in manifest['rows']}
            self.assertNotIn('results/compiled-bootstrap', member_paths)
            self.assertNotIn('results/compiled-bootstrap-receipt.json', member_paths)
            self.assertTrue((artifact / 'compiled-bootstrap').is_file())
            self.assertTrue((artifact / 'compiled-bootstrap-receipt.json').is_file())
            c = {
                'source_build_contract_ref': source_ref,
                'source_build_review_ref': {'sha256': 'd' * 64},
                'source_freeze_sha256': 'a' * 64,
                'source_build_sha256': 'b' * 64,
                'objects': {'image': objects['image'], 'python_overlay': objects['python_overlay']},
                'layer_sha256': layer_sha,
            }
            reader.HELPER = build['helper_sha256']
            reader.LAUNCHER = build['launcher_sha256']
            reader.LAYER = layer_sha
            read_stage = base / 'read-stage'
            read_stage.mkdir()
            with patch.dict('os.environ', {'GITHUB_RUN_ID': str(reader.BUILD_RUN), 'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_SHA': reader.HEAD_SHA}):
                reader.restore_handoff(read_stage, artifact, c, root)
            self.assertEqual(hashlib.sha256((read_stage / 'binaries/bootstrap').read_bytes()).hexdigest(), worker_sha)
            self.assertEqual((read_stage / 'results/handoff-verification.json').is_file(), True)

    def test_outer_compiled_bytes_must_match_inner_bootstrap(self):
        with tempfile.TemporaryDirectory(dir=CAP) as td:
            stage, artifact = self.make_writer_tree(Path(td))
            source_sha = hashlib.sha256((stage / 'source/SOURCE-CANDIDATE-MANIFEST.json').read_bytes()).hexdigest()
            worker_sha = hashlib.sha256((stage / 'binaries/bootstrap').read_bytes()).hexdigest()
            elf = {'machine': 'test-fixture', 'class': 64}
            (artifact / 'compiled-bootstrap').write_bytes((stage / 'binaries/bootstrap').read_bytes())
            (artifact / 'compiled-bootstrap-receipt.json').write_text(json.dumps({
                'status': 'NATIVE_TESTS_PASSED_ELF_BUILT_PACKAGING_PENDING_NOT_QUALIFIED',
                'worker_sha256': worker_sha,
                'source_manifest_sha256': source_sha,
                'native_tests_precede_worker_build': True,
                'qualification_issued': False,
                'worker_elf': elf,
            }))
            build = {'worker_sha256': worker_sha, 'output_source_manifest_sha256': source_sha, 'worker_elf': elf}
            (artifact / 'compiled-bootstrap').write_bytes(b'wrong bytes')
            with self.assertRaisesRegex(reader.Refused, 'BUILD_WORKER_BINDING'):
                reader.validate_outer_compiled_build(artifact, stage, build, source_sha)

    def test_reader_fails_closed_if_outer_receipt_missing(self):
        with tempfile.TemporaryDirectory(dir=CAP) as td:
            stage, artifact = self.make_writer_tree(Path(td))
            (artifact / 'compiled-bootstrap').write_bytes((stage / 'binaries/bootstrap').read_bytes())
            with self.assertRaisesRegex(reader.Refused, 'OUTER_COMPILED_BUILD_MEMBER'):
                reader.validate_outer_compiled_build(artifact, stage, {}, '0' * 64)

if __name__ == '__main__':
    unittest.main()
