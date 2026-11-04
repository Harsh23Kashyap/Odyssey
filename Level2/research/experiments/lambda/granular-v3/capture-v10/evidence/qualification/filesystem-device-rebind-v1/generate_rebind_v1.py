#!/usr/bin/env python3
"""Generate new, unapproved inventories after a filesystem st_dev rollover.

No source file is changed. The generator revalidates every old row and writes
new draft manifests under this namespace. It never calls AWS or approves a review.
"""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, plistlib, stat, subprocess, sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
OUT = HERE
OLD_DEV = 16777231
NEW_DEV = 16777234
VOLUME_UUID = "3F5FE3D4-1216-4130-83F0-A591EC2279AA"
PLAN_REL = "evidence/qualification/archive-resume-after-local-qualification-v1/plan-v2.json"
PLAN_SHA = "db82a1aa332b173c58dbf3608fe56477c915ce0f3c8f5d7141d4467baf662796"
REVIEW_REL = "evidence/qualification/filesystem-device-rebind-v1/root-rederivation-review-v1.json"
REVIEW_SHA = "6e1476cedf2ccc442a3d673fea9813846ab5b10faa80db5af8d469498391ac81"
AUDIT_ACTION = "53be9bf6b8104dd9bcb0d501d3c1f444"
AUDIT_TERMINAL_SHA = "cd3104eb14376a4245dc8d91edf536577baa88bbe93315fee28c04a25e66165c"
AUDIT_OUTPUT_SHA = "372b20ad4423f095e72865da3364ae49d7d54d09f616749fbf7dd01237fbdd4a"
OLD_GLOBAL_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json"
OLD_GLOBAL_SHA = "81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056"
OLD_CONTROL_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json"
OLD_CONTROL_SHA = "5403f93d439b8fdb7cd08b300c2b9b2accd9e55003e90396ca83911e77d3daab"
OLD_PARENT_MAP_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/actual-bootstrap-overlay-recovery-v1/parent-restore-map.json"
OLD_PARENT_MAP_SHA = "8b395475efda182652cc31b7882f3d4e2f8f8d7952c05c4d461cf146535427b5"
OLD_PARENT_STARTED_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/actual-bootstrap-overlay-recovery-v1/parent-gzip-started.json"
OLD_PARENT_STARTED_SHA = "ccd3a65a0ef434da97d06a59a236435a4621835d77bffc7e87397526701231bd"
OLD_PARENT_PROOF_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/actual-bootstrap-overlay-recovery-v1/parent-gzip-proof.json"
OLD_PARENT_PROOF_SHA = "f111f7b3a8b65638defd248e3c29bd616d173b45048318556394498dfee392f8"
PARENT_AUDIT_ACTION = "f51a74bf9292457893e618b0ac7b9717"
PARENT_AUDIT_TERMINAL_SHA = "e9dfaadeb104e093b7fb0671cff3b7d373986f4d8e66140d3c66f1ce1ab424d1"
PARENT_AUDIT_OUTPUT_SHA = "f3b38a90036cca64cdd7b33db730aa750135363b6fa11bd40779763c6960a0e6"
NEW_PARENT_MAP_REL = "evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json"
NEW_GLOBAL_REL = "evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json"
TRANSITION_REL = "evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json"
RESERVED = {"reserve", "sealed-reserve", "sealed_reserve"}

class RebindError(RuntimeError): pass

def need(value, code):
    if not value: raise RebindError(code)

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()

def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()

def read_json(path, cap=64 * 1024 * 1024):
    p = Path(path)
    need(not p.is_symlink() and p.is_file() and p.stat().st_size <= cap, "JSON_UNSAFE_OR_OVERSIZE:" + str(p))
    return json.loads(p.read_text())

