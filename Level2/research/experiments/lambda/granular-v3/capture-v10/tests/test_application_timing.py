"""Direct completion/identity/conditional persistence fixtures; no real cloud."""
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] if Path(__file__).parent.name == 'tests' else Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'python'))
import application_timing as a
from actions import atomic_create


class FakeS3:
    def __init__(self):
        self.objects = {}; self.puts = []; self.gets = []
    def put_object(self, **args):
        self.puts.append(args)
        key = (args['Bucket'], args['Key'])
        if key in self.objects:
            raise RuntimeError('conditional conflict')
        self.objects[key] = bytes(args['Body'])
    def get_object(self, **args):
        self.gets.append(args)
        data = self.objects[(args['Bucket'], args['Key'])]
        return {'Body':io.BytesIO(data), 'ContentLength':len(data),
                'Metadata':{'sha256':hashlib.sha256(data).hexdigest()}, 'ETag':'"fixture"'}


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.base = self.root / 'evidence/attempts/one'; self.base.mkdir(parents=True)
        self.request = dict(campaign_id='r9', block='discovery', cell_id='Q6-sf1-m1769-n1',
            attempt_id='attempt-1', application_timing_contract=a.CONTRACT,
            expected_identities={'build':'b'*64, 'config':'c'*64, 'sql':'s'*64, 'data':'d'*64}, artifact_bucket='bucket',
            artifact_prefix='campaign/discovery/Q6-sf1-m1769-n1/attempt-1')
        self.observation = dict(campaign_id='r9', block='discovery', cell_id=self.request['cell_id'],
            attempt_id='attempt-1', request_id='request-1', process_uuid='process-1', query_success=True,
            stages_ns={'handler_ns':100, 'fetch_ns':40, 'query_collect_ns':30, 'other_sequential_ns':30},
            outer_stage_names=['fetch_ns', 'query_collect_ns', 'other_sequential_ns'],
            boundary={'handler':a.PREFIX_BOUNDARY}, identities=copy.deepcopy(self.request['expected_identities']))
        self.value = dict(contract=a.CONTRACT, boundary=a.CONTRACT, campaign_id='r9', block='discovery',
            cell_id=self.request['cell_id'], attempt_id='attempt-1', request_id='request-1',
            process_uuid='process-1', build_id='b'*64, config_id='c'*64, application_result_ok=True,
            identities=copy.deepcopy(self.request['expected_identities']), clock=a.CLOCK,
            clock_domain='process-1:request-1', application_start_offset_ns=10,
            application_prefix_offset_ns=110, application_end_offset_ns=160,
            application_stages_ns={'handler_ns':150, 'handler_prefix_ns':100, 'finalization_suffix_ns':50},
            availability={n:'MEASURED' for n in a.SPLIT_NAMES})
        self.s3 = FakeS3()
        self.config = {'campaign_id':'r9', 'blocks':{'discovery':{}, 'reserve':{}},
            'application_timing_contract':a.CONTRACT, 'aws':{'bucket':'bucket', 'artifact_prefix':'campaign'}}
    def raw(self, value=None):
        return json.dumps(value or self.value, sort_keys=True, separators=(',', ':')).encode()
    def response(self, status='ACKNOWLEDGED'):
        data = self.raw(); ref = dict(bucket='bucket', key=a.completion_key(self.request, 'request-1'),
            bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        return {'application_completion':copy.deepcopy(self.value), 'application_completion_json':data.decode(),
            'application_completion_identity':ref, 'application_completion_artifact':ref if status != 'FAILED' else None,
            'application_completion_publication':{'status':status}, 'application_completion_observer':{'publish_ns':10}}
    def mirror(self, root, base, s3, bucket, ref):
        data = s3.get_object(Bucket=bucket, Key=ref['key'])['Body'].read()
        if len(data) != ref['bytes'] or hashlib.sha256(data).hexdigest() != ref['sha256']:
            raise ValueError('MIRROR_FULL_BYTES_MISMATCH')
        path = atomic_create(base / 'objects' / ref['sha256'], data)
        return {'path':str(path.relative_to(root)), 'bytes':len(data), 'sha256':ref['sha256'], 'source':ref}
    def ingest(self, response):
        return a.ingest(self.root, self.config, self.request, response, self.observation, self.base, self.s3, self.mirror)
    def publish(self):
        response = self.response(); self.s3.objects[('bucket', response['application_completion_identity']['key'])] = self.raw(); return response

    def test_direct_split_valid(self):
        self.assertEqual(a.validate_completion(self.value, self.request, self.observation), self.value)
    def test_raw_prefix_never_relabelled(self):
        original = copy.deepcopy(self.observation['stages_ns']); self.ingest(self.publish())
        self.assertEqual(self.observation['stages_ns'], original)
        self.assertEqual(self.observation['model_stages_ns']['handler_ns'], 150)
        self.assertNotIn('handler_prefix_ns', self.observation['model_outer_stage_names'])
        names = self.observation['model_outer_stage_names']
        self.assertEqual(sum(self.observation['model_stages_ns'][n] for n in names), 150)
    def test_failed_publication_repaired_without_query(self):
        self.ingest(self.response('FAILED'))
        self.assertEqual(len(self.s3.puts), 1)
        self.assertEqual(self.s3.puts[0]['IfNoneMatch'], '*')
        self.assertIn('RECONCILED_EXACT_ORIGINAL', self.observation['application_completion_provenance']['reconciliation'])
    def test_lost_put_ack_existing_exact_bytes_reconciled(self):
        self.publish(); self.ingest(self.response('FAILED'))
        self.assertTrue(self.observation['application_timing_audit']['remote_archive_complete'])
    def test_existing_wrong_bytes_cannot_be_overwritten(self):
        response = self.response('FAILED'); key = ('bucket', response['application_completion_identity']['key'])
        self.s3.objects[key] = b'wrong'
        with self.assertRaisesRegex(ValueError, 'MIRROR_FULL_BYTES'): self.ingest(response)
        self.assertEqual(self.s3.objects[key], b'wrong')
    def test_remote_only_recovery_uses_same_request(self):
        self.publish(); self.ingest({})
        self.assertEqual(self.observation['application_completion_provenance']['reconciliation'], 'REQUEST_BOUND_REMOTE_RECOVERY')
        self.assertEqual(len(self.s3.puts), 0)
    def test_conflicting_inline_remote_rejected(self):
        response = self.publish(); value = copy.deepcopy(self.value); value['application_stages_ns']['handler_ns'] += 1
        self.s3.objects[('bucket', response['application_completion_identity']['key'])] = self.raw(value)
        with self.assertRaises(ValueError): self.ingest(response)
    def test_inline_string_conflict_rejected(self):
        response = self.response(); response['application_completion']['process_uuid'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'SERIALIZATION_CONFLICT'): self.ingest(response)
        self.assertEqual(self.s3.gets, [])
    def test_identity_conflicts_all_rejected(self):
        for name in ('campaign_id', 'block', 'cell_id', 'attempt_id', 'request_id', 'process_uuid', 'build_id', 'config_id'):
            with self.subTest(name=name):
                value = copy.deepcopy(self.value); value[name] = 'different'
                with self.assertRaises(ValueError): a.validate_completion(value, self.request, self.observation)
    def test_missing_request_contract_rejected(self):
        request = dict(self.request); request.pop('application_timing_contract')
        with self.assertRaisesRegex(ValueError, 'REQUEST_CONTRACT'): a.validate_completion(self.value, request)
    def test_wrong_boundary_rejected(self):
        value = dict(self.value, boundary='prefix')
        with self.assertRaisesRegex(ValueError, 'BOUNDARY'): a.validate_completion(value, self.request)
    def test_noninteger_bool_negative_timers_rejected(self):
        for invalid in (True, -1, 1.5, '150', None):
            value = copy.deepcopy(self.value); value['application_stages_ns']['handler_ns'] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError): a.validate_completion(value, self.request)
    def test_split_identity_exact_no_tolerance(self):
        value = copy.deepcopy(self.value); value['application_stages_ns']['handler_ns'] += 1
        with self.assertRaisesRegex(ValueError, 'CLOCK_INTERVAL'): a.validate_completion(value, self.request)
    def test_zero_suffix_is_measured_not_missing(self):
        value = copy.deepcopy(self.value); value['application_stages_ns'].update(handler_ns=100, finalization_suffix_ns=0)
        value['application_end_offset_ns'] = 110
        self.assertEqual(a.validate_completion(value, self.request)['application_stages_ns']['finalization_suffix_ns'], 0)
    def test_early_error_full_duration_with_null_split(self):
        value = copy.deepcopy(self.value); value['application_result_ok'] = False
        value['application_prefix_offset_ns'] = None
        for n in a.SPLIT_NAMES[1:]: value['application_stages_ns'][n] = None; value['availability'][n] = 'NOT_REACHED'
        a.validate_completion(value, self.request)
        self.assertIsNone(a.model_partition({}, value))
    def test_success_cannot_have_missing_split(self):
        value = copy.deepcopy(self.value)
        value['application_prefix_offset_ns'] = None
        for n in a.SPLIT_NAMES[1:]: value['application_stages_ns'][n] = None; value['availability'][n] = 'NOT_REACHED'
        with self.assertRaisesRegex(ValueError, 'INVALID_PARTIAL'): a.validate_completion(value, self.request)
    def test_failure_after_prefix_retains_full_and_split(self):
        value = dict(self.value, application_result_ok=False)
        a.validate_completion(value, self.request)
    def test_original_prefix_mismatch_rejected(self):
        self.observation['stages_ns']['handler_ns'] += 1
        with self.assertRaisesRegex(ValueError, 'PREFIX_DISAGREES'): a.validate_completion(self.value, self.request, self.observation)
    def test_overlapping_prefix_stage_map_rejected(self):
        self.observation['stages_ns']['fetch_ns'] += 1
        with self.assertRaisesRegex(ValueError, 'DO_NOT_TILE'): a.model_partition(self.observation, self.value)
    def test_full_split_cannot_be_added_as_prefix_stage(self):
        self.observation['outer_stage_names'].append('handler_prefix_ns')
        with self.assertRaisesRegex(ValueError, 'RESERVED_NAME'): a.model_partition(self.observation, self.value)
    def test_remote_scope_escape_rejected(self):
        response = self.response(); response['application_completion_identity']['key'] = 'other/request.json'
        with self.assertRaisesRegex(ValueError, 'REMOTE_SCOPE'): self.ingest(response)
    def test_remote_oversized_payload_rejected(self):
        self.s3.objects[('bucket', a.completion_key(self.request, 'request-1'))] = b'x' * (a.MAX_COMPLETION_BYTES + 1)
        with self.assertRaisesRegex(ValueError, 'SIZE_LIMIT'): self.ingest({})
    def test_legacy_prefix_protocol_is_not_silently_promoted(self):
        self.request.pop('application_timing_contract')
        self.config.pop('application_timing_contract')
        self.assertIsNone(self.ingest({}))
        self.assertNotIn('model_stages_ns', self.observation)
    def test_publication_failure_cause_preserved(self):
        response = self.response('FAILED'); response['application_completion_publication']['error'] = 'original observer failure'
        self.ingest(response)
        self.assertEqual(self.observation['application_completion_provenance']['observer_publication']['error'], 'original observer failure')

    def test_current_configuration_cannot_fall_back_to_missing_contract(self):
        self.request.pop('application_timing_contract')
        with self.assertRaisesRegex(ValueError, 'REQUEST_CONTRACT'): self.ingest({})
        self.assertEqual(self.s3.gets, [])
    def test_clock_kind_domain_and_offsets_are_required(self):
        for name, value in (('clock','UTC'), ('clock_domain','other'), ('application_start_offset_ns',False),
                            ('application_end_offset_ns',161), ('application_prefix_offset_ns',111)):
            bad = copy.deepcopy(self.value); bad[name] = value
            with self.subTest(name=name), self.assertRaises(ValueError): a.validate_completion(bad, self.request)
    def test_u64_timer_limit(self):
        bad = copy.deepcopy(self.value); bad['application_stages_ns']['handler_ns'] = 1 << 64
        with self.assertRaisesRegex(ValueError, 'INVALID_INTEGER'): a.validate_completion(bad, self.request)
    def test_sql_data_reference_identities_are_bound(self):
        bad = copy.deepcopy(self.value); bad['identities']['sql'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'ALL_IDENTITIES'): a.validate_completion(bad, self.request)
    def test_prefix_v3_cannot_be_claimed_v4(self):
        self.observation['boundary']['handler'] = 'application_handler_prefix_v3'
        with self.assertRaisesRegex(ValueError, 'PREFIX_BOUNDARY'): a.validate_completion(self.value, self.request, self.observation)
    def test_request_and_reference_cannot_escape_frozen_bucket(self):
        self.request['artifact_bucket'] = 'other'; response = self.response('FAILED')
        response['application_completion_identity']['bucket'] = 'other'
        with self.assertRaisesRegex(ValueError, 'FROZEN_STORAGE_SCOPE'): self.ingest(response)
        self.assertEqual(self.s3.puts, []); self.assertEqual(self.s3.gets, [])
    def test_request_and_reference_cannot_escape_frozen_prefix(self):
        self.request['artifact_prefix'] = 'unapproved/attempt'
        with self.assertRaisesRegex(ValueError, 'FROZEN_STORAGE_SCOPE'): self.ingest(self.response('FAILED'))
        self.assertEqual(self.s3.puts, [])
    def test_ack_cannot_weaken_or_conflict_with_saved_pins(self):
        ref = self.response()['application_completion_identity']
        pinned = dict(ref, version_id='old', etag='"old"')
        self.assertEqual(a.merge_reference(pinned, dict(ref, etag=None)), dict(pinned, version_state='VERSIONED'))
        with self.assertRaisesRegex(ValueError, 'PIN_CONFLICT'): a.merge_reference(pinned, dict(ref, version_id=None))
        with self.assertRaisesRegex(ValueError, 'PIN_CONFLICT'): a.merge_reference(pinned, dict(ref, version_id='new'))
        with self.assertRaisesRegex(ValueError, 'PIN_CONFLICT'): a.merge_reference(pinned, dict(ref, etag='"new"'))
    def test_pinned_missing_object_is_never_recreated(self):
        response = self.response('FAILED'); response['application_completion_identity']['version_id'] = 'old'
        with self.assertRaises(KeyError): self.ingest(response)
        self.assertEqual(self.s3.puts, [])
    def test_remote_recovery_retains_supplied_version_and_etag(self):
        response = self.publish(); ref = dict(response['application_completion_identity'], version_id='pinned', etag='"pinned"')
        with self.assertRaisesRegex(ValueError, 'PINNED_VERSION_CHANGED'):
            self.ingest({'application_completion_identity':ref})
        self.assertEqual(self.s3.gets[-1]['VersionId'], 'pinned')
        self.assertEqual(self.s3.gets[-1]['IfMatch'], '"pinned"')
    def test_nonfinite_original_json_rejected(self):
        response = self.response(); response['application_completion_json'] = '{"illegal":NaN}'
        with self.assertRaisesRegex(ValueError, 'NONFINITE_JSON'): self.ingest(response)
    def test_inline_size_checked_before_parse(self):
        response = self.response(); response['application_completion_json'] = 'x' * (a.MAX_COMPLETION_BYTES + 1)
        with self.assertRaisesRegex(ValueError, 'SIZE_LIMIT'): self.ingest(response)
    def test_observed_unversioned_identity_is_a_real_pin(self):
        ref = self.response()['application_completion_identity']
        known = a.merge_reference(None, dict(ref, version_id=None))
        self.assertEqual(known['version_state'], 'UNVERSIONED')
        with self.assertRaisesRegex(ValueError, 'PIN_CONFLICT'):
            a.merge_reference(known, dict(ref, version_id='new-version'))
    def test_observed_unversioned_missing_object_is_not_recreated(self):
        response = self.response('FAILED'); response['application_completion_identity']['version_id'] = None
        with self.assertRaises(KeyError): self.ingest(response)
        self.assertEqual(self.s3.puts, [])

