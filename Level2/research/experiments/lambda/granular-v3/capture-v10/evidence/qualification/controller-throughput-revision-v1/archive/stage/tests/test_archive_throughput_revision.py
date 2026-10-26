import hashlib
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve()
REPO = next((parent for parent in HERE.parents
             if (parent / 'Cargo.toml').is_file()
             and (parent / 'config' / 'campaign.json').is_file()
             and (parent / 'python').is_dir()), None)
if REPO is None:
    raise RuntimeError('could not locate capture-v10 repository root')
STAGED_PYTHON = HERE.parents[1] / 'python'
sys.path.insert(0, str(REPO / 'python'))
sys.path.insert(0, str(STAGED_PYTHON))
import controller


class Body(io.BytesIO):
    pass


class MockS3:
    def __init__(self):
        self.objects = {}
        self.gets = []
        self.heads = []
        self.delay = {}
        self.fail_get = set()
        self.wrong_head = {}
        self.lock = threading.Lock()

    def add(self, key, data, version='v1', etag='"etag"'):
        self.objects[('bucket', key, version)] = (data, etag)

    def head_object(self, Bucket, Key, VersionId=None, IfMatch=None):
        with self.lock:
            self.heads.append((Bucket, Key, VersionId, IfMatch))
        version = VersionId or 'v1'
        data, etag = self.objects[(Bucket, Key, version)]
        if IfMatch is not None and IfMatch != etag:
            raise ValueError('IfMatch failed')
        response = {'ContentLength': len(data), 'VersionId': version, 'ETag': etag}
        response['ChecksumSHA256'] = base64.b64encode(hashlib.sha256(data).digest()).decode()
        response['ChecksumType'] = 'FULL_OBJECT'
        response.update(self.wrong_head.get(Key, {}))
        return response

    def get_object(self, Bucket, Key, VersionId=None, IfMatch=None):
        version = VersionId or 'v1'
        with self.lock:
            self.gets.append((Bucket, Key, version))
        if Key in self.fail_get:
            raise RuntimeError('mock full GET failure')
        if self.delay.get(Key):
            time.sleep(self.delay[Key])
        data, etag = self.objects[(Bucket, Key, version)]
        if IfMatch is not None and IfMatch != etag:
            raise ValueError('IfMatch failed')
        return {'Body': Body(data), 'ContentLength': len(data), 'VersionId': version, 'ETag': etag}


