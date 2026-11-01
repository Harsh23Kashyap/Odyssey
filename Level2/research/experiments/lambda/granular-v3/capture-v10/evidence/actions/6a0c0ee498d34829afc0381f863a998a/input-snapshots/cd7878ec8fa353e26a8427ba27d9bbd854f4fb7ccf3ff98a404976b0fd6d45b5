"""Root-only heavy proof candidate; no automatic execution on import."""
import argparse,hashlib,importlib.util,json,os,sys,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent;OUTPUT=None;MIN=51539607552
CATALOG='evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json';CATALOG_SHA='a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62'
def need(ok,code):
 if not ok:raise ValueError(code)
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 return h.hexdigest()
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def ref(path):return {'path':str(path.relative_to(ROOT)),'bytes':path.stat().st_size,'sha256':digest(path)}
def free():
 s=os.statvfs(OUTPUT);return s.f_bavail*s.f_frsize
from guard import install_guard,locked_entry

def load(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);need(Path(m.__file__).resolve()==path.resolve(),'MODULE_ORIGIN_CHANGED');return m
def candidate_bytes(plan):
 result={}
 for row in plan['candidate_source_rows']:
  source=ROOT/row['candidate_ref']['path'];need(ref(source)==row['candidate_ref'],'CANDIDATE_BYTES_CHANGED');result[row['expected_active_path']]=row['candidate_ref']['sha256']
 for row in plan['changed_source_rows']:
  if row['before_ref'] is None:need(not (ROOT/row['target']).exists(),'NEW_MODULE_ALREADY_EXISTS')
  else:need(ref(ROOT/row['before_ref']['path'])==row['before_ref'],'ACTUAL_BEFORE_IMAGE_CHANGED')
 return result

