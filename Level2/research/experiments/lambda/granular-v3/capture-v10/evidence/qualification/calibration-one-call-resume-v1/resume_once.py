"""One reviewed ordinary calibration CLI call; no approvals or acknowledgements supplied."""
import argparse,contextlib,hashlib,importlib.util,json,os,sys,time
from pathlib import Path
from unittest.mock import patch
CONDITIONS='evidence/qualification/calibration-epoch-controller-review-v1/stop-resume-conditions-v1.json'
CONDITIONS_SHA='975844db4fec1496ff420517a90aece329699e65b3407a2d8a2f0f990835a55a'
GUARD='evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py'
GUARD_SHA='fe7ca888dd4f3c881771d1b3be5d28c718c17bc79b986a70bcc76d5a19045f24'
REVIEW_STATUS='ROOT_APPROVED_EXACT_SINGLE_CALIBRATION_CLI_CALL'

def need(ok,code):
 if not ok:raise ValueError(code)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def contained(root,name):
 rel=Path(name);need(not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in rel.parts),'ONE_CALL_REFERENCE_SCOPE')
 path=root
 for part in rel.parts:path/=part;need(not path.is_symlink(),'ONE_CALL_SYMLINK')
 return path

def checked(root,ref):
 p=contained(root,ref['path']);raw=p.read_bytes();need(len(raw)==ref['bytes'] and digest(raw)==ref['sha256'],'ONE_CALL_REFERENCE_CHANGED:'+ref['path']);return raw

def fsync_dir(path):
 fd=os.open(path,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)

