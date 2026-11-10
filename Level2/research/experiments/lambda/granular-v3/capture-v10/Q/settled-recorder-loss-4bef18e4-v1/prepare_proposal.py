"""Prepare a draft acknowledgement only after exact raw-evidence assessment passes."""
from pathlib import Path
import sys,json,hashlib,datetime
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[1];AID='4bef18e4-c007-484a-85ad-da8efa6cdf27'
sys.path.insert(0,str(CAP/'python'))
import controller
if sys.flags.optimize:raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
raws={};docs={};order=[]
for line in (CAP/'evidence/raw/overhead.jsonl').open('rb'):
 row=controller._recorder_review_strict_json(line)
 if row.get('attempt_id')==AID and row.get('record_type') in ['DISPATCH','OUTCOME']:
  key={'DISPATCH':'dispatch','OUTCOME':'outcome'}[row['record_type']];assert key not in docs
  docs[key]=row;raws[key]=line[:-1];order.append(key)
assert order==['dispatch','outcome']
base=(CAP/docs['outcome']['artifact_index_path']).parent
paths={k:base/name for k,name in [('request','request.json'),('artifact_index','artifact-index.json'),('helper','helper-capture-join.json'),('auditor','trace-auditor-receipt.json')]}
paths['preservation']=BASE/'archive-check-result.json'
for key,path in paths.items():raws[key]=path.read_bytes();docs[key]=controller._recorder_review_strict_json(raws[key])
assessment=controller._recorder_review_assess(*(docs[k] for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']),raws)
assert docs['preservation']['query_invoked'] is False and assessment['status']=='ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY'
review=json.loads((BASE/'independent-shape-review-v1.json').read_bytes())
assert review['attempt_id']==AID and len(review['checks'])==5 and all(value is True for value in review['checks'].values())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
doc={'schema_version':1,'status':'DRAFT_PENDING_FINAL_INDEPENDENT_REVIEW','decision':'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS','attempt_id':AID,'block':'overhead','cell_id':docs['outcome']['cell_id'],'campaign_id':json.loads((CAP/'config/campaign.json').read_bytes())['campaign_id'],'reviewed_utc':None,'reviewed_by':[],'rationale':'Explicit bounded producer timeout under the unchanged100ms policy. Query succeeded; trace remains incomplete and excluded. All '+str(len(docs['preservation']['objects']))+' declared partial objects were independently full-GET/SHA verified. Allow only separately charged ordinary attempts under unchanged caps; no campaign admission or automatic future recovery.','trace_promoted':False,'budget_refunded':False,'caps_changed':False,'cell_declared_infeasible':False,'automatic_future_recovery':False,'config_sha256':sha(CAP/'config/campaign.json'),'source_freeze_sha256':sha(CAP/'evidence/source/freeze.json'),'controller_sha256':sha(CAP/'python/controller.py'),'raw_evidence_sha256':assessment['raw_evidence_sha256'],'evidence_refs':{k:{'path':str(p.relative_to(CAP)),'bytes':p.stat().st_size,'sha256':sha(p)} for k,p in paths.items()}}
for name,value in [('assessment.json',assessment),('proposal.json',doc)]:
 with (BASE/name).open('x') as f:json.dump(value,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps({'status':'DRAFT_PREPARED_NOT_PUBLISHED','assessment_status':assessment['status'],'objects':len(docs['preservation']['objects'])}))
