"""Full synthetic slice executes real ACK retirement and production cell classifier."""
from pathlib import Path
import importlib.util,json,sys,tempfile,unittest,uuid
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock,patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
supervisor=load('stress_slice_under_test',HERE/'stress_supervisor.py')
pins=json.loads((HERE/'source-reuse-pins.json').read_bytes());v5=load('stress_slice_ack',ROOT/pins['v5_path'])
import controller
from actions import atomic_create_json,append_jsonl

class FullSliceTests(unittest.TestCase):
 def run_fixture(self,scenario):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();run=root/'stress-run';progress=run/'progress.jsonl';run_id=str(uuid.uuid4())
   stop=root/'evidence/control/stop-request.json';stop.parent.mkdir(parents=True);stop.write_text('{}')
   analysis=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER;analysis.parent.mkdir(parents=True);analysis.write_bytes(b'')
   stress=controller.ledger_path(root,'stress');stress.parent.mkdir(parents=True,exist_ok=True);stress.write_bytes(b'')
   protected=root/'evidence/raw/readiness.jsonl';protected.write_bytes(b'preserved historical bytes\n')
   baseline=root/'baseline.json';baseline.write_text('{}')
   cfg={'campaign_id':'fixture','blocks':{'stress':{'cap':2,'conditioning':0,'retained':1}}}
   campaign=SimpleNamespace(campaign_lock=lambda r:nullcontext(),atomic_create_json=atomic_create_json)
   obj=object.__new__(supervisor.StressSupervisor);obj.root=root;obj.run_id=run_id;obj.run_dir=run;obj.progress_path=progress;obj.baseline_path=baseline;obj.baseline={'stop_request_sha256':supervisor.sha(stop)};obj.campaign=campaign;obj.controller=controller;obj.v5=v5
   owner=object.__new__(v5.SupervisedReadinessDriver);owner.root=root;owner.run_id=run_id;owner.progress_path=progress;owner.campaign=campaign;owner.controller=controller;obj.owner=owner
   state={'config':cfg,'counts':{'global_dispatches':100,'shared_stress_dispatches':19},'planned_cell':'fixture','order':[{'cell_id':'fixture'}],'rows':[],'analysis':[],'protected':{'evidence/raw/readiness.jsonl':supervisor.protected_file_snapshot(protected),'evidence/raw/discovery.jsonl':{'exists':False,'bytes':None}},'stress_raw':b'','analysis_raw':b''}
   obj.snapshot=lambda:state
   obj.audit=Mock();obj.audit._configure_reconciler.return_value=object();obj.audit._binding.return_value=(object(),{'fixture':True},'a'*64);obj.audit.build_plan.return_value={'fixture':'plan'};obj.audit._write_json_once=atomic_create_json;obj.audit.audit_plan.return_value={'ledger_writes_performed':0,'worker_invocations':0,'lambda_invocations':0,'fixture':True}
   client=Mock();aid=str(uuid.uuid4());sid=str(uuid.uuid4());calls=[]
   def invoke(*args):
    calls.append('single worker CLI')
    if scenario=='cache':return {'stdout':json.dumps({'result':{'state':'PAUSED_LOCAL_ARCHIVE_CACHE','new_attempts':0,'retry_allowed':False}}).encode()}
    ds={'record_type':'DISPATCH','attempt_id':aid,'cell_id':'fixture','block':'stress'}
    eligible=scenario=='success';flags={k:eligible for k in supervisor.FLAGS};flags.update(identity_complete=True,platform_join_complete=True,qualification_errors=[] if eligible else ['OOM'])
    outcome={'record_type':'OUTCOME','attempt_id':aid,'cell_id':'fixture','block':'stress','cohort':'readiness' if eligible else 'excluded','qualification':flags,'observation':{'process_uuid':'p','query_success':eligible,'correctness_success':eligible,'failure':{'category':'OOM'} if not eligible else None}}
    append_jsonl(stress,ds);append_jsonl(stress,outcome)
    if eligible:
     append_jsonl(analysis,{'record_type':'DISPATCH','attempt_id':sid});append_jsonl(analysis,{'record_type':'OUTCOME','attempt_id':sid,'session_id':sid})
    return {'stdout':b'{}'}
   owner._invoke=invoke
   with patch.object(controller,'shared_budget_lock',return_value=nullcontext()),patch.object(controller,'stop_requested',return_value=None),patch.object(controller,'session_clients',return_value=(object(),client,object(),{})),patch.object(controller,'shared_budget_summary',return_value={'total_dispatches':102 if scenario=='success' else 101,'blocks':{'stress':{'dispatches':20}}}):
    if scenario=='cache':
     with self.assertRaisesRegex(supervisor.StressGuardError,'CACHE_HOLD_NO_DISPATCH'):obj.apply()
     result=None
    else:result=obj.apply()
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertEqual(calls,['single worker CLI']);client.invoke.assert_not_called()
   self.assertEqual(protected.read_bytes(),b'preserved historical bytes\n')
   rs=controller.read_records(stress);self.assertEqual(sum(r['record_type']=='DISPATCH' for r in rs),int(scenario!='cache'));self.assertEqual(sum(r['record_type']=='OUTCOME' for r in rs),int(scenario!='cache'))
   ars=controller.read_records(analysis);self.assertEqual(sum(r['record_type']=='OUTCOME' for r in ars),int(scenario=='success'))
   if scenario=='success':obj.audit.audit_plan.assert_called_once();self.assertEqual(result['classification'],'FEASIBLE_COMPLETE')
   if scenario=='resource':obj.audit.audit_plan.assert_not_called();self.assertEqual(result['classification'],'RESOURCE_FAILURE_REVIEW_BEFORE_SECOND_ATTEMPT')
   before=stress.read_bytes()
   with self.assertRaises(FileExistsError):obj.apply()
   self.assertEqual(stress.read_bytes(),before);self.assertEqual(len(calls),1)
 def test_success_full_slice_preserves_ledgers_and_no_duplicate_terminal(self):self.run_fixture('success')
 def test_resource_failure_halts_for_review_before_second_attempt(self):self.run_fixture('resource')
 def test_zero_progress_cache_slice_retires_ack_without_charge(self):self.run_fixture('cache')

if __name__=='__main__':unittest.main()
