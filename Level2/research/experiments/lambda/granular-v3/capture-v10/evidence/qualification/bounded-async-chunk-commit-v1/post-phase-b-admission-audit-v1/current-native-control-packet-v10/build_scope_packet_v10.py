#!/usr/bin/env python3
"""Build and locally audit the deterministic historical meeting control packet v10."""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, pathlib, shutil, stat, tarfile, tempfile
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[5]
HERE = pathlib.Path(__file__).resolve().parent
PLAN_PATH = HERE / "packet-plan-v10.json"
FLOOR = 48 * 1024**3


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_regular(root: pathlib.Path, name: str) -> pathlib.Path:
    if not isinstance(name, str) or not name or "\\" in name:
        raise ValueError("UNSAFE_MEMBER_PATH")
    parts = name.split("/")
    if name.startswith("/") or any(part in ("", ".", "..") or part.casefold() in ("reserve", "sealed", "sealed-reserve") for part in parts):
        raise ValueError("UNSAFE_MEMBER_PATH")
    root = root.resolve(strict=True)
    path = root
    for part in parts:
        path = path / part
        if stat.S_ISLNK(path.lstat().st_mode):
            raise ValueError("SYMLINK_MEMBER_PATH")
    if not path.resolve(strict=True).is_relative_to(root) or not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
        raise ValueError("MEMBER_NOT_REGULAR_OR_ESCAPES_ROOT")
    return path


def stamp(st: os.stat_result) -> tuple[int, int, int, int, int]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode)


def collect_rows(root: pathlib.Path, names: list[str], max_raw: int) -> tuple[list[dict[str, Any]], dict[str, tuple[int, int, int, int, int]]]:
    if not names or names != sorted(names) or len(names) != len(set(names)):
        raise ValueError("FIXED_MEMBER_LIST_ORDER_OR_DUPLICATE")
    rows, stamps = [], {}
    total = 0
    for name in names:
        path = safe_regular(root, name)
        before = path.stat(follow_symlinks=False)
        total += before.st_size
        if before.st_size > max_raw or total > max_raw:
            raise ValueError("RAW_PACKET_CAP_EXCEEDED")
        data = path.read_bytes()
        if stamp(before) != stamp(path.stat(follow_symlinks=False)) or len(data) != before.st_size:
            raise ValueError("SOURCE_CHANGED_WHILE_HASHING")
        rows.append({"path": name, "bytes": len(data), "mode": stat.S_IMODE(before.st_mode), "sha256": sha(data)})
        stamps[name] = stamp(before)
    return rows, stamps


def stable_bytes(root: pathlib.Path, row: dict[str, Any], stamps: dict[str, tuple[int, int, int, int, int]]) -> bytes:
    path = safe_regular(root, row["path"])
    before = path.stat(follow_symlinks=False)
    if stamp(before) != stamps[row["path"]]:
        raise ValueError("SOURCE_CHANGED_BEFORE_ARCHIVE")
    data = path.read_bytes()
    if stamp(path.stat(follow_symlinks=False)) != stamps[row["path"]] or len(data) != row["bytes"] or sha(data) != row["sha256"]:
        raise ValueError("SOURCE_CHANGED_DURING_ARCHIVE")
    return data


