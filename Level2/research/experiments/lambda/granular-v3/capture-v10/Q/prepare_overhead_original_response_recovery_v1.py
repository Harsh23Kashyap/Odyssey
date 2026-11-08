"""Bind reconciliation to the saved original response; never invoke a worker."""
from pathlib import Path
import json,hashlib,time
root=Path(__file__).resolve().parents[1];aid='131b81b7-c842-49fd-81bb-5fc7abd70eac'
rows=[json.loads(s) for s in (root/'evidence/raw/overhead.jsonl').read_text().splitlines() if s]
d=[r for r in rows if r['record_type']=='DISPATCH' and r['attempt_id']==aid];assert len(d)==1
assert not any(r['record_type'] in ('OUTCOME','RESOLUTION') and r['attempt_id']==aid for r in rows)
d=d[0];base=(root/d['request_path']).parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(base/'request.json')==d['request_sha256']
request=json.loads((base/'request.json').read_text());metadata=json.loads((base/'invoke-metadata.json').read_text());payload=json.loads((base/'invoke-response.bin').read_bytes())
assert request['attempt_id']==aid and request['block']=='overhead'
assert metadata.get('StatusCode')==200 and not metadata.get('FunctionError')
assert isinstance(payload,dict) and (base/'invoke-controller-timing.json').is_file()
out=root/'Q/overhead-131b81b7-original-response-recovery-v1';out.mkdir(exist_ok=False)
proof={'schema':'original-final-invoke-response-recovery-v1','kind':'FINAL_INVOKE_RESPONSE','attempt_id':aid,'cell_id':d['cell_id'],'request_sha256':d['request_sha256'],'metadata_sha256':sha(base/'invoke-metadata.json'),'response_sha256':sha(base/'invoke-response.bin'),'original_query_reinvoke_authorized':False,'prepared_utc_ns':time.time_ns()}
(out/'proof-v1.json').write_text(json.dumps(proof,indent=2)+'\n')
(out/'preflight.json').write_text(json.dumps({'status':'ORIGINAL_RESPONSE_BOUND_RECONCILIATION_PENDING','source_action':'f610e4ab0af94055b39c57c6061ce440','response_top_level_keys':sorted(payload),'worker_invoked':False,'attempt_cap_refunded':False},indent=2)+'\n')
print(json.dumps(proof))
