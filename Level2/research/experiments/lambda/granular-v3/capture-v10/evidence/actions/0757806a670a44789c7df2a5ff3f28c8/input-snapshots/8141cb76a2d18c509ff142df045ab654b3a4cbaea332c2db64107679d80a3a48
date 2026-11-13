"""Publish the exact reviewed settled-loss acknowledgement after admission checks."""
from pathlib import Path
import sys,json,datetime
CAP=Path(__file__).resolve().parents[2];BASE=Path(__file__).resolve().parent;sys.path.insert(0,str(CAP/'python'))
import campaign,controller
from actions import run_action,atomic_create_json,campaign_lock
if __name__=='__main__':
 if sys.flags.optimize: raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
 with campaign_lock(CAP):
  candidate=BASE/'candidate-final.json';doc=json.loads(candidate.read_bytes());aid=doc['attempt_id'];assert aid=='64997002-9107-4576-b0a8-19e7821f6c17'
  assert doc['source_freeze_sha256']==campaign.digest(CAP/'evidence/source/freeze.json')
  assert doc['config_sha256']==campaign.digest(CAP/'config/campaign.json') and doc['controller_sha256']==campaign.digest(CAP/'python/controller.py')
  campaign.launch_preconditions(CAP);campaign.require_gate(CAP,'deploy')
  config=campaign.configuration(CAP);ledger=controller.ledger_path(CAP,'overhead');before=campaign.digest(ledger);outcome=None;counts={}
  with ledger.open('rb') as f:
   for raw in f:
    row=controller._recorder_review_strict_json(raw);counts[row.get('record_type')]=counts.get(row.get('record_type'),0)+1
    if row.get('record_type')=='OUTCOME' and row.get('attempt_id')==aid:assert outcome is None;outcome=row
  assert counts['DISPATCH']==counts['OUTCOME']==1086 and outcome['cohort']=='excluded'
  def body(directory):
   campaign.launch_preconditions(CAP);campaign.require_gate(CAP,'deploy')
   assert doc['source_freeze_sha256']==campaign.digest(CAP/'evidence/source/freeze.json') and doc['controller_sha256']==campaign.digest(CAP/'python/controller.py')
   path=CAP/f'evidence/reviews/recorder-capacity-loss/{aid}.json';atomic_create_json(path,doc)
   assert controller.reviewed_recorder_capacity_loss(CAP,config,'overhead',outcome,[]) is True
   assert campaign.digest(ledger)==before and outcome['qualification']['benchmark_eligible'] is False
   result={'status':'EXACT_SETTLED_LOSS_REVIEW_PUBLISHED_ORIGINAL_REMAINS_EXCLUDED','published_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'attempt_id':aid,'ledger_sha256':before,'dispatches':1086,'outcomes':1086,'trace_promoted':False,'budget_refunded':False,'caps_changed':False,'automatic_future_recovery':False,'query_invoked':False}
   proof=directory/'publication-proof.json';atomic_create_json(proof,result);return {**result,'artifact_paths':[path,proof]}
  refs=[Path(__file__).resolve(),candidate,ledger,BASE/'independent-local-final-review.json',CAP/'config/campaign.json',CAP/'evidence/source/freeze.json',CAP/'python/controller.py',*[CAP/x['path'] for x in doc['evidence_refs'].values()]]
  r=run_action(CAP,'publish-reviewed-settled-recorder-loss',[sys.executable,str(Path(__file__).resolve())],body,inputs=refs,why='Acknowledge one fully preserved settled recorder timeout after verified admission. Preserve exclusion, charges, caps and all future fail-stop behavior; do not dispatch.')
  print(json.dumps({'action_id':r['action_id'],'status':r['status'],'result':r['result']}))
