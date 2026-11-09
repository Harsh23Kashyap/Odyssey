"""Describe saved qualification observations; never fit models or read reserve."""
import csv,hashlib,json,statistics
from datetime import datetime,timezone
from pathlib import Path
CAP=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent
now=lambda:datetime.now(timezone.utc).isoformat()
(OUT/'STARTED.json').write_text(json.dumps({'started_utc':now(),'scope':'Current worker readiness/stress/overhead observations only; offline stage-boundary audit, no model fit or cloud request'},indent=2)+'\n')
invpath=CAP/'Q/scope-review-20261109-v1/existing-evidence-inventory.json';inv=json.loads(invpath.read_text());sel=inv['scope']['native99_selector'];selected=[];issues=[]
for block in ['readiness','stress','overhead']:
 p=CAP/f'evidence/raw/{block}.jsonl';raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==inv['blocks'][block]['ledger_ref']['sha256'],'Ledger changed; regenerate inventory before analysis'
 dispatch={}
 for line in raw.splitlines():
  r=json.loads(line);aid=r.get('attempt_id')
  if r.get('record_type')=='DISPATCH':dispatch[aid]=r;continue
  if r.get('record_type')!='OUTCOME':continue
  identity=dispatch.get(aid,{}).get('deployment_identity',{});o=r.get('observation') or r
  if not identity.get('function_name','').startswith(sel['deployment_function_prefix']) or identity.get('package_sha256')!=sel['worker_package_sha256']:continue
  if not all(o.get(k) is True for k in ['benchmark_eligible','query_correct','query_success','trace_complete','archive_complete','identity_complete','platform_join_complete','cleanup_success']) or o.get('qualification_errors')!=[]:continue
  ev=o.get('trace_identity_coverage',{}).get('checked_boundary_event_counts',{})
  if not all(ev.get(k,0)>0 for k in ['parquet.codec.bytes','parquet.values.decode','parquet.batch.decode_to_arrow']):continue
  s=o.get('model_stages_ns',{}); assert s and all(type(v) is int and v>=0 for v in s.values())
  residual=sum(v for k,v in s.items() if k!='handler_ns')-s['handler_ns']
  if residual:issues.append({'attempt_id':aid,'stage_sum_minus_handler_ns':residual})
  selected.append({'attempt_id':aid,'block':block,'cell_id':o['cell_id'],'artifact_index_path':r.get('artifact_index_path'),'stage_sum_minus_handler_ns':residual,**s})
assert len(selected)==80,len(selected)
fields=['attempt_id','block','cell_id','artifact_index_path','stage_sum_minus_handler_ns']+sorted(set().union(*(set(r) for r in selected))-{'attempt_id','block','cell_id','artifact_index_path','stage_sum_minus_handler_ns'})
with (OUT/'observations.csv').open('x',newline='') as f:
 w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows(selected)
stages={}
for key in fields[5:]:
 vals=[r[key]/1e9 for r in selected if key in r]
 stages[key]={'count':len(vals),'min_seconds':min(vals),'median_seconds':statistics.median(vals),'max_seconds':max(vals)}
result={'schema_version':'qualification-stage-description-v1','status':'PASS' if not issues else 'STAGE_ACCOUNTING_MISMATCH','finished_utc':now(),'observations':80,'distinct_configurations':len({r['cell_id'].removesuffix('-on') for r in selected}),'stage_accounting_mismatches':issues,'stages':stages,'inventory_sha256':hashlib.sha256(invpath.read_bytes()).hexdigest(),'limitations':['Unbalanced qualification sample; pooled summaries are descriptive and not benchmark estimates.','Different scales, queries, memories and partition counts; do not interpret pooled medians as resource effects.','Only successful fully captured observations selected; failures remain in source ledgers and are excluded from these timing summaries.','No direct codec duration inferred from stage times or event counts.','No discovery, confirmation or reserve data used; no fitted coefficients or validated predictions.']}
(OUT/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
