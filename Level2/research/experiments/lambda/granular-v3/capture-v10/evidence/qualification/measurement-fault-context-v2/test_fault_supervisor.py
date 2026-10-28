import pathlib,sys,json,tempfile,copy,unittest,uuid
from unittest.mock import Mock,patch
from contextlib import nullcontext
HERE=pathlib.Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
import controller
from actions import atomic_create_json,append_jsonl
import fault_contract as c, fault_supervisor as f,helper_adapter, fault_case_protocol as protocol
CFG=json.loads((ROOT/'config/campaign.json').read_bytes())
HELPER=helper_adapter.load(ROOT)
def fixture(cell):
 aid=str(uuid.uuid4());req={'campaign_id':'fixture','block':'faults','attempt_id':aid,'cell_id':cell['cell_id'],'fault_case':cell['fault_case'],'spec':{k:cell[k]for k in('query','scale_factor','memory_mb','target_partitions')},'expected_identities':{'build':'frozen'},'artifact_prefix':'fixture/faults/'+aid,'artifact_bucket':'bucket'}
 obs={k:copy.deepcopy(req[k])for k in('campaign_id','block','attempt_id','cell_id','fault_case','spec')};obs.update(identities=dict(req['expected_identities']),original_identities=dict(req['expected_identities']),request_id='request',query_success=False,correctness_success=False,trace_complete=True)
 case=cell['fault_case']
 if case=='reference_hash_mismatch':obs['identities']['reference']='0'*64
 stages={'checksum_mismatch':'input_verify','input_corruption':'input_verify','storage_guard':'setup','missing_object':'s3_transfer','reference_hash_mismatch':'reference_load'}
 if case in stages:obs['failure']={'stage':stages[case],'message':'checksum mismatch storage reference hash mismatch'}
 elif case in c.PARTIAL:obs.update(query_success=True,correctness_success=True,trace_complete=False,trace_index={'failure_reasons':['TRACE_CAP'if case=='trace_cap'else'SINK_FAILED']})
 else:obs.update(query_success=True,correctness_success=False)
 q={'platform_join_complete':True,'cleanup_success':True,'benchmark_eligible':False,'qualification_errors':[]};out={'record_type':'OUTCOME','block':'faults','attempt_id':aid,'cell_id':cell['cell_id'],'observation':obs,'qualification':q};out['fault_validation']=controller.validate_fault_outcome(case,obs);return req,out
class ContractTests(unittest.TestCase):
 def test_actual_production_catalog_and_all_sixteen_predicates(self):
  cells=controller.cells(CFG,'faults');self.assertEqual(len(cells),16);self.assertEqual({x['fault_case']for x in cells},set(c.CASES))
  for cell in cells:
   req,out=fixture(cell);v=c.classify(cell,req,out,controller.validate_fault_outcome,[]);self.assertFalse(v['benchmark_sample']);self.assertEqual(v['case'],cell['fault_case'])
   wrong=copy.deepcopy(out);wrong['fault_validation']['passed']=False
   with self.assertRaises(c.FaultGuardError):c.classify(cell,req,wrong,controller.validate_fault_outcome,[])
 def test_wrong_identity_resource_unexpectederror_platform_or_eligible_rejected(self):
  cell=controller.cells(CFG,'faults')[0];req,out=fixture(cell)
  for change in('identity','resource','errors','platform','eligible','wrongcase'):
   o=copy.deepcopy(out)
   if change=='identity':o['observation']['identities']={}
   if change=='resource':o['observation']['spec']['memory_mb']=1769
   if change=='errors':o['qualification']['qualification_errors']=['TRANSPORT_AMBIGUOUS']
   if change=='platform':o['qualification']['platform_join_complete']=False
   if change=='eligible':o['qualification']['benchmark_eligible']=True
   if change=='wrongcase':o['observation']['fault_case']='not requested'
   with self.subTest(change=change),self.assertRaises(c.FaultGuardError):c.classify(cell,req,o,controller.validate_fault_outcome,[])
 def test_pending_baseline_before_any_operational_import(self):
  p=HERE/'baseline.pending.json'
  with patch.dict(sys.modules,{'campaign':None}),self.assertRaisesRegex(c.FaultGuardError,'PENDING_ROOT_REVIEW'):f.Supervisor(ROOT,p,f.sha(p))
 def test_missing_calibration_or_overhead_predecessors_fail_before_helpers(self):
  b=json.loads((HERE/'baseline.pending.json').read_bytes());b.update(status='ROOT_REVIEWED_FAULT_BASELINE',reviewer='fixture',pins={'fixture':'f'},counters={k:0 for k in('global_dispatches','shared_fault_dispatches','fault_dispatches','fault_outcomes','analysis_dispatches','analysis_outcomes')},allowed_qualification_errors=__import__('fault_case_protocol').POLICY,required_gates=sorted(f.REQUIRED_GATES))
  f.baseline(b)
  for gate in('calibration','platform-calibration','overhead','platform-overhead'):
   bad=copy.deepcopy(b);bad['required_gates'].remove(gate)
   with self.subTest(gate=gate),self.assertRaisesRegex(c.FaultGuardError,'PREDECESSOR'):f.baseline(bad)
 def test_fault_adapter_does_not_admit_readiness_or_more_than_one(self):
  for args in [['--root',str(ROOT),'readiness','--limit','1'],['--root',str(ROOT),'faults','--limit','2']]:
   with self.assertRaisesRegex(c.FaultGuardError,'ARGV_SCOPE'):HELPER.attribute_command_actions(ROOT,b'{}','python/campaign.py',args,set(),set(),set())
