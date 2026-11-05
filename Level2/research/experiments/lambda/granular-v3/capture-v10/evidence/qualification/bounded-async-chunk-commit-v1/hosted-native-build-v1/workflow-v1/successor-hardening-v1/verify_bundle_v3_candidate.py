#!/usr/bin/env python3
"""Offline provenance checks and safe extraction for the hosted native build candidate."""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, stat, tarfile
from pathlib import Path, PurePosixPath
CONTROL_ROOT=Path(__file__).resolve().parent.parent
SOURCE_POLICY_SHA256="3bdbb60f62288fe6ec878cabfb6dcaf85f92c68b1d9cc80063f2feab09dfb48d"

class BundleError(RuntimeError):
    pass

def sha_file(path):
    h=hashlib.sha256(); size=0
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block); size+=len(block)
    return h.hexdigest(),size

def read_bounded_json(path,expected_sha256,limit=2*1024*1024):
    p=Path(path); before=p.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_size>limit:
        raise BundleError("JSON_FILE_TYPE_OR_SIZE")
    fd=os.open(p,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
    try:
        opened=os.fstat(fd)
        ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns)
        if ident(before)!=ident(opened): raise BundleError("JSON_CHANGED_BEFORE_READ")
        chunks=[]; total=0
        while True:
            b=os.read(fd,min(1024*1024,limit-total+1))
            if not b: break
            total+=len(b)
            if total>limit: raise BundleError("JSON_SIZE_LIMIT")
            chunks.append(b)
        after_fd=os.fstat(fd); after_path=p.lstat()
        if ident(opened)!=ident(after_fd) or ident(opened)!=ident(after_path) or total!=opened.st_size:
            raise BundleError("JSON_CHANGED_DURING_READ")
    finally:
        os.close(fd)
    raw=b"".join(chunks); digest=hashlib.sha256(raw).hexdigest()
    if digest!=expected_sha256: raise BundleError("JSON_SHA256_MISMATCH")
    try: value=json.loads(raw)
    except Exception as exc: raise BundleError("JSON_INVALID") from exc
    if not isinstance(value,dict): raise BundleError("JSON_OBJECT_REQUIRED")
    return value,raw

WORKFLOW_INPUTS_SHA256="2db8606ff32e520f7dae1df7fb48f0013dbec564ada8633b2d25208346578cd3"

def validate_source_authority(inputs_path,review_path,audit_path):
    inputs,iraw=read_bounded_json(inputs_path,WORKFLOW_INPUTS_SHA256)
    if inputs.get("schema")!="hosted-native-build-workflow-inputs-v2": raise BundleError("WORKFLOW_INPUTS_SCHEMA")
    src=inputs["source"]
    review,_=read_bounded_json(review_path,src["root_input_review_sha256"])
    audit,_=read_bounded_json(audit_path,src["independent_remote_audit_sha256"])
    archive=src["source_archive"]
    checks={
      "review_schema":review.get("schema")=="hosted-native-build-source-input-review-v2",
      "review_status":review.get("status")=="ROOT_APPROVED_HOSTED_NATIVE_BUILD_INPUTS",
      "audit_status":audit.get("status")=="FULL_REMOTE_ARCHIVE_AND_ALL_SOURCE_MEMBER_BYTES_VERIFIED",
      "candidate_manifest":review.get("candidate_manifest_sha256")==src["candidate_manifest_sha256"]==audit.get("source_manifest_sha256"),
      "freeze":review.get("base_freeze_sha256")==src["base_freeze_sha256"]==audit.get("base_freeze_sha256"),
      "audit_link":review.get("independent_remote_audit_sha256")==src["independent_remote_audit_sha256"],
      "member_count":review.get("path_count")==src["expected_members"]==audit.get("verified_source_members"),
      "source_bytes":review.get("path_bytes")==src["expected_source_bytes"]==audit.get("verified_source_bytes"),
      "bucket":audit.get("bucket")==archive["bucket"],"key":audit.get("key")==archive["key"],
      "etag":audit.get("etag")==archive["etag"],"version":audit.get("version_id")==archive["version_id"],
      "compressed_bytes":audit.get("compressed_bytes_read")==archive["bytes"],
      "compressed_sha":audit.get("compressed_sha256")==archive["sha256"],
      "non_admission":audit.get("campaign_admission") is False and audit.get("lambda_invoked") is False}
    if not all(checks.values()): raise BundleError("SOURCE_AUTHORITY_MISMATCH:"+",".join(sorted(k for k,v in checks.items() if not v)))
    return inputs

def validate_get_response(response_path,obj):
    response,_=read_bounded_json(response_path,sha_file(response_path)[0],128*1024)
    if response.get("ETag")!=obj["etag"]: raise BundleError("GET_ETAG_MISMATCH")
    if response.get("ContentLength")!=obj["bytes"]: raise BundleError("GET_LENGTH_MISMATCH")
    if response.get("VersionId")!=obj.get("version_id"): raise BundleError("GET_VERSION_MISMATCH")

