#!/usr/bin/env python3
"""Root-reviewed, crash-reconcilable executor for eligible historical bodies.

Default invocation is preflight only. Actual unlink requires --execute and a
separate execution review pinning these exact source and input bytes.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import sys
from datetime import datetime, timezone

HERE = pathlib.Path(__file__).resolve().parent
CAP = HERE.parents[1]
BRIDGE_REL = "Q/historical-inactive-artifact-release-bridge-v1/release_bridge_v2.py"
BRIDGE_SHA = "b22b9fe9fae8936a429925426858c85e503f2742c0b15c998adb45c365e3c5ad"
RUN_REL = "Q/historical-inactive-artifact-release-bridge-v1/executor-run-v1"
EXEC_REVIEW_SCHEMA = "historical-inactive-archive-release-executor-review-v1"
EXEC_REVIEW_STATUS = "ROOT_REVIEWED_EXACT_ARCHIVE_RELEASE_EXECUTOR_V1"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canon(value) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def ref_file(path: pathlib.Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("PINNED_FILE_INVALID")
    raw = path.read_bytes()
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw), "sha256": sha(raw)}


def read_cli_file(rel: str, max_bytes: int = 8 * 1024 * 1024) -> tuple[bytes, dict]:
    p = pathlib.PurePosixPath(rel)
    if not rel or p.is_absolute() or ".." in p.parts or "\\" in rel:
        raise ValueError("CLI_PATH_INVALID")
    path = CAP / p
    current = CAP
    for part in p.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("CLI_PATH_SYMLINK")
    if not path.is_file() or path.stat().st_size > max_bytes:
        raise ValueError("CLI_FILE_MISSING_OR_SIZE")
    raw = path.read_bytes()
    return raw, {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def load_bridge(expected_ref: dict):
    rel = BRIDGE_REL
    path = CAP / rel
    actual = ref_file(path)
    if actual != expected_ref or expected_ref.get("path") != rel or expected_ref.get("sha256") != BRIDGE_SHA or path.is_symlink():
        raise ValueError("BRIDGE_SOURCE_PIN_MISMATCH")
    raw = path.read_bytes()
    spec = importlib.util.spec_from_loader("pinned_release_bridge_v1", loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def load_helper(bridge):
    return bridge.pinned_helper()


def authorized_missing_paths(rows: list[dict], journal: dict[str, list[dict]]) -> set[str]:
    eligible = {row["path"] for row in rows if row.get("release_eligible") is True}
    allowed = set()
    for rel in eligible:
        events = journal.get(rel, [])
        if any(e.get("status") in ("UNLINK_STARTED", "UNLINK_COMPLETED", "UNLINK_RECONCILED_ABSENT_AFTER_STARTED") for e in events):
            allowed.add(rel)
    return allowed


def write_exclusive(path: pathlib.Path, raw: bytes) -> dict:
    rel = path.relative_to(CAP)
    current = CAP
    for part in rel.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise ValueError("SIDECAR_PARENT_SYMLINK")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
            raise ValueError("SIDECAR_DRIFT:" + path.name)
    else:
        tmp = path.with_name(path.name + ".tmp")
        if tmp.exists() or tmp.is_symlink():
            if tmp.is_symlink() or not tmp.is_file() or tmp.read_bytes() != raw:
                raise ValueError("SIDECAR_TEMP_DRIFT:" + tmp.name)
        else:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                view = memoryview(raw)
                while view:
                    n = os.write(fd, view)
                    if n <= 0:
                        raise OSError("SHORT_WRITE")
                    view = view[n:]
                os.fsync(fd)
            finally:
                os.close(fd)
        os.link(tmp, path)
        os.unlink(tmp)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw), "sha256": sha(raw)}


def persist_evidence(run_dir: pathlib.Path, bindings_ref: dict, bindings_raw: bytes,
                     execution_review_ref: dict, execution_review_raw: bytes, bridge, facts: dict) -> dict:
    refs = facts["refs"]
    evidence_names = ("inventory", "adoption", "review", "target_manifest", "workflow", "run_receipt",
                      "action_started", "action_terminal", "member_audit", "strict_result", "runtime_index", "build_manifest")
    copies = {}
    for name in evidence_names:
        raw, _ = bridge.exact_file(refs[name])
        copies[name] = write_exclusive(run_dir / "evidence" / (name + ".json" if name != "workflow" else "workflow.yml"), raw)
    copies["bindings"] = write_exclusive(run_dir / "bindings.json", bindings_raw)
    copies["execution_review"] = write_exclusive(run_dir / "execution-review.json", execution_review_raw)
    copies["bridge_source"] = write_exclusive(run_dir / "release_bridge_v2.py", (CAP / BRIDGE_REL).read_bytes())
    copies["executor_source"] = write_exclusive(run_dir / "release_executor_v2.py", pathlib.Path(__file__).read_bytes())
    copies["executor_test"] = write_exclusive(run_dir / "test_release_executor_v2.py", (HERE / "test_release_executor_v2.py").read_bytes())

    inventory, _ = bridge._json_ref(refs["inventory"])
    target, _ = bridge._json_ref(refs["target_manifest"])
    audit, _ = bridge._json_ref(refs["member_audit"])
    member_manifest_ref = target.get("member_manifest_ref")
    if not isinstance(member_manifest_ref, dict):
        raise ValueError("TARGET_MEMBER_MANIFEST_REF_MISSING")
    member_manifest_raw, _ = bridge.exact_file(member_manifest_ref)
    copies["target_member_manifest"] = write_exclusive(run_dir / "evidence" / "target-member-manifest.json", member_manifest_raw)
    obj = target["object"]
    restore = {"schema_version": "historical-inactive-archive-restore-sidecar-v1",
        "status": "ROOT_REVIEWED_EXACT_REMOTE_ARCHIVE_FULL_GET_AND_ALL_MEMBERS_VERIFIED",
        "campaign_id": inventory.get("campaign_id"), "remote_object": obj,
        "expected_bucket_owner": obj.get("expected_bucket_owner"), "region": obj.get("region"),
        "inventory_ref": refs["inventory"], "target_manifest_ref": refs["target_manifest"],
        "target_member_manifest_ref": member_manifest_ref,
        "bindings_ref": bindings_ref,
        "member_audit_ref": refs["member_audit"], "adoption_ref": refs["adoption"],
        "hosted_run_receipt_ref": refs["run_receipt"], "hosted_action_terminal_ref": refs["action_terminal"],
        "release_review_ref": refs["review"], "execution_review_ref": execution_review_ref,
        "archive_sha256": audit["object"].get("archive_sha256"),
        "archive_bytes": audit["object"].get("bytes", audit["object"].get("content_length")),
        "member_count": audit["member_count"], "logical_bytes": audit["logical_bytes"],
        "retained_context_count": inventory.get("context_member_count"),
        "excluded_and_retained_locally": inventory.get("excluded_and_retained_locally", []),
        "restore_method": "Fetch the exact versioned S3 object with ExpectedBucketOwner; verify full object SHA/length and every member against the archived inventory before restoring any file, then restore only the selected paths with recorded mode, uid, gid, and mtime and verify each identity.",
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "reserve_access": False}
    restore_ref = write_exclusive(run_dir / "remote-restore-sidecar.json", canon(restore))
    return {"copies": copies, "restore_ref": restore_ref, "inventory": inventory,
            "members": audit["members"], "remote_object": obj}


def verify_active(bridge, refs: dict, inventory: dict) -> None:
    strict, _ = bridge._json_ref(refs["strict_result"])
    index, _ = bridge._json_ref(refs["runtime_index"])
    build, _ = bridge._json_ref(refs["build_manifest"])
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise ValueError("CURRENT_STRICT_RESULT_CHANGED")
    g = index.get("generation", {})
    if g.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084" or g.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b":
        raise ValueError("CURRENT_RUNTIME_INDEX_CHANGED")
    lam = build["lambda_dir"]
    expected = [
        (build["worker_package_path"], build["package_sha256"]),
        (build["telemetry_layer_path"], build["telemetry_layer_sha256"]),
        (lam + "/bootstrap/bootstrap", build["bootstrap_sha256"]),
        (lam + "/telemetry-extension/bootstrap", build["extension_sha256"]),
        (str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher"), build["launcher_sha256"]),
    ]
    if len(inventory.get("current_native_artifact_refs", [])) != 5:
        raise ValueError("CURRENT_NATIVE_SET_CHANGED")
    for (rel, expected_sha), ref in zip(expected, inventory["current_native_artifact_refs"]):
        if ref.get("path") != rel or ref.get("sha256") != expected_sha:
            raise ValueError("CURRENT_NATIVE_BINDING_CHANGED")
        bridge.stream_file_ref(ref)


def validate_executor_review(review: dict, review_ref: dict, bindings_ref: dict, bridge_ref: dict, executor_ref: dict,
                             test_ref: dict, facts: dict) -> None:
    if review.get("schema_version") != EXEC_REVIEW_SCHEMA or review.get("status") != EXEC_REVIEW_STATUS or review.get("release_authorized") is not True:
        raise ValueError("EXECUTION_REVIEW_NOT_AUTHORIZED")
    exact = {"bindings_ref": bindings_ref, "bridge_source_ref": bridge_ref, "executor_source_ref": executor_ref,
             "executor_test_ref": test_ref, "adoption_ref": facts["refs"]["adoption"],
             "release_review_ref": facts["refs"]["review"], "inventory_ref": facts["refs"]["inventory"],
             "target_manifest_ref": facts["refs"]["target_manifest"], "member_audit_ref": facts["refs"]["member_audit"],
             "action_terminal_ref": facts["refs"]["action_terminal"], "run_receipt_ref": facts["refs"]["run_receipt"]}
    if review.get("bindings") != exact:
        raise ValueError("EXECUTION_REVIEW_BINDING_MISMATCH")
    inv = facts["inventory"]
    counts = {"member_count": inv["member_count"], "release_eligible_count": inv["release_eligible_body_count"],
              "context_retained_count": inv["context_member_count"], "eligible_bytes": inv["release_eligible_body_bytes"]}
    if review.get("counts") != counts:
        raise ValueError("EXECUTION_REVIEW_COUNTS_MISMATCH")
    if any(review.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "reserve_access", "remote_archive_removal")):
        raise ValueError("EXECUTION_REVIEW_SCOPE_MISMATCH")


def execute(bindings_path: str, review_path: str, review_sha: str, do_execute: bool) -> dict:
    bridge_path = CAP / BRIDGE_REL
    executor_path = pathlib.Path(__file__).resolve()
    test_path = HERE / "test_release_executor_v1.py"
    bridge_ref = ref_file(bridge_path)
    executor_ref = ref_file(executor_path)
    test_ref = ref_file(test_path)
    bridge = load_bridge(bridge_ref)
    bindings_raw, bindings_ref = read_cli_file(bindings_path)
    review_raw, review_ref = read_cli_file(review_path)
    if sha(review_raw) != review_sha:
        raise ValueError("EXECUTION_REVIEW_REF_MISMATCH")
    review = json.loads(review_raw)
    bindings = json.loads(bindings_raw)
    refs = bindings.get("refs", {})
    inventory, _ = bridge._json_ref(refs["inventory"])
    eligible, context = bridge.select_members(inventory["members"])
    facts = {"refs": refs, "inventory": inventory}
    validate_executor_review(review, review_ref, bindings_ref, bridge_ref, executor_ref, test_ref, facts)

    run_dir = CAP / RUN_REL
    journal_path = run_dir / "operations.jsonl"
    current_dir = CAP
    for part in pathlib.PurePosixPath(RUN_REL).parts:
        current_dir = current_dir / part
        if current_dir.is_symlink():
            raise ValueError("RELEASE_RUN_DIRECTORY_SYMLINK")
    helper = load_helper(bridge)
    if journal_path.is_symlink():
        raise ValueError("RELEASE_JOURNAL_SYMLINK")
    journal = helper.load_journal(journal_path)
    allowed_missing = authorized_missing_paths(inventory["members"], journal)
    # Reuse the exact read-only bridge validation while allowing absence only
    # for a member with a durable unlink intent/completion in this journal.
    helper_validate = helper.validate_local_members
    def _validate_with_reconciled_absence(manifest):
        return helper_validate(manifest, allow_missing=allowed_missing)
    bridge.pinned_helper = lambda: helper
    helper.validate_local_members = _validate_with_reconciled_absence
    plan = bridge.verify_bindings(bindings)
    helper.validate_local_members = helper_validate
    verify_active(bridge, refs, inventory)
    _, context_ids = helper.validate_local_members({"members": context})
    excluded = inventory.get("excluded_and_retained_locally", [])
    for row in excluded:
        bridge.stream_file_ref({k: row[k] for k in ("path", "bytes", "sha256")})
    if not do_execute:
        return {"status": "EXECUTOR_PREFLIGHT_OK_NO_SIDECARS_NO_UNLINK", "eligible_count": len(eligible),
                "eligible_bytes": sum(row["bytes"] for row in eligible), "context_retained_count": len(context),
                "previously_started_or_completed": len(allowed_missing), "archive_sha256": plan["archive_sha256"],
                "local_removal_performed": False, "root_review_ref": review_ref}

    persisted = persist_evidence(run_dir, bindings_ref, bindings_raw, review_ref, review_raw, bridge, facts)
    started_path = run_dir / "STARTED.json"
    started = {"schema_version": "historical-inactive-archive-release-started-v1",
        "status": "RELEASE_INTENT_DURABLE_RESUMABLE", "started_utc": datetime.now(timezone.utc).isoformat(),
        "inventory_ref": refs["inventory"], "adoption_ref": refs["adoption"], "release_review_ref": refs["review"],
        "execution_review_ref": review_ref, "remote_object": persisted["remote_object"],
        "eligible_count": len(eligible), "eligible_bytes": sum(row["bytes"] for row in eligible),
        "context_retained_count": len(context), "restore_sidecar_ref": persisted["restore_ref"],
        "excluded_and_retained_locally": inventory.get("excluded_and_retained_locally", []),
        "evidence_copies": persisted["copies"], "local_removal_performed": False,
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "reserve_access": False}
    if started_path.exists():
        prior_start = json.loads(started_path.read_bytes())
        for key in ("schema_version", "status", "inventory_ref", "adoption_ref", "release_review_ref", "execution_review_ref",
                    "remote_object", "eligible_count", "eligible_bytes", "context_retained_count", "restore_sidecar_ref", "evidence_copies"):
            if prior_start.get(key) != started.get(key):
                raise ValueError("STARTED_RECEIPT_DRIFT:" + key)
    else:
        write_exclusive(started_path, canon(started))
    if not journal_path.exists():
        helper.append_durable(journal_path, {"status": "RELEASE_STARTED_AFTER_RECOVERY_SIDECARS_DURABLE",
            "utc": datetime.now(timezone.utc).isoformat(), "inventory_sha256": refs["inventory"]["sha256"],
            "archive_sha256": plan["archive_sha256"], "eligible_count": len(eligible),
            "eligible_bytes": sum(row["bytes"] for row in eligible), "context_retained_count": len(context)})

    journal = helper.load_journal(journal_path)
    verify_active(bridge, refs, inventory)
    for row in eligible:
        rel = row["path"]
        path = CAP / rel
        prior = journal.get(rel, [])
        state = helper.classify_member_state(path.exists(), path.is_symlink(), prior)
        if state == "DONE":
            continue
        if state == "RECONCILE_ABSENT":
            helper.append_durable(journal_path, {"status": "UNLINK_RECONCILED_ABSENT_AFTER_STARTED", "path": rel,
                "bytes": row["bytes"], "sha256": row["sha256"], "utc": datetime.now(timezone.utc).isoformat(),
                "note": "Durable unlink intent exists; exact member remains in verified hosted archive."})
            journal.setdefault(rel, []).append({"status": "UNLINK_RECONCILED_ABSENT_AFTER_STARTED"})
            continue
        ident = helper.member_identity(path)
        expected = {k: row[k] for k in ("bytes", "sha256", "device", "inode", "mtime_ns", "mode", "uid", "gid")}
        actual = {k: ident[k] for k in expected}
        if actual != expected:
            raise ValueError("MEMBER_CHANGED_BEFORE_UNLINK:" + rel)
        helper.no_open_handles([path])
        helper.append_durable(journal_path, {"status": "UNLINK_STARTED", "path": rel, "bytes": row["bytes"],
            "sha256": row["sha256"], "utc": datetime.now(timezone.utc).isoformat()})
        path.unlink()
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        helper.append_durable(journal_path, {"status": "UNLINK_COMPLETED", "path": rel, "bytes": row["bytes"],
            "sha256": row["sha256"], "utc": datetime.now(timezone.utc).isoformat()})
        journal.setdefault(rel, []).extend([{"status": "UNLINK_STARTED"}, {"status": "UNLINK_COMPLETED"}])

    # Final checks ensure protected runtime bodies and all retained context remain.
    verify_active(bridge, refs, inventory)
    helper.validate_local_members({"members": context})
    for row in excluded:
        bridge.stream_file_ref({k: row[k] for k in ("path", "bytes", "sha256")})
    helper.append_durable(journal_path, {"status": "ALL_ELIGIBLE_MEMBERS_RELEASED_RECOVERABLE_FROM_VERIFIED_ARCHIVE",
        "utc": datetime.now(timezone.utc).isoformat(), "eligible_count": len(eligible),
        "eligible_bytes": sum(row["bytes"] for row in eligible), "context_retained_count": len(context),
        "remote_archive_sha256": plan["archive_sha256"], "local_removal_performed": True,
        "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
        "query_invoked": False, "reserve_access": False})
    return {"status": "ALL_ELIGIBLE_MEMBERS_RELEASED_RECOVERABLE_FROM_VERIFIED_ARCHIVE",
            "eligible_count": len(eligible), "eligible_bytes": sum(row["bytes"] for row in eligible),
            "context_retained_count": len(context), "local_removal_performed": True,
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bindings", required=True, help="CAP-relative exact bindings JSON")
    ap.add_argument("--execution-review", required=True, help="CAP-relative root execution review JSON")
    ap.add_argument("--execution-review-sha256", required=True)
    ap.add_argument("--execute", action="store_true", help="Perform reviewed local unlink; default is preflight only")
    args = ap.parse_args()
    print(json.dumps(execute(args.bindings, args.execution_review, args.execution_review_sha256, args.execute), sort_keys=True))
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"HISTORICAL_RELEASE_EXECUTOR_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
