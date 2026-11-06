"""Strict post-root-issuance offline graph validation. Never invokes AWS."""
import argparse,hashlib,json,re,sys
from pathlib import Path
CAP_V2_DIR='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-q3-sf2-n1-v2'
def check(root,expected_source_sha256,expected_build_sha256,expected_index_sha256,expected_prefix):
 sys.path.insert(0,str(root/'python'));import campaign,controller,readiness_budget_epoch_admission as a,readiness_budget_epoch_policy as p,readiness_cell_cap_extension as cap
 from actions import campaign_lock
 from deployment_generation import load_generation_index
 def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
 with campaign_lock(root):
  if not all(re.fullmatch(r'[0-9a-f]{64}',v or '') for v in (expected_source_sha256,expected_build_sha256,expected_index_sha256)) or not expected_prefix.startswith('harsh-lambda-granular-v3-r10-'):raise ValueError('EXPLICIT_CURRENT_GENERATION_PINS_REQUIRED')
  if sha(root/'evidence/source/freeze.json')!=expected_source_sha256 or sha(root/'evidence/build/manifest.json')!=expected_build_sha256:raise ValueError('EXACT_CURRENT_GENERATION_REQUIRED')
  predecessor=root/'evidence/reviews/deployment-generation-restarts/readiness.json';old=sha(predecessor)
  if old!='438bbaceaa09c94171fd5680e476ab54e44c6d8b0bedc6b85aae7786871e2445':raise ValueError('IMMUTABLE_PREDECESSOR_REQUIRED')
  config=campaign.configuration(root);worker=controller.build_artifact_path(root,'worker_package_path','worker.zip');layer=controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip');g,bridge=controller.resolve_operation_generation(root,config,worker,layer,purpose=None)
  if bridge is not None or g.function_prefix!=expected_prefix:raise ValueError('GENERATION_BRIDGE_OR_PREFIX_FORBIDDEN')
  index=load_generation_index(g,config);index_raw=(g.directory/'index.json').read_bytes()
  if sha(root/(g.directory/'index.json').relative_to(root))!=expected_index_sha256:raise ValueError('EXACT_DEPLOYMENT_INDEX_REQUIRED')
  if cap.DIR!=CAP_V2_DIR or cap.OWNER_REL!=CAP_V2_DIR+'/owner-consent.json':raise ValueError('SOURCE17_CAP_V2_MODULE_REQUIRED')
  first=next(row for row in index['functions']if row['memory_mb']==10240)
  ctx=a.prepare_readiness_context(root,config,g,index,first);a._check_locked_context(root,ctx,g,index,first)
  cohort=controller.deployment_generation_cohort(root,config,'readiness',json.loads((root/'evidence/orders/readiness.json').read_bytes()),controller.read_records(controller.ledger_path(root,'readiness')),require_restart_review=True,generation_override=g,readiness_context=ctx)
  if cohort['restart_review_sha256']!=ctx.restart_review_sha256:raise ValueError('COHORT_NATIVE_RESTART_MISMATCH')
  contract,_,_=a.load_epoch_inputs(root);caps=p.recompute_epoch_absolute_caps(contract['scope'],root,config)
  if caps.get('Q3-sf2-m10240-n1')!=9 or len(caps)!=40:raise ValueError('APPROVED_CAP_NOT_ACTIVE')

  original={cell:count+2 for cell,count in contract['scope']['baseline_current_campaign_dispatches'].items()}
  if any(caps[cell]!=cap for cell,cap in original.items()if cell!='Q3-sf2-m10240-n1'):raise ValueError('OTHER_CAP_CHANGED')
  if sha(predecessor)!=old:raise ValueError('PREDECESSOR_CHANGED')
  return {'status':'STRICT_NATIVE_RESTART_COHORT_CAP_GRAPH_VERIFIED_OFFLINE_NOT_ADMISSION','generation':a._generation_dict(g),'restart_review_sha256':ctx.restart_review_sha256,'current_attempts':len(cohort['current_attempt_ids']),'historical_attempts':len(cohort['historical_attempt_ids']),'cap':9,'shared_ceiling':231,'global_ceiling':15584,'aws_called':False,'lambda_invoked':False,'canonical_files_written':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True,type=Path);p.add_argument('--source-freeze-sha256',required=True);p.add_argument('--build-manifest-sha256',required=True);p.add_argument('--deployment-index-sha256',required=True);p.add_argument('--function-prefix',required=True);args=p.parse_args();print(json.dumps(check(args.root.resolve(),args.source_freeze_sha256,args.build_manifest_sha256,args.deployment_index_sha256,args.function_prefix),indent=2,sort_keys=True))
