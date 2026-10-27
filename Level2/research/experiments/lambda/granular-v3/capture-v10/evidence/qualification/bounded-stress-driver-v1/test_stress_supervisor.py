from pathlib import Path
import base64,copy,hashlib,importlib.util,json,sys,tempfile,unittest,uuid
from contextlib import nullcontext
from unittest.mock import Mock,patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'))
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
supervisor=module('stress_supervisor_tests',HERE/'stress_supervisor.py')
audit=module('stress_audit_tests',HERE/'audit_stress_sessions.py')
pins=json.loads((HERE/'source-reuse-pins.json').read_bytes())
v5=module('stress_reviewed_ack_tests',ROOT/pins['v5_path'])
import controller
from actions import atomic_create_json

def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value)+'\n')
def rows(path,values):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(''.join(json.dumps(r)+'\n' for r in values))
def outcome(aid,category=None,eligible=False):
 flags={k:eligible for k in supervisor.FLAGS};flags.update(qualification_errors=[] if eligible else ['resource failure'],identity_complete=True,platform_join_complete=True)
 return {'record_type':'OUTCOME','block':'stress','cell_id':'fixture','attempt_id':aid,'cohort':'readiness' if eligible else 'excluded','qualification':flags,'observation':{'process_uuid':'p','query_success':eligible,'correctness_success':eligible,'failure':{'category':category}}}

class ReviewedV6ReuseTests(unittest.TestCase):
 def test_pinned_v6_stress_command_attribution_ignores_unrelated_failure(self):
  self.assertEqual(supervisor.sha(ROOT/pins['v5_path']),pins['v5_sha256'])
  self.assertEqual(pins['reviewed_helper_generation'],'V6')
  fixtures=module('stress_v6_attribution_fixtures',(ROOT/pins['v5_path']).with_name('test_action_attribution.py'))
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary).resolve();fixture=fixtures.AttributionTests().fixture(root,'stress')
   target,args,log,docs=fixture
   raw=('\n'.join(json.dumps(doc) for doc in docs)).encode()
   selected,concurrent=v5.attribute_command_actions(root,raw,target,args,log,set(),{'a'*32,'b'*32,'c'*32})
   self.assertEqual({row['operation'] for row in selected},{'stress','run-local-entrypoint-with-bounded-dns-retries'})
   self.assertEqual(concurrent,['c'*32])
   with self.assertRaises(v5.DriverError):v5.attribute_command_actions(root,raw,target,['readiness','--limit','2'],log,set(),{'a'*32,'b'*32})

