"""Evidence-only one reviewed calibration/overhead batch; pending baseline refuses first."""
from pathlib import Path
from cap_policy import installed_policy, validate_resolution, validate as validate_cap_policy, reference as cap_policy_reference, RECOVERY_REFS, OVERRIDES as CAP_OVERRIDES
import contextlib
import cap_policy
import argparse,hashlib,importlib.util,json,sys,uuid
HERE=Path(__file__).resolve().parent
if Path(cap_policy.__file__).resolve()!=HERE/'cap_policy.py':raise ValueError('CAP_POLICY_MODULE_ORIGIN')
BLOCKS={'calibration':{'cap':8,'cells':48,'conditioning':2,'retained':3,'seed':3103},'overhead':{'cap':8,'cells':320,'conditioning':2,'retained':3,'seed':3104}}
BLOCKS['calibration']['approved_cell_caps']=dict(CAP_OVERRIDES)
ALLOCATIONS={'calibration':634,'overhead':2291}
RESOURCE={'OOM','TIMEOUT','STORAGE_EXHAUSTED','LOCAL_STORAGE_EXHAUSTED','ENGINE_MEMORY_EXHAUSTED'}
class GuardError(RuntimeError):pass
def need(v,code):
 if not v:raise GuardError(code)
def sha(path):
 path=Path(path);need(path.is_file() and not path.is_symlink(),'FILE_MISSING_OR_SYMLINK');return hashlib.sha256(path.read_bytes()).hexdigest()
def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def unique(rows,kind):
 selected=[r for r in rows if r.get('record_type')==kind];result={r.get('attempt_id') or r.get('session_id'):r for r in selected};need(len(result)==len(selected) and all(isinstance(k,str) and k for k in result),'DUPLICATE_OR_INVALID_LEDGER_ROWS');return result
def image(path):return {'exists':path.exists(),'raw':path.read_bytes() if path.exists() else None}
def unchanged(root,values):
 for rel,before in values.items():need(image(Path(root)/rel)==before,'PROTECTED_LEDGER_CHANGED:'+rel)
def baseline(value):
 need(value.get('status')=='ROOT_REVIEWED_MEASUREMENT_BASELINE' and isinstance(value.get('reviewer'),str) and value['reviewer'].strip(),'BASELINE_PENDING_ROOT_REVIEW')
 need(value.get('source_verification_adapter')==cap_policy.source_hook.reference(),'SOURCE_VERIFICATION_ADAPTER_REQUIRED')
 block=value.get('block');need(block in BLOCKS,'BLOCK_NOT_ALLOWED');need(value.get('cell_cap_policy')==cap_policy_reference(),'CELL_CAP_POLICY_REQUIRED')
 exact={'scope':block.upper()+'_ONLY','global_ceiling':15584,'auditor_session_ceiling':1536,'max_query_attempts':32,'max_new_sessions':32,'shared_block_allocation':ALLOCATIONS[block],'required_readiness_cells':40,'main_campaign_admitted':False,'reserve_access':False}
 need(all(type(value.get(k)) is type(v) and value[k]==v for k,v in exact.items()),'LIMIT_OR_SCOPE_CHANGED')
 need(isinstance(value.get('required_file_pins'),dict) and value['required_file_pins'] and isinstance(value.get('expected_counters'),dict),'BASELINE_PINS_OR_COUNTERS_PENDING')
 for key in ('global_dispatches','shared_block_dispatches','block_dispatches','block_terminals','analysis_dispatches','analysis_terminals'):
  need(type(value['expected_counters'].get(key)) is int and value['expected_counters'][key]>=0,'COUNTER_INVALID')
 c=value['expected_counters'];need(c['block_dispatches']==c['block_terminals'] and c['analysis_dispatches']==c['analysis_terminals'],'BASELINE_UNSETTLED')
 for key in ('source_freeze_sha256','build_manifest_sha256','canonical_qualification_sha256','stop_request_sha256'):
  h=value.get(key);need(isinstance(h,str) and len(h)==64 and all(ch in '0123456789abcdef' for ch in h),'CONTEXT_PIN_INVALID')
 return value

