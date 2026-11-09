"""Bind an already installed controller rekey to verified unchanged native bytes.
No compilation, deployment, index mutation, query or budget change is performed.
"""
from pathlib import Path
import sys,json,hashlib,datetime,argparse
CAP=Path(__file__).resolve().parents[3];BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(CAP/'python'))
import campaign
from actions import run_action,atomic_create_json,campaign_lock
from archive import verify_sources
import current_native_qualification_transition as gate

def ref(path):return {'path':str(path.relative_to(CAP)),'bytes':path.stat().st_size,'sha256':campaign.digest(path)}
def validate_remote_package(directory, expected_native_count, source_count):
 package=json.loads((directory/'result.json').read_bytes());remote=json.loads((directory/'remote-result.json').read_bytes());members=json.loads((directory/'members.json').read_bytes())
 config=json.loads((CAP/'config/campaign.json').read_bytes())['aws']
 assert remote['status']=='SOURCE_NATIVE_PACKAGE_S3_FULL_GET_VERIFIED' and remote['query_invoked'] is False
 assert remote['reserve_access'] is False and remote['campaign_admission'] is False
 expected_local=('COMPLETE_LOCAL_SOURCE_NATIVE_PACKAGE_HASH_VERIFIED_NOT_REMOTE_DURABLE','granular-v3-source-native-byte-package-v1') if expected_native_count==5 else ('FINAL_METADATA_DELTA_LOCALLY_HASH_VERIFIED','source-native-metadata-delta-v1')
 assert package['status']==expected_local[0] and package['query_invoked'] is False
 assert members['schema']==expected_local[1] and members['campaign_id']=='lambda-granular-v3-capture-r10'
 if expected_native_count==5:assert members['campaign_admission'] is False and package['reserve_access'] is False
 else:assert members['source_bytes_changed'] is False and members['query_invoked'] is False
 assert package['source_entries']==remote['source_entries']==source_count
 assert package['members_verified']==remote['archive_members']==len(members['members'])
 assert remote['native_artifacts']==expected_native_count and len(members['native_artifacts'])==expected_native_count
 expected={x['sha256']:x for x in [package['archive_ref'],package['manifest_ref']]};assert len(expected)==2 and len(remote['objects'])==2
 for row in remote['objects']:
  item=expected.pop(row['sha256']);p=CAP/item['path'];assert ref(p)==item and row['local_ref']==item
  assert row['verification']=='FULL_GET_SHA256' and row['bytes']==item['bytes']
  assert row['bucket']==config['bucket'] and row['key']==config['artifact_prefix']+'/source-closure-v11/'+item['sha256']+'/'+p.name
  assert row['version_id'] is None or isinstance(row['version_id'],str) and row['version_id']
  assert isinstance(row['etag'],str) and row['etag']
 assert not expected
 return package,remote,members

