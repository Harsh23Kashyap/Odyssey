import hashlib,json
from pathlib import Path
root=Path('.')
p=root/'evidence/raw/readiness.jsonl'
rows=[json.loads(x) for x in p.read_text().splitlines()]
aid='ce54c5eb-0333-4a2b-8f80-e58992de4b52'
r=next(x for x in rows if x.get('attempt_id')==aid and x['record_type']=='OUTCOME')
log=root/'evidence/attempts/readiness/Q3-sf2-m10240-n1'/aid/'platform-tail.log'
record={'status':'FAILED_SMOKE_NOT_A_MODEL_SAMPLE','attempt_id':aid,'qualification':r['qualification'],'failure':r['observation']['failure'],'platform':r['platform'],'log_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),'lifetime_dispatches_for_cell':sum(x['record_type']=='DISPATCH' and x.get('cell_id')==r['cell_id'] for x in rows),'approved_cell_cap':4,'source_match':{'grouped_event_bytes':672,'eager_slots':1000,'requested_bytes':672000},'limitations':['Source-size match identifies the eager allocation; additional allocations may still fail.','Local tests do not establish AWS resolution.','No retry performed by this report.']}
out=Path('evidence/qualification/platform-group-allocation-v1/failed-smoke-incident.json')
with out.open('x') as f: json.dump(record,f,indent=2);f.write('\n')
print(json.dumps({'path':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest()}))
