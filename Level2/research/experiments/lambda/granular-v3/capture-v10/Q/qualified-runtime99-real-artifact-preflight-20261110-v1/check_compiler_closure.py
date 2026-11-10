import pathlib,json,hashlib,datetime,sys,importlib.util,traceback
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1];sys.path.insert(0,str(CAP/'python'))
def load(path,name):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
candidate=CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/staged/python/campaign.py'
assert hashlib.sha256(candidate.read_bytes()).hexdigest()=='18261468283cc256349d412c229d333f05a3d7449fc9ef9cd899e8ea86c39958'
m=load(candidate,'actual_native99_closure_candidate');g=load(CAP/'python/current_native_qualification_transition.py','actual_v11_source_gate')
pre=json.loads((CAP/'Q/recorder-backpressure-review-20261109-v1/activation-v11/strict-preflight-result-v3.json').read_text())
parent=json.loads((CAP/pre['parent_refs']['freeze']['path']).read_text());current=json.loads((CAP/'evidence/source/freeze.json').read_text())
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','scope':'Actual installed v11 compiler closure relative to native99; proposed seven paths classified separately, not installed-v12 verification','cloud_calls':0,'reserve_access':False}
try:
 inputs,paths=m._verify_qualified_runtime99_compiler_closure(CAP,g,pre,parent,current)
 proposed=json.loads((CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/result.json').read_text())['source_patch']
 classifications={r['path']:m.requires_worker_rebuild(CAP,CAP/r['path']) for r in proposed}
 assert len(classifications)==7 and not any(classifications.values())
 result.update(status='CURRENT_COMPILER_CLOSURE_VERIFIED_PROPOSED_PATHS_CONTROLLER_ONLY',compiler_input_count=len(inputs),compiler_input_paths_sha256=hashlib.sha256(json.dumps(inputs,separators=(',',':')).encode()).hexdigest(),current_controller_patch_paths=paths,proposed_requires_worker_rebuild=classifications)
except Exception as exc:result.update(status='FAILED',error_type=type(exc).__name__,error=str(exc),traceback=traceback.format_exc())
result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (Q/'compiler-closure-result.json').open('x') as f:json.dump(result,f,indent=2)
print(result['status']);print(result.get('error',''));print('compiler_inputs',result.get('compiler_input_count'))
sys.exit(1 if result['status']=='FAILED' else 0)
