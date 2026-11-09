from pathlib import Path
import sys,json,hashlib,datetime
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');r=cap/'Q/recorder-backpressure-review-20261109-v1';out=r/'activation-v11/recovery-receipt-draft-v1';out.mkdir(exist_ok=False);sys.path.insert(0,str(cap/'python'));import controller as m
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();(out/'STARTED.json').write_text(json.dumps({'started_utc':now(),'purpose':'Prepare exact real-evidence review receipt; do not publish or authorize dispatch'},indent=2)+'\n');aid='2f495869-014d-4cc3-a224-35f142190820';raws={};docs={}
ledger=cap/'evidence/raw/overhead.jsonl';ledger_before=m.digest(ledger);counts={}
with ledger.open('rb') as f:
 for raw in f:
  row=m._recorder_review_strict_json(raw);counts[row.get('record_type')]=counts.get(row.get('record_type'),0)+1
  if row.get('attempt_id')==aid and row.get('record_type') in ['DISPATCH','OUTCOME']:
   key={'DISPATCH':'dispatch','OUTCOME':'outcome'}[row['record_type']];assert key not in raws;raws[key]=raw[:-1];docs[key]=row
base=Path(docs['outcome']['artifact_index_path']).parent;paths={'request':str(base/'request.json'),'artifact_index':str(base/'artifact-index.json'),'helper':str(base/'helper-capture-join.json'),'auditor':str(base/'trace-auditor-receipt.json'),'preservation':str((r/'archive-check-result.json').relative_to(cap))};refs={}
for key,rel in paths.items():
 b=(cap/rel).read_bytes();raws[key]=b;docs[key]=m._recorder_review_strict_json(b);refs[key]={'path':rel,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
a=m._recorder_review_assess(*(docs[k] for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']),raws);assert a['status']=='ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY';assert counts['DISPATCH']==counts['OUTCOME']==108
receipt={'schema_version':1,'status':'ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS','decision':'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS','attempt_id':aid,'block':'overhead','cell_id':docs['outcome']['cell_id'],'campaign_id':docs['request']['campaign_id'],'reviewed_by':['root','recorder_timeout_review (independent Luna review)'],'reviewed_utc':now(),'rationale':'Explicit bounded producer backpressure timeout under the approved 100 ms limit; original query succeeded but capture is incomplete and excluded. All 44 declared remote objects were GET/hash verified. Permit only separately charged ordinary attempts within existing caps. This receipt is not campaign admission.','config_sha256':m.digest(cap/'config/campaign.json'),'source_freeze_sha256':m.digest(cap/'evidence/source/freeze.json'),'controller_sha256':m.digest(cap/'python/controller.py'),'evidence_refs':refs,'raw_evidence_sha256':a['raw_evidence_sha256']}
for key in ['trace_promoted','budget_refunded','caps_changed','cell_declared_infeasible','automatic_future_recovery']:receipt[key]=False
(out/'candidate.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n');assert m.digest(ledger)==ledger_before
(out/'result.json').write_text(json.dumps({'status':'EXACT_REVIEW_RECEIPT_DRAFTED_NOT_PUBLISHED','finished_utc':now(),'ledger_sha256':ledger_before,'dispatches':108,'outcomes':108,'original_excluded':docs['outcome']['cohort']=='excluded','installed_assessor_status':a['status'],'query_invoked':False,'remaining':'Publish atomically only after required local/source/admission checks'},indent=2)+'\n');print((out/'result.json').read_text())
