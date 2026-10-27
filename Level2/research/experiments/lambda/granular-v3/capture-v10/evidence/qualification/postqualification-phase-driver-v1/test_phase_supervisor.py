from pathlib import Path
import importlib.util,json,sys,tempfile,unittest,uuid,copy
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch,Mock
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'));sys.path.insert(0,str(HERE))
def load(name,p):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
m=load('measurement_tested',HERE/'phase_supervisor.py');adapter=load('measurement_adapter_tested',HERE/'phase_adapter.py');audit=load('measurement_audit_tested',HERE/'audit_phase_sessions.py')
import controller,qualification
from actions import atomic_create_json,append_jsonl

def fixture(block,cell,aid,off=False):
 spec={'memory_mb':10240};request={'schema_version':3,'campaign_id':'fixture','block':block,'cell_id':cell,'attempt_id':aid,'trace_enabled':True,'mode':'auxiliary' if block=='auxiliary' else 'capture_only','spec':spec,'expected_identities':{}}
 names=['fetch_ns','input_verify_ns','table_register_ns','planning_ns','query_collect_ns','result_validate_ns','cleanup_ns'];stages={n:1 for n in names};stages['handler_ns']=7
 if block=='auxiliary':
  names=['fetch_ns','input_verify_ns','registration_ns','planning_ns','cleanup_ns','query_stream_with_sink_ns','sink_sort_finalize_ns'];stages={n:1 for n in names};stages['handler_ns']=7
 obs={'schema_version':3,'ids':{'campaign_id':'fixture','block':block,'cell_id':cell,'attempt_id':aid},'spec':spec,'identities':{},'feature_snapshots':{'postplan':{'plan_sha256':'a'*64,'physical_plan':'fixture'}},'stages_ns':stages,'outer_stage_names':names,'boundary':{'handler':'application_handler_prefix_v3'},'request_id':aid,'cleanup_success':True,'query_success':True,'correctness_success':True,'trace_complete':True,'collector_s3_audit':{'required':False},'process_uuid':'process','lifecycle':{'classification':'warm'}}
 platform={'request_id':aid,'join_complete':True,'memory_mb':10240};flags=qualification.qualify(request,obs,platform,archive_complete=True)
 return request,obs,platform,flags

class Contracts(unittest.TestCase):
 def test_pending_blocks_before_imports_or_any_action(self):
  for block in m.BLOCKS:
   p=HERE/(block+'.pending.json')
   with patch.object(m,'load',side_effect=AssertionError('no helper import')),self.assertRaisesRegex(m.GuardError,'PENDING_ROOT_REVIEW'):m.MeasurementSupervisor(ROOT,p,m.sha(p))
 def test_production_cellstate_five_successes_and_process_reset(self):
  prior=[];state=controller.CellState(m.BLOCKS['auxiliary'],cell_id='a')
  for i in range(5):
   aid=str(i);req,obs,p,q=fixture('auxiliary','a',aid);d={'record_type':'DISPATCH','block':'auxiliary','cell_id':'a','attempt_id':aid};o={**d,'record_type':'OUTCOME','qualification':q,'observation':obs,'cohort':state.cohort(obs,True)};prior.extend([d,o]);state.consume(d);state.consume(o)
  states,ds,os=m.consume_batch(controller,m.BLOCKS['auxiliary'],[{'cell_id':'a'}],[],prior,None,8)
  self.assertEqual(states['a'].retained,3);self.assertTrue(states['a'].complete)
  altered=copy.deepcopy(prior);altered[7]['observation']['process_uuid']='new'
  with self.assertRaises(ValueError):m.consume_batch(controller,m.BLOCKS['auxiliary'],[{'cell_id':'a'}],[],altered,None,8)
  with self.assertRaises(m.GuardError):m.consume_batch(controller,m.BLOCKS['auxiliary'],[{'cell_id':'a'}],[],prior,None,4)
 def test_exact_adapter_phase_operations_and_source_diff(self):
  pins=json.loads((HERE/'source-reuse-pins.json').read_bytes());self.assertEqual(m.sha(ROOT/pins['v8_path']),pins['v8_sha256']);self.assertEqual(m.sha(HERE/'phase_adapter.py'),pins['adapter_sha256'])
  fixtures=load('measurement_attr_fixtures',(ROOT/pins['v8_path']).with_name('test_action_attribution.py'))
  for block in m.BLOCKS:
   with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();
    with patch.object(fixtures.d,'DNS_ADAPTER',adapter.DNS_ADAPTER):target,args,log,docs=fixtures.AttributionTests().fixture(root,block)
    docs[1]['operation']='run-local-entrypoint-with-postresponse-fullget-retries'
    for name in ('started.json','terminal.json'):
     p=root/'evidence/actions'/('b'*32)/name;v=json.loads(p.read_bytes());v['operation']=docs[1]['operation'];p.write_text(json.dumps(v))
    raw='\n'.join(json.dumps(d) for d in docs).encode();selected,other=adapter.attribute_command_actions(root,raw,target,args,log,set(),{'a'*32,'b'*32,'c'*32});self.assertEqual(other,['c'*32]);self.assertEqual(selected[1]['operation'],block)
    with self.assertRaises(adapter.DriverError):adapter.attribute_command_actions(root,raw,target,['reserve','--limit','2'],log,set(),{'a'*32,'b'*32})
 def test_unknown_failure_never_becomes_resource_or_eligible(self):
  req,obs,platform,flags=fixture('discovery','cell','id');obs['query_success']=False;obs['failure']={'category':'UNRECOGNIZED_FAILURE'};flags['benchmark_eligible']=False
  out={'block':'discovery','qualification':flags,'observation':obs,'platform':platform}
  self.assertEqual(m.attempt_kind('discovery',req,out,qualification.qualify),'RECOVERY_REQUIRED')
  obs['failure']['category']='OOM';flags['failure_identity_complete']=True;flags['platform_join_complete']=True
  self.assertEqual(m.attempt_kind('discovery',req,out,qualification.qualify),'RESOURCE_FAILURE_RECORDED')
 def test_protected_existence_and_noop(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);before={'future':m.image(root/'future')};m.unchanged(root,before);(root/'future').write_bytes(b'')
   with self.assertRaises(m.GuardError):m.unchanged(root,before)
   obj=object.__new__(m.MeasurementSupervisor);obj.block='auxiliary';obj.snapshot=lambda:{'terminal':True};self.assertEqual(obj.apply()['status'],'MEASUREMENT_ALREADY_TERMINAL_NOOP')
 def test_phase_audit_rejects_unknown_and_supports_eight(self):
  for block in m.BLOCKS:self.assertEqual(audit.configure_phase(block),block);self.assertEqual(audit.STRESS_LEDGER_REL,'evidence/raw/'+block+'.jsonl')
  self.assertEqual(audit.MAX_SESSIONS_PER_BATCH,8)
  with self.assertRaises(audit.TerminalAuditError):audit.configure_phase('reserve')

