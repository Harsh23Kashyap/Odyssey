import contextlib,copy,hashlib,importlib.util,json,pathlib,sys,tempfile,types,unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'))
import controller as actual_controller
s=importlib.util.spec_from_file_location('pending_measurement_builder',HERE/'prepare_measurement_baseline.py');b=importlib.util.module_from_spec(s);s.loader.exec_module(b)
s=importlib.util.spec_from_file_location('actual_measurement_supervisor',b.PACKAGE/'measurement_supervisor.py');supervisor=importlib.util.module_from_spec(s);s.loader.exec_module(supervisor)
def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
class BuilderTests(unittest.TestCase):
 def fixture(self,root,block):
  package=root/'package';package.mkdir();cfg={'blocks':{'readiness':{'cells':40,'cap':2,'conditioning':0,'retained':1},'stress':{'cells':16,'cap':2,'conditioning':0,'retained':1},'reserve':{},**copy.deepcopy(supervisor.BLOCKS)}}
  write(root/'config/campaign.json',cfg)
  (root/'evidence').mkdir(exist_ok=True);(root/'evidence/analysis.jsonl').write_bytes(b'')
  for rel in ('python/controller.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/control/stop-request.json',b.BUDGET_REL,b.CONTRACT_REL):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
  gates=b.GATES+(('calibration','platform-calibration')if block=='overhead'else())
  for name in gates:write(root/'evidence/gates'/(name+'.json'),{})
  write(root/'evidence/orders/readiness.json',[{'cell_id':'r'+str(i)}for i in range(40)])
  write(root/f'evidence/orders/{block}.json',[{'cell_id':'c'+str(i)}for i in range(supervisor.BLOCKS[block]['cells'])])
  write(root/f'evidence/orders/{block}-storage-guard.json',{})
  for name in ('measurement_supervisor.py','measurement_adapter.py','audit_measurement_sessions.py','source-reuse-pins.json'):(package/name).write_text('{}')
  template={'status':'PENDING_ROOT_REVIEW','reviewer':None,'block':block,'scope':block.upper()+'_ONLY','max_query_attempts':8,'max_new_sessions':8,'shared_block_allocation':supervisor.ALLOCATIONS[block],'global_ceiling':15584,'auditor_session_ceiling':1536,'main_campaign_admitted':False,'reserve_access':False,'required_readiness_cells':40,'expected_counters':None,'required_file_pins':None}
  write(package/(block+'.pending.json'),template)
  code=root/'builder.py';code.write_text('synthetic builder fixture')
  requested=[];budget_calls=[];summary={'total_dispatches':100,'attempt_ceiling':15584,'remaining_global':1000,'blocks':{block:{'dispatches':3,'allocation':supervisor.ALLOCATIONS[block],'remaining':1000}}}
  def records(path):
   if 'sealed-reserve'in pathlib.Path(path).parts:raise AssertionError('reserve was read')
   return actual_controller.read_records(path)
  def budget(*args):budget_calls.append(True);return summary
  ctr=types.SimpleNamespace(CellState=actual_controller.CellState,ledger_path=actual_controller.ledger_path,read_records=records,ARCHIVE_AUDITOR_SESSION_LEDGER='evidence/analysis.jsonl',shared_budget_summary=budget,deployment_generation_cohort=lambda *a,**kw:None,cell_terminal_states=lambda *a,**kw:{str(i):{'feasibility_status':'FEASIBLE_COMPLETE'}for i in range(40)})
  camp=types.SimpleNamespace(configuration=lambda root:cfg,require_gate=lambda root,name:requested.append(name),gate_is_current=lambda root,name:True)
  owner=types.SimpleNamespace(_verify_code_pins=lambda:None)
  return package,cfg,camp,ctr,owner,summary,requested,budget_calls,code
 def test_actual_snapshot_both_phases_finite_catalog_and_pending_no_approval(self):
  for block in b.BLOCKS:
   with self.subTest(block=block),tempfile.TemporaryDirectory()as tmp:
    root=pathlib.Path(tmp).resolve();package,cfg,camp,ctr,owner,summary,requested,calls,code=self.fixture(root,block)
    with patch.object(b,'PACKAGE',package),patch.object(b,'__file__',str(code)),patch.object(b,'CONTEXT_SHA',b.sha(root/'evidence/qualification/telemetry-allocation-x86.json')),patch.object(supervisor,'HERE',package):
     value=b.collect(root,block,cfg,camp,ctr,supervisor,owner)
    self.assertEqual(value['status'],'PENDING_ROOT_REVIEW');self.assertIsNone(value['reviewer']);self.assertEqual(value['preparation']['attempt_allowance'],8);self.assertFalse(value['preparation']['ack_created']);self.assertEqual(value['max_query_attempts'],8);self.assertEqual(value['shared_block_allocation'],supervisor.ALLOCATIONS[block]);self.assertIn('platform-stress',requested)
    self.assertEqual(('platform-calibration'in requested),block=='overhead');self.assertFalse((root/'evidence/control/stop-resumed.json').exists());self.assertEqual(value['expected_counters']['global_dispatches'],100)
 def test_prepare_wires_real_measurement_snapshot_for_both_blocks(self):
  for block in b.BLOCKS:
   with self.subTest(block=block),tempfile.TemporaryDirectory()as tmp:
    root=pathlib.Path(tmp).resolve();package,cfg,camp,ctr,owner,summary,requested,calls,code=self.fixture(root,block)
    write(package/'candidate-identities.json',{'files':{}})
    camp.__file__=str(root/'python/campaign.py');ctr.__file__=str(root/'python/controller.py')
    camp.campaign_lock=lambda *a:contextlib.nullcontext();ctr.shared_budget_lock=lambda *a:contextlib.nullcontext()
    loaded=[];pin_calls=[]
    real_helper=b.load('real_measurement_prepare_owner',b.PACKAGE/'measurement_adapter.py')
    def checked_owner(obj):
     self.assertIs(type(obj),real_helper.SupervisedReadinessDriver)
     self.assertIs(obj.campaign,camp);self.assertIs(obj.controller,ctr);self.assertEqual(obj.root,root)
     pin_calls.append(True)
    def loader(name,path):
     loaded.append(pathlib.Path(path).name)
     if pathlib.Path(path).name=='budget_adapter.py':return types.SimpleNamespace(load=lambda c:ctr.shared_budget_summary)
     if pathlib.Path(path).name=='measurement_supervisor.py':return supervisor
     if pathlib.Path(path).name=='measurement_adapter.py':return real_helper
     raise AssertionError('unexpected prepare dependency: '+str(path))
    with patch.object(b,'PACKAGE',package),patch.object(b,'__file__',str(code)),patch.object(b,'INDEX_SHA',b.sha(package/'candidate-identities.json')),patch.object(b,'CONTEXT_SHA',b.sha(root/'evidence/qualification/telemetry-allocation-x86.json')),patch.object(b,'BUDGET_SHA',b.sha(root/b.BUDGET_REL)),patch.object(b,'CONTRACT_SHA',b.sha(root/b.CONTRACT_REL)),patch.object(b,'load',side_effect=loader),patch.object(supervisor,'HERE',package),patch.object(real_helper.SupervisedReadinessDriver,'_verify_code_pins',autospec=True,side_effect=checked_owner),patch.dict(sys.modules,{'campaign':camp,'controller':ctr}):
     value=b.prepare(root,block)
    self.assertEqual(loaded,['budget_adapter.py','measurement_supervisor.py','measurement_adapter.py'])
    self.assertEqual(pin_calls,[True,True]);self.assertEqual(value['block'],block);self.assertEqual(value['preparation']['attempt_allowance'],8);self.assertEqual(value['status'],'PENDING_ROOT_REVIEW')
    self.assertEqual(('platform-calibration'in requested),block=='overhead');self.assertFalse((root/'evidence/control/stop-resumed.json').exists())

 def test_real_measurement_owner_keeps_recovery_proof_and_query_coverage_guards(self):
  helper=b.load('actual_v17_measurement_codepin_review',b.PACKAGE/'measurement_adapter.py')
  owner=object.__new__(helper.SupervisedReadinessDriver)
  owner.root=ROOT;owner.controller=actual_controller;owner.qualification_sha=helper.QUALIFICATION_SHA256
  owner._verify_code_pins()
  with patch.object(helper,'V7_ACCEPTED_BATCH_PROOF_SHA256','0'*64):
   with self.assertRaisesRegex(RuntimeError,'SOURCE_PIN_CHANGED'):owner._verify_code_pins()
  with patch.object(helper,'RECOVERED_SESSION_EVIDENCE_SHA256','0'*64):
   with self.assertRaisesRegex(RuntimeError,'SOURCE_PIN_CHANGED|EVIDENCE_BINDING_CHANGED'):owner._verify_code_pins()
  with patch.object(helper,'validate_nonreserve_session',return_value=set())as strict:
   with self.assertRaisesRegex(RuntimeError,'RECOVERED_SESSION_QUERY_COVERAGE_CHANGED'):owner._verify_code_pins()
   self.assertEqual(strict.call_count,1)

 def test_missing_or_stale_predecessor_stops_before_budget(self):
  for block,missing in (('calibration','platform-stress'),('overhead','platform-calibration')):
   with self.subTest(block=block),tempfile.TemporaryDirectory()as tmp:
    root=pathlib.Path(tmp).resolve();package,cfg,camp,ctr,owner,summary,requested,calls,code=self.fixture(root,block)
    camp.gate_is_current=lambda root,name:name!=missing
    with self.assertRaisesRegex(RuntimeError,'GATE_NOT_CURRENT:'+missing):b.collect(root,block,cfg,camp,ctr,supervisor,owner)
    self.assertFalse(calls)
 def test_actual_snapshot_rejects_budget_exhaustion_and_catalog_change(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();package,cfg,camp,ctr,owner,summary,requested,calls,code=self.fixture(root,'calibration');summary['remaining_global']=0
   with patch.object(b,'PACKAGE',package),patch.object(b,'__file__',str(code)),patch.object(b,'CONTEXT_SHA',b.sha(root/'evidence/qualification/telemetry-allocation-x86.json')),patch.object(supervisor,'HERE',package):
    with self.assertRaisesRegex(RuntimeError,'BUDGET_HEADROOM_UNAVAILABLE'):b.collect(root,'calibration',cfg,camp,ctr,supervisor,owner)
   cfg['blocks']['calibration']['cap']=9
   with self.assertRaisesRegex(RuntimeError,'FROZEN_MEASUREMENT_DEFINITION_CHANGED'):b.collect(root,'calibration',cfg,camp,ctr,supervisor,owner)
 def test_actual_snapshot_rejects_pending_target_without_publishing_or_ack(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();package,cfg,camp,ctr,owner,summary,requested,calls,code=self.fixture(root,'calibration')
   path=actual_controller.ledger_path(root,'calibration');path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps({'record_type':'DISPATCH','block':'calibration','cell_id':'c0','attempt_id':'pending'})+'\n')
   with patch.object(b,'PACKAGE',package),patch.object(b,'__file__',str(code)),patch.object(b,'CONTEXT_SHA',b.sha(root/'evidence/qualification/telemetry-allocation-x86.json')),patch.object(supervisor,'HERE',package):
    with self.assertRaisesRegex(RuntimeError,'PENDING_WORKER:calibration'):b.collect(root,'calibration',cfg,camp,ctr,supervisor,owner)
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists())

 def test_reserve_related_and_broken_symlink_stop_without_read(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();cfg={'related_campaign_roots':['related']};b.reserve_absent(root,cfg);p=root/'related/evidence/sealed-reserve/reserve.jsonl';p.parent.mkdir(parents=True);p.write_bytes(b'do not read')
   with patch.object(pathlib.Path,'read_bytes',side_effect=AssertionError('protected read')):
    with self.assertRaisesRegex(RuntimeError,'RESERVE_LEDGER_EXISTS'):b.reserve_absent(root,cfg)
   p.unlink();p.symlink_to(root/'missing')
   with self.assertRaisesRegex(RuntimeError,'RESERVE_LEDGER_EXISTS'):b.reserve_absent(root,cfg)
 def test_publish_external_pending_only_and_no_existing_file_overwrite(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();out=root/'builder';out.mkdir();active=root/'active';active.mkdir();value={'status':'PENDING_ROOT_REVIEW','reviewer':None,'block':'calibration','expected_counters':{},'preparation':{'attempt_allowance':8}}
   with patch.object(b,'HERE',out),patch.object(b,'PACKAGE',active):
    result=b.publish(root,out/'pending.json',value);self.assertFalse(result['baseline_admitted']);self.assertFalse(any(active.iterdir()))
    with self.assertRaises(RuntimeError):b.publish(root,out/'pending.json',value)
    with self.assertRaises(RuntimeError):b.publish(root,active/'pending.json',value)
    with self.assertRaisesRegex(RuntimeError,'CANNOT_APPROVE'):b.publish(root,out/'reviewed.json',{**value,'status':'ROOT_REVIEWED_MEASUREMENT_BASELINE'})
 def test_bad_package_or_block_fails_before_production_import(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=pathlib.Path(tmp).resolve();package=root/'package';package.mkdir();write(package/'candidate-identities.json',{})
   with patch.object(b,'PACKAGE',package):
    with self.assertRaisesRegex(RuntimeError,'MEASUREMENT_BLOCK_NOT_ALLOWED'):b.prepare(root,'reserve')
    original=__import__;seen=[]
    def denied(name,*a,**kw):
     if name in ('campaign','controller','boto3'):seen.append(name);raise AssertionError('early production import')
     return original(name,*a,**kw)
    with patch('builtins.__import__',side_effect=denied),self.assertRaisesRegex(RuntimeError,'INDEX_CHANGED'):b.prepare(root,'calibration')
    self.assertEqual(seen,[])
if __name__=='__main__':unittest.main()
