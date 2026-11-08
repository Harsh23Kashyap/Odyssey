#!/usr/bin/env python3
"""Create a root-reviewed Q-only cohort-observer bridge/cap candidate pack.

This emitter never writes a canonical target. It writes six proposed canonical
JSON documents under a new Q package, plus exact bootstrap beforeimage and a
manifest. A separately reviewed decision authorizes only this candidate-pack
emission. Installation, activation, deployment, campaign admission, cloud use,
and queries are outside this tool.
"""
from __future__ import annotations
import argparse, ast, hashlib, json, os, stat, sys, types
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

HERE=Path(__file__).resolve().parent
CAP=HERE.parents[2]
PREFLIGHT=HERE/'preflight_v4.py'
MANIFEST_SCHEMA='runtime99-cohort-observer-graph-issuer-input-manifest-v1'
DECISION_SCHEMA='runtime99-cohort-observer-graph-pack-root-decision-v1'
DECISION_STATUS='ROOT_REVIEWED_Q_ONLY_COHORT_OBSERVER_GRAPH_PACK_EMISSION_V1'
TRI='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
BRIDGE=TRI+'/controller-runtime99-bridge-candidate-v3'
OWNER=TRI+'/owner-consent-v1.json'
CAP_BOOT='Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json'
CAP_ACTIVE='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json'
PACK='Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/candidate-pack-v1'
EMITTER='Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/emit_graph_pack_v4.py'
CAP_MODULE='Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/staged/python/readiness_cell_cap_extension.py'
PREFLIGHT_REL='Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/preflight_v4.py'
PREFLIGHT_SHA = "7e2d896e9451f79bfb4b1038fa85be8c1e58a0cbed99bd9b7ffba460a61c1de0"
TARGETS={
 'bridge_candidate':BRIDGE+'/bridge-candidate-v3.json',
 'bridge_review':BRIDGE+'/root-review-v3.json',
 'bridge_activation':BRIDGE+'/activation-v3.json',
 'cap_candidate':TRI+'/candidate-v6.json',
 'cap_review':TRI+'/root-review-v6.json',
 'cap_activation':TRI+'/activation-v6.json',
}
PARENT={
 'source_freeze_sha256':'99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084',
 'build_manifest_sha256':'2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b',
 'deployment_index_sha256':'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee',
 'worker_package_sha256':'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad',
 'telemetry_layer_sha256':'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
 'function_prefix':'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75',
}
EXPECTED_CELLS=[
 {'cell_id':'Q6-sf2-m10240-n1','old_absolute_cap':5,'new_absolute_cap':7,'additional_attempts_max':2},
 {'cell_id':'Q1-sf5-m10240-n1','old_absolute_cap':5,'new_absolute_cap':7,'additional_attempts_max':2},
 {'cell_id':'Q6-sf5-m10240-n2','old_absolute_cap':4,'new_absolute_cap':6,'additional_attempts_max':2},
]
CAP_PRODUCTION_PATHS={
 'python/current_native_qualification_transition.py',
 'python/readiness_cell_cap_extension.py',
 'python/runtime99_controller_bridge.py',
 'python/runtime99_readiness_continuity.py',
}
class Refusal(ValueError): pass
def need(ok,code):
 if not ok: raise Refusal(code)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def canon(obj): return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def ref(path,raw): return {'path':path,'bytes':len(raw),'sha256':sha(raw)}
def safe_path(root,rel):
 q=PurePosixPath(rel)
 need(isinstance(rel,str) and rel and not q.is_absolute() and q.as_posix()==rel and '\\' not in rel and all(x not in ('','.','..') for x in q.parts),'PATH_INVALID:'+str(rel))
 p=root
 for part in q.parts:
  p=p/part; need(not p.is_symlink(),'PATH_SYMLINK:'+rel)
 return p
