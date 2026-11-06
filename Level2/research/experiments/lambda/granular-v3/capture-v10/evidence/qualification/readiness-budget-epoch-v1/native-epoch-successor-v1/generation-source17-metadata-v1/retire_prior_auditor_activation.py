"""Isolated reviewed retirement of stale evidence activation; no policy/source changes or AWS."""
import argparse,hashlib,json,os,sys
from pathlib import Path
SOURCE="99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
BUILD="2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
OLD_ACTIVATION_SHA="a56f9756bc9113797d654a041c30857febe5e243c183c37901ac647f329691ac"
OLD_INDEX="38551cf73f56fa5ca0079f0758e899ae5848d8bbfadd10ce49afccd0629677a0"
PREFIX="harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"
def need(v,msg):
 if not v:raise ValueError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def eligibility(old,generation,state):
 need(old["current_generation"]!=generation,"NOT_STALE_ACTIVATION")
 need(not state["other_cell_dispatch_ids"],"OTHER_CURRENT_CELL_DISPATCHED")
 need(len(state["first_cell_dispatch_ids"])<2,"CURRENT_BOOTSTRAP_CAP_EXHAUSTED")
 need(not state["eligible_seed_records"],"CURRENT_SEED_ALREADY_COMPLETE_REQUIRES_NEW_ACTIVATION")
 return {"mode":"LOCAL_FULL_GET_BOOTSTRAP","remaining_dispatches":2-len(state["first_cell_dispatch_ids"]),"eligible_seed_count":0}
def plan(root,expected_index):
 root=root.resolve();sys.path.insert(0,str(root/"python"));import current_generation_archive_auditor as g
 policy,policy_sha=g._policy(root);config,generation,index,by_memory=g._current_generation(root,policy)
 need(generation["source_freeze_sha256"]==SOURCE and generation["build_manifest_sha256"]==BUILD and index==expected_index and generation["function_prefix"]==PREFIX,"CURRENT_GENERATION_DRIFT")
 p=root/g.ACTIVATION_REL;need(p.is_file() and not p.is_symlink(),"STALE_ACTIVATION_REQUIRED");old=json.loads(p.read_text());need(sha(p)==OLD_ACTIVATION_SHA and old["deployment_index_sha256"]==OLD_INDEX,"EXACT_OLD551_ACTIVATION_REQUIRED")
 frozen=json.loads((root/"evidence/source/freeze.json").read_text());need(not any(r["path"]==g.ACTIVATION_REL for r in frozen["artifacts"]),"ACTIVATION_IS_FROZEN_SOURCE")
 state=g._readiness_state(root,policy,generation,index,by_memory,config);selection=eligibility(old,generation,state)
 return {"status":"STALE_ACTIVATION_ROLLOVER_PLAN_NOT_EXECUTED","old_activation":{"path":g.ACTIVATION_REL,"bytes":p.stat().st_size,"sha256":sha(p),"generation":old["current_generation"]},"current_generation":generation,"deployment_index_sha256":index,"static_policy_sha256":policy_sha,"readiness_ledger_prefix":{"path":g.LEDGER_REL,"bytes":state["readiness_ledger_bytes"],"sha256":state["ledger_sha256"]},"first_cell_id":policy["readiness_order"]["first_cell_id"],"current_first_cell_dispatches":len(state["first_cell_dispatch_ids"]),"current_other_cell_dispatches":len(state["other_cell_dispatch_ids"]),"selection_if_stale_activation_retired":selection,"first_bootstrap_uses_local_full_get":True,"new_activation_requires_one_actual_current_seed":True,"auditor_redeployment_required_by_this_error":False,"aws_called":False,"query_authorized_by_tool":False}
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--deployment-index-sha256",required=True);p.add_argument("--retire-stale-activation",action="store_true");p.add_argument("--review",type=Path);p.add_argument("--review-sha256");a=p.parse_args();root=a.root.resolve();sys.path.insert(0,str(root/"python"))
 from actions import campaign_lock,run_action,atomic_create
 with campaign_lock(root):
  need(len(a.deployment_index_sha256)==64 and all(c in "0123456789abcdef" for c in a.deployment_index_sha256),"EXPLICIT_NEW_INDEX_SHA_REQUIRED");document=plan(root,a.deployment_index_sha256)
  if not a.retire_stale_activation:print(json.dumps(document,indent=2,sort_keys=True));return
  need(a.review and a.review_sha256 and sha(a.review)==a.review_sha256,"EXACT_ROOT_REVIEW_REQUIRED");r=json.loads(a.review.read_text())
  need(r["status"]=="ROOT_APPROVED_STALE_ACTIVATION_RETIREMENT_FOR_CURRENT_LOCAL_BOOTSTRAP" and r["script_sha256"]==sha(Path(__file__)) and r["plan_sha256"]==hashlib.sha256(json.dumps(document,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"ROOT_REVIEW_MISMATCH")
  need(r["lambda_invocation_authorized"] is False,"NO_QUERY_AUTHORIZATION")
  def retire(directory):
   import current_generation_archive_auditor as g
   need(plan(root,a.deployment_index_sha256)==document,"ROLLOVER_INPUT_CHANGED")
   old=root/g.ACTIVATION_REL;raw=old.read_bytes();h=sha(old)
   history=old.parent/"history"/h/"activation-review-v1.json"
   atomic_create(history,raw);need(history.read_bytes()==raw,"HISTORY_COPY_MISMATCH")
   need(sha(old)==document["old_activation"]["sha256"],"ACTIVATION_CHANGED")
   os.unlink(old);fd=os.open(old.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
   selected=g.select_audit_mode(root,"readiness")
   need(selected["mode"]=="LOCAL_FULL_GET_BOOTSTRAP" and selected["deployment_index_sha256"]==a.deployment_index_sha256 and selected["current_generation"]==document["current_generation"],"STRICT_SELECTOR_NOT_BOOTSTRAP")
   receipt=directory/"rollover-result.json";receipt.write_text(json.dumps({"status":"STALE_ACTIVATION_PRESERVED_CURRENT_LOCAL_BOOTSTRAP_REQUIRED","old_activation_sha256":h,"history_path":str(history.relative_to(root)),"selection":selected,"aws_called":False,"query_invoked":False},indent=2)+"\n")
   return {"status":"STALE_ACTIVATION_RETIRED_NOT_NEW_ACTIVATION","artifact_paths":[history,receipt],"lambda_invoked":False,"static_policy_changed":False}
  receipt=run_action(root,"current-generation-auditor-stale-activation-retirement",[sys.executable,__file__,*sys.argv[1:]],retire,inputs=[a.review,Path(__file__),root/document["old_activation"]["path"],root/"python/current_generation_archive_auditor.py",root/"python/current_generation_archive_auditor_policy.json"],why="Preserve exact stale-generation activation and return to the existing strict current-generation local bootstrap; no query.")
  print(json.dumps({"action_id":receipt["action_id"],"status":receipt["status"],"result":receipt["result"]}))
if __name__=="__main__":main()
