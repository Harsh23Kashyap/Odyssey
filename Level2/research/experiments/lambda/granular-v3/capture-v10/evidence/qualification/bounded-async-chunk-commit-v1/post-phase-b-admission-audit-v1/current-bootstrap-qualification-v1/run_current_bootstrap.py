#!/usr/bin/env python3
"""Bounded preflight for the current-native AL2023 full-bootstrap fixture.

Execution requires the exact independently reviewed dependency closure and isolated Docker adapter.
"""
import argparse, hashlib, json, pathlib, shutil, stat, sys

HERE = pathlib.Path(__file__).resolve().parent
MANIFEST = HERE / "candidate-inputs-v1.json"

def sha(path):
    h=hashlib.sha256(); n=0
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):
            h.update(b); n+=len(b)
    return h.hexdigest(),n

def pin(path, row):
    if path.is_symlink() or not path.is_file(): raise ValueError("PINNED_INPUT_NOT_REGULAR")
    d,n=sha(path)
    if d!=row["sha256"] or n!=row["bytes"]: raise ValueError("PINNED_INPUT_IDENTITY_MISMATCH")

def safe(path):
    p=pathlib.PurePosixPath(path)
    if not path or p.is_absolute() or ".." in p.parts or "\\" in path: raise ValueError("UNSAFE_PATH")
    return p

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--stage-root",type=pathlib.Path,required=True)
    ap.add_argument("--source-root",type=pathlib.Path,required=True)
    ap.add_argument("--root-review",type=pathlib.Path)
    ap.add_argument("--execute",action="store_true")
    a=ap.parse_args()
    doc=json.loads(MANIFEST.read_text())
    if doc.get("schema")!="current-native-bootstrap-inputs-v1" or doc.get("execution_allowed") is not False:
        raise SystemExit("CANDIDATE_MANIFEST_REFUSED")
    stage=a.stage_root.resolve(strict=True); source=a.source_root.resolve(strict=True)
    proof=json.loads((stage/"download-proof.json").read_text())
    rows=proof.get("objects")
    expected={x["filename"]:x for x in doc["input_objects"]}
    if not isinstance(rows,list) or len(rows)!=len(expected): raise SystemExit("DOWNLOAD_PROOF_SET_REFUSED")
    seen=set()
    for r in rows:
        name=r.get("filename")
        if name not in expected or name in seen: raise SystemExit("DOWNLOAD_PROOF_DUPLICATE_OR_UNKNOWN")
        p=expected[name]
        if any(r.get(k)!=p.get(k) for k in ("filename","bytes","sha256","key")) or r.get("expected_etag")!=p.get("etag"): raise SystemExit("DOWNLOAD_PROOF_BINDING_REFUSED")
        pin(stage/"incoming"/name,p); seen.add(name)
    if seen!=set(expected): raise SystemExit("DOWNLOAD_PROOF_INCOMPLETE")
    incoming=stage/"incoming"
    if {p.name for p in incoming.iterdir()}!=set(expected) or any(p.is_symlink() or not p.is_file() for p in incoming.iterdir()):
        raise SystemExit("INCOMING_DIRECTORY_MEMBER_SET_REFUSED")
    bundle=stage/"source-bundle"; bm=bundle/"selected-files.sha256.json"
    raw=bm.read_bytes()
    bsha=hashlib.sha256(raw).hexdigest()
    if bsha!=doc["source_freeze"]["source_bundle_expected_sha256"]: raise SystemExit("SOURCE_BUNDLE_MANIFEST_SHA_REFUSED")
    bdoc=json.loads(raw); files=bdoc.get("files")
    if not isinstance(files,list) or len(files)!=doc["source_freeze"]["source_bundle_file_count"]: raise SystemExit("SOURCE_BUNDLE_FILE_COUNT_REFUSED")
    total=0; declared=set()
    for row in files:
        rel=safe(row.get("path",""))
        if rel.as_posix() in declared: raise SystemExit("SOURCE_BUNDLE_DUPLICATE_MEMBER")
        declared.add(rel.as_posix()); path=bundle.joinpath(*rel.parts)
        pin(path,row); total+=row["bytes"]
    if total!=doc["source_freeze"]["source_bundle_bytes"]: raise SystemExit("SOURCE_BUNDLE_TOTAL_REFUSED")
    build=bundle/"build-identities/canonical-build-manifest.json"
    if sha(build)[0]!=doc["source_freeze"]["build_manifest_sha256"]: raise SystemExit("CURRENT_BUILD_MANIFEST_REFUSED")
    fixture=source/doc["fixture"]["template"]
    if sha(fixture)[0]!=doc["fixture"]["template_sha256"]: raise SystemExit("FIXTURE_TEMPLATE_DRIFT")
    runtime=source/doc["fixture"]["container_runtime_template"]
    if sha(runtime)[0]!=doc["fixture"]["container_runtime_sha256"]: raise SystemExit("CONTAINER_TEMPLATE_DRIFT")
    reference=source/doc["fixture"]["reference_path"]
    pin(reference,{"sha256":doc["fixture"]["reference_sha256"],"bytes":2153})
    result=stage/"results"
    result.mkdir(exist_ok=True)
    status={"schema":"current-native-bootstrap-preflight-v1","status":"PINNED_INPUTS_VERIFIED_NOT_EXECUTED","scope":"LOCAL_ACTUAL_BOOTSTRAP_FULL_TRACE_ONLY","lambda_invoked":False,"campaign_admission":False,"source_freeze_sha256":doc["source_freeze"]["sha256"],"source_bundle_manifest_sha256":bsha,"objects":{n:{"bytes":expected[n]["bytes"],"sha256":expected[n]["sha256"],"key":expected[n]["key"],"etag":expected[n]["etag"]} for n in sorted(expected)},"template_sha256":doc["fixture"]["template_sha256"],"container_runtime_sha256":doc["fixture"]["container_runtime_sha256"]}
    (result/"preflight.json").write_text(json.dumps(status,indent=2,sort_keys=True)+"\n")
    if a.execute:
        if not a.root_review: raise SystemExit("ROOT_REVIEW_REQUIRED")
        review=json.loads(a.root_review.read_text())
        manifest_sha=sha(MANIFEST)[0]; runner_sha=sha(pathlib.Path(__file__))[0]
        required={"schema":"current-native-bootstrap-execution-review-v1","status":"ROOT_APPROVED_CURRENT_NATIVE_BOOTSTRAP","execution_allowed":True,"scope":"LOCAL_ACTUAL_BOOTSTRAP_FULL_TRACE_ONLY","lambda_invoked":False,"campaign_admission":False,"candidate_manifest_sha256":manifest_sha,"runner_sha256":runner_sha,"source_bundle_manifest_sha256":bsha}
        if any(review.get(k)!=v for k,v in required.items()): raise SystemExit("ROOT_EXECUTION_REVIEW_BINDING_MISMATCH")
        required_runtime={str(HERE.relative_to(source)/name) for name in
          ("execute_fixture.py","stage_runtime_inputs.py","current-request-v1.json")}
        rows=review.get("files",[])
        if not required_runtime.issubset({row.get("path") for row in rows}):raise SystemExit("EXECUTION_DEPENDENCY_REVIEW_INCOMPLETE")
        for row in rows:
            rel=safe(row["path"]);target=source.joinpath(*rel.parts)
            parent=source
            for part in rel.parts:
                parent=parent/part
                if parent.is_symlink():raise SystemExit("EXECUTION_DEPENDENCY_SYMLINK")
            pin(target,row)
        from execute_fixture import execute
        outcome=execute(stage,source,doc,review)
        print(json.dumps({"status":outcome["status"],"campaign_admission":False,"lambda_invoked":False}))
        return 0
    print(json.dumps({"status":status["status"],"results":str(result),"runner_sha256":sha(pathlib.Path(__file__))[0]},sort_keys=True))
    return 0

if __name__=="__main__": raise SystemExit(main())