def read_ref(root,row,limit=32*1024*1024):
 need(isinstance(row,dict) and set(row)=={'path','bytes','sha256'},'REF_SHAPE')
 p=safe_path(root,row['path']); need(p.is_file(),'REF_MISSING:'+row['path'])
 st=p.stat(); need(stat.S_ISREG(st.st_mode) and type(row['bytes']) is int and 0<st.st_size<=limit,'REF_SIZE:'+row['path'])
 raw=p.read_bytes(); after=p.stat()
 need(len(raw)==st.st_size==after.st_size and (st.st_dev,st.st_ino,st.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_mtime_ns),'REF_CHANGED:'+row['path'])
 need(ref(row['path'],raw)==row,'REF_MISMATCH:'+row['path'])
 return raw
def read_actual(root,path,limit=32*1024*1024):
 p=safe_path(root,path); need(p.is_file(),'PATH_MISSING:'+path)
 st=p.stat(); need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=limit,'PATH_SIZE:'+path)
 raw=p.read_bytes(); after=p.stat()
 need(len(raw)==st.st_size==after.st_size and (st.st_dev,st.st_ino,st.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_mtime_ns),'PATH_CHANGED:'+path)
 return raw
def j(raw,label):
 try: v=json.loads(raw)
 except Exception as e: raise Refusal(label+'_JSON') from e
 need(isinstance(v,dict),label+'_OBJECT'); return v
def load_preflight(root):
 raw=read_actual(root,PREFLIGHT_REL,512*1024)
 expected=sha(raw)
 need(expected==PREFLIGHT_SHA,'PREFLIGHT_PIN')
 module=types.ModuleType('_graph_preflight_v3_exact_bytes')
 exec(compile(raw,str(root/PREFLIGHT_REL),'exec'),module.__dict__)
 return module,raw
def extract_cap_constant(raw,name):
 tree=ast.parse(raw.decode('utf-8'))
 for node in tree.body:
  if isinstance(node,(ast.Assign,ast.AnnAssign)):
   targets=node.targets if isinstance(node,ast.Assign) else [node.target]
   if any(isinstance(t,ast.Name) and t.id==name for t in targets):
    return ast.literal_eval(node.value)
 raise Refusal('CAP_CONSTANT_NOT_FOUND:'+name)
