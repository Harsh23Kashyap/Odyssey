"""Create a local-only v6 outer control packet for the source delta closure.

The existing preserve_packet.py owns all remote preservation. This builder
only emits bounded local members; it performs no network calls.
"""
from __future__ import annotations
import argparse, gzip, hashlib, io, json, os, stat, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "control-packet-v1"
MAX_RAW = 256 * 1024 * 1024
MAX_GZIP = 64 * 1024 * 1024
BASE = "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1"
EPOCH = BASE + "/native-readiness-epoch-v1"
READINESS = "evidence/qualification/readiness-budget-epoch-v1"
DELTA = "Q/source-delta-archive-v1"
FILES = [
    BASE + "/current-source-control-archive-v1/archive-descriptor-v1.json",
    BASE + "/current-source-control-archive-v1/manifest-v1.json",
    BASE + "/current-source-control-archive-v1/local-member-audit-v1.json",
    BASE + "/current-source-control-archive-v1/s3-full-readback-proof-v1.json",
    DELTA + "/package-v1/source-delta.tar.gz",
    DELTA + "/package-v1/manifest-v1.json",
    DELTA + "/package-v1/local-verification-v1.json",
    DELTA + "/build_delta.py",
    DELTA + "/test_build_delta.py",
    DELTA + "/build_control_packet_v6.py",
    DELTA + "/test_build_control_packet_v6.py",
    EPOCH + "/source-transition-candidate-v1.json",
    EPOCH + "/source-transition-root-review-v1.json",
    EPOCH + "/candidate/MIGRATION-RECIPE-v1.md",
    READINESS + "/native-epoch-successor-v1/native-transition-authority-v1.json",
    READINESS + "/native-epoch-successor-v1/migration/publish_native_epoch.py",
    READINESS + "/native-epoch-successor-v1/migration/test_publish_native_epoch.py",
    EPOCH + "/migration/authority-draft-v1/authority-draft.json",
    EPOCH + "/migration/authority-draft-v1/derivation.json",
    EPOCH + "/migration/issuance-root-decision-v1.json",
    EPOCH + "/migration/install-review-v2-approved.json",
    EPOCH + "/migration/staged-pinned-v1/patch-manifest.json",
    EPOCH + "/migration/baseline-staged-pinned-v1-result.json",
    EPOCH + "/migration/issue_authority_and_patch.py",
    EPOCH + "/migration/migrate_exact_controller.py",
    EPOCH + "/migration/prepare_authority_draft.py",
    EPOCH + "/migration/prepare_install_review.py",
    EPOCH + "/migration/baseline_staged_tests.py",
    EPOCH + "/migration/test_authority_draft.py",
    EPOCH + "/migration/test_authority_issuance.py",
    EPOCH + "/migration/test_migration_tools.py",
    EPOCH + "/migration/ISSUANCE.md",
    EPOCH + "/migration/ROUTE.md",
    READINESS + "/contract.json",
    READINESS + "/approval-record.json",
    READINESS + "/policy.py",
    READINESS + "/test_policy.py",
    BASE + "/current-native-root-qualification-v1/qualification-receipt-v1.json",
    BASE + "/current-native-root-qualification-v1/root-review-v1.json",
    BASE + "/controller-native-transition-v1/parent-native-authority.json",
    BASE + "/controller-native-transition-v1/root-review.json",
    BASE + "/controller-native-transition-v1/current_native_qualification_transition.py",
    BASE + "/controller-native-transition-v1/transition-plan.json",
    "evidence/source/freeze.json",
    "evidence/build/manifest.json",
    "evidence/source/objects/34dd29747ac0b9a93fa31ea5a7075d32fb61881d6bfde5a4bbdf8a89d3deab4d",
    "evidence/source/objects/f834bf5bb8bafb006312251e60f827c6ed0d1289769b7c584b80cef862de125f",
    "evidence/actions/a79427cc6fa54982922fcb9031f2fc61/terminal.json",
    "evidence/actions/c6e985d7ec3d48e3be1b54c910bc8b51/native-readiness-epoch-rekey.json",
    "evidence/actions/c6e985d7ec3d48e3be1b54c910bc8b51/terminal.json",
    "evidence/actions/3d97238178f940a3a438ffd9ddc09720/terminal.json",
    "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/preserve_packet.py",
    "evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-control-packet-v1/test_preserve_packet.py",
]

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def checked_path(rel: str) -> tuple[Path, os.stat_result]:
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts or "\\" in rel:
        raise ValueError("UNSAFE_FIXED_PATH")
    at = ROOT
    for i, part in enumerate(p.parts):
        at = at / part
        info = at.lstat()
        if stat.S_ISLNK(info.st_mode) or (i < len(p.parts)-1 and not stat.S_ISDIR(info.st_mode)):
            raise ValueError("SYMLINK_OR_INVALID_ANCESTOR:" + rel)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("NOT_REGULAR:" + rel)
    return at, info

