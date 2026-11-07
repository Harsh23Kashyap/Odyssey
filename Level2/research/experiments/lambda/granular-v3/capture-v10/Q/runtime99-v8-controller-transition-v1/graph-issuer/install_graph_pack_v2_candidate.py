#!/usr/bin/env python3
"""Install the exact candidate-pack-v2 graph after a separate root decision.

Default operation is a read-only package preflight. Installation is available
only with --install plus a SHA-pinned root decision that binds the six package
members, the cap bootstrap beforeimage, the active 75d/60f successor, and a
full-GET source closure for that successor. The embedded V6 closure remains
predecessor provenance; it is never accepted as successor archive proof.

This tool has no cloud, deployment, invocation, query, or admission operation.
It does not roll back a partial install: each target write has durable intent
and terminal records, and the production validators run after all six writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PACK_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/candidate-pack-v2"
SCRIPT_REL = "Q/runtime99-v8-controller-transition-v1/graph-issuer/install_graph_pack_v2_candidate.py"
RUN_ROOT = "Q/runtime99-v8-controller-transition-v1/graph-issuer/install-runs-v1"
DECISION_SCHEMA = "runtime99-v8-controller-graph-install-decision-v1"
DECISION_STATUS = "ROOT_REVIEWED_V8_GRAPH_CANONICAL_INSTALL_V1"
SUCCESSOR_FREEZE_SHA = "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"
SUCCESSOR_BUILD_SHA = "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"
PREDECESSOR_FREEZE_SHA = "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"
PREDECESSOR_BUILD_SHA = "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"
EXPECTED_CAP_TARGETS = {
    "Q1-sf5-m10240-n1": 7,
    "Q3-sf2-m10240-n1": 9,
    "Q6-sf2-m10240-n1": 7,
    "Q6-sf5-m10240-n2": 6,
}
WRITE_ORDER = (
    "bridge_candidate", "bridge_review", "bridge_activation",
    "cap_candidate", "cap_review", "cap_activation",
)
MIB = 1024 * 1024


class Refusal(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise Refusal(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ref(path: str, raw: bytes) -> dict:
    return {"path": path, "bytes": len(raw), "sha256": sha(raw)}


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_path(root: Path, rel: str) -> Path:
    q = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not q.is_absolute() and q.as_posix() == rel
         and "\\" not in rel and all(part not in ("", ".", "..") for part in q.parts),
         "PATH_INVALID:" + str(rel))
    path = root
    for part in q.parts:
        path = path / part
        need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    return path


def read_bytes(root: Path, rel: str, limit: int = 32 * MIB) -> bytes:
    path = safe_path(root, rel)
    need(path.is_file(), "PATH_MISSING:" + rel)
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= limit, "PATH_TYPE_SIZE:" + rel)
    raw = path.read_bytes()
    after = path.stat()
    need(len(raw) == before.st_size == after.st_size
         and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_mtime_ns), "PATH_CHANGED:" + rel)
    return raw


def read_ref(root: Path, value: dict, limit: int = 32 * MIB) -> bytes:
    need(isinstance(value, dict) and set(value) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    raw = read_bytes(root, value["path"], limit)
    need(value == ref(value["path"], raw), "REF_MISMATCH:" + value["path"])
    return raw


def load_package(root: Path) -> tuple[dict, dict, dict[str, bytes]]:
    pack = root / PACK_REL
    descriptor_raw = read_bytes(root, PACK_REL + "/pack-descriptor-v1.json", 256 * 1024)
    descriptor = json.loads(descriptor_raw)
    need(descriptor.get("schema") == "runtime99-v8-controller-graph-candidate-pack-v1"
         and descriptor.get("status") == "Q_ONLY_PLANNED_NOT_INSTALLED"
         and descriptor.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "PACK_DESCRIPTOR_STATE")
    need(descriptor.get("canonical_writes_performed") is False
         and descriptor.get("activation_installed") is False
         and descriptor.get("deployment_authorized") is False
         and descriptor.get("campaign_admission") is False
         and descriptor.get("cloud_calls_performed") is False
         and descriptor.get("query_invoked") is False, "PACK_AUTHORITY_FLAGS")
    targets = descriptor.get("planned_targets")
    need(isinstance(targets, dict) and set(targets) == set(WRITE_ORDER), "PACK_TARGET_SET")
    beforeimages = descriptor.get("beforeimages")
    need(isinstance(beforeimages, list) and len(beforeimages) == 1, "PACK_BEFOREIMAGE_SET")
    before = beforeimages[0]
    need(before.get("role") == "cap-v5-bootstrap-preimage"
         and before.get("path") == "Q/runtime99-v8-controller-transition-v1/source-contract/bootstrap/candidate-v5.json",
         "PACK_BEFOREIMAGE_ROLE")
    before_raw = read_bytes(root, before["package_member"], 256 * 1024)
    need(ref(before["path"], before_raw) == {k: before[k] for k in ("path", "bytes", "sha256")},
         "PACK_BEFOREIMAGE_REF")
    member_names = descriptor.get("package_content_members_excluding_descriptor")
    need(isinstance(member_names, list) and len(member_names) == 7
         and len(member_names) == len(set(member_names)), "PACK_MEMBER_SET")
    member_bytes: dict[str, bytes] = {}
    for member in member_names:
        raw = read_bytes(root, member, 256 * 1024)
        member_bytes[member] = raw
    for name, row in targets.items():
        need(isinstance(row, dict) and row.get("canonical_path") == row.get("path")
             and row.get("package_member") in member_bytes, "PACK_TARGET_REF:" + name)
        raw = member_bytes[row["package_member"]]
        need(ref(row["canonical_path"], raw) == {
            "path": row["canonical_path"], "bytes": row["bytes"], "sha256": row["sha256"]
        }, "PACK_TARGET_HASH:" + name)
    need(before["package_member"] in member_bytes, "PACK_BEFOREIMAGE_MEMBER_MISSING")
    closure_refs = []
    for name in WRITE_ORDER:
        row = targets[name]
        doc = json.loads(member_bytes[row["package_member"]])
        closure_refs.append((doc.get("source_package_closure_ref"),
                             doc.get("source_package_closure_review_ref")))
    need(closure_refs and all(pair == closure_refs[0] for pair in closure_refs),
         "PACK_PREDECESSOR_CLOSURE_REFS_DIVERGE")
    predecessor_ref, predecessor_review_ref = closure_refs[0]
    need(isinstance(predecessor_ref, dict) and isinstance(predecessor_review_ref, dict),
         "PACK_PREDECESSOR_CLOSURE_REFS_MISSING")
    predecessor, predecessor_review = _validate_successor_closure(
        root, predecessor_ref, predecessor_review_ref,
        PREDECESSOR_FREEZE_SHA, PREDECESSOR_BUILD_SHA)
    need(predecessor.get("schema") == "runtime99-source-package-v6-remote-closure-candidate-v1"
         and predecessor.get("status") ==
         "V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and predecessor_review.get("schema") == "runtime99-source-package-v6-s3-preservation-review-v1"
         and predecessor_review.get("status") == "ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
         "PACK_PREDECESSOR_CLOSURE_NOT_V6")
    return descriptor, before, member_bytes


def _validate_successor_closure(root: Path, closure_ref: dict, review_ref: dict,
                                freeze_sha: str, build_sha: str) -> tuple[dict, dict]:
    closure_raw = read_ref(root, closure_ref, 2 * MIB)
    closure = json.loads(closure_raw)
    need(isinstance(closure.get("schema"), str)
         and closure["schema"].startswith("runtime99-source-package-v")
         and "remote-closure" in closure["schema"], "SUCCESSOR_CLOSURE_SCHEMA")
    need(closure.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and closure.get("source_freeze_sha256") == freeze_sha
         and closure.get("build_manifest_sha256") == build_sha,
         "SUCCESSOR_CLOSURE_SOURCE_BUILD_BINDING")
    need(closure.get("status", "").endswith("FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION")
         and closure.get("full_qualification_claim") is False
         and closure.get("campaign_admission") is False
         and closure.get("deployment_authorized") is False
         and closure.get("query_invoked") is False
         and closure.get("lambda_invoked") is False
         and closure.get("reserve_access") is False, "SUCCESSOR_CLOSURE_STATE")
    objects = closure.get("objects")
    need(isinstance(objects, list) and objects, "SUCCESSOR_CLOSURE_OBJECTS")
    for obj in objects:
        get = obj.get("get") if isinstance(obj, dict) else None
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and isinstance(get, dict) and get.get("http_status") == 200
             and get.get("body_sha256") == obj.get("sha256")
             and get.get("body_bytes") == obj.get("bytes")
             and get.get("content_length") == obj.get("bytes")
             and isinstance(get.get("request_id"), str) and get["request_id"],
             "SUCCESSOR_CLOSURE_FULL_GET_OBJECT")
    members = closure.get("members")
    need(isinstance(members, list) and len(members) == closure.get("member_count")
         and len({row.get("archive_member") for row in members if isinstance(row, dict)}) == len(members),
         "SUCCESSOR_CLOSURE_MEMBER_SET")
    for row in members:
        need(isinstance(row, dict) and row.get("verified") is True
             and type(row.get("bytes")) is int and row["bytes"] >= 0
             and isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64
             and type(row.get("mode")) is int and 0 <= row["mode"] <= 0o777,
             "SUCCESSOR_CLOSURE_MEMBER_AUDIT")
    source_archive = closure.get("source_archive")
    member_audit = source_archive.get("member_audit") if isinstance(source_archive, dict) else None
    need(isinstance(source_archive, dict)
         and source_archive.get("full_get_sha256_verified") is True
         and type(source_archive.get("bytes")) is int and source_archive["bytes"] > 0
         and isinstance(source_archive.get("sha256"), str) and len(source_archive["sha256"]) == 64
         and isinstance(source_archive.get("get_request_id"), str) and source_archive["get_request_id"]
         and isinstance(member_audit, dict)
         and isinstance(member_audit.get("status"), str)
         and "MEMBERS_VERIFIED" in member_audit["status"]
         and member_audit.get("member_count") == source_archive.get("member_count") == len(members)
         and member_audit.get("raw_bytes") == closure.get("raw_bytes")
         and member_audit.get("members") == members,
         "SUCCESSOR_SOURCE_ARCHIVE_WHOLE_GET_AUDIT")
    archive_objects = [obj for obj in objects if obj.get("sha256") == source_archive["sha256"]]
    need(len(archive_objects) == 1 and archive_objects[0].get("bytes") == source_archive["bytes"]
         and archive_objects[0].get("get", {}).get("request_id") == source_archive["get_request_id"],
         "SUCCESSOR_SOURCE_ARCHIVE_OBJECT_BINDING")
    by_member = {row["archive_member"]: row for row in members}
    need(by_member.get("controls/evidence/source/freeze.json", {}).get("sha256") == freeze_sha
         and by_member.get("controls/evidence/build/manifest.json", {}).get("sha256") == build_sha,
         "SUCCESSOR_SOURCE_ARCHIVE_CONTROL_BINDING")
    need(closure.get("root_preservation_review_ref") == review_ref,
         "SUCCESSOR_CLOSURE_ROOT_REVIEW_REF")
    review_raw = read_ref(root, review_ref, 2 * MIB)
    review = json.loads(review_raw)
    need(isinstance(review.get("schema"), str)
         and "source-package" in review["schema"]
         and review.get("status", "").startswith("ROOT_APPROVED_RUNTIME99_")
         and review.get("source_freeze_sha256") == freeze_sha
         and review.get("build_manifest_sha256") == build_sha
         and review.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and review.get("campaign_admission") is False
         and review.get("deployment_authorized") is False
         and review.get("query_invoked") is False
         and review.get("lambda_invoked") is False
         and review.get("reserve_access") is False, "SUCCESSOR_CLOSURE_REVIEW_STATE")
    expected_objects = [
        {key: obj[key] for key in ("path", "bytes", "sha256", "object_name")}
        for obj in objects if obj.get("path") != review_ref["path"]
    ]
    need(review.get("approved_object_refs") == expected_objects,
         "SUCCESSOR_CLOSURE_REVIEW_OBJECT_BINDING")
    return closure, review


def validate_review_decision(root: Path, decision_path: str, expected_sha: str,
                             descriptor: dict, before: dict, member_bytes: dict[str, bytes]) -> dict:
    raw = read_bytes(root, decision_path, 512 * 1024)
    need(sha(raw) == expected_sha, "ROOT_INSTALL_DECISION_SHA")
    decision = json.loads(raw)
    need(decision.get("schema") == DECISION_SCHEMA and decision.get("status") == DECISION_STATUS
         and decision.get("mode") == "LOCAL_CANONICAL_GRAPH_INSTALL_ONLY"
         and decision.get("campaign_id") == "lambda-granular-v3-capture-r10"
         and decision.get("reviewed_by") == "root", "ROOT_INSTALL_DECISION_STATE")
    need(decision.get("descriptor_ref") == ref(PACK_REL + "/pack-descriptor-v1.json",
                                                  read_bytes(root, PACK_REL + "/pack-descriptor-v1.json", 256 * 1024)),
         "ROOT_DECISION_DESCRIPTOR_BINDING")
    installer_raw = read_bytes(root, SCRIPT_REL, 2 * MIB)
    need(decision.get("installer_ref") == ref(SCRIPT_REL, installer_raw),
         "ROOT_DECISION_INSTALLER_SOURCE_BINDING")
    need(decision.get("planned_targets") == descriptor["planned_targets"],
         "ROOT_DECISION_SIX_TARGET_BINDING")
    need(decision.get("bootstrap_beforeimage_ref") == {
        "path": before["path"], "bytes": before["bytes"], "sha256": before["sha256"]
    }, "ROOT_DECISION_BOOTSTRAP_BINDING")
    bridge_member = descriptor["planned_targets"]["bridge_candidate"]["package_member"]
    bridge = json.loads(member_bytes[bridge_member])
    freeze_ref = bridge.get("successor_freeze_ref")
    build_ref = bridge.get("successor_build_ref")
    need(freeze_ref == decision.get("successor_source_freeze_ref")
         and build_ref == decision.get("successor_build_ref"), "ROOT_DECISION_SUCCESSOR_BINDING")
    need(freeze_ref.get("sha256") == SUCCESSOR_FREEZE_SHA
         and build_ref.get("sha256") == SUCCESSOR_BUILD_SHA, "SUCCESSOR_PINNED_IDENTITY")
    freeze_raw = read_ref(root, freeze_ref, 32 * MIB)
    current_freeze = read_bytes(root, "evidence/source/freeze.json", 32 * MIB)
    need(freeze_raw == current_freeze, "SUCCESSOR_FREEZE_NOT_CURRENT")
    build_raw = read_ref(root, build_ref, 2 * MIB)
    current_build = read_bytes(root, "evidence/build/manifest.json", 2 * MIB)
    need(build_raw == current_build, "SUCCESSOR_BUILD_NOT_CURRENT")
    build = json.loads(build_raw)
    need(build.get("source_freeze_sha256") == freeze_ref["sha256"]
         and build.get("package_sha256") == "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
         and build.get("telemetry_layer_sha256") == "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
         "SUCCESSOR_BUILD_NATIVE_IDENTITY")
    closure_ref = decision.get("successor_archive_closure_ref")
    closure_review_ref = decision.get("successor_archive_root_review_ref")
    need(isinstance(closure_ref, dict) and isinstance(closure_review_ref, dict),
         "SUCCESSOR_ARCHIVE_REFS_REQUIRED")
    closure, closure_review = _validate_successor_closure(root, closure_ref, closure_review_ref,
                                                          freeze_ref["sha256"], build_ref["sha256"])
    need(decision.get("successor_archive_binding") == {
        "closure_ref": closure_ref,
        "root_review_ref": closure_review_ref,
        "closure_status": closure["status"],
        "root_review_status": closure_review["status"],
    }, "ROOT_DECISION_SUCCESSOR_ARCHIVE_BINDING")
    authority = decision.get("authority")
    need(authority == {
        "canonical_graph_install": True,
        "campaign_admission": False,
        "deployment_authorized": False,
        "cloud_calls": False,
        "lambda_invoked": False,
        "query_invoked": False,
        "reserve_access": False,
    }, "ROOT_DECISION_AUTHORITY")
    return {"ref": ref(decision_path, raw), "decision": decision,
            "successor_freeze_ref": freeze_ref, "successor_build_ref": build_ref,
            "successor_archive_closure_ref": closure_ref,
            "successor_archive_root_review_ref": closure_review_ref}


def check_targets_before_write(root: Path, descriptor: dict, before: dict, member_bytes: dict[str, bytes]) -> None:
    before_path = before["path"]
    current_bootstrap = read_bytes(root, before_path, 256 * 1024)
    need(ref(before_path, current_bootstrap) == {
        "path": before_path, "bytes": before["bytes"], "sha256": before["sha256"]
    }, "BOOTSTRAP_BEFOREIMAGE_CHANGED")
    for name, row in descriptor["planned_targets"].items():
        target = safe_path(root, row["canonical_path"])
        if name == "cap_candidate":
            need(target.is_file(), "CAP_BOOTSTRAP_TARGET_MISSING")
            actual = target.read_bytes()
            need(actual == current_bootstrap, "CAP_BOOTSTRAP_TARGET_MISMATCH")
        else:
            need(not target.exists(), "TARGET_ALREADY_EXISTS:" + row["canonical_path"])
        need(member_bytes[row["package_member"]] is not None, "TARGET_MEMBER_NOT_LOADED")


def write_exclusive(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def write_replace(path: Path, raw: bytes) -> None:
    need(not path.is_symlink() and path.is_file(), "CAP_REPLACE_TARGET_UNSAFE")
    temp = path.with_name(path.name + ".install-tmp-" + uuid.uuid4().hex)
    write_exclusive(temp, raw)
    os.replace(temp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def write_json_exclusive(root: Path, rel: str, value: dict) -> None:
    write_exclusive(safe_path(root, rel), canonical(value))


def run_production_validators(root: Path) -> dict:
    sys.path.insert(0, str(root / "python"))
    import readiness_cell_cap_extension
    import runtime99_controller_bridge

    source_transition = runtime99_controller_bridge._verify_source_transition(root)
    bridge = runtime99_controller_bridge.validate_active_bridge_authority(root)
    config = json.loads(read_bytes(root, "config/campaign.json", 2 * MIB))
    epoch = json.loads(read_bytes(root, "python/readiness_budget_epoch_contract.json", 2 * MIB))
    current = {cell: count + 2 for cell, count in epoch["scope"]["baseline_current_campaign_dispatches"].items()}
    amendment = json.loads(read_bytes(root, "python/readiness_cell_cap_amendment.json", 128 * 1024))
    prior = {row["cell_id"]: row["new_cell_cap"] for row in amendment.get("cells", [])}
    caps = readiness_cell_cap_extension.apply_readiness_cell_cap_extension(root, config, current, prior)
    need(source_transition.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION",
         "POSTWRITE_SOURCE_TRANSITION_VALIDATOR")
    need(bridge.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED",
         "POSTWRITE_BRIDGE_VALIDATOR")
    need(len(caps) == 40 and all(caps.get(key) == value for key, value in EXPECTED_CAP_TARGETS.items())
         and config.get("attempt_ceiling") == 15584, "POSTWRITE_CAP_VALIDATOR")
    return {"source_transition_status": source_transition.get("status"),
            "bridge_status": bridge.get("status"),
            "runtime_source_freeze_sha256": bridge.get("runtime_source_freeze_sha256"),
            "runtime_build_manifest_sha256": bridge.get("runtime_build_manifest_sha256"),
            "controller_source_freeze_sha256": bridge.get("controller_source_freeze_sha256"),
            "controller_build_manifest_sha256": bridge.get("controller_build_manifest_sha256"),
            "caps_count": len(caps), "target_caps": EXPECTED_CAP_TARGETS,
            "shared_readiness_ceiling": 231, "global_attempt_ceiling": 15584,
            "campaign_admission": False, "deployment_authorized": False,
            "lambda_invoked": False, "query_invoked": False}


def install(root: Path, decision_path: str, decision_sha: str) -> dict:
    # All validation that can fail without a write happens before the lock and
    # is repeated under the campaign lock before any canonical mutation.
    descriptor, before, members = load_package(root)
    decision = validate_review_decision(root, decision_path, decision_sha, descriptor, before, members)
    check_targets_before_write(root, descriptor, before, members)
    sys.path.insert(0, str(root / "python"))
    from actions import campaign_lock
    with campaign_lock(root):
        descriptor, before, members = load_package(root)
        decision = validate_review_decision(root, decision_path, decision_sha, descriptor, before, members)
        check_targets_before_write(root, descriptor, before, members)
        # Preserve the current bootstrap before opening the write journal. A
        # conflicting history path refuses without leaving a misleading STARTED.
        history_rel = RUN_ROOT + "/history/bootstrap-cap-v5-" + before["sha256"] + ".json"
        history = safe_path(root, history_rel)
        old_cap = read_bytes(root, before["path"], 256 * 1024)
        if history.exists():
            need(read_bytes(root, history_rel, 256 * 1024) == old_cap,
                 "CAP_HISTORY_ALREADY_DIFFERS")
        else:
            write_exclusive(history, old_cap)
        run_id = uuid.uuid4().hex
        run_rel = RUN_ROOT + "/" + run_id
        run_dir = safe_path(root, run_rel)
        run_dir.mkdir(parents=True, exist_ok=False)
        started = {"schema": "runtime99-v8-controller-graph-install-started-v1",
                   "status": "STARTED", "run_id": run_id,
                   "script_ref": ref(SCRIPT_REL, read_bytes(root, SCRIPT_REL, 2 * MIB)),
                   "decision_ref": decision["ref"], "descriptor_ref": ref(
                       PACK_REL + "/pack-descriptor-v1.json",
                       read_bytes(root, PACK_REL + "/pack-descriptor-v1.json", 256 * 1024)),
                   "targets": descriptor["planned_targets"],
                   "successor_archive_closure_ref": decision["successor_archive_closure_ref"],
                   "successor_archive_root_review_ref": decision["successor_archive_root_review_ref"],
                   "campaign_admission": False, "deployment_authorized": False,
                   "cloud_calls": False, "lambda_invoked": False, "query_invoked": False,
                   "started_utc": datetime.now(timezone.utc).isoformat()}
        write_json_exclusive(root, run_rel + "/started.json", started)
        completed = []
        try:
            for ordinal, name in enumerate(WRITE_ORDER, 1):
                row = descriptor["planned_targets"][name]
                target_rel = row["canonical_path"]
                target = safe_path(root, target_rel)
                raw = members[row["package_member"]]
                intent_rel = f"{run_rel}/write-{ordinal:02d}-intent.json"
                terminal_rel = f"{run_rel}/write-{ordinal:02d}-terminal.json"
                intent = {"schema": "runtime99-v8-controller-graph-write-intent-v1",
                          "status": "WRITE_STARTED", "ordinal": ordinal, "target_name": name,
                          "target_path": target_rel, "target_ref": ref(target_rel, raw),
                          "preimage_ref": before if name == "cap_candidate" else None,
                          "run_id": run_id, "decision_ref": decision["ref"],
                          "campaign_admission": False, "deployment_authorized": False}
                write_json_exclusive(root, intent_rel, intent)
                try:
                    if name == "cap_candidate":
                        write_replace(target, raw)
                    else:
                        write_exclusive(target, raw)
                    actual = read_bytes(root, target_rel, 256 * 1024)
                    need(actual == raw, "WRITE_READBACK_MISMATCH:" + target_rel)
                    terminal = {"schema": "runtime99-v8-controller-graph-write-terminal-v1",
                                "status": "WRITE_SUCCEEDED", "ordinal": ordinal,
                                "target_name": name, "target_ref": ref(target_rel, actual),
                                "intent_ref": ref(intent_rel, read_bytes(root, intent_rel, 256 * 1024)),
                                "run_id": run_id, "completed_utc": datetime.now(timezone.utc).isoformat()}
                    write_json_exclusive(root, terminal_rel, terminal)
                    completed.append(terminal["target_ref"])
                except BaseException as exc:
                    failure = {"schema": "runtime99-v8-controller-graph-write-terminal-v1",
                               "status": "WRITE_FAILED_PARTIAL_STATE_RETAINED", "ordinal": ordinal,
                               "target_name": name, "target_path": target_rel,
                               "intent_ref": ref(intent_rel, read_bytes(root, intent_rel, 256 * 1024)),
                               "error_type": type(exc).__name__, "error": str(exc)[:500],
                               "run_id": run_id, "failed_utc": datetime.now(timezone.utc).isoformat()}
                    failure_rel = terminal_rel if not safe_path(root, terminal_rel).exists() else f"{run_rel}/write-{ordinal:02d}-failure.json"
                    write_json_exclusive(root, failure_rel, failure)
                    raise
            validation = run_production_validators(root)
            terminal = {"schema": "runtime99-v8-controller-graph-install-terminal-v1",
                        "status": "LOCAL_GRAPH_INSTALLED_AND_PRODUCTION_VALIDATORS_PASSED_NOT_ADMISSION",
                        "run_id": run_id, "started_ref": ref(run_rel + "/started.json",
                            read_bytes(root, run_rel + "/started.json", 512 * 1024)),
                        "decision_ref": decision["ref"], "written_refs": completed,
                        "history_ref": ref(history_rel, read_bytes(root, history_rel, 256 * 1024)),
                        "production_validation": validation,
                        "campaign_admission": False, "deployment_authorized": False,
                        "cloud_calls": False, "lambda_invoked": False, "query_invoked": False,
                        "completed_utc": datetime.now(timezone.utc).isoformat()}
            write_json_exclusive(root, run_rel + "/terminal.json", terminal)
            return terminal
        except BaseException as exc:
            failure = {"schema": "runtime99-v8-controller-graph-install-terminal-v1",
                       "status": "FAILED_PARTIAL_STATE_RETAINED_REVIEW_REQUIRED",
                       "run_id": run_id, "decision_ref": decision["ref"],
                       "completed_write_refs": completed, "history_ref": ref(
                           history_rel, read_bytes(root, history_rel, 256 * 1024)),
                       "error_type": type(exc).__name__, "error": str(exc)[:500],
                       "campaign_admission": False, "deployment_authorized": False,
                       "cloud_calls": False, "lambda_invoked": False, "query_invoked": False,
                       "failed_utc": datetime.now(timezone.utc).isoformat()}
            failure_rel = run_rel + "/terminal.json"
            if safe_path(root, failure_rel).exists():
                failure_rel = run_rel + "/terminal-failure.json"
            write_json_exclusive(root, failure_rel, failure)
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--decision")
    parser.add_argument("--decision-sha256")
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args(argv)
    root = args.root.resolve(strict=True)
    try:
        if not args.install:
            need(not args.decision and not args.decision_sha256, "DECISION_ARGS_REQUIRE_INSTALL")
            descriptor, before, members = load_package(root)
            check_targets_before_write(root, descriptor, before, members)
            print(json.dumps({"status": "PACKAGE_PREFLIGHT_PASS_ROOT_INSTALL_DECISION_REQUIRED",
                              "pack_descriptor_ref": ref(PACK_REL + "/pack-descriptor-v1.json",
                                  read_bytes(root, PACK_REL + "/pack-descriptor-v1.json", 256 * 1024)),
                              "target_count": len(descriptor["planned_targets"]),
                              "beforeimage_ref": {"path": before["path"], "bytes": before["bytes"],
                                                  "sha256": before["sha256"]},
                              "predecessor_closure_ref": json.loads(members[
                                  descriptor["planned_targets"]["bridge_candidate"]["package_member"]
                              ]).get("source_package_closure_ref"),
                              "canonical_writes_performed": False,
                              "activation_installed": False, "campaign_admission": False,
                              "deployment_authorized": False, "query_invoked": False}, sort_keys=True))
            return 0
        need(args.decision and args.decision_sha256, "ROOT_DECISION_REQUIRED")
        result = install(root, args.decision, args.decision_sha256)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Refusal, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "canonical_writes_performed": False if not args.install else "unknown_after_started",
                          "campaign_admission": False, "deployment_authorized": False,
                          "query_invoked": False}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
