"""Actual inherited ACK retirement on isolated supervisor normal/exception paths."""
import sys
sys.dont_write_bytecode=True
import contextlib,hashlib,importlib.util,json,tempfile,types,unittest,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import measurement_supervisor as m,measurement_adapter as adapter

def save(path,value):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('x') as f:json.dump(value,f,sort_keys=True)
class AckOwnership(unittest.TestCase):
 def run_case(self,failure):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();run=root/'run';stop=root/'evidence/control/stop-request.json';save(stop,{'synthetic':True});manifest=root/'synthetic-baseline.json';save(manifest,{'synthetic':True});ledger=root/'evidence/raw/overhead.jsonl';ledger.parent.mkdir(parents=True);ledger.write_bytes(b'');analysis=root/'evidence/synthetic-analysis.jsonl';analysis.write_bytes(b'');before=(ledger.read_bytes(),analysis.read_bytes())
   campaign=types.SimpleNamespace(campaign_lock=lambda *a:contextlib.nullcontext(),atomic_create_json=save)
   controller=types.SimpleNamespace(shared_budget_lock=lambda *a:contextlib.nullcontext(),ledger_path=lambda *a:ledger,ARCHIVE_AUDITOR_SESSION_LEDGER='evidence/synthetic-analysis.jsonl',read_records=lambda p:[json.loads(l) for l in p.read_bytes().splitlines()] if p.exists() else [],shared_budget_summary=lambda *a:{'total_dispatches':0,'blocks':{'overhead':{'dispatches':0}}})
   obj=object.__new__(m.MeasurementSupervisor);obj.root=root;obj.run_dir=run;obj.run_id=str(uuid.uuid4());obj.block='overhead';obj.manifest=manifest;obj.manifest_sha=m.sha(manifest);obj.campaign=campaign;obj.controller=controller;obj.helper=adapter;obj.baseline={'scope':'OVERHEAD_ONLY','stop_request_sha256':m.sha(stop),'required_file_pins':{}}
   state={'terminal':False,'config':{'campaign_id':'synthetic'},'counts':{'global_dispatches':0,'shared_block_dispatches':0},'limit':32,'protected':{},'raw':b'','analysis_raw':b'','rows':[],'analysis':[],'order':[],'eligible_ids':None};obj.snapshot=lambda:state;obj.audit_sessions=lambda *a:{'status':'SYNTHETIC_NO_NEW_SESSION'}
   owner=object.__new__(adapter.SupervisedReadinessDriver);owner.root=root;owner.campaign=campaign;owner.controller=controller;owner.run_id=obj.run_id;obj.owner=owner;captured={};error=ConnectionError('synthetic child failed before dispatch')
   def invoke(*args):
    ack=root/'evidence/control/stop-resumed.json';captured['raw']=ack.read_bytes();permit=json.loads(captured['raw']);review=json.loads((root/permit['review_path']).read_bytes());self.assertEqual(review['run_id'],obj.run_id);self.assertEqual(review['batch'],1);self.assertEqual(review['limit'],32);self.assertEqual(review['cell_cap_policy'],m.cap_policy_reference())
    if failure:raise error
    return {'stdout':json.dumps({'block':'overhead','state':'PARTIAL','new_attempts':0}).encode()}
   owner._invoke=invoke
   if failure:
    with self.assertRaises(ConnectionError) as caught:obj._apply()
    self.assertIs(caught.exception,error);self.assertFalse(getattr(error,'__notes__',[]),'ownership or archival fallback must not mask missing review fields')
   else:self.assertEqual(obj._apply()['status'],'MEASUREMENT_BATCH_SETTLED_REVIEW_BEFORE_NEXT_BATCH')
   self.assertFalse((root/'evidence/control/stop-resumed.json').exists());digest=hashlib.sha256(captured['raw']).hexdigest();history=root/'evidence/control/history'/('stop-resumed.json.'+digest+'.json');self.assertEqual(history.read_bytes(),captured['raw']);pointer=json.loads((run/'batch-01/retired-stop-ack.json').read_bytes());self.assertNotIn('retirement',pointer,'normal actual ownership retirement expected, not failclosed fallback');self.assertEqual(pointer['sha256'],digest);self.assertEqual(before,(ledger.read_bytes(),analysis.read_bytes()))
 def test_normal_actual_ownership_retirement(self):self.run_case(False)
 def test_exception_actual_ownership_retirement_no_fallback(self):self.run_case(True)
 def test_unowned_review_refused_without_failed_create_override(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();batch=root/'run/batch-01';batch.mkdir(parents=True);review=batch/'root-reviewed-batch.json';save(review,{'run_id':'foreign','batch':1});ack=root/'evidence/control/stop-resumed.json';save(ack,{'operation':'RESUME_AFTER_REVIEW','review_path':str(review.relative_to(root)),'review_sha256':adapter.sha256(review)})
   owner=object.__new__(adapter.SupervisedReadinessDriver);owner.root=root;owner.run_id='ours';error=RuntimeError('primary');owner._retire_owned_ack_after_exception(ack,batch,{},error,created_by_this_locked_call=False);self.assertTrue(ack.exists());self.assertTrue(any('ownership' in n for n in getattr(error,'__notes__',[])))
if __name__=='__main__':unittest.main()
