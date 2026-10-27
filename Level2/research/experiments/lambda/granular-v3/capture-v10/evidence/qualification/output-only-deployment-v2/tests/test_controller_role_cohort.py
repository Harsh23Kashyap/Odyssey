import json
import base64
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[4]
CANDIDATE=ROOT/'evidence/qualification/output-only-deployment-v2/sources/candidate/python'
ACTIVE=ROOT/'python'
sys.path[:0]=[str(CANDIDATE),str(ACTIVE)]
import controller as candidate_controller
from test_worker_roles import make_role, WORKLOADS


class RoleCohortTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        (self.root/'evidence/build').mkdir(parents=True)
        (self.root/'evidence/build/worker.zip').write_bytes(b'main-worker')
        (self.root/'evidence/build/manifest.json').write_text(json.dumps({'worker_package_path':'evidence/build/worker.zip'}))
        (self.root/'config').mkdir()
        (self.root/'config/workloads.json').write_text(json.dumps(WORKLOADS))
        self.assertEqual(Path(candidate_controller.__file__).resolve(),CANDIDATE/'controller.py')
        self.config={'blocks':{'auxiliary':{'cap':8,'conditioning':2,'retained':3}},
                     'platform_capture':{'mode':'cloudwatch_only'},
                     'matrix':{'memory_mb':[1769,10240]},'aws':{'function_prefix':'main'}}
        self.generation=SimpleNamespace(source_freeze_sha256='1'*64,build_manifest_sha256='2'*64,
            worker_package_sha256='3'*64,telemetry_layer_sha256=None,function_prefix='main-g')
        self.main_index={'functions':[{'memory_mb':1769,'function_name':'main-m1769','version':'7','package_sha256':'3'*64},
                                      {'memory_mb':10240,'function_name':'main-m10240','version':'7','package_sha256':'3'*64}]}
        self.order=[{'cell_id':'T01-sf1-m1769-n1','memory_mb':1769},
                    {'cell_id':'Wipc-1000-m1769','memory_mb':1769}]
        self.order[1].update(next(row for row in WORKLOADS['output_cells'] if row['cell_id']=='Wipc-1000-m1769'))
        self.output={'role':'output','deployment':{'memory_mb':1769,'function_name':'out-m1769','version':'9','package_sha256':'4'*64},
                     'role_manifest_sha256':'5'*64}

    def tearDown(self): self.tmp.cleanup()

    def test_mixed_ledger_cohort_accepts_exact_role_bindings(self):
        records=[]
        for cell,identity in [(self.order[0],{'function_name':'main-m1769','version':'7','package_sha256':'3'*64}),
                              (self.order[1],{'function_name':'out-m1769','version':'9','package_sha256':'4'*64,
                                               'role':'output','role_manifest_sha256':'5'*64})]:
            aid=cell['cell_id']
            records.extend([{'record_type':'DISPATCH','cell_id':aid,'attempt_id':aid,'deployment_identity':identity},
                            {'record_type':'OUTCOME','cell_id':aid,'attempt_id':aid}])
        with patch('deployment_generation.load_generation_index',return_value=self.main_index):
            cohort=candidate_controller.deployment_generation_cohort(self.root,self.config,'auxiliary',self.order,records,
                generation_override=self.generation,role_bindings={self.order[1]['cell_id']:self.output})
        self.assertEqual(cohort['current_attempt_ids'],{row['attempt_id'] for row in records if row['record_type']=='OUTCOME'})
        self.assertEqual(cohort['identity']['role_generations']['output']['output_cells'],['Wipc-1000-m1769'])

    def test_output_dispatch_cannot_be_misclassified_as_main_current(self):
        records=[{'record_type':'DISPATCH','cell_id':'Wipc-1000-m1769','attempt_id':'old-output',
                  'deployment_identity':{'function_name':'main-m1769','version':'7','package_sha256':'3'*64}},
                 {'record_type':'OUTCOME','cell_id':'Wipc-1000-m1769','attempt_id':'old-output'}]
        with patch('deployment_generation.load_generation_index',return_value=self.main_index):
            with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_GENERATION_RESTART_REVIEW_REQUIRED'):
                candidate_controller.deployment_generation_cohort(self.root,self.config,'auxiliary',self.order,records,
                    require_restart_review=True,generation_override=self.generation,
                    role_bindings={self.order[1]['cell_id']:self.output})


    def test_cohort_auto_resolves_qualified_sidecar_for_downstream_readers(self):
        main_identity={'source_freeze_sha256':'1'*64,'build_manifest_sha256':'2'*64,'worker_package_sha256':'3'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None}
        config,path,manifest=make_role(self.root,main_identity=main_identity)
        cohort_config=dict(self.config); cohort_config['aws']=config['aws']
        target=self.root/'evidence/qualification/output-only-deployment-v2/output-role.json'
        target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes((self.root/path).read_bytes())
        output_row={'memory_mb':1769,'function_name':'out-g-m1769','version':'4','package_sha256':manifest['package_sha256']}
        record=[{'record_type':'DISPATCH','cell_id':'Wipc-1000-m1769','attempt_id':'output-1',
                 'deployment_identity':{'function_name':output_row['function_name'],'version':'4',
                    'package_sha256':output_row['package_sha256'],'role':'output',
                    'role_manifest_sha256':__import__('hashlib').sha256(target.read_bytes()).hexdigest()}},
                {'record_type':'OUTCOME','cell_id':'Wipc-1000-m1769','attempt_id':'output-1'}]
        with patch('deployment_generation.load_generation_index',return_value=self.main_index):
            cohort=candidate_controller.deployment_generation_cohort(self.root,cohort_config,'auxiliary',self.order,record,
                generation_override=self.generation)
        self.assertEqual(cohort['current_attempt_ids'],{'output-1'})


    def test_unqualified_output_history_is_not_current_main_output(self):
        records=[{'record_type':'DISPATCH','cell_id':'Wipc-1000-m1769','attempt_id':'old-main-output',
                  'deployment_identity':{'function_name':'main-m1769','version':'7','package_sha256':'3'*64}},
                 {'record_type':'OUTCOME','cell_id':'Wipc-1000-m1769','attempt_id':'old-main-output'}]
        with patch('deployment_generation.load_generation_index',return_value=self.main_index):
            with self.assertRaisesRegex(RuntimeError,'DEPLOYMENT_GENERATION_RESTART_REVIEW_REQUIRED'):
                candidate_controller.deployment_generation_cohort(self.root,self.config,'auxiliary',self.order,records,
                    require_restart_review=True,generation_override=self.generation)

    def test_unqualified_output_role_does_not_exclude_main_operator_history(self):
        records=[{'record_type':'DISPATCH','cell_id':'T01-sf1-m1769-n1','attempt_id':'main-operator',
                  'deployment_identity':{'function_name':'main-m1769','version':'7','package_sha256':'3'*64}},
                 {'record_type':'OUTCOME','cell_id':'T01-sf1-m1769-n1','attempt_id':'main-operator'}]
        with patch('deployment_generation.load_generation_index',return_value=self.main_index):
            cohort=candidate_controller.deployment_generation_cohort(self.root,self.config,'auxiliary',self.order,records,
                require_restart_review=True,generation_override=self.generation)
        self.assertEqual(cohort['current_attempt_ids'],{'main-operator'})


    def test_run_block_passes_main_and_output_bindings_to_existing_attempt_boundary(self):
        from worker_roles import load_output_role, select_worker_role
        config={'campaign_id':'test-output-role','_config_sha256':'a'*64,'_data_sha256':'b'*64,
          'aws':{'account':'123456789012','region':'us-west-1','function_prefix':'main','role_name':'lambda-role',
                 'bucket':'test-bucket','profile':'test'},
          'controls':{'timeout_seconds':900,'tmp_mb':10240,'tokio_threads':1},
          'platform_capture':{'mode':'cloudwatch_only'},'blocks':{'auxiliary':{'cap':1,'conditioning':0,'retained':1}},
          'attempt_ceiling':10}
        order=[{'cell_id':'T01-sf1-m1769-n1','query':'T01','scale_factor':1,'memory_mb':1769,
                'target_partitions':1,'auxiliary_kind':'operator'},
               dict(next(row for row in WORKLOADS['output_cells'] if row['cell_id']=='Wipc-1000-m1769'),
                    query='Wipc-1000-m1769',auxiliary_kind='output')]
        order_path=self.root/'evidence/orders/auxiliary.json'; order_path.parent.mkdir(parents=True,exist_ok=True)
        order_path.write_text(json.dumps(order))
        guard_path=self.root/'evidence/orders/auxiliary-storage-guard.json'; guard_path.write_text('{}')
        main_gen=SimpleNamespace(source_freeze_sha256='1'*64,build_manifest_sha256='2'*64,
            worker_package_sha256='3'*64,telemetry_layer_sha256=None,function_prefix='main-g',directory=self.root)
        main_rows=[]; sdk_config={}
        for memory in (1769,10240):
            name=f'main-g-m{memory}'; row={'memory_mb':memory,'function_name':name,'version':'3',
                'package_sha256':'3'*64,'telemetry_layer_arn':None,'telemetry_layer_sha256':None}
            expected=candidate_controller.function_config(config,memory,'3'*64,function_prefix='main-g')
            sdk_config[name]=dict(expected,CodeSha256=base64.b64encode(bytes.fromhex('3'*64)).decode(),
                                  Version='3',State='Active',LastUpdateStatus='Successful')
            main_rows.append(row)
        main_index={'functions':main_rows,'telemetry_layer':None}
        output_sha='4'*64; manifest_sha='5'*64
        output_functions={}
        for memory in (1769,10240):
            name=f'out-g-m{memory}'; row={'memory_mb':memory,'function_name':name,'version':'4',
                'package_sha256':output_sha,'role':'output','telemetry_layer_sha256':None,'telemetry_layer_arn':None}
            expected=candidate_controller.function_config(config,memory,output_sha,function_prefix='out-g')
            sdk_config[name]=dict(expected,CodeSha256=base64.b64encode(bytes.fromhex(output_sha)).decode(),
                                  Version='4',State='Active',LastUpdateStatus='Successful')
            output_functions[memory]=row
        cell=order[1]
        output_role={'role':'output','manifest_sha256':manifest_sha,
            'manifest':{'package_sha256':output_sha,'source_freeze_sha256':'6'*64,
                        'build_manifest_sha256':'7'*64,'telemetry_layer_sha256':None,'function_prefix':'out-g'},
            'catalog':{cell['cell_id']:{'cell_id':cell['cell_id'],'fixture_id':'W1000'}},
            'fixture_catalog':{'W1000':{'identity':'W1000'}},'functions':output_functions}
        class FakeClient:
            def get_function_configuration(self,*,FunctionName,Qualifier): return sdk_config[FunctionName]
        client=FakeClient(); observed=[]
        def fake_execute(root,config,block,cell,state,client,s3,deployment,**kwargs):
            role=kwargs['worker_selection']['role']; observed.append((cell['cell_id'],role,deployment['package_sha256']))
            aid=f"attempt-{len(observed)}"
            state.consume({'record_type':'DISPATCH','cell_id':cell['cell_id'],'attempt_id':aid})
            outcome={'record_type':'OUTCOME','cell_id':cell['cell_id'],'attempt_id':aid,
                'qualification':{'benchmark_eligible':True},'observation':{'process_uuid':'p1','lifecycle':{'classification':'warm'}},
                'cohort':'readiness'}
            state.consume(outcome); return outcome
        with patch.object(candidate_controller,'verify_sources'), \
             patch.object(candidate_controller,'build_artifact_path',return_value=self.root/'evidence/build/worker.zip'), \
             patch.object(candidate_controller,'resolve_controller_generation',return_value=(main_gen,None)), \
             patch('deployment_generation.load_generation_index',return_value=main_index), \
             patch.object(candidate_controller,'deployment_generation_cohort',return_value=None), \
             patch('worker_roles.load_output_role',return_value=output_role), \
             patch.object(candidate_controller,'session_clients',return_value=(object(),client,object(),{})), \
             patch.object(candidate_controller,'storage_guard_catalog',return_value={'allowance_bytes':{},'default_bytes':1,'semantics':'test'}), \
             patch.object(candidate_controller,'create_archive_auditor_client',return_value=None), \
             patch.object(candidate_controller,'shared_dispatch_count',return_value=0), \
             patch.object(candidate_controller,'assert_dispatch_budget',return_value={'total_dispatches':0}), \
             patch.object(candidate_controller,'stop_requested',return_value=None), \
             patch.object(candidate_controller,'unexpected_recorder_failure',return_value=None), \
             patch.object(candidate_controller,'is_partial_audit_incomplete_outcome',return_value=False), \
             patch.object(candidate_controller,'close_auditor_after_partial_outcome',return_value=None), \
             patch.object(candidate_controller,'execute_attempt',side_effect=fake_execute), \
             patch('remote_archive.enabled',return_value=False):
            result=candidate_controller.run_block(self.root,config,'auxiliary',limit=2)
        self.assertEqual(result['state'],'CAPTURE_COMPLETE')
        self.assertEqual(observed,[('T01-sf1-m1769-n1','main','3'*64),
                                   ('Wipc-1000-m1769','output',output_sha)])

    def test_cellstate_still_counts_role_switch_attempt_without_refund(self):
        records=[{'record_type':'DISPATCH','cell_id':'Wipc-1000-m1769','attempt_id':'attempt-1'},
                 {'record_type':'OUTCOME','cell_id':'Wipc-1000-m1769','attempt_id':'attempt-1'}]
        definition={'cap':1,'conditioning':0,'retained':1}
        state=candidate_controller.CellState(definition,records,{'attempt-1'},cell_id='Wipc-1000-m1769')
        self.assertEqual(len(state.dispatches),1)
        self.assertFalse(state.can_dispatch())

    def test_failed_output_fixture_settlement_preserves_partial_without_fabricating_success(self):
        request={'output_fixture':{'fixture_id':'W1000','schema':[{'name':'value'}]}}
        declared={
            'query_success':False,
            'correctness_success':False,
            'failure':{'category':'AUXILIARY_OUTPUT_FAILURE','stage':'output_fixture_load',
                       'message':'OUTPUT_FIXTURE_LOGICAL_DIGEST_MISMATCH'},
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False,'nodes':[],
                'stage_availability':{
                    'fetch_ns':'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
                    'input_verify_ns':'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
                    'registration_ns':'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
                    'planning_ns':'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN'}}},
            'stages_ns':{'pre_execution_persist_ns':10},
        }
        valid={'qualification_errors':['OUTPUT_FIXTURE_REFERENCE_VALIDATION_MISSING'],
               'benchmark_eligible':False}
        candidate_controller.settle_output_fixture_contract(request,declared,valid)
        self.assertEqual(declared['feature_snapshots']['postplan']['availability'],
                         'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION')
        self.assertNotIn('fixture_digest_validation',declared['feature_snapshots']['postplan'])
        self.assertFalse(valid['benchmark_eligible'])
        self.assertEqual(declared['plan_parity_status'],'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE')

    def test_failed_output_fixture_settlement_accepts_missing_snapshot_and_mismatch(self):
        request={'output_fixture':{'fixture_id':'W1000','schema':[{'name':'value'}]}}
        valid={'qualification_errors':[],'benchmark_eligible':True}
        missing={'query_success':False,'correctness_success':False,
                 'failure':{'category':'S3_TRANSFER_FAILURE','stage':'output_fixture_fetch'}}
        candidate_controller.settle_output_fixture_contract(request,missing,valid)
        self.assertNotIn('feature_snapshots',missing)
        self.assertFalse(valid['benchmark_eligible'])
        decoded_mismatch={'query_success':True,'correctness_success':False,
            'failure':{'category':'AUXILIARY_OUTPUT_FAILURE','stage':'fixture_digest'},
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECODED_NO_QUERY_PLAN',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False,'nodes':[],
                'fixture_digest_validation':'MISMATCH','decoded_fixture_schema':[{'name':'other'}]}}}
        candidate_controller.settle_output_fixture_contract(request,decoded_mismatch,valid)
        self.assertEqual(decoded_mismatch['feature_snapshots']['postplan']['fixture_digest_validation'],'MISMATCH')
        self.assertEqual(decoded_mismatch['feature_snapshots']['postplan']['decoded_fixture_schema'],[{'name':'other'}])
        self.assertFalse(valid['benchmark_eligible'])

    def test_output_fixture_success_still_requires_full_decoded_contract(self):
        request={'output_fixture':{'fixture_id':'W1000','schema':[{'name':'value'}]}}
        observation={'query_success':True,'correctness_success':True,
                     'feature_snapshots':{'postplan':{
                         'availability':'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION',
                         'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                         'sql_execution':False,'nodes':[]}}}
        valid={'qualification_errors':[],'benchmark_eligible':True}
        candidate_controller.settle_output_fixture_contract(request,observation,valid)
        self.assertIn('OUTPUT_FIXTURE_PLAN_AVAILABILITY_MISMATCH',valid['qualification_errors'])
        self.assertFalse(valid['benchmark_eligible'])

    def test_resolve_attempt_persists_original_fixture_failure_without_reinvoke(self):
        aid='attempt-fixture-recovery'
        root=self.root.resolve()
        cell=self.order[1]
        request={
            'schema_version':3,'campaign_id':'campaign','block':'auxiliary',
            'cell_id':cell['cell_id'],'auxiliary_cell_id':cell['cell_id'],'attempt_id':aid,
            'mode':'auxiliary','spec':{'memory_mb':cell['memory_mb']},
            'trace_enabled':False,'artifact_bucket':'fixture-test',
            'artifact_prefix':'fixture-test/auxiliary/'+cell['cell_id']+'/'+aid,
            'output_fixture':{'fixture_id':'W1000','schema':[]},
            'final_workspace_cleanup':True,
        }
        base=root/'evidence/attempts/auxiliary'/cell['cell_id']/aid
        base.mkdir(parents=True)
        request_path=base/'request.json'; request_path.write_text(json.dumps(request))
        observation={
            'schema_version':3,'campaign_id':'campaign','block':'auxiliary',
            'cell_id':cell['cell_id'],'attempt_id':aid,'spec':request['spec'],
            'query_success':True,'correctness_success':False,
            'failure':{'category':'AUXILIARY_OUTPUT_FAILURE','stage':'encode',
                       'message':'OUTPUT_FIXTURE_ENCODE_FAILURE'},
            'cell':{'kind':'output'},'final_workspace_cleanup':True,
            'feature_snapshots':{'postplan':{
                'availability':'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION',
                'plan_status':'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE',
                'sql_execution':False,'nodes':[],
                'stage_availability':{
                    'fetch_ns':'NOT_APPLICABLE_SOURCE_PARQUET_NOT_FETCHED',
                    'input_verify_ns':'NOT_APPLICABLE_NO_SOURCE_PARQUET_INPUTS',
                    'registration_ns':'NOT_APPLICABLE_NO_TABLE_REGISTRATION',
                    'planning_ns':'NOT_APPLICABLE_NO_SQL_OR_PHYSICAL_PLAN'}}},
            'stages_ns':{'pre_execution_persist_ns':10},
        }
        payload=json.dumps(observation,separators=(',',':')).encode()
        response_path=base/'invoke-response.bin'; response_path.write_bytes(payload)
        metadata_path=base/'invoke-metadata.json'; metadata_path.write_text(json.dumps({'LogResult':''}))
        dispatch={'record_type':'DISPATCH','block':'auxiliary','cell_id':cell['cell_id'],
            'attempt_id':aid,'request_path':str(request_path.relative_to(root)),
            'request_sha256':candidate_controller.digest(request_path),
            'prediction_receipt_sha256':'pinned-prediction','dispatch_started_utc_ns':123}
        candidate_controller.append_jsonl(candidate_controller.ledger_path(root,'auxiliary'),dispatch)
        order_path=root/'evidence/orders/auxiliary.json'
        order_path.parent.mkdir(parents=True,exist_ok=True); order_path.write_text(json.dumps([cell]))
        proof_path=root/'evidence/proofs/final-response.json'
        proof_path.parent.mkdir(parents=True,exist_ok=True)
        proof_path.write_text(json.dumps({'kind':'FINAL_INVOKE_RESPONSE','attempt_id':aid,
            'response_sha256':candidate_controller.digest(response_path),
            'metadata_sha256':candidate_controller.digest(metadata_path)}))
        calls=[]
        class FakeLambda:
            def invoke(self,**kwargs):
                calls.append(kwargs)
                raise AssertionError('recovery must not invoke the worker again')
        valid={'qualification_errors':['OUTPUT_FIXTURE_REFERENCE_VALIDATION_MISSING'],
            'benchmark_eligible':False,'query_correct':False,'trace_complete':False,
            'identity_complete':True,'platform_join_complete':True,'cleanup_success':True,
            'archive_complete':False,'collector_s3_capture_complete':True}
        with patch.object(candidate_controller,'session_clients',return_value=(object(),FakeLambda(),object(),{})), \
             patch.object(candidate_controller,'create_archive_auditor_client',return_value=None), \
             patch.object(candidate_controller,'reconcile_platform_report',return_value={'join_complete':True}), \
             patch.object(candidate_controller,'_mirror_artifacts_parallel',return_value=[]), \
             patch.object(candidate_controller,'qualify',return_value=valid), \
             patch.object(candidate_controller,'maintain_settled_cache',return_value=None), \
             patch.object(candidate_controller,'unexpected_recorder_failure',return_value=None), \
             patch('application_timing.ingest',return_value=None), \
             patch('helper_capture.ingest',return_value=None), \
             patch('qualification.audit_collector_s3_journal',return_value={'complete':True}), \
             patch('remote_archive.enabled',return_value=False):
            with self.assertRaisesRegex(ValueError,'STOP_CAMPAIGN_IDENTITY_OR_CORRECTNESS_FAILURE'):
                candidate_controller.resolve_attempt(root,'auxiliary',aid,proof_path,
                    config={'aws':{'bucket':'fixture-test'},
                            'blocks':{'auxiliary':{'cap':8,'conditioning':2,'retained':3}}})
        records=candidate_controller.read_records(candidate_controller.ledger_path(root,'auxiliary'))
        outcomes=[row for row in records if row['record_type']=='OUTCOME' and row['attempt_id']==aid]
        self.assertEqual(len(outcomes),1)
        settled=outcomes[0]['observation']
        self.assertEqual(settled['failure'],observation['failure'])
        self.assertEqual(settled['feature_snapshots']['postplan']['availability'],
                         'OUTPUT_FIXTURE_DECLARED_PRECOLLECTION')
        self.assertNotIn('fixture_digest_validation',settled['feature_snapshots']['postplan'])
        self.assertFalse(outcomes[0]['qualification']['benchmark_eligible'])
        self.assertEqual(settled['plan_parity_status'],'NOT_APPLICABLE_PREBUILT_OUTPUT_FIXTURE')
        self.assertEqual(calls,[])
        with self.assertRaisesRegex(ValueError,'NOT_AN_UNRESOLVED_ATTEMPT'):
            candidate_controller.resolve_attempt(root,'auxiliary',aid,proof_path,
                config={'aws':{'bucket':'fixture-test'},
                        'blocks':{'auxiliary':{'cap':8,'conditioning':2,'retained':3}}})


if __name__=='__main__': unittest.main()
