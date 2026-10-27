from pathlib import Path
import copy,importlib.util,json,tempfile,unittest
from unittest.mock import patch
S=importlib.util.spec_from_file_location('v10_pending_recovery_tested',Path(__file__).with_name('run_bounded_readiness.py'));d=importlib.util.module_from_spec(S);S.loader.exec_module(d)
class PendingFinalRecovery(unittest.TestCase):
 def test_operational_counters_and_proof_are_pending(self):
  self.assertEqual(d.REMAINING_CELLS,2);self.assertEqual(d.MAX_BATCHES,1)
  with patch.object(d,'START',{key:None for key in d.START}),patch.object(d,'V10_CONTINUATION_REVIEW_SHA256','PENDING_ROOT_REVIEW'):
   with self.assertRaisesRegex(d.DriverError,'FINAL_CONTEXT_PINS_PENDING'):d.SupervisedReadinessDriver(Path('/no-capture'),d.QUALIFICATION_SHA256)
   with self.assertRaisesRegex(d.DriverError,'BASELINE_COUNTERS_PENDING'):d.require_final_baseline_pins()
 def fixture(self,root):
  def put(rel,value):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(d.json_bytes(value));return d.sha256(p)
  flags={k:True for k in d.QUALIFICATION_FLAGS};flags['qualification_errors']=[]
  wd={'record_type':'DISPATCH','attempt_id':d.RECOVERY_WORKER_ID,'cell_id':'fixture'};wo={**wd,'record_type':'OUTCOME','qualification':flags,'observation':{'query_success':True,'correctness_success':True}};wd['block']=wo['block']='readiness'
  e={'session_id':d.EMPTY_SESSION_ID,'session_end_status':'CLOSED','session_end_closed':True,'session_end_counts_consistent':True,'session_verified_job_count':0,'session_partial_job_count':0,'session_end_next_job_number':0};es=put('proof/empty-terminal.json',e)
  ed={'record_type':'DISPATCH','attempt_id':d.EMPTY_SESSION_ID};eo={'record_type':'OUTCOME','attempt_id':d.EMPTY_SESSION_ID,'session_id':d.EMPTY_SESSION_ID,'terminal_status':'COMPLETED','evidence_path':'proof/empty-terminal.json','evidence_sha256':es}
  proofs=[]
  for purpose in ('worker_recovery','empty_session_closure'):
   rel='proof/'+purpose+'.json';h=put(rel,{'status':'SYNTHETIC_FULLGET_PROOF'});proofs.append({'purpose':purpose,'path':rel,'sha256':h})
  review={'schema_version':1,'status':'ROOT_REVIEWED_V10_READINESS_BASELINE','baseline':{'global_dispatches':1000,'shared_readiness_dispatches':150,'local_readiness_dispatches':48,'local_readiness_outcomes':48,'auditor_session_dispatches':20,'auditor_session_outcomes':20,'accepted_attempts':38},'source_freeze_sha256':d.SOURCE_FREEZE_SHA256,'build_manifest_sha256':d.BUILD_MANIFEST_SHA256,'qualification_sha256':d.QUALIFICATION_SHA256,'recovered_worker_attempt_id':d.RECOVERY_WORKER_ID,'recovered_worker_outcome_sha256':d.hashlib.sha256(d.json_bytes(wo)).hexdigest(),'empty_auditor_session_id':d.EMPTY_SESSION_ID,'empty_session_terminal_sha256':d.hashlib.sha256(d.json_bytes(eo)).hexdigest(),'fullget_proofs':proofs};h=put('proof/review.json',review)
  class Controller:
   @staticmethod
   def ledger_path(*_):return root/'workers.jsonl'
   @staticmethod
   def read_records(*_):return [wd,wo]
  return review,h,[ed,eo],Controller,wo,e,put
 def test_recovery_review_positive_and_changed_outcome_empty_or_proofs(self):
  for change in ('none','worker','empty','missing-proof','protected-proof'):
   with self.subTest(change=change),tempfile.TemporaryDirectory() as temp:
    root=Path(temp).resolve();review,h,analysis,controller,worker,empty,put=self.fixture(root)
    if change=='worker':worker['qualification']['benchmark_eligible']=False
    if change=='empty':empty['session_verified_job_count']=1;analysis[1]['evidence_sha256']=put('proof/empty-terminal.json',empty)
    if change=='missing-proof':(root/'proof/worker_recovery.json').unlink()
    if change=='protected-proof':review['fullget_proofs'][0]['path']='evidence/sealed-reserve/proof.json';h=put('proof/review.json',review)
    # These deliberately synthetic counters do not assert a recovered live baseline.
    with patch.object(d,'START',review['baseline']),patch.object(d,'V10_CONTINUATION_REVIEW','proof/review.json'),patch.object(d,'V10_CONTINUATION_REVIEW_SHA256',h):
     with self.assertRaises((d.DriverError,FileNotFoundError)):d.validate_v10_continuation_review(root,controller,analysis)
if __name__=='__main__':unittest.main()