def verify_delta_inputs():
    import importlib.util
    module_path = HERE / "build_delta.py"
    spec = importlib.util.spec_from_file_location("delta_builder", module_path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    desc, base_manifest, _proof, _refs = mod.validate_base(ROOT)
    pkg = ROOT / DELTA / "package-v1"
    delta_manifest = json.loads((pkg / "manifest-v1.json").read_bytes())
    local = json.loads((pkg / "local-verification-v1.json").read_bytes())
    packet = pkg / "source-delta.tar.gz"
    if delta_manifest["status"] != "LOCAL_DELTA_OVERLAY_VERIFIED_PENDING_ROOT_REVIEW_AND_REMOTE_PRESERVATION":
        raise ValueError("DELTA_PACKET_STATE")
    freeze = json.loads((ROOT / "evidence/source/freeze.json").read_bytes())
    build = json.loads((ROOT / "evidence/build/manifest.json").read_bytes())
    if local["status"] != "LOCAL_DELTA_PACKET_AND_COMPOSITE_FREEZE_VERIFIED_BASE_REMOTE_GET_NOT_REPEATED":
        raise ValueError("DELTA_LOCAL_VERIFICATION_STATE")
    if local["packet_sha256"] != delta_manifest["packet"]["sha256"] or sha(packet.read_bytes()) != local["packet_sha256"]:
        raise ValueError("DELTA_PACKET_REF")
    if local["manifest_sha256"] != sha((pkg / "manifest-v1.json").read_bytes()):
        raise ValueError("DELTA_MANIFEST_REF")
    mod.verify_packet(packet, delta_manifest, base_manifest["source_members"], freeze["artifacts"])
    if build.get("source_freeze_sha256") != delta_manifest["successor"]["source_freeze_sha256"]:
        raise ValueError("SUCCESSOR_BUILD_FREEZE")
    if sha((ROOT / "evidence/source/freeze.json").read_bytes()) != delta_manifest["successor"]["source_freeze_sha256"]:
        raise ValueError("SUCCESSOR_FREEZE_DRIFT")
    return delta_manifest

def build():
    if len(FILES) != len(set(FILES)):
        raise ValueError("DUPLICATE_FIXED_PATH")
    delta_manifest = verify_delta_inputs()
    rows=[]; raw_total=0
    for rel in FILES:
        p, st = checked_path(rel)
        raw_total += st.st_size
        if raw_total > MAX_RAW:
            raise ValueError("RAW_PACKET_CAP")
        raw = p.read_bytes(); st2=p.stat(follow_symlinks=False)
        if (len(raw),st.st_dev,st.st_ino,st.st_mtime_ns,st.st_mode)!=(st2.st_size,st2.st_dev,st2.st_ino,st2.st_mtime_ns,st2.st_mode):
            raise ValueError("INPUT_CHANGED:"+rel)
        rows.append({"path":rel,"bytes":len(raw),"mode":stat.S_IMODE(st.st_mode),"sha256":sha(raw)})
    manifest={"schema":"current-native-control-packet-manifest-v6","status":"FROZEN_LOCAL_CONTROL_MEMBERS","root_relative":True,"files":rows,"member_count":len(rows),"raw_bytes":raw_total,"source_delta_manifest_sha256":sha((ROOT/DELTA/"package-v1/manifest-v1.json").read_bytes()),"source_delta_packet_sha256":delta_manifest["packet"]["sha256"],"campaign_admission":False,"lambda_invoked":False}
    manifest_raw=(json.dumps(manifest,sort_keys=True,separators=(",",":"))+"\n").encode()
    if len(manifest_raw)>8*1024*1024: raise ValueError("MANIFEST_CAP")
    if OUT.exists(): raise ValueError("OUTPUT_EXISTS")
    OUT.mkdir(parents=True)
    archive=OUT/"control-packet-v6.tar.gz"
    with archive.open("xb") as rawfile:
        with gzip.GzipFile(fileobj=rawfile,mode="wb",mtime=0,filename="") as gz:
            with tarfile.open(fileobj=gz,mode="w|") as tf:
                def add(name,data,mode):
                    ti=tarfile.TarInfo(name);ti.size=len(data);ti.mode=mode;ti.uid=ti.gid=0;ti.uname=ti.gname="";ti.mtime=0;tf.addfile(ti,io.BytesIO(data))
                add("manifest-v6.json",manifest_raw,0o644)
                for row in rows:
                    data=(ROOT/row["path"]).read_bytes()
                    if sha(data)!=row["sha256"] or len(data)!=row["bytes"]: raise ValueError("INPUT_DRIFT_BEFORE_TAR")
                    add("payload/"+row["path"],data,row["mode"])
    archive_size=archive.stat().st_size
    if archive_size>MAX_GZIP: raise ValueError("COMPRESSED_PACKET_CAP")
    archive_raw=archive.read_bytes(); audit_rows=[{"path":"manifest-v6.json","bytes":len(manifest_raw),"mode":0o644,"sha256":sha(manifest_raw)}]
    with tarfile.open(archive,"r:gz") as tf:
        members=tf.getmembers(); expected={"manifest-v6.json"}|{"payload/"+r["path"] for r in rows}
        if len(members)!=len(expected) or {m.name for m in members}!=expected: raise ValueError("TAR_PATHSET")
        by_name={m.name:m for m in members}
        for row in rows:
            m=by_name["payload/"+row["path"]]
            if not m.isfile() or m.mode!=row["mode"]: raise ValueError("TAR_MODE_OR_TYPE")
            body=tf.extractfile(m).read(row["bytes"]+1)
            if len(body)!=row["bytes"] or sha(body)!=row["sha256"]: raise ValueError("TAR_BODY_HASH")
            audit_rows.append({"path":m.name,"bytes":len(body),"mode":m.mode,"sha256":sha(body)})
    manifest_path=OUT/"manifest-v6.json";manifest_path.write_bytes(manifest_raw)
    audit={"schema":"current-native-control-packet-local-audit-v6","status":"ALL_MEMBERS_VERIFIED","member_count":len(audit_rows),"raw_bytes":sum(r["bytes"] for r in audit_rows),"archive_bytes":len(archive_raw),"archive_sha256":sha(archive_raw),"manifest_sha256":sha(manifest_raw),"members":audit_rows}
    audit_raw=(json.dumps(audit,indent=2,sort_keys=True)+"\n").encode();audit_path=OUT/"local-member-audit-v6.json";audit_path.write_bytes(audit_raw)
    descriptor={"schema":"current-native-control-packet-descriptor-v6","status":"FROZEN_LOCAL_PACKET_PENDING_ROOT_REVIEW","manifest":{"path":str(manifest_path.relative_to(ROOT)),"bytes":len(manifest_raw),"sha256":sha(manifest_raw)},"archive":{"path":str(archive.relative_to(ROOT)),"bytes":len(archive_raw),"sha256":sha(archive_raw)},"local_member_audit":{"path":str(audit_path.relative_to(ROOT)),"bytes":len(audit_raw),"sha256":sha(audit_raw)},"member_count":len(rows),"raw_bytes":raw_total,"authority_members_pending_upload_review":3,"source_delta_packet_sha256":delta_manifest["packet"]["sha256"]}
    desc_path=OUT/"packet-descriptor-v6.json";desc_raw=(json.dumps(descriptor,indent=2,sort_keys=True)+"\n").encode();desc_path.write_bytes(desc_raw)
    return {"descriptor":str(desc_path.relative_to(ROOT)),"descriptor_sha256":sha(desc_raw),"archive_bytes":len(archive_raw),"archive_sha256":sha(archive_raw),"manifest_sha256":sha(manifest_raw),"members":len(rows),"raw_bytes":raw_total,"status":descriptor["status"]}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--prepare",action="store_true");ns=ap.parse_args()
    if not ns.prepare: raise SystemExit("use --prepare")
    print(json.dumps(build(),sort_keys=True))
if __name__=="__main__": main()
