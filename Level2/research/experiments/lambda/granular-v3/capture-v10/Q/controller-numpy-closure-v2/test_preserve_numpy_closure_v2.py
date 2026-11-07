import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name('preserve_numpy_closure_v2.py')
spec = importlib.util.spec_from_file_location('numpy_preserver_test_module', SOURCE)
module = importlib.util.module_from_spec(spec)
exec(compile(SOURCE.read_bytes(), str(SOURCE), 'exec'), module.__dict__)


class Body:
    def __init__(self, data):
        self.data = data
    def read(self, size=-1):
        if size < 0:
            out, self.data = self.data, b''
            return out
        out, self.data = self.data[:size], self.data[size:]
        return out


class FakeS3:
    def __init__(self, corrupt_get=False):
        self.calls = []
        self.objects = {}
        self.corrupt_get = corrupt_get
    def put_object(self, **kw):
        self.calls.append(('put', dict(kw)))
        assert kw['IfNoneMatch'] == '*'
        key = kw['Key']
        body = kw['Body']
        self.objects[key] = body
        return {'ETag': '"fixture-etag"', 'VersionId': 'fixture-version',
                'ResponseMetadata': {'HTTPStatusCode': 200, 'RequestId': f'put-{len(self.calls)}'}}
    def get_object(self, **kw):
        self.calls.append(('get', dict(kw)))
        body = self.objects[kw['Key']]
        if self.corrupt_get:
            body = body + b'corrupt'
        return {'Body': Body(body), 'ContentLength': len(self.objects[kw['Key']]),
                'VersionId': 'fixture-version',
                'ResponseMetadata': {'HTTPStatusCode': 200, 'RequestId': f'get-{len(self.calls)}'}}


class FakeSts:
    def get_caller_identity(self):
        return {'Account': module.ACCOUNT, 'Arn': module.PRINCIPAL_ARN,
                'ResponseMetadata': {'HTTPStatusCode': 200, 'RequestId': 'sts-1'}}


class FakeSession:
    s3 = None
    def __init__(self, **kw):
        assert kw == {'profile_name': module.PROFILE, 'region_name': module.REGION}
    def client(self, name, **kw):
        return FakeSts() if name == 'sts' else self.s3


class FakeConfig:
    def __init__(self, **kw):
        assert kw['retries'] == {'total_max_attempts': 1, 'mode': 'standard'}


