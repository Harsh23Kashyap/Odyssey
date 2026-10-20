"""Local-only integration fixtures for explicit remote closure and cold restoration."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from actions import append_jsonl, atomic_create_json, digest, json_bytes
from archive import compress_lossless, create_manifest, verify_manifest
from archive_upload import upload, audit_remote, rehydrate_archive
from remote_archive import register_attempt, enforce_cache, external_references, raw_remote_objects
from controller import ledger_path


class Missing(Exception):
    response = {'Error': {'Code': '404'}}


class FakeS3:
    def __init__(self):
        self.objects = {}; self.gets = []; self.puts = []
        self.corrupt_key = None; self.wrong_get_version = None; self.lose_put_ack = False
    def add(self, bucket, key, data, version='v1', metadata=None):
        self.objects[(bucket,key)] = {'data': data, 'VersionId': version,
            'Metadata': metadata or {'sha256': hashlib.sha256(data).hexdigest()},
            'ETag': '"'+hashlib.md5(data).hexdigest()+'"'}
    def head_object(self, **kw):
        row = self.objects.get((kw['Bucket'],kw['Key']))
        if row is None: raise Missing()
        if 'VersionId' in kw and kw['VersionId'] != row['VersionId']: raise Missing()
        return {k:v for k,v in row.items() if k!='data'} | {'ContentLength':len(row['data'])}
    def get_object(self, **kw):
        head=self.head_object(**kw);row=self.objects[(kw['Bucket'],kw['Key'])]
        if kw.get('IfMatch') not in (None,head['ETag']): raise ValueError('IF_MATCH_FAILED')
        self.gets.append((kw['Bucket'],kw['Key'],kw.get('VersionId')))
        data=row['data']
        if kw['Key']==self.corrupt_key: data=bytes([data[0]^1])+data[1:]
        if self.wrong_get_version is not None: head['VersionId']=self.wrong_get_version
        return dict(head,Body=io.BytesIO(data))
    def put_object(self, **kw):
        assert kw['IfNoneMatch']=='*'
        if (kw['Bucket'],kw['Key']) in self.objects: raise ValueError('PRECONDITION_FAILED')
        self.puts.append(kw['Key']);self.add(kw['Bucket'],kw['Key'],kw['Body'].read(),metadata=kw['Metadata'])
        if self.lose_put_ack: raise OSError('lost acknowledgement')
        return {'VersionId':'v1'}


def fixture(root, sealed=False):
    config={'campaign_id':'test','aws':{'bucket':'bucket','artifact_prefix':'campaign/test'}}
    approval=root/'evidence/receipts/approvals/cache-approval.json'
    atomic_create_json(approval,{'owner_approved':True,'campaign_id':'test',
        'amendment_type':'COMPLETE_RAW_S3_BOUNDED_LOCAL_CACHE','local_raw_payload_cache_max_bytes':1024**2,
        'local_pre_dispatch_minimum_free_bytes':1,'historical_local_deletion_authorized':False,
        'remote_deletion_authorized':False,'event_sampling_authorized':False,
        'raw_evidence_retention':'COMPLETE_S3_BYTES_WITH_SHA256_SIZE_AND_VERSION_PROVENANCE'})
    config['local_archive_cache']={'mode':'s3_durable_bounded','max_bytes':1024**2,'min_free_bytes':1,
        'approval_path':str(approval.relative_to(root)),'approval_sha256':digest(approval),
        'raw_evidence_authority':'S3_FULL_SHA256_VERIFIED',
        'offline_contract':'RETAINED_ANALYSIS_CLOSURE_PLUS_EXPLICIT_RAW_REHYDRATION',
        'partial_trace_policy':'PIN_UNTIL_DIRECTLY_VERIFIED'}
    atomic_create_json(root/'config/campaign.json',config)
    block='reserve' if sealed else 'discovery'
    area='evidence/sealed-reserve/attempts' if sealed else 'evidence/attempts'
    base=root/area/block/'cell'/'attempt'
    request={'campaign_id':'test','block':block,'cell_id':'cell','attempt_id':'attempt','artifact_prefix':'campaign/test/'+('sealed-reserve/' if sealed else '')+'attempt'}
    atomic_create_json(base/'request.json',request)
    data=b'opaque-binary-trace-payload'*50;sha=hashlib.sha256(data).hexdigest()
    raw=base/'objects'/sha;raw.parent.mkdir(parents=True);raw.write_bytes(data)
    compressed,metadata=compress_lossless(raw,sha,len(data))
    alias=base/'trace/chunk0000.gtrace.gz';alias.parent.mkdir();os.link(compressed,alias)
    atomic_create_json(alias.with_name(alias.name+'.gzip-meta.json'),metadata)
    remote={'bucket':'bucket','key':request['artifact_prefix']+'/trace/chunk0000.gtrace','version_id':'v1',
        'etag':'"'+hashlib.md5(data).hexdigest()+'"','version_state':'VERSIONED','sha256':sha,'bytes':len(data)}
    verification={**remote,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'}
    atomic_create_json(base/'artifact-index.json',{'artifacts':[{'path':str(compressed.relative_to(root)),
        'sha256':sha,'bytes':len(data),'compression':metadata,'source':remote,'remote_verification':verification}]})
    atomic_create_json(base/'trace-audit.json',{'complete':True})
    outcome={'record_type':'OUTCOME','attempt_id':'attempt','cell_id':'cell','block':block,
        'observation':{'trace_index':{'complete':True,'chunks':[{'filename':'chunk0000.gtrace','sha256':sha,'bytes':len(data)}]}}}
    append_jsonl(ledger_path(root,block),outcome)
    s3=FakeS3();s3.add('bucket',remote['key'],data)
    register_attempt(root,config,s3,base,request,outcome)
    # Exercise an actual durable eviction transaction; cache-pressure policy is tested separately.
    from remote_archive import _manifests, _evict
    pointer, record = _manifests(root)[0]
    _evict(root,pointer,record)
    assert not compressed.exists() and not alias.exists()
    includes=[root/'config',root/'evidence/receipts',root/'evidence/remote-cache']
    includes += [p for p in (root/'evidence/attempts',root/'evidence/raw',root/'evidence/sealed-reserve') if p.exists()]
    manifest=root/'evidence/closure/index.json'
    create_manifest(root,includes,manifest,integrity_only=True,
        remote_references=external_references(root),remote_objects=raw_remote_objects(root))
    return config,s3,manifest,compressed,alias


class RemoteClosureTests(unittest.TestCase):
    def test_explicit_reference_scope_does_not_claim_local_raw_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            before=len(s3.gets)
            with self.assertRaisesRegex(ValueError,'REHYDRATION|rehydration'):
                verify_manifest(root,manifest,integrity_only=True)
            result=verify_manifest(root,manifest,integrity_only=True,allow_remote=True)
            self.assertFalse(result['full_local_copy']);self.assertEqual(result['external_only_files'],2)
            self.assertFalse(result['remote_availability_audited']);self.assertEqual(len(s3.gets),before)
            self.assertEqual(len(json.loads(manifest.read_text())['remote_objects']),1)

    def test_retained_corruption_never_hidden_by_remote_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            compressed.write_bytes(b'corruption')
            with self.assertRaisesRegex(ValueError,'ARCHIVE_CONTENT_MISMATCH'):
                verify_manifest(root,manifest,integrity_only=True,allow_remote=True)

    def test_unregistered_missing_file_and_reference_tampering_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            content=json.loads(manifest.read_text());ref=next(v for v in content['files'] if v.get('remote_reference'))
            ref['remote_reference']['remote']['version_id']='wrong'
            content['aggregate_sha256']=hashlib.sha256(json_bytes(content['files'])).hexdigest()
            changed=root/'tampered.json';atomic_create_json(changed,content)
            with self.assertRaisesRegex(ValueError,'NOT_BOUND'):
                verify_manifest(root,changed,integrity_only=True,allow_remote=True)
            configpath=root/'config/campaign.json';configpath.unlink()
            with self.assertRaisesRegex(ValueError,'ARCHIVE_CONTENT_MISMATCH'):
                verify_manifest(root,manifest,integrity_only=True,allow_remote=True)

    def test_full_remote_upload_audits_original_raw_and_exact_gzip_and_lost_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            s3.gets=[];s3.lose_put_ack=True
            result=upload(root,config,s3)
            self.assertTrue(result['complete_remote_raw_audit'])
            raw=json.loads(manifest.read_text())['remote_objects'][0]
            self.assertIn((raw['bucket'],raw['key'],raw['version_id']),s3.gets)
            self.assertFalse(any('/local-cache/objects/' in item[1] for item in s3.gets))
            self.assertFalse(compressed.exists())
            full=json.loads(result['artifact_paths'][0].read_text())
            self.assertTrue(all(v['verification']=='DOWNLOADED_FULL_OBJECT_SHA256' for v in full['objects']))
            # A metadata-only positive HEAD cannot hide corrupt GET bytes on a later audit.
            s3.corrupt_key=raw['key']
            with self.assertRaisesRegex(ValueError,'REMOTE_FULL_BYTES_MISMATCH'):
                audit_remote(root,config,manifest,root/'failed-audit',s3)
            self.assertFalse((root/'failed-audit/index.json').exists())

    def test_explicit_cold_restore_and_strict_local_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            result=rehydrate_archive(root,config,manifest,root/'restore-action',s3=s3)
            self.assertEqual(result['restored_file_count'],2)
            self.assertTrue(compressed.is_file() and alias.is_file())
            integrity=verify_manifest(root,manifest,integrity_only=True)
            self.assertTrue(integrity['full_local_copy'])
            self.assertEqual(integrity['external_only_files'],0)
            with self.assertRaisesRegex(ValueError,'DECLARED_EXTERNAL_PAYLOAD'):
                rehydrate_archive(root,config,manifest,root/'bad-path',paths=['config/campaign.json'],s3=s3)

    def test_wrong_remote_version_does_not_publish_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            s3.wrong_get_version='wrong'
            with self.assertRaisesRegex(ValueError,'REMOTE_GET_VERSION_MISMATCH'):
                rehydrate_archive(root,config,manifest,root/'restore-action',s3=s3)
            self.assertFalse(compressed.exists());self.assertFalse(alias.exists())

    def test_reserve_restore_remains_in_sealed_paths_without_consumption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root,sealed=True)
            result=rehydrate_archive(root,config,manifest,root/'restore-action',s3=s3)
            self.assertIn('sealed-reserve',compressed.parts)
            self.assertFalse((root/'evidence/access-audit/reserve-consumed.json').exists())
            public=json.loads((root/'restore-action/rehydration.json').read_text())
            self.assertNotIn('rows',public);self.assertNotIn('duration',public)
            self.assertTrue(any('sealed-reserve' in p.parts for p in result['artifact_paths']))
            remote=upload(root,config,s3)
            sealed=json.loads(manifest.read_text())
            for item in sealed['files']:
                if 'sealed-reserve' in Path(item['path']).parts and not item.get('remote_reference'):
                    self.assertIn('campaign/test/sealed-reserve/archive/objects/'+item['sha256'],s3.puts)
                    self.assertNotIn('campaign/test/archive/objects/'+item['sha256'],s3.puts)

    def test_direct_upload_revalidates_owner_policy_before_any_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            calls=len(s3.gets)
            config['local_archive_cache']['max_bytes']*=2
            from remote_archive import CacheHoldError
            with self.assertRaisesRegex(CacheHoldError,'CACHE_APPROVAL_POLICY_MISMATCH'):
                upload(root,config,s3)
            self.assertEqual(len(s3.gets),calls)
            self.assertEqual(s3.puts,[])

    def test_reference_catalog_enumerated_once_per_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,s3,manifest,compressed,alias=fixture(root)
            import remote_archive
            with patch('remote_archive.external_references',wraps=remote_archive.external_references) as reader:
                verify_manifest(root,manifest,integrity_only=True,allow_remote=True)
                self.assertEqual(reader.call_count,1)


if __name__=='__main__':unittest.main()
