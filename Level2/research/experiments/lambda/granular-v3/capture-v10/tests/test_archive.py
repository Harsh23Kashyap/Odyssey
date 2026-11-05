import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import atomic_create, atomic_create_json, digest, render_journal, run_action
from archive import assert_readable, contained, create_manifest, freeze_sources, verify_manifest, verify_sources


class ArchiveTests(unittest.TestCase):
    def test_immutable_idempotent_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'record'; atomic_create(path, b'first'); atomic_create(path, b'first')
            with self.assertRaisesRegex(ValueError, 'IMMUTABLE_OUTPUT_CONFLICT'):
                atomic_create(path, b'changed')
            self.assertEqual(path.read_bytes(), b'first')

    def test_path_escape_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'PATH_ESCAPE'):
                contained(root, '../other')
            (root/'real').mkdir(); (root/'alias').symlink_to(root/'real', target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'SYMLINK'):
                contained(root, 'alias/file')
            (root/'real/file').write_text('content')
            with self.assertRaisesRegex(ValueError, 'SYMLINK'):
                create_manifest(root, [root/'alias'], root/'manifest.json')
            with self.assertRaisesRegex(ValueError, 'SYMLINK'):
                assert_readable(root/'alias/file', root)

    def test_manifest_roundtrip_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'data').mkdir(); (root/'data/a').write_text('a')
            path = root/'manifest.json'; create_manifest(root, [root/'data'], path)
            self.assertEqual(verify_manifest(root, path)['status'], 'VERIFIED')
            (root/'data/a').write_text('b')
            with self.assertRaisesRegex(ValueError, 'CONTENT_MISMATCH'):
                verify_manifest(root, path)

    def test_missing_manifest_input_not_empty_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                create_manifest(root, [root/'missing'], root/'index')

    def test_reserve_sealed_in_ordinary_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root/'evidence/sealed-reserve/raw.json'
            atomic_create_json(path, {'timing': 999})
            with self.assertRaisesRegex(PermissionError, 'RESERVE_IS_SEALED'):
                assert_readable(path, root)
            self.assertEqual(assert_readable(path, root, integrity_only=True), path.resolve())

    def test_unseal_bound_to_frozen_candidate_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root/'evidence/sealed-reserve/raw.json'
            atomic_create_json(path, {'timing': 999}); candidate = root/'future-model.json'; candidate.write_text('{}')
            receipt = root/'unseal.json'; atomic_create_json(receipt, {'operation': 'UNSEAL_RESERVE', 'authorization': 'EXPLICIT_USER',
                'purpose': 'A future independent validation', 'created_utc_ns': 1, 'frozen_candidate_path': candidate.name,
                'frozen_candidate_sha256': digest(candidate)})
            self.assertEqual(assert_readable(path, root, unseal=receipt), path.resolve())
            candidate.write_text('{"changed":true}')
            with self.assertRaisesRegex(PermissionError, 'INVALID_RESERVE'):
                assert_readable(path, root, unseal=receipt)

    def test_source_freeze_preserves_actual_bytes_and_detects_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'python').mkdir(); file = root/'python/a.py'; file.write_text('print(1)')
            freeze = freeze_sources(root); verify_sources(root)
            record = json.loads(freeze.read_text())['artifacts'][0]
            self.assertEqual((root/record['archived_path']).read_text(), 'print(1)')
            file.write_text('print(2)')
            with self.assertRaisesRegex(ValueError, 'SOURCE_CHANGED'):
                verify_sources(root)

    def test_started_and_failure_receipts_are_durable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def fail(directory):
                self.assertEqual(json.loads((directory/'started.json').read_text())['status'], 'STARTED')
                raise RuntimeError('actual failure')
            with self.assertRaises(RuntimeError):
                run_action(root, 'fail', ['test'], fail)
            terminal = next((root/'evidence/actions').glob('*/terminal.json'))
            self.assertEqual(json.loads(terminal.read_text())['status'], 'FAILED')

    def test_reserve_action_only_exposes_integrity_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = run_action(root, 'reserve', ['python', 'campaign.py', 'reserve'],
                lambda _: {'state': 'CAPTURE_COMPLETE', 'mean_duration': 100, 'new_attempts': 500})
            self.assertNotIn('elapsed_ns', receipt)
            self.assertNotIn('completed_utc_ns', receipt)
            self.assertNotIn('mean_duration', receipt['result'])
            self.assertNotIn('new_attempts', receipt['result'])
            self.assertEqual(receipt['result']['state'], 'CAPTURE_COMPLETE')
            self.assertTrue((root / receipt['sealed_receipt']['path']).is_file())

    def test_journal_preserves_engineer_prose(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root/'ENGINEERING-JOURNAL.md'; path.write_text('# Why we did this\nKeep this paragraph.\n')
            run_action(root, 'inspect', ['test'], lambda _: {})
            render_journal(root); render_journal(root)
            self.assertIn('Keep this paragraph.', path.read_text())
            self.assertEqual(path.read_text().count('<!-- ACTION-RECEIPTS:BEGIN -->'), 1)

    def test_lossless_compression_replay_and_manifest_verify(self):
        from archive import compress_lossless, verify_compressed
        from actions import digest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); path = root / 'chunk.gtrace'; raw = b'abcd' * 10000
            path.write_bytes(raw); sha = digest(path)
            compressed, metadata = compress_lossless(path, sha, len(raw))
            self.assertFalse(path.exists()); self.assertLess(compressed.stat().st_size, len(raw))
            self.assertEqual(verify_compressed(compressed, metadata)['decoded_sha256'], sha)
            compressed2, _ = compress_lossless(path, sha, len(raw)); self.assertEqual(compressed, compressed2)
            manifest = root / 'index.json'; create_manifest(root, [compressed], manifest)
            self.assertEqual(verify_manifest(root, manifest)['status'], 'VERIFIED')
            content = json.loads(manifest.read_text()); self.assertEqual(content['files'][0]['decoded']['decoded_sha256'], sha)

    def test_source_freeze_rejects_new_source_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root / 'python').mkdir(); (root / 'python/a.py').write_text('x=1')
            freeze_sources(root); (root / 'python/new.py').write_text('y=2')
            with self.assertRaisesRegex(ValueError, 'FILE_SET_CHANGED'):
                verify_sources(root)

    def test_input_archive_preserves_independent_bytes(self):
        from input_archive import archive_inputs
        from actions import digest
        from unittest.mock import patch
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / 'original.parquet'; source.write_bytes(b'parquet-fixture')
            manifest = {'total_bytes': source.stat().st_size, 'files': [{'local_path': str(source), 'sha256': digest(source),
                'size_bytes': source.stat().st_size, 'scale_factor': 1, 'table': 'lineitem', 's3_key': 'sf1/lineitem.parquet'}]}
            (root / 'config').mkdir(); (root / 'config/dataset-manifest.json').write_text(json.dumps(manifest))
            with patch('input_archive.shutil.disk_usage', return_value=SimpleNamespace(free=100*1024**3)):
                result = archive_inputs(root, {'aws': {'bucket': 'bucket', 'input_prefix': 'inputs/frozen'}})
            archived = result['artifact_paths'][1]
            source.write_bytes(b'mutated source')
            self.assertEqual(archived.read_bytes(), b'parquet-fixture')

    def test_remote_archive_upload_checks_server_checksum_and_reconciles(self):
        from archive_upload import upload
        import base64
        class Missing(Exception):
            response = {'Error': {'Code': '404'}}
        class S3:
            def __init__(self):
                self.objects = {}; self.data = {}; self.puts = 0
            def head_object(self, **kwargs):
                if kwargs['Key'] not in self.objects: raise Missing()
                return self.objects[kwargs['Key']]
            def put_object(self, **kwargs):
                self.puts += 1; data = kwargs['Body'].read(); self.data[kwargs['Key']] = data
                self.asserted = kwargs['IfNoneMatch'] == '*'
                self.objects[kwargs['Key']] = {'ContentLength': len(data), 'Metadata': kwargs['Metadata'],
                    'ChecksumSHA256': kwargs['ChecksumSHA256'], 'VersionId': 'v1'}
                return {}
            def get_object(self, **kwargs):
                import io
                return dict(self.objects[kwargs['Key']], Body=io.BytesIO(self.data[kwargs['Key']]))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); file = root / 'content'; file.write_bytes(b'actual bytes')
            manifest = root / 'evidence/closure/index.json'; create_manifest(root, [file], manifest)
            client = S3(); config = {'aws': {'bucket': 'owner-bucket', 'artifact_prefix': 'campaigns/test'}}
            result = upload(root, config, client); self.assertEqual(result['unique_objects'], 2)
            self.assertTrue(client.asserted); self.assertEqual(client.puts, 2)
            upload(root, config, client); self.assertEqual(client.puts, 2)

    def test_source_freeze_retains_only_explicit_approval_proof_bytes(self):
        from archive import source_paths
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); approvals=root/'evidence/receipts/approvals'
            a=approvals/'readiness.json'; b=approvals/'cache.json'; other=approvals/'unrelated.json'
            for p in (a,b,other): atomic_create_json(p, {'owner_approved':True,'name':p.name})
            config={'shared_budget_amendment':{'approval_path':str(a.relative_to(root)),'approval_sha256':digest(a)},
                'local_archive_cache':{'mode':'s3_durable_bounded','approval_path':str(b.relative_to(root)),'approval_sha256':digest(b)}}
            atomic_create_json(root/'config/campaign.json',config)
            listed=source_paths(root)
            self.assertIn(a.resolve(),listed);self.assertIn(b.resolve(),listed);self.assertNotIn(other.resolve(),listed)
            frozen=json.loads(freeze_sources(root).read_text())
            for proof in (a,b):
                row=next(v for v in frozen['artifacts'] if v['path']==str(proof.relative_to(root)))
                self.assertEqual((root/row['archived_path']).read_bytes(),proof.read_bytes())
            b.write_text('tampered')
            with self.assertRaisesRegex(ValueError,'SOURCE_APPROVAL_HASH_MISMATCH'): source_paths(root)
            b.unlink()
            with self.assertRaisesRegex(ValueError,'SOURCE_APPROVAL_BYTES_MISSING'): source_paths(root)

    def test_source_paths_legacy_and_symlinked_approval(self):
        from archive import source_paths
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);atomic_create_json(root/'config/campaign.json',{})
            self.assertEqual(source_paths(root),[(root/'config/campaign.json').resolve()])
            real=root/'real.json';real.write_text('{}')
            alias=root/'evidence/receipts/approvals/proof.json';alias.parent.mkdir(parents=True);alias.symlink_to(real)
            (root/'config/campaign.json').write_text(json.dumps({'shared_budget_amendment':{
                'approval_path':str(alias.relative_to(root)),'approval_sha256':digest(real)}}))
            with self.assertRaisesRegex(ValueError,'SYMLINK'): source_paths(root)


    def test_source_paths_preserve_vendor_target_and_exclude_only_cargo_outputs(self):
        from archive import source_path_policy, source_paths
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'Cargo.toml').write_text('[workspace]\nmembers = ["crates/*"]\n')
            (root / 'target').mkdir()
            (root / 'target/build-output.o').write_bytes(b'root output')
            crate = root / 'crates' / 'core'
            (crate / 'src' / 'target').mkdir(parents=True)
            (crate / 'Cargo.toml').write_text('[package]\nname = "core"\nversion = "0.1.0"\n')
            (crate / 'src' / 'target' / 'keep.rs').write_text('pub fn kept() {}\n')
            (crate / 'target').mkdir()
            (crate / 'target' / 'build-output.o').write_bytes(b'crate output')
            (root / 'src' / 'target').mkdir(parents=True)
            (root / 'src' / 'target' / 'keep.rs').write_text('pub fn kept() {}\n')
            vendor = root / 'vendor' / 'registry-vendored' / 'sample-1'
            (vendor / 'src' / 'target').mkdir(parents=True)
            (vendor / '.cargo-checksum.json').write_text(json.dumps({'files': {'src/target/llvm.rs': 'a' * 64}}))
            (vendor / 'src' / 'target' / 'llvm.rs').write_text('pub fn llvm() {}\n')
            (vendor / 'target').mkdir()
            (vendor / 'target' / 'vendor-output.fixture').write_bytes(b'vendor files are preserved')
            (root / 'python' / '__pycache__').mkdir(parents=True)
            (root / 'python' / '__pycache__' / 'ignored.pyc').write_bytes(b'cache')
            paths = {path.relative_to(root).as_posix() for path in source_paths(root)}
            self.assertIn('vendor/registry-vendored/sample-1/.cargo-checksum.json', paths)
            self.assertIn('vendor/registry-vendored/sample-1/src/target/llvm.rs', paths)
            self.assertIn('vendor/registry-vendored/sample-1/target/vendor-output.fixture', paths)
            self.assertIn('src/target/keep.rs', paths)
            self.assertIn('crates/core/src/target/keep.rs', paths)
            self.assertNotIn('target/build-output.o', paths)
            self.assertNotIn('crates/core/target/build-output.o', paths)
            self.assertNotIn('python/__pycache__/ignored.pyc', paths)
            policy = source_path_policy(root)
            self.assertEqual(policy['schema'], 'cargo-source-path-policy-v1')
            self.assertEqual(policy['version'], 1)
            self.assertIn('target', policy['excluded_cargo_build_roots'])
            self.assertIn('crates/core/target', policy['excluded_cargo_build_roots'])
            frozen = freeze_sources(root)
            receipt = json.loads(frozen.read_text())
            self.assertEqual(receipt['source_path_policy'], policy)
            self.assertEqual(verify_sources(root), digest(frozen))


if __name__ == '__main__':
    unittest.main()