def make_manifest(rows: list[dict[str, Any]], role: str = "meeting-example-v5 scope-correction supplement") -> bytes:
    value = {"schema":"current-native-control-packet-manifest-v10","status":"FROZEN_LOCAL_CONTROL_MEMBERS","root_relative":True,"package_role":role,"files":rows,"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows)}
    return (json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()


def make_archive(root: pathlib.Path, rows: list[dict[str, Any]], stamps: dict[str, tuple[int, int, int, int, int]], manifest_raw: bytes) -> bytes:
    output=io.BytesIO()
    with gzip.GzipFile(fileobj=output,mode="wb",filename="",mtime=0,compresslevel=9) as gz:
        with tarfile.open(fileobj=gz,mode="w|") as tf:
            entries=[("manifest-v10.json",manifest_raw,0o644)]
            entries.extend(("payload/"+r["path"],stable_bytes(root,r,stamps),r["mode"]) for r in rows)
            for name,data,mode in entries:
                info=tarfile.TarInfo(name); info.size=len(data); info.mode=mode
                info.uid=info.gid=0; info.uname=info.gname=""; info.mtime=0
                tf.addfile(info,io.BytesIO(data))
    return output.getvalue()


def verify_archive(archive: bytes, rows: list[dict[str, Any]], manifest_raw: bytes, max_member: int) -> dict[str, Any]:
    expected={r["path"]:r for r in rows}
    names_expected={"manifest-v10.json"}|{"payload/"+r["path"] for r in rows}
    audited=[]
    with tarfile.open(fileobj=io.BytesIO(archive),mode="r:gz") as tf:
        members=tf.getmembers(); names=[m.name for m in members]
        if len(names)!=len(names_expected) or len(set(names))!=len(names) or set(names)!=names_expected:
            raise ValueError("ARCHIVE_MEMBER_SET_MISMATCH")
        for m in members:
            if not m.isfile() or m.size>max_member or m.uid!=0 or m.gid!=0 or m.mtime!=0:
                raise ValueError("ARCHIVE_MEMBER_TYPE_OR_METADATA")
            f=tf.extractfile(m)
            if f is None: raise ValueError("ARCHIVE_MEMBER_UNREADABLE")
            data=f.read(m.size+1)
            if len(data)!=m.size: raise ValueError("ARCHIVE_MEMBER_SIZE_MISMATCH")
            if m.name=="manifest-v10.json":
                if data!=manifest_raw or m.mode!=0o644: raise ValueError("EMBEDDED_MANIFEST_MISMATCH")
            else:
                row=expected.get(m.name.removeprefix("payload/"))
                if row is None or len(data)!=row["bytes"] or sha(data)!=row["sha256"] or m.mode!=row["mode"]:
                    raise ValueError("ARCHIVE_MEMBER_CONTENT_MISMATCH")
            audited.append({"path":m.name,"bytes":len(data),"mode":m.mode,"sha256":sha(data)})
    return {"schema":"current-native-control-packet-local-audit-v10","status":"ALL_MEMBERS_VERIFIED","member_count":len(audited),"raw_bytes":sum(r["bytes"] for r in audited),"archive_bytes":len(archive),"archive_sha256":sha(archive),"manifest_sha256":sha(manifest_raw),"members":audited}


def write_atomic(path: pathlib.Path, data: bytes) -> None:
    fd,tmp=tempfile.mkstemp(prefix=".v10-packet-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
        dfd=os.open(path.parent,os.O_RDONLY)
        try: os.fsync(dfd)
        finally: os.close(dfd)
    except BaseException:
        try: os.unlink(tmp)
        except FileNotFoundError: pass
        raise


def build_packet(root: pathlib.Path, outdir: pathlib.Path, names: list[str], max_raw: int, max_gzip: int, max_member: int, min_free: int=FLOOR) -> dict[str, Any]:
    if shutil.disk_usage(root).free<min_free: raise ValueError("FREE_SPACE_RESERVATION_BELOW_48_GIB")
    rows,stamps=collect_rows(root,names,max_raw)
    manifest=make_manifest(rows)
    if len(manifest)>2*1024**2: raise ValueError("MANIFEST_CAP_EXCEEDED")
    archive=make_archive(root,rows,stamps,manifest)
    if len(archive)>100*1024: raise ValueError("V10_SCOPE_PACKET_EXCEEDS_100_KIB")
    if len(archive)>max_gzip: raise ValueError("GZIP_PACKET_CAP_EXCEEDED")
    audit=verify_archive(archive,rows,manifest,max_member)
    audit_raw=(json.dumps(audit,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
    outputs={"manifest":outdir/"manifest-v10.json","archive":outdir/"control-packet-v10.tar.gz","local_member_audit":outdir/"local-member-audit-v10.json","descriptor":outdir/"packet-descriptor-v10.json"}
    if any(p.exists() for p in outputs.values()): raise ValueError("REFUSE_OVERWRITE_EXISTING_OUTPUT")
    desc={"schema":"current-native-control-packet-descriptor-v10","status":"FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","manifest":{"path":outputs["manifest"].relative_to(root).as_posix(),"bytes":len(manifest),"sha256":sha(manifest)},"archive":{"path":outputs["archive"].relative_to(root).as_posix(),"bytes":len(archive),"sha256":sha(archive)},"local_member_audit":{"path":outputs["local_member_audit"].relative_to(root).as_posix(),"bytes":len(audit_raw),"sha256":sha(audit_raw)},"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows),"authority_members_pending_upload_review":0}
    desc_raw=(json.dumps(desc,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
    if shutil.disk_usage(root).free<min_free: raise ValueError("FREE_SPACE_RESERVATION_LOST_BEFORE_PUBLISH")
    for key,data in (("manifest",manifest),("archive",archive),("local_member_audit",audit_raw),("descriptor",desc_raw)):
        write_atomic(outputs[key],data)
    return {"status":desc["status"],"member_count":len(rows),"raw_bytes":desc["raw_bytes"],"archive_bytes":len(archive),"archive_sha256":sha(archive),"manifest_sha256":sha(manifest),"local_member_audit_sha256":sha(audit_raw),"descriptor_sha256":sha(desc_raw),"outputs":{k:{"path":p.relative_to(root).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p.read_bytes())} for k,p in outputs.items()}}


def validate_scope_bindings(root: pathlib.Path, plan: dict[str, Any]) -> dict[str, Any]:
    bindings=plan["scope_bindings"]
    names=set(plan["files"])
    def pinned(ref: dict[str, Any], error: str) -> bytes:
        path=ref["path"]
        if path not in names: raise ValueError(error+":NOT_IN_PACKET")
        data=safe_regular(root,path).read_bytes()
        if len(data)!=ref["bytes"] or sha(data)!=ref["sha256"]: raise ValueError(error+":PIN_MISMATCH")
        return data
    accepted=json.loads(pinned(bindings["root_acceptance"],"ROOT_ACCEPTANCE"))
    if accepted.get("status")!="V5_SCOPE_CORRECTION_ROOT_ACCEPTED_NOT_ADMISSION" or accepted.get("lambda_invoked") is not False: raise ValueError("ROOT_ACCEPTANCE_STATUS")
    accepted_files=accepted.get("files",{})
    for name,ref in bindings["accepted_v5_files"].items():
        pinned(ref,"ACCEPTED_V5_FILE:"+name)
        if accepted_files.get(name)!=ref["sha256"]: raise ValueError("ACCEPTED_V5_FILE_PIN:"+name)
    pinned(bindings["regression_source"],"REGRESSION_SOURCE")
    root_terminal=json.loads(pinned(bindings["root_acceptance_terminal"],"ROOT_ACCEPTANCE_TERMINAL"))
    if root_terminal.get("status")!="SUCCEEDED" or root_terminal.get("action_id")!="7fe063bafdf64d108e6afc21574bd6a9": raise ValueError("ROOT_ACCEPTANCE_TERMINAL_STATUS")
    test_terminals=[]
    for ref in bindings["regression_receipts"]:
        terminal=json.loads(pinned(ref,"REGRESSION_RECEIPT"))
        if terminal.get("status")!="SUCCEEDED" or terminal.get("exit_code")!=0: raise ValueError("REGRESSION_RECEIPT_STATUS")
        test_terminals.append(terminal)
    v5=json.loads(pinned(bindings["accepted_v5_files"]["meeting-example-v5.json"],"V5_JSON"))
    current=v5["current_hosted_local_mock"]
    diag_ref=current["diagnostic"]
    diag=json.loads(pinned({"path":diag_ref["path"],"bytes":diag_ref["bytes"],"sha256":diag_ref["sha256"]},"DIAGNOSTIC"))
    if current.get("offline_diagnostic_process_effects")!=diag.get("external_effects"): raise ValueError("DIAGNOSTIC_ATTRIBUTION")
    execution_ref=bindings["execution"]
    execution=json.loads(pinned(execution_ref,"EXECUTION"))
    for key,value in {"lambda_invoked":False,"query_launch_attempted":True,"query_started":True,"query_success":True,"status":"ACTUAL_BOOTSTRAP_FULL_TRACE_FIXTURE_SUCCEEDED_NOT_ADMISSION","campaign_admission":False}.items():
        if execution.get(key)!=value: raise ValueError("EXECUTION_FACT:"+key)
    proof=json.loads(pinned(bindings["s3_full_readback_proof"],"S3_FULL_READBACK_PROOF"))
    artifact=current["artifact"]
    if proof.get("status")!="FULL_REMOTE_RAW_ARTIFACT_VERIFIED" or proof.get("full_get")!={"bytes":artifact["bytes"],"sha256":artifact["sha256"]} or proof.get("put_performed") is not True: raise ValueError("S3_FULL_READBACK_PROOF")
    source_roles={r["role"]:r for r in v5["scope_provenance"]["source_refs"]}
    if len(source_roles)!=7: raise ValueError("SOURCE_ROLE_COUNT")
    for ref in source_roles.values():
        if ref["path"] not in names: raise ValueError("SOURCE_PROOF_NOT_PACKAGED:"+ref["role"])
        body=safe_regular(root,ref["path"]).read_bytes()
        if len(body)!=ref["bytes"] or sha(body)!=ref["sha256"]: raise ValueError("SOURCE_PROOF_PIN:"+ref["role"])
    v9_desc=json.loads(pinned(bindings["v9_descriptor"],"V9_DESCRIPTOR"))
    v9_remote=json.loads(pinned(bindings["v9_full_readback"],"V9_FULL_READBACK"))
    v9_manifest=json.loads(pinned(bindings["v9_manifest"],"V9_MANIFEST"))
    v9_audit=json.loads(pinned(bindings["v9_local_audit"],"V9_LOCAL_AUDIT"))
    if v9_desc.get("schema")!="current-native-control-packet-descriptor-v9" or v9_remote.get("status")!="FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED": raise ValueError("V9_PACKET_STATUS")
    if v9_remote.get("full_get")!={"bytes":v9_desc.get("archive",{}).get("bytes"),"sha256":v9_desc.get("archive",{}).get("sha256")} or v9_remote.get("manifest_sha256")!=v9_desc.get("manifest",{}).get("sha256"): raise ValueError("V9_REMOTE_DESCRIPTOR_BINDING")
    if v9_manifest.get("member_count")!=v9_desc.get("member_count") or v9_audit.get("archive_sha256")!=v9_desc.get("archive",{}).get("sha256"): raise ValueError("V9_LOCAL_PACKET_BINDING")
    return {"status":"V10_SCOPE_BINDINGS_VERIFIED","accepted_v5":True,"root_acceptance":True,"regression_receipts":len(test_terminals),"source_refs_verified":len(source_roles),"v9_remote_packet_verified":True}

def main() -> None:
    ap=argparse.ArgumentParser(); ap.add_argument("--prepare",action="store_true"); args=ap.parse_args()
    if not args.prepare: raise SystemExit("use --prepare")
    plan=json.loads(PLAN_PATH.read_bytes())
    if plan.get("schema")!="historical-meeting-scope-correction-packet-plan-v10" or plan.get("status")!="FIXED_BOUNDED_LOCAL_PACKET_NO_CLOUD_ACTION": raise ValueError("PLAN_SCHEMA_OR_STATUS")
    validate_scope_bindings(ROOT,plan)
    lim=plan["limits"]
    if lim!={"max_source_raw_bytes":4194304,"max_compressed_bytes":2097152,"max_member_bytes":4194304,"minimum_free_bytes":FLOOR}: raise ValueError("PLAN_LIMIT_DRIFT")
    for ref in plan["historical_full_readback_refs"]:
        data=(ROOT/ref["descriptor_path"]).read_bytes()
        if len(data)!=ref["descriptor_bytes"] or sha(data)!=ref["descriptor_sha256"]: raise ValueError("HISTORICAL_READBACK_DESCRIPTOR_DRIFT")
        remote=json.loads(data)
        if (remote.get("status"),remote.get("bucket"),remote.get("key"))!=(ref["status"],ref["bucket"],ref["key"]): raise ValueError("HISTORICAL_READBACK_IDENTITY_DRIFT")
        if remote.get("full_get")!={"bytes":ref["full_get_bytes"],"sha256":ref["full_get_sha256"]}: raise ValueError("HISTORICAL_READBACK_BODY_IDENTITY_DRIFT")
    result=build_packet(ROOT,HERE,plan["files"],lim["max_source_raw_bytes"],lim["max_compressed_bytes"],lim["max_member_bytes"],lim["minimum_free_bytes"])
    print(json.dumps({**result,"scope_bindings":validate_scope_bindings(ROOT,plan)},sort_keys=True,separators=(",",":")))


if __name__=="__main__": main()