def _safe_path(name):
    if not isinstance(name,str) or "\\" in name: raise BundleError("ARCHIVE_PATH_UNSAFE")
    p=PurePosixPath(name)
    if p.is_absolute() or not p.parts or any(x in ("",".","..") for x in p.parts): raise BundleError("ARCHIVE_PATH_UNSAFE")
    return p

def _check_rows(rows,prefix,raw_limit,require_sorted=True):
    if not isinstance(rows,list) or len(rows)>50000: raise BundleError("ARCHIVE_ROW_COUNT")
    names=[]; total=0
    for row in rows:
        if not isinstance(row,dict): raise BundleError("ARCHIVE_ROW_SCHEMA")
        rel=row.get("path"); _safe_path(rel)
        n=row.get("bytes"); mode=row.get("mode"); sha=row.get("sha256")
        if type(n) is not int or n<0 or type(mode) is not int or mode & ~0o777: raise BundleError("ARCHIVE_ROW_METADATA")
        if not isinstance(sha,str) or len(sha)!=64 or any(c not in "0123456789abcdef" for c in sha): raise BundleError("ARCHIVE_ROW_SHA")
        total+=n
        if total>raw_limit: raise BundleError("ARCHIVE_RAW_LIMIT")
        names.append((prefix+"/" if prefix else "")+rel)
    if len(names)!=len(set(names)) or (require_sorted and names!=sorted(names)): raise BundleError("ARCHIVE_ROW_ORDER_OR_DUPLICATE")
    return total,names

def _write_member(source,target,n,sha,mode):
    fd=os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),mode)
    h=hashlib.sha256(); done=0
    try:
        os.fchmod(fd,mode)
        while done<n:
            b=source.read(min(1024*1024,n-done))
            if not b: raise BundleError("ARCHIVE_MEMBER_TRUNCATED")
            h.update(b); view=memoryview(b)
            while view:
                used=os.write(fd,view)
                if used<=0: raise BundleError("ARCHIVE_WRITE_FAILED")
                view=view[used:]
            done+=len(b)
        if source.read(1): raise BundleError("ARCHIVE_MEMBER_OVERSIZE")
        os.fsync(fd)
    finally: os.close(fd)
    if h.hexdigest()!=sha: raise BundleError("ARCHIVE_MEMBER_SHA_MISMATCH")
    return done

