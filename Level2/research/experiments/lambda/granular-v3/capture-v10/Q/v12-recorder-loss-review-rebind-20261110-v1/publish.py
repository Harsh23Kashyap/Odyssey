"""Renew exact settled-loss source bindings after independent and root review."""
from pathlib import Path
import datetime,json,os,sys,tempfile
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
import actions,campaign,controller
import current_native_qualification_transition as gate
if sys.flags.optimize:raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def ref(p):return {'path':str(p.relative_to(CAP)),'bytes':p.stat().st_size,'sha256':actions.digest(p)}
def check(d):
 p=CAP/d['path'];assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(CAP)
 assert ref(p)==d
if len(sys.argv)!=2:raise RuntimeError('EXACT_REVIEW_HASH_REQUIRED')
with actions.campaign_lock(CAP):
 ip=Q/'independent-review-result.json';assert actions.digest(ip)==sys.argv[1]
 opinion=json.loads(ip.read_bytes());assert opinion['status']=='INDEPENDENT_RECORDER_LOSS_REBIND_REVIEW_PASS_PENDING_ROOT_ISSUANCE'
 assert opinion['checks'] and all(opinion['checks'].values())
 for item in opinion['inputs'].values():check(item)
 state=json.loads((Q/'STARTED.json').read_bytes());assert len(state['reviews'])==7
 final=Q/'renewed';final.mkdir(exist_ok=False)
 for row in state['reviews']:
  aid=row['attempt_id'];old=Q/'preimage'/f'{aid}.json';target=CAP/row['target_path'];assert target.read_bytes()==old.read_bytes()
  original=json.loads(old.read_bytes());d=json.loads((Q/'candidates'/f'{aid}.json').read_bytes())
  assert {k for k in original if original[k]!=d[k]}=={'source_freeze_sha256','reviewed_utc','reviewed_by','status'}
  assert d['source_freeze_sha256']==actions.digest(CAP/'evidence/source/freeze.json')
  assert original['controller_sha256']==actions.digest(CAP/'python/controller.py')
  assert original['config_sha256']==actions.digest(CAP/'config/campaign.json')
  d.update(status='ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS',reviewed_by=['root','recorder_timeout_review'],reviewed_utc=now())
  actions.atomic_create_json(final/f'{aid}.json',d)
 def body(directory):
  allocation=json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes());gate.verify(CAP,allocation)
  config=campaign.configuration(CAP);outcomes={}
  ledger=CAP/'evidence/raw/overhead.jsonl';ledger_sha=actions.digest(ledger)
  with ledger.open() as f:
   for line in f:
    d=json.loads(line)
    if d.get('record_type')=='OUTCOME' and d.get('attempt_id') in {x['attempt_id'] for x in state['reviews']}:outcomes[d['attempt_id']]=d
  assert len(outcomes)==7
  with tempfile.TemporaryDirectory(prefix='reviewed-recorder-v12-') as temp:
   mirror=Path(temp)
   def link(rel):
    dest=mirror/rel
    if dest.exists():return
    source=CAP/rel;assert source.is_file() and not source.is_symlink();dest.parent.mkdir(parents=True,exist_ok=True);os.link(source,dest)
   for rel in ['config/campaign.json','evidence/source/freeze.json','evidence/raw/overhead.jsonl']:link(rel)
   for row in state['reviews']:
    aid=row['attempt_id'];d=json.loads((final/f'{aid}.json').read_bytes())
    for evidence in d['evidence_refs'].values():link(evidence['path'])
    actions.atomic_create_json(mirror/row['target_path'],d)
    assert controller.reviewed_recorder_capacity_loss(mirror,config,'overhead',outcomes[aid],[]) is True
  assert actions.digest(ledger)==ledger_sha
  for row in state['reviews']:
   aid=row['attempt_id'];actions.supersede_json(CAP/row['target_path'],json.loads((final/f'{aid}.json').read_bytes()),Q/'history')
   assert controller.reviewed_recorder_capacity_loss(CAP,config,'overhead',outcomes[aid],[]) is True
  result={'status':'SEVEN_EXISTING_SETTLED_LOSS_REVIEWS_RENEWED_STRICT_LOADERS_PASSED','completed_utc':now(),'independent_review_ref':ref(ip),'published_refs':[ref(CAP/x['target_path']) for x in state['reviews']],'ledger_sha256':ledger_sha,'query_invoked':False,'trace_promoted':False,'budget_refunded':False,'caps_changed':False,'automatic_future_recovery':False,'campaign_admission':False}
  p=Q/'result.json';actions.atomic_create_json(p,result);return {**result,'artifact_paths':[p,*[CAP/x['target_path'] for x in state['reviews']]]}
 receipt=actions.run_action(CAP,'renew-seven-reviewed-settled-loss-source-bindings',[sys.executable,str(Path(__file__).resolve()),sys.argv[1]],body,inputs=[Path(__file__).resolve(),ip,Q/'STARTED.json',*[final/f"{x['attempt_id']}.json" for x in state['reviews']]],why='Fresh independent and root acknowledgement of exact settled excluded losses under reviewed controller successor; immutable prior reviews retained; no promotion, refund, cap change or future automatic recovery')
 print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
