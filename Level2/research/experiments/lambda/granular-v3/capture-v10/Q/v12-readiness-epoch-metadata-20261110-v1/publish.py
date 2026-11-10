"""Rebind reviewed controller gate metadata; never dispatch or change a limit."""
from pathlib import Path
import datetime,json,sys
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
import actions,campaign,controller
import readiness_budget_epoch_admission as epoch
import current_native_qualification_transition as gate
from deployment_generation import load_generation_index
if sys.flags.optimize:raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def ref(p,rel=None):return {'path':rel or str(p.relative_to(CAP)),'bytes':p.stat().st_size,'sha256':actions.digest(p)}
def check(d):
 p=CAP/d['path'];assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(CAP)
 assert ref(p)==d
if len(sys.argv)!=2:raise RuntimeError('EXACT_INDEPENDENT_REVIEW_HASH_REQUIRED')
with actions.campaign_lock(CAP):
 ip=Q/'independent-review-result.json';assert actions.digest(ip)==sys.argv[1]
 opinion=json.loads(ip.read_bytes());assert opinion['status']=='INDEPENDENT_READINESS_EPOCH_METADATA_REVIEW_PASS_PENDING_ROOT_REVIEW_AND_ACTIVATION'
 assert opinion['checks'] and all(opinion['checks'].values())
 for d in opinion['inputs'].values():check(d)
 candidate=Q/'candidate.json';old=json.loads((Q/'preimage/candidate.json').read_bytes());new=json.loads(candidate.read_bytes())
 assert [k for k in old if old[k]!=new[k]]==['native_transition_gate_ref']
 assert new['native_transition_gate_ref']==ref(CAP/epoch.NATIVE_EPOCH_GATE_REL)
 review=json.loads((Q/'review.template.json').read_bytes());review.update(status='ROOT_REVIEWED_READINESS_NATIVE_EPOCH',reviewed_by='root',reviewed_utc=now())
 rp=Q/'root-review.json';actions.atomic_create_json(rp,review)
 activation=json.loads((Q/'activation.template.json').read_bytes());activation.update(status='ACTIVE_FOR_READINESS_EPOCH',root_review_sha256=actions.digest(rp),issued_by='root',issued_utc=now())
 ap=Q/'activation.json';actions.atomic_create_json(ap,activation)
 items=[('candidate',epoch.NATIVE_EPOCH_CANDIDATE_REL,candidate),('review',epoch.NATIVE_EPOCH_REVIEW_REL,rp),('activation',epoch.NATIVE_EPOCH_ACTIVATION_REL,ap)]
 for key,rel,_ in items:assert (CAP/rel).read_bytes()==(Q/'preimage'/f'{key}.json').read_bytes()
 def body(directory):
  allocation=json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes());gate.verify(CAP,allocation)
  for _,rel,p in items:actions.supersede_json(CAP/rel,json.loads(p.read_bytes()),Q/'history')
  config=campaign.configuration(CAP)
  package=controller.build_artifact_path(CAP,'worker_package_path','worker.zip');layer=controller.build_artifact_path(CAP,'telemetry_layer_path','telemetry-layer.zip')
  generation,bridge=controller.resolve_operation_generation(CAP,config,package,layer)
  assert bridge is not None
  index=load_generation_index(generation,config);deployment=next(x for x in index['functions'] if x['memory_mb']==10240)
  context=epoch.prepare_readiness_context(CAP,config,generation,index,deployment)
  gate.verify_native_epoch_transition(CAP,allocation,ref(CAP/epoch.NATIVE_EPOCH_CANDIDATE_REL))
  result={'status':'READINESS_EPOCH_METADATA_REBOUND_STRICT_CONTEXT_PASSED_NOT_ADMITTED','completed_utc':now(),'published_refs':[ref(CAP/rel) for _,rel,_ in items],'independent_review_ref':ref(ip),'native_runtime_unchanged':True,'all_caps_and_charges_unchanged':True,'campaign_admission':False,'query_invoked':False,'deployment_authorized':False}
  out=Q/'result.json';actions.atomic_create_json(out,result);return {**result,'artifact_paths':[out,*[CAP/rel for _,rel,_ in items]]}
 receipt=actions.run_action(CAP,'rebind-reviewed-v12-readiness-native-epoch',[sys.executable,str(Path(__file__).resolve()),sys.argv[1]],body,inputs=[Path(__file__).resolve(),ip,candidate,rp,ap],why='Fresh root review and separate activation of exact current gate reference; retained runtime99 deployment, owner caps, restart review and charges unchanged')
 print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
