"""Issue a root engineering review only after the exact v3 preflight succeeds."""
from pathlib import Path
import importlib.util,sys,json,datetime
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[2];sys.path.insert(0,str(CAP/'python'))
from actions import atomic_create_json,campaign_lock
p=BASE/'publish_verified_native_reuse_v3.py';spec=importlib.util.spec_from_file_location('reviewed_native_reuse_v3',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
if __name__=='__main__':
 with campaign_lock(CAP):
  started=BASE/'native-reuse-review-v3-STARTED.json';atomic_create_json(started,{'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'scope':'Run exact v3 preflight and create bound root review; no gate publication or query'})
  assert m.campaign.digest(p)=='0a028a28d737792c01c0722fe6fbe7226228a510bfc5fc7a743c006e93ad6be2'
  pre=m.validate();atomic_create_json(BASE/'native-reuse-preflight-v3.json',pre)
  review={'status':'ROOT_REVIEWED_VERIFIED_NATIVE_REUSE_EVIDENCE_PUBLICATION','reviewed_by':'root','reviewed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'publisher_ref':m.ref(p),'source_freeze_ref':m.ref(CAP/'evidence/source/freeze.json'),'build_ref':m.ref(CAP/'evidence/build/manifest.json'),'package_proof_refs':m.package_proof_refs(),'preflight_ref':m.ref(BASE/'native-reuse-preflight-v3.json'),'independent_review_ref':m.ref(BASE/'independent-native-reuse-review-v3.json'),'scope':'Publish evidence of unchanged native artifacts and verified controller rekey only; no new build, source mutation, deploy, index mutation or query','campaign_admission':False,'query_invoked':False}
  atomic_create_json(BASE/'native-reuse-root-review-v3.json',review);print(json.dumps({'status':review['status'],'review_ref':m.ref(BASE/'native-reuse-root-review-v3.json')}))
