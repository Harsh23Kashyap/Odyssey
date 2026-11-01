"""One reviewed bounded ordinary calibration CLI batch; no approval supplied."""
import argparse,contextlib,hashlib,importlib.util,json,os,sys,time
from pathlib import Path
from unittest.mock import patch
CONDITIONS='evidence/qualification/calibration-bounded-batch-resume-v5/conditions.json'
CONDITIONS_SHA='5d902f4f58ca9431b1c690f70da0e9b4f41e6b50e129d714c788c1e850ae3e7a'
GUARD='evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py'
GUARD_SHA='fe7ca888dd4f3c881771d1b3be5d28c718c17bc79b986a70bcc76d5a19045f24'
REVIEW_STATUS='ROOT_APPROVED_EXACT_BOUNDED_CALIBRATION_CLI_BATCH'
ORIGINAL_RUNNER='evidence/qualification/calibration-one-call-resume-v1/resume_once.py'
ORIGINAL_RUNNER_SHA='1550a30b893a640baea0f9c175ad6bcf84f26c390ebe4508b234a6c0f21f9096'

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
 for name in ('calibration-one-call','calibration-bounded-batch','calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v4','calibration-bounded-batch-v5'):
  folder=root/'evidence/control'/name
  if folder.exists():
   need(not folder.is_symlink(),'ONE_CALL_TRANSACTION_SYMLINK')
   for directory in folder.iterdir():
    need(directory.is_dir() and not directory.is_symlink(),'ONE_CALL_TRANSACTION_FORMAT')
    need((directory/'terminal.json').is_file(),'ONE_CALL_UNFINISHED_INTENT_REQUIRES_RECOVERY')