class AckTests(unittest.TestCase):
 def test_every_owned_exit_and_unowned_ack(self):
  for kind in('ok','exception','timeout','interrupt','ambiguous','createerror','archiveerror'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as tmp:
    root=pathlib.Path(tmp).resolve();batch=root/'batch';batch.mkdir();ack=root/'evidence/control/stop-resumed.json';owner=object.__new__(HELPER.SupervisedReadinessDriver);owner.root=root;owner.run_id='fixture';owner.campaign=Mock();owner.campaign.campaign_lock=lambda r:nullcontext();owner.controller=Mock();owner.controller.shared_budget_lock=lambda r,c:nullcontext()
    def create():
     rp=batch/'root-reviewed-batch.json';atomic_create_json(rp,{'run_id':'fixture','batch':1});owner._fault_ack_create_attempted=True;atomic_create_json(ack,{'review_path':str(rp.relative_to(root)),'review_sha256':f.sha(rp)})
     if kind=='createerror':raise RuntimeError('postcreate')
    def action():
     if kind=='ok'or kind=='archiveerror':return 'done'
     if kind=='timeout':raise TimeoutError('overtime')
     if kind=='interrupt':raise KeyboardInterrupt()
     raise RuntimeError(kind)
    with patch.object(owner,'_archive_ack',side_effect=OSError('archive'))if kind=='archiveerror'else nullcontext():
     if kind=='ok':self.assertEqual(f.owned_interval(owner,batch,{},create,action),'done')
     else:
      with self.assertRaises(BaseException):f.owned_interval(owner,batch,{},create,action)
    self.assertFalse(ack.exists())
  with tempfile.TemporaryDirectory()as tmp:
   owner=Mock();owner.root=pathlib.Path(tmp);ack=owner.root/'evidence/control/stop-resumed.json';ack.parent.mkdir(parents=True);ack.write_text('{}')
   with self.assertRaises(c.FaultGuardError):f.owned_interval(owner,owner.root,{},Mock(),Mock())
   self.assertTrue(ack.exists())
class FullSliceTests(unittest.TestCase):
 def run_case(self,case,scenario='ok'):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();cell=next(x for x in controller.cells(CFG,'faults')if x['fault_case']==case);req,out=fixture(cell);fp=controller.ledger_path(root,'faults');fp.parent.mkdir(parents=True);fp.write_bytes(b'');ap=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER;ap.parent.mkdir(parents=True);ap.write_bytes(b'');stop=root/'evidence/control/stop-request.json';stop.parent.mkdir(parents=True);stop.write_text('{}');rp=root/'request.json';rp.write_text(json.dumps(req));bp=root/'baseline.json';bp.write_text('{}')
   obj=object.__new__(f.Supervisor);obj.root=root;obj.run_id='fixture';obj.run_dir=root/'run';obj.path=bp;obj.baseline_sha=f.sha(bp);obj.base={'pins':{},'allowed_qualification_errors':__import__('fault_case_protocol').POLICY};obj.controller=controller;obj.budget=lambda root,cfg:controller.shared_budget_summary(root,cfg);obj.client=Mock();obj.client.validate_auditor_binding.return_value={};obj.campaign=Mock();obj.campaign.campaign_lock=lambda r:nullcontext();obj.campaign.atomic_create_json=atomic_create_json
   owner=object.__new__(HELPER.SupervisedReadinessDriver);owner.root=root;owner.run_id='fixture';owner.progress_path=obj.run_dir/'progress.jsonl';owner.campaign=obj.campaign;owner.controller=controller;obj.owner=owner
   state={'cfg':{'campaign_id':'fixture'},'counts':{'global_dispatches':100,'shared_fault_dispatches':0},'planned':cell,'rows':[],'analysis':[],'protected':{'evidence/raw/discovery.jsonl':{'exists':False,'bytes':None}},'fault_raw':b'','analysis_raw':b''};obj.snapshot=lambda:state;sid=str(uuid.uuid4());aid=req['attempt_id'];calls=[]
   def invoke(*args):
    calls.append(1)
    append_jsonl(fp,{'record_type':'DISPATCH','attempt_id':aid,'block':'faults','cell_id':cell['cell_id'],'request_path':'request.json','request_sha256':f.sha(rp)})
    if scenario=='ambiguous':raise RuntimeError('transport ambiguous after charged dispatch')
    if scenario=='mismatch':out['fault_validation']['passed']=False
    append_jsonl(fp,out)
    append_jsonl(ap,{'record_type':'DISPATCH','attempt_id':sid});append_jsonl(ap,{'record_type':'OUTCOME','attempt_id':sid,'session_id':sid})
    return {'stdout':b'{}'}
   owner._invoke=invoke;jobs=[{'session_id':sid,'attempt_id':aid}];orig_read=controller.read_records
   def read(p):return jobs if str(p).endswith(('job-registry.jsonl','job-budget.jsonl'))else orig_read(p)
   with patch.object(controller,'shared_budget_lock',return_value=nullcontext()),patch.object(controller,'stop_requested',return_value=None),patch.object(controller,'read_records',side_effect=read),patch.object(controller,'shared_budget_summary',return_value={'total_dispatches':102,'blocks':{'faults':{'dispatches':1}}}),patch.object(controller,'session_clients',return_value=(None,None,Mock(),{})),patch.object(controller,'load_archive_auditor_policy',return_value={'binding':{}}),patch('fault_archive.audit',return_value={'bytes':1,'ledger_writes':0})as audit,patch.object(protocol,'classify',side_effect=lambda case,cell,request,outcome,validator,*args: c.classify(cell,request,outcome,validator,[])):
    if scenario=='ok':self.assertEqual(obj.apply()['verdict']['case'],case);audit.assert_called_once()
    else:
     with self.assertRaises(BaseException):obj.apply()
     if scenario=='ambiguous':audit.assert_not_called()
     else:audit.assert_called_once()
   self.assertEqual(len(calls),1);self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertFalse((root/'evidence/raw/discovery.jsonl').exists())
   self.assertEqual(len(orig_read(fp)),1 if scenario=='ambiguous' else 2)
   with self.assertRaises(FileExistsError):obj.apply()
   self.assertEqual(len(calls),1)
 def test_correctness_mismatch_is_expected_fault(self):self.run_case('incorrect_reference')
 def test_trace_cap_preserves_partial_semantics(self):self.run_case('trace_cap')
 def test_sink_failure_preserves_partial_semantics(self):self.run_case('collector_sink_failure')
 def test_wrong_fault_stops_after_one(self):self.run_case('checksum_mismatch','mismatch')
 def test_ambiguous_transport_never_retries(self):self.run_case('missing_object','ambiguous')
if __name__=='__main__':unittest.main()
