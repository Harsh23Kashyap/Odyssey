#!/usr/bin/env python3
"""Read-only plan bridge for a root-reviewed hosted archive audit.

This candidate never unlinks files. It verifies exact hosted readback and
review bindings, rechecks current native protection, then prints identities of
only inventory members explicitly marked release_eligible=true.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import pathlib
import sys

CAP = pathlib.Path(__file__).resolve().parents[2]
HELPER_REL = "Q/retired-build-cache-retention-v1/v2/release-v2/release_local_cache_v2.py"
HELPER_SHA = "0357df8d9bf180828a9f4148ac950f72ff027afe2dbfac35830fee49ec989181"
MAX_CONTROL_BYTES = 8 * 1024 * 1024
REF_KEYS = ("path", "bytes", "sha256")
ADOPTION_SCHEMA = "historical-inactive-archive-release-adoption-v1"
REVIEW_SCHEMA = "historical-inactive-archive-release-review-v1"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def exact_file(ref: dict) -> tuple[bytes, dict]:
    if not isinstance(ref, dict) or set(ref) != set(REF_KEYS):
        raise ValueError("REF_SHAPE")
    rel = ref["path"]
    if not isinstance(rel, str) or not rel or pathlib.PurePosixPath(rel).is_absolute() or ".." in pathlib.PurePosixPath(rel).parts:
        raise ValueError("REF_PATH")
    path = CAP / rel
    cur = CAP
    for part in pathlib.PurePosixPath(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError("REF_SYMLINK")
    if not path.is_file() or path.is_symlink():
        raise ValueError("REF_MISSING")
    if path.stat().st_size > MAX_CONTROL_BYTES:
        raise ValueError("REF_TOO_LARGE")
    raw = path.read_bytes()
    actual = {"path": rel, "bytes": len(raw), "sha256": digest(raw)}
    if actual != ref:
        raise ValueError("REF_IDENTITY_MISMATCH")
    return raw, actual


def stream_file_ref(ref: dict, limit: int = 4 * 1024 * 1024 * 1024) -> dict:
    """Hash a large native body without loading it into memory."""
    if not isinstance(ref, dict) or set(ref) != set(REF_KEYS):
        raise ValueError("REF_SHAPE")
    rel = ref["path"]
    if not isinstance(rel, str) or not rel or pathlib.PurePosixPath(rel).is_absolute() or ".." in pathlib.PurePosixPath(rel).parts:
        raise ValueError("REF_PATH")
    path = CAP / rel
    cur = CAP
    for part in pathlib.PurePosixPath(rel).parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError("REF_SYMLINK")
    if not path.is_file() or path.is_symlink() or path.stat().st_size > limit:
        raise ValueError("REF_MISSING_OR_SIZE")
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            if size > limit:
                raise ValueError("REF_TOO_LARGE")
            h.update(chunk)
    actual = {"path": rel, "bytes": size, "sha256": h.hexdigest()}
    if actual != ref:
        raise ValueError("REF_IDENTITY_MISMATCH")
    return actual


def select_members(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Return explicitly eligible rows and retained-context rows; unknown fails."""
    if not isinstance(rows, list):
        raise ValueError("INVENTORY_MEMBERS_SHAPE")
    eligible, context = [], []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("INVENTORY_ROW_SHAPE")
        path = row["path"]
        if path in seen:
            raise ValueError("INVENTORY_DUPLICATE_PATH")
        seen.add(path)
        if row.get("release_eligible") is True:
            eligible.append(row)
        elif row.get("release_eligible") is False:
            context.append(row)
        else:
            raise ValueError("INVENTORY_ELIGIBILITY_UNKNOWN")
    return eligible, context


