#!/usr/bin/env python3
"""Offline approval gate for the hosted native build workflow candidate."""
import argparse, hashlib, importlib.util, json, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
INPUTS_SHA256="2db8606ff32e520f7dae1df7fb48f0013dbec564ada8633b2d25208346578cd3"
PROVISION_REVIEW_SHA256="93a2fc7d467f813e2ffe550631470341cd6476054f2e46e79b31a025c0725ef2"
INSTALL_PREFIX="/home/runner/work/_temp/edinburgh-granular-v3-toolchain"
PENDING_TOOLCHAIN_SCHEMA="hosted-native-build-linux-toolchain-v1"
PENDING_TOOLCHAIN_STATUS="PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW"
FINAL_TOOLCHAIN_STATUS="ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN"

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod
def raw_sha(path,limit=16*1024*1024):
    p=Path(path); b=p.read_bytes()
    if len(b)>limit: raise RuntimeError("FILE_SIZE")
    return hashlib.sha256(b).hexdigest(),b
def read(path,want,limit=2*1024*1024):
    sha,b=raw_sha(path,limit)
    if sha!=want: raise RuntimeError("PINNED_JSON_SHA")
    obj=json.loads(b)
    if not isinstance(obj,dict): raise RuntimeError("JSON_OBJECT")
    return obj
def candidate():
    vb=load("verify_bundle",HERE/"verify_bundle_v2.py")
    inputs=vb.validate_source_authority(HERE/"workflow-inputs-v2.json",HERE/"source-closure-v2/root-source-input-review-v2.json",HERE/"source-closure-v2/source-audit-v2.json")
    if raw_sha(HERE/"workflow-inputs-v2.json")[0]!=INPUTS_SHA256: raise RuntimeError("WORKFLOW_INPUTS_SHA")
    policy=inputs["workflow_policy"]
    if policy.get("approval_status")!="ROOT_APPROVED_PRELAUNCH_WORKFLOW": raise RuntimeError("WORKFLOW_APPROVAL_PENDING")
    cost_path=HERE/policy["cost_forecast_path"]
    cost=read(cost_path,policy["cost_forecast_sha256"],256*1024)
    if cost.get("status")!="ROOT_APPROVED_PRELAUNCH_FORECAST": raise RuntimeError("COST_FORECAST_REVIEW_PENDING")
    if cost.get("scenario_max_minutes")!=295 or cost.get("compute_usd_before_allowances_tax")!=1.77 or cost.get("artifact_storage_scenario_gib")!=32 or cost.get("artifact_retention_days")!=7 or cost.get("artifact_storage_usd_before_allowances_tax")!=1.866667 or cost.get("combined_usd_before_allowances_tax")!=3.636667:
        raise RuntimeError("COST_SCENARIO_MISMATCH")
    if cost.get("actual_jobs_launched")!=0 or cost.get("campaign_admission") is not False or cost.get("lambda_invoked") is not False:
        raise RuntimeError("COST_SCOPE_MISMATCH")
    return inputs
def provision(inputs,review_path):
    t=inputs["toolchain"]
    if t.get("provision_recipe_review_sha256")!=PROVISION_REVIEW_SHA256: raise RuntimeError("PROVISION_REVIEW_INPUT_SHA")
    review=read(review_path,PROVISION_REVIEW_SHA256,128*1024)
    if review.get("schema")!="hosted-native-toolchain-provision-review-v1" or review.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TOOLCHAIN_PROVISION":
        raise RuntimeError("PROVISION_REVIEW_NOT_APPROVED")
    script=BASE/"toolchain-provision-v1"/"provision_linux_toolchain.py"
    if hashlib.sha256(script.read_bytes()).hexdigest()!=review.get("recipe_sha256"): raise RuntimeError("PROVISION_RECIPE_CHANGED")
    if review.get("install_prefix")!=INSTALL_PREFIX or t.get("install_prefix")!=INSTALL_PREFIX: raise RuntimeError("PROVISION_PREFIX_MISMATCH")
    if review.get("build_execution_authorized") is not False or review.get("lambda_dispatch_authorized") is not False: raise RuntimeError("PROVISION_SCOPE")
    return {"recipe_review_sha256":PROVISION_REVIEW_SHA256,"recipe_sha256":review["recipe_sha256"]}
