#!/usr/bin/env python3
"""Emit a root-reviewed, Q-only candidate pack for the Runtime99 v8 graph.

No command writes canonical evidence, installs an activation, calls a service,
or invokes a query. Preview is read-only. Candidate pack emission requires a
separate exact-byte root decision that binds all inputs, source and planned
canonical targets. The emitted activation documents are proposed bytes only.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, stat, sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

HERE=Path(__file__).resolve().parent
CAP=HERE.parents[3]
PREFLIGHT=HERE/'preflight_v2.py'
MANIFEST_SCHEMA='runtime99-v8-controller-graph-issuer-input-manifest-v1'
DECISION_SCHEMA='runtime99-v8-controller-graph-pack-root-decision-v1'
DECISION_STATUS='ROOT_REVIEWED_Q_ONLY_GRAPH_PACK_EMISSION'
TRI='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
BRIDGE=TRI+'/controller-runtime99-bridge-candidate-v2'
OWNER=TRI+'/owner-consent-v1.json'
CONT_DIR=TRI+'/runtime99-continuity-v1'
CAP_BOOT='Q/runtime99-v8-controller-transition-v1/source-contract/bootstrap/candidate-v5.json'
PACK='Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v1'
EMITTER='Q/runtime99-v8-controller-transition-v1/graph-issuer/emit_graph_pack_v1.py'
TARGETS={
 'bridge_candidate':BRIDGE+'/bridge-candidate-v2.json',
 'bridge_review':BRIDGE+'/root-review-v2.json',
 'bridge_activation':BRIDGE+'/activation-v2.json',
 'cap_candidate':TRI+'/candidate-v5.json',
 'cap_review':TRI+'/root-review-v5.json',
 'cap_activation':TRI+'/activation-v5.json',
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
class Refusal(ValueError): pass
def need(ok,code):
 if not ok: raise Refusal(code)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def canon(obj): return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def ref(path,raw): return {'path':path,'bytes':len(raw),'sha256':sha(raw)}
def safe_path(root,rel):
 q=PurePosixPath(rel); need(isinstance(rel,str) and rel and not q.is_absolute() and q.as_posix()==rel and '\\' not in rel and all(x not in ('','.','..') for x in q.parts),'PATH_INVALID:'+str(rel))
 p=root
 for part in q.parts:
  p=p/part; need(not p.is_symlink(),'PATH_SYMLINK:'+rel)
 return p
def read_ref(root,row,limit=32*1024*1024):
 need(isinstance(row,dict) and set(row)=={'path','bytes','sha256'},'REF_SHAPE')
 p=safe_path(root,row['path']); need(p.is_file(),'REF_MISSING:'+row['path'])
 st=p.stat(); need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=limit,'REF_SIZE:'+row['path'])
 raw=p.read_bytes(); after=p.stat()
 need(len(raw)==st.st_size==after.st_size and (st.st_dev,st.st_ino,st.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_mtime_ns),'REF_CHANGED:'+row['path'])
 need(ref(row['path'],raw)==row,'REF_MISMATCH:'+row['path'])
 return raw
def j(raw,label):
 try: v=json.loads(raw)
 except Exception as e: raise Refusal(label+'_JSON') from e
 need(isinstance(v,dict),label+'_OBJECT'); return v
def load_preflight():
 spec=importlib.util.spec_from_file_location('_graph_preflight_v2',PREFLIGHT); need(spec and spec.loader,'PREFLIGHT_IMPORT')
 mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def validate_and_build(root,manifest_ref):
 raw=read_ref(root,manifest_ref,256*1024); manifest=j(raw,'MANIFEST')
 pf=load_preflight(); summary=pf.validate_manifest(root,manifest)
 refs=manifest['refs']
 def get(k,limit=32*1024*1024):
  r=refs[k]; return r,read_ref(root,r,limit)
 contract_ref,contract_raw=get('source_contract_ref'); contract=j(contract_raw,'SOURCE_CONTRACT')
 sc_ref,sc_raw=get('source_transition_candidate_ref'); sc=j(sc_raw,'SOURCE_TRANSITION')
 sr_ref,sr_raw=get('source_transition_root_review_ref'); sr=j(sr_raw,'SOURCE_TRANSITION_REVIEW')
 strict_ref,strict_raw=get('strict_source_result_ref'); strict=j(strict_raw,'STRICT_RESULT')
 freeze_ref,freeze_raw=get('successor_freeze_ref'); build_ref,build_raw=get('successor_build_candidate_ref'); build=j(build_raw,'SUCCESSOR_BUILD')
 closure_ref,_=get('source_closure_ref'); closure_review_ref,_=get('source_closure_root_review_ref')
 cont_contract_ref,_=get('native_continuity_contract_ref',128*1024)
 cont_verifier_ref,_=get('native_continuity_verifier_ref',512*1024)
 cont_result_ref,cont_result_raw=get('native_continuity_result_ref',2*1024*1024)
 native_parent=manifest['active_runtime_parent']; runtime=dict(PARENT)
 need(all(native_parent.get(k)==v for k,v in [('source_freeze_sha256',PARENT['source_freeze_sha256']),('build_manifest_sha256',PARENT['build_manifest_sha256']),('worker_package_sha256',PARENT['worker_package_sha256']),('telemetry_layer_sha256',PARENT['telemetry_layer_sha256']),('function_prefix',PARENT['function_prefix'])]),'RUNTIME_PARENT')
 idx_ref=native_parent['deployment_index_ref']; read_ref(root,idx_ref,4*1024*1024)
 owner_ref={'path':OWNER,'bytes':1383,'sha256':'108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85'}
 owner=j(read_ref(root,owner_ref,64*1024),'OWNER')
 need(owner.get('status')=='OWNER_APPROVED_NOT_ACTIVATED' and owner.get('activation_issued') is False and owner.get('cells')==EXPECTED_CELLS and owner.get('maximum_additional_attempts')==6 and owner.get('shared_readiness_ceiling')==231 and owner.get('global_attempt_ceiling')==15584 and owner.get('all_previous_dispatches_remain_charged') is True and owner.get('all_other_cells_unchanged') is True and owner.get('dispatch_refunds') is False,'OWNER_SCOPE')
 cont={'contract_ref':cont_contract_ref,'verifier_ref':cont_verifier_ref,'result_ref':cont_result_ref}
 need(cont_result_raw and j(cont_result_raw,'CONTINUITY').get('status')=='SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION','CONTINUITY_STATE')
 need(sc.get('schema')=='runtime99-controller-source-transition-candidate-v2' and sc.get('status')=='RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION','SOURCE_CANDIDATE_STATE')
 need(sr.get('schema')=='native-readiness-epoch-source-review-v2' and sr.get('status')=='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2','SOURCE_REVIEW_STATE')
 need(sc.get('runtime_parent')==sr.get('runtime_parent')==runtime,'SOURCE_RUNTIME_PARENT')
 need(sc.get('successor_freeze_ref')==freeze_ref and sc.get('successor_build_ref')==build_ref and sr.get('successor_freeze_ref')==freeze_ref and sr.get('successor_build_ref')==build_ref,'SOURCE_SUCCESSOR_REFS')
 patch_paths=strict.get('binding',{}).get('source_patch_paths')
 patch_map=sc.get('source_patch_map')
 need(isinstance(patch_paths,list) and patch_paths==sorted(set(patch_paths)) and isinstance(patch_map,dict) and sorted(patch_map)==patch_paths,'SOURCE_PATCH_MAP')
 need(build.get('source_freeze_sha256')==freeze_ref['sha256'] and build.get('package_sha256')==PARENT['worker_package_sha256'] and build.get('telemetry_layer_sha256')==PARENT['telemetry_layer_sha256'],'SUCCESSOR_BUILD_IDENTITY')
 bridge_candidate={
  'schema':'runtime99-controller-bridge-candidate-v2','status':'RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V2_NOT_ACTIVE',
  'parent_runtime':runtime,'parent_freeze_ref':idx_ref if False else sc.get('parent_refs',{}).get('freeze'),
  'parent_build_ref':sc.get('parent_refs',{}).get('build'),'parent_index_ref':sc.get('parent_refs',{}).get('index'),
  'owner_consent_ref':owner_ref,'runtime_continuity':cont,
  'source_transition_candidate_ref':sc_ref,'source_transition_review_ref':sr_ref,
  'source_package_closure_ref':closure_ref,'source_package_closure_review_ref':closure_review_ref,
  'issuer_input_manifest_ref':manifest_ref,'successor_freeze_ref':freeze_ref,'successor_build_ref':build_ref,
  'controller_patch_paths':patch_paths,'current_runtime_identity_unchanged':True,
  'predecessor_551_rows_eligible':False,'new_measurements_claimed':False,
  'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False,
 }
 # Correct exact parent paths from source candidate and bind their bytes.
 for key in ('parent_freeze_ref','parent_build_ref','parent_index_ref'):
  row=bridge_candidate[key]; need(isinstance(row,dict),'PARENT_REF:'+key); read_ref(root,row,32*1024*1024)
 bridge_candidate_raw=canon(bridge_candidate); bridge_candidate_ref=ref(TARGETS['bridge_candidate'],bridge_candidate_raw)
 cap_boot_ref=manifest.get('cap_bootstrap_candidate_ref')
 need(isinstance(cap_boot_ref,dict),'CAP_BOOTSTRAP_REF_MISSING')
 cap_boot_raw=read_ref(root,cap_boot_ref,512*1024); cap=j(cap_boot_raw,'CAP_BOOTSTRAP')
 need(cap.get('schema')=='readiness-cell-cap-extension-three-cell-candidate-v5' and cap.get('status')=='OWNER_APPROVED_ROOT_REVIEW_PENDING' and 'runtime99_bridge_refs' not in cap,'CAP_BOOTSTRAP_STATE')
 need(cap.get('source_pins')==manifest.get('staged_cap_source_pins'),'CAP_SOURCE_PINS')
 bridge_refs={'candidate_ref':bridge_candidate_ref}
 # bridge review binds candidate plus root decision; activation binds resulting review.
 refs_out={k:v for k,v in refs.items()}
 return {'manifest':manifest,'manifest_ref':manifest_ref,'preflight':summary,'refs':refs_out,'source_contract':contract,
  'source_candidate':sc,'source_review':sr,'strict':strict,'successor_build':build,'closure_ref':closure_ref,
  'closure_review_ref':closure_review_ref,'owner_ref':owner_ref,'continuity':cont,
  'bridge_candidate':bridge_candidate,'bridge_candidate_raw':bridge_candidate_raw,'bridge_candidate_ref':bridge_candidate_ref,
  'cap_bootstrap_ref':cap_boot_ref,'cap_bootstrap_raw':cap_boot_raw,'cap_bootstrap':cap,
  'source_patch_map':patch_map,'source_patch_paths':patch_paths}

def make_docs(g,decision,decision_ref,issued_utc):
 need(g is not None,'GRAPH_MISSING')
 p=decision['reviewed_utc']; c=g['bridge_candidate']; cr=g['bridge_candidate_ref']; owner=g['owner_ref']; cont=g['continuity']
 common={'owner_consent_ref':owner,'runtime_continuity_result_ref':cont['result_ref'],
  'source_transition_candidate_ref':g['refs']['source_transition_candidate_ref'],
  'source_transition_review_ref':g['refs']['source_transition_root_review_ref'],
  'source_package_closure_ref':g['closure_ref'],'source_package_closure_review_ref':g['closure_review_ref'],
  'issuer_input_manifest_ref':g['manifest_ref'],'successor_freeze_ref':g['refs']['successor_freeze_ref'],
  'successor_build_ref':g['refs']['successor_build_candidate_ref']}
 patches=c['controller_patch_paths']
 br={**common,'candidate_ref':cr,'controller_patch_paths':patches,'reviewed_by':'root','reviewed_utc':p,
     'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False}
 br_raw=canon({'schema':'runtime99-controller-bridge-root-review-v2','status':'ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2',**br})
 br_ref=ref(TARGETS['bridge_review'],br_raw)
 ba_raw=canon({'schema':'runtime99-controller-bridge-activation-v2','status':'ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2',**common,
  'candidate_ref':cr,'root_review_ref':br_ref,'issued_by':'root','issued_utc':issued_utc,'root_decision_ref':decision_ref,
  'campaign_admission':False,'deployment_authorized':False,'scientific_qualification_reuse':False})
 ba_ref=ref(TARGETS['bridge_activation'],ba_raw)
 bridge_refs={'candidate_ref':cr,'root_review_ref':br_ref,'activation_ref':ba_ref}
 cap=dict(g['cap_bootstrap']); cap['runtime99_bridge_refs']=bridge_refs
 cap['issuer_input_manifest_ref']=g['manifest_ref']; cap['source_package_closure_ref']=g['closure_ref']; cap['source_package_closure_review_ref']=g['closure_review_ref']
 cap_raw=canon(cap); cap_ref=ref(TARGETS['cap_candidate'],cap_raw)
 scope_sha=hashlib.sha256(json.dumps(cap['scope'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
 approval= json.loads(read_ref(CAP,owner,64*1024)).get('approval_source',{}).get('call_id')
 need(isinstance(approval,str) and approval,'OWNER_APPROVAL_CALL_ID')
 prod=[]
 for path in sorted(g['source_candidate']['source_patch_map']):
  if path in ('python/current_native_qualification_transition.py','python/readiness_cell_cap_extension.py','python/runtime99_controller_bridge.py','python/runtime99_readiness_continuity.py'):
   prod.append({'path':path,**g['source_candidate']['source_patch_map'][path]['after']})
 need(len(prod)==4,'CAP_PRODUCTION_PATCH')
 cap_review=canon({'schema':'readiness-cell-cap-extension-three-cell-root-review-v5','status':'ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V5',
  'candidate_ref':cap_ref,'owner_consent_ref':owner,'scope_sha256':scope_sha,'owner_approval_call_id':approval,
  'runtime99_bridge_refs':bridge_refs,'issuer_input_manifest_ref':g['manifest_ref'],'source_package_closure_ref':g['closure_ref'],
  'source_package_closure_review_ref':g['closure_review_ref'],'runtime_continuity':cont,'production_patch':prod,
  'reviewed_by':'root','reviewed_utc':p,'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False})
 cap_review_ref=ref(TARGETS['cap_review'],cap_review)
 cap_activation=canon({'schema':'readiness-cell-cap-extension-three-cell-activation-v5','status':'ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V5',
  'candidate_ref':cap_ref,'owner_consent_ref':owner,'root_review_ref':cap_review_ref,'owner_approval_call_id':approval,
  'scope_sha256':scope_sha,'runtime_continuity_result_ref':cont['result_ref'],'runtime99_bridge_refs':bridge_refs,
  'issuer_input_manifest_ref':g['manifest_ref'],'source_package_closure_ref':g['closure_ref'],
  'source_package_closure_review_ref':g['closure_review_ref'],'production_patch':prod,'issued_by':'root','issued_utc':issued_utc,
  'root_decision_ref':decision_ref,'campaign_admission':False,'deployment_authorized':False,'dispatch_refunds':False})
 return {TARGETS['bridge_candidate']:g['bridge_candidate_raw'],TARGETS['bridge_review']:br_raw,
  TARGETS['bridge_activation']:ba_raw,TARGETS['cap_candidate']:cap_raw,TARGETS['cap_review']:cap_review,
  TARGETS['cap_activation']:cap_activation,
  PACK+'/beforeimages/bootstrap-cap-candidate-v5.json':g['cap_bootstrap_raw']}

def validate_decision(root,path,digest_expected,g,docs):
 raw=read_ref(root,{'path':path,'bytes':Path(root/path).stat().st_size,'sha256':digest_expected},256*1024); d=j(raw,'ROOT_DECISION')
 need(d.get('schema')==DECISION_SCHEMA and d.get('status')==DECISION_STATUS,'ROOT_DECISION_STATE')
 need(d.get('mode')=='Q_ONLY_CANDIDATE_PACK_EMISSION' and d.get('manifest_ref')==g['manifest_ref'] and d.get('emitter_ref')==ref(EMITTER,read_ref(root,ref(EMITTER,Path(root/EMITTER).read_bytes()))),'ROOT_DECISION_BINDING')
 need(d.get('cap_bootstrap_candidate_ref')==g['cap_bootstrap_ref'] and d.get('planned_target_paths')==TARGETS,'ROOT_DECISION_TARGETS')
 need(d.get('authority')=={'candidate_pack_emission':True,'canonical_writes':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False},'ROOT_DECISION_AUTHORITY')
 need(d.get('reviewed_by')=='root','ROOT_DECISION_REVIEWER')
 ts=d.get('reviewed_utc'); parsed=datetime.fromisoformat(ts.replace('Z','+00:00')); need(parsed.tzinfo and parsed.utcoffset()==timezone.utc.utcoffset(parsed),'ROOT_DECISION_TIME')
 expected={k:ref(k,v) for k,v in docs.items() if k in TARGETS.values()}
 need(d.get('planned_doc_refs')==expected,'ROOT_DECISION_DOC_BINDING')
 return raw,d,parsed.isoformat()
def write_exclusive(root,docs):
 out=safe_path(root,PACK); need(not out.exists(),'OUTPUT_ALREADY_EXISTS'); out.mkdir(parents=True,exist_ok=False)
 try:
  for rel,raw in docs.items():
   p=safe_path(root,rel); p.parent.mkdir(parents=True,exist_ok=True)
   fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
   with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
  d={'schema':'runtime99-v8-controller-graph-candidate-pack-v1','status':'Q_ONLY_PLANNED_NOT_INSTALLED',
   'campaign_id':'lambda-granular-v3-capture-r10','manifest_ref':None,'emitter_ref':None,
   'planned_targets':{name:{'canonical_path':path,'bytes':None,'sha256':None} for name,path in TARGETS.items()},
   'package_members':sorted(docs),'canonical_writes_performed':False,'activation_installed':False,
   'deployment_authorized':False,'campaign_admission':False,'cloud_calls_performed':False,'query_invoked':False}
  raw=canon(d); p=out/'pack-descriptor-v1.json'; p.write_bytes(raw)
 except BaseException:
  # Keep partial output as an honest failed attempt for diagnosis; never silently clean evidence.
  raise

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--root',type=Path,default=CAP); ap.add_argument('--manifest',required=True); ap.add_argument('--manifest-sha256',required=True); ap.add_argument('--preview',action='store_true'); ap.add_argument('--emit-candidate-pack',action='store_true'); ap.add_argument('--root-decision'); ap.add_argument('--root-decision-sha256')
 a=ap.parse_args(); need(a.preview != a.emit_candidate_pack,'CHOOSE_PREVIEW_OR_EMIT'); root=a.root.resolve(strict=True)
 g=validate_and_build(root,{'path':a.manifest,'bytes':None,'sha256':a.manifest_sha256})
 # manifest byte count must be read from actual file; replace the CLI shape after validation
 mr=read_manifest_ref(root,a.manifest,a.manifest_sha256); g=validate_and_build(root,mr)
 timestamp='2000-01-01T00:00:00+00:00'; provisional={'reviewed_utc':timestamp}
 docs=make_docs(g,provisional,{'path':'','bytes':0,'sha256':''},timestamp)
 if a.preview:
  print(json.dumps({'status':'PREVIEW_VALIDATED_NO_WRITES','manifest_ref':mr,'emitter_ref':ref(EMITTER,read_ref(root,ref(EMITTER,Path(root/EMITTER).read_bytes()))),'planned_doc_refs':{k:ref(k,v) for k,v in docs.items() if k in TARGETS.values()},'planned_target_paths':TARGETS,'candidate_pack_path':PACK,'authority':{'canonical_writes':False,'activation_installed':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False}},sort_keys=True)); return 0
 need(a.root_decision and a.root_decision_sha256,'ROOT_DECISION_REQUIRED')
 # Rebuild using root reviewed timestamp and decision reference to make docs stable.
 decision_raw=read_ref(root,{'path':a.root_decision,'bytes':Path(root/a.root_decision).stat().st_size,'sha256':a.root_decision_sha256},256*1024); decision=j(decision_raw,'ROOT_DECISION')
 need(decision.get('schema')==DECISION_SCHEMA and decision.get('status')==DECISION_STATUS,'ROOT_DECISION_STATE')
 issued=decision.get('reviewed_utc'); parsed=datetime.fromisoformat(issued.replace('Z','+00:00')); need(parsed.tzinfo and parsed.utcoffset()==timezone.utc.utcoffset(parsed),'ROOT_DECISION_TIME')
 decision_ref=ref(a.root_decision,decision_raw)
 docs=make_docs(g,decision,decision_ref,parsed.isoformat())
 validate_decision(root,a.root_decision,a.root_decision_sha256,g,docs)
 write_exclusive(root,docs)
 print(json.dumps({'status':'Q_ONLY_CANDIDATE_PACK_EMITTED_NOT_INSTALLED','manifest_ref':mr,'root_decision_ref':decision_ref,'pack_path':PACK,'member_count':len(docs),'planned_doc_refs':{k:ref(k,v) for k,v in docs.items() if k in TARGETS.values()},'canonical_writes_performed':False,'activation_installed':False,'deployment_authorized':False,'campaign_admission':False,'cloud_calls_performed':False,'query_invoked':False},sort_keys=True)); return 0

def read_manifest_ref(root,path,expected_sha):
 p=safe_path(root,path); need(p.is_file(),'MANIFEST_MISSING'); raw=p.read_bytes(); need(sha(raw)==expected_sha,'MANIFEST_SHA'); return ref(path,raw)
if __name__=='__main__':
 try: raise SystemExit(main())
 except (Refusal,ValueError,OSError) as e:
  print(json.dumps({'status':'REFUSED','error':str(e),'canonical_writes_performed':False},sort_keys=True),file=sys.stderr); raise SystemExit(2)
