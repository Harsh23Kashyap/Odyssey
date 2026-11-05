"""Native-test proof reuse plus fresh exact successor-controller checks; dry-run default."""
import argparse,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
CONTRACT="evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/actual-adoption-contracts-v1/verify-only-contract.json"
CONTRACT_SHA="5b71f6dc93c3842ff8f0b761f86ac31b2b790cdae6c48b26fc119aa195ada461"
REVIEW=CONTRACT.replace("verify-only-contract.json","verify-only-root-review.json")
REVIEW_SHA="b85041b9342d76d5bd3e9384c91fa52d2a169903cf94ac726a0d1f8352b45121"
def preflight(root):
 root=root.resolve();sys.path.insert(0,str(root/"python"));import campaign
 spec=importlib.util.spec_from_file_location("transition_active",root/"python/current_native_qualification_transition.py");g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
 authority=g.bind_authority(root)
 parent=g.load(root,authority["parent_freeze"])
 g.need(authority["parent_freeze"]["sha256"]==g.PARENT_FREEZE_SHA256,"WRONG_PARENT")
 before=campaign.source_identity(root,allow_pending_approvals=True)
 gp=root/"python/current_native_qualification_transition.py";cp=root/"python/campaign.py"
 patch={"python/campaign.py":{"before":tuple(authority["campaign_patch"]["before"]),"after":tuple(authority["campaign_patch"]["after"])},"python/current_native_qualification_transition.py":{"before":None,"after":(gp.stat().st_size,g.sha(gp))}}
 g.need((cp.stat().st_size,g.sha(cp))==patch["python/campaign.py"]["after"],"CAMPAIGN_PATCH_DRIFT")
 g.verify_source_transition(parent,before,patch)
 for path,expected in ((CONTRACT,CONTRACT_SHA),(REVIEW,REVIEW_SHA)):
  p=root/path;g.need(p.is_file() and not p.is_symlink() and g.sha(p)==expected,"IMMUTABLE_NATIVE_VERIFY_REFERENCE_DRIFT")
 argv=[sys.executable,"-B","python/campaign.py","verify-local","--hosted-native-evidence",CONTRACT,"--hosted-native-evidence-sha256",CONTRACT_SHA,"--hosted-native-review",REVIEW,"--hosted-native-review-sha256",REVIEW_SHA]
 return before,argv
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--execute",action="store_true");a=p.parse_args();root=a.root.resolve()
 before,argv=preflight(root)
 if not a.execute:
  print(json.dumps({"status":"SUCCESSOR_VERIFY_LOCAL_PLAN_NOT_EXECUTED","argv":argv,"source_identity":before,"native_test_scope":"Original hosted native54 test proof; fresh Python/reference checks bind current two-file controller transition."}));return
 subprocess.run(argv,cwd=root,check=True)
 after,_=preflight(root)
 if after!=before:raise ValueError("SOURCE_CHANGED_DURING_VERIFY_LOCAL")
 import campaign
 if not campaign.gate_is_current(root,"verify-local"):raise ValueError("FRESH_VERIFY_LOCAL_GATE_REQUIRED")
 print(json.dumps({"status":"FRESH_SUCCESSOR_VERIFY_LOCAL_GATE_CHECKED","native_tests_reexecuted":False,"controller_source_identity_sha256":hashlib.sha256(campaign.json_bytes(after)).hexdigest(),"campaign_admission":False}))
if __name__=="__main__":main()
