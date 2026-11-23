"""Read-only compact state projection; does not replace full qualification."""
from pathlib import Path
import json,hashlib,datetime,sys,collections
ROOT=Path(__file__).resolve().parents[2];CASE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import campaign,controller
from q18_unavailable import approved_unavailable
config=campaign.configuration(ROOT);control=config['blocks']['overhead'];order=json.loads((ROOT/'evidence/orders/overhead.json').read_bytes());mem={r['cell_id']:r['memory_mb'] for r in order}
index_path=ROOT/'evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json'
rawindex=index_path.read_bytes()
if hashlib.sha256(rawindex).hexdigest()!='ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee':raise ValueError('frozen native index changed')
index=json.loads(rawindex);functions={r['memory_mb']:r for r in index['functions']};eligible=set();projected=[];h=hashlib.sha256();size=0
keep_full={'Q18-sf10-m1769-n2-off','Q18-sf10-m1769-n2-on','Q18-sf10-m1769-n1-off'}
with (ROOT/'evidence/raw/overhead.jsonl').open('rb') as stream:
 for raw in stream:
  h.update(raw);size+=len(raw)
  if not raw.endswith(b'\n'):raise ValueError('live append incomplete; no projection written')
  row=json.loads(raw);kind=row['record_type'];aid=row['attempt_id'];cell=row['cell_id']
  if kind=='DISPATCH':
   f=functions[mem[cell]];expected={k:f[k] for k in ['function_name','version','package_sha256']}
   if row.get('deployment_identity')==expected:eligible.add(aid)
  if cell in keep_full:projected.append(row);continue
  r={k:row[k] for k in ['record_type','attempt_id','cell_id']}
  if kind in ('OUTCOME','RESOLUTION'):
   obs=row.get('observation',{});life=obs.get('lifecycle');r['cohort']=row.get('cohort');r['qualification']=row.get('qualification',{})
   r['observation']={'process_uuid':obs.get('process_uuid'),'lifecycle':life,'failure':obs.get('failure')}
  projected.append(r)
unavailable=approved_unavailable(ROOT,config,'overhead',projected)
states=controller.cell_terminal_states(control,order,projected,eligible,unavailable_controls=unavailable)
counts=dict(collections.Counter(r['terminal_status'] for r in states.values()))
open_rows={c:r for c,r in states.items() if r['terminal_status'] not in ('COMPLETE','REVIEWED_CAPTURE_UNAVAILABLE')}
result={'status':'CURRENT_NATIVE_DESCRIPTOR_COMPACT_STATE_PROJECTION_NOT_QUALIFICATION','observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'generation_selection':'Exact frozen function_name/version/package descriptor comparison; normal admission startup independently validated the same runtime generation before the latest attempt. This scan does not repeat native closure/restart-prefix verification.','ledger_bytes':size,'ledger_sha256':h.hexdigest(),'terminal_status_counts':counts,'noncomplete_or_exhausted_cells':open_rows,'approved_unavailable_cells':sorted(unavailable),'expected_treatment_cells':320,'campaign_gate_written':False,'full_campaign_complete':False,'query_invoked':False,'reserve_accessed':False}
with (CASE/'overhead-terminal-projection-v1.json').open('x') as f:json.dump(result,f,indent=2);f.write('\n')
print(json.dumps({'status':result['status'],'counts':counts,'noncomplete_or_exhausted_cells':open_rows},indent=2))