def batch_allowance(remaining,live,block,analysis_dispatches):
 return min(32,remaining,live['blocks'][block]['remaining'],live['remaining_global']//2,1536-analysis_dispatches)

def attempt_kind(block,request,outcome,qualify):
 """Keep deliberate off treatment and failure outcomes distinct; never modify flags."""
 need(request.get('block')==outcome.get('block')==block,'ATTEMPT_BLOCK_MISMATCH')
 off=block=='overhead' and request.get('cell_id','').endswith('-off')
 need(request.get('trace_enabled') is (not off),'REQUEST_TREATMENT_MISMATCH')
 need(request.get('mode')==('fetch_only' if block=='calibration' else 'capture_only'),'REQUEST_MODE_MISMATCH')
 flags=outcome.get('qualification') or {};obs=outcome.get('observation') or {}
 if flags.get('benchmark_eligible') is True:
  needed=('query_correct','archive_complete','platform_join_complete','identity_complete','cleanup_success')
  need(all(flags.get(k) is True for k in needed) and flags.get('qualification_errors')==[],'ELIGIBLE_FLAGS_INCONSISTENT')
  need(obs.get('query_success') is True and obs.get('correctness_success') is True,'ELIGIBLE_QUERY_INCONSISTENT')
  need(off or flags.get('trace_complete') is True,'REQUIRED_TRACE_INCOMPLETE')
  check=qualify(request,obs,outcome.get('platform') or {},archive_complete=flags['archive_complete'])
  need(check.get('benchmark_eligible') is True,'FROZEN_QUALIFICATION_RECOMPUTE_FAILED')
  return 'ELIGIBLE_OFF' if off else 'ELIGIBLE_INSTRUMENTED'
 category=(obs.get('failure') or {}).get('category')
 if category in RESOURCE and (flags.get('identity_complete') is True or flags.get('failure_identity_complete') is True) and flags.get('platform_join_complete') is True:return 'RESOURCE_FAILURE_RECORDED'
 return 'RECOVERY_REQUIRED'

def consume_batch(controller,definition,order,prior,new_rows,eligible_ids,allowance):
 """Production CellState, ordered dispatches, repeated same-cell conditioning permitted."""
 states={cell['cell_id']:controller.CellState(definition,[r for r in prior if r['cell_id']==cell['cell_id']],set(eligible_ids) if eligible_ids is not None else None,cell_id=cell['cell_id']) for cell in order}
 dispatches={};terminals={};expected_cell=None
 for row in new_rows:
  aid=row['attempt_id'];cell=row['cell_id'];need(cell in states,'UNKNOWN_CELL')
  if row['record_type']=='DISPATCH':
   need(len(dispatches)<allowance and aid not in dispatches,'BATCH_ATTEMPT_LIMIT_OR_DUPLICATE')
   need(not any(state.pending for state in states.values()),'TRANSPORT_PENDING_BEFORE_NEXT_DISPATCH')
   expected_cell=next((item['cell_id'] for item in order if states[item['cell_id']].can_dispatch()),None)
   need(cell==expected_cell,'DISPATCH_OUTSIDE_FROZEN_ORDER')
   dispatches[aid]=row
   if states[cell].eligible_attempt_ids is not None:states[cell].eligible_attempt_ids.add(aid)
  else:
   need(row['record_type'] in ('OUTCOME','RESOLUTION') and aid in dispatches and aid not in terminals and dispatches[aid]['cell_id']==cell,'ORPHAN_OR_DUPLICATE_TERMINAL')
   terminals[aid]=row
  states[cell].consume(row)
 need(set(dispatches)==set(terminals),'PENDING_TRANSPORT_REQUIRES_RECOVERY')
 allids=None if eligible_ids is None else set(eligible_ids)|set(dispatches)
 recomputed={cell['cell_id']:controller.CellState(definition,[r for r in [*prior,*new_rows] if r['cell_id']==cell['cell_id']],allids,cell_id=cell['cell_id']) for cell in order}
 summary=lambda state:(state.process_id,state.conditioned,state.retained,state.pending,len(state.dispatches),state.complete)
 need({k:summary(v) for k,v in states.items()}=={k:summary(v) for k,v in recomputed.items()},'CELLSTATE_REPLAY_DISAGREEMENT')
 return states,dispatches,terminals

class MeasurementSupervisor:
 def __init__(self,root,manifest,manifest_sha):
  self.root=Path(root).resolve();validate_cap_policy(self.root);self.manifest=Path(manifest).resolve()
  need(self.manifest.is_relative_to(HERE) and sha(self.manifest)==manifest_sha,'BASELINE_PATH_OR_HASH_INVALID')
  self.manifest_sha=manifest_sha;self.baseline=baseline(json.loads(self.manifest.read_bytes()));self.block=self.baseline['block']
  pins=json.loads((HERE/'source-reuse-pins.json').read_bytes());self.pins=pins
  need(sha(self.root/pins['v8_path'])==pins['v8_sha256'] and sha(HERE/'measurement_adapter.py')==pins['adapter_sha256'] and sha(HERE/'audit_measurement_sessions.py')==pins['phase_auditor_sha256'],'REVIEWED_HELPERS_CHANGED')
  self.helper=load('measurement_v8_adapter',HERE/'measurement_adapter.py')
  self.audit=load('measurement_phase_audit',HERE/'audit_measurement_sessions.py');self.audit.configure_phase(self.block)
  old_path=sys.path[:]
  try:
   sys.path.insert(0,str(self.root/'python'));import campaign,controller,qualification
   need(all(Path(m.__file__).resolve()==self.root/'python'/n for m,n in ((campaign,'campaign.py'),(controller,'controller.py'),(qualification,'qualification.py'))),'PRODUCTION_MODULE_ORIGIN_CHANGED')
  finally:sys.path[:]=old_path
  from context_contract import budget,ControllerView
  self.campaign,self.controller,self.qualify=campaign,ControllerView(controller,budget(controller)),qualification.qualify
  self.run_id=str(uuid.uuid4());self.run_dir=HERE/'runs'/self.run_id;self.progress_path=self.run_dir/'progress.jsonl'
  self.owner=object.__new__(self.helper.SupervisedReadinessDriver)
  for k,v in {'root':self.root,'campaign':campaign,'controller':self.controller,'run_id':self.run_id,'run_dir':self.run_dir,'progress_path':self.progress_path,'qualification_sha':self.baseline['canonical_qualification_sha256']}.items():setattr(self.owner,k,v)
 def _snapshot(self):
  validate_cap_policy(self.root);need(sha(self.manifest)==self.manifest_sha,'BASELINE_CHANGED')
  b=self.baseline;cfg=self.campaign.configuration(self.root);need(cfg['blocks'][self.block]==BLOCKS[self.block],'FROZEN_BLOCK_CHANGED')
  required=[*RECOVERY_REFS,cap_policy_reference()['path'],str((HERE/'cap_policy.py').relative_to(self.root)),'config/campaign.json','python/controller.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/readiness.json',f'evidence/orders/{self.block}.json',f'evidence/orders/{self.block}-storage-guard.json',str((HERE/'measurement_supervisor.py').relative_to(self.root)),str((HERE/'measurement_adapter.py').relative_to(self.root)),str((HERE/'audit_measurement_sessions.py').relative_to(self.root)),str((HERE/'source-reuse-pins.json').relative_to(self.root))]
  gates=['prepare','references','verify-local','freeze-source','build','forecast','inputs','input-heads','deploy','readiness','platform-readiness','operator-mapping','stress','platform-stress']
  if self.block=='overhead':gates+=['calibration','platform-calibration']
  required += ['evidence/gates/'+name+'.json' for name in gates]
  need(all(rel in b['required_file_pins'] for rel in required),'BASELINE_REQUIRED_PIN_ABSENT')
  for rel,h in b['required_file_pins'].items():
   path=Path(rel);need(not path.is_absolute() and '..' not in path.parts and not any('reserve' in part for part in path.parts),'BASELINE_PATH_SCOPE_INVALID');need(sha(self.root/path)==h,'BASELINE_FILE_CHANGED:'+rel)
  for name in gates:self.campaign.require_gate(self.root,name)
  self.owner._verify_code_pins()
  for rel,key in [('evidence/source/freeze.json','source_freeze_sha256'),('evidence/build/manifest.json','build_manifest_sha256'),('evidence/qualification/telemetry-allocation-x86.json','canonical_qualification_sha256')]:need(b['required_file_pins'][rel]==b[key],'CONTEXT_HASH_DISAGREEMENT')
  rorder=json.loads((self.root/'evidence/orders/readiness.json').read_bytes());rrows=self.controller.read_records(self.controller.ledger_path(self.root,'readiness'));rcohort=self.controller.deployment_generation_cohort(self.root,cfg,'readiness',rorder,rrows,require_restart_review=True);rids=rcohort['current_attempt_ids'] if rcohort else None
  rstates=self.controller.cell_terminal_states(cfg['blocks']['readiness'],rorder,rrows,rids);need(len(rstates)==40 and all(v['feasibility_status']=='FEASIBLE_COMPLETE' for v in rstates.values()),'READINESS_NOT_FORTY_COMPLETE')
  protected={}
  for block in cfg['blocks']:
   if block=='reserve':continue
   path=self.controller.ledger_path(self.root,block);rows=self.controller.read_records(path)
   ds=unique(rows,'DISPATCH');out=unique(rows,'OUTCOME');res=unique(rows,'RESOLUTION');need(not(set(out)&set(res)),'DUPLICATE_OUTCOME_RESOLUTION');os={**out,**res};need(set(ds)==set(os),'PENDING_WORKER:'+block)
   if block!=self.block:protected[str(path.relative_to(self.root))]=image(path)
  path=self.controller.ledger_path(self.root,self.block);rows=self.controller.read_records(path)
  if self.block=='calibration':validate_resolution(rows)
  order=json.loads((self.root/f'evidence/orders/{self.block}.json').read_bytes())
  need(len(order)==BLOCKS[self.block]['cells'] and len({c['cell_id'] for c in order})==len(order),'ORDER_COUNT_OR_DUPLICATE')
  cohort=self.controller.deployment_generation_cohort(self.root,cfg,self.block,order,rows,require_restart_review=True);ids=cohort['current_attempt_ids'] if cohort else None
  states={c['cell_id']:self.controller.CellState(BLOCKS[self.block],[r for r in rows if r['cell_id']==c['cell_id']],ids,cell_id=c['cell_id']) for c in order}
  analysis=self.controller.read_records(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER);ad=unique(analysis,'DISPATCH');ao=unique(analysis,'OUTCOME');need(set(ad)==set(ao),'PENDING_ANALYSIS')
  live=self.controller.shared_budget_summary(self.root,cfg)
  counts={'global_dispatches':live['total_dispatches'],'shared_block_dispatches':live['blocks'][self.block]['dispatches'],'block_dispatches':len(unique(rows,'DISPATCH')),'block_terminals':len(unique(rows,'OUTCOME'))+len(unique(rows,'RESOLUTION')),'analysis_dispatches':len(ad),'analysis_terminals':len(ao)}
  need(counts==b['expected_counters'],'BASELINE_COUNTER_CHANGED')
  need(live['attempt_ceiling']==15584 and live['blocks'][self.block]['allocation']==ALLOCATIONS[self.block],'SHARED_ALLOCATION_CHANGED')
  remaining=sum(max(0,state.definition['cap']-len(state.dispatches)) for state in states.values() if not state.complete)
  limit=batch_allowance(remaining,live,self.block,len(ad))
  complete=all(s.complete or len(s.dispatches)>=s.definition['cap'] for s in states.values())
  need(complete or limit>=1,'BUDGET_HEADROOM_UNAVAILABLE')
  return {'config':cfg,'counts':counts,'rows':rows,'order':order,'eligible_ids':ids,'states':states,'analysis':analysis,'protected':protected,'raw':path.read_bytes() if path.exists() else b'','analysis_raw':(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes(),'limit':limit,'terminal':complete}
 def snapshot(self):
  with installed_policy(self.root,self.campaign,self.controller):return self._snapshot()
 def apply(self):
  with installed_policy(self.root,self.campaign,self.controller):return self._apply()
 def preflight(self):
  state=self.snapshot();return {'status':'MEASUREMENT_ALREADY_TERMINAL_NOOP' if state['terminal'] else 'MEASUREMENT_PREFLIGHT_NO_NETWORK','block':self.block,'counts':state['counts'],'attempt_allowance':0 if state['terminal'] else state['limit'],'worker_invocations':0,'aws_calls':0}
 def _apply(self):
  state=self.snapshot()
  if state['terminal']:return {'status':'MEASUREMENT_ALREADY_TERMINAL_NOOP','block':self.block,'worker_invocations':0,'aws_calls':0}
  self.run_dir.mkdir(parents=True,exist_ok=False);batch=self.run_dir/'batch-01';batch.mkdir();ack=self.root/'evidence/control/stop-resumed.json';owned=False
  need(not ack.exists(),'ACK_ALREADY_PRESENT');primary=None
  try:
   with self.campaign.campaign_lock(self.root),self.controller.shared_budget_lock(self.root,state['config']):
    checked=self.snapshot();need(checked['counts']==state['counts'] and checked['limit']==state['limit'],'STATE_CHANGED_BEFORE_ACK')
    need(sha(self.root/'evidence/control/stop-request.json')==self.baseline['stop_request_sha256'],'STOP_CHANGED')
    review={'source_verification_adapter':cap_policy.source_hook.reference(),'run_id':self.run_id,'batch':1,'operation':'ROOT_REVIEWED_MEASUREMENT_BATCH','block':self.block,'scope':self.baseline['scope'],'limit':state['limit'],'counts':state['counts'],'baseline_sha256':sha(self.manifest),'main_campaign_admitted':False,'cell_cap_policy':cap_policy_reference()}
    rp=batch/'root-reviewed-batch.json';self.campaign.atomic_create_json(rp,review)
    need(not ack.exists(),'ACK_APPEARED_BEFORE_CREATE');owned=True
    self.campaign.atomic_create_json(ack,{'source_verification_adapter':cap_policy.source_hook.reference(),'campaign_id':state['config']['campaign_id'],'operation':'RESUME_AFTER_REVIEW','stop_request_sha256':self.baseline['stop_request_sha256'],'review_path':str(rp.relative_to(self.root)),'review_sha256':sha(rp),'scope':self.baseline['scope'],'query_attempt_limit':state['limit']})
   result=self.owner._invoke(batch,self.block+'-cli','python/campaign.py',['--root',str(self.root),self.block,'--limit',str(state['limit'])])
  except BaseException as error:
   primary=error
   self.owner._retire_owned_ack_after_exception(ack,batch,state['config'],error,created_by_this_locked_call=owned);raise
  finally:
   if owned and ack.exists():
    try:self.owner._archive_ack_under_locks(ack,batch,state['config'])
    except BaseException as error:
     self.owner._retire_owned_ack_after_exception(ack,batch,state['config'],error,created_by_this_locked_call=True)
     if primary is not None:primary.add_note('MEASUREMENT_ACK_RETIREMENT_FAILED:'+type(error).__name__)
     else:raise
  unchanged(self.root,state['protected']);path=self.controller.ledger_path(self.root,self.block);raw=path.read_bytes() if path.exists() else b'';araw=(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()
  need(raw.startswith(state['raw']) and araw.startswith(state['analysis_raw']),'LEDGER_PREFIX_CHANGED')
  delta=[json.loads(line) for line in raw[len(state['raw']):].splitlines()]
  states,dispatches,terminals=consume_batch(self.controller,BLOCKS[self.block],state['order'],state['rows'],delta,state['eligible_ids'],state['limit'])
  docs=self.helper._strict_stdout_documents(result['stdout']);child=[d.get('result',d) for d in docs if d.get('result',d).get('block')==self.block]
  need(len(child)==1,'CHILD_RESULT_NOT_UNIQUE');value=child[0]
  if value.get('state')=='PAUSED_LOCAL_ARCHIVE_CACHE':raise GuardError('CACHE_HOLD_RECOVER_EXISTING_ATTEMPTS_NO_RETRY')
  need(value.get('state') in ('PARTIAL','CAPTURE_COMPLETE'),'CORE_PAUSE_REQUIRES_RECOVERY')
  need(value.get('new_attempts')==len(dispatches),'CHILD_LEDGER_ATTEMPT_DISAGREEMENT')
  kinds={};requests={};archives={}
  for aid,record in terminals.items():
   need(record.get('record_type')=='OUTCOME','RESOLUTION_REQUIRES_SEPARATE_REVIEW')
   d=dispatches[aid];p=self.helper._rooted_regular_file(self.root,d['request_path'],'REQUEST_PATH_INVALID');need(sha(p)==d['request_sha256'],'REQUEST_HASH_CHANGED');request=json.loads(p.read_bytes());need(all(request.get(k)==d.get(k)==record.get(k) for k in ('attempt_id','cell_id','block')),'REQUEST_DISPATCH_TERMINAL_IDENTITY_MISMATCH');requests[aid]=request
   index=self.helper._rooted_regular_file(self.root,record['artifact_index_path'],'ATTEMPT_ARCHIVE_INDEX_MISSING');archives[aid]={'request_path':d['request_path'],'request_sha256':d['request_sha256'],'artifact_index_path':record['artifact_index_path'],'artifact_index_sha256':sha(index),'archive_complete':(record.get('qualification') or {}).get('archive_complete')}
   kinds[aid]=attempt_kind(self.block,request,record,self.qualify)
  need(all(k!='RECOVERY_REQUIRED' for k in kinds.values()),'RECORDER_CORRECTNESS_OR_UNKNOWN_FAILURE_REQUIRES_RECOVERY')
  analysis=self.controller.read_records(self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER);ads=unique(analysis,'DISPATCH');aos=unique(analysis,'OUTCOME');need(set(ads)==set(aos),'PENDING_SESSION_RECOVER_WITHOUT_SQL')
  new_sessions=set(ads)-set(unique(state['analysis'],'DISPATCH'));need(len(new_sessions)<=min(32,len(dispatches)),'SESSION_DISPATCH_ENVELOPE_EXCEEDED')
  live=self.controller.shared_budget_summary(self.root,state['config']);need(live['total_dispatches']==state['counts']['global_dispatches']+len(dispatches)+len(new_sessions) and live['blocks'][self.block]['dispatches']==state['counts']['shared_block_dispatches']+len(dispatches),'BUDGET_DELTA_DISAGREEMENT')
  audit_result=self.audit_sessions(batch,new_sessions,set(dispatches),requests,kinds)
  need(path.read_bytes()==raw and (self.root/self.controller.ARCHIVE_AUDITOR_SESSION_LEDGER).read_bytes()==araw,'PROOF_AUDIT_MUTATED_LEDGER')
  unchanged(self.root,state['protected'])
  need(sha(self.manifest)==self.manifest_sha,'REVIEWED_BASELINE_CHANGED_DURING_BATCH')
  for rel,h in self.baseline['required_file_pins'].items():need(sha(self.root/rel)==h,'PIN_CHANGED_DURING_BATCH:'+rel)
  report={'status':'MEASUREMENT_BATCH_SETTLED_REVIEW_BEFORE_NEXT_BATCH','block':self.block,'new_worker_attempts':len(dispatches),'new_sessions':len(new_sessions),'kinds':kinds,'attempt_archives':archives,'proof':audit_result,'worker_reinvoked':False,'next_phase_started':False}
  self.campaign.atomic_create_json(batch/'batch-result.json',report);return report
 def audit_sessions(self,batch,sessions,queries,requests,kinds):
  # Partial/empty sessions are never silently passed through successful-job checks.
  registry=self.controller.read_records(self.root/self.audit.JOB_REGISTRY_REL)
  assigned={r['attempt_id'] for r in registry if r.get('session_id') in sessions}
  required={aid for aid in queries if requests[aid]['trace_enabled'] and kinds[aid]=='ELIGIBLE_INSTRUMENTED'}
  need(assigned==required,'PARTIAL_EMPTY_OR_FAILURE_SESSION_REQUIRES_DEDICATED_RECOVERY_PROOF')
  if not sessions:
   need(not required,'TRACE_ENABLED_SUCCESS_WITHOUT_AUDIT');return {'status':'NO_SESSION_REQUIRED_OFF_OR_RESOURCE','sessions':[]}
  counts={sid:sum(r.get('session_id')==sid for r in registry) for sid in sessions}
  need(all(1<=n<=64 for n in counts.values()),'EMPTY_OR_OVERSIZED_SESSION_REQUIRES_RECOVERY')
  reconciler=self.audit._configure_reconciler(self.root);client,binding,binding_sha=self.audit._binding(self.root,reconciler)
  plan=self.audit.build_plan(self.root,sorted(sessions),sorted(required),binding,binding_sha256=binding_sha)
  self.audit._write_json_once(batch/'measurement-audit-plan.json',plan)
  _,_,s3,_=self.controller.session_clients(self.baseline and self.campaign.configuration(self.root))
  return self.audit.audit_plan(self.root,plan,client,binding,s3,batch/'measurement-fullget',binding_sha256=binding_sha)

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path.cwd());p.add_argument('--baseline',type=Path,required=True);p.add_argument('--baseline-sha',required=True);p.add_argument('--apply',action='store_true');a=p.parse_args();owner=MeasurementSupervisor(a.root,a.baseline,a.baseline_sha);print(json.dumps(owner.apply() if a.apply else owner.preflight(),sort_keys=True))
if __name__=='__main__':main()