def ensure_output_parent(path):
    p = Path(path)
    try: rel = p.parent.relative_to(OUT)
    except ValueError as e: raise RebindError("OUTPUT_OUTSIDE_NAMESPACE") from e
    cur = OUT
    for part in rel.parts:
        need(part.casefold() not in RESERVED, "OUTPUT_RESERVED_COMPONENT")
        cur = cur / part
        try: st = cur.lstat()
        except FileNotFoundError:
            cur.mkdir(mode=0o700)
            st = cur.lstat()
        need(stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode), "OUTPUT_PARENT_SYMLINK_OR_NOT_DIRECTORY")
    return p

def write_new(path, data):
    p = ensure_output_parent(path)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb", closefd=False) as f:
            f.write(data); f.flush(); os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(p.parent, os.O_RDONLY)
    try: os.fsync(dfd)
    finally: os.close(dfd)

def safe_path(base, rel):
    need(isinstance(rel, str) and rel and "\\" not in rel, "PATH_INVALID")
    posix = PurePosixPath(rel)
    need(not posix.is_absolute() and all(x not in ("", ".", "..") for x in posix.parts), "PATH_ESCAPE")
    need(not any(x.casefold() in RESERVED for x in posix.parts), "RESERVED_PATH")
    base = Path(base)
    p = base
    for part in posix.parts:
        p = p / part
        st = p.lstat()
        need(not stat.S_ISLNK(st.st_mode), "SYMLINK_ANCESTOR:" + rel)
    st = p.lstat()
    need(stat.S_ISREG(st.st_mode), "NOT_REGULAR:" + rel)
    return p, st

def current_volume():
    proc = subprocess.run(["diskutil", "info", "-plist", "/System/Volumes/Data"], capture_output=True, check=True)
    info = plistlib.loads(proc.stdout)
    return {"device_identifier": info.get("DeviceIdentifier"), "device_node": info.get("DeviceNode"),
            "volume_uuid": info.get("VolumeUUID"), "mount_point": info.get("MountPoint"),
            "apfs_container": info.get("APFSContainerReference")}

def root_identity(path, old, new_dev):
    p = Path(path); s = p.lstat()
    need(stat.S_ISDIR(s.st_mode) and not stat.S_ISLNK(s.st_mode), "SOURCE_ROOT_NOT_DIRECTORY")
    need(old.get("dev") == OLD_DEV and s.st_dev == new_dev, "SOURCE_ROOT_DEVICE_NOT_EXPECTED")
    actual = {"path": old.get("path", "."), "dev": s.st_dev, "inode": s.st_ino,
              "mode": stat.S_IMODE(s.st_mode), "mtime_ns": s.st_mtime_ns}
    for key in ("inode", "mode", "mtime_ns"):
        need(old.get(key) == actual[key], "SOURCE_ROOT_NONDEVICE_CHANGED:" + key)
    return actual

def rebind_row(row, base, new_dev):
    need(isinstance(row, dict), "ROW_TYPE")
    rel = row.get("path")
    p, before = safe_path(base, rel)
    need(row.get("dev") == OLD_DEV and before.st_dev == new_dev, "ROW_DEVICE_UNEXPECTED:" + str(rel))
    need(row.get("kind") in (None, "file", "regular"), "ROW_KIND_INVALID:" + str(rel))
    need(row.get("nlink", 1) == 1 and before.st_nlink == 1, "ROW_HARDLINK:" + str(rel))
    expected = {"bytes": row.get("bytes"), "inode": row.get("inode"),
                "mode": row.get("mode"), "mtime_ns": row.get("mtime_ns"),
                "ctime_ns": row.get("ctime_ns"), "nlink": row.get("nlink")}
    actual = {"bytes": before.st_size, "inode": before.st_ino, "mode": stat.S_IMODE(before.st_mode),
              "mtime_ns": before.st_mtime_ns, "ctime_ns": before.st_ctime_ns, "nlink": before.st_nlink}
    for key, value in expected.items():
        if value is not None:
            need(value == actual[key], "ROW_NONDEVICE_CHANGED:" + key + ":" + str(rel))
    fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    h = hashlib.sha256(); total = 0
    try:
        opened = os.fstat(fd)
        need((opened.st_dev, opened.st_ino, opened.st_size) ==
             (before.st_dev, before.st_ino, before.st_size), "ROW_IDENTITY_CHANGED_AT_OPEN:" + str(rel))
        with os.fdopen(fd, "rb", closefd=False) as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                h.update(block); total += len(block)
        opened_after = os.fstat(fd)
    finally:
        os.close(fd)
    after = p.lstat()
    need((opened_after.st_dev, opened_after.st_ino, opened_after.st_size, opened_after.st_mtime_ns, opened_after.st_ctime_ns) ==
         (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns), "ROW_CHANGED_DURING_READ:" + str(rel))
    need((after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink, stat.S_IMODE(after.st_mode)) ==
         (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_nlink, stat.S_IMODE(before.st_mode)),
         "ROW_CHANGED_AFTER_READ:" + str(rel))
    need(total == before.st_size and h.hexdigest() == row.get("sha256"), "ROW_SHA_OR_LENGTH_CHANGED:" + str(rel))
    out = dict(row); out["dev"] = new_dev
    return out

