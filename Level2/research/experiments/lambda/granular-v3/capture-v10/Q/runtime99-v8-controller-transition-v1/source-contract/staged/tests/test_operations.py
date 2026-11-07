import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
def find_cap_root(start):
    for candidate in (Path(start).resolve(), *Path(start).resolve().parents):
        if (candidate/'config/campaign.json').is_file() and (candidate/'python/controller.py').is_file():
            return candidate
    raise AssertionError('CAP_ROOT_NOT_FOUND')


ROOT=find_cap_root(__file__)
sys.path.insert(0,str(ROOT/'python'))
from actions import append_jsonl,atomic_create_json,digest,json_bytes
from archive import assert_readable,reserve_access_state,create_manifest,verify_manifest
from operations import ControllerTimings,timed_call,salvage_attempt_artifacts,resolve_command_alias,composite_archive,postclosure_receipt_snapshot
from qualification import full_overhead_diagnostics,scenario_coverage,overhead_report
from controller import GLOBAL_DISPATCH_CEILING


class OperationsTests(unittest.TestCase):
    def test_platform_gate_publication_and_validation_preserve_approved_cell_caps(self):
        import campaign
        raw = {'blocks': {'readiness': {'cap': 2}}}
        normalized = copy.deepcopy(raw)
        normalized['blocks']['readiness']['approved_cell_caps'] = {'Q3-sf2-m10240-n1': 6}
        binding = {'block': 'readiness', 'terminal_full_block': True, 'ledger_sha256': 'a' * 64}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            atomic_create_json(root/'config/campaign.json', raw)
            receipt = {'action_id': 'a' * 32, 'status': 'SUCCEEDED', 'inputs': [], 'outputs': [],
                       'result': {'platform_gate_eligible': True, 'ledger_binding': binding}}
            atomic_create_json(root/'evidence/actions'/receipt['action_id']/'terminal.json', receipt)
            def check(actual_root, config, block):
                self.assertEqual(actual_root, root)
                self.assertEqual(block, 'readiness')
                self.assertIs(config, normalized)
                self.assertEqual(config['blocks']['readiness']['approved_cell_caps']['Q3-sf2-m10240-n1'], 6)
                return binding
            with patch.object(campaign, 'configuration', return_value=normalized), patch.object(campaign, 'block_ledger_binding', side_effect=check) as joined:
                campaign.mark_gate(root, 'platform-readiness', receipt)
                gate = campaign.require_gate(root, 'platform-readiness')
            self.assertEqual(joined.call_count, 2)
            self.assertEqual(gate['ledger_binding'], binding)
            self.assertEqual(json.loads((root/'config/campaign.json').read_text()), raw)

    def test_operator_mapping_exports_are_action_scoped_and_preserve_prior_artifacts(self):
        import campaign
        from types import SimpleNamespace
        row = {'query_success': True, 'correctness_success': True, 'benchmark_eligible': True,
               'plan_parity_status': 'MATCH'}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prior = {root/'evidence/derived/readiness.jsonl': b'old rows',
                     root/'evidence/derived/readiness.provenance.json': b'old controller provenance',
                     root/'evidence/derived/readiness.cells.json': b'old cell summary',
                     root/'evidence/validation/operator-mapping-input.jsonl': b'old immutable input',
                     root/'evidence/validation/operator-mapping.json': b'{"mapping":"same native targets"}'}
            for path, data in prior.items():
                path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
            export_paths = []
            def exported(actual_root, block, output):
                self.assertEqual(block, 'readiness')
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(row)+'\n')
                provenance = output.with_suffix('.provenance.json')
                provenance.write_text(json.dumps({'controller_source': output.parent.name}))
                export_paths.append((output, provenance))
                return {'artifact_paths': [output, provenance]}
            def validated(argv, actual_root, directory, label):
                self.assertEqual(Path(argv[argv.index('--input')+1]), Path(directory)/'operator-mapping-input.jsonl')
                output_rel = argv[argv.index('--output')+1]
                self.assertEqual(output_rel, f'evidence/actions/{Path(directory).name}/operator-mapping.json')
                self.assertEqual((root/'evidence/validation/operator-mapping.json').read_bytes(), prior[root/'evidence/validation/operator-mapping.json'])
                target = actual_root / output_rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps({'status': 'VALIDATED_NATIVE_EXTRACTION'}))
            with patch.object(campaign, 'require_gate'), patch.object(campaign, 'export_block', side_effect=exported), patch.object(campaign, 'require_pinned_operator_mapping_sources'), patch.object(campaign, 'validate_operator_mapping_document'), patch.object(campaign, 'subprocess_checked', side_effect=validated):
                for name in ('first-current-controller', 'second-current-controller'):
                    directory = root/'evidence/actions'/name
                    result = campaign.dispatch(SimpleNamespace(command='operator-mapping'), root, {}, directory)
                    self.assertIn(directory/'readiness.provenance.json', result['artifact_paths'])
                    self.assertIn(directory/'operator-mapping-input.jsonl', result['artifact_paths'])
            for path, data in prior.items(): self.assertEqual(path.read_bytes(), data)
            self.assertNotEqual(export_paths[0][0].parent, export_paths[1][0].parent)
            self.assertNotEqual(export_paths[0][1].read_bytes(), export_paths[1][1].read_bytes())

    def test_controller_timings_have_durable_nested_integer_intervals_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            timer=ControllerTimings(Path(tmp),'attempt')
            with self.assertRaisesRegex(RuntimeError,'fixture'):
                with timer.activate():
                    timed_call('good',lambda:1)
                    timed_call('bad',lambda:(_ for _ in ()).throw(RuntimeError('fixture')))
            rows=[json.loads(line) for line in timer.path.read_text().splitlines()]
            self.assertEqual([r['status'] for r in rows if r['event']=='TERMINAL'],['SUCCEEDED','FAILED','FAILED'])
            self.assertTrue(all(isinstance(r['duration_ns'],int) and r['duration_ns']>=0 for r in rows if r['event']=='TERMINAL'))
            self.assertTrue(any(r.get('parent_id') for r in rows))

    def fixture_salvage(self,tmp,objects):
        root=Path(tmp);base=root/'evidence/attempts/discovery/c/a';base.mkdir(parents=True)
        request={'campaign_id':'campaign','block':'discovery','cell_id':'c','attempt_id':'a','artifact_bucket':'b','artifact_prefix':'campaigns/x/discovery/c/a'}
        config={'aws':{'bucket':'b','artifact_prefix':'campaigns/x'}}
        class S3:
            gets=[]
            def list_objects_v2(self,**kwargs):
                self.prefix=kwargs['Prefix']
                return {'Contents':[{'Key':k,'Size':len(v)} for k,v in objects.items()],'IsTruncated':False}
            def get_object(self,**kwargs):
                self.gets.append(kwargs['Key']);data=objects[kwargs['Key']]
                return {'Body':io.BytesIO(data),'Metadata':{'sha256':hashlib.sha256(data).hexdigest()},'VersionId':'v1'}
        return root,base,request,config,S3()

    def test_salvage_preserves_last_sequence_and_never_becomes_complete(self):
        from trace_reader import MAGIC,RECORD
        data=MAGIC+RECORD.pack(17,*([0]*21))+RECORD.pack(20,*([0]*21))
        with tempfile.TemporaryDirectory() as tmp:
            args=self.fixture_salvage(tmp,{'campaigns/x/discovery/c/a/trace/000.gtrace':data})
            root,base,request,config,s3=args
            result=salvage_attempt_artifacts(root,config,s3,base,request)
            self.assertTrue(result['listing_complete']);self.assertFalse(result['archive_complete']);self.assertFalse(result['benchmark_eligible'])
            self.assertEqual(result['artifacts'][0]['partial_chunk']['largest_durable_sequence'],20)
            self.assertEqual((root/result['artifacts'][0]['path']).read_bytes(),data)

    def test_salvage_bounds_and_no_cross_prefix_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,base,request,config,s3=self.fixture_salvage(tmp,{'campaigns/other/a':b'a','campaigns/x/discovery/c/a/x':b'1234'})
            result=salvage_attempt_artifacts(root,config,s3,base,request,max_bytes=3)
            self.assertEqual(s3.gets,[]);self.assertFalse(result['listing_complete'])
            self.assertEqual(result['errors'][-1]['error'],'SALVAGE_CAP_REACHED')
            request['artifact_prefix']='campaigns/x/discovery/c/not-original'
            with self.assertRaisesRegex(ValueError,'PREFIX_OUTSIDE'):salvage_attempt_artifacts(root,config,s3,base,request)

    def test_salvage_list_failure_is_retained_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,base,request,config,s3=self.fixture_salvage(tmp,{})
            with patch.object(s3,'list_objects_v2',side_effect=RuntimeError('fixture unavailable')):
                result=salvage_attempt_artifacts(root,config,s3,base,request)
            self.assertFalse(result['trace_complete']);self.assertEqual(result['errors'][0]['message'],'fixture unavailable')

    def test_integrity_reserve_access_audited_without_consumption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'evidence/sealed-reserve/raw';path.parent.mkdir(parents=True);path.write_text('secret result')
            assert_readable(path,root,integrity_only=True)
            self.assertEqual(reserve_access_state(root)['state'],'SEALED_UNCONSUMED')
            row=json.loads((root/'evidence/access-audit/reserve-access.jsonl').read_text())
            self.assertFalse(row['consumes_independence']);self.assertNotIn('secret result',json.dumps(row))

    def test_reserve_consumption_is_permanent_and_different_candidate_requires_exploratory_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'sealed-reserve/raw';path.parent.mkdir();path.write_text('{}')
            first=root/'model-a.json';second=root/'model-b.json';first.write_text('a');second.write_text('b')
            def receipt(name,model,**extra):
                p=root/name;atomic_create_json(p,{'operation':'UNSEAL_RESERVE','authorization':'EXPLICIT_USER','purpose':'fixture','created_utc_ns':1,
                    'frozen_candidate_path':model.name,'frozen_candidate_sha256':digest(model),**extra});return p
            a=receipt('unseal-a.json',first);assert_readable(path,root,unseal=a)
            marker=digest(root/'evidence/access-audit/reserve-consumed.json')
            b=receipt('unseal-b.json',second)
            with self.assertRaisesRegex(PermissionError,'ALREADY_CONSUMED'):assert_readable(path,root,unseal=b)
            c=receipt('exploratory.json',second,use='EXPLORATORY_AFTER_CONSUMPTION');assert_readable(path,root,unseal=c)
            self.assertEqual(digest(root/'evidence/access-audit/reserve-consumed.json'),marker)

    def test_shared_block_budget_has_no_refunds_and_deduplicates_root_aliases(self):
        from controller import shared_budget_summary,shared_block_dispatch_count,assert_dispatch_budget,ledger_path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);current=root/'new';current.mkdir()
            config={'campaign_id':'old','attempt_ceiling':GLOBAL_DISPATCH_CEILING,'blocks':{'readiness':{'cells':1,'cap':2},'reserve':{'cells':1,'cap':8}}}
            atomic_create_json(root/'config/campaign.json',config)
            active=dict(config,campaign_id='new',related_campaign_roots=['..','..','.'])
            for directory,attempt in ((root,'old'),(current,'new')):
                append_jsonl(ledger_path(directory,'readiness'),{'record_type':'DISPATCH','attempt_id':attempt})
                append_jsonl(ledger_path(directory,'readiness'),{'record_type':'RESOLUTION','attempt_id':attempt})
            summary=shared_budget_summary(current,active)
            self.assertEqual(summary['total_dispatches'],2);self.assertEqual(shared_block_dispatch_count(current,active,'readiness'),2)
            self.assertEqual(summary['blocks']['readiness']['remaining'],0)
            with self.assertRaisesRegex(RuntimeError,'SHARED_BLOCK'):assert_dispatch_budget(current,active,'readiness')
            self.assertEqual(assert_dispatch_budget(current,active,'reserve')['remaining_global'],GLOBAL_DISPATCH_CEILING-2)

    def test_stop_request_checked_between_attempts_and_bound_resume(self):
        from controller import stop_requested
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'campaign_id':'c'}
            self.assertIsNone(stop_requested(root,config))
            path=root/'evidence/control/stop-request.json'
            atomic_create_json(path,{'operation':'STOP_AFTER_CURRENT_ATTEMPT','campaign_id':'c','reason':'Review incomplete trace'})
            self.assertEqual(stop_requested(root,config)['state'],'STOP_REQUESTED')
            atomic_create_json(root/'evidence/control/stop-resumed.json',{'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':digest(path)})
            self.assertIsNone(stop_requested(root,config))

    def test_export_preserves_platform_checkpoint_and_derivation_sources(self):
        from controller import export_block,ledger_path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'python').mkdir()
            for name in ('controller.py','plan_diff.py','rust_debug.py','operations.py','actions.py'):(root/'python'/name).write_bytes((ROOT/'python'/name).read_bytes())
            control={'cap':1,'conditioning':0,'retained':1}
            atomic_create_json(root/'config/campaign.json',{'campaign_id':'c','blocks':{'discovery':control}})
            atomic_create_json(root/'evidence/orders/discovery.json',[{'cell_id':'x'}])
            append_jsonl(ledger_path(root,'discovery'),{'record_type':'DISPATCH','cell_id':'x','attempt_id':'a'})
            platform={'billed_duration_ms':17.5,'request_id':'aws-r','memory_mb':1769}
            append_jsonl(ledger_path(root,'discovery'),{'record_type':'OUTCOME','cell_id':'x','attempt_id':'a','cohort':'retained',
                'qualification':{'benchmark_eligible':True},'platform':platform,'observation':{'legacy_v2_checkpoint_ns':45,'spec':{},'process_uuid':'p','lifecycle':'warm'}})
            out=root/'evidence/derived/discovery.jsonl';result=export_block(root,'discovery',out)
            row=json.loads(out.read_text());self.assertEqual(row['platform'],platform);self.assertEqual(row['legacy_v2_checkpoint_ns'],45)
            provenance=json.loads(out.with_suffix('.provenance.json').read_text())
            self.assertEqual(provenance['inputs'][0]['sha256'],digest(ledger_path(root,'discovery')))
            self.assertEqual({item['path'] for item in provenance['transform_sources']},{'python/controller.py','python/plan_diff.py','python/rust_debug.py','python/operations.py','python/actions.py'});self.assertEqual(len(result['artifact_paths']),3)

    def test_execute_attempt_exception_preserves_single_dispatch_and_timing(self):
        from controller import execute_attempt,CellState,ledger_path,read_records
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'campaign_id':'c','attempt_ceiling':GLOBAL_DISPATCH_CEILING,'blocks':{'readiness':{'cells':1,'cap':2,'conditioning':0,'retained':1}}}
            cell={'cell_id':'c','memory_mb':1769};state=CellState(config['blocks']['readiness']);deployment={'function_name':'owned','version':'1','package_sha256':'a'*64}
            class Client:
                calls=0
                def invoke(self,**kwargs):
                    self.calls+=1;raise RuntimeError('transport interrupted')
            client=Client()
            with patch('controller.build_request',return_value={'spec':{'memory_mb':1769}}),patch('controller.shutil.disk_usage',return_value=SimpleNamespace(free=100*1024**3)):
                with self.assertRaisesRegex(RuntimeError,'transport interrupted'):
                    execute_attempt(root,config,'readiness',cell,state,client,None,deployment)
            self.assertEqual(client.calls,1)
            rows=read_records(ledger_path(root,'readiness'));self.assertEqual(len(rows),1);self.assertEqual(rows[0]['record_type'],'DISPATCH')
            self.assertEqual(len(state.pending),1)
            folder=root/rows[0]['controller_timing_directory'];self.assertTrue((folder/'sealed.json').exists())
            events=[json.loads(line) for line in (folder/'events.jsonl').read_text().splitlines()]
            self.assertTrue(any(r['name']=='sdk_invoke' and r.get('status')=='FAILED' for r in events))

    def test_shared_admission_lock_is_nonblocking(self):
        from controller import shared_budget_lock
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with shared_budget_lock(root,{}):
                with self.assertRaisesRegex(RuntimeError,'ANOTHER_SHARED_DISPATCH'):
                    with shared_budget_lock(root,{}):pass

    def outcome(self,treatment,handler=100,query=30,failure=None):
        return {'record_type':'OUTCOME','block':'overhead','cell_id':'c-'+treatment,'attempt_id':'a-'+treatment,'cohort':'retained',
            'qualification':{'benchmark_eligible':failure is None,'query_correct':failure is None,'trace_complete':treatment=='on'},
            'observation':{'stages_ns':{'handler_ns':handler,'query_collect_ns':query},'failure':{'category':failure} if failure else None,
                'plan_parity_status':'MATCH','feature_snapshots':{'postplan':{'plan_fingerprint':{'version':'v','sha256':'a'}}},
                'trace_index':{'chunks':[],'metadata':{}}}}

    def test_full_overhead_diagnostics_keeps_failure_and_missing_cpu_null(self):
        rows=[self.outcome('off'),self.outcome('on',200,90),self.outcome('on',failure='OOM')]
        report=full_overhead_diagnostics(None,rows);cell=report['cells'][0]
        self.assertEqual(cell['metrics']['query_collect_ns']['on_over_off'],3)
        self.assertEqual(cell['failures']['on']['OOM'],1)
        self.assertIsNone(cell['metrics']['planning_end_to_collection_end_process_cpu_ns']['on_median'])
        self.assertEqual(cell['on_off_plan_parity'],'MATCH')

    def test_full_overhead_reports_physical_plan_change(self):
        a=self.outcome('off');b=self.outcome('on');b['observation']['feature_snapshots']['postplan']['plan_fingerprint']['sha256']='different'
        self.assertEqual(full_overhead_diagnostics(None,[a,b])['same_physical_plan_violations'],['c'])

    def test_internal_collector_is_common_control_not_external_layer(self):
        config={'platform_capture':{'mode':'telemetry_api_internal'},'qualification':{'preferred_median_instrumentation_overhead_fraction':.05,'preferred_p95_instrumentation_overhead_fraction':.1}}
        result=overhead_report([{'cell_id':'c','treatment':'off','handler_total_ns':100},{'cell_id':'c','treatment':'on','handler_total_ns':110}],config)
        scope=result['measurement_scope'];self.assertEqual(scope['external_extension'],'NOT_DEPLOYED')
        self.assertEqual(scope['internal_collector'],'SHARED_IN_PROCESS_CONTROL');self.assertTrue(scope['worker_resource_sampler_includes_collector_threads'])

    def test_scenario_gate_requires_executed_source_bound_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);src=root/'source.rs';src.write_text('hook');artifact=root/'actual.json';artifact.write_text('{"asserted":true}')
            receipt=root/'evidence/actions/a/terminal.json';atomic_create_json(receipt,{'status':'SUCCEEDED'})
            evidence=root/'evidence/scenarios.json';atomic_create_json(evidence,{'source_identities':[{'path':'source.rs','sha256':digest(src)}],
                'scenarios':{'compressed_pages':{'passed':True,'checks':{'actual_codec_call':True},
                    'evidence':[{'path':'actual.json','sha256':digest(artifact)}],
                    'action_receipt':{'path':str(receipt.relative_to(root)),'sha256':digest(receipt)}}}})
            self.assertTrue(scenario_coverage(root,evidence,required=['compressed_pages'])['complete'])
            src.write_text('changed hook');self.assertFalse(scenario_coverage(root,evidence,required=['compressed_pages'])['complete'])
            self.assertFalse(scenario_coverage(root,evidence,required=['plain_decode'])['complete'])

    def test_usage_rollup_uses_billed_units_and_never_reads_reserve_outcomes(self):
        from operations import usage_summary
        from controller import ledger_path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'campaign_id':'c','attempt_ceiling':GLOBAL_DISPATCH_CEILING,'aws':{'bucket':'b'},
                'blocks':{'discovery':{'cells':1,'cap':2},'reserve':{'cells':1,'cap':1}}}
            append_jsonl(ledger_path(root,'discovery'),{'record_type':'DISPATCH','attempt_id':'a'})
            append_jsonl(ledger_path(root,'discovery'),{'record_type':'OUTCOME','attempt_id':'a','observation':{'request_id':'aws-a'},
                'platform':{'request_id':'aws-a','join_complete':True,'billed_duration_ms':1500,'memory_mb':2048}})
            append_jsonl(ledger_path(root,'reserve'),{'record_type':'DISPATCH','attempt_id':'sealed'})
            append_jsonl(ledger_path(root,'reserve'),{'record_type':'OUTCOME','attempt_id':'sealed','observation':{'secret_timing':99999}})
            report=usage_summary(root,config)
            self.assertEqual(report['observed_lambda_gib_seconds'],'3.0');self.assertEqual(report['budget']['total_dispatches'],2)
            self.assertNotIn('99999',json.dumps(report));self.assertEqual(report['joined_unique_request_count'],1)

    def test_command_aliases_are_pure_explicit_sequences(self):
        self.assertEqual(resolve_command_alias(['inspect']),[['status']])
        self.assertEqual(resolve_command_alias(['freeze-model']),[['freeze']])
        self.assertEqual(resolve_command_alias(['replay','--offline','--manifest','index']),[['replay','--manifest','index']])
        steps=resolve_command_alias(['run','--until','discovery'])
        self.assertIn(['qualification'],steps);self.assertEqual(steps[-1],['platform','--block','discovery'])
        self.assertNotIn(['reserve'],steps)
        rooted=resolve_command_alias(['run','--until','readiness','--root','/tmp/campaign'])
        self.assertTrue(all(command[-2:]==['--root','/tmp/campaign'] for command in rooted))
        with self.assertRaises(ValueError):resolve_command_alias(['run','--until','everything'])

    def test_composite_archive_preserves_sealed_paths_and_actual_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'old';old.mkdir();data=old/'sealed-reserve/raw';data.parent.mkdir();data.write_bytes(b'private')
            manifest=old/'index.json';create_manifest(old,[data],manifest,integrity_only=True)
            old_audit=old/'evidence/access-audit/reserve-access.jsonl';audit_before=old_audit.read_bytes()
            result=composite_archive(root,[{'namespace':'old','root':old,'manifest':'index.json'}],root/'composite')
            self.assertEqual(old_audit.read_bytes(),audit_before)
            spec=json.loads((root/'composite/composite.json').read_text());row=next(x for x in spec['files'] if x['original_path']=='sealed-reserve/raw')
            self.assertIn('sealed-reserve',Path(row['path']).parts)
            self.assertEqual((root/row['path']).read_bytes(),b'private')
            self.assertEqual(verify_manifest(root,root/result['manifest'],integrity_only=True)['status'],'VERIFIED')


if __name__=='__main__':unittest.main()