class FullBatch(unittest.TestCase):
 def run_case(self,scenario):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();block='discovery';order=[{'cell_id':'a-off'},{'cell_id':'b-on'}];run=root/'run';stop=root/'evidence/control/stop-request.json';stop.parent.mkdir(parents=True);stop.write_text('{}');analysis=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER;analysis.parent.mkdir(parents=True);analysis.write_bytes(b'');ledger=controller.ledger_path(root,block);ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(b'');manifest=root/'baseline.json';manifest.write_text('{}')
   obj=object.__new__(m.MeasurementSupervisor);obj.root=root;obj.block=block;obj.run_dir=run;obj.run_id=str(uuid.uuid4());obj.progress_path=run/'progress.jsonl';obj.manifest=manifest;obj.manifest_sha=m.sha(manifest);obj.baseline={'required_file_pins':{},'stop_request_sha256':m.sha(stop),'scope':'DISCOVERY_ONLY'};obj.helper=adapter;obj.controller=controller;obj.qualify=qualification.qualify;obj.campaign=SimpleNamespace(campaign_lock=lambda _:nullcontext(),atomic_create_json=atomic_create_json)
   owner=object.__new__(adapter.SupervisedReadinessDriver);owner.root=root;owner.campaign=obj.campaign;owner.controller=controller;owner.run_id=obj.run_id;owner.progress_path=obj.progress_path;obj.owner=owner
   state={'terminal':False,'config':{'campaign_id':'fixture'},'counts':{'global_dispatches':100,'shared_block_dispatches':0},'limit':8,'protected':{'future.jsonl':{'exists':False,'raw':None}},'raw':b'','analysis_raw':b'','rows':[],'analysis':[],'order':order,'eligible_ids':None};obj.snapshot=lambda:state;obj.audit_sessions=Mock(return_value={'status':'MOCK_FULLGET_SEAM','worker_invocations':0})
   frozen=root/'frozen.py';frozen.write_bytes(b'original');obj.baseline['required_file_pins']={'frozen.py':m.sha(frozen)}
   if scenario.startswith('audit-'):
    def tamper_audit(*_):
     target={'audit-protected':root/'future.jsonl','audit-source':frozen,'audit-baseline':manifest}[scenario];target.write_bytes(b'changed during proof audit');return {'status':'MOCK_FULLGET_SEAM'}
    obj.audit_sessions.side_effect=tamper_audit
   calls=[]
   def invoke(*args):
    calls.append(args[-1]);states={c['cell_id']:controller.CellState(m.BLOCKS[block],cell_id=c['cell_id']) for c in order}
    if scenario in ('transport','cleanup'):
     append_jsonl(ledger,{'record_type':'DISPATCH','block':block,'cell_id':'a-off','attempt_id':'pending'});raise RuntimeError('TRANSPORT_AMBIGUITY')
    if scenario=='keyboard':raise KeyboardInterrupt('PRIMARY_KEYBOARD_INTERRUPT')
    if scenario=='cache':return {'stdout':json.dumps({'result':{'block':block,'state':'PAUSED_LOCAL_ARCHIVE_CACHE','new_attempts':0,'retry_allowed':False}}).encode()}
    for i in range(8):
     cell=next(c['cell_id'] for c in order if states[c['cell_id']].can_dispatch());aid=str(uuid.uuid4());req,obs,p,q=fixture(block,cell,aid,cell.endswith('-off'));requestpath=root/f'requests/{aid}.json';atomic_create_json(requestpath,req);d={'record_type':'DISPATCH','block':block,'cell_id':cell,'attempt_id':aid,'request_path':str(requestpath.relative_to(root)),'request_sha256':m.sha(requestpath)}
     if scenario=='correctness':obs['correctness_success']=False;q['benchmark_eligible']=False;q['query_correct']=False
     index=requestpath.parent/(aid+'-index.json');atomic_create_json(index,{'fixture':'raw attempt archive'});o={**d,'record_type':'OUTCOME','qualification':q,'observation':obs,'platform':p,'artifact_index_path':str(index.relative_to(root)),'cohort':states[cell].cohort(obs,q['benchmark_eligible'])};append_jsonl(ledger,d);append_jsonl(ledger,o);states[cell].consume(d);states[cell].consume(o)
    if scenario=='recorder':return {'stdout':json.dumps({'result':{'block':block,'state':'PAUSED_RECORDER_FAILURE','new_attempts':8}}).encode()}
    sid=str(uuid.uuid4());append_jsonl(analysis,{'record_type':'DISPATCH','attempt_id':sid});append_jsonl(analysis,{'record_type':'OUTCOME','attempt_id':sid,'session_id':sid});return {'stdout':json.dumps({'result':{'block':block,'state':'PARTIAL','new_attempts':8}}).encode()}
   owner._invoke=invoke
   if scenario=='cleanup':owner._archive_ack_under_locks=Mock(side_effect=OSError('INJECTED_ACK_ARCHIVE_ERROR'))
   with patch.object(controller,'shared_budget_lock',return_value=nullcontext()),patch.object(controller,'shared_budget_summary',return_value={'total_dispatches':109,'blocks':{block:{'dispatches':8}}}):
    if scenario=='success':
     result=obj.apply();self.assertEqual(result['new_worker_attempts'],8);self.assertEqual(set(result['kinds'].values()),{'ELIGIBLE_INSTRUMENTED'});obj.audit_sessions.assert_called_once()
    else:
     with self.assertRaises((m.GuardError,RuntimeError,KeyboardInterrupt)) as captured:obj.apply()
     if scenario=='cleanup':self.assertIn('TRANSPORT_AMBIGUITY',str(captured.exception))
     if scenario=='keyboard':self.assertIsInstance(captured.exception,KeyboardInterrupt)
     if scenario.startswith('audit-'):obj.audit_sessions.assert_called_once()
     else:obj.audit_sessions.assert_not_called()
   self.assertEqual(len(calls),1);self.assertEqual(calls[0][-2:],['--limit','8']);self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertEqual((root/'future.jsonl').exists(),scenario=='audit-protected')
   before=ledger.read_bytes()
   with self.assertRaises(FileExistsError):obj.apply()
   self.assertEqual(ledger.read_bytes(),before)
 def test_existing_unowned_ack_is_never_retired(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);ack=root/'evidence/control/stop-resumed.json';ack.parent.mkdir(parents=True);ack.write_bytes(b'other-owner')
   obj=object.__new__(m.MeasurementSupervisor);obj.root=root;obj.run_dir=root/'run';obj.snapshot=lambda:{'terminal':False};obj.owner=Mock()
   with self.assertRaisesRegex(m.GuardError,'ACK_ALREADY_PRESENT'):obj.apply()
   self.assertEqual(ack.read_bytes(),b'other-owner');obj.owner._invoke.assert_not_called();obj.owner._retire_owned_ack_after_exception.assert_not_called()
 def test_successful_eight_attempt_batch_preserves_conditioning(self):self.run_case('success')
 def test_after_audit_protected_source_and_baseline_mutations_stop(self):
  for scenario in ('audit-protected','audit-source','audit-baseline'):
   with self.subTest(scenario=scenario):self.run_case(scenario)
 def test_transport_recorder_correctness_cache_pause_no_reinvoke(self):
  for scenario in ('transport','recorder','correctness','cache','keyboard','cleanup'):
   with self.subTest(scenario=scenario):self.run_case(scenario)
if __name__=='__main__':unittest.main()
