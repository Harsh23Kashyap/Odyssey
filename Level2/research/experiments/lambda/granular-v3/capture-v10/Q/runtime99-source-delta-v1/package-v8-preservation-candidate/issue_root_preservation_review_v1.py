import json,hashlib,types,uuid,os
from pathlib import Path
from datetime import datetime,timezone
root=Path.cwd(); rel='Q/runtime99-source-delta-v1/package-v8-preservation-candidate/preserve_runtime99_source_package_v8_candidate.py'; b=(root/rel).read_bytes()
assert hashlib.sha256(b).hexdigest()=='01c66518823d6891033bb25218e2a9f78806d005e0aecbf56a689efa21e086c2'
m=types.ModuleType('root_review_exact_preserver'); m.__file__=str(root/rel); exec(compile(b,m.__file__,'exec'),m.__dict__)
local=m.verify_local_package(root)
assert local['archive_ref']['sha256']=='f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0'
assert local['input_manifest_ref']['sha256']=='f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9'
def ref(p):
 body=(root/p).read_bytes(); return {'path':p,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()}
uploader=ref(rel); cost=ref('Q/runtime99-source-delta-v1/package-v8-preservation-candidate/cost-forecast-v1.json')
d={'schema':'runtime99-source-package-v8-s3-preservation-review-v1','status':'ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY','campaign_id':'lambda-granular-v3-capture-r10','schema_version':8,'reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),'profile':m.PROFILE,'region':m.REGION,'bucket':m.BUCKET,'account':m.ACCOUNT,'principal_arn':m.ARN,'source_freeze_sha256':local['source_freeze_sha256'],'build_manifest_sha256':local['build_manifest_sha256'],'descriptor_ref':local['descriptor_ref'],'uploader_ref':uploader,'package_input_manifest_ref':local['input_manifest_ref'],'max_objects':m.MAX_OBJECTS,'max_script_seconds':m.MAX_SCRIPT_SECONDS,'max_member_count':local['member_count'],'max_raw_bytes':m.MAX_RAW_BYTES,'max_archive_bytes':m.MAX_ARCHIVE,'max_member_bytes':m.MAX_MEMBER_BYTES,'max_total_bytes':m.MAX_TOTAL_BYTES,'cost_forecast_ref':cost,'key_prefix':m.KEY_ROOT+'/'+local['archive_ref']['sha256']+'/','key_suffix_uuid':str(uuid.uuid4()),'approved_object_refs':[],'review_scope':'Six bounded S3 objects with conditional PUT and complete GET; no Lambda, deployment, admission or reserve access'}
for flag in m.FALSE_FLAGS: d[flag]=False
for key in ('archive_ref','manifest_ref','audit_ref','descriptor_ref'):
 r=local[key]; d['approved_object_refs'].append({**r,'object_name':Path(r['path']).name})
d['approved_object_refs'].append({**uploader,'object_name':Path(rel).name})
p=root/m.REVIEW_REL
with p.open('xb') as out: out.write((json.dumps(d,sort_keys=True,indent=2)+'\n').encode()); out.flush(); os.fsync(out.fileno())
r=ref(m.REVIEW_REL); _,_,rows,_=m.review_plan(root,local,r['sha256']); print(json.dumps({'status':'ROOT_REVIEW_ISSUED_SIX_OBJECT_PLAN_VALIDATED_NOT_UPLOADED','review_ref':r,'object_count':len(rows),'total_object_bytes':sum(x['bytes'] for x in rows)}))