def validate_provisioned_manifest(prefix,inputs):
    t=inputs["toolchain"]
    if not t.get("provisioned_manifest_sha256"): raise RuntimeError("PROVISIONED_MANIFEST_REVIEW_PENDING")
    root=Path(prefix)
    if root.is_symlink() or not root.is_dir() or str(root.resolve())!=INSTALL_PREFIX or t.get("install_prefix")!=INSTALL_PREFIX:
        raise RuntimeError("PROVISIONED_PREFIX_MISMATCH")
    rel=t.get("provisioned_manifest_path")
    if rel!="toolchain-manifest.json": raise RuntimeError("PROVISIONED_MANIFEST_PATH")
    path=root/rel
    if path.is_symlink() or not path.is_file(): raise RuntimeError("PROVISIONED_MANIFEST_MISSING")
    obj=read(path,t["provisioned_manifest_sha256"],64*1024)
    if obj.get("schema")!=PENDING_TOOLCHAIN_SCHEMA or obj.get("status")!=PENDING_TOOLCHAIN_STATUS:
        raise RuntimeError("PROVISIONED_MANIFEST_STATUS")
    return obj,t["provisioned_manifest_sha256"]

def validate_manifest_transition(pending,final):
    if not isinstance(pending,dict) or not isinstance(final,dict): raise RuntimeError("TOOLCHAIN_MANIFEST_OBJECT")
    if pending.get("schema")!=PENDING_TOOLCHAIN_SCHEMA or pending.get("status")!=PENDING_TOOLCHAIN_STATUS:
        raise RuntimeError("PROVISIONED_MANIFEST_STATUS")
    if final.get("schema")!=PENDING_TOOLCHAIN_SCHEMA or final.get("status")!=FINAL_TOOLCHAIN_STATUS:
        raise RuntimeError("FINAL_MANIFEST_STATUS")
    pending_body={k:v for k,v in pending.items() if k!="status"}
    final_body={k:v for k,v in final.items() if k!="status"}
    if pending_body!=final_body: raise RuntimeError("FINAL_MANIFEST_CHANGED_PROVISIONED_CONTENT")
    return True

def build(inputs,manifest_path,review_path,manifest_sha,review_sha,provisioned_prefix):
    t=inputs["toolchain"]
    if (t.get("status")!="ROOT_REVIEWED_TOOLCHAIN" or
        t.get("toolchain_manifest_sha256")!=manifest_sha or
        t.get("toolchain_root_review_sha256")!=review_sha or
        not t.get("toolchain_bundle_sha256") or
        not t.get("provisioned_manifest_sha256")):
        raise RuntimeError("FINAL_TOOLCHAIN_REVIEW_PENDING_OR_MISMATCH")
    pending,_=validate_provisioned_manifest(provisioned_prefix,inputs)
    final=read(manifest_path,manifest_sha,64*1024)
    validate_manifest_transition(pending,final)
    review=read(review_path,review_sha,128*1024)
    for key,want in (("toolchain_bundle_sha256",t["toolchain_bundle_sha256"]),
                     ("provisioned_manifest_sha256",t["provisioned_manifest_sha256"]),
                     ("toolchain_manifest_sha256",manifest_sha)):
        if review.get(key)!=want: raise RuntimeError("FINAL_REVIEW_HANDOFF_BINDING:"+key)
    driver=load("build_native_driver",HERE/"build_native_driver_v3.py")
    result=driver.validate_toolchain(manifest_path,manifest_sha,review_path,review_sha)
    return {"toolchain_manifest_sha256":result["manifest_sha256"],"toolchain_review_sha256":result["review_sha256"],
            "provisioned_manifest_sha256":t["provisioned_manifest_sha256"],"toolchain_bundle_sha256":t["toolchain_bundle_sha256"]}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=("provision","build","native-tests"),required=True)
    p.add_argument("--provision-review",type=Path)
    p.add_argument("--toolchain-manifest",type=Path); p.add_argument("--toolchain-review",type=Path)
    p.add_argument("--toolchain-manifest-sha256"); p.add_argument("--toolchain-review-sha256")
    p.add_argument("--provisioned-prefix",type=Path)
    a=p.parse_args()
    try:
        inputs=candidate()
        if a.mode=="provision":
            if not a.provision_review: raise RuntimeError("PROVISION_REVIEW_REQUIRED")
            result=provision(inputs,a.provision_review)
        else:
            if not all((a.toolchain_manifest,a.toolchain_review,a.toolchain_manifest_sha256,a.toolchain_review_sha256,a.provisioned_prefix)):
                raise RuntimeError("FINAL_TOOLCHAIN_REVIEW_REQUIRED")
            result=build(inputs,a.toolchain_manifest,a.toolchain_review,a.toolchain_manifest_sha256,a.toolchain_review_sha256,a.provisioned_prefix)
            result["mode"]=a.mode
        print(json.dumps({"status":"WORKFLOW_GATES_PASSED","result":result,"campaign_admission":False,"lambda_invoked":False},sort_keys=True))
    except Exception as e:
        print("workflow_gate: "+type(e).__name__+":"+str(e)[:300],file=sys.stderr); return 2
    return 0
if __name__=="__main__": raise SystemExit(main())
