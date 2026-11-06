"""Local-only delta closure for the reviewed 7b316 source archive.

No network or active gate operations. Refuses to materialize until the exact
8b657 successor freeze and 7f2ea successor build are live.
"""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, tarfile
from pathlib import Path

BASE = Path("evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-source-control-archive-v1")
DELTA = {
    "python/campaign.py",
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_budget_epoch_policy.py",
    "python/current_native_qualification_transition.py",
}
CHANGED = DELTA - {"python/current_native_qualification_transition.py"}
BASE_FREEZE = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
BASE_BUILD = "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"
BASE_ARCHIVE = "c8ec26df0976988a4a5d879d29f738de0fbf81b6c4391c13c6e940e68de200e4"
BASE_MANIFEST = "729f24f5ed63bb46efee844053fe8dcf5a62db66927844d3f9cdb6d706506169"
PARENT_BUILD = "f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f"
NEXT_FREEZE = "8b657de7972352a2d2d25b40373e43a2dea1b68bba9b78d2c18e0875cfe76560"
NEXT_BUILD = "7f2ea73ce0a7a8d87f7c8cca5dd2294a2d6b703ed41a00f24210379c88f05eb5"

def need(ok, code):
    if not ok:
        raise ValueError(code)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def canonical_sha(rows):
    return sha(json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode())

def read_regular(root, rel, cap):
    p = Path(rel)
    need(not p.is_absolute() and ".." not in p.parts, "UNSAFE_PATH")
    path = root
    for part in p.parts:
        path = path / part
        need(not path.is_symlink(), "SYMLINK_PATH")
    need(path.is_file(), "REGULAR_FILE_REQUIRED")
    size = path.stat().st_size
    need(size <= cap, "FILE_TOO_LARGE")
    raw = path.read_bytes()
    need(len(raw) == size, "SHORT_READ")
    return raw

