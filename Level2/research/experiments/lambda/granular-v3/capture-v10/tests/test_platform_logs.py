from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from platform_logs import join_reports, parse_event
from actions import append_jsonl, atomic_create_json, run_action
from campaign import mark_gate, require_gate
from controller import block_ledger_binding, ledger_path


def fixture(root,block='readiness',cells=2,cap=2,platform_mode=None):
    config={'campaign_id':'test','aws':{'bucket':'b','function_prefix':'f'},
            'blocks':{block:{'cells':cells,'cap':cap,'conditioning':0,'retained':1}}}
    if platform_mode is not None:
        config['platform_capture']={'mode':platform_mode}
    atomic_create_json(root/'config/campaign.json',config)
    atomic_create_json(root/'evidence/orders'/(block+'.json'),[{'cell_id':'c'+str(i)} for i in range(cells)])
    return config


def completed(root,block,cell,attempt):
    path=ledger_path(root,block)
    append_jsonl(path,{'record_type':'DISPATCH','cell_id':cell,'attempt_id':attempt})
    append_jsonl(path,{'record_type':'OUTCOME','cell_id':cell,'attempt_id':attempt,'cohort':'readiness',
        'qualification':{'benchmark_eligible':True},'observation':{'process_uuid':'p','lifecycle':'cold'}})


