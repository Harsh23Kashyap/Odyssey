"""Read-only stage accounting over exact saved qualification ledger prefixes."""
from pathlib import Path
import json,hashlib,csv,datetime,statistics,os
CAP=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');OUT=CAP/'Q/existing-stage-analysis-v2';OUT.mkdir(exist_ok=False);now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def put(name,v):
 with (OUT/name).open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
put('STARTED.json',{'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','started_utc':now(),'scope':'Offline stage accounting only; bounded current ledger prefixes, no fitting, gate writes or cloud calls'})
inv=json.loads((CAP/'Q/scope-review-20261109-v1/existing-evidence-inventory.json').read_bytes());selector=inv['scope']['native99_selector'];selected=[];issues=[];sources={};skips={}
for block in ['readiness','stress','overhead']:
 p=CAP/f'evidence/raw/{block}.jsonl';size=p.stat().st_size
 with p.open('rb') as f:raw=f.read(size)
 # A concurrently appending writer may have an unfinished final record. Audit only complete records.
 limit=raw.rfind(b'\n')+1;prefix=raw[:limit];sources[block]={'path':str(p.relative_to(CAP)),'bytes':len(prefix),'sha256':hashlib.sha256(prefix).hexdigest(),'observed_file_bytes':size,'trailing_unfinished_bytes_not_parsed':len(raw)-limit,'scope':'Exact byte prefix, not a claim the live ledger is terminal'};dispatch={}
 for line in prefix.splitlines():
  r=json.loads(line);aid=r.get('attempt_id')
  if r.get('record_type')=='DISPATCH':dispatch[aid]=r;continue
  if r.get('record_type')!='OUTCOME':continue
  identity=dispatch.get(aid,{}).get('deployment_identity',{});o=r.get('observation') or r
  reason=None
  if not identity.get('function_name','').startswith(selector['deployment_function_prefix']) or identity.get('package_sha256')!=selector['worker_package_sha256']:reason='OTHER_NATIVE_GENERATION'
  elif not all(o.get(k) is True for k in ['benchmark_eligible','query_correct','query_success','trace_complete','archive_complete','identity_complete','platform_join_complete','cleanup_success']) or o.get('qualification_errors')!=[]:reason='NOT_COMPLETE_ELIGIBLE_CAPTURE'
  else:
   ev=o.get('trace_identity_coverage',{}).get('checked_boundary_event_counts',{})
   if not all(ev.get(k,0)>0 for k in ['parquet.codec.bytes','parquet.values.decode','parquet.batch.decode_to_arrow']):reason='NO_VERIFIED_CODEC_VALUE_ARROW_BOUNDARY_COVERAGE'
  if reason:skips[reason]=skips.get(reason,0)+1;continue
  stages=o.get('model_stages_ns',{})
  if not stages or 'handler_ns' not in stages or not all(type(v) is int and v>=0 for v in stages.values()):issues.append({'attempt_id':aid,'error':'INVALID_DISJOINT_STAGE_VALUES'});continue
  residual=sum(v for k,v in stages.items() if k!='handler_ns')-stages['handler_ns']
  if residual:issues.append({'attempt_id':aid,'stage_sum_minus_handler_ns':residual})
  selected.append({'attempt_id':aid,'block':block,'cell_id':o['cell_id'],'cohort':r.get('cohort'),'artifact_index_path':r.get('artifact_index_path'),'stage_sum_minus_handler_ns':residual,**stages})
assert selected
fixed=['attempt_id','block','cell_id','cohort','artifact_index_path','stage_sum_minus_handler_ns'];fields=fixed+sorted(set().union(*(set(x) for x in selected))-set(fixed))
with (OUT/'observations.csv').open('x',newline='') as f:
 writer=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');writer.writeheader();writer.writerows(selected)
stats={}
for key in fields[len(fixed):]:
 values=[x[key]/1e9 for x in selected if key in x];stats[key]={'available_count':len(values),'min_seconds':min(values),'median_seconds':statistics.median(values),'max_seconds':max(values)}
result={'schema_version':'qualification-stage-description-v2','campaign_id':'lambda-granular-v3-capture-r10','status':'PASS' if not issues else 'STAGE_ACCOUNTING_MISMATCH','finished_utc':now(),'sources':sources,'native_selector':selector,'observations':len(selected),'distinct_cells':len({x['cell_id'] for x in selected}),'counts_by_block':{b:sum(x['block']==b for x in selected) for b in sources},'skipped_outcomes':skips,'stage_accounting_mismatches':issues,'stages':stats,'csv_sha256':hashlib.sha256((OUT/'observations.csv').read_bytes()).hexdigest(),'limitations':['Unbalanced qualification/overhead prefix; conditioning rows retained for accounting checks, not model fitting.','No causal resource effects or benchmark estimates from pooled stage summaries.','No codec duration inferred from broad stages or event counts.','No discovery/confirmation/reserve data read; no model fit/selection or cloud call.'],'source_or_gate_mutation':False};put('result.json',result);put('terminal.json',{'status':result['status'],'finished_utc':now(),'observations':len(selected),'mismatches':len(issues)});print(json.dumps({'status':result['status'],'observations':len(selected),'by_block':result['counts_by_block'],'mismatches':len(issues)}));raise SystemExit(0 if not issues else 1)
