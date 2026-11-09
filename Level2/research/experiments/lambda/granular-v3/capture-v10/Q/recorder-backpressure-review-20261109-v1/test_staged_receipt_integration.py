"""No-cloud tests of the staged immutable receipt loader and capped loop."""
import copy,hashlib,importlib.util,json,sys,tempfile,unittest
from contextlib import ExitStack
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch,Mock
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];sys.path.insert(0,str(CAP/'python'));sys.path.insert(0,str(CAP/'tests'))
spec=importlib.util.spec_from_file_location('controller',OUT/'staged/python/controller.py');m=importlib.util.module_from_spec(spec);sys.modules['controller']=m;spec.loader.exec_module(m)
from test_recorder_fail_stop import RecorderFailStopTests
AID='2f495869-014d-4cc3-a224-35f142190820'
class ReceiptLoaderTests(unittest.TestCase):
 def fixture(self,root):
  rows={};raws={}
  for line in (CAP/'evidence/raw/overhead.jsonl').read_bytes().splitlines():
   r=m._recorder_review_strict_json(line)
   if r.get('attempt_id')==AID and r.get('record_type') in ['DISPATCH','OUTCOME']:rows[r['record_type']]=r;raws[r['record_type']]=line
  outcome=rows['OUTCOME'];base=Path(outcome['artifact_index_path']).parent
  for name in ['request.json','artifact-index.json','helper-capture-join.json','trace-auditor-receipt.json']:
   target=root/base/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((CAP/base/name).read_bytes())
  (root/'config').mkdir();(root/'config/campaign.json').write_bytes((CAP/'config/campaign.json').read_bytes());config=json.loads((root/'config/campaign.json').read_text());(root/'evidence/source').mkdir(parents=True);(root/'evidence/source/freeze.json').write_text('{"fixture":true}\n')
  ledger=m.ledger_path(root,'overhead');ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(raws['DISPATCH']+b'\n'+raws['OUTCOME']+b'\n')
  proof_path='evidence/reviews/partial-proof.json';dest=root/proof_path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((OUT/'archive-check-result.json').read_bytes())
  paths={'request':str(base/'request.json'),'artifact_index':str(base/'artifact-index.json'),'helper':str(base/'helper-capture-join.json'),'auditor':str(base/'trace-auditor-receipt.json'),'preservation':proof_path}
  refs={k:{'path':v,'bytes':(root/v).stat().st_size,'sha256':m.digest(root/v)} for k,v in paths.items()};assessment=json.loads((OUT/'candidate-real-assessment-v3.json').read_text());r={'schema_version':1,'status':'ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS','decision':'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS','attempt_id':AID,'block':'overhead','cell_id':outcome['cell_id'],'campaign_id':config['campaign_id'],'reviewed_by':['fixture engineer','fixture independent reviewer'],'reviewed_utc':'2026-11-09T16:00:00+00:00','rationale':'Fixture verifies exact settled incomplete capture; no dispatch authorization claimed.','config_sha256':m.digest(root/'config/campaign.json'),'source_freeze_sha256':m.digest(root/'evidence/source/freeze.json'),'controller_sha256':m.digest(Path(m.__file__)),'evidence_refs':refs,'raw_evidence_sha256':assessment['raw_evidence_sha256']}
  for key in ['trace_promoted','budget_refunded','caps_changed','cell_declared_infeasible','automatic_future_recovery']:r[key]=False
  path=root/f'evidence/reviews/recorder-capacity-loss/{AID}.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(r));return config,outcome,r,path,ledger
 def test_exact_receipt_acknowledges_but_does_not_mutate(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);before=ledger.read_bytes();self.assertTrue(m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[]));self.assertEqual(before,ledger.read_bytes());self.assertFalse(o['qualification']['benchmark_eligible']);self.assertEqual(o['cohort'],'excluded')
 def test_no_receipt_is_not_acknowledged(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);p.unlink();self.assertFalse(m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[]))
 def test_invalid_review_fields_fail_closed(self):
  for key,value in [('schema_version',True),('reviewed_utc','not-a-timestamp'),('status','APPROVED'),('source_freeze_sha256','0'*64),('config_sha256','0'*64),('controller_sha256','0'*64),('reviewed_by',['single']),('trace_promoted',True),('caps_changed',True),('attempt_id','other'),('cell_id','other')]:
   with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);r[key]=value;p.write_text(json.dumps(r))
    with self.assertRaises(ValueError):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_duplicate_settlement_is_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root)
   with ledger.open('ab') as f:f.write(ledger.read_bytes().splitlines()[1]+b'\n')
   with self.assertRaisesRegex(ValueError,'UNIQUE_SETTLED_PAIR'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_changed_proof_or_missing_artifact_is_rejected(self):
  for mode in ['proof','missing','symlink']:
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);target=root/r['evidence_refs']['preservation']['path']
    if mode=='proof':target.write_text('{}')
    elif mode=='missing':target.unlink()
    else:other=root/'copied-proof.json';other.write_bytes(target.read_bytes());target.unlink();target.symlink_to(other)
    with self.assertRaises(ValueError):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_reserve_receipt_is_never_read(self):
  with tempfile.TemporaryDirectory() as tmp:self.assertFalse(m.reviewed_recorder_capacity_loss(Path(tmp),{},'reserve',{},[]))
 def test_dispatch_request_path_and_hash_are_bound(self):
  for mode in ['path','hash']:
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);lines=ledger.read_bytes().splitlines();d=json.loads(lines[0]);d['request_path' if mode=='path' else 'request_sha256']='wrong';lines[0]=json.dumps(d).encode();ledger.write_bytes(b'\n'.join(lines)+b'\n');r['raw_evidence_sha256']['dispatch']=hashlib.sha256(lines[0]).hexdigest();p.write_text(json.dumps(r))
    with self.assertRaisesRegex(ValueError,'DISPATCH_REQUEST_BINDING'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_settlement_order_is_bound(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);lines=ledger.read_bytes().splitlines();ledger.write_bytes(lines[1]+b'\n'+lines[0]+b'\n')
   with self.assertRaisesRegex(ValueError,'SETTLEMENT_ORDER'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_preservation_summaries_must_match_inventory(self):
  for key in ['total_bytes','trace_chunks']:
   with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);target=root/r['evidence_refs']['preservation']['path'];proof=json.loads(target.read_text());proof[key]+=1;target.write_text(json.dumps(proof));r['evidence_refs']['preservation'].update(bytes=target.stat().st_size,sha256=m.digest(target));r['raw_evidence_sha256']['preservation']=m.digest(target);p.write_text(json.dumps(r))
    with self.assertRaisesRegex(ValueError,'PROOF_'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_run_block_uses_real_receipt_then_charges_new_attempt(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,old,review,receipt,ledger=self.fixture(root);dispatch=json.loads(ledger.read_bytes().splitlines()[0]);cell={'cell_id':old['cell_id'],'query':'Q1','scale_factor':5,'memory_mb':10240,'target_partitions':1,'treatment':'on'};guards={'allowance_bytes':{},'default_bytes':64*1024**2,'semantics':'fixture'};orders=root/'evidence/orders';orders.mkdir(parents=True);(orders/'overhead.json').write_text(json.dumps([cell]));(orders/'overhead-storage-guard.json').write_text(json.dumps(guards));generation=SimpleNamespace(function_prefix='fixture');row={'memory_mb':10240,'function_name':dispatch['deployment_identity']['function_name'],'version':'1','package_sha256':dispatch['deployment_identity']['package_sha256'],'telemetry_layer_arn':None,'telemetry_layer_sha256':None};new=RecorderFailStopTests().outcome(block='overhead',failed=False);new.update(attempt_id='next-budgeted',cell_id=cell['cell_id'],cohort='conditioning');new['qualification']['benchmark_eligible']=True;new['observation'].update(process_uuid='warm-fixture',lifecycle='warm')
   def settle(root,config,block,cell,state,*args,**kwargs):
    d=copy.deepcopy(dispatch);d['attempt_id']=new['attempt_id']
    for record in [d,new]:m.append_jsonl(m.ledger_path(root,block),record);state.consume(record)
    return new
   original=ledger.read_bytes()
   with ExitStack() as stack:
    for name,value in [('verify_sources',None),('build_artifact_path',root/'fixture-worker.zip'),('resolve_operation_generation',(generation,None)),('select_current_generation_auditor_mode',None),('deployment_generation_cohort',None),('session_clients',(None,Mock(),None,None)),('validate_function',None),('function_config',{}),('storage_guard_catalog',guards),('create_archive_auditor_client',None),('shared_dispatch_count',1),('assert_dispatch_budget',{'total_dispatches':1}),('stop_requested',None)]:stack.enter_context(patch('controller.'+name,return_value=value))
    stack.enter_context(patch('deployment_generation.load_generation_index',return_value={'functions':[row]}));stack.enter_context(patch('remote_archive.enabled',return_value=False));loader=stack.enter_context(patch('controller.reviewed_recorder_capacity_loss',wraps=m.reviewed_recorder_capacity_loss));execute=stack.enter_context(patch('controller.execute_attempt',side_effect=settle));result=m.run_block(root,config,'overhead',limit=1)
    self.assertEqual(loader.call_count,1);self.assertEqual(execute.call_count,1)
   self.assertEqual(result['new_attempts'],1);self.assertTrue(ledger.read_bytes().startswith(original));state=m.CellState(config['blocks']['overhead'],m.read_records(ledger));self.assertEqual(len(state.dispatches),2);self.assertEqual(state.conditioned,1);self.assertEqual(state.retained,0)

class LoopBudgetTests(unittest.TestCase):
 def test_acknowledged_failure_does_not_refund_exhausted_cell(self):
  h=RecorderFailStopTests();
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=1);old=h.outcome();h.append_settled(root,'readiness',old);before=m.ledger_path(root,'readiness').read_bytes()
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True):result,calls=h.run_mocked(root,config,'readiness',guards,lambda *a:None)
   self.assertEqual(calls,0);self.assertEqual(result['new_attempts'],0);self.assertEqual(before,m.ledger_path(root,'readiness').read_bytes())
 def test_reviewed_history_does_not_auto_acknowledge_new_loss(self):
  h=RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);old=h.outcome();h.append_settled(root,'readiness',old);new=copy.deepcopy(old);new['attempt_id']='new-loss'
   def settle(root,config,block,cell,state,*args):return h.append_settled(root,block,new,state)
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True) as reviewed:result,calls=h.run_mocked(root,config,'readiness',guards,settle)
   self.assertEqual(calls,1);self.assertEqual(reviewed.call_count,1);self.assertEqual(result['state'],'PAUSED_RECORDER_FAILURE');self.assertEqual(result['recorder_failure']['attempt_id'],'new-loss');self.assertEqual(len(m.CellState(config['blocks']['readiness'],m.read_records(m.ledger_path(root,'readiness'))).dispatches),2)
 def test_review_allows_only_next_normally_charged_success(self):
  h=RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=2);old=h.outcome();h.append_settled(root,'readiness',old);new=h.outcome(failed=False);new['attempt_id']='new-success';new['cohort']='retained';new['qualification']['benchmark_eligible']=True;new['observation']['process_uuid']='fixture-warm';new['observation']['lifecycle']='warm'
   def settle(root,config,block,cell,state,*args):return h.append_settled(root,block,new,state)
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True):result,calls=h.run_mocked(root,config,'readiness',guards,settle,limit=1)
   rows=m.read_records(m.ledger_path(root,'readiness'));state=m.CellState(config['blocks']['readiness'],rows);self.assertEqual(calls,1);self.assertEqual(len(state.dispatches),2);self.assertEqual(state.retained,1);self.assertEqual(rows[1],old)
 def test_ordinary_budget_rejection_still_prevents_dispatch(self):
  h=RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);h.append_settled(root,'readiness',h.outcome())
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True),patch('controller.verify_sources'),patch('controller.session_clients',return_value=(None,Mock(),None,None)),patch('controller.validate_function'),patch('controller.function_config',return_value={}),patch('controller.storage_guard_catalog',return_value=guards),patch('controller.stop_requested',return_value=None),patch('controller.shared_dispatch_count',return_value=0),patch('controller.assert_dispatch_budget',side_effect=RuntimeError('GLOBAL_BUDGET_BLOCKED')) as budget,patch('controller.execute_attempt') as execute:
    with self.assertRaisesRegex(RuntimeError,'GLOBAL_BUDGET_BLOCKED'):m.run_block(root,config,'readiness')
    budget.assert_called_once();execute.assert_not_called()
 def test_unresolved_dispatch_blocks_before_review_or_cloud(self):
  h=RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);h.append_settled(root,'readiness',h.outcome());ledger=m.ledger_path(root,'readiness');dispatch=json.loads(ledger.read_bytes().splitlines()[0]);dispatch['attempt_id']='unsettled'
   with ledger.open('a') as f:f.write(json.dumps(dispatch)+'\n')
   with patch('controller.reviewed_recorder_capacity_loss') as reviewed,patch('controller.session_clients') as clients:
    with self.assertRaises(RuntimeError):m.run_block(root,config,'readiness')
    reviewed.assert_not_called();clients.assert_not_called()
if __name__=='__main__':unittest.main(verbosity=2)