def rebind_raw_tree(source, manifest, new_dev):
    old_root = {"dev": manifest["source_dev"], "inode": manifest["source_inode"],
                "mode": manifest["source_mode"], "mtime_ns": manifest["source_mtime_ns"], "path": manifest["source_rel"]}
    new_root = root_identity(source, old_root, new_dev)
    actual_paths = list(Path(source).rglob("*"))
    need(not any(p.is_symlink() for p in actual_paths), "RAW_TREE_SYMLINK")
    names = {p.relative_to(source).as_posix() for p in actual_paths if p.is_file()}
    expected = {r["path"] for r in manifest["files"]}
    need(names == expected, "RAW_TREE_FILE_SET_CHANGED")
    actual_dirs = {p.relative_to(source).as_posix() for p in actual_paths if p.is_dir()}
    expected_dirs = {q.as_posix() for name in expected for q in PurePosixPath(name).parents if q.as_posix() != "."}
    need(actual_dirs == expected_dirs, "RAW_TREE_DIRECTORY_SET_CHANGED")
    rows = [rebind_row(row, source, new_dev) for row in manifest["files"]]
    out = dict(manifest); out["source_dev"] = new_dev; out["files"] = rows
    return out, new_root

def import_review_helpers():
    sys.path.insert(0, str(ROOT / "evidence/qualification/warm-output-preservation-template-v1"))
    sys.path.insert(0, str(ROOT / "evidence/qualification/warm-failed-output-preservation-v1"))
    sys.path.insert(0, str(ROOT / "evidence/qualification/fault-diagnostic-output-preservation-v1"))
    import scope, prepare_failed, prepare_diagnostic
    return scope, prepare_failed, prepare_diagnostic