def validate_inputs(root,manifest_ref,cap_boot_ref):
 manifest_raw=read_ref(root,manifest_ref,256*1024); manifest=j(manifest_raw,'MANIFEST')
 preflight,preflight_raw=load_preflight(root)
 preflight_ref=ref(PREFLIGHT_REL,preflight_raw)
 preflight_summary=preflight.validate_manifest(root,manifest)
 need(manifest.get('schema')==MANIFEST_SCHEMA,'MANIFEST_SCHEMA')
 refs=manifest['refs']
 need(refs.get('cap_bootstrap_candidate_ref')==cap_boot_ref,'CAP_BOOTSTRAP_MANIFEST_BINDING')
 def get(k,limit=32*1024*1024):
  r=refs[k]; return r,read_ref(root,r,limit)
 sc_ref,sc_raw=get('source_transition_candidate_ref'); sc=j(sc_raw,'SOURCE_CANDIDATE')
 sr_ref,sr_raw=get('source_transition_root_review_ref'); sr=j(sr_raw,'SOURCE_REVIEW')
 strict_ref,strict_raw=get('strict_source_result_ref'); strict=j(strict_raw,'STRICT_RESULT')
 contract_ref,contract_raw=get('source_contract_ref'); contract=j(contract_raw,'SOURCE_CONTRACT')
 freeze_ref,freeze_raw=get('successor_freeze_ref'); build_ref,build_raw=get('successor_build_candidate_ref'); build=j(build_raw,'SUCCESSOR_BUILD')
 closure_ref,_=get('source_closure_ref'); closure_review_ref,_=get('source_closure_root_review_ref')
 continuity={}
 for out,key,lim in [('contract_ref','native_continuity_contract_ref',128*1024),('verifier_ref','native_continuity_verifier_ref',512*1024),('result_ref','native_continuity_result_ref',2*1024*1024)]:
  continuity[out],raw=get(key,lim)
  if out=='result_ref':
   result=j(raw,'CONTINUITY_RESULT')
   need(result.get('schema')=='readiness-runtime99-continuity-result-v1' and result.get('status')=='SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION' and result.get('source_freeze_sha256')==PARENT['source_freeze_sha256'] and result.get('build_manifest_sha256')==PARENT['build_manifest_sha256'] and result.get('deployment_index_sha256')==PARENT['deployment_index_sha256'] and result.get('current_dispatches')==result.get('current_settled')==result.get('current_eligible')==37 and result.get('new_native_qualification_claimed') is False and result.get('campaign_admission') is False and result.get('deployment_authorized') is False and result.get('query_invoked') is False and result.get('reserve_opened') is False,'CONTINUITY_STATE')
 owner_ref={'path':OWNER,'bytes':1383,'sha256':'108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85'}
 owner=j(read_ref(root,owner_ref,64*1024),'OWNER')
 need(owner.get('schema')=='readiness-three-cell-owner-consent-v1' and owner.get('status')=='OWNER_APPROVED_NOT_ACTIVATED' and owner.get('activation_issued') is False and owner.get('lambda_invocation_authorized_by_this_receipt_alone') is False and owner.get('cells')==EXPECTED_CELLS and owner.get('maximum_additional_attempts')==6 and owner.get('shared_readiness_ceiling')==231 and owner.get('global_attempt_ceiling')==15584 and owner.get('all_previous_dispatches_remain_charged') is True and owner.get('all_other_cells_unchanged') is True and owner.get('dispatch_refunds') is False,'OWNER_SCOPE')
 runtime=manifest['active_runtime_parent']; need(all(runtime.get(k)==PARENT[src] for k,src in [('source_freeze_sha256','source_freeze_sha256'),('build_manifest_sha256','build_manifest_sha256'),('worker_package_sha256','worker_package_sha256'),('telemetry_layer_sha256','telemetry_layer_sha256'),('function_prefix','function_prefix')]),'RUNTIME_PARENT')
 need(sc.get('schema')=='runtime99-controller-source-transition-candidate-v3' and sc.get('status')=='RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION' and sr.get('schema')=='native-readiness-epoch-source-review-v3' and sr.get('status')=='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3','SOURCE_STATE')
 need(sc.get('runtime_parent')==sr.get('runtime_parent')==PARENT,'SOURCE_RUNTIME_PARENT')
 need(sc.get('successor_freeze_ref')==freeze_ref and sc.get('successor_build_ref')==build_ref and sr.get('successor_freeze_ref')==freeze_ref and sr.get('successor_build_ref')==build_ref,'SOURCE_SUCCESSOR_BINDING')
 need(build.get('source_freeze_sha256')==freeze_ref['sha256'] and build.get('package_sha256')==PARENT['worker_package_sha256'] and build.get('telemetry_layer_sha256')==PARENT['telemetry_layer_sha256'],'SUCCESSOR_BUILD_IDENTITY')
 binding=strict.get('binding',{}); paths=binding.get('source_patch_paths'); patch_map=sc.get('source_patch_map')
 need(isinstance(paths,list) and paths==sorted(set(paths)) and isinstance(patch_map,dict) and sorted(patch_map)==paths and binding.get('source_contract_ref')==contract_ref and binding.get('source_candidate_ref')==sc_ref and binding.get('source_review_ref')==sr_ref,'STRICT_PATCH_BINDING')
 parent_refs=sc.get('parent_refs'); need(isinstance(parent_refs,dict) and set(parent_refs)=={'freeze','build','index'},'PARENT_REF_SET')
 for key,row in parent_refs.items(): read_ref(root,row,32*1024*1024)
 need(cap_boot_ref.get('path')==CAP_BOOT,'CAP_BOOTSTRAP_PATH')
 cap_boot_raw=read_ref(root,cap_boot_ref,512*1024); cap=j(cap_boot_raw,'CAP_BOOTSTRAP')
 need(cap.get('schema')=='readiness-cell-cap-extension-three-cell-candidate-v6' and cap.get('status')=='OWNER_APPROVED_ROOT_REVIEW_PENDING' and isinstance(cap.get('runtime99_bridge_refs'),dict),'CAP_BOOTSTRAP_STATE')
 cap_module_raw=read_actual(root,CAP_MODULE,512*1024)
 pins=extract_cap_constant(cap_module_raw,'TRI_EXPECTED_SOURCE_PINS')
 expected_scope=extract_cap_constant(cap_module_raw,'TRI_EXPECTED_SCOPE')
 cap_module_file=next((r for r in contract.get('files',[]) if r.get('path')=='python/readiness_cell_cap_extension.py'),None)
 need(isinstance(cap_module_file,dict) and cap_module_file.get('after',{}).get('bytes')==len(cap_module_raw) and cap_module_file.get('after',{}).get('sha256')==sha(cap_module_raw),'CAP_MODULE_CONTRACT_BINDING')
 need(cap.get('source_pins')==pins,'CAP_BOOTSTRAP_SOURCE_PINS')
 need(cap.get('scope')==expected_scope and cap.get('campaign_id')=='lambda-granular-v3-capture-r10' and cap.get('block')=='readiness','CAP_BOOTSTRAP_SCOPE')
 active=j(read_actual(root,CAP_ACTIVE,512*1024),'ACTIVE_CAP_V5')
 need(active.get('schema')=='readiness-cell-cap-extension-three-cell-candidate-v5'
      and active.get('status')=='OWNER_APPROVED_ROOT_REVIEW_PENDING'
      and active.get('campaign_admission') is False
      and active.get('deployment_authorized') is False,
      'ACTIVE_CAP_V5_NOT_PENDING')
 expected_boot=dict(active)
 expected_boot['schema']='readiness-cell-cap-extension-three-cell-candidate-v6'
 expected_boot['source_pins']=pins
 need(cap==expected_boot,'CAP_BOOTSTRAP_NOT_EXACT_V5_SUCCESSOR')
 for path,pin in pins.items():
  row=next((r for r in contract.get('files',[]) if r.get('path')==path),None)
  if row is not None: need(row.get('after',{}).get('bytes')==pin.get('bytes') and row.get('after',{}).get('sha256')==pin.get('sha256'),'CAP_PIN_CONTRACT:'+path)
 bridge={
  'schema':'runtime99-controller-bridge-candidate-v3','status':'RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V3_NOT_ACTIVE',
  'parent_runtime':PARENT,'parent_freeze_ref':parent_refs['freeze'],'parent_build_ref':parent_refs['build'],'parent_index_ref':parent_refs['index'],
  'owner_consent_ref':owner_ref,'runtime_continuity':continuity,
  'source_transition_candidate_ref':sc_ref,'source_transition_review_ref':sr_ref,
  'source_package_closure_ref':closure_ref,'source_package_closure_review_ref':closure_review_ref,
  'issuer_input_manifest_ref':manifest_ref,'successor_freeze_ref':freeze_ref,'successor_build_ref':build_ref,
  'controller_patch_paths':paths,'current_runtime_identity_unchanged':True,'predecessor_551_rows_eligible':False,
  'new_measurements_claimed':False,'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False,
 }
 bridge_raw=canon(bridge); bridge_ref=ref(TARGETS['bridge_candidate'],bridge_raw)
 return {'manifest_ref':manifest_ref,'preflight_ref':preflight_ref,'preflight_summary':preflight_summary,'manifest':manifest,'refs':refs,
  'source_candidate':sc,'source_review':sr,'strict':strict,'source_contract':contract,'successor_build':build,
  'closure_ref':closure_ref,'closure_review_ref':closure_review_ref,'owner_ref':owner_ref,'continuity':continuity,
  'cap_bootstrap_ref':cap_boot_ref,'cap_bootstrap_raw':cap_boot_raw,'cap_bootstrap':cap,
  'source_patch_map':patch_map,'source_patch_paths':paths,'bridge_candidate':bridge,
  'bridge_candidate_raw':bridge_raw,'bridge_candidate_ref':bridge_ref}
