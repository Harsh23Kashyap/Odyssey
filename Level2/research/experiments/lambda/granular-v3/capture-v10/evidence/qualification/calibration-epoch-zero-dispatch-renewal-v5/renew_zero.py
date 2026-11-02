"""Zero-dispatch native readiness/stress/calibration renewal. Default inspection is offline."""
import argparse,builtins,contextlib,hashlib,io,json,os,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];PINS=None;PINS_SHA=None
sys.path.insert(0,str(ROOT/'python'))
import controller
from actions import digest,atomic_create_json,run_action,campaign_lock
from archive import contained
from campaign import configuration,require_gate,launch_preconditions,mark_gate

def need(ok,code):
 if not ok:raise ValueError(code)
def ref(path):
 p=Path(path);return {'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':digest(p)}
def checked(reference):
 p=contained(ROOT,reference['path']);raw=p.read_bytes();need(len(raw)==reference['bytes'] and hashlib.sha256(raw).hexdigest()==reference['sha256'],'PIN_CHANGED:'+reference['path']);return raw

def snapshot(paths):
 result={}
 for name,p in paths.items():
  p=Path(p)
  if not p.exists():result[name]={'exists':False,'bytes':0,'sha256':None,'records':0,'dispatches':0};continue
  need(not p.is_symlink(),'LEDGER_SYMLINK');raw=p.read_bytes();need(not raw or raw.endswith(b'\n'),'TORN_LEDGER')
  rows=[json.loads(x) for x in raw.splitlines()]
  result[name]={'exists':True,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'records':len(rows),
    'dispatches':sum(r.get('record_type') in ('DISPATCH','SESSION_DISPATCH') for r in rows)}
 return result

def protected_ledgers(cfg):
 # Snapshot population excludes reserve. The separate guard checks absence metadata only.
 policy=controller.load_archive_auditor_policy(ROOT);need(policy is not None,'AUDITOR_POLICY_REQUIRED')
 root=controller.shared_governance_root(ROOT,cfg)
 paths={block+'_queries':ROOT/'evidence/raw'/f'{block}.jsonl' for block in ('readiness','stress','calibration','overhead','faults','auxiliary','discovery')}
 paths.update({key:root/policy[key] for key in ('session_ledger_path','job_ledger_path','job_registry_path','job_status_path')})
 return paths

def _inspect_native(block):
 need(block in ('readiness','stress','calibration'),'BLOCK_SCOPE');need(PINS is not None and PINS_SHA is not None,'ACTUAL_PINS_REQUIRED');need(digest(PINS)==PINS_SHA,'PINS_CHANGED');pins=json.loads(PINS.read_bytes())
 for r in pins['source_context_refs']:checked(r)
 need(pins==prepare_pins(),'CURRENT_SPLIT_CONTEXT_CHANGED')
 cfg=configuration(ROOT);order=json.loads((ROOT/'evidence/orders'/f'{block}.json').read_bytes());records=controller.read_records(ROOT/'evidence/raw'/f'{block}.jsonl')
 if block=='calibration':return inspect_calibration(cfg,order,records)
 cohort=controller.deployment_generation_cohort(ROOT,cfg,block,order,records,require_restart_review=True)
 need(cohort is not None,'NATIVE_COHORT_REQUIRED');ids=cohort['current_attempt_ids'];states={c['cell_id']:controller.CellState(cfg['blocks'][block],[r for r in records if r['cell_id']==c['cell_id']],ids,cell_id=c['cell_id']) for c in order}
 need(not any(s.pending or s.can_dispatch() for s in states.values()),'ZERO_WORK_PRECONDITION_FAILED')
 dispatch={r['attempt_id']:r for r in records if r['record_type']=='DISPATCH'};exceptions=[]
 for row in records:
  if row['record_type']!='OUTCOME' or row['attempt_id'] not in ids:continue
  need(controller.unexpected_recorder_failure(block,row) is None,'NATIVE_RECORDER_FATAL')
  bad=row.get('qualification',{}).get('qualification_errors') or (row.get('observation',{}).get('query_success') and row.get('qualification',{}).get('query_correct') is False) or controller.terminal_failure_requires_review(row.get('observation',{}))
  if bad:need(controller.is_partial_audit_incomplete_outcome(ROOT,row,dispatch[row['attempt_id']]),'NATIVE_IDENTITY_OR_CORRECTNESS_FATAL');exceptions.append(row['attempt_id'])
 terminal=controller.cell_terminal_states(cfg['blocks'][block],order,records,ids)
 if block=='readiness':need(all(s.complete for s in states.values()),'READINESS_NOT_COMPLETE')
 else:need(all(s.complete or terminal[cid]['feasibility_status']=='CONFIRMED_INFEASIBLE_IN_CAPTURE' for cid,s in states.items()),'STRESS_UNKNOWN_INFEASIBILITY')
 return cfg,{'block':block,'status':'NATIVE_CURRENT_COHORT_ZERO_WORK_VALIDATED_OFFLINE','cells':len(states),'completed_cells':sum(s.complete for s in states.values()),'current_attempt_ids':sorted(ids),'native_deployment_identity':cohort['identity'],'restart_review_sha256':cohort['restart_review_sha256'],'exact_archive_only_exception_ids':exceptions,'would_dispatch':0,'invoke_allowed':False}

