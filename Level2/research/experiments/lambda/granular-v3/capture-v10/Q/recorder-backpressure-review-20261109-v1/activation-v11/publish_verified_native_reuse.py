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
def validate():
 campaign.require_gate(CAP,'verify-local');campaign.require_gate(CAP,'freeze-source')
 verify_sources(CAP)
 freeze=CAP/'evidence/source/freeze.json';build=CAP/'evidence/build/manifest.json'
 assert freeze.read_bytes()==(BASE/'successor-draft-v3/freeze-candidate.json').read_bytes(),'CANONICAL_FREEZE'
 assert build.read_bytes()==(BASE/'successor-draft-v3/build-candidate.json').read_bytes(),'CANONICAL_BUILD'
 proof=gate.verify(CAP,json.loads((CAP/'config/telemetry-allocation-contract-v2.json').read_bytes()))
 assert proof['status']=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION' and proof['campaign_admission'] is False
 package=json.loads((BASE/'closed-source-package-v1/result.json').read_bytes());remote=json.loads((BASE/'closed-source-package-v1/remote-result.json').read_bytes())
 assert remote['status']=='SOURCE_NATIVE_PACKAGE_S3_FULL_GET_VERIFIED' and remote['query_invoked'] is False
 expected={x['sha256']:(x['bytes'],x['path']) for x in [package['archive_ref'],package['manifest_ref']]}
 assert len(remote['objects'])==2
 for row in remote['objects']:
  assert row['verification']=='FULL_GET_SHA256' and (row['bytes'],row['local_ref']['path'])==expected.pop(row['sha256'])
  p=CAP/row['local_ref']['path'];assert ref(p)==row['local_ref']
 assert not expected
 members=json.loads((BASE/'closed-source-package-v1/members.json').read_bytes());native=members['native_artifacts'];assert len(native)==5
 for rel,h in native.items():assert campaign.digest(CAP/rel)==h,rel
 for p in [freeze,build]:assert members['members'][str(p.relative_to(CAP))]=={'bytes':p.stat().st_size,'sha256':campaign.digest(p)}
 return {'status':'CONTROLLER_REKEY_AND_NATIVE_BYTES_VERIFIED_NOT_FRESH_BUILD','source_freeze_ref':ref(freeze),'build_ref':ref(build),'strict_source_proof':proof,'remote_source_package_ref':ref(BASE/'closed-source-package-v1/remote-result.json'),'native_artifacts':native,'fresh_native_build_performed':False,'deployment_authorized':False,'campaign_admission':False,'query_invoked':False}

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--publish-build-evidence',action='store_true');args=ap.parse_args()
 if not args.publish_build_evidence:
  print(json.dumps(validate(),default=str));return
 decision=BASE/'native-reuse-root-review.json';d=json.loads(decision.read_bytes());assert d['status']=='ROOT_REVIEWED_VERIFIED_NATIVE_REUSE_EVIDENCE_PUBLICATION' and d['publisher_ref']==ref(Path(__file__).resolve())
 assert d['source_freeze_ref']==ref(CAP/'evidence/source/freeze.json') and d['build_ref']==ref(CAP/'evidence/build/manifest.json')
 with campaign_lock(CAP):
  def body(directory):
   result=validate();p=directory/'native-reuse-verification.json';atomic_create_json(p,result)
   return {'status':result['status'],'fresh_native_build_performed':False,'query_invoked':False,'artifact_paths':[p,CAP/'evidence/build/manifest.json',CAP/'evidence/source/freeze.json']}
  inputs=[Path(__file__).resolve(),decision,BASE/'closed-source-package-v1/remote-result.json',BASE/'closed-source-package-v1/members.json',CAP/'config/campaign.json',CAP/'python/controller.py',CAP/'python/current_native_qualification_transition.py',CAP/'evidence/gates/verify-local.json',CAP/'evidence/gates/freeze-source.json']
  receipt=run_action(CAP,'verified-native-reuse-controller-rekey',[sys.executable,str(Path(__file__).resolve()),'--publish-build-evidence'],body,inputs=inputs,why='Verify existing controller rekey against unchanged native bytes, normal fresh local tests and full-GET source package closure; publish build evidence only.')
  campaign.mark_gate(CAP,'build',receipt);assert campaign.gate_is_current(CAP,'build');print(json.dumps({'status':'VERIFIED_NATIVE_REUSE_BUILD_EVIDENCE_PUBLISHED','action_id':receipt['action_id'],'fresh_native_build':False,'query_invoked':False}))
if __name__=='__main__':main()