def _extract(archive,dest,rows,prefix,raw_limit,embedded_manifest=None,require_sorted=True):
    dest=Path(dest)
    if dest.exists() or dest.is_symlink(): raise BundleError("DESTINATION_EXISTS")
    dest.mkdir(mode=0o700)
    total,names=_check_rows(rows,prefix,raw_limit,require_sorted=require_sorted); verified=[]
    with tarfile.open(archive,mode="r|gz") as tar:
        if embedded_manifest is not None:
            m=tar.next()
            if m is None or m.name!=embedded_manifest["name"] or not m.isreg() or m.size>8*1024*1024:
                raise BundleError("EMBEDDED_MANIFEST_NOT_FIRST_REGULAR")
            f=tar.extractfile(m); raw=f.read(m.size+1) if f else b""
            if len(raw)!=m.size or hashlib.sha256(raw).hexdigest()!=embedded_manifest["sha256"]:
                raise BundleError("EMBEDDED_MANIFEST_SHA")
            verified.append({"path":m.name,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
        for name,row in zip(names,rows):
            member=tar.next()
            if member is None or member.name!=name or not member.isreg() or member.issym() or member.islnk():
                raise BundleError("ARCHIVE_MEMBER_SET_OR_TYPE")
            if member.size!=row["bytes"] or stat.S_IMODE(member.mode)!=row["mode"]:
                raise BundleError("ARCHIVE_MEMBER_METADATA")
            parts=PurePosixPath(row["path"]).parts; parent=dest
            for part in parts[:-1]:
                parent=parent/part
                if parent.exists() or parent.is_symlink():
                    if parent.is_symlink() or not parent.is_dir(): raise BundleError("EXTRACTION_PARENT_UNSAFE")
                else: parent.mkdir(mode=0o755)
            target=parent/parts[-1]; body=tar.extractfile(member)
            if body is None: raise BundleError("ARCHIVE_MEMBER_BODY_MISSING")
            _write_member(body,target,row["bytes"],row["sha256"],row["mode"])
            verified.append({"path":row["path"],"bytes":row["bytes"],"sha256":row["sha256"]})
        if tar.next() is not None: raise BundleError("ARCHIVE_EXTRA_MEMBER")
        # Consume gzip to EOF so CRC/trailer failures surface.
        trailing=0
        while True:
            block=tar.fileobj.read(1024*1024)
            if not block: break
            trailing+=len(block)
            if trailing>10240 or any(block): raise BundleError("ARCHIVE_NONZERO_OR_EXCESS_PADDING")
    return {"destination":str(dest),"member_count":len(rows),"raw_bytes":total,"members":verified}

def load_pinned_source_policy(policy_path=None):
    policy_path=Path(policy_path) if policy_path is not None else CONTROL_ROOT/"source_closure_v2_policy.py"
    if policy_path.is_symlink() or not policy_path.is_file() or policy_path.stat().st_size>128*1024:raise BundleError("SOURCE_POLICY_FILE")
    raw=policy_path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=SOURCE_POLICY_SHA256:raise BundleError("SOURCE_POLICY_SHA")
    import types
    policy=types.ModuleType("verified_source_closure_v2_policy");policy.__file__=str(policy_path)
    exec(compile(raw,str(policy_path),"exec"),policy.__dict__)
    return policy

def extract_source_bundle(archive,dest,obj,manifest_sha):
    digest,size=sha_file(archive)
    if (digest,size)!=(obj["sha256"],obj["bytes"]): raise BundleError("SOURCE_ARCHIVE_IDENTITY")
    with tarfile.open(archive,mode="r:gz") as tar:
        first=tar.next()
        if first is None or first.name!="source-manifest.json" or not first.isreg() or first.size>8*1024*1024:
            raise BundleError("SOURCE_MANIFEST_HEADER")
        f=tar.extractfile(first); raw=f.read(first.size+1) if f else b""
    if hashlib.sha256(raw).hexdigest()!=manifest_sha: raise BundleError("SOURCE_MANIFEST_BINDING")
    manifest=json.loads(raw)
    if manifest.get("schema")!="hosted-native-build-source-candidate-v2": raise BundleError("SOURCE_MANIFEST_SCHEMA")
    members=manifest.get("members",[])
    if manifest.get("path_count")!=len(members) or manifest.get("path_bytes")!=sum(r["bytes"] for r in members):
        raise BundleError("SOURCE_MANIFEST_COUNTS")
    result=_extract(archive,dest,members,"tree",512*1024*1024,{"name":"source-manifest.json","sha256":manifest_sha})
    policy=load_pinned_source_policy()
    coverage=policy.checksum_coverage(members,lambda rel:(Path(dest)/rel).read_bytes())
    if coverage!=manifest.get("vendor_checksum_coverage"):raise BundleError("ARCHIVED_CARGO_CHECKSUM_COVERAGE")
    result["vendor_checksum_coverage"]=coverage
    return result

def extract_test_supplement(archive,dest,manifest):
    if manifest.get("schema")!="hosted-native-test-source-supplement-v1" or manifest.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE":
        raise BundleError("TEST_SUPPLEMENT_NOT_APPROVED")
    rows=manifest.get("members",[])
    fixed=("tests/execute_result_allocator_ownership.rs","tests/rust_instrumentation_fixture.rs","python/trace_reader.py")
    if tuple(r.get("path") for r in rows)!=fixed or manifest.get("member_count")!=3 or manifest.get("source_bytes")!=sum(r["bytes"] for r in rows):
        raise BundleError("TEST_SUPPLEMENT_FILESET")
    return _extract(archive,dest,rows,"tree",1024*1024,{"name":"test-supplement-manifest.json","sha256":manifest["_embedded_manifest_sha256"]},require_sorted=False)

def validate_supplement(inputs,manifest_path,review_path,proof_path,archive,get_response,dest):
    s=inputs["native_test_supplement"]
    manifest,manifest_raw=read_bounded_json(manifest_path,s["manifest_sha256"])
    review,review_raw=read_bounded_json(review_path,s["review_sha256"],128*1024)
    proof,_=read_bounded_json(proof_path,s["remote_proof_sha256"])
    if proof.get("status")!="ALL_THREE_SUPPLEMENT_OBJECTS_FULL_READBACK_VERIFIED": raise BundleError("TEST_REMOTE_PROOF_STATUS")
    obj=next((x for x in proof.get("objects",[]) if x.get("name")=="native-test-supplement.tar.gz"),None)
    identity_keys=("bucket","key","bytes","sha256","etag","version_id")
    if not isinstance(obj,dict) or {k:obj.get(k) for k in identity_keys}!={k:s["archive"].get(k) for k in identity_keys}: raise BundleError("TEST_REMOTE_OBJECT_BINDING")
    proof_rows=proof.get("objects",[])
    manifest_name=Path(s["manifest_path"]).name; review_name=Path(s["review_path"]).name
    expected_names={"native-test-supplement.tar.gz",manifest_name,review_name}
    if len(proof_rows)!=3 or {r.get("name") for r in proof_rows}!=expected_names:raise BundleError("TEST_REMOTE_PROOF_OBJECT_SET")
    if any(r.get("status")!="FULL_GET_BYTES_VERIFIED" for r in proof_rows):raise BundleError("TEST_REMOTE_OBJECT_NOT_FULLY_VERIFIED")
    namespace=s["archive"]["key"].rsplit("/",2)[0]
    for name,raw,want in ((manifest_name,manifest_raw,s["manifest_sha256"]),(review_name,review_raw,s["review_sha256"])):
        row=next(r for r in proof_rows if r.get("name")==name)
        if row.get("sha256")!=want or row.get("bytes")!=len(raw) or row.get("bucket")!=s["archive"]["bucket"] or row.get("key")!=namespace+"/"+want+"/"+name or not row.get("etag"):
            raise BundleError("TEST_REMOTE_LOCAL_JSON_BINDING:"+name)
    if review.get("schema")!="hosted-native-test-source-supplement-review-v1" or review.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE" or review.get("supplement_sha256")!=s["manifest_sha256"] or review.get("candidate_manifest_sha256")!=inputs["source"]["candidate_manifest_sha256"] or review.get("members")!=manifest.get("members") or review.get("member_count")!=manifest.get("member_count") or review.get("source_bytes")!=manifest.get("source_bytes"):
        raise BundleError("TEST_REVIEW_BINDING")
    if manifest.get("candidate_manifest_sha256")!=inputs["source"]["candidate_manifest_sha256"]:
        raise BundleError("TEST_MANIFEST_SOURCE_BINDING")
    if manifest.get("base_freeze_sha256")!=inputs["source"]["base_freeze_sha256"] or manifest.get("member_count")!=s["member_count"] or manifest.get("source_bytes")!=s["source_bytes"]:
        raise BundleError("TEST_MANIFEST_COUNTS_OR_BASE")
    validate_get_response(get_response,s["archive"])
    digest,size=sha_file(archive)
    if (digest,size)!=(s["archive"]["sha256"],s["archive"]["bytes"]): raise BundleError("TEST_ARCHIVE_IDENTITY")
    # Carry the exact reviewed embedded-manifest bytes into extraction without reopening an unpinned path.
    manifest["_embedded_manifest_sha256"]=hashlib.sha256(manifest_raw).hexdigest()
    return extract_test_supplement(archive,dest,manifest)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs",type=Path,required=True); ap.add_argument("--source-review",type=Path,required=True)
    ap.add_argument("--source-audit",type=Path,required=True); ap.add_argument("--source-response",type=Path,required=True)
    ap.add_argument("--source-archive",type=Path,required=True); ap.add_argument("--source-destination",type=Path,required=True)
    ap.add_argument("--test-mode",action="store_true"); ap.add_argument("--test-manifest",type=Path)
    ap.add_argument("--test-review",type=Path); ap.add_argument("--test-proof",type=Path)
    ap.add_argument("--test-response",type=Path); ap.add_argument("--test-archive",type=Path); ap.add_argument("--test-destination",type=Path)
    ap.add_argument("--receipt",type=Path,required=True); args=ap.parse_args()
    inputs=validate_source_authority(args.inputs,args.source_review,args.source_audit)
    src=inputs["source"]; obj=src["source_archive"]
    validate_get_response(args.source_response,obj)
    extracted=extract_source_bundle(args.source_archive,args.source_destination,obj,src["candidate_manifest_sha256"])
    result={"schema":"hosted-native-build-input-verification-v1","status":"SOURCE_ARCHIVE_SAFE_EXTRACTED_NOT_BUILD_ADMITTED",
      "source_input_review_sha256":src["root_input_review_sha256"],"independent_remote_audit_sha256":src["independent_remote_audit_sha256"],
      "source_manifest_sha256":src["candidate_manifest_sha256"],"source_archive":obj,"source_extraction":extracted,
      "lambda_invoked":False,"campaign_admission":False}
    if args.test_mode:
        supp=inputs["native_test_supplement"]
        extra=validate_supplement(inputs,args.test_manifest,args.test_review,args.test_proof,args.test_archive,args.test_response,args.test_destination)
        result["test_supplement"]={"manifest_sha256":supp["manifest_sha256"],"review_sha256":supp["review_sha256"],
           "remote_proof_sha256":supp["remote_proof_sha256"],"archive":supp["archive"],"extraction":extra}
        result["status"]="SOURCE_AND_TEST_SUPPLEMENT_SAFE_EXTRACTED_NOT_BUILD_ADMITTED"
    p=Path(args.receipt); p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(result["status"])
    return 0

if __name__=="__main__":
    try: raise SystemExit(main())
    except BundleError as exc:
        print("verify_bundle:",str(exc),file=__import__("sys").stderr); raise SystemExit(2)