def verify_review(plan):
 from projection import need
 r=plan['genuine_source_review_ref'];p=plan['genuine_pointer_ref']
 need(ref(ROOT/r['path'])==r and ref(ROOT/p['path'])==p,'ACTUAL_REVIEW_POINTER_BYTES_CHANGED')
 review=json.loads((ROOT/r['path']).read_bytes());pointer=json.loads((ROOT/p['path']).read_bytes());contract_ref=next(x['candidate_ref'] for x in plan['candidate_source_rows'] if x['expected_active_path']=='python/calibration_epoch_auditor_contract.json')
 need(pointer=={'review_ref':r},'EXACT_CANONICAL_POINTER_REQUIRED');need(review['status']=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION' and review['source_contract_ref']==dict(contract_ref,path='python/calibration_epoch_auditor_contract.json'),'GENUINE_64_REVIEW_JOIN')
 historical=plan['historical_review_ref'];need(ref(ROOT/historical['path'])==historical,'EXACT_PREDECESSOR_REVIEW_CHANGED')
 return r,p

def main():
 from subjects import load_bound,resolve_candidate_subject
 need(free()>=MIN,'APPROVED_FREE_SPACE_REQUIRED');plan=load_bound(ROOT);need(len(plan['candidate_source_rows'])==78 and len(plan['changed_source_rows'])==6,'EXACT_MINIMAL_COMPOSITION_REQUIRED');review_ref,pointer_ref=verify_review(plan);resolved=resolve_candidate_subject(ROOT,plan)
 candidate_before=candidate_bytes(plan);contract=json.loads(resolved['python/calibration_epoch_auditor_contract.json'].read_bytes());need(contract['managed_source_hashes'][CATALOG]==CATALOG_SHA,'DECLARED_CATALOG_PIN_REQUIRED');need(digest(ROOT/CATALOG)==CATALOG_SHA,'ACTUAL_ARCHIVED_CATALOG_CHANGED')
 sys.path.insert(0,str(ROOT/'python'));import archive,controller,campaign,calibration_epoch_runtime as runtime
 active_classifier=campaign.requires_worker_rebuild;source_before=archive.verify_sources(ROOT);need(ref(ROOT/'evidence/source/freeze.json')==plan['baseline_source_freeze_ref'] and ref(ROOT/'evidence/build/manifest.json')==plan['baseline_build_ref'],'ACTUAL_CURRENT_FOUNDATION_REQUIRED');print('CURRENT_SOURCE_VERIFIED',flush=True)
 context=runtime.load_context(ROOT);need(context is not None,'ACTUAL_REVIEWED_RUNTIME_REQUIRED');old_document=json.loads(context.read(context.manifest['source_freeze_ref']));old_build=json.loads(context.read(context.manifest['build_manifest_ref']));build_ref=ref(ROOT/'evidence/build/manifest.json');build=json.loads((ROOT/'evidence/build/manifest.json').read_bytes())
 for k in ('bootstrap_sha256','extension_sha256','launcher_sha256','package_sha256','telemetry_layer_sha256'):need(build[k]==old_build[k],'ACTUAL_NATIVE_IDENTITY_CHANGED:'+k)
 artifact_refs={}
 for key,legacy,hashkey in (('worker_package_path','worker.zip','package_sha256'),('telemetry_layer_path','telemetry-layer.zip','telemetry_layer_sha256')):
  path=controller.build_artifact_path(ROOT,key,legacy);need(digest(path)==build[hashkey],'ACTUAL_PACKAGE_BYTES_CHANGED');artifact_refs[key]=ref(path)
 with zipfile.ZipFile(ROOT/build['worker_package_path']) as package:
  need(hashlib.sha256(package.read('bootstrap')).hexdigest()==build['bootstrap_sha256'],'BOOTSTRAP_MEMBER_BYTES_CHANGED')
 with zipfile.ZipFile(ROOT/build['telemetry_layer_path']) as layer:
  for name,key in (('extensions/granular-telemetry','launcher_sha256'),('granular-telemetry/telemetry-extension','extension_sha256'),('granular-telemetry/musl-COPYRIGHT.txt','launcher_license_sha256')):need(hashlib.sha256(layer.read(name)).hexdigest()==build[key],'LAYER_MEMBER_BYTES_CHANGED:'+key)
 active_helper=sys.modules.get('output_fixture_contract')
 if active_helper is not None:
  need(Path(active_helper.__file__).resolve()==ROOT/'python/output_fixture_contract.py' and ref(ROOT/'python/output_fixture_contract.py')==next(r['before_ref']for r in __import__('subjects').resolve_composition(ROOT,plan)['source_files']if r['active_path']=='python/output_fixture_contract.py'),'ACTIVE_CATALOG_MODULE_ORIGIN_OR_BYTES_CHANGED')
 helper=load('projected_output_fixture_contract',resolved['python/output_fixture_contract.py'])
 try:
  sys.modules['output_fixture_contract']=helper
  proposed_campaign=load('projected_aux_campaign',resolved['python/campaign.py'])
 finally:
  if active_helper is not None:sys.modules['output_fixture_contract']=active_helper
  else:sys.modules.pop('output_fixture_contract',None)
 need(helper.archived_catalog_path(ROOT,CATALOG,CATALOG_SHA)==ROOT/CATALOG,'EXACT_CATALOG_CLASSIFIER_JOIN');proposed_admission=load('proposed_granular_admission',resolved['python/calibration_epoch_admission.py']);active_admission=sys.modules.get('calibration_epoch_admission');presend=load('presend_resolution',resolved['python/presend_resolution.py']);need(presend.dependency_paths(ROOT)==frozenset(r['path']for r in plan['controller_only_dependency_refs']),'EXACT_ELEVEN_PRESEND_DEPENDENCIES_REQUIRED')
 results=[]
 for pass_number in (1,2):
  current_map,_=controller._source_map_from_freeze(ROOT,ROOT/'evidence/source/freeze.json',previous=False);old_map=runtime.archived_source_map(ROOT,old_document)
  from projection import apply_overrides,native_map
  presend.source_paths(ROOT) # Fresh exact finite proof-source bytes, no original SDK imports.
  projected=apply_overrides(current_map,plan['candidate_source_rows'],pointer_ref,review_ref,policy_path=controller.ARCHIVE_AUDITOR_POLICY_PATH)
  baseline_inputs=native_map(ROOT,current_map,active_classifier)
  runtime_inputs=native_map(ROOT,old_map,active_classifier)
  # Only scoped module selection changes; no digest/file reader is patched.
  try:
   sys.modules['calibration_epoch_admission']=proposed_admission
   sys.modules['output_fixture_contract']=helper
   need(plan['historical_review_ref']['path'] in proposed_admission.prior_contract_dependency_paths(ROOT),'CANDIDATE_PREDECESSOR_HISTORY_NOT_DECLARED')
   projected_inputs=native_map(ROOT,projected,proposed_campaign.requires_worker_rebuild,future_review=review_ref)
  finally:
   if active_admission is not None:sys.modules['calibration_epoch_admission']=active_admission
   else:sys.modules.pop('calibration_epoch_admission',None)
   if active_helper is not None:sys.modules['output_fixture_contract']=active_helper
   else:sys.modules.pop('output_fixture_contract',None)
  runtime.require_equal_native_maps(runtime_inputs,baseline_inputs);runtime.require_equal_native_maps(baseline_inputs,projected_inputs);need(len(projected_inputs)==24413,'EXACT_24413_NATIVE_INPUTS_REQUIRED')
  need(all(name in projected_inputs for name in current_map if Path(name).parts[0] in ('src','vendor','.cargo','config','crates')),'CANONICAL_NATIVE_NAMESPACE_EXCLUDED');need(CATALOG not in projected_inputs,'CATALOG_EXCEPTION_NOT_APPLIED')
  value={'pass':pass_number,'current_source_map_files':len(current_map),'runtime_source_map_files':len(old_map),'projected_source_map_files':len(projected),'native_input_files':len(projected_inputs),'current_map_sha256':hashlib.sha256(canonical(current_map)).hexdigest(),'runtime_map_sha256':hashlib.sha256(canonical(old_map)).hexdigest(),'projected_map_sha256':hashlib.sha256(canonical(projected)).hexdigest(),'native_map_sha256':hashlib.sha256(canonical(projected_inputs)).hexdigest()};results.append(value);print(json.dumps(value),flush=True)
  if pass_number==1:
   with (OUTPUT/'native-input-map.json').open('x') as f:json.dump(projected_inputs,f,sort_keys=True,indent=2);f.write('\n')
 need({k:v for k,v in results[0].items() if k!='pass'}=={k:v for k,v in results[1].items() if k!='pass'},'BEFORE_AFTER_MAPS_CHANGED');need(candidate_bytes(plan)==candidate_before,'CANDIDATE_CHANGED_AFTER_PROJECTION');need(verify_review(plan)==(review_ref,pointer_ref),'REVIEW_CHANGED_AFTER_PROJECTION');need(ref(ROOT/'evidence/build/manifest.json')==build_ref,'BUILD_CHANGED_DURING_PROJECTION')
 for key,r in artifact_refs.items():need(ref(ROOT/r['path'])==r,'ARTIFACT_CHANGED_AFTER_PROJECTION')
 need(archive.verify_sources(ROOT)==source_before,'ACTUAL_CURRENT_SOURCE_CHANGED_AFTER_PROJECTION');need(free()>=MIN,'FREE_SPACE_BELOW_APPROVED_MINIMUM')
 result={'status':'PROJECTED_FINAL64_FOUNDATION_NATIVE_EQUALITY_NOT_INSTALLED_POSTFREEZE_PROOF','source_freeze_sha256':source_before,'current_build_manifest_ref':build_ref,'composition_inventory_sha256':plan['bundle_inventory_ref']['sha256'],'composition_inventory_ref':plan['bundle_inventory_ref'],'bound_plan_sha256':plan['bound_plan_sha256'],'proof_scope':'PROJECTED_NOT_INSTALLED_POSTFREEZE','runtime_identity':context.identity,'passes':results,'exact_overrides':[x['target'] for x in plan['changed_source_rows']]+['python/calibration_epoch_auditor_review.json'],'finite_controller_only_source_dependencies':plan['controller_only_dependency_refs'],'artifact_refs':artifact_refs,'all_zip_native_member_bytes_verified':True,'actual_genuine_64_review_pointer':pointer_ref,'actual_review_ref':review_ref,'real_installed_source_build_qualification_or_gate_admission_claimed':False,'native_build_cloud_sdk_calls':0,'active_source_modified':False,'new_digest_or_validator_cache_used':False,'classification':'Active predicate for current68bf/4e; exact candidate predicate plus verified future-review-only projected exception; old2aad via actual candidate prior-contract set; no digest cache added','free_after':free()}
 with (OUTPUT/'result.json').open('x') as f:json.dump(result,f,sort_keys=True,indent=2);f.write('\n')
 need(sum(p.stat().st_size for p in OUTPUT.iterdir() if p.is_file())<=32*1024*1024,'OUTPUT_CAP_EXCEEDED');print(result['status'],flush=True)
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--bound-plan',required=True);parser.add_argument('--bound-plan-sha256',required=True);args=parser.parse_args()
 from subjects import configure_bound,load_bound
 configure_bound(args.bound_plan,args.bound_plan_sha256);plan=load_bound(ROOT)
 OUTPUT=ROOT/plan['output_directory'];need(OUTPUT.is_dir() and not any(OUTPUT.iterdir()),'EXCLUSIVE_EMPTY_PROOF_OUTPUT_REQUIRED')
 install_guard(ROOT,OUTPUT)
 sys.path.insert(0,str(ROOT/'python'));locked_entry(ROOT,main)
