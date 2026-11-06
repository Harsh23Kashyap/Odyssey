"""Package the v3 composite delta in the existing bounded control-packet format."""
from __future__ import annotations

import gzip
import hashlib
import importlib.util
import io
import json
import os
import stat
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "control-packet-v3"
MAX_RAW = 256 * 1024 * 1024
MAX_GZIP = 64 * 1024 * 1024
V1 = "Q/source-delta-archive-v1"
V2 = "Q/source-delta-archive-v2"
BASE = "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-archive-v1"
FILES = ['Q/source-delta-archive-v3/build_delta_v3.py', 'Q/source-delta-archive-v3/build_control_packet_v8.py', 'Q/source-delta-archive-v3/package-v1/source-delta-v3.tar.gz', 'Q/source-delta-archive-v3/package-v1/manifest-v3.json', 'Q/source-delta-archive-v3/package-v1/local-verification-v3.json', 'Q/source-delta-archive-v3/package-v1/descriptor-v3.json', 'Q/source-delta-archive-v2/build_delta_v2.py', 'Q/source-delta-archive-v2/composite-remote-closure-v2.json', 'Q/source-delta-archive-v2/control-packet-v2/manifest-v7.json', 'Q/source-delta-archive-v2/control-packet-v2/packet-descriptor-v7.json', 'Q/source-delta-archive-v2/control-packet-v2/local-member-audit-v7.json', 'Q/source-delta-archive-v2/control-packet-v2/s3-full-readback-packet-descriptor-v7.json']


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def checked_path(rel: str):
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or "\\" in rel:
        raise ValueError("UNSAFE_FIXED_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        st = at.lstat()
        if stat.S_ISLNK(st.st_mode) or (i < len(p.parts) - 1 and not stat.S_ISDIR(st.st_mode)):
            raise ValueError("SYMLINK_OR_INVALID_ANCESTOR:" + rel)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("NOT_REGULAR:" + rel)
    return at, st


def verify_delta_package():
    source = HERE / "build_delta_v3.py"
    builder_sha = sha(source.read_bytes())
    spec = importlib.util.spec_from_file_location("source_delta_v3", source)
    if spec is None or spec.loader is None: raise ValueError("V3_BUILDER_IMPORT")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.validate_previous(ROOT)
    pkg = HERE / "package-v1"
    desc = json.loads((pkg / "descriptor-v3.json").read_bytes())
    manifest_raw = (pkg / "manifest-v3.json").read_bytes(); manifest = json.loads(manifest_raw)
    local_raw=(pkg / "local-verification-v3.json").read_bytes(); local=json.loads(local_raw)
    packet = pkg / "source-delta-v3.tar.gz"
    if (desc["status"] != "LOCAL_SOURCE16_PACKET_VERIFIED_PENDING_REMOTE_FULL_GET"
        or manifest["status"] != "LOCAL_SOURCE16_COMPOSITE_VERIFIED_PENDING_REMOTE_FULL_GET"
        or local["status"] != "LOCAL_PACKET_AND_SOURCE16_MAP_VERIFIED_PRIOR_FULL_GET_NOT_REPEATED"):
        raise ValueError("V3_PACKET_STATE")
    for key,raw in (("manifest",manifest_raw),("local_verification",local_raw),("packet",packet.read_bytes())):
        if len(raw)!=desc[key]["bytes"] or sha(raw)!=desc[key]["sha256"]:raise ValueError("V3_DESCRIPTOR_REF_BINDING")
    if local["manifest_sha256"]!=desc["manifest"]["sha256"] or local["packet_sha256"]!=desc["packet"]["sha256"]:raise ValueError("V3_LOCAL_BINDING")
    if desc["source_freeze_sha256"]!=mod.TARGET_FREEZE or desc["build_manifest_sha256"]!=mod.TARGET_BUILD:raise ValueError("V3_CURRENT_IDENTITY")
    rows=local["members"]
    if not isinstance(rows,list)or len(rows)!=local["member_count"]or len(rows)>500:raise ValueError("V3_MEMBER_COUNT_BOUND")
    with tarfile.open(packet,"r:gz")as tf:
        infos=tf.getmembers()
        if len(infos)!=len(rows)or len({x.name for x in infos})!=len(rows)or {x.name for x in infos}!={x["path"]for x in rows}:raise ValueError("V3_INNER_PATHSET")
        expected={x["path"]:x for x in rows}
        for info in infos:
            row=expected[info.name]
            if not info.isfile()or info.issym()or info.islnk()or info.size!=row["bytes"]or info.mode!=row["mode"]or info.size>MAX_RAW:raise ValueError("V3_INNER_TYPE_MODE_SIZE")
            raw=tf.extractfile(info).read(info.size+1)
            if len(raw)!=info.size or sha(raw)!=row["sha256"]:raise ValueError("V3_INNER_FULL_MEMBER_SHA")
    if sha(source.read_bytes()) != builder_sha:raise ValueError("V3_BUILDER_CHANGED_DURING_VERIFY")
    return dict(desc,verified_builder_sha256=builder_sha)


def build():
    if len(FILES) != len(set(FILES)):
        raise ValueError("DUPLICATE_FIXED_PATH")
    delta = verify_delta_package()
    rows = []; total = 0
    for rel in FILES:
        p, st = checked_path(rel)
        total += st.st_size
        if total > MAX_RAW:
            raise ValueError("RAW_PACKET_CAP")
        raw = p.read_bytes(); after = p.stat(follow_symlinks=False)
        if (len(raw), st.st_dev, st.st_ino, st.st_mtime_ns, st.st_mode) != (
                after.st_size, after.st_dev, after.st_ino, after.st_mtime_ns, after.st_mode):
            raise ValueError("INPUT_CHANGED:" + rel)
        rows.append({"path": rel, "bytes": len(raw), "mode": stat.S_IMODE(st.st_mode), "sha256": sha(raw)})
    if next(row["sha256"]for row in rows if row["path"]=="Q/source-delta-archive-v3/build_delta_v3.py")!=delta["verified_builder_sha256"]:raise ValueError("V3_BUILDER_CHANGED_AFTER_VERIFY")
    manifest = {
        "schema": "current-native-control-packet-manifest-v8",
        "status": "FROZEN_LOCAL_CONTROL_MEMBERS",
        "root_relative": True,
        "files": rows,
        "member_count": len(rows),
        "raw_bytes": total,
        "source_delta_manifest_sha256": delta["manifest"]["sha256"],
        "source_delta_packet_sha256": delta["packet"]["sha256"],
        "source_freeze_sha256": delta["source_freeze_sha256"],
        "build_manifest_sha256": delta["build_manifest_sha256"],
        "campaign_admission": False,
        "lambda_invoked": False,
    }
    manifest_raw = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(manifest_raw) > 8 * 1024 * 1024:
        raise ValueError("MANIFEST_CAP")
    if OUT.exists() or OUT.is_symlink():
        raise ValueError("OUTPUT_EXISTS")
    OUT.mkdir(parents=True)
    archive = OUT / "control-packet-v8.tar.gz"
    with archive.open("xb") as rawfile:
        with gzip.GzipFile(fileobj=rawfile, mode="wb", mtime=0, filename="") as gz:
            with tarfile.open(fileobj=gz, mode="w|") as tf:
                def add(name, body, mode):
                    ti = tarfile.TarInfo(name); ti.size = len(body); ti.mode = mode
                    ti.uid = ti.gid = 0; ti.uname = ti.gname = ""; ti.mtime = 0
                    tf.addfile(ti, io.BytesIO(body))
                add("manifest-v8.json", manifest_raw, 0o644)
                for row in rows:
                    body = (ROOT / row["path"]).read_bytes()
                    if len(body) != row["bytes"] or sha(body) != row["sha256"]:
                        raise ValueError("INPUT_DRIFT_BEFORE_TAR")
                    add("payload/" + row["path"], body, row["mode"])
    if archive.stat().st_size > MAX_GZIP:
        raise ValueError("COMPRESSED_PACKET_CAP")
    archive_raw = archive.read_bytes(); audit_rows = [{
        "path": "manifest-v8.json", "bytes": len(manifest_raw), "mode": 0o644, "sha256": sha(manifest_raw)}]
    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers(); expected = {"manifest-v8.json"} | {"payload/" + row["path"] for row in rows}
        if len(members) != len(expected) or {m.name for m in members} != expected:
            raise ValueError("TAR_PATHSET")
        by_name = {m.name: m for m in members}
        for row in rows:
            m = by_name["payload/" + row["path"]]
            if not m.isfile() or m.mode != row["mode"]:
                raise ValueError("TAR_MODE_OR_TYPE")
            body = tf.extractfile(m).read(row["bytes"] + 1)
            if len(body) != row["bytes"] or sha(body) != row["sha256"]:
                raise ValueError("TAR_BODY_HASH")
            audit_rows.append({"path": m.name, "bytes": len(body), "mode": m.mode, "sha256": sha(body)})
    manifest_path = OUT / "manifest-v8.json"; manifest_path.write_bytes(manifest_raw)
    audit = {"schema": "current-native-control-packet-local-audit-v8", "status": "ALL_MEMBERS_VERIFIED",
             "member_count": len(audit_rows), "raw_bytes": sum(r["bytes"] for r in audit_rows),
             "archive_bytes": len(archive_raw), "archive_sha256": sha(archive_raw),
             "manifest_sha256": sha(manifest_raw), "members": audit_rows}
    audit_raw = (json.dumps(audit, indent=2, sort_keys=True) + "\n").encode()
    audit_path = OUT / "local-member-audit-v8.json"; audit_path.write_bytes(audit_raw)
    descriptor = {"schema": "current-native-control-packet-descriptor-v8",
                 "status": "FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW",
                 "manifest": {"path": str(manifest_path.relative_to(ROOT)), "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
                 "archive": {"path": str(archive.relative_to(ROOT)), "bytes": len(archive_raw), "sha256": sha(archive_raw)},
                 "local_member_audit": {"path": str(audit_path.relative_to(ROOT)), "bytes": len(audit_raw), "sha256": sha(audit_raw)},
                 "member_count": len(rows), "raw_bytes": total,
                 "source_delta_packet_sha256": delta["packet"]["sha256"],
                 "source_freeze_sha256": delta["source_freeze_sha256"],
                 "build_manifest_sha256": delta["build_manifest_sha256"]}
    descriptor_path = OUT / "packet-descriptor-v8.json"
    descriptor_raw = (json.dumps(descriptor, indent=2, sort_keys=True) + "\n").encode()
    descriptor_path.write_bytes(descriptor_raw)
    return {"descriptor": str(descriptor_path.relative_to(ROOT)), "descriptor_sha256": sha(descriptor_raw),
            "archive_bytes": len(archive_raw), "archive_sha256": sha(archive_raw),
            "manifest_sha256": sha(manifest_raw), "member_count": len(rows), "raw_bytes": total,
            "status": descriptor["status"]}


if __name__ == "__main__":
    print(json.dumps(build(), sort_keys=True))