def validate():
 if sys.flags.optimize:raise RuntimeError('OPTIMIZED_ASSERTIONS_NOT_SUPPORTED')
 campaign.require_gate(CAP,'verify-local');campaign.require_gate(CAP,'freeze-source');verify_sources(CAP)
 freeze=CAP/'evidence/source/freeze.json';build_path=CAP/'evidence/build/manifest.json'
 assert freeze.read_bytes()==(BASE/'successor-draft-v4/freeze-candidate.json').read_bytes(),'CANONICAL_FREEZE'
 assert build_path.read_bytes()==(BASE/'successor-draft-v4/build-candidate.json').read_bytes(),'CANONICAL_BUILD'
 build=json.loads(build_path.read_bytes());frozen=json.loads(freeze.read_bytes());assert build['source_freeze_sha256']==campaign.digest(freeze)
 proof=gate.verify(CAP,json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes()))
 assert proof['status']=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION' and proof['campaign_admission'] is False
 assert all(proof['binding']['native_artifacts'].get(k)==build.get(k) for k in gate.NATIVE_FIELDS)
 source_count=len(frozen['artifacts']);package,remote,members=validate_remote_package(BASE/'closed-source-package-v1',5,source_count)
 delta,dremote,dmembers=validate_remote_package(BASE/'metadata-delta-package-v1',0,source_count)
 artifact=Path(build['worker_package_path']).parent
 native={build['worker_package_path']:build['package_sha256'],build['telemetry_layer_path']:build['telemetry_layer_sha256'],str(artifact/'telemetry-limit-launcher'):build['launcher_sha256'],str(artifact/'lambda/bootstrap/bootstrap'):build['bootstrap_sha256'],str(artifact/'lambda/telemetry-extension/bootstrap'):build['extension_sha256']}
 assert members['native_artifacts']==native
 for rel,h in native.items():
  p=CAP/rel;assert campaign.digest(p)==h and members['members'][rel]=={'bytes':p.stat().st_size,'sha256':h}
 assert dmembers['base_member_overrides']==['evidence/build/manifest.json']
 assert dmembers['base_package_result_ref']['sha256']==campaign.digest(BASE/'closed-source-package-v1/result.json')
 assert members['members']['evidence/source/freeze.json']=={'bytes':freeze.stat().st_size,'sha256':campaign.digest(freeze)}
 for p in [freeze,build_path]:assert dmembers['members'][str(p.relative_to(CAP))]=={'bytes':p.stat().st_size,'sha256':campaign.digest(p)}
 return {'status':'CONTROLLER_REKEY_AND_NATIVE_BYTES_VERIFIED_NOT_FRESH_BUILD','source_freeze_ref':ref(freeze),'build_ref':ref(build_path),'strict_source_proof':proof,'remote_source_package_ref':ref(BASE/'closed-source-package-v1/remote-result.json'),'remote_metadata_delta_ref':ref(BASE/'metadata-delta-package-v1/remote-result.json'),'package_proof_refs':package_proof_refs(),'native_artifacts':native,'fresh_native_build_performed':False,'deployment_authorized':False,'campaign_admission':False,'query_invoked':False}

def package_proof_refs():
 return {str(Path(kind)/name):ref(BASE/kind/name) for kind in ['closed-source-package-v1','metadata-delta-package-v1'] for name in ['result.json','remote-result.json','members.json']}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--publish-build-evidence',action='store_true');args=ap.parse_args()
 if not args.publish_build_evidence:
  print(json.dumps(validate(),default=str));return
 decision=BASE/'native-reuse-root-review-v3.json';d=json.loads(decision.read_bytes());assert d['status']=='ROOT_REVIEWED_VERIFIED_NATIVE_REUSE_EVIDENCE_PUBLICATION' and d['publisher_ref']==ref(Path(__file__).resolve())
 assert d['source_freeze_ref']==ref(CAP/'evidence/source/freeze.json') and d['build_ref']==ref(CAP/'evidence/build/manifest.json')
 assert d['reviewed_by']=='root' and d['package_proof_refs']==package_proof_refs()
 assert d['campaign_admission'] is False and d['query_invoked'] is False
 with campaign_lock(CAP):
  def body(directory):
   result=validate();p=directory/'native-reuse-verification.json';atomic_create_json(p,result)
   return {'status':result['status'],'fresh_native_build_performed':False,'query_invoked':False,'artifact_paths':[p,CAP/'evidence/build/manifest.json',CAP/'evidence/source/freeze.json']}
  inputs=[Path(__file__).resolve(),decision,BASE/'closed-source-package-v1/remote-result.json',BASE/'closed-source-package-v1/members.json',BASE/'metadata-delta-package-v1/remote-result.json',BASE/'metadata-delta-package-v1/members.json',CAP/'config/campaign.json',CAP/'python/controller.py',CAP/'python/current_native_qualification_transition.py',CAP/'evidence/gates/verify-local.json',CAP/'evidence/gates/freeze-source.json']
  inputs.extend(BASE/rel for rel in package_proof_refs())
  receipt=run_action(CAP,'verified-native-reuse-controller-rekey',[sys.executable,str(Path(__file__).resolve()),'--publish-build-evidence'],body,inputs=inputs,why='Verify existing controller rekey against unchanged native bytes, normal fresh local tests and full-GET source package closure; publish build evidence only.')
  campaign.mark_gate(CAP,'build',receipt);assert campaign.gate_is_current(CAP,'build');print(json.dumps({'status':'VERIFIED_NATIVE_REUSE_BUILD_EVIDENCE_PUBLISHED','action_id':receipt['action_id'],'fresh_native_build':False,'query_invoked':False}))
if __name__=='__main__':main()