if __name__ == '__main__': unittest.main()


class TerminalFailureCompletionTests(unittest.TestCase):
    setUp=CompletionTests.setUp
    raw=CompletionTests.raw
    response=CompletionTests.response
    mirror=CompletionTests.mirror
    ingest=CompletionTests.ingest
    publish=CompletionTests.publish
    def test_terminal_after_prefix_preserves_direct_completion_without_stage_map(self):
        response=self.publish()
        self.observation={'controller_terminal_failure':True,'request_id':'request-1',
            'stages_ns':{},'query_success':False}
        self.ingest({})
        audit=self.observation['application_timing_audit']
        self.assertTrue(audit['measurement_complete'])
        self.assertTrue(audit['remote_archive_complete'])
        self.assertFalse(audit['model_partition_complete'])
        self.assertEqual(self.observation['application_completion']['application_stages_ns']['handler_ns'],150)
        self.assertNotIn('model_stages_ns',self.observation)
        self.assertEqual(self.observation['stages_ns'],{})

    def test_terminal_flag_cannot_bypass_inconsistent_existing_prefix(self):
        self.publish();self.observation['controller_terminal_failure']=True
        self.observation['stages_ns']['handler_ns']+=1
        with self.assertRaisesRegex(ValueError,'PREFIX_DISAGREES'):
            self.ingest({})