def prepare(write=True):
    plan_path = ROOT / PLAN_REL
    need(sha_file(plan_path) == PLAN_SHA, "PLAN_SHA")
    plan = read_json(plan_path)
    need(len(plan.get("jobs", [])) == 45 and plan.get("status") == "PLANNED_NOT_EXECUTED_REQUIRES_FRESH_AWS_IDENTITY", "PLAN_SHAPE")
    approval_path = ROOT / REVIEW_REL
    need(sha_file(approval_path) == REVIEW_SHA, "RE-DERIVATION_REVIEW_SHA")
    approval = read_json(approval_path)
    need(approval.get("status") == "ROOT_APPROVED_CONTENT_VERIFIED_DEVICE_REDERIVATION"
         and approval.get("upload_authorized") is False and approval.get("gate_update_authorized") is False, "RE-DERIVATION_REVIEW_STATUS")
    audit_term = ROOT / "evidence/actions" / AUDIT_ACTION / "terminal.json"
    audit_out = ROOT / "evidence/actions" / AUDIT_ACTION / "command.stdout.log"
    need(sha_file(audit_term) == AUDIT_TERMINAL_SHA and sha_file(audit_out) == AUDIT_OUTPUT_SHA, "AUDIT_RECEIPT_SHA")
    rootst = ROOT.lstat()
    need(rootst.st_dev == NEW_DEV, "CURRENT_ROOT_DEVICE")
    old_global_path = ROOT / OLD_GLOBAL_REL
    old_control_path = ROOT / OLD_CONTROL_REL
    need(sha_file(old_global_path) == OLD_GLOBAL_SHA and old_global_path.stat().st_size == 25236689, "OLD_GLOBAL_SHA_OR_SIZE")
    need(sha_file(old_control_path) == OLD_CONTROL_SHA and old_control_path.stat().st_size == 222204, "OLD_CONTROL_SHA_OR_SIZE")
    need(approval.get("old_plan") == {"path": PLAN_REL, "sha256": PLAN_SHA, "bytes": 84044}, "APPROVED_OLD_PLAN_BINDING")
    need(approval.get("old_global_manifest") == {"path": OLD_GLOBAL_REL, "sha256": OLD_GLOBAL_SHA, "bytes": 25236689}, "APPROVED_OLD_GLOBAL_BINDING")
    need(approval.get("old_control_manifest") == {"path": OLD_CONTROL_REL, "sha256": OLD_CONTROL_SHA, "bytes": 222204}, "APPROVED_OLD_CONTROL_BINDING")
    parent_map_path = ROOT / OLD_PARENT_MAP_REL
    parent_started_path = ROOT / OLD_PARENT_STARTED_REL
    parent_proof_path = ROOT / OLD_PARENT_PROOF_REL
    need(sha_file(parent_map_path) == OLD_PARENT_MAP_SHA and sha_file(parent_started_path) == OLD_PARENT_STARTED_SHA and sha_file(parent_proof_path) == OLD_PARENT_PROOF_SHA, "PARENT_RESTORE_INPUT_SHA")
    parent_map = read_json(parent_map_path)
    parent_stat = parent_map["source_stat"]
    parent_row = {"path": parent_map["source_path"], "bytes": parent_map["source_bytes"], "sha256": parent_map["source_sha256"],
                  "mode": parent_stat["mode"], "dev": parent_stat["dev"], "inode": parent_stat["ino"],
                  "mtime_ns": parent_stat["mtime_ns"], "nlink": parent_stat["nlink"], "kind": "regular"}
    parent_new_row = rebind_row(parent_row, ROOT, rootst.st_dev)
    parent_source = ROOT / parent_map["source_path"]
    parent_now = parent_source.lstat()
    need(parent_now.st_uid == parent_stat["uid"] and parent_now.st_gid == parent_stat["gid"], "PARENT_OWNER_CHANGED")
    sidecar_path, sidecar_st = safe_path(ROOT, parent_map["sidecar_path"])
    need(sidecar_st.st_dev == NEW_DEV and sidecar_st.st_size == parent_map["sidecar_bytes"] and sha_file(sidecar_path) == parent_map["sidecar_sha256"], "PARENT_SIDECAR_CHANGED")
    parent_action_dir = ROOT / "evidence/actions" / PARENT_AUDIT_ACTION
    parent_action_term = parent_action_dir / "terminal.json"
    parent_action_out = parent_action_dir / "command.stdout.log"
    need(sha_file(parent_action_term) == PARENT_AUDIT_TERMINAL_SHA and sha_file(parent_action_out) == PARENT_AUDIT_OUTPUT_SHA, "PARENT_AUDIT_RECEIPT_SHA")
    parent_action = read_json(parent_action_term)
    parent_result = json.loads(parent_action_out.read_text())
    need(parent_action.get("status") == "SUCCEEDED" and parent_result.get("status") == "PARENT_GZIP_CURRENT_CONTENT_AND_NONDEVICE_IDENTITY_VERIFIED"
         and parent_result.get("current_source_stat", {}).get("dev") == rootst.st_dev, "PARENT_AUDIT_RESULT")
    old_root = {"path": ".", "dev": OLD_DEV, "inode": rootst.st_ino,
                "mode": stat.S_IMODE(rootst.st_mode), "mtime_ns": rootst.st_mtime_ns}
    current_root = {"path": ".", "dev": rootst.st_dev, "inode": rootst.st_ino,
                    "mode": stat.S_IMODE(rootst.st_mode), "mtime_ns": rootst.st_mtime_ns}
    volume = current_volume()
    need(volume.get("volume_uuid") == VOLUME_UUID and volume.get("mount_point") == "/System/Volumes/Data", "CURRENT_VOLUME_IDENTITY")
    need(not OUT.joinpath("device-transition-receipt-v1.json").exists(), "TRANSITION_RECEIPT_ALREADY_EXISTS")
    need(not OUT.joinpath("raw-input-drafts").exists(), "RAW_DRAFTS_ALREADY_EXIST")
    scope, failed, diagnostic = import_review_helpers()
    raw_records = []
    output_payloads = []
    for job in plan["jobs"][:8]:
        old_manifest_path = ROOT / job["manifest"]; old_review_path = ROOT / job["review"]
        need(sha_file(old_manifest_path) == job["manifest_sha256"] and sha_file(old_review_path) == job["review_sha256"], "RAW_ORIGINAL_SHA:" + job["job"])
        oldm = read_json(old_manifest_path); oldreview = read_json(old_review_path)
        src = ROOT / oldm["source_rel"]
        newm, new_src_root = rebind_raw_tree(src, oldm, rootst.st_dev)
        need(newm["file_count"] == job["source_file_count"] and newm["source_bytes"] == job["source_bytes"], "RAW_TOTALS:" + job["job"])
        if "warm-output-preservation-template-v1/preserve.py" in job["writer"]:
            request = scope.review_payload(newm)
        elif "warm-failed-output-preservation-v1/preserve_failed.py" in job["writer"]:
            request = failed.review_payload(newm)
        else:
            request = diagnostic.review_payload(newm)
        manifest_bytes = json.dumps(newm, sort_keys=True, indent=2, ensure_ascii=False).encode() + b"\n"
        manifest_sha = sha_bytes(manifest_bytes)
        base = OUT / "raw-input-drafts" / job["job"]
        envelope = {"schema": "device-rebind-review-input-v1", "status": "DRAFT_NOT_ROOT_APPROVED",
                    "old_manifest_path": job["manifest"], "old_manifest_sha256": job["manifest_sha256"],
                    "old_review_path": job["review"], "old_review_sha256": job["review_sha256"],
                    "new_manifest_sha256": manifest_sha, "old_source_dev": OLD_DEV, "new_source_dev": rootst.st_dev,
                    "root_review_output_path": (base / "root-review.json").relative_to(ROOT).as_posix(),
                    "expected_review_payload": request}
        review_input_bytes = json.dumps(envelope, sort_keys=True, indent=2).encode() + b"\n"
        output_payloads.append((base / "manifest-v2.json", manifest_bytes))
        output_payloads.append((base / "review-input-v1.json", review_input_bytes))
        raw_records.append({"job": job["job"], "old_manifest_path": job["manifest"], "old_manifest_sha256": job["manifest_sha256"],
                            "old_review_sha256": job["review_sha256"], "new_manifest_path": (base / "manifest-v2.json").relative_to(ROOT).as_posix(),
                            "new_manifest_sha256": manifest_sha, "new_review_input_path": (base / "review-input-v1.json").relative_to(ROOT).as_posix(),
                            "new_review_input_sha256": sha_bytes(review_input_bytes),
                            "root_review_output_path": (base / "root-review.json").relative_to(ROOT).as_posix(),
                            "rows": len(newm["files"]), "bytes": newm["source_bytes"],
                            "source_root_old": {"dev": OLD_DEV, "inode": oldm["source_inode"], "mode": oldm["source_mode"], "mtime_ns": oldm["source_mtime_ns"]},
                            "source_root_new": new_src_root})
    oldg = read_json(old_global_path)
    old_gr = oldg["source_root"]
    new_gr = root_identity(ROOT, old_gr, rootst.st_dev)
    new_shards = []
    shard_payloads = []
    total_rows = total_bytes = 0
    for shard in oldg["shards"]:
        old_shard_path = old_global_path.parent / shard["source_rel"]
        need(old_shard_path.stat().st_size == shard["shard_manifest_bytes"] and sha_file(old_shard_path) == shard["shard_manifest_sha256"], "OLD_SHARD_SHA")
        old_doc = read_json(old_shard_path)
        need(old_doc.get("files") == shard["files"] and old_doc.get("rows_sha256") == shard["rows_sha256"], "OLD_SHARD_GLOBAL_BINDING")
        rows = [rebind_row(row, ROOT, rootst.st_dev) for row in shard["files"]]
        need(len(rows) == shard["file_count"] and sum(r["bytes"] for r in rows) == shard["source_bytes"], "SHARD_TOTALS")
        rows_sha = sha_bytes(canonical(rows))
        index = shard["shard_index"]
        rel = f"shards/shard-{index:03d}.json"
        doc = {"schema": "selected-source-build-archive-shard-v3", "source_root": new_gr,
               "source_freeze_sha256": oldg["source_freeze"]["sha256"],
               "build_manifest_sha256": oldg["build_manifest"]["sha256"], "shard_index": index,
               "rows_sha256": rows_sha, "file_count": len(rows), "source_bytes": sum(r["bytes"] for r in rows), "files": rows}
        raw = json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False).encode() + b"\n"
        new_shards.append({"shard_index": index, "source_rel": rel, "rows_sha256": rows_sha,
                           "file_count": len(rows), "source_bytes": sum(r["bytes"] for r in rows),
                           "shard_manifest_sha256": sha_bytes(raw), "shard_manifest_bytes": len(raw), "files": rows})
        shard_payloads.append((rel, raw)); total_rows += len(rows); total_bytes += sum(r["bytes"] for r in rows)
    need(total_rows == oldg["selected_file_count"] == 21220 and total_bytes == oldg["selected_source_bytes"] == 943123850, "GLOBAL_TOTALS")
    newg = dict(oldg)
    newg["schema"] = "selected-source-build-archive-manifest-v3"
    newg["status"] = "DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW"
    newg["source_root"] = new_gr; newg["shards"] = new_shards
    newg.pop("content_sha256", None); newg["content_sha256"] = sha_bytes(canonical(newg))
    global_bytes = json.dumps(newg, sort_keys=True, indent=2, ensure_ascii=False).encode() + b"\n"
    global_raw_sha = sha_bytes(global_bytes)
    # Write only new paths; refuse partial/preexisting destination.
    gpath = ROOT / NEW_GLOBAL_REL
    if write: need(not gpath.exists() and not gpath.parent.exists(), "NEW_GLOBAL_DESTINATION_EXISTS")
    for rel, raw in shard_payloads:
        output_payloads.append((gpath.parent / rel, raw))
    output_payloads.append((gpath, global_bytes))
    global_derivation = {"schema": "source-build-device-rebind-derivation-v1", "status": "DRAFT_NOT_ROOT_APPROVED",
                         "old_global_path": OLD_GLOBAL_REL, "old_global_file_sha256": OLD_GLOBAL_SHA,
                         "new_global_path": NEW_GLOBAL_REL, "new_global_file_sha256": global_raw_sha,
                         "new_global_content_sha256": newg["content_sha256"],
                         "old_root_identity": old_gr, "new_root_identity": new_gr,
                         "old_to_new_row_count": total_rows, "source_bytes": total_bytes,
                         "changed_field": "dev_only", "all_sha_and_other_metadata_equal": True}
    derivation_path = OUT / "source-build-rebind-derivation-v1.json"
    output_payloads.append((derivation_path, json.dumps(global_derivation, sort_keys=True, indent=2).encode() + b"\n"))
    receipt = {"schema": "filesystem-device-transition-receipt-v1", "status": "DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW",
               "old_plan": {"path": PLAN_REL, "bytes": 84044, "sha256": PLAN_SHA},
               "root_rederivation_review": {"path": REVIEW_REL, "sha256": REVIEW_SHA},
               "audit": {"action_id": AUDIT_ACTION, "terminal_path": f"evidence/actions/{AUDIT_ACTION}/terminal.json",
                         "terminal_sha256": AUDIT_TERMINAL_SHA, "output_path": f"evidence/actions/{AUDIT_ACTION}/command.stdout.log",
                         "output_sha256": AUDIT_OUTPUT_SHA},
               "old_global_manifest": {"path": OLD_GLOBAL_REL, "bytes": 25236689, "sha256": OLD_GLOBAL_SHA},
               "old_control_manifest": {"path": OLD_CONTROL_REL, "bytes": 222204, "sha256": OLD_CONTROL_SHA},
               "parent_restore_map": {"old_map": {"path": OLD_PARENT_MAP_REL, "bytes": parent_map_path.stat().st_size, "sha256": OLD_PARENT_MAP_SHA},
                   "old_started": {"path": OLD_PARENT_STARTED_REL, "bytes": parent_started_path.stat().st_size, "sha256": OLD_PARENT_STARTED_SHA},
                   "old_proof": {"path": OLD_PARENT_PROOF_REL, "bytes": parent_proof_path.stat().st_size, "sha256": OLD_PARENT_PROOF_SHA},
                   "verification_action": {"action_id": PARENT_AUDIT_ACTION, "terminal_sha256": PARENT_AUDIT_TERMINAL_SHA, "output_sha256": PARENT_AUDIT_OUTPUT_SHA},
                   "source_path": parent_map["source_path"], "source_bytes": parent_map["source_bytes"],
                   "source_sha256": parent_map["source_sha256"], "old_source_stat": parent_stat,
                   "new_source_stat": {**parent_stat, "dev": rootst.st_dev},
                   "sidecar_path": parent_map["sidecar_path"], "sidecar_bytes": parent_map["sidecar_bytes"],
                   "sidecar_sha256": parent_map["sidecar_sha256"], "decoded_sha256": parent_map["full_decode_sha256"],
                   "new_map_path": NEW_PARENT_MAP_REL},
               "old_root_identity": old_root, "new_root_identity": current_root,
               "current_volume": volume, "historical_volume_uuid_known": False,
               "transition_scope": {"only_changed_identity_field": "st_dev", "old_st_dev": OLD_DEV, "new_st_dev": rootst.st_dev},
               "audit_totals": {"jobs": 45, "raw_jobs": 8, "source_build_shards": 36, "control_jobs": 1,
                                "rows": 22816, "bytes_sha256_checked": 1508639681,
                                "sha_mismatches": 0, "nondevice_stat_mismatches": 0,
                                "symlink_count": 0, "hardlink_count": 0, "raw_tree_extra_or_missing": 0},
               "raw_drafts": raw_records,
               "new_global_manifest": {"path": NEW_GLOBAL_REL, "file_sha256": global_raw_sha,
                                       "content_sha256": newg["content_sha256"], "shard_count": len(new_shards),
                                       "row_count": total_rows, "source_bytes": total_bytes},
               "new_control_manifest": {"status": "PENDING_CURRENT_CACHE_GENERATION_LAST"},
               "upload_authorized": False, "query_dispatch_authorized": False, "gate_update_authorized": False}
    output_payloads.append((OUT / "device-transition-receipt-v1.json", json.dumps(receipt, sort_keys=True, indent=2).encode() + b"\n"))
    if write:
        for path, data in output_payloads:
            need(not path.exists() and not path.is_symlink(), "OUTPUT_PATH_ALREADY_EXISTS:" + str(path))
        for path, data in output_payloads:
            write_new(path, data)
    print(json.dumps({"status": receipt["status"] if write else "DRY_RUN_VALIDATION_PASSED", "raw_drafts": len(raw_records), "global": NEW_GLOBAL_REL,
                      "global_sha256": global_raw_sha, "shards": len(new_shards), "rows": total_rows,
                      "source_bytes": total_bytes, "transition_receipt": TRANSITION_REL}, sort_keys=True))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.prepare == args.dry_run: parser.error("choose exactly one of --prepare or --dry-run")
    prepare(write=args.prepare)
