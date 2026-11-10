"""Prepare an actual bounded root source-plan review outside active authority paths."""
import pathlib,json,hashlib,datetime,importlib.util,sys
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[1];sys.path.insert(0,str(CAP/'python'))
def ref(p):
 b=p.read_bytes();return {'path':str(p.relative_to(CAP)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def read(rel,sha=None):
 p=CAP/rel
 if sha is not None:assert ref(p)['sha256']==sha
 return json.loads(p.read_text()),ref(p)
prebase='Q/auxiliary-v12-real-prefreeze-preflight-20261110-v1/'
pre,pre_ref=read(prebase+'strict-preflight-result-v12.json','3abb09cd1d409ac538729373d21a6dea87d1fdb8f5d5a8ba45037f449abe7f3d')
stage,stage_ref=read(prebase+'stage-manifest-v12.json','bb6532db430cf377ad96161364b694b431fbd2d2814d4c99d19355d154ef6c2b')
independent,independent_ref=read(prebase+'independent-review-result.json','bc1eae9b3cd2f11b7a6f4c7392b11f9b57dfdb2b894779cddc1a46dee6b00e7a')
assert independent['verdict']=='BOUNDED_PREFLIGHT_PACKAGE_REVIEW_PASS_NOT_ADMISSION'
combined,combined_ref=read('Q/auxiliary-source-transition-v12-combined-20261110-v2/result.json','7fbac4dd7ee451bfd1b326d97417e7bd4311e48869beb9a61c04215169fdf5f5')
assert pre['source_patch_map']==json.loads((CAP/'Q/auxiliary-source-transition-v12-combined-20261110-v2/cumulative-source-map.json').read_text())['source_patch_map']
for row in stage['files']:
 p=CAP/pathlib.Path(stage_ref['path']).parent/'staged'/row['path'];actual=ref(p)
 assert actual['bytes']==row['staged_bytes'] and actual['sha256']==row['staged_sha256'] and p.stat().st_mode&0o777==row['staged_mode']
for row in combined['source_patch']:
 assert ref(CAP/row['path'])==row['before']
tests,tests_ref=read('Q/auxiliary-source-transition-v12-combined-20261110-v2/combined-tests-result.json')
assert tests['status']=='PASS' and tests['exit_code']==0
native,native_ref=read('Q/qualified-runtime99-real-artifact-preflight-20261110-v1/result.json');assert native['status']=='ACTUAL_NATIVE_ARCHIVES_AND_BINARIES_VERIFIED'
compiler,compiler_ref=read('Q/qualified-runtime99-real-artifact-preflight-20261110-v1/compiler-closure-result.json');assert compiler['status']=='CURRENT_COMPILER_CLOSURE_VERIFIED_PROPOSED_PATHS_CONTROLLER_ONLY'
assert compiler['compiler_input_count']==24417 and not any(compiler['proposed_requires_worker_rebuild'].values())
adoption_path=CAP/'python/hosted_native_adoption/hosted_native_adoption_candidate.py';spec=importlib.util.spec_from_file_location('review_current_epoch_selector',adoption_path);adoption=importlib.util.module_from_spec(spec);spec.loader.exec_module(adoption)
active=adoption._active_prefreeze_review_rel(CAP)
publication='Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/prefreeze-source-root-review-v1.json'
assert active!=publication and not (CAP/publication).exists()
review={'schema':'runtime99-controller-prefreeze-source-plan-root-review-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'parent_runtime':pre['runtime_parent'],'staged_manifest_ref':stage_ref,'preflight_result_ref':pre_ref,'allowed_source_paths':pre['source_patch_paths'],'source_patch_map':pre['source_patch_map'],'native_parent_proof_refs':pre['prior_native_proof_refs'],'independent_source_preflight_review_ref':independent_ref,'combined_candidate_ref':combined_ref,'focused_two_module_validation_ref':tests_ref,'actual_native_artifact_precheck_ref':native_ref,'current_v11_compiler_closure_precheck_ref':compiler_ref,'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'scientific_qualification_reuse':False,'scope':'Approval of exact staged controller-only source plan and immutable native-parent evidence, not installed successor verification or campaign qualification','publication_preconditions':['Current overhead action must be terminal and no non-reserve dispatch unresolved.','All bound source/preflight/review/native artifact identities must still match.','Install only the seven reviewed source/test changes; preserve prior source, builds and v11 authority bytes.','Publish this exact review only to the derived v12 prefreeze path, then replay installed bridge and ordinary full verification; no copied test fixture is authority.','Freeze/build and final source/bridge/cap verifiers remain mandatory before normal admission.'],'known_limitations':['The 94 tests are two full modified modules, not the complete installed suite.','Compiler-input closure precheck used installed v11 source; installed v12 closure must be reverified.','Historical selector test modules target preserved staged epochs; their pass counts are not new-selector coverage.','No source freeze, successor build, final transition approval, deployment, gate refresh or dispatch is authorized by this review.']}
with (Q/'prefreeze-source-root-review-v1.json').open('x') as f:json.dump(review,f,indent=2)
with (Q/'result.json').open('x') as f:json.dump({'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'ROOT_SOURCE_PLAN_REVIEW_PREPARED_NOT_PUBLISHED','review_ref':ref(Q/'prefreeze-source-root-review-v1.json'),'active_prefreeze_selector_unchanged':active,'future_publication_path':publication,'publication_performed':False,'installed_source_changed':False,'canonical_metadata_changed':False,'cloud_calls':0,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()},f,indent=2)
print('ROOT_SOURCE_PLAN_REVIEW_PREPARED_NOT_PUBLISHED')
