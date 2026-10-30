"""Exact auxiliary controller compatibility successor; offline, fresh outputs only."""
from pathlib import Path
import argparse,copy,hashlib,importlib.util,json,sys,os
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
CATALOG='config/output-fixture-catalog.json'
CATALOG_SHA='a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62'
POLICY='python/archive_auditor_binding.json'
SUBJECTS_SHA='c76893b9d5fa874ac5b47eaa990bd34acabd14d08784a3f20bfdc33e51bfedbb'
OLD_RECEIPT_SHA='b8b42880d1b50914214a9474b8fd927c7375eba04a61683e1802874ba4050a03'
HARD=('worker_zip_sha256','bootstrap_sha256','helper_sha256','telemetry_layer_sha256','launcher_sha256','config_sha256','sql_sha256','data_sha256','plan_sha256','trace_schema_sha256','runtime_identity')
ROLE_PATHS={'W':'evidence/qualification/output-only-deployment-v2/output-role.json','T':'evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json'}
def need(ok,code):
 if not ok:raise ValueError(code)
def jb(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def sha(p):
 need(p.is_file() and not p.is_symlink(),'UNSAFE_FILE:'+str(p));return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):return json.loads(p.read_bytes())
def present(p):return p.exists() or p.is_symlink()
def fresh_output(out):
 need(out.is_absolute() and '..' not in out.parts and out.parent==HERE and not present(out),'FRESH_DIRECT_CHILD_OUTPUT_REQUIRED')
 need(not any(p.is_symlink() for p in [out,*out.parents]),'OUTPUT_SYMLINK_ANCESTOR')
def durable(path,data):
 with path.open('xb')as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
def module(p,name):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def safe(root,rel):
 p=Path(rel);need(not p.is_absolute() and '..' not in p.parts and not any('reserve' in x.lower() for x in p.parts),'PATH_SCOPE');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'SYMLINK')
 return q
def validate_roles(root,inventory):
 need(set(inventory)==set(ROLE_PATHS),'ROLE_SET')
 docs={}
 for name,path in ROLE_PATHS.items():
  ref=inventory[name];need(ref.get('path')==path and sha(safe(root,path))==ref.get('sha256'),'ROLE_PIN:'+name);docs[name]=load(root/path)
 need(docs['W'].get('fixture_catalog_path')==CATALOG and docs['W'].get('fixture_catalog_sha256')==CATALOG_SHA,'W_CANONICAL_CATALOG')
 need(docs['T'].get('output_role_manifest_sha256')==inventory['W']['sha256'],'T_W_ALIAS')
 return docs