def inspect_calibration(cfg,order,records):
 epoch=controller.calibration_epoch_view(ROOT,cfg,'calibration',order,records)
 need(epoch is not None,'ACTUAL_CALIBRATION_EPOCH_REQUIRED')
 states=epoch.states
 need(len(states)==48 and len(epoch.carried)==37,'EXACT_CALIBRATION_CELL_SCOPE')
 need(not any(s.pending or (not epoch.complete(cid) and s.can_dispatch()) for cid,s in states.items()),'ZERO_CALIBRATION_WORK_PRECONDITION_FAILED')
 completed=sum(epoch.complete(cid) for cid in states)
 exhausted=[cid for cid,s in states.items()if not epoch.complete(cid) and len(s.dispatches)>=s.definition['cap']]
 need(completed==47 and exhausted==['Q6-sf1-m3072-n1'],'EXACT_CALIBRATION_COMPLETION_REQUIRED')
 need(states[exhausted[0]].definition['cap']==8 and len(states[exhausted[0]].dispatches)==8 and states[exhausted[0]].retained==2,'EXHAUSTED_CELL_CAP_OR_RETENTION_CHANGED')
 counts={kind:sum(r['record_type']==kind for r in records)for kind in ('DISPATCH','OUTCOME','RESOLUTION')}
 need(counts=={'DISPATCH':265,'OUTCOME':263,'RESOLUTION':2},'EXACT_CALIBRATION_LEDGER_COUNTS')
 dispatch={r['attempt_id']:r for r in records if r['record_type']=='DISPATCH'}
 for row in records:
  if row['record_type']!='OUTCOME' or row['attempt_id']not in epoch.current_ids:continue
  need(controller.unexpected_recorder_failure('calibration',row)is None,'NATIVE_RECORDER_FATAL')
  bad=row.get('qualification',{}).get('qualification_errors')or(row.get('observation',{}).get('query_success')and row.get('qualification',{}).get('query_correct')is False)or controller.terminal_failure_requires_review(row.get('observation',{}))
  if bad:need(controller.is_partial_audit_incomplete_outcome(ROOT,row,dispatch[row['attempt_id']]),'NATIVE_IDENTITY_OR_CORRECTNESS_FATAL')
 return cfg,{'block':'calibration','status':'NATIVE_EPOCH_ZERO_WORK_VALIDATED_NOT_ADMISSION','cells':48,'completed_cells':47,'carried_complete_cells':37,'exhausted_cells':1,'exhausted_cell_id':exhausted[0],'current_attempt_ids':sorted(epoch.current_ids),'runtime_identity':epoch.runtime_identity,'ledger_counts':counts,'would_dispatch':0,'invoke_allowed':False}


