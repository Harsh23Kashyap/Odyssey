#!/usr/bin/env python3
"""Build and locally audit the deterministic historical meeting control packet v9."""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, pathlib, shutil, stat, tarfile, tempfile
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[5]
HERE = pathlib.Path(__file__).resolve().parent
PLAN_PATH = HERE / "packet-plan-v9.json"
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


def make_manifest(rows: list[dict[str, Any]], role: str = "historical meeting evidence and Candidate B replay controls") -> bytes:
    value = {"schema":"current-native-control-packet-manifest-v9","status":"FROZEN_LOCAL_CONTROL_MEMBERS","root_relative":True,"package_role":role,"files":rows,"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows)}
    return (json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()


def make_archive(root: pathlib.Path, rows: list[dict[str, Any]], stamps: dict[str, tuple[int, int, int, int, int]], manifest_raw: bytes) -> bytes:
    output=io.BytesIO()
    with gzip.GzipFile(fileobj=output,mode="wb",filename="",mtime=0,compresslevel=9) as gz:
        with tarfile.open(fileobj=gz,mode="w|") as tf:
            entries=[("manifest-v9.json",manifest_raw,0o644)]
            entries.extend(("payload/"+r["path"],stable_bytes(root,r,stamps),r["mode"]) for r in rows)
            for name,data,mode in entries:
                info=tarfile.TarInfo(name); info.size=len(data); info.mode=mode
                info.uid=info.gid=0; info.uname=info.gname=""; info.mtime=0
                tf.addfile(info,io.BytesIO(data))
    return output.getvalue()


def verify_archive(archive: bytes, rows: list[dict[str, Any]], manifest_raw: bytes, max_member: int) -> dict[str, Any]:
    expected={r["path"]:r for r in rows}
    names_expected={"manifest-v9.json"}|{"payload/"+r["path"] for r in rows}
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
            if m.name=="manifest-v9.json":
                if data!=manifest_raw or m.mode!=0o644: raise ValueError("EMBEDDED_MANIFEST_MISMATCH")
            else:
                row=expected.get(m.name.removeprefix("payload/"))
                if row is None or len(data)!=row["bytes"] or sha(data)!=row["sha256"] or m.mode!=row["mode"]:
                    raise ValueError("ARCHIVE_MEMBER_CONTENT_MISMATCH")
            audited.append({"path":m.name,"bytes":len(data),"mode":m.mode,"sha256":sha(data)})
    return {"schema":"current-native-control-packet-local-audit-v9","status":"ALL_MEMBERS_VERIFIED","member_count":len(audited),"raw_bytes":sum(r["bytes"] for r in audited),"archive_bytes":len(archive),"archive_sha256":sha(archive),"manifest_sha256":sha(manifest_raw),"members":audited}


def write_atomic(path: pathlib.Path, data: bytes) -> None:
    fd,tmp=tempfile.mkstemp(prefix=".v9-packet-",dir=path.parent)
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
    if len(archive)>max_gzip: raise ValueError("GZIP_PACKET_CAP_EXCEEDED")
    audit=verify_archive(archive,rows,manifest,max_member)
    audit_raw=(json.dumps(audit,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
    outputs={"manifest":outdir/"manifest-v9.json","archive":outdir/"control-packet-v9.tar.gz","local_member_audit":outdir/"local-member-audit-v9.json","descriptor":outdir/"packet-descriptor-v9.json"}
    if any(p.exists() for p in outputs.values()): raise ValueError("REFUSE_OVERWRITE_EXISTING_OUTPUT")
    desc={"schema":"current-native-control-packet-descriptor-v9","status":"FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","manifest":{"path":outputs["manifest"].relative_to(root).as_posix(),"bytes":len(manifest),"sha256":sha(manifest)},"archive":{"path":outputs["archive"].relative_to(root).as_posix(),"bytes":len(archive),"sha256":sha(archive)},"local_member_audit":{"path":outputs["local_member_audit"].relative_to(root).as_posix(),"bytes":len(audit_raw),"sha256":sha(audit_raw)},"member_count":len(rows),"raw_bytes":sum(r["bytes"] for r in rows),"authority_members_pending_upload_review":3}
    desc_raw=(json.dumps(desc,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode()
    if shutil.disk_usage(root).free<min_free: raise ValueError("FREE_SPACE_RESERVATION_LOST_BEFORE_PUBLISH")
    for key,data in (("manifest",manifest),("archive",archive),("local_member_audit",audit_raw),("descriptor",desc_raw)):
        write_atomic(outputs[key],data)
    return {"status":desc["status"],"member_count":len(rows),"raw_bytes":desc["raw_bytes"],"archive_bytes":len(archive),"archive_sha256":sha(archive),"manifest_sha256":sha(manifest),"local_member_audit_sha256":sha(audit_raw),"descriptor_sha256":sha(desc_raw),"outputs":{k:{"path":p.relative_to(root).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p.read_bytes())} for k,p in outputs.items()}}


def main() -> None:
    ap=argparse.ArgumentParser(); ap.add_argument("--prepare",action="store_true"); args=ap.parse_args()
    if not args.prepare: raise SystemExit("use --prepare")
    plan=json.loads(PLAN_PATH.read_bytes())
    if plan.get("schema")!="historical-meeting-control-packet-plan-v9" or plan.get("status")!="FIXED_BOUNDED_LOCAL_PACKET_NO_CLOUD_ACTION": raise ValueError("PLAN_SCHEMA_OR_STATUS")
    lim=plan["limits"]
    if lim!={"max_source_raw_bytes":4194304,"max_compressed_bytes":2097152,"max_member_bytes":4194304,"minimum_free_bytes":FLOOR}: raise ValueError("PLAN_LIMIT_DRIFT")
    for ref in plan["historical_full_readback_refs"]:
        data=(ROOT/ref["descriptor_path"]).read_bytes()
        if len(data)!=ref["descriptor_bytes"] or sha(data)!=ref["descriptor_sha256"]: raise ValueError("HISTORICAL_READBACK_DESCRIPTOR_DRIFT")
        remote=json.loads(data)
        if (remote.get("status"),remote.get("bucket"),remote.get("key"))!=(ref["status"],ref["bucket"],ref["key"]): raise ValueError("HISTORICAL_READBACK_IDENTITY_DRIFT")
        if remote.get("full_get")!={"bytes":ref["full_get_bytes"],"sha256":ref["full_get_sha256"]}: raise ValueError("HISTORICAL_READBACK_BODY_IDENTITY_DRIFT")
    result=build_packet(ROOT,HERE,plan["files"],lim["max_source_raw_bytes"],lim["max_compressed_bytes"],lim["max_member_bytes"],lim["minimum_free_bytes"])
    print(json.dumps(result,sort_keys=True,separators=(",",":")))


if __name__=="__main__": main()
