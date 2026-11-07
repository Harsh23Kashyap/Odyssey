"""Prepare a root graph-install decision only after exact V8 S3 closure exists.

This candidate performs local validation only. It never installs the graph or makes
cloud/deployment/query calls. --issue writes one decision JSON for the existing
installer, and refuses unless the actual V8 closure and uploaded root review pass.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, stat
from datetime import datetime, timezone
from pathlib import Path

HERE=Path(__file__).resolve().parent
CAP=HERE.parents[2]
INSTALLER_REL="Q/runtime99-v8-controller-transition-v1/graph-issuer/install_graph_pack_v2_candidate.py"
DECISION_REL="Q/runtime99-v8-controller-transition-v1/graph-issuer/root-graph-install-decision-v1.json"
CLOSURE_REL="Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"
REVIEW_REL="Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json"
FREEZE_SHA="75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"
BUILD_SHA="60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"
ARCHIVE_SHA="f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0"
ARCHIVE_BYTES=105896037
MEMBER_COUNT=102
RAW_BYTES=185957174
INPUT_MANIFEST_SHA="f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"
INPUT_MANIFEST_BYTES=35976
BUCKET="harsh-lambda-full-v1-356764711652"
ACCOUNT="356764711652"
PROFILE="edinburgh-shyam"
REGION="us-west-1"
ARN="arn:aws:iam::356764711652:user/harsh"
MAX_JSON=2*1024*1024

class Refusal(ValueError): pass

def need(condition, code):
    if not condition: raise Refusal(code)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def ref(path, raw): return {"path":path,"bytes":len(raw),"sha256":sha(raw)}

def read(root: Path, rel: str, limit=MAX_JSON):
    p=Path(rel)
    need(not p.is_absolute() and ".." not in p.parts and "\\" not in rel and ":" not in rel,"PATH_INVALID")
    at=root
    for i,part in enumerate(p.parts):
        at=at/part
        st=at.lstat()
        need(not stat.S_ISLNK(st.st_mode),"PATH_SYMLINK")
        if i<len(p.parts)-1: need(stat.S_ISDIR(st.st_mode),"PATH_PARENT_TYPE")
    need(stat.S_ISREG(st.st_mode) and 0<st.st_size<=limit,"PATH_SIZE_OR_TYPE")
    body=at.read_bytes()
    need(len(body)==st.st_size,"PATH_CHANGED")
    return body

def import_installer(root: Path):
    raw=read(root,INSTALLER_REL,2*1024*1024)
    path=root/INSTALLER_REL
    spec=importlib.util.spec_from_loader("graph_install_v2_verified_bytes",loader=None)
    mod=importlib.util.module_from_spec(spec); mod.__file__=str(path)
    exec(compile(raw,str(path),"exec"),mod.__dict__)
    return mod,raw

def validate_inputs(root: Path, closure_path: str, closure_sha: str,
                    review_path: str, review_sha: str) -> dict:
    need(closure_path==CLOSURE_REL and review_path==REVIEW_REL,"V8_REF_PATH_SCOPE")
    installer,installer_raw=import_installer(root)
    descriptor,before,members=installer.load_package(root)
    installer.check_targets_before_write(root,descriptor,before,members)
    bridge_row=descriptor["planned_targets"]["bridge_candidate"]
    bridge=json.loads(members[bridge_row["package_member"]])
    freeze_ref=bridge.get("successor_freeze_ref")
    build_ref=bridge.get("successor_build_ref")
    need(freeze_ref and build_ref and freeze_ref.get("sha256")==FREEZE_SHA
         and build_ref.get("sha256")==BUILD_SHA,"SUCCESSOR_FREEZE_BUILD_BINDING")
    freeze_raw=installer.read_ref(root,freeze_ref,32*1024*1024)
    build_raw=installer.read_ref(root,build_ref,2*1024*1024)
    need(freeze_raw==installer.read_bytes(root,"evidence/source/freeze.json",32*1024*1024),"SUCCESSOR_FREEZE_NOT_CURRENT")
    need(build_raw==installer.read_bytes(root,"evidence/build/manifest.json",2*1024*1024),"SUCCESSOR_BUILD_NOT_CURRENT")
    build=json.loads(build_raw)
    need(build.get("source_freeze_sha256")==FREEZE_SHA
         and build.get("package_sha256")=="abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
         and build.get("telemetry_layer_sha256")=="eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a","SUCCESSOR_BUILD_NATIVE_IDENTITIES")

    closure_raw=read(root,closure_path)
    need(len(closure_sha)==64 and sha(closure_raw)==closure_sha,"V8_CLOSURE_REF_SHA")
    closure_ref=ref(closure_path,closure_raw)
    review_raw=read(root,review_path)
    need(len(review_sha)==64 and sha(review_raw)==review_sha,"V8_ROOT_REVIEW_REF_SHA")
    review_ref=ref(review_path,review_raw)
    closure,review=installer._validate_successor_closure(root,closure_ref,review_ref,FREEZE_SHA,BUILD_SHA)
    need(closure.get("schema")=="runtime99-source-package-v8-remote-closure-candidate-v1"
         and closure.get("schema_version")==8
         and closure.get("status")=="V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION",
         "V8_CLOSURE_STATE")
    need(closure.get("source_archive",{}).get("bytes")==ARCHIVE_BYTES
         and closure.get("source_archive",{}).get("sha256")==ARCHIVE_SHA
         and closure.get("member_count")==MEMBER_COUNT and closure.get("raw_bytes")==RAW_BYTES,
         "V8_ARCHIVE_IDENTITY")
    archive=closure["source_archive"]
    archive_objects=[o for o in closure["objects"] if o.get("path")==archive.get("path") or o.get("sha256")==ARCHIVE_SHA]
    review_objects=[o for o in closure["objects"] if o.get("path")==review_path]
    need(archive.get("bucket")==BUCKET and len(archive_objects)==1
         and archive_objects[0].get("key")==archive.get("key")
         and archive_objects[0].get("get",{}).get("request_id")==archive.get("get_request_id")
         and archive_objects[0].get("get",{}).get("body_sha256")==ARCHIVE_SHA,
         "V8_ARCHIVE_FULL_GET_OBJECT_JOIN")
    need(len(review_objects)==1 and review_objects[0].get("bytes")==review_ref["bytes"]
         and review_objects[0].get("sha256")==review_ref["sha256"]
         and review_objects[0].get("get",{}).get("body_sha256")==review_ref["sha256"]
         and review_objects[0].get("status")=="FULL_GET_SHA256_VERIFIED",
         "V8_UPLOADED_ROOT_REVIEW_FULL_GET_JOIN")
    by_member={row["archive_member"]:row for row in closure["members"]}
    input_row=by_member.get("controls/package-input-manifest.json")
    need(input_row and input_row.get("bytes")==INPUT_MANIFEST_BYTES
         and input_row.get("sha256")==INPUT_MANIFEST_SHA,"V8_INPUT_MANIFEST_MEMBER")
    need(review.get("schema")=="runtime99-source-package-v8-s3-preservation-review-v1"
         and review.get("status")=="ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("schema_version")==8
         and review.get("profile")==PROFILE and review.get("region")==REGION
         and review.get("bucket")==BUCKET and review.get("account")==ACCOUNT
         and review.get("principal_arn")==ARN
         and review.get("source_freeze_sha256")==FREEZE_SHA
         and review.get("build_manifest_sha256")==BUILD_SHA,
         "V8_S3_ROOT_REVIEW_BINDING")
    need(review.get("campaign_admission") is False and review.get("deployment_authorized") is False
         and review.get("query_invoked") is False and review.get("lambda_invoked") is False
         and review.get("reserve_access") is False,"V8_S3_REVIEW_AUTHORITY_FLAGS")

    descriptor_rel=installer.PACK_REL+"/pack-descriptor-v1.json"
    descriptor_raw=installer.read_bytes(root,descriptor_rel,256*1024)
    decision={
      "schema":installer.DECISION_SCHEMA,
      "status":installer.DECISION_STATUS,
      "mode":"LOCAL_CANONICAL_GRAPH_INSTALL_ONLY",
      "campaign_id":"lambda-granular-v3-capture-r10",
      "reviewed_by":"root",
      "reviewed_utc":datetime.now(timezone.utc).isoformat(),
      "descriptor_ref":ref(descriptor_rel,descriptor_raw),
      "installer_ref":ref(INSTALLER_REL,installer_raw),
      "planned_targets":descriptor["planned_targets"],
      "bootstrap_beforeimage_ref":{k:before[k] for k in ("path","bytes","sha256")},
      "successor_source_freeze_ref":freeze_ref,
      "successor_build_ref":build_ref,
      "successor_archive_closure_ref":closure_ref,
      "successor_archive_root_review_ref":review_ref,
      "successor_archive_binding":{"closure_ref":closure_ref,"root_review_ref":review_ref,
          "closure_status":closure["status"],"root_review_status":review["status"]},
      "authority":{"canonical_graph_install":True,"campaign_admission":False,
          "deployment_authorized":False,"cloud_calls":False,"lambda_invoked":False,
          "query_invoked":False,"reserve_access":False},
    }
    # Re-run the installer's exact decision verifier in a temporary-root copy is not
    # needed here; all inputs it reads were checked above and its own validation is
    # run again under its campaign lock before any canonical write.
    return {"decision":decision,"closure_ref":closure_ref,"review_ref":review_ref,
            "closure":closure,"review":review,"descriptor":descriptor,"installer":installer}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check-only",action="store_true")
    modes.add_argument("--issue",action="store_true")
    parser.add_argument("--closure-path",required=True)
    parser.add_argument("--closure-sha256",required=True)
    parser.add_argument("--closure-review-path",required=True)
    parser.add_argument("--closure-review-sha256",required=True)
    args=parser.parse_args()
    try:
        result=validate_inputs(CAP,args.closure_path,args.closure_sha256,args.closure_review_path,args.closure_review_sha256)
        decision=result["decision"]
        raw=(json.dumps(decision,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
        decision_ref=ref(DECISION_REL,raw)
        if args.check_only:
            print(json.dumps({"status":"INSTALL_DECISION_INPUTS_VALID_ROOT_ISSUE_NOT_WRITTEN",
                "decision_ref_if_issued":decision_ref,"closure_ref":result["closure_ref"],
                "closure_review_ref":result["review_ref"],"canonical_writes_performed":False,
                "network_calls":False,"deployment_authorized":False,"campaign_admission":False},sort_keys=True)); return 0
        target=CAP/DECISION_REL
        target.parent.mkdir(parents=True,exist_ok=True)
        flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
        if hasattr(os,"O_NOFOLLOW"): flags|=os.O_NOFOLLOW
        fd=os.open(target,flags,0o600)
        with os.fdopen(fd,"wb") as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        dfd=os.open(target.parent,os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        print(json.dumps({"status":"ROOT_GRAPH_INSTALL_DECISION_ISSUED_INSTALLER_NOT_RUN",
            "decision_ref":decision_ref,"closure_ref":result["closure_ref"],
            "closure_review_ref":result["review_ref"],"canonical_writes_performed":False,
            "network_calls":False,"deployment_authorized":False,"campaign_admission":False},sort_keys=True)); return 0
    except (Refusal,OSError,ValueError,KeyError,TypeError) as exc:
        print(json.dumps({"status":"REFUSED","reason":str(exc),"decision_written":False,
            "canonical_writes_performed":False,"network_calls":False},sort_keys=True))
        return 2
if __name__=="__main__": raise SystemExit(main())