class NumpyPreservationTests(unittest.TestCase):
    def test_root_review_hash_scope_and_exact_object_set_are_required(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rel = (module.PRESERVATION / module.FORECAST_NAME).as_posix()
            forecast_path = root / rel
            forecast_path.parent.mkdir(parents=True)
            forecast_raw = module.canonical({'conservative_upper_bound_usd':0.01})
            forecast_path.write_bytes(forecast_raw)
            forecast_ref = {'path':rel,'bytes':len(forecast_raw),'sha256':hashlib.sha256(forecast_raw).hexdigest()}
            objects = [{'object_name':f'file-{i}','path':f'objects/{i}','bytes':1,'sha256':str(i)*64} for i in range(5)]
            candidate = {'archive_sha256':'a'*64,'objects':objects,'total_bytes':5,
                         'uploader_ref':{'path':'uploader.py','bytes':1,'sha256':'b'*64},
                         'refs':{module.AUDIT_NAME:{'path':'audit.json','bytes':1,'sha256':'c'*64}}}
            review = {'schema':'controller-numpy-closure-s3-preservation-review-v2','schema_version':2,
                      'status':'ROOT_APPROVED_NUMPY_CLOSURE_S3_PRESERVATION_ONLY','reviewed_by':'root',
                      'bucket':module.BUCKET,'account':module.ACCOUNT,'principal_arn':module.PRINCIPAL_ARN,
                      'profile':module.PROFILE,'region':module.REGION,
                      'key_prefix':f'{module.KEY_BASE}/'+'a'*64+'/', 'archive_sha256':'a'*64,
                      'authorized_object_refs':objects,'uploader_ref':candidate['uploader_ref'],
                      'cost_forecast_ref':forecast_ref,'local_audit_ref':candidate['refs'][module.AUDIT_NAME],
                      'limits':{'max_objects':6,'max_object_bytes':module.MAX_TOTAL_BYTES,
                                'max_sdk_attempts':1,'deadline_seconds':module.DEADLINE_SECONDS},
                      'campaign_admission':False,'deployment_authorized':False,'lambda_invoked':False,
                      'query_invoked':False,'reserve_access':False}
            review_raw = module.canonical(review)
            review_sha = hashlib.sha256(review_raw).hexdigest()
            with patch.object(module, 'CAP', root):
                module.validate_review(review, review_raw, candidate, review_sha)
                with self.assertRaisesRegex(module.Refusal,'ROOT_REVIEW_SHA_MISMATCH'):
                    module.validate_review(review, review_raw, candidate, '0'*64)
                bad = dict(review, authorized_object_refs=objects[:-1])
                with self.assertRaisesRegex(module.Refusal,'ROOT_REVIEW_OBJECT_SET'):
                    module.validate_review(bad, module.canonical(bad), candidate,
                                           hashlib.sha256(module.canonical(bad)).hexdigest())

    def test_reserved_paths_and_symlink_archive_targets_refuse(self):
        with self.assertRaisesRegex(module.Refusal, 'PATH_RESERVED'):
            module.safe_rel('evidence/reserve/file')
        manifest = {'members': [{'path':'bad-link','type':'symlink','bytes':0,
                    'mode':0o777,'link_target':'../../escape','source_path':'/source/link',
                    'resolved_source_path':'/outside'}], 'member_count':1,'raw_bytes':0}
        with tempfile.TemporaryDirectory() as td:
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode='w:gz') as tf:
                info = tarfile.TarInfo('bad-link')
                info.type = tarfile.SYMTYPE
                info.linkname = '../../escape'
                tf.addfile(info)
                info = tarfile.TarInfo('closure-member-manifest.json')
                body = module.canonical(manifest)
                info.size = len(body)
                tf.addfile(info, io.BytesIO(body))
            with self.assertRaisesRegex(module.Refusal, 'ARCHIVE_SYMLINK_MISMATCH|SYMLINK_TARGET|SYMLINK_ESCAPES_ARCHIVE'):
                module.verify_tar_archive(archive.getvalue(), manifest, module.canonical(manifest))

    def test_execute_uses_one_conditional_put_and_full_get_for_each_of_six_objects(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            objects = []
            for i in range(5):
                rel = f'payload/object-{i}.bin'
                path = root / rel
                path.parent.mkdir(exist_ok=True)
                body = f'payload-{i}'.encode()
                path.write_bytes(body)
                objects.append({'object_name': f'object-{i}.bin', 'path': rel,
                                'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest()})
            candidate = {'objects': objects, 'total_bytes': sum(x['bytes'] for x in objects),
                         'archive_sha256':'a'*64,
                         'uploader_ref': {'path':'uploader.py','bytes':1,'sha256':'b'*64}}
            review_raw = b'{"fixture":"review"}'
            review_sha = hashlib.sha256(review_raw).hexdigest()
            review = {'key_prefix': module.KEY_BASE + '/' + 'a'*64 + '/'}
            FakeSession.s3 = FakeS3()
            boto3 = types.ModuleType('boto3')
            boto3.__version__ = module.EXPECTED_BOTO3
            boto3.Session = FakeSession
            botocore = types.ModuleType('botocore')
            botocore.__version__ = module.EXPECTED_BOTOCORE
            config_mod = types.ModuleType('botocore.config')
            config_mod.Config = FakeConfig
            with patch.object(module, 'CAP', root), patch.dict(sys.modules, {'boto3':boto3,'botocore':botocore,'botocore.config':config_mod}):
                result = module.execute(review_raw, review_sha, review, candidate)
            self.assertEqual(result['status'], 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION', result.get('failure'))
            self.assertTrue(result['aws_called'])
            self.assertEqual(result['request_counts']['conditional_put'], 6)
            self.assertEqual(result['request_counts']['complete_get'], 6)
            self.assertEqual(len(FakeSession.s3.calls), 12)
            self.assertEqual([x[0] for x in FakeSession.s3.calls], ['put','get'] * 6)
            self.assertTrue(all(call[1].get('ExpectedBucketOwner') == module.ACCOUNT for call in FakeSession.s3.calls))
            self.assertTrue(all(call[1].get('IfNoneMatch') == '*' for call in FakeSession.s3.calls if call[0] == 'put'))
            terminal = json.loads((root / module.PROOF_ROOT / result['action_id'] / 'terminal.json').read_text())
            self.assertEqual(terminal['status'], result['status'])

    def test_failed_get_is_recorded_and_never_retried(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rel = 'payload/one.bin'
            (root / 'payload').mkdir()
            (root / rel).write_bytes(b'body')
            objects = [{'object_name':f'o{i}.bin','path':rel,'bytes':4,
                        'sha256':hashlib.sha256(b'body').hexdigest()} for i in range(5)]
            candidate = {'objects':objects,'total_bytes':20,'archive_sha256':'c'*64,
                         'uploader_ref':{'path':'uploader.py','bytes':1,'sha256':'d'*64}}
            review_raw = b'review'
            review = {'key_prefix':module.KEY_BASE+'/'+'c'*64+'/'}
            FakeSession.s3 = FakeS3(corrupt_get=True)
            boto3 = types.ModuleType('boto3')
            boto3.__version__ = module.EXPECTED_BOTO3
            boto3.Session = FakeSession
            botocore = types.ModuleType('botocore')
            botocore.__version__ = module.EXPECTED_BOTOCORE
            config_mod = types.ModuleType('botocore.config')
            config_mod.Config = FakeConfig
            with patch.object(module, 'CAP', root), patch.dict(sys.modules, {'boto3':boto3,'botocore':botocore,'botocore.config':config_mod}):
                result = module.execute(review_raw, hashlib.sha256(review_raw).hexdigest(), review, candidate)
            self.assertEqual(result['status'], 'FAILED_MANUAL_RECONCILIATION_REQUIRED')
            self.assertEqual(result['request_counts']['conditional_put'], 1, result.get('failure'))
            self.assertEqual(result['request_counts']['complete_get'], 1)
            self.assertEqual(len(FakeSession.s3.calls), 2)
            self.assertEqual(result['failure']['error_code'], 'GET_BODY_OVERRUN')


if __name__ == '__main__':
    unittest.main()
