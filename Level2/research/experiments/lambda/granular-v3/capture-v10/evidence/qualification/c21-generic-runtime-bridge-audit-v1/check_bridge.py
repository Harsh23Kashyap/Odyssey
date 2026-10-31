"""Future root-only local check of the existing generic bridge; no issuer/SDK."""
import argparse,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
C21='c21aaa1358968f7fb157b80b29542f6ea0eba583986fa99032870df3710e464d'
OLD='8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f'
BUILD='223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8'
def check(block):
 if block not in ('overhead','faults'):raise ValueError('GENERIC_BLOCK_SCOPE')
 sys.path.insert(0,str(ROOT/'python'))
 import campaign,controller
 from archive import verify_sources
 from actions import campaign_lock
 with campaign_lock(ROOT):
  if verify_sources(ROOT)!=C21:raise ValueError('CURRENT_C21_CHANGED_REVIEW_REQUIRED')
  cfg=campaign.configuration(ROOT);worker=controller.build_artifact_path(ROOT,'worker_package_path','worker.zip');layer=controller.build_artifact_path(ROOT,'telemetry_layer_path','telemetry-layer.zip')
  generation,bridge=controller.resolve_controller_generation(ROOT,cfg,worker,layer,purpose=block)
  if generation.source_freeze_sha256!=OLD or generation.build_manifest_sha256!=BUILD:raise ValueError('EXPECTED_GENERIC8E_RUNTIME_CHANGED')
  if bridge.get('controller_source_freeze_sha256')!=C21:raise ValueError('CONTROLLER_BRIDGE_SOURCE_CHANGED')
  return {'status':'LOCAL_EXISTING_GENERIC_BRIDGE_REVALIDATED_NOT_ADMISSION','block':block,'generation':{k:getattr(generation,k)for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')},'bridge':bridge,'worker_or_auditor_invocations':0,'new_receipts_gates_or_source_issued':False}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--block',required=True,choices=['overhead','faults']);p.add_argument('--execute-local-check',action='store_true');a=p.parse_args()
 if not a.execute_local_check:raise SystemExit('Explicit root --execute-local-check required; no check performed')
 print(json.dumps(check(a.block),sort_keys=True,indent=2))
