"""Inactive opt-in boundary for hosted54 campaign integration."""
import importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def module(name):
 p=HERE/(name+".py");s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def reviewed_plan(root,contract_ref,command):
 a=module("hosted_native_adoption_candidate")
 a.need(command in ("verify-local","build"),"HOSTED_OPT_IN_COMMAND")
 root=Path(root).resolve()
 # Caller supplies a pinned local ref, never arbitrary import or executable path.
 contract=a.pinned(root,contract_ref)
 a.need(contract.get("execution_allowed") is False,"CANDIDATE_EXECUTION_MUST_BE_FALSE")
 refs=contract.get("references",{})
 a.need("phase_b_full_artifact_proof" in refs,"FINAL_PHASE_B_FULL_ARTIFACT_PROOF_REQUIRED")
 a.need("root_phase_b_review" in refs,"FINAL_ROOT_PHASE_B_REVIEW_REQUIRED")
 proof=a.pinned(root,refs["phase_b_full_artifact_proof"])
 review=a.pinned(root,refs["root_phase_b_review"])
 a.need(proof.get("full_get_verified") is True and proof.get("phase_b_complete") is True,"PHASE_B_NOT_COMPLETE")
 a.need(review.get("phase_b_full_artifact_proof_sha256")==refs["phase_b_full_artifact_proof"]["sha256"]
        and review.get("source_manifest_sha256")==a.SOURCE_SHA
        and review.get("approved_for_hosted_adoption") is True,"PHASE_B_ROOT_REVIEW_BINDING")
 # Root must define production qualification receipt semantics after actual
 # complete result. This boundary cannot transform fixture success into admission.
 result=a.inspect(root)
 pins=a.json_read(a.regular(root,a.BASE+"adoption-pins-v1.json"))
 expected={r["role"]:r for r in pins["native_artifacts"]}
 staged=contract.get("staged_elfs",{})
 a.need(set(staged)==set(expected),"ACTUAL_THREE_ELFS_REQUIRED")
 for role,row in staged.items():
  e=expected[role]
  a.need((row.get("sha256"),row.get("bytes"))==(e["sha256"],e["bytes"]),"STAGED_TERMINAL_ELF_BINDING")
  a.elf(root,row,role)
 return {"status":"INACTIVE_INTEGRATION_PREREQUISITES_CHECKED","execution_allowed":False,"campaign_admission":False,
         "command":command,"inspection":result,
         "linux_toolchain_manifest":pins["references"]["toolchain_manifest"],
         "historical_mac_toolchain_is_provenance_only":True,
         "next":"Root-reviewed promotion and fresh global freeze/package manifest integration remain required"}
def refuse_activation(root,path,command):
 a=module("hosted_native_adoption_candidate")
 a.need(False,"INACTIVE_HOSTED_ADOPTION_PATCH_NOT_ACTIVATED")