class PendingAndCellTests(unittest.TestCase):
 def test_actual_absent_nonreserve_ledger_stays_absent(self):
  config=json.loads((ROOT/'config/campaign.json').read_text()) if (ROOT/'config/campaign.json').is_file() else None
  candidates=[controller.ledger_path(ROOT,block) for block in ('discovery','confirmation','auxiliary')]
  absent=[p for p in candidates if not p.exists()]
  self.assertTrue(absent,'Expected future nonreserve ledger absence must be re-reviewed if campaign advanced')
  for actual in absent:
   snapshot=supervisor.protected_file_snapshot(actual)
   self.assertEqual(snapshot,{'exists':False,'bytes':None})
   supervisor.verify_protected_files(ROOT,{str(actual.relative_to(ROOT)):snapshot})
  with tempfile.TemporaryDirectory() as temporary:
   root=Path(temporary);path=root/'future.jsonl';snapshot=supervisor.protected_file_snapshot(path)
   supervisor.verify_protected_files(root,{'future.jsonl':snapshot})
   path.write_bytes(b'')
   with self.assertRaisesRegex(supervisor.StressGuardError,'EXISTENCE_CHANGED'):supervisor.verify_protected_files(root,{'future.jsonl':snapshot})
   snapshot=supervisor.protected_file_snapshot(path);path.unlink()
   with self.assertRaisesRegex(supervisor.StressGuardError,'EXISTENCE_CHANGED'):supervisor.verify_protected_files(root,{'future.jsonl':snapshot})
 def test_pending_baseline_refuses_before_import_or_ack(self):
  path=HERE/'baseline.pending.json'
  with patch.object(supervisor,'load_module',side_effect=AssertionError('must not load helpers')),self.assertRaisesRegex(supervisor.StressGuardError,'PENDING_ROOT_REVIEW'):
   supervisor.StressSupervisor(ROOT,path,supervisor.sha(path))
 def test_exact_caps_cannot_be_expanded(self):
  b=json.loads((HERE/'baseline.pending.json').read_bytes());b.update(status='ROOT_REVIEWED_STRESS_BASELINE',reviewer='fixture',required_file_pins={'fixture':'a'*64},expected_counters={k:0 for k in ('global_dispatches','shared_stress_dispatches','stress_dispatches','stress_outcomes','auditor_dispatches','auditor_outcomes')})
  supervisor.validate_baseline_manifest(b)
  for key in ('max_query_attempts','local_cell_cap','shared_stress_allocation','global_ceiling'):
   changed=copy.deepcopy(b);changed[key]+=1
   with self.subTest(key=key),self.assertRaises(supervisor.StressGuardError):supervisor.validate_baseline_manifest(changed)
 def test_actual_production_cell_state_distinguishes_one_two_and_unknown_failures(self):
  cfg={'cap':2,'conditioning':0,'retained':1};order=[{'cell_id':'fixture'}];records=[]
  for i in range(2):
   aid=str(uuid.uuid4());records+=[{'record_type':'DISPATCH','attempt_id':aid,'cell_id':'fixture','block':'stress'},outcome(aid,'OOM')]
   state=controller.cell_terminal_states(cfg,order,records)['fixture']
   actual=supervisor.classify_outcome(records[-1],state)
   self.assertEqual(actual,'RESOURCE_FAILURE_REVIEW_BEFORE_SECOND_ATTEMPT' if i==0 else 'CONFIRMED_INFEASIBLE_IN_CAPTURE')
  bad=copy.deepcopy(records);bad[-1]['observation']['failure']['category']='UNKNOWN';state=controller.cell_terminal_states(cfg,order,bad)['fixture']
  self.assertEqual(state['feasibility_status'],'UNKNOWN')
  with self.assertRaisesRegex(supervisor.StressGuardError,'NONRESOURCE_OR_UNKNOWN'):supervisor.classify_outcome(bad[-1],state)
  self.assertEqual(len(records),4)
 def test_success_finishes_after_one_attempt_and_does_not_allow_second(self):
  aid=str(uuid.uuid4());ds={'record_type':'DISPATCH','block':'stress','attempt_id':aid,'cell_id':'fixture'};o=outcome(aid,eligible=True);cfg={'cap':2,'conditioning':0,'retained':1}
  state=controller.CellState(cfg,[ds,o],cell_id='fixture');self.assertFalse(state.can_dispatch())
  terminal=controller.cell_terminal_states(cfg,[{'cell_id':'fixture'}],[ds,o])['fixture'];self.assertEqual(supervisor.classify_outcome(o,terminal),'FEASIBLE_COMPLETE')
  o['block']='readiness'
  with self.assertRaisesRegex(supervisor.StressGuardError,'SCOPE_INVALID'):supervisor.classify_outcome(o,terminal)
 def test_zero_dispatch_cache_hold_requires_unchanged_ledgers(self):
  docs=[{'result':{'state':'PAUSED_LOCAL_ARCHIVE_CACHE','new_attempts':0,'retry_allowed':False}}]
  self.assertTrue(supervisor.zero_dispatch_cache_hold(docs,0,0,True))
  for d,o,same in ((1,1,True),(0,0,False),(1,0,False)):
   with self.assertRaises(supervisor.StressGuardError):supervisor.zero_dispatch_cache_hold(docs,d,o,same)

class AckExitTests(unittest.TestCase):
 def test_reviewed_ack_cleanup_on_every_owned_exit(self):
  for scenario in ('success','action-error','oserror','interrupt','post-create-error','archive-error'):
   with self.subTest(scenario=scenario),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);batch=root/'batch-01';batch.mkdir();review=batch/'root-reviewed-batch.json';ack=root/'evidence/control/stop-resumed.json'
    owner=object.__new__(v5.SupervisedReadinessDriver);owner.root=root;owner.run_id='fixture';owner.campaign=Mock();owner.campaign.campaign_lock=lambda r:nullcontext();owner.controller=Mock();owner.controller.shared_budget_lock=lambda r,c:nullcontext()
    def create():
     write(review,{'run_id':'fixture','batch':1});owner._stress_ack_create_attempted=True
     atomic_create_json(ack,{'operation':'RESUME_AFTER_REVIEW','review_path':str(review.relative_to(root)),'review_sha256':supervisor.sha(review)})
     if scenario=='post-create-error':raise ValueError('acceptance failed')
    calls=[]
    def action():
     calls.append('one CLI')
     if scenario=='action-error':raise RuntimeError('failed')
     if scenario=='oserror':raise OSError('failed')
     if scenario=='interrupt':raise KeyboardInterrupt()
     return 'done'
    with patch.object(owner,'_archive_ack',side_effect=OSError('receipt failure')) if scenario=='archive-error' else nullcontext():
     if scenario=='success':self.assertEqual(supervisor.exercise_owned_ack(owner,batch,{},create,action),'done')
     else:
      with self.assertRaises(BaseException):supervisor.exercise_owned_ack(owner,batch,{},create,action)
    self.assertFalse(ack.exists());history=list((root/'evidence/control/history').glob('stop-resumed.json.*.json'));self.assertEqual(len(history),1)
    self.assertLessEqual(len(calls),1)
 def test_unowned_ack_created_before_our_locked_create_is_not_removed(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);batch=root/'batch-01';batch.mkdir();ack=root/'evidence/control/stop-resumed.json';owner=Mock();owner.root=root
   def create():
    write(ack,{'operation':'another owner'});raise FileExistsError('another controller won lock')
   with self.assertRaises(FileExistsError):supervisor.exercise_owned_ack(owner,batch,{},create,Mock())
   self.assertTrue(ack.exists());owner._archive_ack_under_locks.assert_not_called()

