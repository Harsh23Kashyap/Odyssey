"""Propose an exact installed-context plan AFTER actual new freeze/build gates."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
PRIOR='c8069a53147310424afa50ccd5422716cbd0374d0ee4628b813a0a7f3a176398'
CONTRACT='cfe8290a23e97f2f9354affa48e0a4ec5b88e9f73283e8886771cece7b6f634c'
INSTALLATIONS=()
MODULES=('campaign','controller','archive_auditor_session','archive','deployment_generation','platform_logs','calibration_epoch_admission','calibration_epoch_platform','calibration_epoch_runtime','calibration_epoch_reference_map')
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(v):return (json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def regular(name):
 p=Path(name);need(not p.is_absolute() and '..' not in p.parts and not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in p.parts),'RENEWAL_PLAN_PATH')
 current=ROOT
 for part in p.parts:current/=part;need(not current.is_symlink(),'RENEWAL_PLAN_SYMLINK')
 need(current.is_file(),'RENEWAL_PLAN_FILE_MISSING');return current
def reference(path):
 raw=path.read_bytes();return {'path':str(path.relative_to(ROOT)),'bytes':len(raw),'sha256':sha(raw)}
def create(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as f:f.write(raw)
def output_directory(name):
 p=Path(name);need(not p.is_absolute() and '..' not in p.parts and p.is_relative_to('evidence/qualification/calibration-canonical-contexts'),'RENEWAL_PLAN_OUTPUT_SCOPE')
 current=ROOT
 for part in p.parts:current/=part;need(not current.is_symlink(),'RENEWAL_PLAN_OUTPUT_SYMLINK')
 need(not current.exists(),'RENEWAL_PLAN_OUTPUT_EXISTS');return current

def propose(output, installation_ids):
 need(isinstance(installation_ids,list) and bool(installation_ids) and len(installation_ids)==len(set(installation_ids)),'RENEWAL_INSTALLATION_IDS_REQUIRED')
 need(all(len(x)==32 and all(c in '0123456789abcdef' for c in x) for x in installation_ids),'RENEWAL_INSTALLATION_ID_FORMAT')
 # All expensive native validation is deferred until actual source/build exist.
 sys.path.insert(0,str(ROOT/'python'))
 import archive,campaign,controller
 for gate in ('verify-local','freeze-source','build'):campaign.require_gate(ROOT,gate)
 source=archive.verify_sources(ROOT);build=json.loads((ROOT/'evidence/build/manifest.json').read_bytes())
 need(build.get('source_freeze_sha256')==source and source!='4e8948db357c6e29fa2fbd9aa475eb16279c967c7cf1ee48d98bcabcc3b2df74','RENEWAL_ACTUAL_NEW_FREEZE_BUILD_REQUIRED')
 canonical=regular('evidence/qualification/telemetry-allocation-x86.json');need(sha(canonical.read_bytes())==PRIOR and len(json.loads(canonical.read_bytes())['evidence'])==1613,'RENEWAL_PRIOR_CANONICAL_CHANGED')
 contract_path=regular('python/calibration_epoch_auditor_contract.json');need(sha(contract_path.read_bytes())==CONTRACT,'RENEWAL_INSTALLED_CONTRACT_CHANGED')
 contract=json.loads(contract_path.read_bytes());
 for name,expected in contract['managed_source_hashes'].items():need(sha(regular(name).read_bytes())==expected,'RENEWAL_MANAGED_SOURCE_CHANGED:'+name)
 need(len(contract['managed_source_hashes'])==64,'RENEWAL_EXPECTED_64_SUBJECTS')
 pointer=regular('python/calibration_epoch_auditor_review.json');review_ref=json.loads(pointer.read_bytes())['review_ref'];review=json.loads(regular(review_ref['path']).read_bytes())
 need(reference(regular(review_ref['path']))==review_ref and review.get('source_contract_ref')==reference(contract_path) and review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION','RENEWAL_ACTUAL_CONTRACT_REVIEW_REQUIRED')
 cfg=campaign.configuration(ROOT);worker=controller.build_artifact_path(ROOT,'worker_package_path','worker.zip');layer=controller.build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
 _,bridge=controller.resolve_controller_generation(ROOT,cfg,worker,layer)
 need(isinstance(bridge,dict) and bridge.get('status')=='IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE','RENEWAL_NATIVE_BRIDGE_REQUIRED')
 compatibility=bridge['compatibility_validation'];delta=compatibility['effective_controller_only_changed_paths'];need(delta==sorted(set(delta)),'RENEWAL_EFFECTIVE_DELTA_INVALID')
 metadata=compatibility['calibration_epoch_source_contract'];need(metadata['cloud_admission'] is False,'RENEWAL_SOURCE_SCOPE_CHANGED')
 for key in ('contract_ref','review_pointer_ref','review_ref'):need(reference(regular(metadata[key]['path']))==metadata[key],'RENEWAL_CONTRACT_CONTEXT_CHANGED')
 installation_actions=[]
 spec=importlib.util.spec_from_file_location('renewal_installation_contract',HERE/'renewal_contract.py');installation_contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(installation_contract)
 for identifier in installation_ids:
  path=regular('evidence/actions/'+identifier+'/terminal.json');value=json.loads(path.read_bytes());need(value.get('schema_version')==3 and value.get('status')=='SUCCEEDED' and value.get('exit_code')==0,'RENEWAL_INSTALL_ACTION_NOT_SUCCESSFUL');installation_contract.verify_installation(ROOT,reference(path));installation_actions.append(reference(path))
 names=set(contract['managed_source_hashes'])|{'python/archive_auditor_binding.json','python/calibration_epoch_binding.json','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json'}
 snapshots={};rows=[]
 for name in sorted(names):
  path=regular(name);raw=path.read_bytes();h=sha(raw);snapshots[h]=raw;rows.append({'active_path':name,'candidate_path':str((output/'subjects'/h).relative_to(ROOT)),'candidate_bytes':len(raw),'candidate_sha256':h})
 raw_delta=(json.dumps(delta,sort_keys=True,separators=(',',':'))+'\n').encode()
 value={'schema_version':1,'status':'PREPARED_EPOCH_CANONICAL_RENEWAL_PLAN_NOT_REVIEWED','source_files':rows,'exact_subject_paths':sorted(names),'installation_actions':installation_actions,'active_module_sha256':{name:sha(regular('python/'+name+'.py').read_bytes()) for name in MODULES},'tool_refs':{name:reference(HERE/name) for name in ('prepare_epoch_renewal.py','issue_epoch_qualification.py','renewal_contract.py')},'expected_effective_delta_count':len(delta),'expected_effective_delta_sha256':sha(raw_delta),'source_contract_references':{key:metadata[key] for key in ('contract_ref','review_pointer_ref','review_ref')},'actual_source_freeze_ref':reference(ROOT/'evidence/source/freeze.json'),'actual_build_manifest_ref':reference(ROOT/'evidence/build/manifest.json'),'prior_canonical_ref':reference(canonical),'future_source_freeze_or_build_hash_embedded':False,'cloud_admission':False,'readiness_rerun':False,'installation_chain_summary':'Actual successful exact seven-source projection installation actions; all current64 managed hashes checked against exact combined64 contract.'}
 for h,raw in snapshots.items():create(output/'subjects'/h,raw)
 create(output/'plan.proposed.json',encoded(value));create(output/'compatibility.actual.json',encoded(compatibility))
 return {'status':value['status'],'plan_ref':reference(output/'plan.proposed.json'),'source_subjects':len(rows),'effective_delta_count':len(delta),'actual_source_freeze_sha256':source,'canonical_modified':False,'gates_changed':False,'cloud_calls':0,'requires_actual_root_reviewed_plan_before_preparer':True}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output-directory',required=True);p.add_argument('--installation-action',action='append',required=True);a=p.parse_args();print(json.dumps(propose(output_directory(a.output_directory),a.installation_action),sort_keys=True,indent=2))