def parse_utc(value):
 need(isinstance(value,str),'DECISION_TIME_MISSING')
 try: dt=datetime.fromisoformat(value.replace('Z','+00:00'))
 except ValueError as e: raise Refusal('DECISION_TIME_INVALID') from e
 need(dt.tzinfo is not None and dt.utcoffset()==timezone.utc.utcoffset(dt),'DECISION_TIME_NOT_UTC')
 return dt.isoformat()
def make_docs(root,g,decision_ref,reviewed_utc):
 bridge=g['bridge_candidate']; bridge_ref=g['bridge_candidate_ref']; owner=g['owner_ref']; cont=g['continuity']; refs=g['refs']; common={
  'owner_consent_ref':owner,'runtime_continuity_result_ref':cont['result_ref'],
  'source_transition_candidate_ref':refs['source_transition_candidate_ref'],
  'source_transition_review_ref':refs['source_transition_root_review_ref'],
  'source_package_closure_ref':g['closure_ref'],'source_package_closure_review_ref':g['closure_review_ref'],
  'issuer_input_manifest_ref':g['manifest_ref'],'successor_freeze_ref':refs['successor_freeze_ref'],
  'successor_build_ref':refs['successor_build_candidate_ref']}
 b_review=canon({'schema':'runtime99-controller-bridge-root-review-v3','status':'ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3',**common,
  'candidate_ref':bridge_ref,'controller_patch_paths':g['source_patch_paths'],'reviewed_by':'root','reviewed_utc':reviewed_utc,
  'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False})
 b_review_ref=ref(TARGETS['bridge_review'],b_review)
 b_activation=canon({'schema':'runtime99-controller-bridge-activation-v3','status':'ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3',**common,
  'candidate_ref':bridge_ref,'root_review_ref':b_review_ref,'issued_by':'root','issued_utc':reviewed_utc,'root_decision_ref':decision_ref,
  'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False})
 b_activation_ref=ref(TARGETS['bridge_activation'],b_activation)
 bridge_refs={'candidate_ref':bridge_ref,'root_review_ref':b_review_ref,'activation_ref':b_activation_ref}
 cap=dict(g['cap_bootstrap']); cap['runtime99_bridge_refs']=bridge_refs
 cap['issuer_input_manifest_ref']=g['manifest_ref']; cap['source_package_closure_ref']=g['closure_ref']; cap['source_package_closure_review_ref']=g['closure_review_ref']
 cap_raw=canon(cap); cap_ref=ref(TARGETS['cap_candidate'],cap_raw)
 owner_doc=j(read_ref(root,owner,64*1024),'OWNER'); approval=owner_doc.get('approval_source',{}).get('call_id'); need(isinstance(approval,str) and approval,'OWNER_APPROVAL_CALL_ID')
 scope=cap.get('scope'); need(isinstance(scope,dict),'CAP_SCOPE')
 scope_sha=sha(json.dumps(scope,sort_keys=True,separators=(',',':')).encode())
 production=[]
 for path in sorted(CAP_PRODUCTION_PATHS):
  row=g['source_patch_map'].get(path); need(isinstance(row,dict) and isinstance(row.get('after'),dict),'CAP_PATCH_ROW:'+path)
  production.append({'path':path,**row['after']})
 cap_review=canon({'schema':'readiness-cell-cap-extension-three-cell-root-review-v6','status':'ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V6',
  'candidate_ref':cap_ref,'owner_consent_ref':owner,'scope_sha256':scope_sha,'owner_approval_call_id':approval,
  'runtime99_bridge_refs':bridge_refs,'issuer_input_manifest_ref':g['manifest_ref'],'source_package_closure_ref':g['closure_ref'],
  'source_package_closure_review_ref':g['closure_review_ref'],'runtime_continuity':cont,'production_patch':production,
  'reviewed_by':'root','reviewed_utc':reviewed_utc,'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False})
 cap_review_ref=ref(TARGETS['cap_review'],cap_review)
 cap_activation=canon({'schema':'readiness-cell-cap-extension-three-cell-activation-v6','status':'ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V6',
  'candidate_ref':cap_ref,'owner_consent_ref':owner,'root_review_ref':cap_review_ref,'owner_approval_call_id':approval,
  'scope_sha256':scope_sha,'runtime_continuity_result_ref':cont['result_ref'],'runtime99_bridge_refs':bridge_refs,
  'issuer_input_manifest_ref':g['manifest_ref'],'source_package_closure_ref':g['closure_ref'],
  'source_package_closure_review_ref':g['closure_review_ref'],'production_patch':production,'issued_by':'root','issued_utc':reviewed_utc,
  'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False,'dispatch_refunds':False})
 proposed={name:canon(doc) for name,doc in []}
 canonical_docs={TARGETS['bridge_candidate']:g['bridge_candidate_raw'],TARGETS['bridge_review']:b_review,
  TARGETS['bridge_activation']:b_activation,TARGETS['cap_candidate']:cap_raw,TARGETS['cap_review']:cap_review,TARGETS['cap_activation']:cap_activation}
 staged={PACK+'/proposed/'+path:raw for path,raw in canonical_docs.items()}
 staged[PACK+'/beforeimages/bootstrap-cap-candidate-v6.json']=g['cap_bootstrap_raw']
 descriptor={'schema':'runtime99-cohort-observer-graph-candidate-pack-v1','status':'Q_ONLY_PLANNED_NOT_INSTALLED',
  'campaign_id':'lambda-granular-v3-capture-r10','manifest_ref':g['manifest_ref'],'root_decision_ref':decision_ref,
  'emitter_ref':None,'preflight_ref':g['preflight_ref'],'planned_targets':{name:{'canonical_path':path,'package_member':PACK+'/proposed/'+path,**ref(path,canonical_docs[path])} for name,path in TARGETS.items()},
  'beforeimages':[{'role':'cap-v6-bootstrap-preimage','package_member':PACK+'/beforeimages/bootstrap-cap-candidate-v6.json',**ref(CAP_BOOT,g['cap_bootstrap_raw'])}],
  'package_content_members_excluding_descriptor':sorted(staged),'canonical_writes_performed':False,'activation_installed':False,
  'deployment_authorized':False,'campaign_admission':False,'cloud_calls_performed':False,'query_invoked':False}
 staged[PACK+'/pack-descriptor-v1.json']=canon(descriptor)
 return staged,descriptor
def validate_decision(root,path,expected_sha,g,cap_boot_ref):
 raw=read_actual(root,path,256*1024); need(sha(raw)==expected_sha,'ROOT_DECISION_SHA')
 d=j(raw,'ROOT_DECISION'); need(d.get('schema')==DECISION_SCHEMA and d.get('status')==DECISION_STATUS and d.get('mode')=='Q_ONLY_CANDIDATE_PACK_EMISSION','ROOT_DECISION_STATE')
 emitter_raw=read_actual(root,EMITTER,2*1024*1024)
 need(d.get('manifest_ref')==g['manifest_ref'] and d.get('preflight_ref')==g['preflight_ref'] and d.get('emitter_ref')==ref(EMITTER,emitter_raw) and d.get('cap_bootstrap_candidate_ref')==cap_boot_ref,'ROOT_DECISION_INPUT_BINDING')
 need(d.get('planned_target_paths')==TARGETS and d.get('candidate_pack_path')==PACK,'ROOT_DECISION_OUTPUT_BINDING')
 need(d.get('authority')=={'candidate_pack_emission':True,'canonical_writes':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False},'ROOT_DECISION_AUTHORITY')
 need(d.get('reviewed_by')=='root','ROOT_DECISION_REVIEWER')
 return raw,d,parse_utc(d.get('reviewed_utc'))
def emit(root,docs):
 need(isinstance(docs,dict) and docs and all(isinstance(k,str) and k.startswith(PACK+'/') for k in docs),'OUTPUT_SCOPE')
 out=safe_path(root,PACK); need(not out.exists(),'OUTPUT_ALREADY_EXISTS')
 out.mkdir(parents=True,exist_ok=False)
 for rel,raw in docs.items():
  p=safe_path(root,rel); p.parent.mkdir(parents=True,exist_ok=True)
  fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--root',type=Path,default=CAP); ap.add_argument('--manifest',required=True); ap.add_argument('--manifest-sha256',required=True); ap.add_argument('--cap-bootstrap-path',default=CAP_BOOT); ap.add_argument('--cap-bootstrap-sha256',required=True); ap.add_argument('--preview',action='store_true'); ap.add_argument('--emit-candidate-pack',action='store_true'); ap.add_argument('--root-decision'); ap.add_argument('--root-decision-sha256'); a=ap.parse_args()
 need(a.preview != a.emit_candidate_pack,'CHOOSE_PREVIEW_OR_EMIT'); root=a.root.resolve(strict=True)
 mraw=read_actual(root,a.manifest,256*1024); need(sha(mraw)==a.manifest_sha256,'MANIFEST_SHA'); mr=ref(a.manifest,mraw)
 capraw=read_actual(root,a.cap_bootstrap_path,512*1024); cr=ref(a.cap_bootstrap_path,capraw); need(cr['sha256']==a.cap_bootstrap_sha256,'CAP_BOOTSTRAP_SHA')
 g=validate_inputs(root,mr,cr)
 if a.preview:
  # Preview generation uses stable placeholder review metadata and writes nothing.
  dt='2000-01-01T00:00:00+00:00'; placeholder={'path':'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/ROOT_DECISION_REF_REQUIRED','bytes':1,'sha256':'0'*64}
  docs,descriptor=make_docs(root,g,placeholder,dt)
  print(json.dumps({'status':'PREVIEW_VALIDATED_NO_WRITES','manifest_ref':mr,'emitter_ref':ref(EMITTER,read_actual(root,EMITTER,2*1024*1024)),'preflight_ref':g['preflight_ref'],'cap_bootstrap_candidate_ref':cr,'candidate_pack_path':PACK,'planned_target_paths':TARGETS,'preview_member_refs':{name:row for name,row in descriptor['planned_targets'].items()},'root_decision_required':True,'canonical_writes_performed':False,'activation_installed':False,'campaign_admission':False,'cloud_calls_performed':False,'query_invoked':False},sort_keys=True)); return 0
 need(a.root_decision and a.root_decision_sha256,'ROOT_DECISION_REQUIRED')
 decision_raw,decision,reviewed=validate_decision(root,a.root_decision,a.root_decision_sha256,g,cr); decision_ref=ref(a.root_decision,decision_raw)
 docs,descriptor=make_docs(root,g,decision_ref,reviewed)
 # Emitter self-reference is represented by its stable exact bytes in descriptor;
 # the descriptor is written after its content ref is computed, without recursion.
 emitter_ref=ref(EMITTER,read_actual(root,EMITTER,2*1024*1024)); descriptor['emitter_ref']=emitter_ref
 docs[PACK+'/pack-descriptor-v1.json']=canon(descriptor)
 emit(root,docs)
 print(json.dumps({'status':'Q_ONLY_CANDIDATE_PACK_EMITTED_NOT_INSTALLED','manifest_ref':mr,'root_decision_ref':decision_ref,'emitter_ref':emitter_ref,'preflight_ref':g['preflight_ref'],'candidate_pack_path':PACK,'member_count':len(docs),'planned_targets':descriptor['planned_targets'],'canonical_writes_performed':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls_performed':False,'query_invoked':False},sort_keys=True)); return 0
if __name__=='__main__':
 try: raise SystemExit(main())
 except (Refusal,ValueError,OSError) as exc:
  print(json.dumps({'status':'REFUSED','error':str(exc),'canonical_writes_performed':False},sort_keys=True),file=sys.stderr); raise SystemExit(2)
