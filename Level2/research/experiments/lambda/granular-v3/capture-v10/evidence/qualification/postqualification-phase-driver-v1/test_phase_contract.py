from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
import copy,importlib.util,json,sys,tempfile,unittest
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'));sys.path.insert(0,str(HERE))
import phase_contract as c,phase_supervisor as s,controller,models
spec=importlib.util.spec_from_file_location('phase_synthetic_model_fixture',ROOT/'tests/test_models.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
class Contracts(unittest.TestCase):
 def test_phase_gates_and_all_protected_aliases_exist_only(self):
  self.assertTrue({'faults','platform-faults','qualification'}<=set(c.required_gates('auxiliary')))
  self.assertTrue({'auxiliary','platform-auxiliary'}<=set(c.required_gates('discovery')))
  self.assertTrue({'discovery','platform-discovery','freeze'}<=set(c.required_gates('confirmation')))
  for block,rel in [('discovery','evidence/raw/reserve.jsonl'),('confirmation','evidence/sealed-reserve/reserve.jsonl'),('auxiliary','evidence/sealed-confirmation/confirmation.jsonl')]:
   with tempfile.TemporaryDirectory() as t:
    root=Path(t);p=root/rel;p.parent.mkdir(parents=True);p.write_bytes(b'never-read')
    with patch.object(Path,'read_bytes',side_effect=AssertionError('protected bytes read')),self.assertRaises(RuntimeError):c.guard_phase_access(root,block,{})
 def test_reviewed_admission_fields_truthfully_distinguish_main_phases(self):
  for block in s.BLOCKS:
   value=json.loads((HERE/(block+'.pending.json')).read_bytes());value.update(status='ROOT_REVIEWED_POSTQUALIFICATION_BASELINE',reviewer='synthetic fixture',reviewed_phase_admission=True,main_campaign_admitted=block in ('discovery','confirmation'),required_file_pins={'fixture':'a'*64},expected_counters={k:0 for k in ('global_dispatches','shared_block_dispatches','block_dispatches','block_terminals','analysis_dispatches','analysis_terminals')})
   self.assertEqual(s.baseline(value)['block'],block)
   value['reviewed_phase_admission']=False
   with self.assertRaisesRegex(s.GuardError,'LIMIT_OR_SCOPE'):s.baseline(value)
 def test_models_origin_pin_and_path_cleanup(self):
  before=list(sys.path);self.assertIs(c.production_models(ROOT),models);self.assertEqual(sys.path,before)
  with patch.dict(sys.modules,{'models':SimpleNamespace(__file__='/tmp/foreign-models.py')}),self.assertRaisesRegex(RuntimeError,'MODULE_ORIGIN'):c.production_models(ROOT)
  self.assertEqual(sys.path,before)
 def test_missing_qualification_denies_before_model_read(self):
  campaign=SimpleNamespace(require_gate=Mock(side_effect=RuntimeError('missing gate')))
  with patch.object(c,'regular',side_effect=AssertionError('model read')),self.assertRaisesRegex(RuntimeError,'missing gate'):c.freeze_identity(ROOT,'confirmation',campaign)
 def prediction_case(self,change=None):
  bundle=models.freeze([f.row(i) for i in range(15)])
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);frozen=root/'evidence/models/frozen.json';frozen.parent.mkdir(parents=True);frozen.write_text(json.dumps(bundle));r=f.record(0,'confirmation');request={k:r[k] for k in ('campaign_id','block','cell_id','attempt_id','spec')};request['preinvoke_snapshot']=r['feature_snapshots']['preinvoke'];aid=request['attempt_id']
   receipt=models.receipt(bundle,dict(request,feature_snapshots={'preinvoke':request['preinvoke_snapshot']}));state={'frozen_model':{'path':str(frozen.relative_to(root)),'file_sha256':c.sha(frozen),'model_sha256':bundle['model_sha256']},'prediction_raw':b''}
   dispatch={'request_path':'evidence/attempts/confirmation/cell/attempt/request.json','dispatch_started_utc_ns':receipt['issued_utc_ns']+10,'prediction_receipt_sha256':receipt['receipt_sha256']}
   if change=='future':receipt['issued_utc_ns']=dispatch['dispatch_started_utc_ns']+1
   if change=='prediction':receipt['predictions_ns']['handler_ns']+=100
   if change in ('future','prediction'):receipt['receipt_sha256']=models.digest({k:v for k,v in receipt.items()if k!='receipt_sha256'});dispatch['prediction_receipt_sha256']=receipt['receipt_sha256']
   if change=='model':frozen.write_bytes(frozen.read_bytes()+b' ')
   saved=root/Path(dispatch['request_path']).with_name('prediction.json');saved.parent.mkdir(parents=True);saved.write_text(json.dumps(receipt));ledger=root/'evidence/predictions/confirmation.jsonl';ledger.parent.mkdir(parents=True);ledger.write_text(json.dumps(receipt)+'\n');before=ledger.read_bytes()
   with patch.object(c,'production_models',return_value=models):
    if change:
     with self.assertRaises(RuntimeError):c.validate_predictions(root,'confirmation',state,{aid:dispatch},{aid:{'observation':{'prediction_receipt_sha256':receipt['receipt_sha256']}}},{aid:request})
    else:
     result=c.validate_predictions(root,'confirmation',state,{aid:dispatch},{aid:{'observation':{'prediction_receipt_sha256':receipt['receipt_sha256']}}},{aid:request});self.assertFalse(result['recomputed_receipts_published']);self.assertEqual(result['count'],1)
   self.assertEqual(ledger.read_bytes(),before)
 def test_actual_synthetic_frozen_receipts_and_tampering(self):
  for change in (None,'future','prediction','model'):
   with self.subTest(change=change):self.prediction_case(change)
 def test_snapshot_actual_cellstate_pending_and_budget(self):
  for block in s.BLOCKS:
   with tempfile.TemporaryDirectory() as t:
    root=Path(t);pkg=root/'pkg';pkg.mkdir();obj=object.__new__(s.MeasurementSupervisor);obj.root=root;obj.block=block;obj.owner=SimpleNamespace(_verify_code_pins=Mock());cfg={'blocks':{'readiness':{'cap':2},block:s.BLOCKS[block]}}
    gates=c.required_gates(block);paths=['config/campaign.json','python/controller.py','python/models.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/readiness.json',f'evidence/orders/{block}.json',f'evidence/orders/{block}-storage-guard.json','pkg/phase_supervisor.py','pkg/phase_adapter.py','pkg/audit_phase_sessions.py','pkg/source-reuse-pins.json','pkg/phase_contract.py','config/workloads.json','config/auxiliary-preinvoke-catalog.json'if block=='auxiliary'else'config/preinvoke-catalog.json',*['evidence/gates/'+g+'.json'for g in gates]]
    if block=='confirmation':paths+=['evidence/models/frozen.json']
    for rel in paths:p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('{}')
    order=[{'cell_id':f'cell-{i}'}for i in range(s.BLOCKS[block]['cells'])];(root/f'evidence/orders/{block}.json').write_text(json.dumps(order));(root/'evidence/orders/readiness.json').write_text('[]');(root/('config/auxiliary-preinvoke-catalog.json'if block=='auxiliary'else'config/preinvoke-catalog.json')).write_text(json.dumps({'cells':{x['cell_id']:{}for x in order}}))
    analysis=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER;analysis.parent.mkdir(parents=True,exist_ok=True);analysis.write_bytes(b'');ledger=controller.ledger_path(root,block);ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(b'')
    pins={r:s.sha(root/r)for r in paths};counts={'global_dispatches':0,'shared_block_dispatches':0,'block_dispatches':0,'block_terminals':0,'analysis_dispatches':0,'analysis_terminals':0};obj.baseline={'required_file_pins':pins,'expected_counters':counts,'frozen_model':None,**{key:pins[rel]for rel,key in [('evidence/source/freeze.json','source_freeze_sha256'),('evidence/build/manifest.json','build_manifest_sha256'),('evidence/qualification/telemetry-allocation-x86.json','canonical_qualification_sha256')]}}
    obj.campaign=SimpleNamespace(configuration=lambda _:cfg,require_gate=Mock());budget={'total_dispatches':0,'attempt_ceiling':15584,'remaining_global':15584,'blocks':{block:{'dispatches':0,'allocation':s.ALLOCATIONS[block],'remaining':s.ALLOCATIONS[block]}}};obj.controller=c.ControllerView(controller,lambda *_:budget)
    with patch.object(s,'HERE',pkg),patch.object(s,'freeze_identity',return_value=None),patch.object(controller,'deployment_generation_cohort',return_value=None),patch.object(controller,'cell_terminal_states',return_value={str(i):{'feasibility_status':'FEASIBLE_COMPLETE'}for i in range(40)}):
     state=obj.snapshot();self.assertEqual(state['limit'],8);self.assertEqual(len(state['states']),s.BLOCKS[block]['cells']);self.assertTrue(all(isinstance(x,controller.CellState)for x in state['states'].values()))
     ledger.write_text(json.dumps({'record_type':'DISPATCH','attempt_id':'pending','cell_id':'cell-0'})+'\n')
     with self.assertRaisesRegex(s.GuardError,'PENDING_WORKER'):obj.snapshot()
     ledger.write_bytes(b'');analysis.write_text(json.dumps({'record_type':'DISPATCH','session_id':'pending'})+'\n')
     with self.assertRaisesRegex(s.GuardError,'PENDING_ANALYSIS'):obj.snapshot()
     analysis.write_bytes(b'');budget['remaining_global']=0
     with self.assertRaisesRegex(s.GuardError,'BUDGET_HEADROOM'):obj.snapshot()
     budget['remaining_global']=15584;many=[{'record_type':kind,'session_id':str(i)}for i in range(1536)for kind in ('DISPATCH','OUTCOME')];analysis.write_text(''.join(json.dumps(x)+'\n'for x in many));counts['analysis_dispatches']=counts['analysis_terminals']=1536
     with self.assertRaisesRegex(s.GuardError,'BUDGET_HEADROOM'):obj.snapshot()
if __name__=='__main__':unittest.main()
