import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import digest
from input_archive import verify_remote_inputs_full, verify_archived_remote_inputs_full, external_references, rehydrate_external_inputs


class FakeS3:
    def __init__(self):
        self.objects = {}; self.get_calls = []; self.fail_at = None
    def add(self, bucket, key, body, version='v1'):
        self.objects[(bucket, key)] = (body, version, '"etag-' + hashlib.md5(body).hexdigest() + '"')
    def head_object(self, Bucket, Key, **kwargs):
        body, version, etag = self.objects[(Bucket, Key)]
        result = {'ContentLength': len(body), 'ETag': etag}
        if version is not None: result['VersionId'] = version
        return result
    def get_object(self, Bucket, Key, **kwargs):
        if self.fail_at is not None and len(self.get_calls) == self.fail_at:
            self.fail_at = None
            raise RuntimeError('INTERRUPTED_FIXTURE_GET')
        body, version, etag = self.objects[(Bucket, Key)]
        self.get_calls.append((Bucket, Key, kwargs))
        result = {'ContentLength': len(body), 'ETag': etag, 'Body': io.BytesIO(body)}
        if version is not None: result['VersionId'] = version
        return result


class InputFullArchiveTests(unittest.TestCase):
    def fixture(self, root):
        (root / 'config').mkdir()
        rows=[]; fake=FakeS3(); config={'campaign_id':'fixture','aws':{'bucket':'fixture-bucket','input_prefix':'inputs/frozen'}}
        tables=['customer','lineitem','nation','orders','part','partsupp','region','supplier']
        for sf in (1,2,5,10):
            for table in tables:
                body=(f'parquet-object-{table}' if table in ('nation','region') else f'parquet-object-{table}-sf{sf}').encode()
                sha=hashlib.sha256(body).hexdigest(); key=f'inputs/frozen/sf{sf}/{table}.parquet'
                rows.append({'table':table,'scale_factor':sf,'s3_key':f'sf{sf}/{table}.parquet','sha256':sha,'size_bytes':len(body)})
                fake.add('fixture-bucket',key,body,version=('null' if (sf,table)==(1,'nation') else None if (sf,table)==(1,'region') else f'v{sf}-{table}'))
        manifest={'files':rows,'total_bytes':sum(row['size_bytes'] for row in rows)}
        manifest_path=root/'config/dataset-manifest.json'; manifest_path.write_text(json.dumps(manifest))
        config['aws']['bucket']='fixture-bucket'
        (root/'config/campaign.json').write_text(json.dumps(config))
        return fake,config,rows

    def test_full_gate_streams_all_objects_and_keeps_version_states(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,rows=self.fixture(root)
            result=verify_remote_inputs_full(root,config,s3=fake)
            self.assertEqual(result['files'],32)
            self.assertEqual(len(fake.get_calls),32)
            self.assertFalse((root/'evidence/inputs/objects').exists())
            record=json.loads((root/'evidence/inputs/remote-full.json').read_text())
            self.assertEqual(record['total_bytes'],sum(row['size_bytes'] for row in rows))
            states={(row['scale_factor'],row['table']):row['version_state'] for row in record['files']}
            self.assertEqual(states[(1,'customer')],'VERSIONED')
            self.assertEqual(states[(1,'nation')],'NULL_VERSION')
            self.assertEqual(states[(1,'region')],'UNVERSIONED')
            refs=external_references(root)
            self.assertEqual(len(refs),26)
            self.assertEqual(refs[0]['encoding'], 'raw')
            nation=next(row for row in refs if row['dataset_aliases'][0]['table']=='nation')
            self.assertEqual(len(nation['dataset_aliases']),4)
            import remote_archive
            combined=remote_archive.external_references(root)
            self.assertEqual(len(combined),26)
            self.assertEqual(len({row['path'] for row in combined}),26)
            self.assertEqual(verify_archived_remote_inputs_full(root,config)['status'],
                'ARCHIVED_FULL_INPUT_IDENTITIES_REVALIDATED_OFFLINE')
            before=len(fake.get_calls)
            verify_remote_inputs_full(root,config,s3=fake)
            self.assertEqual(len(fake.get_calls),before)

    def test_wrong_body_or_incomplete_identity_fails_full_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,rows=self.fixture(root)
            key='inputs/frozen/sf1/lineitem.parquet'
            wrong=b'x' * len(fake.objects[('fixture-bucket',key)][0])
            self.assertEqual(len(wrong),len(fake.objects[('fixture-bucket',key)][0]))
            fake.objects[('fixture-bucket',key)] = (wrong, 'v7', '"wrong"')
            with self.assertRaisesRegex(ValueError,'FULL_BYTES'):
                verify_remote_inputs_full(root,config,s3=fake)
            self.assertFalse((root/'evidence/inputs/remote-full.json').exists())

    def test_offline_index_is_bound_to_frozen_manifest_and_complete_coverage(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,_=self.fixture(root)
            verify_remote_inputs_full(root,config,s3=fake)
            path=root/'evidence/inputs/remote-full.json'
            record=json.loads(path.read_text());record['files'].pop();path.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError,'COVERAGE'):
                external_references(root)

    def test_full_read_index_rejects_null_unversioned_confusion_and_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,_=self.fixture(root)
            verify_remote_inputs_full(root,config,s3=fake)
            index=root/'evidence/inputs/remote-full.json'
            record=json.loads(index.read_text())
            record['files'][0]['version_state']='NULL_VERSION'
            index.write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError,'IDENTITY'):
                external_references(root)
            index.unlink(); target=root/'outside.json';target.write_text('{}');index.symlink_to(target)
            with self.assertRaisesRegex(ValueError,'SYMLINK'):
                external_references(root)

    def test_interrupted_full_read_resumes_only_unverified_objects(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,_=self.fixture(root)
            fake.fail_at=3
            with self.assertRaisesRegex(RuntimeError,'INTERRUPTED'):
                verify_remote_inputs_full(root,config,s3=fake)
            self.assertEqual(len(list((root/'evidence/inputs/full-reads').glob('*/verified.json'))),3)
            verify_remote_inputs_full(root,config,s3=fake)
            self.assertEqual(len(fake.get_calls),32)

    def test_legacy_progress_receipt_requires_exact_version_and_metadata_semantics(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,_=self.fixture(root)
            fake.fail_at=1
            with self.assertRaisesRegex(RuntimeError,'INTERRUPTED'):
                verify_remote_inputs_full(root,config,s3=fake)
            source=next((root/'evidence/inputs/full-reads').glob('*/verified.json'))
            record=json.loads(source.read_text())
            legacy=root/'evidence/inputs/full-reads'/record['expected_sha256']/'verified.json'
            legacy.parent.mkdir(parents=True);legacy.write_text(json.dumps({**record,'version_state':'UNVERSIONED'}))
            source.unlink()
            with self.assertRaisesRegex(ValueError,'PROGRESS_IDENTITY'):
                verify_remote_inputs_full(root,config,s3=fake)

    def test_selected_dataset_rehydration_is_explicit_and_restores_verified_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); fake,config,rows=self.fixture(root)
            verify_remote_inputs_full(root,config,s3=fake)
            approval=root/'evidence/approval.json';approval.parent.mkdir(parents=True,exist_ok=True)
            approval.write_text(json.dumps({'owner_approved':True,'campaign_id':'fixture',
                'amendment_type':'COMPLETE_RAW_S3_BOUNDED_LOCAL_CACHE','local_raw_payload_cache_max_bytes':1024**2,
                'local_pre_dispatch_minimum_free_bytes':1,'historical_local_deletion_authorized':False,
                'remote_deletion_authorized':False,'event_sampling_authorized':False,
                'raw_evidence_retention':'COMPLETE_S3_BYTES_WITH_SHA256_SIZE_AND_VERSION_PROVENANCE'}))
            from actions import digest
            config['local_archive_cache']={'mode':'s3_durable_bounded','max_bytes':1024**2,'min_free_bytes':1,
                'approval_path':'evidence/approval.json','approval_sha256':digest(approval),
                'raw_evidence_authority':'S3_FULL_SHA256_VERIFIED',
                'offline_contract':'RETAINED_ANALYSIS_CLOSURE_PLUS_EXPLICIT_RAW_REHYDRATION',
                'partial_trace_policy':'PIN_UNTIL_DIRECTLY_VERIFIED'}
            (root/'config/campaign.json').write_text(json.dumps(config))
            nation=next(row for row in external_references(root) if row['dataset_aliases'][0]['table']=='nation')
            path=nation['path']
            first_alias=nation['dataset_aliases'][0]['remote']
            del fake.objects[(first_alias['bucket'],first_alias['key'])]
            result=rehydrate_external_inputs(root,config,fake,[path])
            target=root/path
            self.assertTrue(target.is_file())
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(),nation['sha256'])
            self.assertEqual(result['status'],'SELECTED_DATASET_OBJECTS_REHYDRATED')
            approval_record=json.loads(approval.read_text())
            approval_record['local_raw_payload_cache_max_bytes']=1
            approval.write_text(json.dumps(approval_record))
            config['local_archive_cache']['max_bytes']=1
            config['local_archive_cache']['approval_sha256']=digest(approval)
            from remote_archive import enforce_cache, CacheHoldError
            with self.assertRaises(CacheHoldError):
                enforce_cache(root,config,s3=fake)


if __name__ == '__main__': unittest.main()
