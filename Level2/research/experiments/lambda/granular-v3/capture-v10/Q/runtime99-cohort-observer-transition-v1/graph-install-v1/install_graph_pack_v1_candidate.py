#!/usr/bin/env python3
"""Install the exact cohort-observer graph candidate after a separate root decision.

Default operation is a read-only package preflight. Installation requires a
separate SHA-pinned root decision binding all six targets, the V6 bootstrap,
the current successor and the exact replayed V9 source closure.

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
PACK_REL = "Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/candidate-pack-v1"
SCRIPT_REL = "Q/runtime99-cohort-observer-transition-v1/graph-install-v1/install_graph_pack_v1_candidate.py"
RUN_ROOT = "Q/runtime99-cohort-observer-transition-v1/graph-install-v1/install-runs-v1"
DECISION_SCHEMA = "runtime99-cohort-observer-graph-install-decision-v1"
DECISION_STATUS = "ROOT_REVIEWED_COHORT_OBSERVER_GRAPH_CANONICAL_INSTALL_V1"
SUCCESSOR_FREEZE_SHA = "7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1"
SUCCESSOR_BUILD_SHA = "20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811"
PREDECESSOR_FREEZE_SHA = ""
PREDECESSOR_BUILD_SHA = ""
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
TRI = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
CAP_BOOT_REL = "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json"
EXPECTED_TARGETS = {
    "bridge_candidate": TRI + "/controller-runtime99-bridge-candidate-v3/bridge-candidate-v3.json",
    "bridge_review": TRI + "/controller-runtime99-bridge-candidate-v3/root-review-v3.json",
    "bridge_activation": TRI + "/controller-runtime99-bridge-candidate-v3/activation-v3.json",
    "cap_candidate": TRI + "/candidate-v6.json",
    "cap_review": TRI + "/root-review-v6.json",
    "cap_activation": TRI + "/activation-v6.json",
}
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


V9_FINALIZER_REL = "Q/runtime99-cohort-observer-transition-v1/source-package-v1/finalize_runtime99_source_package_v9_candidate.py"
V9_FINALIZER_SHA = "41d511207c1ad545189d91bef444b567d246a81aa260aef875dba3a8fb8251a6"


def load_v9_finalizer(root: Path, module_name: str = "_pinned_v9_finalizer"):
    import types
    raw = read_bytes(root, V9_FINALIZER_REL, 2 * MIB)
    need(sha(raw) == V9_FINALIZER_SHA, "V9_FINALIZER_PIN")
    module = types.ModuleType(module_name)
    module.__file__ = str(root / V9_FINALIZER_REL)
    exec(compile(raw, module.__file__, "exec"), module.__dict__)
    return module


def load_package(root: Path) -> tuple[dict, dict, dict[str, bytes]]:
    pack = root / PACK_REL
    descriptor_raw = read_bytes(root, PACK_REL + "/pack-descriptor-v1.json", 256 * 1024)
    descriptor = json.loads(descriptor_raw)
    need(descriptor.get("schema") == "runtime99-cohort-observer-graph-candidate-pack-v1"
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
    validate_target_map(targets)
    beforeimages = descriptor.get("beforeimages")
    need(isinstance(beforeimages, list) and len(beforeimages) == 1, "PACK_BEFOREIMAGE_SET")
    before = beforeimages[0]
    need(before.get("role") == "cap-v6-bootstrap-preimage"
         and before.get("path") == "Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json",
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
    # Replay the exact frozen V9 finalizer. Its own SHA is pinned below by the
    # root decision; compare its complete locally reconstructed closure bytes.
    closure_raw = read_ref(root, predecessor_ref, 2 * MIB)
    closure = json.loads(closure_raw)
    module = load_v9_finalizer(root)
    need(module.validate(root) == closure, "V9_CLOSURE_REPLAY_MISMATCH")
    need(closure.get("source_freeze_sha256") == SUCCESSOR_FREEZE_SHA
         and closure.get("build_manifest_sha256") == SUCCESSOR_BUILD_SHA
         and closure.get("member_count") == 99, "V9_CLOSURE_SUCCESSOR_BINDING")
    predecessor_review = json.loads(read_ref(root, predecessor_review_ref, 2 * MIB))
    need(closure.get("root_preservation_review_ref") == predecessor_review_ref, "V9_REVIEW_REF_BINDING")
    return descriptor, before, member_bytes


def _validate_successor_closure(root: Path, closure_ref: dict, review_ref: dict,
                                freeze_sha: str, build_sha: str) -> tuple[dict, dict]:
    closure_raw = read_ref(root, closure_ref, 2 * MIB)
    closure = json.loads(closure_raw)
    module = load_v9_finalizer(root, "_pinned_v9_finalizer_review")
    need(module.validate(root) == closure, "V9_CLOSURE_REPLAY_MISMATCH")
    need(closure.get("source_freeze_sha256") == freeze_sha
         and closure.get("build_manifest_sha256") == build_sha
         and closure.get("member_count") == 99, "V9_CLOSURE_SOURCE_BINDING")
    need(closure.get("root_preservation_review_ref") == review_ref, "V9_CLOSURE_REVIEW_REF")
    review = json.loads(read_ref(root, review_ref, 2 * MIB))
    return closure, review


def validate_target_map(targets: dict) -> None:
    need(isinstance(targets, dict) and set(targets) == set(EXPECTED_TARGETS)
         and all(isinstance(row, dict) for row in targets.values())
         and {name: row.get("canonical_path") for name, row in targets.items()} == EXPECTED_TARGETS,
         "PACK_CANONICAL_TARGETS")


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
            if target.exists():
                need(target.is_file() and not target.is_symlink(), "CAP_TARGET_UNSAFE")
                actual = read_bytes(root, row["canonical_path"], 256 * 1024)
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
        history_rel = RUN_ROOT + "/history/bootstrap-cap-v6-" + before["sha256"] + ".json"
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
        started = {"schema": "runtime99-cohort-observer-graph-install-started-v1",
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
                intent = {"schema": "runtime99-cohort-observer-graph-write-intent-v1",
                          "status": "WRITE_STARTED", "ordinal": ordinal, "target_name": name,
                          "target_path": target_rel, "target_ref": ref(target_rel, raw),
                          "preimage_ref": before if name == "cap_candidate" else None,
                          "run_id": run_id, "decision_ref": decision["ref"],
                          "campaign_admission": False, "deployment_authorized": False}
                write_json_exclusive(root, intent_rel, intent)
                try:
                    if name == "cap_candidate":
                        if target.exists():
                            write_replace(target, raw)
                        else:
                            write_exclusive(target, raw)
                    else:
                        write_exclusive(target, raw)
                    actual = read_bytes(root, target_rel, 256 * 1024)
                    need(actual == raw, "WRITE_READBACK_MISMATCH:" + target_rel)
                    terminal = {"schema": "runtime99-cohort-observer-graph-write-terminal-v1",
                                "status": "WRITE_SUCCEEDED", "ordinal": ordinal,
                                "target_name": name, "target_ref": ref(target_rel, actual),
                                "intent_ref": ref(intent_rel, read_bytes(root, intent_rel, 256 * 1024)),
                                "run_id": run_id, "completed_utc": datetime.now(timezone.utc).isoformat()}
                    write_json_exclusive(root, terminal_rel, terminal)
                    completed.append(terminal["target_ref"])
                except BaseException as exc:
                    failure = {"schema": "runtime99-cohort-observer-graph-write-terminal-v1",
                               "status": "WRITE_FAILED_PARTIAL_STATE_RETAINED", "ordinal": ordinal,
                               "target_name": name, "target_path": target_rel,
                               "intent_ref": ref(intent_rel, read_bytes(root, intent_rel, 256 * 1024)),
                               "error_type": type(exc).__name__, "error": str(exc)[:500],
                               "run_id": run_id, "failed_utc": datetime.now(timezone.utc).isoformat()}
                    failure_rel = terminal_rel if not safe_path(root, terminal_rel).exists() else f"{run_rel}/write-{ordinal:02d}-failure.json"
                    write_json_exclusive(root, failure_rel, failure)
                    raise
            validation = run_production_validators(root)
            terminal = {"schema": "runtime99-cohort-observer-graph-install-terminal-v1",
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
            failure = {"schema": "runtime99-cohort-observer-graph-install-terminal-v1",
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