def validate_base(root):
    desc_raw = read_regular(root, str(BASE / "archive-descriptor-v1.json"), 65536)
    manifest_raw = read_regular(root, str(BASE / "manifest-v1.json"), 50 * 1024 * 1024)
    proof_raw = read_regular(root, str(BASE / "s3-full-readback-proof-v1.json"), 65536)
    need(sha(manifest_raw) == BASE_MANIFEST, "BASE_MANIFEST_SHA")
    desc, manifest, proof = map(json.loads, (desc_raw, manifest_raw, proof_raw))
    need(desc["source_freeze_sha256"] == BASE_FREEZE and desc["build_manifest_sha256"] == BASE_BUILD, "BASE_DESCRIPTOR_BINDING")
    need(desc["archive"] == {"bytes": 487039237, "path": "current-source-control.tar.gz", "sha256": BASE_ARCHIVE}, "BASE_ARCHIVE_DESCRIPTOR")
    need(proof["schema"] == "source-control-full-s3-readback-v1" and proof["status"] == "FULL_REMOTE_ARCHIVE_AND_ALL_MEMBERS_VERIFIED", "BASE_REMOTE_PROOF_STATUS")
    need(proof["full_get"] == {"bytes": 487039237, "sha256": BASE_ARCHIVE}, "BASE_FULL_GET")
    need(proof["manifest_sha256"] == BASE_MANIFEST and proof["source_freeze_sha256"] == BASE_FREEZE and proof["build_manifest_sha256"] == BASE_BUILD, "BASE_PROOF_BINDING")
    audit = proof["member_audit"]
    need(audit["all_members_verified"] is True and audit["member_count"] == 46001 and audit["raw_bytes"] == 1612144092, "BASE_MEMBER_AUDIT")
    need(audit["all_rows_sha256"] == desc["rows_sha256"] and manifest["source_rows_sha256"] == audit["rows_sha256"], "BASE_ROWS_DIGEST")
    rows = manifest["source_members"]
    need(len(rows) == 45999 and len({r["path"] for r in rows}) == len(rows), "BASE_SOURCE_ROWS")
    need(canonical_sha(rows) == manifest["source_rows_sha256"], "BASE_SOURCE_ROWS_SHA")
    old_freeze_raw = read_regular(root, "evidence/source/objects/" + BASE_FREEZE, 20 * 1024 * 1024)
    old_build_raw = read_regular(root, "evidence/source/objects/" + BASE_BUILD, 2 * 1024 * 1024)
    need(sha(old_freeze_raw) == BASE_FREEZE and sha(old_build_raw) == BASE_BUILD, "BASE_CONTROL_CAS")
    old_freeze, old_build = json.loads(old_freeze_raw), json.loads(old_build_raw)
    need(old_freeze["status"] == "FROZEN" and old_freeze["schema_version"] == 3, "BASE_FREEZE_CONTROL")
    old_map = {r["path"]: r for r in old_freeze["artifacts"]}
    need(len(old_map) == 45999 and len(rows) == len(old_map), "BASE_FREEZE_PATHCOUNT")
    for row in rows:
        prior = old_map.get(row["path"])
        need(prior is not None and (prior["bytes"], prior["sha256"]) == (row["bytes"], row["sha256"]), "BASE_ARCHIVE_FREEZE_ROW:" + row["path"])
    need(old_build["source_freeze_sha256"] == BASE_FREEZE, "BASE_BUILD_CONTROL")
    refs = {
        "descriptor": {"path": str(BASE / "archive-descriptor-v1.json"), "bytes": len(desc_raw), "sha256": sha(desc_raw)},
        "manifest": {"path": str(BASE / "manifest-v1.json"), "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
        "remote_proof": {"path": str(BASE / "s3-full-readback-proof-v1.json"), "bytes": len(proof_raw), "sha256": sha(proof_raw)},
    }
    return desc, manifest, proof, refs

def compose_rows(base_rows, current_rows):
    old = {r["path"]: r for r in base_rows}; new = {r["path"]: r for r in current_rows}
    need(len(old) == len(base_rows) and len(new) == len(current_rows), "DUPLICATE_PATH")
    need(set(new) - set(old) == {"python/current_native_qualification_transition.py"}, "ADDED_PATHSET")
    need(set(old) - set(new) == set(), "REMOVED_PATHSET")
    changed = {p for p in old.keys() & new.keys() if (old[p]["bytes"], old[p]["sha256"]) != (new[p]["bytes"], new[p]["sha256"])}
    need(changed == CHANGED, "CHANGED_PATHSET")
    combined = dict(old)
    for p in DELTA:
        combined[p] = new[p]
    need(len(combined) == len(new), "COMPOSITE_COUNT")
    for p, row in new.items():
        got = combined[p]
        need((got["bytes"], got["sha256"]) == (row["bytes"], row["sha256"]), "COMPOSITE_MISMATCH:" + p)
    return [new[p] for p in sorted(new)], changed

def add_tar_member(tf, name, raw, mode):
    info = tarfile.TarInfo(name); info.size=len(raw); info.mode=mode; info.uid=info.gid=0; info.uname=info.gname=""; info.mtime=0
    tf.addfile(info, io.BytesIO(raw))

def materialize(root, output, expected_build_sha):
    need(not output.exists() and not output.is_symlink(), "OUTPUT_EXISTS")
    try:
        output_rel = output.relative_to(root)
    except ValueError as exc:
        raise ValueError("OUTPUT_OUTSIDE_ROOT") from exc
    cursor = root
    for part in output_rel.parts:
        cursor = cursor / part
        need(not cursor.is_symlink(), "OUTPUT_SYMLINK_ANCESTOR")
    need(output.resolve().is_relative_to((root / "Q").resolve()), "OUTPUT_OUTSIDE_Q")
    base_desc, base_manifest, _proof, base_refs = validate_base(root)
    freeze_raw = read_regular(root, "evidence/source/freeze.json", 20 * 1024 * 1024)
    build_raw = read_regular(root, "evidence/build/manifest.json", 2 * 1024 * 1024)
    need(sha(freeze_raw) == NEXT_FREEZE, "SUCCESSOR_FREEZE_SHA")
    need(expected_build_sha == NEXT_BUILD and sha(build_raw) == NEXT_BUILD, "SUCCESSOR_BUILD_SHA")
    freeze, build = json.loads(freeze_raw), json.loads(build_raw)
    need(len(freeze["artifacts"]) == 46000, "SUCCESSOR_COUNT")
    need(build.get("source_freeze_sha256") == NEXT_FREEZE and build.get("previous_build_manifest_sha256") == PARENT_BUILD, "SUCCESSOR_BUILD_BINDING")
    composed, changed = compose_rows(base_manifest["source_members"], freeze["artifacts"])
    source_members=[]; member_rows=[]
    for rel in sorted(DELTA):
        raw=read_regular(root, rel, 2*1024*1024)
        row=next(r for r in freeze["artifacts"] if r["path"]==rel)
        need(row["bytes"]==len(raw) and row["sha256"]==sha(raw), "DELTA_BODY_MISMATCH:"+rel)
        mode=os.stat(root/rel,follow_symlinks=False).st_mode & 0o777
        name="source-delta/"+rel; source_members.append((name,raw,mode))
        member_rows.append({"path":rel,"archive_member":name,"bytes":len(raw),"sha256":sha(raw),"mode":mode})
    controls=[("controls/evidence/source/freeze.json",freeze_raw,0o644),("controls/evidence/build/manifest.json",build_raw,0o644)]
    output.mkdir(parents=True)
    packet_path=output/"source-delta.tar.gz"
    with packet_path.open("wb") as f:
        with gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0) as gz:
            with tarfile.open(fileobj=gz,mode="w") as tf:
                for name,raw,mode in source_members+controls: add_tar_member(tf,name,raw,mode)
    control_rows=[{"path":n.removeprefix("controls/"),"archive_member":n,"bytes":len(raw),"sha256":sha(raw),"mode":mode} for n,raw,mode in controls]
    packet_raw=packet_path.read_bytes()
    manifest={"schema":"source-control-delta-overlay-manifest-v1","status":"LOCAL_DELTA_OVERLAY_VERIFIED_PENDING_ROOT_REVIEW_AND_REMOTE_PRESERVATION","base":{"source_freeze_sha256":BASE_FREEZE,"build_manifest_sha256":BASE_BUILD,"archive":base_desc["archive"],"proof_refs":base_refs},"parent_build":{"sha256":PARENT_BUILD,"relation":"unrekeyed_native_parent"},"successor":{"source_freeze_sha256":sha(freeze_raw),"build_manifest_sha256":sha(build_raw)},"base_source_member_count":45999,"successor_source_member_count":46000,"changed_paths":sorted(changed),"added_paths":["python/current_native_qualification_transition.py"],"removed_paths":[],"members":member_rows+control_rows,"composite_rows_sha256":canonical_sha(composed),"packet":{"path":"source-delta.tar.gz","bytes":len(packet_raw),"sha256":sha(packet_raw)},"campaign_admission":False,"lambda_invoked":False}
    raw=(json.dumps(manifest,indent=2,sort_keys=True)+"\n").encode();(output/"manifest-v1.json").write_bytes(raw)
    verify_packet(packet_path,manifest,base_manifest["source_members"],freeze["artifacts"])
    result={"schema":"source-control-delta-local-verification-v1","status":"LOCAL_DELTA_PACKET_AND_COMPOSITE_FREEZE_VERIFIED_BASE_REMOTE_GET_NOT_REPEATED","manifest_sha256":sha(raw),"packet_sha256":sha(packet_raw),"base_proof_ref":base_refs["remote_proof"],"source_member_count":46000,"changed_paths":manifest["changed_paths"],"added_paths":manifest["added_paths"],"campaign_admission":False,"lambda_invoked":False}
    (output/"local-verification-v1.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    return result

def verify_packet(packet_path, manifest, base_rows, current_rows):
    packet=packet_path.read_bytes();need(sha(packet)==manifest["packet"]["sha256"] and len(packet)==manifest["packet"]["bytes"],"PACKET_SHA")
    with tarfile.open(packet_path,"r:gz") as tf:
        infos=tf.getmembers();wanted={r["archive_member"] for r in manifest["members"]}
        need(len(infos)==len(wanted) and {i.name for i in infos}==wanted,"PACKET_PATHSET")
        rows={r["archive_member"]:r for r in manifest["members"]}
        for info in infos:
            need(info.isfile() and not info.issym() and not info.islnk(),"PACKET_MEMBER_TYPE")
            row=rows[info.name];body=tf.extractfile(info).read(row["bytes"]+1)
            need(len(body)==row["bytes"] and sha(body)==row["sha256"] and info.mode==row["mode"],"PACKET_MEMBER_SHA")
    composed,_=compose_rows(base_rows,current_rows)
    need(composed==[current_rows[i] for i in sorted(range(len(current_rows)),key=lambda j:current_rows[j]["path"])],"COMPOSITE_FREEZE")
    return True

def main():
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--expected-build-sha256",required=True);a=p.parse_args()
    print(json.dumps(materialize(a.root.resolve(),a.output.resolve(),a.expected_build_sha256),indent=2))
if __name__=="__main__": main()
