from pathlib import Path
import json,hashlib,datetime,sys,copy
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');base=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11';out=base/'successor-draft-v4';out.mkdir(exist_ok=False);sys.path.insert(0,str(cap/'python'));import current_native_qualification_transition as g
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
def put(name,b):
 p=out/name
 with p.open('xb') as f:f.write(b)
 return {'path':str(p.relative_to(cap)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def js(name,v):return put(name,(json.dumps(v,sort_keys=True,indent=2)+'\n').encode())
js('STARTED.json',{'started_utc':now(),'scope':'Rekey metadata to exact normal freeze ordering, no source or native changes'})
raw=(cap/'evidence/source/freeze.json').read_bytes();old=json.loads((base/'successor-draft-v3/freeze-candidate.json').read_bytes());new=json.loads(raw);assert {x['path']:x for x in old['artifacts']}=={x['path']:x for x in new['artifacts']};fr=put('freeze-candidate.json',raw)
pre=json.loads((base/'strict-preflight-result-v3.json').read_bytes());build=copy.deepcopy(pre['native_artifacts']);build['source_freeze_sha256']=fr['sha256'];build['previous_build_manifest_sha256']=g.RUNTIME99_SOURCE_PARENT['build_manifest_sha256'];build['controller_transition']={'authority_sha256':g.RUNTIME99_SOURCE_AUTHORITY_SHA256,'parent_build_sha256':g.RUNTIME99_SOURCE_PARENT['build_manifest_sha256']};br=js('build-candidate.json',build)
put('contract-draft.json',(base/'successor-draft-v3/contract-draft.json').read_bytes());audit=json.loads((base/'successor-draft-v3/object-audit-result.json').read_bytes());assert audit['status']=='PASS';audit['same_source_row_map_as_v3']=True;audit['v3_audit_ref']={'path':str((base/'successor-draft-v3/object-audit-result.json').relative_to(cap)),'sha256':hashlib.sha256((base/'successor-draft-v3/object-audit-result.json').read_bytes()).hexdigest()};js('object-audit-result.json',audit)
js('result.json',{'status':'NORMAL_FREEZE_ORDER_BOUND_METADATA_ONLY','finished_utc':now(),'freeze_candidate_ref':fr,'build_candidate_ref':br,'source_row_maps_identical':True,'canonical_metadata_promotion_pending':True,'query_invoked':False});print((out/'result.json').read_text())
