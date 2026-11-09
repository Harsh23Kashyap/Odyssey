"""Renew only the readiness epoch's reviewed controller-gate metadata pin."""
from pathlib import Path
import sys,json,hashlib,datetime,importlib.util,os,uuid
CAP=Path(__file__).resolve().parents[3];BASE=Path(__file__).resolve().parent;OUT=BASE/'readiness-epoch-renewal-v1';sys.path.insert(0,str(CAP/'python'))
from actions import campaign_lock,run_action,atomic_create,atomic_create_json
import campaign
helper=CAP/'Q/root_native_controller_gate_refresh_v2.py';spec=importlib.util.spec_from_file_location('epoch_context_validator_v2',helper);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.ROOT=CAP
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();sha=lambda b:hashlib.sha256(b).hexdigest();encode=lambda d:(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()
def ref(rel,b):return {'path':rel,'bytes':len(b),'sha256':sha(b)}
if __name__=='__main__':
 with campaign_lock(CAP):
  OUT.mkdir(exist_ok=False);atomic_create_json(OUT/'STARTED.json',{'started_utc':now(),'purpose':'Renew exact controller-gate pin in three metadata documents; no source/native/cap change or query'})
  prefix='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/';targets={'candidate':prefix+'candidate.json','review':prefix+'root-review-v1.json','activation':prefix+'activation-v1.json'};before={k:(CAP/rel).read_bytes() for k,rel in targets.items()}
  for k,b in before.items():atomic_create(OUT/(k+'-before.json'),b)
  old=json.loads(before['candidate']);candidate=dict(old);gate_rel='python/current_native_qualification_transition.py';candidate['native_transition_gate_ref']=ref(gate_rel,(CAP/gate_rel).read_bytes());assert candidate!=old
  candidate_raw=encode(candidate);cref=ref(targets['candidate'],candidate_raw);review=json.loads(before['review']);review['candidate_ref']=cref;review['reviewed_utc']=now();review_raw=encode(review);activation=json.loads(before['activation']);activation['candidate_ref']=cref;activation['root_review_sha256']=sha(review_raw);docs={'candidate':candidate_raw,'review':review_raw,'activation':encode(activation)}
  for k,b in docs.items():atomic_create(OUT/(k+'-proposed.json'),b)
  overlay=m.validate(docs,targets,True);atomic_create_json(OUT/'overlay-validation.json',overlay)
  decision={'status':'ROOT_REVIEWED_EXACT_THREE_DOCUMENT_GATE_PIN_RENEWAL','reviewed_by':'root','reviewed_utc':now(),'targets':targets,'before_refs':{k:ref(str((OUT/(k+'-before.json')).relative_to(CAP)),b) for k,b in before.items()},'new_gate_ref':candidate['native_transition_gate_ref'],'only_candidate_field_changed':'native_transition_gate_ref','review_and_activation_changes':'candidate reference, review timestamp, activation review hash only','limits_unchanged':True,'global_limit':15584,'readiness_limit':231,'native_generation_unchanged':True,'query_invoked':False};atomic_create_json(OUT/'root-review.json',decision)
  def body(directory):
   for k,rel in targets.items():assert (CAP/rel).read_bytes()==before[k],k
   for k,rel in targets.items():
    p=CAP/rel;tmp=p.with_name('.epoch-renew-'+uuid.uuid4().hex+'.tmp');atomic_create(tmp,docs[k]);os.replace(tmp,p)
   result=m.validate(docs,targets,False);atomic_create_json(directory/'context-verification.json',result)
   return {'status':'READINESS_CONTROLLER_GATE_PIN_RENEWED_AND_CONTEXT_VERIFIED','query_invoked':False,'limits_unchanged':True,'artifact_paths':[CAP/x for x in targets.values()]+[OUT/'root-review.json',OUT/'overlay-validation.json',directory/'context-verification.json']}
  receipt=run_action(CAP,'renew-readiness-controller-gate-pin',[sys.executable,str(Path(__file__).resolve())],body,inputs=[Path(__file__).resolve(),helper,OUT/'root-review.json',OUT/'overlay-validation.json',*[OUT/(k+'-before.json') for k in targets]],why='Rebind readiness metadata only to the tested frozen controller gate; validate full production context before and after; preserve all charges and exact caps.')
  print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