def create(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
 fsync_dir(path.parent)

def snapshot(root):
 p=root/'evidence/raw/calibration.jsonl'
 need(not p.is_symlink(),'ONE_CALL_LEDGER_SYMLINK');raw=p.read_bytes() if p.exists() else b''
 need(not raw or raw.endswith(b'\n'),'ONE_CALL_TORN_LEDGER')
 rows=[json.loads(r) for r in raw.splitlines()]
 dispatches=[r['attempt_id'] for r in rows if r.get('record_type')=='DISPATCH']
 need(len(dispatches)==len(set(dispatches)),'ONE_CALL_DUPLICATE_DISPATCH')
 return raw,dispatches

def require_clean(root):
 ack=root/'evidence/control/stop-resumed.json'
 need(not ack.exists() and not ack.is_symlink(),'ONE_CALL_LEFTOVER_ACK_REQUIRES_RECOVERY')
 folder=root/'evidence/control/calibration-one-call'
 if folder.exists():
  need(not folder.is_symlink(),'ONE_CALL_TRANSACTION_SYMLINK')
  for directory in folder.iterdir():
   need(directory.is_dir() and not directory.is_symlink(),'ONE_CALL_TRANSACTION_FORMAT')
   need((directory/'terminal.json').is_file(),'ONE_CALL_UNFINISHED_INTENT_REQUIRES_RECOVERY')

def transaction(root,subject,invoke,validate,lock,approval=None):
 """Own the genuine native lock; borrow it once inside ordinary campaign.main."""
 root=Path(root).resolve();run_id=subject['run_id'];need(len(run_id)==32 and all(c in '0123456789abcdef' for c in run_id),'ONE_CALL_RUN_ID')
 with lock(root):
  require_clean(root);validate()
  stop=root/'evidence/control/stop-request.json';stop_raw=checked(root,subject['stop_request_ref'])
  before,ids=snapshot(root);directory=root/'evidence/control/calibration-one-call'/run_id
  need(not directory.exists(),'ONE_CALL_INTENT_ALREADY_EXISTS')
  intent={'status':'STARTED','started_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'subject':subject,'actual_review':approval,'before_ledger_sha256':digest(before),'before_dispatches':ids}
  create(directory/'intent.json',encoded(intent))
  ack={'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':digest(stop_raw),'scope':'ONE_ORDINARY_CALIBRATION_CLI_CALL','source_generation':subject['generation'],'block':'calibration','max_new_attempts':1,'run_id':run_id,'subject_sha256':digest(encoded(subject)),'actual_review_sha256':digest(encoded(approval)) if approval is not None else None,'epoch_manifest_ref':next((r for r in subject.get('context_refs',[]) if r['path'].endswith('/calibration-epoch.json')),None),'documentary_fields_not_native_enforcement':True}
  ack_created=False
  ack_raw=encoded(ack);ack_path=root/'evidence/control/stop-resumed.json';error=None;after_info=None
  try:
   # The intent is durable before ACK. No other ordinary CLI can hold this lock.
   create(ack_path,ack_raw);ack_created=True
   invoke()
  except BaseException as exc:
   error=exc
  finally:
   # Archive exact observed bytes first; never erase a changed ACK or stop.
   need(ack_created,'ONE_CALL_ACK_CREATION_FAILED_REQUIRES_RECOVERY')
   need(ack_path.exists() or ack_path.is_symlink(),'ONE_CALL_ACK_MISSING_REQUIRES_RECOVERY')
   if ack_path.exists() or ack_path.is_symlink():
    need(not ack_path.is_symlink(),'ONE_CALL_ACK_TAMPERED_SYMLINK')
    observed=ack_path.read_bytes();create(directory/'ack-observed.json',observed)
    need(observed==ack_raw,'ONE_CALL_ACK_CHANGED_REQUIRES_RECOVERY')
    ack_path.unlink();fsync_dir(ack_path.parent)
   need(stop.read_bytes()==stop_raw,'ONE_CALL_ORIGINAL_STOP_CHANGED')
   after,newids=snapshot(root)
   need(after.startswith(before),'ONE_CALL_LEDGER_PREFIX_CHANGED')
   added=[i for i in newids if i not in ids];need(len(added)<=1,'ONE_CALL_DISPATCH_LIMIT_EXCEEDED')
   after_info={'status':'FAILED' if error else 'COMPLETED','completed_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'new_attempt_ids':added,'before_dispatch_count':len(ids),'after_dispatch_count':len(newids),'after_ledger_sha256':digest(after),'ack_removed':not ack_path.exists(),'stop_request_unchanged':True,'error':{'type':type(error).__name__,'message':str(error)} if error else None}
   create(directory/'terminal.json',encoded(after_info))
  if error:raise error
  return after_info


def validate_subject(root,subject,review):
 need(set(subject)=={'schema_version','run_id','runner_ref','conditions_ref','stop_request_ref','generation','command','context_refs','native_state_sha256'},'ONE_CALL_SUBJECT_FIELDS')
 need(subject['schema_version']==1,'ONE_CALL_SCHEMA')
 need(subject['runner_ref']['sha256']==digest(Path(__file__).read_bytes()),'ONE_CALL_RUNNER_CHANGED');checked(root,subject['runner_ref'])
 need(subject['conditions_ref']['path']==CONDITIONS and subject['conditions_ref']['sha256']==CONDITIONS_SHA,'ONE_CALL_CONDITIONS_CHANGED');conditions=json.loads(checked(root,subject['conditions_ref']));checked(root,conditions['controller_ref'])
 need(subject['stop_request_ref']['path']=='evidence/control/stop-request.json','ONE_CALL_STOP_PATH');checked(root,subject['stop_request_ref'])
 need(subject['command']==['calibration','--root',str(root),'--limit','1'],'ONE_CALL_COMMAND_SCOPE')
 refs=subject['context_refs'];need(isinstance(refs,list) and 0<len(refs)<=1000,'ONE_CALL_CONTEXT_SIZE');paths=[r['path'] for r in refs];need(len(set(paths))==len(paths),'ONE_CALL_DUPLICATE_CONTEXT')
 for ref in refs:checked(root,ref)
 need(review.get('status')==REVIEW_STATUS and review.get('subject_sha256')==digest(encoded(subject)) and review.get('max_new_attempts')==1 and review.get('root_execution_only') is True,'ONE_CALL_ACTUAL_FUTURE_REVIEW_REQUIRED')


def native_preflight(root,subject,campaign,controller):
 from calibration_epoch_admission import load_admitted_epoch
 from deployment_generation import generation_index_path
 cfg=campaign.configuration(root);campaign.launch_preconditions(root)
 gates=('verify-local','freeze-source','build','forecast','inputs','input-heads','references','deploy','readiness','stress','platform-readiness','platform-stress')
 required={'config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json'}
 for name in gates:
  gate=campaign.require_gate(root,name);required.add(str(campaign.gate_path(root,name).relative_to(root)));required.add(gate['receipt_path'])
 records=controller.read_records(controller.ledger_path(root,'calibration'));order=json.loads((root/'evidence/orders/calibration.json').read_bytes())
 view=load_admitted_epoch(root,cfg,order,records)
 need(view.runtime_identity==subject['generation'],'ONE_CALL_EPOCH_GENERATION_CHANGED')
 # These are the same current-record guards used by native run_block; none modified.
 need(not any(s.pending for s in view.states.values()),'ONE_CALL_PENDING_INVOCATION')
 dispatch={r['attempt_id']:r for r in records if r['record_type']=='DISPATCH'}
 for r in records:
  if r.get('record_type')!='OUTCOME' or r['attempt_id'] not in view.current_ids:continue
  need(controller.unexpected_recorder_failure('calibration',r) is None,'ONE_CALL_CURRENT_RECORDER_FATAL')
  bad=r.get('qualification',{}).get('qualification_errors') or (r.get('observation',{}).get('query_success') and r.get('qualification',{}).get('query_correct') is False) or controller.terminal_failure_requires_review(r.get('observation',{}))
  need(not bad or controller.is_partial_audit_incomplete_outcome(root,r,dispatch[r['attempt_id']]),'ONE_CALL_CURRENT_IDENTITY_CORRECTNESS_FATAL')
 identity=subject['generation'];directory=root/'evidence/deployment/generations'/identity['source_freeze_sha256']/identity['build_manifest_sha256']
 manifest=json.loads((directory/'calibration-epoch.json').read_bytes());required.add(str((directory/'calibration-epoch.json').relative_to(root)))
 for key in ('native_equivalence_ref','native_equivalence_action_ref','deployment_index_ref','config_ref','source_freeze_ref','build_manifest_ref'):required.add(manifest[key]['path'])
 need(required<={r['path'] for r in subject['context_refs']},'ONE_CALL_FUTURE_CONTEXT_INCOMPLETE')
 budget=controller.assert_dispatch_budget(root,cfg,'calibration')
 state={'charged_attempt_ids':sorted(view.charged),'carried_cell_ids':sorted(view.carried),'current_attempt_ids':sorted(view.current_ids),'budget':budget}
 need(digest(encoded(state))==subject['native_state_sha256'],'ONE_CALL_NATIVE_STATE_CHANGED')
 return cfg


def execute(root,subject,review):
 root=Path(root).resolve();validate_subject(root,subject,review)
 sys.path.insert(0,str(root/'python'));import campaign,controller
 # Frozen reserve guard checks only absence/symlink metadata before native budgets;
 # a race or direct content read is denied rather than producing invented zero counts.
 guard_ref={'path':GUARD,'bytes':(root/GUARD).stat().st_size,'sha256':GUARD_SHA};checked(root,guard_ref)
 spec=importlib.util.spec_from_file_location('verified_one_call_reserve_guard',root/GUARD);guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
 need(guard.ROOT==root,'ONE_CALL_GUARD_ROOT')
 original_lock=campaign.campaign_lock;borrowed={'calls':0};held={'active':False}
 @contextlib.contextmanager
 def own_lock(selected):
  with original_lock(selected):
   held['active']=True
   try:yield
   finally:held['active']=False
 @contextlib.contextmanager
 def borrow_lock(selected,*args,**kwargs):
  need(held['active'] and Path(selected).resolve()==root and not args and not kwargs and borrowed['calls']==0,'ONE_CALL_LOCK_OWNERSHIP')
  borrowed['calls']+=1;yield
 def invoke():
  with patch.object(campaign,'campaign_lock',borrow_lock):campaign.main(subject['command'])
 def validate():
  validate_subject(root,subject,review);native_preflight(root,subject,campaign,controller)
 with guard.reserve_guards(campaign.configuration(root)):
  result=transaction(root,subject,invoke,validate,own_lock,approval=review)
 need(borrowed['calls']==1,'ONE_CALL_NATIVE_LOCK_NOT_USED')
 return result

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--subject',required=True,type=Path);p.add_argument('--review',required=True,type=Path);args=p.parse_args()
 subject=json.loads(args.subject.read_bytes());review=json.loads(args.review.read_bytes());print(json.dumps(execute(args.root,subject,review),sort_keys=True))
if __name__=='__main__':main()