class PlatformTests(unittest.TestCase):
    def event(self, identity='e', request='r'):
        return {'eventId': identity, 'message': f'REPORT RequestId: {request}\tDuration: 3.1 ms\tBilled Duration: 4 ms\tMemory Size: 1769 MB\tMax Memory Used: 100 MB\tInit Duration: 20 ms\tStatus: error\tError Type: Runtime.ExitError', 'timestamp': 1, 'ingestionTime': 2, 'logStreamName': 'stream'}

    def test_platform_boundaries_remain_named(self):
        event = parse_event(self.event())
        self.assertEqual(event['platform']['duration_ms'], 3.1)
        self.assertEqual(event['platform']['init_duration_ms'], 20)
        self.assertEqual(event['platform']['error_type'], 'Runtime.ExitError')

    def test_exact_request_join(self):
        attempts = [{'attempt_id': 'a', 'observation': {'request_id': 'r'}}, {'attempt_id': 'b', 'observation': {'request_id': 'other'}}]
        result = join_reports(attempts, [self.event()])
        self.assertEqual([r['status'] for r in result['joins']], ['JOINED', 'MISSING_REPORT'])
        self.assertIsNone(result['joins'][1]['platform'])

    def test_duplicate_event_dedup_not_double_report(self):
        result = join_reports([{'attempt_id': 'a', 'request_id': 'r'}], [self.event(), self.event()])
        self.assertEqual(result['joins'][0]['status'], 'JOINED')
        self.assertEqual(result['duplicate_event_ids'], ['e'])

    def test_distinct_report_events_are_ambiguous(self):
        result = join_reports([{'attempt_id': 'a', 'request_id': 'r'}], [self.event('e1'), self.event('e2')])
        self.assertEqual(result['joins'][0]['status'], 'AMBIGUOUS_REPORT')

    def test_structured_platform_types_preserved(self):
        event = parse_event({'message': '{"type":"platform.runtimeDone","record":{"requestId":"r","metrics":{"durationMs":2}}}'})
        self.assertEqual(event['kind'], 'platform.runtimeDone')
        self.assertEqual(event['request_id'], 'r')

    def test_init_without_request_not_guessed(self):
        event = parse_event({'message': 'INIT_REPORT Init Duration: 10 ms Phase: invoke Status: error'})
        self.assertEqual(event['kind'], 'INIT_REPORT_UNJOINED')
        self.assertIsNone(event['request_id'])

    def test_definite_rejection_is_explicitly_not_applicable(self):
        result = join_reports([{'record_type': 'RESOLUTION', 'attempt_id': 'a', 'outcome': 'DEFINITE_REJECTION_NO_EXECUTION'}], [])
        self.assertEqual(result['joins'][0]['status'], 'NOT_APPLICABLE_DEFINITE_REJECTION')
        self.assertIsNone(result['joins'][0]['platform'])

    def test_smoke_does_not_make_full_grid_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root);completed(root,'readiness','c0','a')
            self.assertFalse(block_ledger_binding(root,config,'readiness')['terminal_full_block'])
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','cell_id':'c1','attempt_id':'pending'})
            self.assertFalse(block_ledger_binding(root,config,'readiness')['terminal_full_block'])

    def test_full_terminal_grid_binds_exact_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root)
            completed(root,'readiness','c0','a');completed(root,'readiness','c1','b')
            binding=block_ledger_binding(root,config,'readiness')
            self.assertTrue(binding['terminal_full_block'])
            receipt=run_action(root,'platform',['python','platform'],lambda _:{'platform_gate_eligible':True,'ledger_binding':binding})
            with patch('campaign.configuration',return_value=config):
                mark_gate(root,'platform-readiness',receipt);require_gate(root,'platform-readiness')
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','cell_id':'c0','attempt_id':'later'})
            with patch('campaign.configuration',return_value=config), self.assertRaisesRegex(ValueError,'PLATFORM_GATE_LEDGER_CHANGED_OR_NOT_TERMINAL'):
                require_gate(root,'platform-readiness')

    def test_platform_gate_cannot_be_issued_for_partial_even_if_caller_claims_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root);completed(root,'readiness','c0','a')
            binding=block_ledger_binding(root,config,'readiness')
            receipt=run_action(root,'platform',['python','platform'],lambda _:{'platform_gate_eligible':True,'ledger_binding':binding})
            with patch('campaign.configuration',return_value=config), self.assertRaisesRegex(ValueError,'PLATFORM_GATE_REQUIRES_MATCHING_TERMINAL_FULL_LEDGER'):
                mark_gate(root,'platform-readiness',receipt)
            self.assertFalse((root/'evidence/gates/platform-readiness.json').exists())

    def test_capture_of_complete_reports_for_partial_block_is_archived_without_gate(self):
        from platform_logs import collect
        class Logs:
            def __init__(self):self.groups=[]
            def filter_log_events(self,**kwargs):self.groups.append(kwargs['logGroupName']);return {'events':[]}
        class S3:
            def list_objects_v2(self,**kwargs):return {'Contents':[],'IsTruncated':False}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root,cap=1)
            request=root/'request.json';atomic_create_json(request,{'spec':{'memory_mb':1769},'artifact_prefix':'campaigns/test/readiness/c0/a'})
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','cell_id':'c0','attempt_id':'a',
                'request_path':'request.json','dispatch_started_utc_ns':1_000_000_000,
                'deployment_identity':{'function_name':'harsh-lambda-g123456789abc-ab12cd34-m1769'}})
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'RESOLUTION','cell_id':'c0','attempt_id':'a',
                'outcome':'DEFINITE_REJECTION_NO_EXECUTION','qualification':{'benchmark_eligible':False}})
            result=collect(root,config,'readiness',logs_client=Logs(),s3_client=S3())
            self.assertTrue(result['platform_complete'])
            self.assertFalse(result['platform_gate_eligible'])
            self.assertEqual(result['qualification_scope'],'PARTIAL_OR_INCOMPLETE_COLLECTION_NO_BLOCK_GATE')
            index=json.loads(result['artifact_paths'][0].read_text())
            started=json.loads(result['artifact_paths'][0].with_name('started.json').read_text())
            self.assertEqual(index['ledger_binding']['ledger_sha256'],started['ledger_sha256'])

    def test_dispatch_without_recorded_function_name_is_rejected(self):
        from platform_logs import collect
        class Logs:
            def filter_log_events(self, **kwargs): return {'events': []}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); config = fixture(root, cells=1, cap=1, platform_mode='cloudwatch_only')
            atomic_create_json(root/'request.json', {'spec': {'memory_mb': 1769},
                'artifact_prefix': 'campaigns/test/readiness/c0/a'})
            append_jsonl(ledger_path(root, 'readiness'), {'record_type': 'DISPATCH', 'cell_id': 'c0',
                'attempt_id': 'a', 'request_path': 'request.json', 'dispatch_started_utc_ns': 1_000_000_000})
            with self.assertRaisesRegex(ValueError, 'PLATFORM_DISPATCH_DEPLOYMENT_IDENTITY_MISSING_OR_INVALID'):
                collect(root, config, 'readiness', logs_client=Logs())

    def test_reserve_gate_uses_sealed_binding_without_exposing_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root,block='reserve',cells=1)
            completed(root,'reserve','c0','a');binding=block_ledger_binding(root,config,'reserve')
            receipt=run_action(root,'platform',['python','platform','--block','reserve'],
                lambda _:{'platform_gate_eligible':True,'ledger_binding':binding})
            self.assertTrue(receipt['result']['platform_gate_eligible'])
            self.assertNotIn('ledger_binding',receipt['result'])
            with patch('campaign.configuration',return_value=config):
                mark_gate(root,'platform-reserve',receipt);require_gate(root,'platform-reserve')

    def test_cap_exhaustion_can_be_terminal_but_pending_cannot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=fixture(root,cells=1,cap=1)
            path=ledger_path(root,'readiness')
            append_jsonl(path,{'record_type':'DISPATCH','cell_id':'c0','attempt_id':'a'})
            self.assertFalse(block_ledger_binding(root,config,'readiness')['terminal_full_block'])
            append_jsonl(path,{'record_type':'OUTCOME','cell_id':'c0','attempt_id':'a',
                'qualification':{'benchmark_eligible':False},'cohort':'excluded'})
            self.assertTrue(block_ledger_binding(root,config,'readiness')['terminal_full_block'])

    def capture_fixture(self,root,mode='cloudwatch_only',cells=1):
        config=fixture(root,cells=cells,cap=2,platform_mode=mode)
        atomic_create_json(root/'request.json',{'spec':{'memory_mb':1769},
            'artifact_prefix':'campaigns/test/readiness/c0/a'})
        append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','cell_id':'c0',
            'attempt_id':'a','request_path':'request.json','dispatch_started_utc_ns':1_000_000_000,
            'deployment_identity':{'function_name':'harsh-lambda-g123456789abc-ab12cd34-m1769'}})
        append_jsonl(ledger_path(root,'readiness'),{'record_type':'OUTCOME','cell_id':'c0',
            'attempt_id':'a','cohort':'readiness','qualification':{'benchmark_eligible':True},
            'observation':{'request_id':'r','process_uuid':'p','lifecycle':'cold'}})
        return config

    def test_cloudwatch_only_complete_report_preserves_raw_pages_and_exact_gate(self):
        from platform_logs import collect
        event=self.event()
        class Logs:
            def filter_log_events(self,**kwargs):return {'events':[event]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config=self.capture_fixture(root)
            # Supplying only Logs must not initialize clients to find telemetry S3 objects.
            with patch('controller.session_clients',side_effect=AssertionError('UNEXPECTED_S3_CLIENT_SETUP')):
                result=collect(root,config,'readiness',logs_client=Logs())
            self.assertTrue(result['platform_complete']);self.assertTrue(result['platform_gate_eligible'])
            index=json.loads(result['artifact_paths'][0].read_text())
            self.assertEqual(index['raw_telemetry_api_events'],'NOT_INSTRUMENTED_BY_PROFILE')
            self.assertEqual(index['external_extension'],'NOT_DEPLOYED')
            self.assertIsNone(index['runtime_completion_source'])
            self.assertIsNone(index['telemetry_integrity'][0]['complete'])
            self.assertEqual(index['telemetry_integrity'][0]['joined_event_types'],[])
            self.assertEqual(index['telemetry_objects'],[])
            self.assertEqual(len(index['raw_pages']),1)
            page=json.loads((root/index['raw_pages'][0]['path']).read_text())
            self.assertEqual(page['response']['events'],[event])
            receipt=run_action(root,'platform',['python','platform'],lambda _:result)
            with patch('campaign.configuration',return_value=config):
                mark_gate(root,'platform-readiness',receipt);require_gate(root,'platform-readiness')
            append_jsonl(ledger_path(root,'readiness'),{'record_type':'DISPATCH','cell_id':'c0','attempt_id':'later'})
            with patch('campaign.configuration',return_value=config), self.assertRaisesRegex(ValueError,'PLATFORM_GATE_LEDGER_CHANGED_OR_NOT_TERMINAL'):
                require_gate(root,'platform-readiness')

    def test_cloudwatch_only_missing_report_fails_without_any_telemetry_s3_calls(self):
        from platform_logs import collect
        class Logs:
            def __init__(self):self.groups=[]
            def filter_log_events(self,**kwargs):self.groups.append(kwargs['logGroupName']);return {'events':[]}
        class S3:
            def list_objects_v2(self,**kwargs):raise AssertionError('UNEXPECTED_TELEMETRY_LIST')
            def get_object(self,**kwargs):raise AssertionError('UNEXPECTED_TELEMETRY_READ')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); config=self.capture_fixture(root)
            logs=Logs();result=collect(root,config,'readiness',logs_client=logs,s3_client=S3())
            self.assertFalse(result['platform_complete']);self.assertFalse(result['platform_gate_eligible'])
            self.assertEqual(logs.groups,['/aws/lambda/harsh-lambda-g123456789abc-ab12cd34-m1769'])
            self.assertFalse(result['reports_complete'])
            index=json.loads(result['artifact_paths'][0].read_text())
            self.assertEqual(index['joins'][0]['status'],'MISSING_REPORT')
            self.assertIsNone(index['joins'][0]['platform'])

    def test_cloudwatch_only_partial_grid_cannot_claim_platform_complete(self):
        from platform_logs import collect
        event=self.event()
        class Logs:
            def filter_log_events(self,**kwargs):return {'events':[event]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=self.capture_fixture(root,cells=2)
            result=collect(root,config,'readiness',logs_client=Logs())
            self.assertTrue(result['reports_complete'])
            self.assertFalse(result['platform_complete']);self.assertFalse(result['platform_gate_eligible'])

    def test_default_profile_still_requires_raw_telemetry_despite_complete_report(self):
        from platform_logs import collect
        event=self.event()
        class Logs:
            def filter_log_events(self,**kwargs):return {'events':[event]}
        class S3:
            def __init__(self):self.calls=0
            def list_objects_v2(self,**kwargs):
                self.calls+=1
                return {'Contents':[],'IsTruncated':False}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=self.capture_fixture(root,mode=None);s3=S3()
            result=collect(root,config,'readiness',logs_client=Logs(),s3_client=s3)
            self.assertGreater(s3.calls,0)
            self.assertFalse(result['platform_complete']);self.assertFalse(result['platform_gate_eligible'])
            index=json.loads(result['artifact_paths'][0].read_text())
            self.assertEqual(index['joins'][0]['status'],'JOINED')
            self.assertFalse(index['telemetry_integrity'][0]['complete'])

    def test_foreign_request_batch_cannot_attribute_an_environment(self):
        import hashlib
        import io
        from platform_logs import collect
        event = self.event()
        grouped = {'source': 'AWS_TELEMETRY_API', 'environment_id': 'foreign-process',
                   'events': [{'type': 'platform.runtimeDone', 'record': {'requestId': 'other'}}]}
        payload = json.dumps(grouped).encode()
        class Logs:
            def filter_log_events(self, **kwargs): return {'events': [event]}
        class S3:
            def list_objects_v2(self, **kwargs):
                return {'Contents': [{'Key': 'foreign'}] if kwargs['Prefix'].endswith('/platform/') else [],
                        'IsTruncated': False}
            def get_object(self, **kwargs):
                return {'Body': io.BytesIO(payload), 'Metadata': {'sha256': hashlib.sha256(payload).hexdigest()}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = self.capture_fixture(root, mode=None)
            result = collect(root, config, 'readiness', logs_client=Logs(), s3_client=S3())
            index = json.loads(result['artifact_paths'][0].read_text())
            self.assertEqual(index['environment_integrity'], [])
            self.assertFalse(result['platform_gate_eligible'])

    def test_cloudwatch_only_overhead_names_extension_absent_in_both_treatments(self):
        from qualification import overhead_report
        config={'platform_capture':{'mode':'cloudwatch_only'},'qualification':{
            'preferred_median_instrumentation_overhead_fraction':.05,
            'preferred_p95_instrumentation_overhead_fraction':.1}}
        result=overhead_report([{'cell_id':'c','treatment':'off','handler_total_ns':100},
            {'cell_id':'c','treatment':'on','handler_total_ns':105}],config)
        scope=result['measurement_scope']
        self.assertEqual(scope['external_extension'],'NOT_DEPLOYED')
        self.assertEqual(scope['raw_telemetry_api_events'],'NOT_INSTRUMENTED_BY_PROFILE')
        self.assertIn('external Telemetry API extension absent in both treatments',scope['common_controls'])
        self.assertNotIn('same external Telemetry API extension',scope['common_controls'])
        self.assertEqual(result['observation_label'],'WORKER_FULL_TRACE_CLOUDWATCH_ONLY_RUNTIME')


if __name__ == '__main__':
    unittest.main()
