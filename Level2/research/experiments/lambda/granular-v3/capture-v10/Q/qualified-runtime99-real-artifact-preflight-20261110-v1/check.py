import pathlib,json,hashlib,datetime,sys,importlib.util,traceback
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
source=CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/staged/python/campaign.py'
assert hashlib.sha256(source.read_bytes()).hexdigest()=='18261468283cc256349d412c229d333f05a3d7449fc9ef9cd899e8ea86c39958'
spec=importlib.util.spec_from_file_location('root_readonly_native_preflight_campaign',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
pre=json.loads((CAP/'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json').read_text())
refs={k:v for k,v in pre['parent_refs'].items() if k in ('freeze','build')};docs={}
for k,ref in refs.items():
 p=CAP/ref['path'];raw=p.read_bytes();assert len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'];docs[k]=json.loads(raw)
r={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','candidate_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'native_parent_refs':refs,'scope':'Actual native artifact subset only; no full prefreeze helper replay, compiler source closure, installed tests, build, admission or dispatch','cloud_calls':0,'reserve_access':False}
try:
 r['verified_native_artifacts']=module._verify_qualified_runtime99_native_artifacts(CAP,docs['build'],docs['freeze']);r['status']='ACTUAL_NATIVE_ARCHIVES_AND_BINARIES_VERIFIED'
except Exception as exc:
 r.update(status='FAILED',error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc())
r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (Q/'result.json').open('x') as f:json.dump(r,f,indent=2)
print(r['status']);print(r.get('error',''))
sys.exit(0 if r['status']=='ACTUAL_NATIVE_ARCHIVES_AND_BINARIES_VERIFIED' else 1)
