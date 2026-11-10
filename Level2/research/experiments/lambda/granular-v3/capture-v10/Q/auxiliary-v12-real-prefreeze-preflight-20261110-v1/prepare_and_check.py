import pathlib,json,hashlib,copy,datetime,sys,importlib.util,traceback,os
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1];sys.path.insert(0,str(CAP/'python'))
def ref(p):
 raw=p.read_bytes();return {'path':str(p.relative_to(CAP)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def put(p,raw):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb') as f:f.write(raw)
base=CAP/'Q/recorder-backpressure-review-20261109-v1/stage-manifest-v11-v3.json'
combined=CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/result.json'
mapping=CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/cumulative-source-map.json'
assert ref(mapping)['sha256']=='7d0dfb9b727b6a2eae7aa9aa4c8dd3eb016f28342e250002179e5b62b72511dd'
manifest=copy.deepcopy(json.loads(base.read_text()));changes={r['path']:r['candidate'] for r in json.loads(combined.read_text())['source_patch']};patch=json.loads(mapping.read_text())['source_patch_map']
assert len(manifest['files'])==len(patch)==33
for row in manifest['files']:
 rel=row['path'];src=CAP/changes[rel]['path'] if rel in changes else CAP/rel
 raw=src.read_bytes();expected=patch[rel]['after']
 assert len(raw)==expected['bytes'] and hashlib.sha256(raw).hexdigest()==expected['sha256']
 dest=Q/'staged'/rel;put(dest,raw);os.chmod(dest,row['staged_mode'])
 row['staged_bytes']=len(raw);row['staged_sha256']=expected['sha256']
manifest.update(candidate_package_ref=ref(combined),cumulative_map_ref=ref(mapping),prior_stage_manifest_ref=ref(base),candidate_epoch='v12-combined-reviewed-controller-only')
stage=Q/'stage-manifest-v12.json';put(stage,(json.dumps(manifest,indent=2)+'\n').encode())
gate_path=Q/'staged/python/current_native_qualification_transition.py'
spec=importlib.util.spec_from_file_location('root_v12_real_preflight_gate',gate_path);g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
allocation=json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_text())
r={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','stage_manifest_ref':ref(stage),'gate_source_ref':ref(gate_path),'scope':'Existing unmodified preflight function, actual preserved native-parent proof chain and exact33 staged files; no installed-v12 bridge replay or root approval','cloud_calls':0,'reserve_results_requested':False}
try:
 actual=g.preflight_runtime99_controller_successor(CAP,allocation,ref(stage))
 assert actual['source_patch_map']==patch and len(actual['source_patch_paths'])==33
 put(Q/'strict-preflight-result-v12.json',(json.dumps(actual,indent=2)+'\n').encode())
 r.update(status='REAL_STAGED_PREFLIGHT_PASSED_NOT_REVIEWED_OR_ADMITTED',preflight_result_ref=ref(Q/'strict-preflight-result-v12.json'))
except Exception as exc:r.update(status='FAILED',error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc())
r['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();put(Q/'result.json',(json.dumps(r,indent=2)+'\n').encode());print(r['status']);print(r.get('error',''))
sys.exit(1 if r['status']=='FAILED' else 0)
