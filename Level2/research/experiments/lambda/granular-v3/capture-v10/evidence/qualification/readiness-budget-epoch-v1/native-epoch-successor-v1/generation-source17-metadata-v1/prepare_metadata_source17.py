"""Root-only dry-run metadata derivation. No metadata issuance, query or AWS."""
import argparse,hashlib,json,re,sys
from pathlib import Path
CAP_V1_DIR="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v1"
CAP_V2_DIR="evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2"
CAP_OWNER_SHA256="b180f6232e1c4c637b39df5228061dfcc6c4115668f6fcb5dda18d63e5073bef"
AUDITOR_ACTIVATION_REL="evidence/qualification/current-generation-auditor-bootstrap-v1/activation-review-v1.json"
HISTORY_DIR="evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/generation-source17-metadata-v1/history"
OLD='evidence/reviews/deployment-generation-restarts/readiness.json'
OLDSHA='438bbaceaa09c94171fd5680e476ab54e44c6d8b0bedc6b85aae7786871e2445'
def enc(x):return(json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def need(v,c):
 if not v:raise ValueError(c)
def bound(root,rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts,'RELATIVE_PATH_REQUIRED');q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents))and q.is_file(),'REGULAR_INPUT_REQUIRED');return q.read_bytes()
def ref(rel,raw):return {'path':rel,'bytes':len(raw),'sha256':sha(raw)}
def derive(root, expected_source_sha256, expected_build_sha256, expected_index_sha256, expected_prefix, reviewed_by="ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE", reviewed_utc="ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE"):
 sys.path.insert(0,str(root/'python'));import campaign,controller,readiness_budget_epoch_admission as a,readiness_cell_cap_extension as cap
 from actions import campaign_lock
 from deployment_generation import load_generation_index
 with campaign_lock(root):
  need(re.fullmatch(r"[0-9a-f]{64}",expected_source_sha256 or "") and re.fullmatch(r"[0-9a-f]{64}",expected_build_sha256 or "") and re.fullmatch(r"[0-9a-f]{64}",expected_index_sha256 or "") and isinstance(expected_prefix,str) and expected_prefix.startswith("harsh-lambda-granular-v3-r10-"),"EXPLICIT_CURRENT_GENERATION_PINS_REQUIRED")
  need(sha(bound(root,'evidence/source/freeze.json'))==expected_source_sha256 and sha(bound(root,'evidence/build/manifest.json'))==expected_build_sha256,'EXACT_CURRENT_SOURCE_BUILD_REQUIRED')
  config=campaign.configuration(root);worker=controller.build_artifact_path(root,'worker_package_path','worker.zip');layer=controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip');g,bridge=controller.resolve_operation_generation(root,config,worker,layer,purpose=None);need(bridge is None and g.function_prefix==expected_prefix,'FRESH_EXACT_GENERATION_REQUIRED')
  index=load_generation_index(g,config);idxrel=str((g.directory/'index.json').relative_to(root));idxraw=bound(root,idxrel);idxref=ref(idxrel,idxraw);need(json.loads(idxraw)==index and idxref['sha256']==expected_index_sha256,'EXACT_DEPLOYMENT_INDEX_REQUIRED')
  contract,approval,approvalraw=a.load_epoch_inputs(root);state=a._ledger_parts(root,contract);ledger=bound(root,'evidence/raw/readiness.jsonl');need(set(state.dispatches)==set(state.outcomes),'EVERY_PREVIOUS_DISPATCH_MUST_BE_SETTLED')
  first=[row for row in index['functions']if row.get('memory_mb')==10240];need(len(first)==1,'FIRST_CELL_FUNCTION_REQUIRED');first=first[0];dep={k:first[k]for k in ('function_name','version','package_sha256')};generation=a._generation_dict(g)
  need(not any(row.get('deployment_identity')==dep for row in state.dispatches.values()),'NEW_GENERATION_ALREADY_DISPATCHED_REVIEW_REQUIRED')
  oldraw=bound(root,OLD);need(sha(oldraw)==OLDSHA,'IMMUTABLE_NORMAL_PREDECESSOR_REQUIRED');old=json.loads(oldraw);hashes={};outcomes={};dispatch={}
  for line in ledger.splitlines(keepends=True):
   need(line.endswith(b'\n'),'TORN_LEDGER');row=json.loads(line);kind=row.get('record_type');attempt=row.get('attempt_id')
   if kind=='DISPATCH':dispatch[attempt]=row
   if kind in ('OUTCOME','RESOLUTION'):outcomes[attempt]=row
   if kind in ('DISPATCH','OUTCOME','RESOLUTION'):hashes[kind,attempt]=sha(line)
  reviewed=[{'attempt_id':attempt,'dispatch_line_sha256':hashes['DISPATCH',attempt],'outcome_line_sha256':hashes[row['record_type'],attempt],'record_type':row['record_type'],'prior_deployment_identity':dispatch[attempt]['deployment_identity']}for attempt,row in outcomes.items()]
  restart={'schema_version':1,'status':'ENGINEERING_REVIEWED_RESTART_APPROVED','decision':'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION','block':'readiness','current_generation':generation,'deployment_index_sha256':idxref['sha256'],'baseline_ledger_prefix_bytes':len(ledger),'baseline_ledger_prefix_sha256':sha(ledger),'predecessor_restart_review_ref':ref(OLD,oldraw),'predecessor_ledger_prefix_bytes':old['baseline_ledger_prefix_bytes'],'predecessor_ledger_prefix_sha256':old['baseline_ledger_prefix_sha256'],'reviewed_historical_attempts':reviewed,'reviewed_by':reviewed_by,'reviewed_utc':reviewed_utc,'rationale':'Proposed exact current-generation successor restart; preserve all historical charges and immutable predecessor; no refunds or scientific reuse'}
  restart_raw=enc(restart);restartref=ref(a.NATIVE_EPOCH_RESTART_REVIEW_REL,restart_raw)
  rel,restartsha,ids,deployments=a._reviewed_native_epoch_postbaseline_charges(root,config,g,index,first,state,restart_raw);need(rel==restartref['path']and restartsha==restartref['sha256'],'REAL_RESTART_VALIDATION_FAILED')
  base={'contract_sha256':sha(bound(root,a.CONTRACT_REL)),'approval_sha256':sha(approvalraw),'restart_review_ref':restartref,'scientific_qualification_reuse':False,'campaign_admission':False}
  candidate=dict(base,schema='readiness-budget-native-epoch-transition-candidate-v1',status='NATIVE_READINESS_EPOCH_TRANSITION_CANDIDATE_NOT_ADMISSION',native_transition_gate_ref=ref(a.NATIVE_EPOCH_GATE_REL,bound(root,a.NATIVE_EPOCH_GATE_REL)),successor_index_ref=idxref,successor_generation=generation,successor_deployment_identity=dep)
  nref=ref(a.NATIVE_EPOCH_CANDIDATE_REL,enc(candidate));review=dict(base,schema='readiness-budget-native-epoch-review-v1',status='ROOT_REVIEWED_READINESS_NATIVE_EPOCH',candidate_ref=nref,generation=generation,generation_index_sha256=idxref['sha256'],deployment_identity=dep)
  activation=dict(base,schema='readiness-budget-native-epoch-activation-v1',status='ACTIVE_FOR_READINESS_EPOCH',candidate_ref=nref,root_review_sha256=sha(enc(review)),generation=generation,generation_index_sha256=idxref['sha256'],deployment_identity=dep)
  need(cap.DIR==CAP_V2_DIR and cap.OWNER_REL==CAP_V2_DIR+"/owner-consent.json","SOURCE17_CAP_V2_MODULE_REQUIRED")
  cr,cd=cap._load_candidate(root);ownerraw=bound(root,cap.OWNER_REL);owner=cap._validate_consent(cd,ownerraw);need(sha(ownerraw)==CAP_OWNER_SHA256,"EXACT_EXISTING_OWNER_CONSENT_REQUIRED");current,proposed=cap._maps(root,cd,config,cd['scope']['current_absolute_cell_caps'],cap.EXPECTED_AMENDMENT)
  patches=[dict(path=p,bytes=len(bound(root,p)),sha256=sha(bound(root,p)))for p in sorted(cap.EXPECTED_PATCH_PATHS)]
  capreview={'schema':'readiness-cell-cap-extension-root-review-v1','status':'ROOT_REVIEWED_READINESS_CELL_CAP_EXTENSION','candidate_ref':ref(cap.CANDIDATE_REL,cr),'owner_consent_ref':ref(cap.OWNER_REL,ownerraw),'scope_sha256':cap._scope_hash(cd['scope']),'approval_id':owner['approval_id'],'source_pins':cd['source_pins'],'production_patch':patches}
  capactivation={'schema':'readiness-cell-cap-extension-activation-v1','status':'ACTIVE_FOR_READINESS_CELL_CAP_EXTENSION','candidate_ref':capreview['candidate_ref'],'owner_consent_ref':capreview['owner_consent_ref'],'root_review_ref':ref(cap.REVIEW_REL,enc(capreview)),'scope_sha256':capreview['scope_sha256'],'approval_id':owner['approval_id'],'production_patch':patches,'campaign_admission':False,'deployment_authorized':False,'dispatch_refunds':False}
  docs={a.NATIVE_EPOCH_RESTART_REVIEW_REL:restart,a.NATIVE_EPOCH_CANDIDATE_REL:candidate,a.NATIVE_EPOCH_REVIEW_REL:review,a.NATIVE_EPOCH_ACTIVATION_REL:activation}
  cap_existing=[]
  for relpath,doc in ((cap.REVIEW_REL,capreview),(cap.ACTIVATION_REL,capactivation)):
   path=root/relpath
   if path.is_symlink(): raise ValueError('CAP_V2_METADATA_SYMLINK:'+relpath)
   if path.exists():
    raw=bound(root,relpath);need(raw==enc(doc),'CAP_V2_METADATA_REBIND_MISMATCH:'+relpath);cap_existing.append(ref(relpath,raw))
   else: docs[relpath]=doc
  need(OLD not in docs,'PREDECESSOR_OVERWRITE_FORBIDDEN')
  need(bound(root,OLD)==oldraw and bound(root,'evidence/raw/readiness.jsonl')==ledger,'INPUTS_CHANGED')
  # Record every pre-existing same-path doc before proposing a successor. The
  # caller must persist/verify these bytes in content-addressed history first.
  preservation=[]
  preserve_paths=sorted(set([
   a.NATIVE_EPOCH_CANDIDATE_REL,a.NATIVE_EPOCH_REVIEW_REL,
   a.NATIVE_EPOCH_ACTIVATION_REL,a.NATIVE_EPOCH_RESTART_REVIEW_REL,
   CAP_V1_DIR+"/candidate.json",CAP_V1_DIR+"/owner-consent.json",
   CAP_V1_DIR+"/root-review.json",CAP_V1_DIR+"/activation.json",
   CAP_V2_DIR+"/candidate.json",CAP_V2_DIR+"/owner-consent.json",
   CAP_V2_DIR+"/root-review.json",CAP_V2_DIR+"/activation.json",
   AUDITOR_ACTIVATION_REL]))
  for relpath in preserve_paths:
   path=root/relpath
   if path.is_symlink(): raise ValueError("HISTORY_INPUT_SYMLINK:"+relpath)
   if path.exists():
    raw=bound(root,relpath); target=HISTORY_DIR+"/"+sha(raw)+".json"
    target_path=root/target
    if target_path.is_symlink(): raise ValueError("HISTORY_TARGET_SYMLINK:"+target)
    target_matches=target_path.is_file() and bound(root,target)==raw
    if target_path.exists() and not target_matches: raise ValueError("HISTORY_TARGET_CONTENT_MISMATCH:"+target)
    preservation.append({"original_ref":ref(relpath,raw),"required_history_path":target,"history_copy_already_verified":target_matches})
  auditor_old=next((x["original_ref"] for x in preservation if x["original_ref"]["path"]==AUDITOR_ACTIVATION_REL),None)
  return {'status':'ROOT_METADATA_DRY_RUN_ONLY_NOT_ISSUED_OR_ACTIVATED','active_generation_pins':{'source_freeze_sha256':expected_source_sha256,'build_manifest_sha256':expected_build_sha256,'deployment_index_sha256':expected_index_sha256,'function_prefix':expected_prefix},'proposed_documents':docs,'proposed_refs':[ref(p,enc(d))for p,d in docs.items()],'preserve_before_supersede':preservation,'cap_extension_existing_generation_independent_docs':cap_existing,'prior_auditor_activation_ref':auditor_old,'auditor_retirement_request':{'schema':'current-generation-auditor-activation-retirement-request-v1','status':'ROOT_REVIEW_REQUIRED_NOT_ISSUED','old_activation_ref':auditor_old,'target_generation':generation,'target_deployment_index_sha256':idxref['sha256'],'preserve_old_activation_before_selector_change':True,'old_remote_session_reuse':False,'after_retirement_selector_mode':'LOCAL_FULL_GET_BOOTSTRAP','bootstrap_scope':'one eligible traced readiness seed only','post_seed_request':'current_generation_archive_auditor.build_activation_request','new_remote_activation_requires_root_review_of_actual_generation_index_and_current_ledger_prefix':True},'readiness_ledger_rows':len(ledger.splitlines()),'charged_dispatches':len(state.dispatches),'settled_dispatches':len(state.outcomes),'validated_postbaseline_historical_ids':list(ids),'old_normal_review_sha256':OLDSHA,'cap_before':current[cap.TARGET],'proposed_cap_after':proposed[cap.TARGET],'all_other_caps_unchanged':all(current[k]==proposed[k]for k in current if k!=cap.TARGET),'shared_ceiling':231,'global_ceiling':15584,'root_must_rederive_hashes_after_editing_review_fields':True,'full_native_graph_validation_required_after_root_issuance':True,'canonical_documents_written':False,'query_authorized':False,'aws_called':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True,type=Path);p.add_argument('--source-freeze-sha256',required=True);p.add_argument('--build-manifest-sha256',required=True);p.add_argument('--deployment-index-sha256',required=True);p.add_argument('--function-prefix',required=True);p.add_argument('--reviewed-by',default='ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE');p.add_argument('--reviewed-utc',default='ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE');args=p.parse_args();print(json.dumps(derive(args.root.resolve(),args.source_freeze_sha256,args.build_manifest_sha256,args.deployment_index_sha256,args.function_prefix,args.reviewed_by,args.reviewed_utc),indent=2,sort_keys=True))
