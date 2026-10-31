"""Inspect final gate context; root-only reviewed offline input rebind. No AWS clients."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
PINS=HERE/'pins.json';PINS_SHA='b167a95f97ecde1b33aa6966f6638760c01b4209b6e6f5520d2947b8a4fb5bb8'
sys.path.insert(0,str(ROOT/'python'))
from actions import digest,run_action
from archive import contained
from campaign import configuration,campaign_lock,mark_gate,require_gate,require_telemetry_allocation_qualification,telemetry_resource_contract
from input_archive import verify_archived_remote_inputs_full,verify_archived_remote_inputs

def need(ok,code):
 if not ok:raise ValueError(code)
def checked(ref):
 p=contained(ROOT,ref['path']);raw=p.read_bytes();need(len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],'PIN_CHANGED:'+ref['path']);return raw
def read(ref):return json.loads(checked(ref))
def reference(p):
 p=Path(p);return {'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size,'sha256':digest(p)}
def old_terminal(pins,name):
 info=pins['prior_gates'][name];terminal=read(info['terminal']);need(terminal['status']=='SUCCEEDED','OLD_GATE_NOT_SUCCESSFUL')
 for output in terminal.get('outputs',[]):read(output)
 snapshots=ROOT/Path(info['terminal']['path']).parent/'input-snapshots.json'
 archived=json.loads(snapshots.read_bytes()) if snapshots.exists() else []
 checked_changed=[]
 for item in terminal.get('inputs',[]):
  current=Path(item['path'])
  if current.is_file() and digest(current)==item['sha256']:continue
  saved=[x for x in archived if x.get('path')==item['path'] and x.get('sha256')==item['sha256']]
  need(len(saved)==1,'OLD_INPUT_SNAPSHOT_MISSING:'+item['path'])
  p=contained(ROOT,saved[0]['archived_path']);need(digest(p)==item['sha256'],'OLD_INPUT_SNAPSHOT_CHANGED');checked_changed.append(str(p.relative_to(ROOT)))
 return {'terminal':info['terminal'],'changed_inputs_recovered_from_snapshots':checked_changed}

def validate():
 need(digest(PINS)==PINS_SHA,'RENEWAL_PINS_CHANGED');pins=json.loads(PINS.read_bytes())
 need(pins['status']=='PREPARED_GATE_RENEWAL_NOT_APPLIED','PIN_SCOPE')
 for r in pins['identity_refs']+pins['python_refs']:checked(r)
 cfg=configuration(ROOT)
 for name in ('references','verify-local','freeze-source','build'):require_gate(ROOT,name)
 telemetry_resource_contract(cfg,ROOT);allocation=json.loads((ROOT/cfg['telemetry_allocation_contract']['path']).read_bytes());require_telemetry_allocation_qualification(ROOT,allocation)
 prior=read(pins['prior_index_ref']);rows=pins['preserved_full_get_proofs'];need(rows==prior['preserved_full_get_proofs'] and len(rows)==32 and sum(x['object_bytes'] for x in rows)==6932308562,'HISTORICAL_INPUT_PROOFS_CHANGED')
 for row in rows:
  p=contained(ROOT,row['path']);need(digest(p)==row['sha256'],'ORIGINAL_FULL_GET_RECEIPT_CHANGED');value=json.loads(p.read_bytes())
  need(value.get('verification')=='DOWNLOADED_FULL_OBJECT_SHA256' and value.get('bytes')==row['object_bytes'] and value.get('expected_sha256')==row['object_sha256'] and value.get('key')==row['remote_key'] and value.get('scale_factor')==row['identity']['scale_factor'] and value.get('table')==row['identity']['table'],'ORIGINAL_FULL_GET_IDENTITY_CHANGED')
 history={name:old_terminal(pins,name) for name in ('inputs','input-heads')}
 full=verify_archived_remote_inputs_full(ROOT,cfg);heads=verify_archived_remote_inputs(ROOT,cfg)
 need(full['files']==heads['files']==32 and full['bytes']==6932308562,'INPUT_POPULATION_CHANGED')
 return pins,cfg,{'status':'ACTUAL_FINAL_CONTEXT_AND_ARCHIVED_INPUTS_VALIDATED_OFFLINE','full':{k:full[k] for k in ('status','files','bytes','full_read_archive_sha256')},'heads':{k:heads[k] for k in ('status','files','head_archive_sha256')},'old_gate_source_snapshot_checks':history,'fresh_head_performed':False,'fresh_full_get_performed':False,'invoke_allowed':False}

def operator_check():
 from models import validate_operator_mapping
 from campaign import require_pinned_operator_mapping_sources
 pins=json.loads(PINS.read_bytes());terminal=read(pins['prior_gates']['operator-mapping']['terminal'])
 input_ref=next(r for r in terminal['outputs'] if r['path'].endswith('/operator-mapping-input.jsonl'))
 records=[json.loads(x) for x in contained(ROOT,input_ref['path']).read_bytes().splitlines()];need(digest(contained(ROOT,input_ref['path']))==input_ref['sha256'],'MAPPING_INPUT_CHANGED')
 saved=json.loads((ROOT/'evidence/validation/operator-mapping.json').read_bytes());actual=validate_operator_mapping(records,saved['source_identities']);require_pinned_operator_mapping_sources(ROOT,actual)
 need(actual==saved and len(records)==40,'MAPPING_REPLAY_CHANGED')
 return {'status':'RECREATED_IDENTICAL_NATIVE_MAPPING','records':40,'mapping_sha256':actual['mapping_sha256']}

def state_check():
 from controller import (read_records,CellState,cell_terminal_states,unexpected_recorder_failure,is_partial_audit_incomplete_outcome,terminal_failure_requires_review)
 pins=json.loads(PINS.read_bytes());cfg=configuration(ROOT);result={}
 for block in ('readiness','stress'):
  original=read(pins['prior_gates']['platform-'+block]['terminal']);index_ref=next(r for r in original['outputs'] if r['path'].endswith('/index.json'));index=read(index_ref);ids=set(index['current_cohort_attempt_ids'])
  rows=read_records(ROOT/'evidence/raw'/f'{block}.jsonl');order=json.loads((ROOT/'evidence/orders'/f'{block}.json').read_bytes());dispatch={r['attempt_id']:r for r in rows if r['record_type']=='DISPATCH'}
  states={c['cell_id']:CellState(cfg['blocks'][block],[r for r in rows if r['cell_id']==c['cell_id']],ids,cell_id=c['cell_id']) for c in order}
  exceptions=[]
  for r in rows:
   if r['record_type']!='OUTCOME' or r['attempt_id'] not in ids:continue
   need(unexpected_recorder_failure(block,r) is None,'NATIVE_RECORDER_FATAL')
   bad=r.get('qualification',{}).get('qualification_errors') or (r.get('observation',{}).get('query_success') and r.get('qualification',{}).get('query_correct') is False) or terminal_failure_requires_review(r.get('observation',{}))
   if bad:need(is_partial_audit_incomplete_outcome(ROOT,r,dispatch[r['attempt_id']]),'NATIVE_FATAL_NOT_EXACT_EXCEPTION');exceptions.append(r['attempt_id'])
  need(not any(s.can_dispatch() or s.pending for s in states.values()),'BLOCK_WOULD_DISPATCH_OR_PENDING')
  terminal=cell_terminal_states(cfg['blocks'][block],order,rows,ids)
  result[block]={'current_ids':len(ids),'cells':len(states),'completed':sum(s.complete for s in states.values()),'exact_archive_only_exceptions':exceptions,'would_dispatch':0,'scope':'ORIGINAL_PLATFORM_COHORT_IDS; root must rederive current native generation cohort before actual renewal','infeasible_cells':[cid for cid,v in terminal.items() if v['feasibility_status']=='CONFIRMED_INFEASIBLE_IN_CAPTURE']}
 return result

def apply_inputs(review_path):
 with campaign_lock(ROOT):
  pins,cfg,details=validate();review_ref=reference(contained(ROOT,review_path));review=read(review_ref)
  need(review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_INPUT_GATE_REBIND_NOT_CLOUD_ADMISSION' and review.get('pins_ref')==reference(PINS) and review.get('tool_ref')==reference(Path(__file__).resolve()),'ACTUAL_REVIEW_REQUIRED')
  need(not (ROOT/'evidence/control/stop-resumed.json').exists(),'RESUME_ACK_PRESENT')
  for name in ('inputs','input-heads'):need(reference(ROOT/pins['prior_gates'][name]['gate']['path'])==pins['prior_gates'][name]['gate'],'OLD_GATE_POINTER_CHANGED')
  inputs=[Path(__file__).resolve(),PINS,contained(ROOT,review_path)]+[contained(ROOT,r['path']) for r in pins['identity_refs']+pins['python_refs']]+[contained(ROOT,r['path']) for r in pins['preserved_full_get_proofs']]+[contained(ROOT,pins['prior_gates'][n]['terminal']['path']) for n in ('inputs','input-heads')]
  results={}
  for name,fn in (('inputs',verify_archived_remote_inputs_full),('input-heads',verify_archived_remote_inputs)):
   action=run_action(ROOT,name,[sys.executable,str(Path(__file__).resolve()),'--apply-inputs','--review',review_path],lambda directory,fn=fn:fn(ROOT,cfg),inputs=inputs,why='Revalidate original immutable full-read/HEAD evidence against actual final epoch source/build/canonical qualification. No fresh GET/HEAD/download, Lambda invocation or new measurement.')
   mark_gate(ROOT,name,action);require_gate(ROOT,name);results[name]={'action_id':action['action_id'],'status':action['status']}
  return {'status':'INPUT_GATES_REBOUND_BY_ACTUAL_OFFLINE_VALIDATORS','gates':results,'fresh_head_performed':False,'fresh_full_get_performed':False,'invoke_allowed':False}

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--states',action='store_true');parser.add_argument('--operator',action='store_true');parser.add_argument('--apply-inputs',action='store_true');parser.add_argument('--review');args=parser.parse_args()
 if args.apply_inputs:
  need(bool(args.review),'ROOT_REVIEW_REQUIRED');result=apply_inputs(args.review)
 else:
  _,_,result=validate()
  if args.states:result['zero_work_state_replay']=state_check()
  if args.operator:result['operator_mapping']=operator_check()
 print(json.dumps(result,sort_keys=True));return result
if __name__=='__main__':main()