def transaction(root,subject,invoke,validate,lock,approval=None):
 """Own the genuine native lock; borrow it once inside ordinary campaign.main."""
 root=Path(root).resolve();limit=reviewed_limit(subject);run_id=subject['run_id'];need(len(run_id)==32 and all(c in '0123456789abcdef' for c in run_id),'ONE_CALL_RUN_ID')
 with lock(root):
  require_clean(root);validate()
  stop=root/'evidence/control/stop-request.json';stop_raw=checked(root,subject['stop_request_ref'])
  before,ids=snapshot(root);directory=root/'evidence/control/calibration-bounded-batch-v5'/run_id
  need(not directory.exists(),'ONE_CALL_INTENT_ALREADY_EXISTS')
  intent={'status':'STARTED','started_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'subject':subject,'actual_review':approval,'before_ledger_sha256':digest(before),'before_dispatches':ids}
  create(directory/'intent.json',encoded(intent))
  ack={'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':digest(stop_raw),'scope':'ONE_ORDINARY_CONTROLLER_RUNTIME_BOUND_CALIBRATION_CLI_BATCH','source_generation':subject['generation'],'controller_identity':subject.get('controller_identity'),'block':'calibration','max_new_attempts':limit,'run_id':run_id,'subject_sha256':digest(encoded(subject)),'actual_review_sha256':digest(encoded(approval)) if approval is not None else None,'epoch_manifest_ref':subject.get('runtime_reference_bindings',{}).get('epoch_manifest',{}).get('snapshot'),'documentary_fields_not_native_enforcement':True}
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
   added=[i for i in newids if i not in ids];need(len(added)<=limit,'ONE_CALL_DISPATCH_LIMIT_EXCEEDED')
   after_info={'status':'FAILED' if error else 'COMPLETED','completed_utc_ns':time.time_ns(),'subject_sha256':digest(encoded(subject)),'new_attempt_ids':added,'before_dispatch_count':len(ids),'after_dispatch_count':len(newids),'after_ledger_sha256':digest(after),'ack_removed':not ack_path.exists(),'stop_request_unchanged':True,'error':{'type':type(error).__name__,'message':str(error)} if error else None}
   create(directory/'terminal.json',encoded(after_info))
  if error:raise error
  return after_info



def reviewed_limit(subject):
 value=subject.get('max_new_attempts')
 need(type(value) is int and 1<=value<=50,'BATCH_REVIEWED_LIMIT_1_TO_50_REQUIRED')
 return value

def check_first_assessment(root,subject):
 """Actual first one-call evidence must precede a separately reviewed batch."""
 need(isinstance(subject.get('first_call_assessment_ref'),dict),'BATCH_FIRST_CALL_ASSESSMENT_REQUIRED')
 conditions=json.loads(checked(root,{'path':CONDITIONS,'bytes':contained(root,CONDITIONS).stat().st_size,'sha256':CONDITIONS_SHA}))
 need(subject['first_call_assessment_ref']==conditions['first_call_assessment_ref'],'BATCH_EXACT_ACTUAL_FIRST_ASSESSMENT_REQUIRED')
 assessment=json.loads(checked(root,subject['first_call_assessment_ref']))
 need(assessment.get('status')=='REVIEWED_FIRST_CALIBRATION_CALL_ALLOW_BOUNDED_CONTINUATION','BATCH_FIRST_CALL_ASSESSMENT_REQUIRED')
 terminal_ref=assessment['first_call_terminal_ref'];intent_ref=assessment['first_call_intent_ref']
 need(Path(terminal_ref['path']).parent==Path(intent_ref['path']).parent and Path(terminal_ref['path']).name=='terminal.json' and Path(intent_ref['path']).name=='intent.json','BATCH_FIRST_CALL_TRANSACTION_JOIN')
 directory=Path(terminal_ref['path']).parent
 need(directory.parent==Path('evidence/control/calibration-one-call'),'BATCH_ORIGINAL_ONE_CALL_REQUIRED')
 terminal=json.loads(checked(root,terminal_ref));intent=json.loads(checked(root,intent_ref));original=intent['subject']
 need(isinstance(terminal.get('new_attempt_ids'),list),'BATCH_FIRST_CALL_ATTEMPT_IDS_REQUIRED')
 need(original.get('runner_ref',{}).get('path')==ORIGINAL_RUNNER and original['runner_ref']['sha256']==ORIGINAL_RUNNER_SHA,'BATCH_ORIGINAL_RUNNER_REQUIRED')
 checked(root,original['runner_ref'])
 need(terminal.get('status')=='COMPLETED' and terminal.get('ack_removed') is True and terminal.get('stop_request_unchanged') is True and len(terminal.get('new_attempt_ids',[]))==1,'BATCH_FIRST_CALL_DID_NOT_COMPLETE_ONE_ATTEMPT')
 need(terminal.get('subject_sha256')==intent.get('subject_sha256')==digest(encoded(original)),'BATCH_FIRST_CALL_SUBJECT_JOIN')
 need(original.get('command')==['calibration','--root',str(root),'--limit','1'] and original.get('generation')==subject['generation'] and original.get('stop_request_ref')==subject['stop_request_ref'],'BATCH_FIRST_CALL_SCOPE_CHANGED')
 need(assessment.get('first_call_attempt_id')==terminal['new_attempt_ids'][0] and assessment.get('generation')==subject['generation'],'BATCH_ASSESSMENT_IDENTITY_CHANGED')
 refs=assessment.get('outcome_evidence_refs')
 need(isinstance(refs,list) and bool(refs),'BATCH_FIRST_CALL_OUTCOME_EVIDENCE_REQUIRED')
 for ref in refs:checked(root,ref)
 return assessment

def check_previous_batch(root,subject):
 conditions=json.loads(checked(root,{'path':CONDITIONS,'bytes':contained(root,CONDITIONS).stat().st_size,'sha256':CONDITIONS_SHA}))
 pause=conditions.get('empty_cache_pause_predecessor',{})
 if subject['previous_batch_assessment_ref']==pause.get('assessment_ref'):
  return check_empty_cache_pause(root,subject,pause)
 recovery=conditions.get('recovered_predecessor',{})
 if subject['previous_batch_assessment_ref']==recovery.get('failure_assessment_ref'):
  return check_recovered_predecessor(root,subject,recovery)
 assessment=json.loads(checked(root,subject['previous_batch_assessment_ref']));independent=json.loads(checked(root,subject['previous_batch_independent_ref']));need(str(independent.get('status','')).startswith('INDEPENDENTLY_VERIFIED_BOUNDED_BATCH_'),'SUBSTANTIVE_PREVIOUS_BATCH_ASSESSMENT_REQUIRED')
 conditions=json.loads(checked(root,{'path':CONDITIONS,'bytes':contained(root,CONDITIONS).stat().st_size,'sha256':CONDITIONS_SHA}))
 for key in ('batch4_assessment_ref','batch4_independent_ref'):checked(root,conditions[key])
 need(assessment.get('next_batch_authorized')is False and independent.get('next_batch_authorized')is False,'PREVIOUS_ASSESSMENT_NOT_NEW_APPROVAL')
 need(independent.get('ack_removed')is True and independent.get('original_stop_preserved')is True,'PREVIOUS_BATCH_CLEANUP_NOT_VERIFIED')
 terminal_path=assessment.get('terminal_path');need(isinstance(terminal_path,str),'PREVIOUS_TERMINAL_PATH_REQUIRED');terminal_ref={'path':terminal_path,'bytes':contained(root,terminal_path).stat().st_size,'sha256':assessment['terminal_sha256']};terminal=json.loads(checked(root,terminal_ref))
 need(terminal.get('status')=='COMPLETED' and terminal.get('ack_removed')is True and terminal.get('stop_request_unchanged')is True,'PREVIOUS_BATCH_NOT_CLOSED_SUCCESSFULLY')
 need(terminal_ref in independent.get('evidence_refs',[]),'INDEPENDENT_PREVIOUS_TERMINAL_NOT_BOUND')
 for ref in independent['evidence_refs']:checked(root,ref)
 need(assessment.get('counts')==independent.get('counts') and assessment.get('cell_charged_attempts')==independent.get('cell_charged_attempts'),'PREVIOUS_CAPS_ACCOUNTING_MISMATCH')
 outcomes=assessment.get('outcomes');need(isinstance(outcomes,list) and outcomes and {x['attempt_id'] for x in outcomes}==set(terminal['new_attempt_ids']),'PREVIOUS_FULL_BATCH_OUTCOMES_REQUIRED')
 for outcome in outcomes:
  qualification=outcome.get('qualification',{});need(qualification.get('benchmark_eligible')is True and qualification.get('qualification_errors')==[] and qualification.get('query_correct')is True,'PREVIOUS_OUTCOME_REQUIRES_NATIVE_REVIEW')
 terminals=[]
 for name in ('calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v4','calibration-bounded-batch-v5'):
  folder=root/'evidence/control'/name
  if folder.exists():
   for directory in folder.iterdir():
    path=directory/'terminal.json';need(path.is_file() and not path.is_symlink(),'PREVIOUS_BATCH_STILL_OPEN');value=json.loads(path.read_bytes());terminals.append((value['completed_utc_ns'],str(path.relative_to(root))))
 need(terminals and max(terminals)[1]==terminal_path,'LATEST_CLOSED_BATCH_ASSESSMENT_REQUIRED')
 return assessment,independent

def validate_subject(root,subject,review):
 need(set(subject)=={'schema_version','run_id','runner_ref','conditions_ref','stop_request_ref','generation','controller_identity','runtime_binding_ref','runtime_review_ref','runtime_reference_bindings','command','context_refs','native_state_sha256','max_new_attempts','first_call_assessment_ref','previous_batch_assessment_ref','previous_batch_independent_ref'},'ONE_CALL_SUBJECT_FIELDS')
 need(subject['schema_version']==1,'ONE_CALL_SCHEMA')
 need(subject['runner_ref']['sha256']==digest(Path(__file__).read_bytes()),'ONE_CALL_RUNNER_CHANGED');checked(root,subject['runner_ref'])
 need(subject['conditions_ref']['path']==CONDITIONS and subject['conditions_ref']['sha256']==CONDITIONS_SHA,'ONE_CALL_CONDITIONS_CHANGED');conditions=json.loads(checked(root,subject['conditions_ref']));checked(root,conditions['controller_ref'])
 need(subject['stop_request_ref']['path']=='evidence/control/stop-request.json','ONE_CALL_STOP_PATH');checked(root,subject['stop_request_ref'])
 need(subject['stop_request_ref']==conditions['stop_request_ref'],'BATCH_ORIGINAL_STOP_CHANGED')
 need(subject['first_call_assessment_ref']==conditions['first_call_assessment_ref'],'BATCH_EXACT_ACTUAL_FIRST_ASSESSMENT_REQUIRED')
 limit=reviewed_limit(subject)
 need(subject['command']==['calibration','--root',str(root),'--limit',str(limit)],'ONE_CALL_COMMAND_SCOPE')
 check_first_assessment(root,subject);check_previous_batch(root,subject)
 refs=subject['context_refs'];need(isinstance(refs,list) and 0<len(refs)<=1000,'ONE_CALL_CONTEXT_SIZE');paths=[r['path'] for r in refs];need(len(set(paths))==len(paths),'ONE_CALL_DUPLICATE_CONTEXT')
 for ref in refs:checked(root,ref)
 need(review.get('status')==REVIEW_STATUS and review.get('subject_sha256')==digest(encoded(subject)) and type(review.get('max_new_attempts')) is int and review.get('max_new_attempts')==limit and review.get('first_call_assessment_ref')==subject['first_call_assessment_ref'] and review.get('previous_batch_assessment_ref')==subject['previous_batch_assessment_ref'] and review.get('previous_batch_independent_ref')==subject['previous_batch_independent_ref'] and review.get('root_execution_only') is True,'ONE_CALL_ACTUAL_FUTURE_REVIEW_REQUIRED')


GATES=('verify-local','freeze-source','build','forecast','inputs','input-heads','references','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping')
RUNTIME_ROLES=('native_equivalence_ref','native_equivalence_action_ref','deployment_index_ref','config_ref','source_freeze_ref','build_manifest_ref')

def local_reference(root,path):
 path=Path(path);path=path if path.is_absolute() else root/path
 need(path.is_relative_to(root),'BATCH_CONTEXT_OUTSIDE_ROOT');relative=path.relative_to(root)
 actual=contained(root,str(relative));raw=actual.read_bytes()
 return {'path':str(relative),'bytes':len(raw),'sha256':digest(raw)}

def runtime_metadata(root):
 """Locate admitted old runtime through the actual binding, never current hashes."""
 from calibration_epoch_runtime import load_context,BINDING
 need(BINDING=='python/calibration_epoch_runtime_binding.json','BATCH_RUNTIME_BINDING_PATH')
 binding_ref=local_reference(root,BINDING);context=load_context(root)
 need(context is not None,'BATCH_ACTUAL_RUNTIME_CONTEXT_REQUIRED')
 generation=context.generation();identity={k:getattr(generation,k) for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')}
 need(context.identity==context.document['runtime_identity']==context.manifest['generation']==identity,'BATCH_RUNTIME_IDENTITY_JOIN')
 current_freeze=local_reference(root,'evidence/source/freeze.json');current_build=local_reference(root,'evidence/build/manifest.json')
 build=json.loads(checked(root,current_build))
 need(build.get('source_freeze_sha256')==current_freeze['sha256'],'BATCH_CURRENT_BUILD_SOURCE_JOIN')
 need(build.get('package_sha256')==identity['worker_package_sha256'] and build.get('telemetry_layer_sha256')==identity['telemetry_layer_sha256'],'BATCH_CURRENT_NATIVE_PACKAGES_CHANGED')
 controller_identity={'source_freeze_sha256':current_freeze['sha256'],'build_manifest_sha256':current_build['sha256']}
 original_epoch=context.document['original_epoch_manifest_ref']
 expected_epoch=str((generation.directory/'calibration-epoch.json').relative_to(root))
 need(original_epoch['path']==expected_epoch,'BATCH_RUNTIME_EPOCH_NAMESPACE')
 bindings={'epoch_manifest':{'original':original_epoch,'snapshot':context.mapped(original_epoch)}}
 for key in RUNTIME_ROLES:
  original=context.manifest[key];mapped=context.mapped(original)
  need(original['sha256']==mapped['sha256'] and original['bytes']==mapped['bytes'],'BATCH_NONIDENTICAL_RUNTIME_SNAPSHOT')
  checked(root,mapped);bindings[key]={'original':original,'snapshot':mapped}
 need(json.loads(checked(root,bindings['epoch_manifest']['snapshot']))==context.manifest,'BATCH_RUNTIME_MANIFEST_SNAPSHOT_JOIN')
 review_ref=context.document['review_ref'];checked(root,review_ref)
 refs=[current_freeze,current_build,local_reference(root,'config/campaign.json'),local_reference(root,'evidence/orders/calibration.json'),binding_ref,review_ref]
 refs.extend(row['snapshot'] for row in context.document['reference_map'])
 refs.extend(row['snapshot'] for row in bindings.values())
 by_path={}
 for ref in refs:
  checked(root,ref);need(ref['path'] not in by_path or by_path[ref['path']]==ref,'BATCH_CONTEXT_REFERENCE_CONFLICT');by_path[ref['path']]=ref
 return {'generation':identity,'controller_identity':controller_identity,'runtime_binding_ref':binding_ref,'runtime_review_ref':review_ref,'runtime_reference_bindings':bindings},[by_path[p]for p in sorted(by_path)]

def native_preflight(root,subject,campaign,controller):
 from calibration_epoch_admission import load_admitted_epoch
 cfg=campaign.configuration(root);campaign.launch_preconditions(root)
 metadata,context_refs=runtime_metadata(root)
 need(all(subject[k]==v for k,v in metadata.items()),'BATCH_CURRENT_CONTROLLER_OR_PINNED_RUNTIME_CHANGED')
 required={r['path']for r in context_refs}
 for name in GATES:
  gate=campaign.require_gate(root,name);required.add(str(campaign.gate_path(root,name).relative_to(root)));required.add(gate['receipt_path'])
 records=controller.read_records(controller.ledger_path(root,'calibration'));order=json.loads((root/'evidence/orders/calibration.json').read_bytes())
 view=load_admitted_epoch(root,cfg,order,records)
 need(view.runtime_identity==subject['generation'],'ONE_CALL_EPOCH_GENERATION_CHANGED')
 need(not any(s.pending for s in view.states.values()),'ONE_CALL_PENDING_INVOCATION')
 dispatch={r['attempt_id']:r for r in records if r['record_type']=='DISPATCH'}
 for r in records:
  if r.get('record_type')!='OUTCOME' or r['attempt_id'] not in view.current_ids:continue
  need(controller.unexpected_recorder_failure('calibration',r) is None,'ONE_CALL_CURRENT_RECORDER_FATAL')
  bad=r.get('qualification',{}).get('qualification_errors') or (r.get('observation',{}).get('query_success') and r.get('qualification',{}).get('query_correct') is False) or controller.terminal_failure_requires_review(r.get('observation',{}))
  need(not bad or controller.is_partial_audit_incomplete_outcome(root,r,dispatch[r['attempt_id']]),'ONE_CALL_CURRENT_IDENTITY_CORRECTNESS_FATAL')
 actual_refs={r['path']:r for r in subject['context_refs']}
 need(required<=set(actual_refs),'ONE_CALL_FUTURE_CONTEXT_INCOMPLETE')
 for ref in context_refs:need(actual_refs.get(ref['path'])==ref,'BATCH_REQUIRED_CONTEXT_BYTES_CHANGED')
 budget=controller.assert_dispatch_budget(root,cfg,'calibration')
 state={'charged_attempt_ids':sorted(view.charged),'carried_cell_ids':sorted(view.carried),'current_attempt_ids':sorted(view.current_ids),'budget':budget,'controller_identity':metadata['controller_identity'],'runtime_binding_sha256':metadata['runtime_binding_ref']['sha256']}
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
  validate_subject(root,subject,review);native_preflight(root,subject,campaign,controller);require_restored_cache(root,campaign.configuration(root))
 with guard.reserve_guards(campaign.configuration(root)):
  result=transaction(root,subject,invoke,validate,own_lock,approval=review)
 need(borrowed['calls']==1,'ONE_CALL_NATIVE_LOCK_NOT_USED')
 return result

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--subject',required=True,type=Path);p.add_argument('--review',required=True,type=Path);args=p.parse_args()
 root=Path(args.root).resolve(strict=True)
 def input_path(value,prefix):
  value=Path(value);value=value if value.is_absolute() else root/value
  need(value.is_relative_to(root),'BATCH_INPUT_OUTSIDE_ROOT');relative=value.relative_to(root)
  need(relative.is_relative_to(prefix),'BATCH_INPUT_NAMESPACE');return contained(root,str(relative))
 subject=json.loads(input_path(args.subject,'evidence/qualification/calibration-bounded-batch-subjects-v5').read_bytes());review=json.loads(input_path(args.review,'evidence/qualification').read_bytes());print(json.dumps(execute(root,subject,review),sort_keys=True))


def validate_recovered_records(rows,terminal,resolution_terminal,auditor_row,attempt):
    need(terminal.get('status')=='FAILED' and terminal.get('ack_removed')is True and terminal.get('stop_request_unchanged')is True,'RECOVERED_PREDECESSOR_NOT_EXACT_CLOSED_FAILURE')
    ids=terminal['new_attempt_ids'];need(len(ids)==17 and len(set(ids))==17 and ids[-1]==attempt,'RECOVERED_EXACT_SEVENTEEN_CHARGES')
    for aid in ids:
        dispatch=[x for x in rows if x.get('record_type')=='DISPATCH' and x.get('attempt_id')==aid]
        settled=[x for x in rows if x.get('record_type')in ('OUTCOME','RESOLUTION') and x.get('attempt_id')==aid]
        need(len(dispatch)==len(settled)==1,'RECOVERED_MISSING_DUPLICATE_OR_PENDING')
        row=settled[0]
        if aid==attempt:
            need(row.get('record_type')=='RESOLUTION' and row.get('outcome')=='PROVEN_NONEXECUTION_BEFORE_SEND' and row.get('attempt_cap_refunded')is False and digest((json.dumps(row,sort_keys=True,separators=(',',':'))+'\n').encode())==resolution_terminal.get('resolution_sha256'),'RECOVERED_TYPED_RESOLUTION_CHANGED')
            need(not any(key in row for key in ('observation','duration_ms','application_duration_ms')),'RECOVERED_NO_FAKE_TIMINGS')
        else:
            q=row.get('qualification',{});need(row.get('record_type')=='OUTCOME' and q.get('benchmark_eligible')is True and q.get('query_correct')is True and q.get('qualification_errors')==[],'RECOVERED_OTHER_ATTEMPT_NOT_ELIGIBLE')
    need(auditor_row.get('record_type')=='OUTCOME' and auditor_row.get('session_id')=='ff8fa07b-fff4-4d53-b9ba-6d715c7fef7d' and auditor_row.get('terminal_status')=='PARTIAL','RECOVERED_AUDITOR_NOT_SETTLED')
    return ids

def check_recovered_predecessor(root,subject,recovery):
    need(subject['previous_batch_independent_ref']==recovery['resolution_assessment_ref'],'RECOVERED_EXACT_INDEPENDENT_ASSESSMENT_REQUIRED')
    docs={k:json.loads(checked(root,v)) for k,v in recovery.items() if k.endswith('_ref') and k!='auditor_row_ref'}
    for name in ('failure_assessment_ref','resolution_assessment_ref','auditor_assessment_ref'):need(docs[name].get('next_query_or_batch_authorized',False)is False,'RECOVERY_NOT_NEW_APPROVAL')
    need(docs['resolution_terminal_ref'].get('status')=='EXACT_LOCAL_PRESEND_RESOLUTION_APPENDED_NO_REFUND','RECOVERED_RESOLUTION_TERMINAL')
    need(docs['resolution_assessment_ref'].get('status')=='ACTUAL_EXACT_PRESEND_RESOLUTION_AND_FROZEN_V5_CONSUMER_VALIDATED','RECOVERED_RESOLUTION_ASSESSMENT')
    auditor=docs['auditor_assessment_ref'];need(auditor.get('status')=='INDEPENDENTLY_VERIFIED_ACTUAL_FF8_ORIGINAL_SESSION_PARTIAL_NOT_CAMPAIGN_ADMISSION' and auditor.get('refunds_or_caps_changed')is False,'RECOVERED_AUDITOR_ASSESSMENT')
    terminal=docs['failed_terminal_ref'];raw,ids=snapshot(root);checkpoint=recovery['settled_query_checkpoint']
    need(len(raw)==checkpoint['bytes'] and digest(raw)==checkpoint['sha256'],'RECOVERED_QUERY_CHECKPOINT_CHANGED')
    need(digest(raw[:31338422])==terminal['after_ledger_sha256'],'RECOVERED_ORIGINAL_FAILED_PREFIX_CHANGED')
    rows=[json.loads(x)for x in raw.splitlines()];auditor_raw=checked(root,recovery['auditor_row_ref']);auditor_row=json.loads(auditor_raw)
    validate_recovered_records(rows,terminal,docs['resolution_terminal_ref'],auditor_row,recovery['attempt_id'])
    analysis=auditor['analysis_ledger'];analysis_raw=contained(root,analysis['path']).read_bytes()
    need(len(analysis_raw)>=analysis['after_prefix_bytes'] and digest(analysis_raw[:analysis['after_prefix_bytes']])==analysis['after_prefix_sha256'] and analysis_raw[analysis['before_prefix_bytes']:analysis['after_prefix_bytes']]==auditor_raw,'RECOVERED_AUDITOR_LEDGER_PREFIX_CHANGED')
    allterminals=[]
    for name in ('calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v4','calibration-bounded-batch-v5'):
      folder=root/'evidence/control'/name
      if folder.exists():
       for directory in folder.iterdir():
        value=json.loads(contained(root,str((directory/'terminal.json').relative_to(root))).read_bytes());allterminals.append((value['completed_utc_ns'],str((directory/'terminal.json').relative_to(root))))
    need(allterminals and max(allterminals)[1]==recovery['failed_terminal_ref']['path'],'RECOVERED_PREDECESSOR_NOT_LATEST')
    return docs['failure_assessment_ref'],docs['resolution_assessment_ref']




def validate_empty_pause(assessment,terminal,intent,native,raw,ids):
 need(assessment.get('status')=='INDEPENDENTLY_VERIFIED_BOUNDED_BATCH_ZERO_DISPATCH_LOCAL_ARCHIVE_CACHE_PAUSE' and assessment.get('next_batch_authorized')is False and assessment.get('retry_allowed')is False,'EXACT_ZERO_CACHE_PAUSE_ASSESSMENT')
 need(terminal.get('status')=='COMPLETED' and terminal.get('ack_removed')is True and terminal.get('stop_request_unchanged')is True and terminal.get('error')is None and terminal.get('new_attempt_ids')==[],'EXACT_EMPTY_CLEAN_TRANSACTION')
 need(native.get('schema_version')==3 and native.get('status')=='SUCCEEDED'and native.get('operation')=='calibration' and native.get('exit_code')==0,'EXACT_NATIVE_CACHE_PAUSE_ACTION')
 expected={'block':'calibration','new_attempts':0,'reason':'VERIFIED_ARCHIVE_OR_LOCAL_HEADROOM_REQUIRES_RECOVERY','retry_allowed':False,'state':'PAUSED_LOCAL_ARCHIVE_CACHE'}
 need(type(native.get('result',{}).get('new_attempts'))is int and native.get('result')==expected==assessment.get('native_result'),'EXACT_NATIVE_ZERO_CACHE_PAUSE')
 need(assessment.get('outcomes')==[]and assessment.get('new_attempt_ids')==[],'NO_FAKE_EMPTY_OUTCOMES')
 need(len(ids)==232 and ids==intent.get('before_dispatches') and terminal.get('before_dispatch_count')==terminal.get('after_dispatch_count')==232,'CACHE_PAUSE_DISPATCH_IDS_CHANGED')
 need(digest(raw)==intent.get('before_ledger_sha256')==terminal.get('after_ledger_sha256')==assessment['ledger_checkpoint_ref']['sha256']and len(raw)==assessment['ledger_checkpoint_ref']['bytes'],'CACHE_PAUSE_LEDGER_CHANGED')
 need(terminal.get('subject_sha256')==intent.get('subject_sha256')==assessment.get('subject_sha256'),'CACHE_PAUSE_SUBJECT_JOIN')
 return True

def require_restored_cache(root,cfg):
 import remote_archive
 value=remote_archive.policy(root,cfg);need(value is not None,'ACTUAL_CACHE_POLICY_REQUIRED')
 allocation=remote_archive.original_proof_allocation(root,value)
 with remote_archive._lock(root):
  manifests=remote_archive._manifests(root,True,active_only=True)
  for pointer,record in manifests:
   folder=contained(root,pointer['path']).parent/'transactions'
   need(not any(not (p.parent/'terminal.json').exists()for p in folder.glob('*/intent.json')),'CACHE_RESTORE_TRANSACTION_PENDING')
  total,pinned=remote_archive._local_usage(root,manifests)
  free=remote_archive.shutil.disk_usage(root).free
  need(total<=allocation['trace_allowance_bytes']and free>=value['min_free_bytes'],'ACTUAL_CACHE_OR_HEADROOM_NOT_RESTORED')
 return {'cache_policy':True,'combined_cap_preserved':allocation['approved_total_bytes']}

def check_empty_cache_pause(root,subject,pause):
 need(subject['previous_batch_independent_ref']==pause['assessment_ref'],'EXACT_EMPTY_PAUSE_INDEPENDENT_REQUIRED')
 assessment=json.loads(checked(root,pause['assessment_ref']))
 for reference in pause['evidence_refs']:checked(root,reference)
 terminal=json.loads(checked(root,pause['transaction_terminal_ref']));intent=json.loads(checked(root,pause['transaction_intent_ref']));native=json.loads(checked(root,pause['native_action_terminal_ref']))
 raw,ids=snapshot(root);validate_empty_pause(assessment,terminal,intent,native,raw,ids)
 conditions=json.loads(checked(root,{'path':CONDITIONS,'bytes':contained(root,CONDITIONS).stat().st_size,'sha256':CONDITIONS_SHA}));history=conditions['recovered_predecessor']
 for key,reference in history.items():
  if key.endswith('_ref'):checked(root,reference)
 validate_recovered_records([json.loads(line)for line in raw.splitlines()],json.loads(checked(root,history['failed_terminal_ref'])),json.loads(checked(root,history['resolution_terminal_ref'])),json.loads(checked(root,history['auditor_row_ref'])),history['attempt_id'])
 # Same original STOP and complete context inputs; historical 5974/ff8 chain remains bound in conditions.
 checked(root,assessment['stop_ref'])
 need(not (root/'evidence/control/stop-resumed.json').exists()and not (root/'evidence/control/stop-resumed.json').is_symlink(),'CACHE_PAUSE_ACK_LEFTOVER')
 terminals=[]
 for name in ('calibration-bounded-batch-v2','calibration-bounded-batch-v3','calibration-bounded-batch-v4','calibration-bounded-batch-v5'):
  folder=root/'evidence/control'/name
  if folder.exists():
   for directory in folder.iterdir():
    path=directory/'terminal.json';value=json.loads(contained(root,str(path.relative_to(root))).read_bytes());terminals.append((value['completed_utc_ns'],str(path.relative_to(root))))
 need(terminals and max(terminals)[1]==pause['transaction_terminal_ref']['path'],'EMPTY_PAUSE_NOT_LATEST')
 return assessment,assessment

if __name__=='__main__':main()