def item(key, data, version='v1', etag='"etag"'):
    return {'bucket': 'bucket', 'key': key, 'version_id': version, 'etag': etag,
            'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data), 'version_state': 'VERSIONED'}


class ThroughputRevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base = self.root / 'attempt'
        self.base.mkdir()
        self.s3 = MockS3()

    def tearDown(self):
        self.temp.cleanup()

    def mirror(self, ref, session=None):
        return controller.mirror_artifact(self.root, self.base, self.s3, 'bucket', ref, session)

    def test_exact_identity_reuses_full_get_with_head_and_local_rehash(self):
        data = b'large-ish verified fixture bytes'
        self.s3.add('same', data)
        session = controller.ArtifactMirrorSession()
        first = self.mirror(item('same', data), session)
        second = self.mirror(item('same', data), session)
        self.assertEqual(len(self.s3.gets), 1)
        self.assertEqual(len(self.s3.heads), 2)  # first verifier HEAD, then fresh reuse HEAD
        self.assertEqual(first['remote_verification']['verification'], 'DOWNLOADED_FULL_OBJECT_SHA256')
        self.assertEqual(second['remote_verification'], first['remote_verification'])
        self.assertEqual(second['reuse']['status'], 'REUSED_PRIOR_FULL_GET')
        self.assertIsInstance(second['reuse']['original_full_get_verified_at_ns'], int)

    def test_owner_result_matches_preoptimization_mirror_receipt(self):
        data = b'unchanged receipt schema'
        self.s3.add('schema', data)
        reference = item('schema', data)
        legacy = self.mirror(reference)
        self.s3.gets.clear(); self.s3.heads.clear()
        staged = self.mirror(reference, controller.ArtifactMirrorSession())
        self.assertEqual(staged, legacy)

    def test_distinct_key_and_version_never_share_proof(self):
        data = b'payload'
        self.s3.add('one', data, 'v1')
        self.s3.add('two', data, 'v1')
        self.s3.add('one', data, 'v2')
        session = controller.ArtifactMirrorSession()
        self.mirror(item('one', data, 'v1'), session)
        self.mirror(item('two', data, 'v1'), session)
        self.mirror(item('one', data, 'v2'), session)
        self.assertEqual(len(self.s3.gets), 3)

    def test_wrong_etag_or_version_fails_reuse(self):
        data = b'payload'
        self.s3.add('bad', data)
        session = controller.ArtifactMirrorSession()
        self.mirror(item('bad', data), session)
        self.s3.wrong_head['bad'] = {'ETag': '"changed"'}
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_REUSE_HEAD_IDENTITY_MISMATCH'):
            self.mirror(item('bad', data), session)
        self.s3.wrong_head['bad'] = {'ETag': '"etag"', 'VersionId': 'v2'}
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_REUSE_HEAD_IDENTITY_MISMATCH'):
            self.mirror(item('bad', data), session)

    def test_local_tampering_fails_closed(self):
        data = b'payload'
        self.s3.add('tamper', data)
        session = controller.ArtifactMirrorSession()
        saved = self.mirror(item('tamper', data), session)
        (self.root / saved['path']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_REUSE_LOCAL_BYTES_MISMATCH'):
            self.mirror(item('tamper', data), session)

    def test_full_get_failure_does_not_leave_reusable_future(self):
        data = b'payload'
        self.s3.add('fail', data)
        self.s3.fail_get.add('fail')
        session = controller.ArtifactMirrorSession()
        with self.assertRaisesRegex(RuntimeError, 'mock full GET failure'):
            self.mirror(item('fail', data), session)
        self.s3.fail_get.clear()
        result = self.mirror(item('fail', data), session)
        self.assertEqual(result['remote_verification']['verification'], 'DOWNLOADED_FULL_OBJECT_SHA256')
        self.assertEqual(len(self.s3.gets), 2)

    def test_parallel_results_preserve_input_order_and_join(self):
        refs = []
        for name, delay in [('slow', .06), ('fast', .005), ('middle', .02)]:
            data = name.encode()
            self.s3.add(name, data)
            self.s3.delay[name] = delay
            refs.append(item(name, data))
        result = controller._mirror_artifacts_parallel(self.root, self.base, self.s3, 'bucket', refs,
                                                        controller.ArtifactMirrorSession(), workers=3)
        self.assertEqual([row['source']['key'] for row in result], ['slow', 'fast', 'middle'])
        self.assertEqual(len(self.s3.gets), 3)
        self.assertTrue(all((self.root / row['path']).is_file() for row in result))

    def test_concurrent_duplicate_identity_has_one_full_get(self):
        data = b'concurrent payload'
        self.s3.add('duplicate', data)
        self.s3.delay['duplicate'] = .04
        session = controller.ArtifactMirrorSession()
        refs = [item('duplicate', data) for _ in range(6)]
        result = controller._mirror_artifacts_parallel(self.root, self.base, self.s3, 'bucket', refs, session)
        self.assertEqual(len(self.s3.gets), 1)
        self.assertEqual(len(result), 6)
        self.assertEqual(result[0]['source']['key'], result[-1]['source']['key'])

    def test_reuse_receipt_verification_marker_tamper_fails(self):
        data = b'payload'
        self.s3.add('receipt', data)
        session = controller.ArtifactMirrorSession()
        self.mirror(item('receipt', data), session)
        future = next(iter(session._futures.values()))
        saved, _private_timestamp = future.result()
        saved['remote_verification']['verification'] = 'HEAD_ONLY'
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_REUSE_PROOF_IDENTITY'):
            self.mirror(item('receipt', data), session)

    def test_head_checksum_mismatch_fails_closed(self):
        data = b'payload'
        self.s3.add('checksum', data)
        session = controller.ArtifactMirrorSession()
        self.mirror(item('checksum', data), session)
        self.s3.wrong_head['checksum'] = {'ChecksumSHA256': 'not-the-hash'}
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_REUSE_HEAD_CHECKSUM_MISMATCH'):
            self.mirror(item('checksum', data), session)

    def test_composite_checksum_is_preserved_but_not_misread_as_full_hash(self):
        data = b'payload'
        self.s3.add('composite', data)
        session = controller.ArtifactMirrorSession()
        self.mirror(item('composite', data), session)
        self.s3.wrong_head['composite'] = {'ChecksumSHA256': 'composite-value', 'ChecksumType': 'COMPOSITE'}
        reused = self.mirror(item('composite', data), session)
        self.assertEqual(reused['reuse']['head_checksum_type'], 'COMPOSITE')
        self.assertEqual(reused['reuse']['head_checksum_sha256'], 'composite-value')

    def test_missing_caller_etag_reuse_still_pins_original_etag(self):
        data = b'unversioned payload'
        self.s3.add('unversioned', data, etag='"old"')
        supplied = {'bucket': 'bucket', 'key': 'unversioned', 'sha256': hashlib.sha256(data).hexdigest(),
                    'bytes': len(data)}
        session = controller.ArtifactMirrorSession()
        self.mirror(supplied, session)
        self.s3.objects[('bucket', 'unversioned', 'v1')] = (data, '"replacement"')
        with self.assertRaises(Exception):
            self.mirror(supplied, session)

    def test_parallel_mirroring_keeps_controller_timing_context(self):
        data = b'timed'
        self.s3.add('timed', data)
        from operations import ControllerTimings
        timer = ControllerTimings(self.base, 'attempt-1')
        with timer.activate():
            self.s3.add('timed2', data + b'2')
            controller._mirror_artifacts_parallel(self.root, self.base, self.s3, 'bucket',
                [item('timed', data), item('timed2', data + b'2')], controller.ArtifactMirrorSession())
        events = [json.loads(line) for line in timer.path.read_text().splitlines()]
        self.assertTrue(any(e.get('name') == 'artifact_get_hash_persist' and e['event'] == 'STARTED' for e in events))
        started = {e['id']: e for e in events if e['event'] == 'STARTED'}
        terminal = {e['id']: e for e in events if e['event'] == 'TERMINAL'}
        mirror_scopes = [e for e in started.values() if e['name'] == 'artifact_get_hash_persist']
        total = next(e for e in started.values() if e['name'] == 'controller_operation_total')
        self.assertEqual(len(mirror_scopes), 2)
        self.assertTrue(all(e['parent_id'] == total['id'] for e in mirror_scopes))
        stream_scopes = [e for e in started.values() if e['name'] == 'artifact_stream_hash_verify_persist']
        self.assertEqual(len(stream_scopes), 2)
        self.assertTrue(all(e['parent_id'] in {m['id'] for m in mirror_scopes} for e in stream_scopes))
        intervals = sorted((e['offset_ns'], e['offset_ns'] + terminal[e['id']]['duration_ns']) for e in stream_scopes)
        self.assertLess(intervals[1][0], intervals[0][1], 'mocked streams should overlap in wall time')
        sealed = json.loads((timer.directory / 'sealed.json').read_text())
        self.assertEqual(sealed['unfinished_scopes'], 0)


if __name__ == '__main__':
    unittest.main()