def pinned_helper():
    raw, _ = exact_file({"path": HELPER_REL, "bytes": (CAP / HELPER_REL).stat().st_size, "sha256": HELPER_SHA})
    spec = importlib.util.spec_from_loader("release_v2_pinned_helpers", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__file__ = str(CAP / HELPER_REL)
    exec(compile(raw, mod.__file__, "exec"), mod.__dict__)
    return mod


def _json_ref(ref: dict) -> tuple[dict, dict]:
    raw, actual = exact_file(ref)
    return json.loads(raw), actual


def _must(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def verify_bindings(bindings: dict) -> dict:
    """Validate root-issued refs and return a no-write selected-member plan."""
    _must(isinstance(bindings, dict) and bindings.get("schema_version") == "historical-inactive-artifact-release-bindings-v1", "BINDINGS_SCHEMA")
    _must(bindings.get("status") == "ROOT_REVIEWED_INPUTS_READY_FOR_READ_ONLY_PREFLIGHT", "BINDINGS_NOT_READY")
    refs = bindings.get("refs")
    required = {"inventory", "adoption", "review", "target_manifest", "workflow", "run_receipt", "action_started", "action_terminal", "member_audit", "strict_result", "runtime_index", "build_manifest"}
    _must(isinstance(refs, dict) and set(refs) == required, "REQUIRED_REFS_MISSING_OR_EXTRA")
    _must(all(isinstance(refs[k], dict) for k in required), "FUTURE_REF_ABSENT")

    inventory, inv_ref = _json_ref(refs["inventory"])
    adoption, adoption_ref = _json_ref(refs["adoption"])
    review, review_ref = _json_ref(refs["review"])
    target, target_ref = _json_ref(refs["target_manifest"])
    workflow_raw, workflow_ref = exact_file(refs["workflow"])
    run, run_ref = _json_ref(refs["run_receipt"])
    started, started_ref = _json_ref(refs["action_started"])
    terminal, terminal_ref = _json_ref(refs["action_terminal"])
    audit, audit_ref = _json_ref(refs["member_audit"])
    strict, strict_ref = _json_ref(refs["strict_result"])
    runtime_index, runtime_ref = _json_ref(refs["runtime_index"])
    build, build_ref = _json_ref(refs["build_manifest"])

    _must(inventory.get("schema_version") == "historical-inactive-build-artifact-preservation-plan-v4", "INVENTORY_SCHEMA")
    _must(inventory.get("local_removal_performed") is False and inventory.get("upload_performed") is False, "INVENTORY_ALREADY_MUTATED")
    members = inventory.get("members")
    _must(isinstance(members, list) and len(members) == inventory.get("member_count"), "INVENTORY_COUNT")
    paths = [r.get("path") for r in members]
    _must(all(isinstance(p, str) for p in paths) and len(set(paths)) == len(paths), "INVENTORY_PATHS")
    eligible, context = select_members(members)
    _must(len(eligible) == inventory.get("release_eligible_body_count"), "ELIGIBLE_COUNT")
    _must(sum(r["bytes"] for r in eligible) == inventory.get("release_eligible_body_bytes"), "ELIGIBLE_BYTES")
    _must(len(context) == inventory.get("context_member_count"), "CONTEXT_COUNT")

    # Hosted audit documents are adopted only as one exact root-reviewed chain.
    _must(adoption.get("schema_version") == ADOPTION_SCHEMA and adoption.get("status") == "ROOT_APPROVED_HOSTED_ARCHIVE_FULL_GET_AND_MEMBER_AUDIT", "ADOPTION_STATUS")
    adoption_bindings = adoption.get("bindings", {})
    for name in ("target_manifest", "workflow", "run_receipt", "action_started", "action_terminal", "member_audit", "inventory"):
        _must(adoption_bindings.get(name) == refs[name], "ADOPTION_REF_MISMATCH:" + name)
    workflow_id = adoption.get("workflow_id")
    _must(isinstance(workflow_id, int) and run.get("workflow_id") == workflow_id, "WORKFLOW_ID_MISMATCH")
    _must(run.get("conclusion") == "success" and run.get("run_id") and run.get("head_sha"), "HOSTED_RUN_NOT_SUCCESS")
    _must(started.get("action_id") == terminal.get("action_id") and started.get("action_id") == run.get("action_id"), "ACTION_ID_MISMATCH")
    _must(terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0, "HOSTED_ACTION_NOT_SUCCESS")
    _must(terminal.get("target_manifest_ref") == refs["target_manifest"], "TERMINAL_TARGET_REF_MISMATCH")
    _must(audit.get("status") == "ALL_MEMBERS_VERIFIED_FROM_FULL_GET", "HOSTED_MEMBER_AUDIT_NOT_FULL")
    _must(audit.get("target_manifest_ref") == refs["target_manifest"], "AUDIT_TARGET_REF_MISMATCH")
    _must(audit.get("object") == target.get("object"), "AUDIT_OBJECT_MISMATCH")
    _must(audit.get("member_count") == inventory.get("member_count"), "AUDIT_MEMBER_COUNT")
    _must(audit.get("logical_bytes") == inventory.get("logical_bytes"), "AUDIT_LOGICAL_BYTES")
    _must(len(audit.get("members", [])) == len(members), "AUDIT_MEMBER_ROWS")
    audit_rows = {row.get("path"): row for row in audit["members"]}
    _must(len(audit_rows) == len(members), "AUDIT_DUPLICATE_PATH")
    for row in members:
        proof_row = audit_rows.get(row["path"])
        _must(isinstance(proof_row, dict) and proof_row.get("bytes") == row["bytes"] and proof_row.get("sha256") == row["sha256"], "AUDIT_MEMBER_IDENTITY")
    _must(terminal.get("archive_sha256") == audit["object"].get("archive_sha256", audit["object"].get("sha256")), "TERMINAL_ARCHIVE_SHA_MISMATCH")
    _must(terminal.get("member_audit_sha256") == audit_ref["sha256"] and terminal.get("member_audit_bytes") == audit_ref["bytes"], "TERMINAL_AUDIT_REF_MISMATCH")
    _must(terminal.get("members_verified") == len(members) and terminal.get("logical_bytes_verified") == inventory.get("logical_bytes"), "TERMINAL_MEMBER_TOTALS_MISMATCH")
    _must(review.get("schema_version") == REVIEW_SCHEMA and review.get("status") == "ROOT_REVIEWED_EXACT_HISTORICAL_ARTIFACT_RELEASE_PLAN" and review.get("release_authorized") is True, "RELEASE_REVIEW_NOT_AUTHORIZED")
    _must(review.get("adoption_ref") == adoption_ref and review.get("inventory_ref") == inv_ref, "REVIEW_BINDING_MISMATCH")
    _must(review.get("hosted_audit_ref") == audit_ref and review.get("action_terminal_ref") == terminal_ref and review.get("run_receipt_ref") == run_ref, "REVIEW_HOSTED_AUDIT_MISMATCH")

    # Current active runtime proof and five native bodies must remain exact.
    _must(refs["strict_result"] == inventory.get("current_strict_result_ref"), "STRICT_REF_NOT_IN_INVENTORY")
    _must(refs["runtime_index"] == inventory.get("current_runtime99_index_ref"), "RUNTIME_INDEX_REF_NOT_IN_INVENTORY")
    _must(refs["build_manifest"] == inventory.get("current_build_manifest_ref"), "BUILD_REF_NOT_IN_INVENTORY")
    _must(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION", "CURRENT_STRICT_NOT_QUALIFIED")
    generation = runtime_index.get("generation", {})
    _must(generation.get("source_freeze_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
          and generation.get("build_manifest_sha256") == "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b", "RUNTIME_GENERATION_CHANGED")
    _must(build.get("lambda_dir"), "BUILD_MANIFEST_SCHEMA")
    native = inventory.get("current_native_artifact_refs", [])
    _must(len(native) == 5, "NATIVE_ARTIFACT_COUNT")
    lam = build["lambda_dir"]
    expected_native_paths = [build["worker_package_path"], build["telemetry_layer_path"],
                             lam + "/bootstrap/bootstrap", lam + "/telemetry-extension/bootstrap",
                             str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher")]
    _must([r["path"] for r in native] == expected_native_paths, "NATIVE_ARTIFACT_PATHS_CHANGED")
    expected_native_hashes = [build["package_sha256"], build["telemetry_layer_sha256"], build["bootstrap_sha256"],
                              build["extension_sha256"], build["launcher_sha256"]]
    _must([r["sha256"] for r in native] == expected_native_hashes, "NATIVE_ARTIFACT_BUILD_BINDING_CHANGED")
    for ref in native:
        stream_file_ref(ref)

    # No deletion path: verify exact eligible local members and open-handle state only.
    helper = pinned_helper()
    mini_manifest = {"members": eligible}
    paths, identities = helper.validate_local_members(mini_manifest)
    helper.no_open_handles(paths)
    return {"status": "READ_ONLY_RELEASE_BRIDGE_PREFLIGHT_OK_NO_SIDECARS_NO_UNLINK", "inventory_ref": inv_ref,
            "adoption_ref": adoption_ref, "review_ref": review_ref, "hosted_audit_ref": audit_ref,
            "archive_sha256": audit["object"].get("archive_sha256", audit["object"].get("sha256")), "eligible_count": len(eligible),
            "eligible_bytes": sum(r["bytes"] for r in eligible), "context_retained_count": len(context),
            "local_member_count_verified": len(identities), "local_identities": identities,
            "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
            "query_invoked": False, "reserve_access": False, "local_removal_performed": False}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bindings", required=True, help="CAP-relative root-issued binding JSON; all refs must be exact")
    args = ap.parse_args()
    raw, _ = exact_file({"path": args.bindings, "bytes": (CAP / args.bindings).stat().st_size,
                         "sha256": digest((CAP / args.bindings).read_bytes())})
    result = verify_bindings(json.loads(raw))
    print(json.dumps(result, sort_keys=True))
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"RELEASE_BRIDGE_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