def prepare(root,out,role_inventory):
 root=root.resolve();fresh_output(out)
 need(not present(root/'evidence/control/stop-resumed.json'),'ACK_PRESENT')
 # An existing reserve ledger blocks this preparer before any contents are read.
 need(not any(present(root/rel)for rel in ('evidence/sealed-reserve/reserve.jsonl','evidence/raw/reserve.jsonl')),'RESERVE_EXISTS_REVIEW_REQUIRED')
 need(sha(HERE/'source-subjects.json')==SUBJECTS_SHA,'SUBJECT_MANIFEST_CHANGED');subjects=load(HERE/'source-subjects.json')
 for row in subjects['files']:need(sha(root/row['target'])==row['sha256'],'PROMOTED_SUBJECT_MISMATCH:'+row['target'])
 need(sha(root/CATALOG)==CATALOG_SHA,'CATALOG_CHANGED')
 validate_roles(root,role_inventory)
 sys.path.insert(0,str(root/'python'));import archive,controller,campaign
 for m in (archive,controller,campaign):need(Path(m.__file__).resolve()==root/'python'/(m.__name__+'.py'),'MODULE_ORIGIN')
 import worker_roles,auxiliary_roles,t_witness,layer_boundary
 for m in (worker_roles,auxiliary_roles,t_witness,layer_boundary):need(Path(m.__file__).resolve()==root/'python'/(m.__name__+'.py'),'ROLE_MODULE_ORIGIN')
 sidecar_sha=sha(root/POLICY);sidecar=load(root/POLICY);compat=sidecar['compatibility'];oldref=compat['receipt_path'];oldpath=safe(root,oldref);need(sha(oldpath)==compat['receipt_sha256']==OLD_RECEIPT_SHA,'OLD_RECEIPT_PIN');old=load(oldpath)
 generation=old['previous_deployment_generation'];index_path=safe(root,generation['index_path']);need(sha(index_path)==generation['index_sha256'],'ORIGINAL_GENERATION_INDEX_CHANGED');index=load(index_path)
 main_identity={'source_freeze_sha256':old['previous_source_freeze_sha256'],'build_manifest_sha256':old['previous_build_manifest_sha256'],'worker_package_sha256':old['worker_zip_sha256'],'telemetry_layer_sha256':old['telemetry_layer_sha256'],'telemetry_layer_arn':(index.get('telemetry_layer')or{}).get('arn')}
 config=load(root/'config/campaign.json');workloads=load(root/'config/workloads.json')
 wrole=worker_roles.load_output_role(root,config,Path(ROLE_PATHS['W']),main_identity=main_identity)
 trole=auxiliary_roles.load_t_role(root,role_inventory['T'],workloads,main_identity,wrole)
 need(len(wrole['catalog'])==12 and len(trole['cells'])==112,'STRICT_ROLE_COVERAGE')

 # Always bridge from original actual deployed runtime, never relabel it as new execution.
 previous_freeze=root/'evidence/source/history'/('freeze.json.'+old['previous_source_freeze_sha256']+'.json')
 need(sha(previous_freeze)==old['previous_source_freeze_sha256'],'ORIGINAL_FREEZE_PIN')
 previous,_=controller._source_map_from_freeze(root,previous_freeze,previous=True)
 current={str(p.relative_to(root)):sha(p) for p in archive.source_paths(root)};current.pop(POLICY,None)
 original_delta=set(old['controller_only_changed_paths'])
 expected_delta=original_delta|{r['target'] for r in subjects['files']}|{CATALOG,POLICY}
 actual_delta={p for p in set(previous)|set(current) if previous.get(p)!=current.get(p)}|{POLICY}
 need(actual_delta==expected_delta,'EXACT_DELTA_SET_CHANGED')
 wp={p:h for p,h in previous.items() if campaign.requires_worker_rebuild(root,root/p)};wc={p:h for p,h in current.items() if campaign.requires_worker_rebuild(root,root/p)}
 need(wp==wc,'NATIVE_WORKER_INPUT_CHANGED')
 ledger_images={}
 for block in load(root/'config/campaign.json')['blocks']:
  if block=='reserve':continue
  ledger=controller.ledger_path(root,block);ledger_images[str(ledger)]=hashlib.sha256(ledger.read_bytes() if ledger.exists() else b'').hexdigest();rows=controller.read_records(ledger);d=[x['attempt_id'] for x in rows if x.get('record_type')=='DISPATCH'];t=[x['attempt_id'] for x in rows if x.get('record_type')in('OUTCOME','RESOLUTION')];need(len(d)==len(set(d)) and sorted(d)==sorted(t),'WORKER_UNSETTLED:'+block)
 analysis_path=root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER;ledger_images[str(analysis_path)]=sha(analysis_path);rows=controller.read_records(analysis_path)
 d=[x.get('session_id')or x['attempt_id'] for x in rows if x.get('record_type')=='DISPATCH'];t=[x.get('session_id')or x['attempt_id'] for x in rows if x.get('record_type')in('OUTCOME','RESOLUTION')];need(len(d)==len(set(d)) and sorted(d)==sorted(t),'AUDITOR_UNSETTLED')
 # Re-derive exactly the prior accepted40 readiness IDs; preserve original evidence.
 rr=controller.read_records(root/'evidence/raw/readiness.jsonl');dispatches={x['attempt_id']:x for x in rr if x.get('record_type')=='DISPATCH'}
 order=load(root/'evidence/orders/readiness.json');memory={x['cell_id']:x['memory_mb']for x in order};functions={x['memory_mb']:x for x in index['functions']};accepted=[]
 for outcome in rr:
  if outcome.get('record_type')!='OUTCOME' or outcome.get('qualification',{}).get('benchmark_eligible')is not True:continue
  dispatch=dispatches[outcome['attempt_id']];function=functions[memory[dispatch['cell_id']]];deployment={k:function.get(k)for k in ('function_name','version','package_sha256')}
  if dispatch.get('deployment_identity')!=deployment:continue
  flags=outcome['qualification'];need(all(flags.get(k)is True for k in ('query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success','benchmark_eligible')) and flags.get('qualification_errors')==[],'ACCEPTED_READINESS_FLAGS')
  accepted.append(outcome['attempt_id'])
 accepted.sort()
 need(accepted==sorted(old['accepted_readiness_attempt_ids']) and len(accepted)==40,'ACCEPTED_READINESS_CHANGED')
 receipt=copy.deepcopy(old);receipt.update(controller_only_changed_paths=sorted(actual_delta),readiness_attempts_rerun=False,feature_generation_changed=False)
 for key in ('current_generation_sha256','current_source_freeze_sha256','current_build_manifest_sha256'):need(receipt.get(key)is None,'CURRENT_IDENTITY_CYCLE')
 derive=receipt['identity_derivation'];derive.update(current_source_map_sha256=hashlib.sha256(jb(current)).hexdigest(),current_source_map_count=len(current),current_worker_input_map_sha256=hashlib.sha256(jb(wc)).hexdigest(),current_worker_input_count=len(wc))
 compat.update(previous_worker_identity={**{k:receipt[k]for k in HARD},'source_freeze_sha256':receipt['previous_source_freeze_sha256'],'build_manifest_sha256':receipt['previous_build_manifest_sha256']},current_worker_identity={k:receipt[k]for k in HARD},previous_worker_inputs=wp,current_worker_inputs=wc)
 validator=module(root/'python/archive_auditor_session.py','aux_compat_validator');validator.validate_worker_compatibility(receipt,previous=compat['previous_worker_identity'],current=compat['current_worker_identity'],worker_inputs_previous=wp,worker_inputs_current=wc,source_paths_previous=previous,source_paths_current=current,policy_sidecar_path=POLICY)
 for k in HARD:need(receipt[k]==old[k],'SCIENTIFIC_IDENTITY_CHANGED:'+k)
 receipt_bytes=jb(receipt);compat['receipt_path']=str((out/'compatibility-receipt.json').relative_to(root));compat['receipt_sha256']=hashlib.sha256(receipt_bytes).hexdigest()
 # Parent and immutable artifacts remain separate from the acyclic compatibility receipt.
 provenance={'old_receipt':{'path':oldref,'sha256':sha(oldpath)},'roles':role_inventory,'source_subjects_sha256':sha(HERE/'source-subjects.json'),'runtime_qualification_claimed':False,'reserve_read':False,'aws_calls':0,'worker_inputs_equal':True}
 final_current={str(p.relative_to(root)):sha(p) for p in archive.source_paths(root)};final_current.pop(POLICY,None);need(final_current==current and sha(root/POLICY)==sidecar_sha,'SOURCE_CHANGED_DURING_PREPARATION')
 for path,expected in ledger_images.items():
  ledger=Path(path);need(hashlib.sha256(ledger.read_bytes() if ledger.exists() else b'').hexdigest()==expected,'LEDGER_CHANGED_DURING_PREPARATION')
 need(not present(root/'evidence/control/stop-resumed.json'),'ACK_APPEARED_DURING_PREPARATION')
 need(not any(present(root/rel)for rel in ('evidence/sealed-reserve/reserve.jsonl','evidence/raw/reserve.jsonl')),'RESERVE_APPEARED_DURING_PREPARATION')
 out.mkdir();durable(out/'compatibility-receipt.json',receipt_bytes);durable(out/'archive_auditor_binding.json.candidate',jb(sidecar));durable(out/'preparation-manifest.json',jb(provenance))
 descriptor=os.open(out,os.O_RDONLY)
 try:os.fsync(descriptor)
 finally:os.close(descriptor)
 return provenance

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,default=ROOT);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--role-inventory',type=Path,required=True);a=ap.parse_args();print(json.dumps(prepare(a.root,a.output,load(a.role_inventory)),sort_keys=True))
if __name__=='__main__':main()