class StressWireScopeTests(unittest.TestCase):
 def build_fixture(self,root,block='stress',request_block='stress'):
  sid=str(uuid.uuid4());aid=str(uuid.uuid4());request=root/'request.json';write(request,{'attempt_id':aid,'block':request_block,'campaign_id':audit.CAMPAIGN_ID})
  evidence=root/'terminal.json';write(evidence,{'fixture':True})
  ds={'record_type':'DISPATCH','attempt_id':sid};terminal={'record_type':'OUTCOME','session_id':sid,'attempt_id':sid}
  qds={'record_type':'DISPATCH','attempt_id':aid,'block':block,'request_path':'request.json','request_sha256':supervisor.sha(request)}
  qo={'record_type':'OUTCOME','attempt_id':aid,'block':block};job={'session_id':sid,'attempt_id':aid,'job_number':0,'charge':'CONSUMED_NO_REFUND'}
  for rel,values in ((audit.SESSION_LEDGER_REL,[ds,terminal]),(audit.STRESS_LEDGER_REL,[qds,qo]),(audit.JOB_REGISTRY_REL,[job]),(audit.JOB_BUDGET_REL,[job])):rows(root/rel,values)
  return sid,aid,evidence
 def test_actual_plan_function_accepts_only_stress_and_never_changes_ledgers(self):
  self.assertEqual(audit.STRESS_LEDGER_REL,'evidence/raw/stress.jsonl')
  for block,request_block in (('stress','stress'),('readiness','stress'),('reserve','stress'),('stress','readiness')):
   with self.subTest(block=block,request_block=request_block),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();sid,aid,evidence=self.build_fixture(root,block,request_block);files={str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()}
    with patch.object(audit,'validate_auto_terminal_row',return_value=({'session_verified_job_count':1},evidence)):
     if block==request_block=='stress':self.assertEqual(audit.build_plan(root,[sid],[aid],{})['query_ids'],[aid])
     else:
      with self.assertRaises(audit.TerminalAuditError):audit.build_plan(root,[sid],[aid],{})
    self.assertEqual({str(p):p.read_bytes() for p in root.rglob('*') if p.is_file()},files)
 def test_real_wire_validator_rejects_readiness_manifest_bound_to_stress_request(self):
  reconciler=audit.load_reconciler(ROOT)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);sid=str(uuid.uuid4());aid=str(uuid.uuid4());request={'attempt_id':aid,'block':'stress','campaign_id':audit.CAMPAIGN_ID,'cell_id':'fixture','artifact_prefix':'fixture','artifact_bucket':'bucket'};write(root/'request.json',request)
   binding={'session_prefix':'sessions','bucket':'bucket','code_sha256':'a'*64,'session_runtime_source_sha256':'b'*64}
   start={'session_id':sid,'schema_version':1,'auditor_code_sha256':'a'*64,'session_source_sha256':'b'*64,'max_jobs':64}
   manifest={'audit_mode':'ANALYSIS','block':'readiness','attempt_id':aid,'campaign_id':audit.CAMPAIGN_ID,'cell_id':'fixture','artifact_prefix':'fixture','bucket':'bucket'}
   assignment={'job_number':0,'attempt_id':aid,'manifest_sha256':reconciler.sha_bytes(reconciler.canonical(manifest))}
   job={'schema_version':1,'session_id':sid,'job_number':0,'mode':'ANALYSIS','manifest':manifest}
   qds={aid:{'request_path':'request.json','request_sha256':supervisor.sha(root/'request.json')}}
   s3=Mock()
   with patch.object(reconciler,'_download_json',side_effect=[(start,{}),(job,{})]) as download:
    with self.assertRaisesRegex(reconciler.ReconciliationError,'SESSION_JOB_REQUEST_BINDING_MISMATCH'):
     reconciler._validate_successful_session(root,Mock(),binding,{'attempt_id':sid},[assignment],s3,root/'output',qds,{aid:{}},{'bytes':0})
   self.assertEqual(download.call_count,2);s3.put_object.assert_not_called()

if __name__=='__main__':unittest.main()
