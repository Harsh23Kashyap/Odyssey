"""One reviewed stress attempt. Pending baseline refuses before ACK/CLI/network."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,sys,uuid
HERE=Path(__file__).resolve().parent
FLAGS=('query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success','benchmark_eligible')
RESOURCE_FAILURES={'OOM','TIMEOUT','STORAGE_EXHAUSTED','LOCAL_STORAGE_EXHAUSTED','ENGINE_MEMORY_EXHAUSTED'}
class StressGuardError(RuntimeError):pass
def need(condition,code):
 if not condition:raise StressGuardError(code)
def sha(p):
 p=Path(p);need(p.is_file() and not p.is_symlink(),'UNSAFE_OR_MISSING_FILE')
 return hashlib.sha256(p.read_bytes()).hexdigest()
def jb(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def load_module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def protected_file_snapshot(path):
 path=Path(path)
 return {'exists':path.exists(),'bytes':path.read_bytes() if path.exists() else None}

def verify_protected_files(root,snapshots):
 for rel,expected in snapshots.items():
  path=Path(root)/rel
  need(path.exists() is expected['exists'],'OTHER_BLOCK_LEDGER_EXISTENCE_CHANGED:'+rel)
  if expected['exists']:need(path.read_bytes()==expected['bytes'],'OTHER_BLOCK_LEDGER_CHANGED:'+rel)

def validate_baseline_manifest(value):
 need(value.get('status')=='ROOT_REVIEWED_STRESS_BASELINE' and isinstance(value.get('reviewer'),str) and value['reviewer'].strip(),'STRESS_BASELINE_PENDING_ROOT_REVIEW')
 exact={'scope':'STRESS_ONE_ATTEMPT_ONLY','global_ceiling':15584,'shared_stress_allocation':51,'local_cell_cap':2,'max_query_attempts':1,'max_new_sessions':2,'max_stress_cells':16,'auditor_session_ceiling':1536,'required_readiness_cells':40,'main_campaign_admitted':False,'reserve_access':False}
 need(all(type(value.get(k)) is type(v) and value[k]==v for k,v in exact.items()),'STRESS_LIMIT_OR_SCOPE_CHANGED')
 pins=value.get('required_file_pins');counts=value.get('expected_counters')
 need(isinstance(pins,dict) and bool(pins) and isinstance(counts,dict),'STRESS_BASELINE_PINS_OR_COUNTERS_PENDING')
 for name in ('source_freeze_sha256','build_manifest_sha256','canonical_qualification_sha256','stop_request_sha256'):
  h=value.get(name);need(isinstance(h,str) and len(h)==64 and all(c in '0123456789abcdef' for c in h),'STRESS_CONTEXT_HASH_INVALID')
 for k in ('global_dispatches','shared_stress_dispatches','stress_dispatches','stress_outcomes','auditor_dispatches','auditor_outcomes'):
  need(type(counts.get(k)) is int and counts[k]>=0,'STRESS_COUNTER_INVALID')
 need(counts['stress_dispatches']==counts['stress_outcomes'] and counts['auditor_dispatches']==counts['auditor_outcomes'],'UNSETTLED_BASELINE')
 return value

def classify_outcome(outcome,terminal_state):
 need(outcome.get('record_type')=='OUTCOME' and outcome.get('block')=='stress','STRESS_OUTCOME_SCOPE_INVALID')
 q=outcome.get('qualification') or {}
 if all(q.get(k) is True for k in FLAGS) and q.get('qualification_errors')==[]:
  observation=outcome.get('observation') or {}
  need(observation.get('query_success') is True and observation.get('correctness_success') is True,'SUCCESS_OBSERVATION_QUERY_OR_CORRECTNESS_FAILED')
  need(terminal_state.get('feasibility_status')=='FEASIBLE_COMPLETE','SUCCESS_NOT_COMPLETE_IN_PRODUCTION_STATE')
  return 'FEASIBLE_COMPLETE'
 category=(outcome.get('observation',{}).get('failure') or {}).get('category')
 need(category in RESOURCE_FAILURES,'NONRESOURCE_OR_UNKNOWN_FAILURE_REQUIRES_RECOVERY')
 need((q.get('identity_complete') is True or q.get('failure_identity_complete') is True) and q.get('platform_join_complete') is True,'RESOURCE_FAILURE_IDENTITY_OR_PLATFORM_MISSING')
 feasibility=terminal_state.get('feasibility_status')
 need(feasibility in ('UNKNOWN','CONFIRMED_INFEASIBLE_IN_CAPTURE'),'RESOURCE_FAILURE_STATE_CONFLICT')
 if feasibility=='CONFIRMED_INFEASIBLE_IN_CAPTURE':return feasibility
 need(terminal_state.get('terminal_status')=='INCOMPLETE','UNKNOWN_CAP_EXHAUSTION_REQUIRES_RECOVERY')
 return 'RESOURCE_FAILURE_REVIEW_BEFORE_SECOND_ATTEMPT'

def zero_dispatch_cache_hold(documents,dispatch_delta,outcome_delta,analysis_unchanged):
 for doc in documents:
  value=doc.get('result',doc)
  if isinstance(value,dict) and value.get('state')=='PAUSED_LOCAL_ARCHIVE_CACHE':
   need(dispatch_delta==outcome_delta==0 and analysis_unchanged and type(value.get('new_attempts')) is int and value['new_attempts']==0 and value.get('retry_allowed') is False,'CACHE_HOLD_HAS_CHANGED_OR_AMBIGUOUS_CHARGES')
   return True
 return False

def exercise_owned_ack(owner,batch_dir,config,create,action):
    """Reuse reviewed V6 archival/fallback cleanup across the full owned interval."""
    ack=owner.root/'evidence/control/stop-resumed.json'
    need(not ack.exists(),'ACK_ALREADY_PRESENT')
    owner._stress_ack_create_attempted=False
    primary=None
    try:
        create()
        return action()
    except BaseException as error:
        primary=error
        owner._retire_owned_ack_after_exception(ack,batch_dir,config,error,
            created_by_this_locked_call=owner._stress_ack_create_attempted)
        raise
    finally:
        if owner._stress_ack_create_attempted and ack.exists():
            try:owner._archive_ack_under_locks(ack,batch_dir,config)
            except BaseException as error:
                owner._retire_owned_ack_after_exception(ack,batch_dir,config,error,
                    created_by_this_locked_call=True)
                if primary is not None:primary.add_note('STRESS_ACK_RETIREMENT_FAILED:'+type(error).__name__)
                else:raise

def unique(rows,kind):
 selected=[r for r in rows if r.get('record_type')==kind];result={r.get('attempt_id') or r.get('session_id'):r for r in selected}
 need(len(result)==len(selected) and all(isinstance(k,str) and k for k in result),'DUPLICATE_OR_INVALID_LEDGER_ROWS')
 return result

class StressSupervisor:
 def __init__(self,root,baseline_path,baseline_sha):
  self.root=Path(root).resolve();self.baseline_path=Path(baseline_path).resolve()
  need(self.baseline_path.is_relative_to(HERE),'BASELINE_OUTSIDE_REVIEW_PACKAGE')
  need(sha(self.baseline_path)==baseline_sha,'BASELINE_HASH_MISMATCH')
  self.baseline=validate_baseline_manifest(json.loads(self.baseline_path.read_bytes()))
  sys.path.insert(0,str(self.root/'python'))
  import campaign,controller
  self.campaign=campaign;self.controller=controller
  pins=json.loads((HERE/'source-reuse-pins.json').read_bytes());self.reuse_pins=pins
  helper=self.root/pins['v5_path'];need(sha(helper)==pins['v5_sha256'],'REVIEWED_V6_HELPER_CHANGED')
  self.v5=load_module('stress_pinned_ack_helpers',helper)
  self.audit=load_module('stress_block_audit',HERE/'audit_stress_sessions.py')
  need(sha(HERE/'audit_stress_sessions.py')==pins['stress_auditor_sha256'],'STRESS_AUDITOR_SOURCE_CHANGED')
  self.run_id=str(uuid.uuid4());self.run_dir=HERE/'runs'/self.run_id;self.progress_path=self.run_dir/'progress.jsonl'
  self.owner=object.__new__(self.v5.SupervisedReadinessDriver)
  self.owner.root=self.root;self.owner.campaign=campaign;self.owner.controller=controller
  self.owner.run_id=self.run_id;self.owner.run_dir=self.run_dir;self.owner.progress_path=self.progress_path
  self.owner.qualification_sha=self.baseline['canonical_qualification_sha256']

 def snapshot(self):
  b=self.baseline
  required=('config/campaign.json','python/controller.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/stress.json','evidence/orders/readiness.json','evidence/gates/readiness.json','evidence/gates/platform-readiness.json','evidence/gates/operator-mapping.json','evidence/gates/deploy.json',str((HERE/'stress_supervisor.py').relative_to(self.root)),str((HERE/'audit_stress_sessions.py').relative_to(self.root)),str((HERE/'source-reuse-pins.json').relative_to(self.root)))
  need(all(rel in b['required_file_pins'] for rel in required),'REQUIRED_BASELINE_FILE_PIN_ABSENT')
  for rel,h in b['required_file_pins'].items():
   path=Path(rel);need(not path.is_absolute() and '..' not in path.parts and 'reserve' not in path.parts and 'sealed-reserve' not in path.parts,'BASELINE_PATH_SCOPE_INVALID');need(sha(self.root/path)==h,'STRESS_BASELINE_FILE_CHANGED:'+rel)
  for rel,key in [('evidence/source/freeze.json','source_freeze_sha256'),('evidence/build/manifest.json','build_manifest_sha256'),('evidence/qualification/telemetry-allocation-x86.json','canonical_qualification_sha256')]:need(b['required_file_pins'][rel]==b[key],'BASELINE_CONTEXT_PIN_DISAGREES')
  for name in ('prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads','deploy','readiness','platform-readiness','operator-mapping'):self.campaign.require_gate(self.root,name)
  cfg=self.campaign.configuration(self.root)
  need(cfg['blocks']['stress']=={'cap':2,'cells':16,'conditioning':0,'retained':1,'seed':3102},'STRESS_DEFINITION_CHANGED')
  readiness=self.controller.read_records(self.controller.ledger_path(self.root,'readiness'))
  order=json.loads((self.root/'evidence/orders/readiness.json').read_bytes())
  cohort=self.controller.deployment_generation_cohort(self.root,cfg,'readiness',order,readiness,require_restart_review=True)
  ids=cohort['current_attempt_ids'] if cohort else None
  states=self.controller.cell_terminal_states(cfg['blocks']['readiness'],order,readiness,ids)
  need(len(states)==40 and all(s['feasibility_status']=='FEASIBLE_COMPLETE' for s in states.values()),'READINESS_NOT_FORTY_COMPLETE')
  protected={}
  for block in cfg['blocks']:
   if block=='reserve':continue
   path=self.controller.ledger_path(self.root,block);raw=path.read_bytes() if path.exists() else b''
   rows=self.controller.read_records(path);ds=unique(rows,'DISPATCH');terms={**unique(rows,'OUTCOME'),**unique(rows,'RESOLUTION')}
   need(set(ds)==set(terms),'UNRESOLVED_WORKER_BEFORE_STRESS:'+block)
   if block!='stress':protected[str(path.relative_to(self.root))]=protected_file_snapshot(path)
  stresspath=self.controller.ledger_path(self.root,'stress');rows=self.controller.read_records(stresspath)
  analysis=self.controller.read_records(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
  ad=unique(analysis,'DISPATCH');ao=unique(analysis,'OUTCOME');need(set(ad)==set(ao),'UNRESOLVED_ANALYSIS_BEFORE_STRESS')
  budget=self.controller.shared_budget_summary(self.root,cfg)
  counts={'global_dispatches':budget['total_dispatches'],'shared_stress_dispatches':budget['blocks']['stress']['dispatches'],'stress_dispatches':len(unique(rows,'DISPATCH')),'stress_outcomes':len(unique(rows,'OUTCOME'))+len(unique(rows,'RESOLUTION')),'auditor_dispatches':len(ad),'auditor_outcomes':len(ao)}
  need(counts==b['expected_counters'],'STRESS_COUNTER_BASELINE_CHANGED')
  need(budget['attempt_ceiling']==15584 and budget['blocks']['stress']['allocation']==51 and budget['remaining_global']>=3 and budget['blocks']['stress']['remaining']>=1 and counts['auditor_dispatches']+2<=1536,'STRESS_BUDGET_HEADROOM_UNAVAILABLE')
  stressorder=json.loads((self.root/'evidence/orders/stress.json').read_bytes())
  need(len(stressorder)==16 and all(c['query'] in ('Q1','Q6','Q9','Q18') and c['scale_factor'] in (1,10) and c['target_partitions'] in (1,2) and c['memory_mb']==1769 for c in stressorder),'STRESS_ORDER_SCOPE_CHANGED')
  state={c['cell_id']:self.controller.CellState(cfg['blocks']['stress'],[r for r in rows if r['cell_id']==c['cell_id']],cell_id=c['cell_id']) for c in stressorder}
  planned=next((c['cell_id'] for c in stressorder if state[c['cell_id']].can_dispatch()),None)
  need(planned is not None,'NO_DISPATCHABLE_STRESS_CELL')
  return {'config':cfg,'counts':counts,'planned_cell':planned,'order':stressorder,'rows':rows,'analysis':analysis,'protected':protected,'stress_raw':stresspath.read_bytes() if stresspath.exists() else b'','analysis_raw':(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()}

 def preflight(self):
  state=self.snapshot()
  return {'status':'STRESS_LOCAL_PREFLIGHT_PASSED_NO_NETWORK','planned_cell':state['planned_cell'],'counts':state['counts'],'query_limit':1,'worker_invocations':0,'aws_calls':0}

 def apply(self):
  self.run_dir.mkdir(parents=True,exist_ok=False);batch=self.run_dir/'batch-01';batch.mkdir()
  def create():
   with self.campaign.campaign_lock(self.root),self.controller.shared_budget_lock(self.root,state['config']):
    checked=self.snapshot();need(checked['counts']==state['counts'] and checked['planned_cell']==state['planned_cell'],'STRESS_CHANGED_BEFORE_ACK')
    stop=self.root/'evidence/control/stop-request.json';need(sha(stop)==self.baseline['stop_request_sha256'],'STOP_REQUEST_CHANGED')
    review={'operation':'ROOT_REVIEWED_STRESS_ONE_ATTEMPT','run_id':self.run_id,'batch':1,'scope':'STRESS_ONLY','planned_cell':state['planned_cell'],'limit':1,'baseline_sha256':sha(self.baseline_path),'counts':state['counts'],'main_campaign_admitted':False}
    reviewpath=batch/'root-reviewed-batch.json';self.campaign.atomic_create_json(reviewpath,review)
    need(not (self.root/'evidence/control/stop-resumed.json').exists(),'ACK_ALREADY_PRESENT_UNDER_LOCK')
    self.owner._stress_ack_create_attempted=True
    self.campaign.atomic_create_json(self.root/'evidence/control/stop-resumed.json',{'campaign_id':state['config']['campaign_id'],'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':sha(stop),'review_path':str(reviewpath.relative_to(self.root)),'review_sha256':sha(reviewpath),'scope':'STRESS_ONLY','query_attempt_limit':1})
    need(self.controller.stop_requested(self.root,state['config']) is None,'ACK_NOT_ACCEPTED')
  state=self.snapshot()
  result=exercise_owned_ack(self.owner,batch,state['config'],create,lambda:self.owner._invoke(batch,'stress-cli','python/campaign.py',['--root',str(self.root),'stress','--limit','1']))
  verify_protected_files(self.root,state['protected'])
  path=self.controller.ledger_path(self.root,'stress');araw=(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes();raw=path.read_bytes() if path.exists() else b''
  need(raw.startswith(state['stress_raw']) and araw.startswith(state['analysis_raw']),'LEDGER_PREFIX_MUTATED')
  rows=self.controller.read_records(path);afterd=unique(rows,'DISPATCH');aftero=unique(rows,'OUTCOME');before=set(unique(state['rows'],'DISPATCH'));new=set(afterd)-before;outcomes=set(aftero)-set(unique(state['rows'],'OUTCOME'))
  docs=self.v5._json_documents(result['stdout'])
  if zero_dispatch_cache_hold(docs,len(new),len(outcomes),araw==state['analysis_raw']):raise StressGuardError('STRESS_CACHE_HOLD_NO_DISPATCH_REQUIRES_RECOVERY')
  need(len(new)==1 and new==outcomes,'STRESS_DISPATCH_OUTCOME_DELTA_INVALID')
  aid=next(iter(new));need(afterd[aid].get('block')=='stress' and afterd[aid]['cell_id']==state['planned_cell'],'STRESS_DISPATCH_OUTSIDE_REVIEW')
  terminal=self.controller.cell_terminal_states(state['config']['blocks']['stress'],state['order'],rows)[state['planned_cell']]
  classification=classify_outcome(aftero[aid],terminal)
  analysis=self.controller.read_records(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER);ads=unique(analysis,'DISPATCH');aos=unique(analysis,'OUTCOME');need(set(ads)==set(aos),'AUDITOR_REMAINS_PENDING_AFTER_STRESS')
  new_sessions=set(ads)-set(unique(state['analysis'],'DISPATCH'));need(len(new_sessions)<=2,'STRESS_SESSION_DELTA_EXCEEDED')
  live=self.controller.shared_budget_summary(self.root,state['config'])
  need(live['total_dispatches']==state['counts']['global_dispatches']+1+len(new_sessions) and live['blocks']['stress']['dispatches']==state['counts']['shared_stress_dispatches']+1,'COMBINED_OR_STRESS_CHARGE_DELTA_INVALID')
  audit_result=None
  if new_sessions:
   need(classification=='FEASIBLE_COMPLETE','FAILED_QUERY_ASSIGNED_AUDIT_REQUIRES_RECOVERY')
   reconciler=self.audit._configure_reconciler(self.root)
   audit_client,binding,binding_sha=self.audit._binding(self.root,reconciler)
   plan=self.audit.build_plan(self.root,sorted(new_sessions),[aid],binding,binding_sha256=binding_sha)
   self.audit._write_json_once(batch/'stress-audit-plan.json',plan)
   session,_,s3,_=self.controller.session_clients(state['config'])
   audit_result=self.audit.audit_plan(self.root,plan,audit_client,binding,s3,batch/'stress-auditor-fullget',binding_sha256=binding_sha)
  else:need(classification!='FEASIBLE_COMPLETE','SUCCESS_WITHOUT_AUDITOR_SESSION')
  need((self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()==araw and path.read_bytes()==raw,'AUDIT_MUTATED_LEDGER')
  report={'status':'STRESS_SLICE_SETTLED_REVIEW_BEFORE_NEXT_SLICE','classification':classification,'attempt_id':aid,'cell_id':state['planned_cell'],'new_worker_attempts':1,'new_sessions':len(new_sessions),'audit':audit_result,'worker_reinvoked':False,'attempt_refunded':False,'next_phase_started':False}
  self.campaign.atomic_create_json(batch/'slice-result.json',report);return report

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,default=Path.cwd());ap.add_argument('--baseline',type=Path,default=HERE/'baseline.pending.json');ap.add_argument('--baseline-sha',required=True);ap.add_argument('--apply',action='store_true');args=ap.parse_args()
 supervisor=StressSupervisor(args.root,args.baseline,args.baseline_sha)
 print(json.dumps(supervisor.apply() if args.apply else supervisor.preflight(),sort_keys=True))
if __name__=='__main__':main()
