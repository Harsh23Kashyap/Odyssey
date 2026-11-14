"""No-cloud durability, crash recovery, and reserve-barrier regressions."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
sys.path.insert(1, str(Path(__file__).resolve().parents[2] / 'tests'))
from actions import append_jsonl, atomic_create, atomic_create_json, digest
from archive import compress_lossless
import artifact_body_read_candidate as cache
# Child-test selection only: simulate this module installed under its public name.
# This keeps exception identities consistent across unmodified controller helpers.
sys.modules['remote_archive'] = cache
from controller import ledger_path


class Missing(Exception):
    response = {'Error': {'Code': 'NoSuchKey'}}


class FakeS3:
    def __init__(self):
        self.objects = {}; self.calls = []; self.get_calls = []; self.get_version_override = False; self.lost_put_ack = False
    def add(self, bucket, key, data, version='v1'):
        self.objects[(bucket, key)] = {'data': data, 'version': version, 'etag': '"' + hashlib.md5(data).hexdigest() + '"'}
    def lookup(self, args):
        self.calls.append(dict(args))
        value = self.objects.get((args['Bucket'], args['Key']))
        if value is None: raise Missing()
        if args.get('VersionId') is not None and args['VersionId'] != value['version']:
            raise ValueError('FAKE_VERSION_MISMATCH')
        if args.get('IfMatch') is not None and args['IfMatch'] != value['etag']:
            raise ValueError('FAKE_ETAG_MISMATCH')
        return value
    def head_object(self, **args):
        value = self.lookup(args)
        return {'ContentLength': len(value['data']), 'VersionId': value['version'], 'ETag': value['etag']}
    def get_object(self, **args):
        self.get_calls.append((args['Bucket'], args['Key']))
        value = self.lookup(args)
        return {'ContentLength': len(value['data']), 'VersionId': 'unexpected' if self.get_version_override else value['version'],
                'ETag': value['etag'], 'Body': io.BytesIO(value['data'])}
    def put_object(self, **args):
        self.calls.append({k:v for k,v in args.items() if k != 'Body'})
        if (args['Bucket'],args['Key']) in self.objects:
            raise ValueError('FAKE_PRECONDITION_FAILED')
        self.assert_put_headers(args)
        self.add(args['Bucket'],args['Key'],args['Body'].read(),version='stored-v1')
        if self.lost_put_ack: raise RuntimeError('LOST_ACK')
        return {'VersionId':'stored-v1'}
    def assert_put_headers(self,args):
        if args.get('IfNoneMatch') != '*': raise AssertionError('UNCONDITIONAL_REMOTE_WRITE')


def config_fixture(root, maximum=1024**2):
    approval={'owner_approved':True,'campaign_id':'fixture','amendment_type':'COMPLETE_RAW_S3_BOUNDED_LOCAL_CACHE',
        'local_raw_payload_cache_max_bytes':maximum,'local_pre_dispatch_minimum_free_bytes':1,
        'historical_local_deletion_authorized':False,'remote_deletion_authorized':False,'event_sampling_authorized':False,
        'raw_evidence_retention':'COMPLETE_S3_BYTES_WITH_SHA256_SIZE_AND_VERSION_PROVENANCE'}
    approval_path=root/'evidence/approval.json';approval_path.parent.mkdir(parents=True,exist_ok=True)
    approval_path.write_text(json.dumps(approval))
    config={'campaign_id':'fixture','aws':{'bucket':'b','artifact_prefix':'campaigns/fixture'},
        'local_archive_cache':{'mode':'s3_durable_bounded','max_bytes':maximum,'min_free_bytes':1,
            'approval_path':'evidence/approval.json','approval_sha256':digest(approval_path),
            'raw_evidence_authority':'S3_FULL_SHA256_VERIFIED',
            'offline_contract':'RETAINED_ANALYSIS_CLOSURE_PLUS_EXPLICIT_RAW_REHYDRATION',
            'partial_trace_policy':'PIN_UNTIL_DIRECTLY_VERIFIED'}}
    return config


def attempt_fixture(root, s3, block='readiness', identifier='attempt-1', complete=True, compressed=True):
    request={'campaign_id':'fixture','block':block,'cell_id':'cell','attempt_id':identifier,
        'artifact_prefix':'campaigns/fixture/'+('sealed-reserve' if block=='reserve' else block)+'/cell/'+identifier}
    base=cache._attempt_base(root,request);base.mkdir(parents=True,exist_ok=True)
    payload=(b'trace event record\x00'*1024)+identifier.encode();sha=hashlib.sha256(payload).hexdigest();name='chunk-000000.gtrace'
    source={'bucket':'b','key':request['artifact_prefix']+'/trace/'+name,'version_id':'v1','sha256':sha,'bytes':len(payload)}
    s3.add('b',source['key'],payload)
    remote=cache.verify_remote_reference(s3,source)
    # The fixture represents settlement's already completed full GET. Keep
    # subsequent call assertions scoped to cache registration/rehydration.
    s3.calls.clear(); s3.get_calls.clear()
    source.update({key:remote[key] for key in ('version_id','etag','version_state')})
    original=base/'objects'/sha;atomic_create(original,payload)
    trace=base/'trace';trace.mkdir();os.link(original,trace/name)
    artifact={'path':str(original.relative_to(root)),'bytes':len(payload),'sha256':sha,'source':source,
        'remote_verification':remote}
    if compressed:
        gzip,metadata=compress_lossless(original,sha,len(payload));(trace/name).unlink();os.link(gzip,trace/(name+'.gz'))
        atomic_create_json(trace/(name+'.gz.gzip-meta.json'),metadata)
        artifact.update(path=str(gzip.relative_to(root)),compression=metadata,decoded_sha256=sha,decoded_bytes=len(payload))
    index={'artifacts':[artifact]};atomic_create_json(base/'artifact-index.json',index)
    atomic_create_json(base/'request.json',request)
    atomic_create_json(base/'trace-audit.json',{'complete':complete,'errors':[] if complete else ['MISSING_SUFFIX']})
    atomic_create(base/'keep-resources.jsonl',b'compact sampler stays local\n')
    outcome={'record_type':'OUTCOME','block':block,'cell_id':'cell','attempt_id':identifier,
        'artifact_index_path':str((base/'artifact-index.json').relative_to(root)),
        'observation':{'query_success':True,'trace_index':{'complete':complete,'chunks':[{'filename':name,'sha256':sha,'bytes':len(payload)}]}}}
    append_jsonl(ledger_path(root,block),outcome)
    return request,base,outcome


class RemoteArchiveTests(unittest.TestCase):
    def test_r10_cache_requires_validated_phase_continuation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            config = config_fixture(root)
            config['campaign_id'] = 'lambda-granular-v3-capture-r10'
            with patch('budget_policy.validate_phase_continuation_r10') as validate:
                self.assertEqual(cache.policy(root, config)['max_bytes'], 1024**2)
                validate.assert_called_once_with(root, config)
            for error in (ValueError('tampered consent'), KeyError('missing consent'), OSError('missing file')):
                with patch('budget_policy.validate_phase_continuation_r10', side_effect=error):
                    with self.assertRaisesRegex(cache.CacheHoldError, 'CACHE_PHASE_CONSENT_DERIVATION_INVALID'):
                        cache.policy(root, config)
            config['local_archive_cache']['max_bytes'] *= 2
            with patch('budget_policy.validate_phase_continuation_r10'):
                with self.assertRaisesRegex(cache.CacheHoldError, 'APPROVAL_POLICY'):
                    cache.policy(root, config)

    def test_local_payload_hash_is_reused_only_for_unchanged_file_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'payload';path.write_bytes(b'raw')
            row={'bytes':3,'sha256':hashlib.sha256(b'raw').hexdigest()}
            cache._VERIFIED_LOCAL_DIGESTS.clear()
            with patch.object(cache,'digest',wraps=cache.digest) as hashed:
                cache._assert_bytes(path,row)
                cache._assert_bytes(path,row)
                self.assertEqual(hashed.call_count,1)
                path.write_bytes(b'bad')
                with self.assertRaisesRegex(ValueError,'CACHE_LOCAL_BYTES_CHANGED'):
                    cache._assert_bytes(path,row)
                self.assertEqual(hashed.call_count,2)

    def test_complete_raw_verification_version_null_and_unversioned(self):
        for version, expected in [('v7','VERSIONED'),('null','NULL_VERSION'),(None,'UNVERSIONED')]:
            fake=FakeS3();fake.add('b','k',b'raw',version)
            result=cache.verify_remote_reference(fake,{'bucket':'b','key':'k','sha256':hashlib.sha256(b'raw').hexdigest(),'bytes':3,'version_id':version})
            self.assertEqual(result['version_state'],expected)
            self.assertEqual(result['verification'],'DOWNLOADED_FULL_OBJECT_SHA256')
            if version is not None:self.assertTrue(any(x.get('VersionId')==version for x in fake.calls))

    def test_full_get_detects_hash_version_and_pinned_etag_mismatches(self):
        fake=FakeS3();fake.add('b','k',b'raw')
        reference={'bucket':'b','key':'k','sha256':hashlib.sha256(b'raw').hexdigest(),'bytes':3}
        with self.assertRaisesRegex(ValueError,'FULL_BYTES'):cache.verify_remote_reference(fake,dict(reference,sha256='a'*64))
        with self.assertRaisesRegex(ValueError,'PINNED_ETAG'):cache.verify_remote_reference(fake,dict(reference,etag='different'))
        fake.get_version_override=True
        with self.assertRaisesRegex(ValueError,'GET_VERSION'):cache.verify_remote_reference(fake,reference)

    def test_observed_unversioned_identity_does_not_silently_become_new_version(self):
        fake=FakeS3();fake.add('b','k',b'raw',None)
        first=cache.verify_remote_reference(fake,{'bucket':'b','key':'k','sha256':hashlib.sha256(b'raw').hexdigest(),'bytes':3})
        fake.add('b','k',b'raw','new-version')
        with self.assertRaisesRegex(ValueError,'HEAD_VERSION'):cache.verify_remote_reference(fake,first)

    def test_policy_absent_unknown_and_owner_scope_are_distinct(self):
        self.assertFalse(cache.enabled({}))
        for config in ({'local_archive_cache':{}},{'local_archive_cache':{'mode':'anything'}},{'local_archive_cache':False}):
            with self.assertRaises(cache.CacheHoldError):cache.enabled(config)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config=config_fixture(root);self.assertEqual(cache.policy(root,config)['max_bytes'],1024**2)
            config['local_archive_cache']['max_bytes']*=2
            with self.assertRaisesRegex(cache.CacheHoldError,'APPROVAL_POLICY'):cache.policy(root,config)

    def test_register_requires_current_campaign_and_durable_original_outcome(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);request,base,outcome=attempt_fixture(root,fake)
            with self.assertRaisesRegex(ValueError,'CAMPAIGN'):cache.register_attempt(root,config,fake,base,dict(request,campaign_id='old'),outcome)
            ledger_path(root,'readiness').unlink()
            with self.assertRaises(FileNotFoundError):cache.register_attempt(root,config,fake,base,request,outcome)
            self.assertTrue((base/'artifact-index.json').exists())

    def test_durable_gzip_alias_evict_and_exact_rehydrate_preserves_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);request,base,outcome=attempt_fixture(root,fake)
            result=cache.register_attempt(root,config,fake,base,request,outcome)
            refs=cache.external_references(root);self.assertEqual(len(refs),2)
            before={r['path']:(root/r['path']).read_bytes() for r in refs}
            pointer,record=cache._manifests(root)[0]
            total,_=cache._local_usage(root,[(pointer,record)])
            self.assertEqual(total,refs[0]['bytes']) # hardlinked aliases count once
            cache._evict(root,pointer,record)
            self.assertTrue(all(not (root/r['path']).exists() for r in refs))
            self.assertTrue((base/'trace-audit.json').exists());self.assertTrue((base/'keep-resources.jsonl').exists())
            self.assertTrue(list((base/'trace').glob('*.gzip-meta.json')))
            restored=cache.rehydrate(root,config,fake,attempt_id=request['attempt_id'])
            self.assertEqual(restored['status'],'REHYDRATED_VERIFIED')
            for path,data in before.items():self.assertEqual((root/path).read_bytes(),data)
            stats=[(root/r['path']).stat().st_ino for r in refs];self.assertEqual(stats[0],stats[1])
            self.assertEqual(cache.register_attempt(root,config,fake,base,request,outcome)['manifest'],result['manifest'])
            self.assertEqual(len(cache.raw_remote_objects(root)),1)

    def test_registration_reuses_settlement_verification_and_rebuilds_gzip_from_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
            source_key=json.loads((b/'artifact-index.json').read_text())['artifacts'][0]['source']['key']
            fake.get_calls.clear()
            cache.register_attempt(root,config,fake,b,r,o)
            self.assertNotIn(('b',source_key),fake.get_calls)
            self.assertEqual(len(cache.external_references(root)),2)
            pointer,record=cache._manifests(root)[0]
            gzip_row=next(row for row in record['local_files'] if row['encoding']=='gzip')
            self.assertEqual(gzip_row['rebuild_method'],'GZIP_FROM_ORIGINAL_V1')
            cache._evict(root,pointer,record)
            before=len(fake.get_calls)
            restored=cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])
            self.assertEqual(restored['status'],'REHYDRATED_VERIFIED')
            self.assertEqual(fake.get_calls[before:], [('b',source_key)])
            cache.verify_compressed(root/gzip_row['path'],gzip_row['compression'])

    def test_registration_reuses_receipt_but_rehydration_detects_later_remote_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
            source=json.loads((b/'artifact-index.json').read_text())['artifacts'][0]['source']
            fake.add(source['bucket'],source['key'],b'X'*source['bytes'],version=source['version_id'])
            fake.get_calls.clear()
            cache.register_attempt(root,config,fake,b,r,o)
            self.assertNotIn((source['bucket'],source['key']),fake.get_calls)
            pointer,record=cache._manifests(root)[0];cache._evict(root,pointer,record)
            with self.assertRaisesRegex(ValueError,'PINNED_ETAG_MISMATCH|FULL_BYTES_MISMATCH'):
                cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])

    def test_incomplete_traces_are_pinned_and_cap_holds_without_remote_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root,maximum=1);r,b,o=attempt_fixture(root,fake,complete=False)
            cache.register_attempt(root,config,fake,b,r,o)
            self.assertEqual(fake.calls,[]);self.assertEqual(cache.external_references(root),[])
            with self.assertRaises(cache.CacheHoldError):cache.enforce_cache(root,config)
            self.assertTrue((root/json.loads((b/'artifact-index.json').read_text())['artifacts'][0]['path']).exists())

    def test_eviction_cap_no_remote_delete_and_no_historical_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root,maximum=1);r,b,o=attempt_fixture(root,fake)
            cache.register_attempt(root,config,fake,b,r,o);remote_before=copy.deepcopy(fake.objects)
            historical=root/'historical-copy';atomic_create(historical,b'keep me')
            result=cache.enforce_cache(root,config);self.assertEqual(result['managed_local_bytes'],0)
            self.assertEqual(fake.objects,remote_before);self.assertEqual(historical.read_bytes(),b'keep me')

    def test_interrupted_unlink_recovers_exact_intent_before_next_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root,maximum=1);r,b,o=attempt_fixture(root,fake)
            cache.register_attempt(root,config,fake,b,r,o);pointer,record=cache._manifests(root)[0]
            real_unlink=Path.unlink;calls=[]
            def interrupt(path,*args,**kwargs):
                if str(path.relative_to(root)) in {row['path'] for row in record['local_files']}:
                    calls.append(path)
                    if len(calls)==2:raise OSError('simulated crash after first unlink')
                return real_unlink(path,*args,**kwargs)
            with patch.object(Path,'unlink',interrupt):
                with self.assertRaisesRegex(OSError,'simulated crash'):cache._evict(root,pointer,record)
            self.assertEqual(len(cache.external_references(root)),2)
            cache.enforce_cache(root,config)
            self.assertTrue(all(not (root/row['path']).exists() for row in record['local_files']))

    def test_unrecorded_disappearance_and_bound_outcome_mutation_fail_closed(self):
        for kind in ('missing','outcome'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
                cache.register_attempt(root,config,fake,b,r,o)
                if kind=='missing':(root/cache.external_references(root)[0]['path']).unlink()
                else:
                    path=ledger_path(root,'readiness');path.write_bytes(path.read_bytes().replace(b'OUTCOME',b'OUTCOMX'))
                with self.assertRaisesRegex(ValueError,'UNRECORDED|OUTCOME_BYTES'):cache.external_references(root)

    def test_changed_local_bytes_and_symlink_never_evicted(self):
        for kind in ('bytes','symlink'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root,maximum=1);r,b,o=attempt_fixture(root,fake)
                cache.register_attempt(root,config,fake,b,r,o);ref=cache.external_references(root)[0];path=root/ref['path']
                if kind=='bytes':path.write_bytes(b'changed')
                else:path.unlink();path.symlink_to(b/'request.json')
                with self.assertRaisesRegex(ValueError,'CHANGED|SYMLINK'):cache.enforce_cache(root,config)
                self.assertTrue((b/'request.json').exists())

    def test_reserve_remote_copies_sealed_and_rehydration_denies_outcome_access(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake,block='reserve')
            cache.register_attempt(root,config,fake,b,r,o)
            refs=cache.external_references(root);self.assertTrue(all('/sealed-reserve/' in row['remote']['key'] for row in refs))
            self.assertTrue(all('sealed-reserve' in row['manifest']['path'] for row in refs))
            pointer,record=cache._manifests(root)[0];cache._evict(root,pointer,record)
            with self.assertRaisesRegex(PermissionError,'RESERVE_IS_SEALED'):cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])
            result=cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'],integrity_only=True)
            self.assertTrue(result['integrity_only']);self.assertTrue(all('sealed-reserve' in str(p) for p in result['artifact_paths']))
            self.assertFalse((root/'evidence/access-audit/reserve-consumed.json').exists())

    def test_rehydrate_rejects_unregistered_paths_and_over_cap_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root,maximum=1);r,b,o=attempt_fixture(root,fake)
            cache.register_attempt(root,config,fake,b,r,o);cache.enforce_cache(root,config)
            with self.assertRaisesRegex(ValueError,'PATH_NOT_REGISTERED'):cache.rehydrate(root,config,fake,paths=['../history'])
            with self.assertRaisesRegex(cache.CacheHoldError,'SELECTION_EXCEEDS_CAP'):cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])

    def test_rehydrate_prefills_existing_later_alias_without_second_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
            cache.register_attempt(root,config,fake,b,r,o);pointer,record=cache._manifests(root)[0]
            # Crash after durable intent and the first alias unlink; second still exists.
            intent=cache.contained(root,pointer['path']).parent/'transactions'/'interrupted'/'intent.json'
            atomic_create_json(intent,{'operation':'EVICT_VERIFIED_TRACE_COPIES','manifest_sha256':pointer['sha256'],
                'files':record['local_files'],'raw_originals_deleted':False})
            first,second=[root/row['path'] for row in record['local_files']]
            first.unlink();before=len(fake.calls)
            cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])
            self.assertEqual(len(fake.calls),before)
            self.assertEqual(first.stat().st_ino,second.stat().st_ino)

    def test_capacity_skip_is_invalidated_by_explicit_rehydration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
            cache.register_attempt(root,config,fake,b,r,o);pointer,record=cache._manifests(root)[0]
            cache._evict(root,pointer,record);cache.enforce_cache(root,config)
            self.assertEqual(cache._manifests(root,active_only=True),[])
            cache.rehydrate(root,config,fake,attempt_id=r['attempt_id'])
            self.assertEqual(len(cache._manifests(root,active_only=True)),1)
            # Full closure validation never uses capacity-only skip proofs.
            self.assertEqual(len(cache.external_references(root)),2)

    def test_first_registration_never_omits_missing_complete_trace_representation(self):
        for missing in ('object', 'alias', 'both', 'mapping'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
                index=b/'artifact-index.json';data=json.loads(index.read_text())
                original=root/data['artifacts'][0]['path'];alias=next((b/'trace').glob('*.gtrace.gz'))
                ledger_before=ledger_path(root,'readiness').read_bytes()
                if missing in ('object','both'):original.unlink()
                if missing in ('alias','both'):alias.unlink()
                if missing=='mapping':
                    data['artifacts']=[];index.write_text(json.dumps(data))
                with self.subTest(missing=missing):
                    with self.assertRaisesRegex(ValueError,'CACHE_COMPLETE_TRACE_'):
                        cache.register_attempt(root,config,fake,b,r,o)
                    self.assertEqual(ledger_path(root,'readiness').read_bytes(),ledger_before)
                    self.assertFalse((root/'evidence/remote-cache/registry.jsonl').exists())
                    self.assertFalse(cache._manifest_path(root,r).exists())
                    self.assertEqual(fake.calls,[])

    def test_current_attempt_prefix_and_base_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();fake=FakeS3();config=config_fixture(root);r,b,o=attempt_fixture(root,fake)
            with self.assertRaisesRegex(ValueError,'SCOPE'):cache.register_attempt(root,config,fake,root.parent,r,o)
            index=b/'artifact-index.json';data=json.loads(index.read_text());data['artifacts'][0]['source']['key']='campaigns/old/trace/anything'
            index.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'OUTSIDE_CURRENT'):cache.register_attempt(root,config,fake,b,r,o)

    def test_controller_storage_failure_stays_settled_and_source_gate_does_not_advance(self):
        import controller
        from test_recorder_fail_stop import RecorderFailStopTests
        helper=RecorderFailStopTests()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,_,guards=helper.fixture(root)
            original=helper.outcome(failed=False)
            def execute(root,config,block,cell,state,*args):
                helper.append_settled(root,block,original,state)
                raise cache.CacheHoldError('archive failed after OUTCOME')
            result,calls=helper.run_mocked(root,config,'readiness',guards,execute)
            self.assertEqual(calls,1);self.assertEqual(result['state'],'PAUSED_LOCAL_ARCHIVE_CACHE')
            rows=controller.read_records(ledger_path(root,'readiness'));self.assertEqual(rows[-1],original)
            state=controller.CellState(config['blocks']['readiness'],rows);self.assertFalse(state.pending)
            self.assertEqual(result['new_attempts'],1)

    def test_controller_complete_block_runs_backlog_recovery_before_gate(self):
        import controller
        from test_recorder_fail_stop import RecorderFailStopTests
        helper=RecorderFailStopTests()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();config,_,guards=helper.fixture(root,cap=1)
            original=helper.outcome(failed=False);original['artifact_index_path']='evidence/attempts/readiness/cell/original/artifact-index.json'
            base=root/Path(original['artifact_index_path']).parent;atomic_create_json(base/'request.json',{'attempt_id':'original'})
            helper.append_settled(root,'readiness',original)
            with patch('controller.verify_sources'),patch('controller.session_clients',return_value=(None,Mock(),None,None)),\
                 patch('remote_archive.enabled',return_value=True),patch('controller.maintain_settled_cache',side_effect=cache.CacheHoldError('backlog')),\
                 patch('controller.execute_attempt') as execute:
                result=controller.run_block(root,config,'readiness')
            self.assertEqual(result['state'],'PAUSED_LOCAL_ARCHIVE_CACHE');execute.assert_not_called()


if __name__=='__main__':unittest.main()