def generation_identity(generation):
 return {key:getattr(generation,key) for key in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')}

def split_context(cfg):
 from calibration_epoch_runtime import load_context,BINDING
 context=load_context(ROOT);need(context is not None,'ADMITTED_RUNTIME_BINDING_REQUIRED')
 bridge=context.verify_current(cfg)
 package=controller.build_artifact_path(ROOT,'worker_package_path','worker.zip')
 layer=controller.build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
 generation,resolved=controller.resolve_controller_generation(ROOT,cfg,package,layer,purpose='calibration')
 need(generation==context.generation() and resolved==bridge,'RUNTIME_RESOLVER_JOIN')
 references=[ref(ROOT/BINDING),context.document['review_ref']]
 references.extend(row['snapshot'] for row in context.document['reference_map'])
 for original in [context.document['original_epoch_manifest_ref'],context.manifest['source_freeze_ref'],context.manifest['build_manifest_ref'],context.manifest['config_ref']]:
  checked(context.mapped(original));references.append(context.mapped(original))
 return generation,bridge,references

def prepare_pins():
 cfg=configuration(ROOT)
 with reserve_guards(cfg):
  generation,bridge,refs=split_context(cfg)
  refs.extend(ref(ROOT/name) for name in ('config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json'))
  refs.extend(ref(path) for path in sorted((ROOT/'python').glob('*.py')))
  ack=ROOT/'evidence/control/stop-resumed.json';need(not ack.exists()and not ack.is_symlink(),'ACK_PRESENT')
  refs.extend(ref(ROOT/name)for name in ('evidence/control/stop-request.json','evidence/raw/calibration.jsonl','evidence/orders/calibration.json'))
  for name in ('references','verify-local','freeze-source','build','inputs','input-heads','forecast','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping'):
   gate=require_gate(ROOT,name);refs.extend((ref(ROOT/'evidence/gates'/f'{name}.json'),ref(ROOT/gate['receipt_path'])))
  unique={r['path']:r for r in refs};need(all(unique[r['path']]==r for r in refs),'CONFLICTING_CONTEXT_REFS')
  return {'schema_version':1,'status':'PREPARED_EXACT_SPLIT_CONTEXT_NOT_GATE_ADMISSION','tool_ref':ref(Path(__file__).resolve()),'runtime_identity':generation_identity(generation),'controller_bridge':bridge,'source_context_refs':[unique[k] for k in sorted(unique)]}

def fresh_deploy_required(cfg):
 from deployment_generation import load_generation_index,generation_index_path
 gate=require_gate(ROOT,'deploy');receipt=json.loads((ROOT/gate['receipt_path']).read_bytes())
 generation,bridge,_=split_context(cfg)
 index=load_generation_index(generation,cfg);index_ref=ref(generation_index_path(generation))
 need(index_ref in receipt.get('outputs',[]),'DEPLOY_GATE_IS_NOT_ACTUAL_RUNTIME_INDEX')
 need(receipt.get('result',{}).get('controller_generation_bridge')==bridge,'DEPLOY_GATE_CURRENT_CONTROLLER_BRIDGE_REQUIRED')
 need(index['generation']==generation_identity(generation),'DEPLOY_RUNTIME_INDEX_IDENTITY')
 return {'generation_index_ref':index_ref,'generation':index['generation'],'controller_generation_bridge':bridge}

def deny_execute(*args,**kwargs):raise RuntimeError('ZERO_DISPATCH_GUARD_EXECUTE_ATTEMPT')
def deny_start(*args,**kwargs):raise RuntimeError('ZERO_DISPATCH_GUARD_AUDITOR_SESSION_START')
def guard_append(original):
 def append(path,row):
  need(row.get('record_type') not in ('DISPATCH','SESSION_DISPATCH'),'ZERO_DISPATCH_GUARD_LEDGER_APPEND')
  return original(path,row)
 return append

@contextlib.contextmanager
def runtime_guards():
 import archive_auditor_session
 from botocore.client import BaseClient
 original_api=BaseClient._make_api_call
 def api(self,operation_name,api_params):
  if self.meta.service_model.service_name=='lambda' and operation_name in ('Invoke','InvokeAsync','InvokeWithResponseStream'):
   raise RuntimeError('ZERO_DISPATCH_GUARD_LAMBDA_INVOKE')
  return original_api(self,operation_name,api_params)
 with patch.object(controller,'execute_attempt',deny_execute),patch.object(controller,'append_jsonl',guard_append(controller.append_jsonl)),patch.object(archive_auditor_session.SessionClient,'_start_session',deny_start),patch.object(BaseClient,'_make_api_call',api):
  yield

def verified_result(block,result,before,after):
 need(before==after,'QUERY_OR_AUDITOR_LEDGER_CHANGED')
 need(result.get('state')=='CAPTURE_COMPLETE' and result.get('new_attempts')==0,'NATIVE_ZERO_WORK_RESULT_REQUIRED:state='+repr(result.get('state'))+';new_attempts='+repr(result.get('new_attempts')))
 need(result.get('completed_cells')==({'readiness':40,'stress':14,'calibration':47}[block]),'NATIVE_COMPLETED_CELL_COUNT_CHANGED')
 need(result.get('exhausted_cells')==({'readiness':0,'stress':2,'calibration':1}[block]),'NATIVE_EXHAUSTED_CELL_COUNT_CHANGED')
 if block=='calibration':need(result.get('carried_complete_cells')==37 and result.get('archive_audit_closure',{}).get('state')=='CLOSED','CALIBRATION_CARRY_OR_AUDIT_CLOSURE_CHANGED')
 return dict(result,zero_dispatch_guard={'query_and_auditor_ledgers_unchanged':True,'execute_attempt_entry_forbidden':True,'auditor_session_start_forbidden':True,'lambda_invoke_api_forbidden':True})

def persist_native_result(directory,block,result,before,after):
 # Durable action evidence precedes eligibility checks; paused states never qualify.
 normalized=json.loads(json.dumps(result,default=str,allow_nan=False))
 atomic_create_json(Path(directory)/'native-result.json',normalized)
 return verified_result(block,result,before,after)

def apply(block,review_path):
 with campaign_lock(ROOT),reserve_guards(configuration(ROOT)):
  cfg,preflight=inspect(block);rpath=contained(ROOT,review_path);review=json.loads(rpath.read_bytes())
  need(review.get('status')=='BOUNDED_GO_FOR_NATIVE_ZERO_DISPATCH_GATE_RENEWAL_NOT_QUERY_ADMISSION' and review.get('pins_ref')==ref(PINS) and review.get('tool_ref')==ref(Path(__file__).resolve()),'ACTUAL_TOOL_REVIEW_REQUIRED')
  launch_preconditions(ROOT);deployment=fresh_deploy_required(cfg)
  if block in ('stress','calibration'):require_gate(ROOT,'readiness')
  paths=protected_ledgers(cfg)
  inputs=[Path(__file__).resolve(),PINS,rpath,ROOT/'config/campaign.json',ROOT/'evidence/source/freeze.json',ROOT/'evidence/build/manifest.json',ROOT/'evidence/qualification/telemetry-allocation-x86.json',ROOT/'evidence/raw'/f'{block}.jsonl',contained(ROOT,deployment['generation_index_ref']['path'])]
  def callback(directory):
   before=snapshot(paths);atomic_create_json(directory/'ledger-before.json',before);atomic_create_json(directory/'native-preflight.json',dict(preflight,actual_fresh_deploy=deployment))
   try:
    with runtime_guards():
     result=controller.run_block(ROOT,cfg,block)
   finally:
    after=snapshot(paths);atomic_create_json(directory/'ledger-after.json',after)
   checked_result=persist_native_result(directory,block,result,before,after)
   need(json.loads(PINS.read_bytes())==prepare_pins(),'POST_NATIVE_SPLIT_CONTEXT_CHANGED')
   need(fresh_deploy_required(cfg)==deployment,'POST_NATIVE_DEPLOY_PROOF_CHANGED')
   checked_result['artifact_paths']=[*result.get('artifact_paths',[]),directory/'ledger-before.json',directory/'ledger-after.json',directory/'native-preflight.json',directory/'native-result.json']
   return checked_result
  action=run_action(ROOT,block,[sys.executable,str(Path(__file__).resolve()),'--block',block,'--apply','--review',review_path,'--pins',str(PINS),'--pins-sha',PINS_SHA],callback,inputs=inputs,why='Execute genuine native zero-work run_block with query/auditor dispatch entrypoints disabled and before/after ledger identities checked. No timing rows or attempts are added; live configuration/archive reads remain normal validation.')
  mark_gate(ROOT,block,action);require_gate(ROOT,block)
  return {'status':'NATIVE_ZERO_DISPATCH_GATE_RENEWED','block':block,'action_id':action['action_id'],'new_attempts':0,'invoke_allowed':False}


def protected_reserve_path(value):
    if isinstance(value,int):return False
    try:parts=Path(os.path.abspath(os.fsdecode(os.fspath(value)))).parts
    except (TypeError,ValueError):return False
    return any(p.lower() in ('sealed-reserve','reserve') for p in parts) or bool(parts and parts[-1].lower()=='reserve.jsonl')


def reserve_candidates(cfg):
    # Same one-level related-campaign root set used by genuine shared_budget_summary.
    return sorted({controller.ledger_path(root,'reserve') for root in controller.campaign_roots(ROOT,cfg)},key=str)


def require_absent_reserve(paths):
    facts=[]
    for target in paths:
        target=Path(target)
        # lstat only: never open, read, follow a ledger symlink or inspect its size/content.
        for ancestor in (target,*target.parents):
            try:status=os.lstat(ancestor)
            except FileNotFoundError:continue
            import stat
            need(not stat.S_ISLNK(status.st_mode),'RESERVE_GUARD_SYMLINK_REFUSED')
        try:os.lstat(target)
        except FileNotFoundError:facts.append(str(target));continue
        raise RuntimeError('RESERVE_GUARD_EXISTING_LEDGER_REFUSED')
    return facts


@contextlib.contextmanager
def reserve_guards(cfg):
    candidates=reserve_candidates(cfg);require_absent_reserve(candidates)
    old_count=controller._dispatch_count;old_open=builtins.open;old_io=io.open;old_os=os.open;old_append=controller.append_jsonl
    def content_guard(original):
        def guarded(file,*args,**kwargs):
            if protected_reserve_path(file):raise RuntimeError('RESERVE_GUARD_CONTENT_OPEN_REFUSED')
            return original(file,*args,**kwargs)
        return guarded
    def count(target):
        if protected_reserve_path(target):require_absent_reserve([target])
        # Preserve the real native count path. For absent reserve the original returns zero
        # without opening it; ordinary ledgers are counted normally and never suppressed.
        return old_count(target)
    def readable(original):
        def guarded(target,*args,**kwargs):
            if protected_reserve_path(target):raise RuntimeError('RESERVE_GUARD_READABLE_REFUSED')
            return original(target,*args,**kwargs)
        return guarded
    def append(target,row):
        if row.get('source_path') and protected_reserve_path(row['source_path']):raise RuntimeError('RESERVE_GUARD_ACCESS_AUDIT_REFUSED')
        return old_append(target,row)
    import archive
    with patch.object(controller,'append_jsonl',append),patch.object(controller,'_dispatch_count',count),patch.object(controller,'assert_readable',readable(controller.assert_readable)),patch.object(archive,'assert_readable',readable(archive.assert_readable)),patch.object(builtins,'open',content_guard(old_open)),patch.object(io,'open',content_guard(old_io)),patch.object(os,'open',content_guard(old_os)):
        yield {'reserve_ledger_paths_metadata_checked':len(candidates),'reserve_content_reads_allowed':False}
    require_absent_reserve(candidates)


def inspect(block):
    cfg=configuration(ROOT)
    with reserve_guards(cfg) as guard:
        config,result=_inspect_native(block)
    return config,dict(result,reserve_guard=guard)

def main():
 global PINS,PINS_SHA
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--block',choices=('readiness','stress','calibration'));parser.add_argument('--apply',action='store_true');parser.add_argument('--review');parser.add_argument('--pins',type=Path);parser.add_argument('--pins-sha');parser.add_argument('--prepare-pins',action='store_true');args=parser.parse_args()
 if args.prepare_pins:
  need(not args.apply and not args.review and args.pins is None and args.pins_sha is None,'PREPARE_ONLY');result=prepare_pins()
 else:
  need(args.block is not None and args.pins is not None and isinstance(args.pins_sha,str) and len(args.pins_sha)==64,'EXACT_PINS_REQUIRED')
  PINS=contained(ROOT,str(args.pins));PINS_SHA=args.pins_sha
  need(PINS.is_relative_to(ROOT/'evidence/qualification/calibration-zero-renewal-subjects-v5'),'PINS_NAMESPACE')
  if args.apply:need(bool(args.review),'ROOT_REVIEW_REQUIRED');result=apply(args.block,args.review)
  else:_,result=inspect(args.block)
 print(json.dumps(result,sort_keys=True));return result
if __name__=='__main__':main()
