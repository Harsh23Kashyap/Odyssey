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
ADOPTION_SCHEMA = "historical-inactive-archive-release-adoption-v3"
REVIEW_SCHEMA = "historical-inactive-archive-release-review-v3"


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


def verify_run_identity(run: dict, preflight: dict) -> dict:
    """Join raw Actions run metadata to the hosted reader's preflight runner."""
    runner = preflight.get("runner", {})
    run_id = str(run.get("id", ""))
    expected_workflow = ".github/workflows/edinburgh-granular-v3-native-package-retention.yml"
    expected_branch = "codex/lambda-granular-v3-r10"
    _must(run.get("status") == "completed" and run.get("conclusion") == "success", "GITHUB_RUN_NOT_SUCCESS")
    _must(run.get("event") == "workflow_dispatch" and run.get("workflow_id") == 408424526, "GITHUB_RUN_WORKFLOW_IDENTITY")
    _must(run.get("head_branch") == expected_branch and run.get("path") == expected_workflow, "GITHUB_RUN_WORKFLOW_PATH")
    _must(run_id.isdigit() and isinstance(run.get("head_sha"), str) and len(run["head_sha"]) == 40
          and all(c in "0123456789abcdef" for c in run["head_sha"]), "GITHUB_RUN_IDENTITY_SHAPE")
    _must(runner.get("repository") == "Harsh23Kashyap/Odyssey", "PREFLIGHT_REPOSITORY")
    _must(runner.get("run_id") == run_id and runner.get("head_sha") == run.get("head_sha"), "PREFLIGHT_RUN_IDENTITY_MISMATCH")
    _must(runner.get("ref") == "refs/heads/" + expected_branch and runner.get("run_attempt") == str(run.get("run_attempt", "1")), "PREFLIGHT_RUN_REF_MISMATCH")
    expected_wf_ref = "Harsh23Kashyap/Odyssey/" + expected_workflow + "@refs/heads/" + expected_branch
    _must(runner.get("workflow_ref") == expected_wf_ref, "PREFLIGHT_WORKFLOW_REF_MISMATCH")
    expected_html = f"https://github.com/Harsh23Kashyap/Odyssey/actions/runs/{run_id}"
    _must(run.get("html_url") == expected_html, "GITHUB_RUN_URL_MISMATCH")
    return {"run_id": run_id, "workflow_id": run["workflow_id"], "head_sha": run["head_sha"],
            "head_branch": run["head_branch"], "event": run["event"], "conclusion": run["conclusion"],
            "path": run["path"], "html_url": run["html_url"], "run_attempt": str(run.get("run_attempt", "1"))}


def verify_hosted_reader_chain(target_ref: dict, target: dict, preflight: dict, hosted_started: dict,
                               progress: dict, terminal: dict, audit_ref: dict, audit: dict) -> None:
    obj = target.get("object", {})
    _must(preflight.get("schema") == "hosted-exact-archive-v2-preflight-v1" and preflight.get("status") == "PREFLIGHT_PASSED"
          and preflight.get("network_calls") == 0 and preflight.get("secret_read") is False and preflight.get("archive_written") is False, "HOSTED_PREFLIGHT_STATUS")
    _must(preflight.get("campaign_id") == target.get("campaign_id") and preflight.get("target_manifest_ref") == target_ref
          and preflight.get("object") == obj, "HOSTED_PREFLIGHT_TARGET_MISMATCH")
    _must(hosted_started.get("schema") == "hosted-exact-archive-v2-state-v1" and hosted_started.get("status") == "STARTED", "HOSTED_STARTED_SCHEMA")
    _must(hosted_started.get("campaign_id") == target.get("campaign_id") and hosted_started.get("target_manifest_ref") == target_ref
          and hosted_started.get("object") == obj and hosted_started.get("root_review_sha256") == preflight.get("root_review_sha256")
          and hosted_started.get("get_attempts") == 0 and hosted_started.get("member_manifest_ref") == target.get("member_manifest_ref"), "HOSTED_STARTED_BINDING")
    _must(progress.get("schema") == "hosted-exact-archive-v2-state-v1" and progress.get("get_attempts") == 1
          and type(progress.get("bytes_received")) is int and 0 < progress["bytes_received"] <= obj.get("bytes")
          and progress.get("http_status") == 200, "HOSTED_PROGRESS_NOT_VALID")
    _must(progress.get("target_manifest_ref") == target_ref and progress.get("object") == obj
          and progress.get("request_id") and progress.get("response_etag") == obj.get("etag")
          and progress.get("response_content_length") == obj.get("bytes") and progress.get("response_content_encoding") == "identity"
          and progress.get("root_review_sha256") == preflight.get("root_review_sha256")
          and progress.get("policy_sha256") == preflight.get("policy_sha256"), "HOSTED_PROGRESS_BINDING")
    _must(terminal.get("schema") == "hosted-exact-archive-v2-terminal-v1"
          and terminal.get("status") == "FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED", "HOSTED_TERMINAL_SCHEMA_OR_STATUS")
    _must(terminal.get("campaign_id") == target.get("campaign_id") and terminal.get("target_manifest_ref") == target_ref and terminal.get("object") == obj
          and terminal.get("http_status") == 200 and terminal.get("response_etag") == obj.get("etag")
          and terminal.get("response_content_length") == obj.get("bytes") and terminal.get("archive_sha256") == obj.get("sha256")
          and terminal.get("root_review_sha256") == preflight.get("root_review_sha256")
          and terminal.get("policy_sha256") == preflight.get("policy_sha256"), "HOSTED_TERMINAL_OBJECT_BINDING")
    _must(terminal.get("request_id") == progress.get("request_id") and terminal.get("get_attempts") == 1
          and terminal.get("bytes_received") == obj.get("bytes"), "HOSTED_TERMINAL_PROGRESS_BINDING")
    _must(terminal.get("member_audit_sha256") == audit_ref["sha256"] and terminal.get("member_audit_bytes") == audit_ref["bytes"], "HOSTED_TERMINAL_AUDIT_REF")
    _must(terminal.get("members_verified") == target.get("member_count") and terminal.get("logical_bytes_verified") == target.get("logical_bytes"), "HOSTED_TERMINAL_TOTALS")
    _must(all(terminal.get(flag) is False for flag in ("archive_file_written", "member_files_extracted", "aws_credentials_used",
          "query_invoked", "reserve_access")), "HOSTED_TERMINAL_FORBIDDEN_FLAGS")
    _must(all(terminal.get(counter) == 0 for counter in ("head_attempts", "put_attempts", "delete_attempts", "lambda_invocations")), "HOSTED_TERMINAL_FORBIDDEN_COUNTS")
    _must(audit.get("schema") == "hosted-exact-archive-member-audit-v2" and audit.get("status") == "ALL_MEMBERS_VERIFIED_FROM_FULL_GET", "HOSTED_AUDIT_SCHEMA")
    _must(audit.get("campaign_id") == target.get("campaign_id") and audit.get("target_manifest_ref") == target_ref
          and audit.get("object") == obj and audit.get("member_count") == target.get("member_count")
          and audit.get("logical_bytes") == target.get("logical_bytes"), "HOSTED_AUDIT_OBJECT_OR_TOTALS")
    _must(len(audit.get("members", [])) == target.get("member_count"), "HOSTED_AUDIT_MEMBER_ROWS")


def verify_bindings(bindings: dict) -> dict:
    """Validate exact adopted hosted evidence and return a read-only release plan."""
    _must(isinstance(bindings, dict) and bindings.get("schema_version") == "historical-inactive-archive-release-bindings-v3", "BINDINGS_SCHEMA")
    _must(bindings.get("status") == "ROOT_REVIEWED_INPUTS_READY_FOR_READ_ONLY_PREFLIGHT", "BINDINGS_NOT_READY")
    refs = bindings.get("refs")
    required = {"inventory", "adoption", "release_review", "target_manifest", "workflow", "run_receipt",
                "run_query_started", "run_query_terminal", "hosted_preflight", "hosted_started", "hosted_progress",
                "hosted_terminal", "member_audit", "strict_result", "runtime_index", "build_manifest"}
    _must(isinstance(refs, dict) and set(refs) == required, "REQUIRED_REFS_MISSING_OR_EXTRA")
    _must(all(isinstance(refs[k], dict) for k in required), "FUTURE_REF_ABSENT")

    inventory, inv_ref = _json_ref(refs["inventory"])
    adoption, adoption_ref = _json_ref(refs["adoption"])
    review, review_ref = _json_ref(refs["release_review"])
    target, target_ref = _json_ref(refs["target_manifest"])
    workflow_raw, workflow_ref = exact_file(refs["workflow"])
    run, run_ref = _json_ref(refs["run_receipt"])
    query_started, query_started_ref = _json_ref(refs["run_query_started"])
    query_terminal, query_terminal_ref = _json_ref(refs["run_query_terminal"])
    preflight, preflight_ref = _json_ref(refs["hosted_preflight"])
    hosted_started, hosted_started_ref = _json_ref(refs["hosted_started"])
    progress, progress_ref = _json_ref(refs["hosted_progress"])
    terminal, terminal_ref = _json_ref(refs["hosted_terminal"])
    audit, audit_ref = _json_ref(refs["member_audit"])
    strict, strict_ref = _json_ref(refs["strict_result"])
    runtime_index, runtime_ref = _json_ref(refs["runtime_index"])
    build, build_ref = _json_ref(refs["build_manifest"])

    _must(inventory.get("schema_version") == "historical-inactive-build-artifact-preservation-plan-v4", "INVENTORY_SCHEMA")
    _must(inventory.get("local_removal_performed") is False and inventory.get("upload_performed") is False, "INVENTORY_ALREADY_MUTATED")
    members = inventory.get("members")
    _must(isinstance(members, list) and len(members) == inventory.get("member_count"), "INVENTORY_COUNT")
    eligible, context = select_members(members)
    _must(len(eligible) == inventory.get("release_eligible_body_count"), "ELIGIBLE_COUNT")
    _must(sum(r["bytes"] for r in eligible) == inventory.get("release_eligible_body_bytes"), "ELIGIBLE_BYTES")
    _must(len(context) == inventory.get("context_member_count"), "CONTEXT_COUNT")

    _must(target.get("schema") == "hosted-exact-archive-target-v1" and target.get("status") == "TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW", "TARGET_SCHEMA")
    _must(target.get("campaign_id") == "lambda-granular-v3-capture-r10" and target.get("member_count") == len(members)
          and target.get("logical_bytes") == inventory.get("logical_bytes"), "TARGET_INVENTORY_BINDING")
    _must(bindings.get("campaign_id") == target.get("campaign_id"), "BINDINGS_CAMPAIGN_MISMATCH")
    _must(target.get("member_manifest_ref") == inv_ref, "TARGET_INVENTORY_REF_MISMATCH")
    obj = target.get("object", {})
    _must(obj.get("bucket") == "harsh-lambda-full-v1-356764711652" and obj.get("expected_bucket_owner") == "356764711652"
          and obj.get("region") == "us-west-1" and str(obj.get("key", "")).startswith("campaigns/lambda-granular-v3-capture-r10/"), "TARGET_AWS_SCOPE")
    _must(type(obj.get("bytes")) is int and 0 < obj["bytes"] <= 2 * 1024 * 1024 * 1024
          and isinstance(obj.get("sha256"), str) and len(obj["sha256"]) == 64
          and all(c in "0123456789abcdef" for c in obj["sha256"]), "TARGET_OBJECT_IDENTITY")

    run_identity = verify_run_identity(run, preflight)
    expected_argv = ["gh", "api", f"repos/Harsh23Kashyap/Odyssey/actions/runs/{run_identity['run_id']}"]
    for event in (query_started, query_terminal):
        _must(event.get("argv") == expected_argv and event.get("action_id") == query_terminal.get("action_id"), "RUN_QUERY_ACTION_MISMATCH")
    _must(query_started.get("status") == "STARTED" and query_terminal.get("status") == "SUCCEEDED" and query_terminal.get("exit_code") == 0, "RUN_QUERY_NOT_SUCCESS")
    _must(run_ref["path"] == "evidence/actions/" + query_terminal["action_id"] + "/command.stdout.log", "RAW_RUN_RECEIPT_PATH")
    _must(refs["run_query_started"]["path"] == "evidence/actions/" + query_terminal["action_id"] + "/started.json"
          and refs["run_query_terminal"]["path"] == "evidence/actions/" + query_terminal["action_id"] + "/terminal.json", "RUN_QUERY_ACTION_RECEIPT_PATHS")
    verify_hosted_reader_chain(target_ref, target, preflight, hosted_started, progress, terminal, audit_ref, audit)
    audit_rows = {row.get("path"): row for row in audit["members"]}
    _must(len(audit_rows) == len(members), "HOSTED_AUDIT_DUPLICATE_PATH")
    for row in members:
        proof_row = audit_rows.get(row["path"])
        _must(isinstance(proof_row, dict) and proof_row.get("bytes") == row["bytes"] and proof_row.get("sha256") == row["sha256"], "HOSTED_AUDIT_MEMBER_IDENTITY")

    # Adoption binds real Actions run metadata and actual downloaded artifact outputs.
    _must(adoption.get("schema_version") == ADOPTION_SCHEMA and adoption.get("status") == "ROOT_APPROVED_HOSTED_ARCHIVE_FULL_GET_AND_MEMBER_AUDIT", "ADOPTION_STATUS")
    adoption_bindings = adoption.get("bindings", {})
    adopt_names = ("inventory", "target_manifest", "workflow", "run_receipt", "run_query_started", "run_query_terminal",
                   "hosted_preflight", "hosted_started", "hosted_progress", "hosted_terminal", "member_audit")
    for name in adopt_names:
        _must(adoption_bindings.get(name) == refs[name], "ADOPTION_REF_MISMATCH:" + name)
    _must(adoption.get("run_identity") == run_identity, "ADOPTION_RUN_IDENTITY_MISMATCH")
    artifact = adoption.get("artifact", {})
    _must(artifact.get("workflow_run_id") == run_identity["run_id"] and artifact.get("expired") is False
          and type(artifact.get("artifact_id")) is int and isinstance(artifact.get("name"), str)
          and type(artifact.get("downloaded_bytes")) is int and artifact.get("downloaded_bytes") > 0
          and isinstance(artifact.get("downloaded_archive_sha256"), str) and len(artifact["downloaded_archive_sha256"]) == 64,
          "ADOPTED_ARTIFACT_IDENTITY")
    artifact_contents = artifact.get("contents", {})
    for name in ("hosted_preflight", "hosted_started", "hosted_progress", "hosted_terminal", "member_audit"):
        _must(artifact_contents.get(name) == refs[name], "ARTIFACT_CONTENT_REF_MISMATCH:" + name)

    _must(review.get("schema_version") == REVIEW_SCHEMA and review.get("status") == "ROOT_REVIEWED_EXACT_HISTORICAL_ARTIFACT_RELEASE_PLAN"
          and review.get("release_authorized") is True, "RELEASE_REVIEW_NOT_AUTHORIZED")
    release_review_bindings = {"adoption_ref": adoption_ref, "inventory_ref": inv_ref,
        "target_manifest_ref": target_ref, "workflow_ref": workflow_ref, "run_receipt_ref": run_ref,
        "hosted_preflight_ref": preflight_ref, "hosted_started_ref": hosted_started_ref,
        "hosted_progress_ref": progress_ref, "hosted_terminal_ref": terminal_ref,
        "member_audit_ref": audit_ref, "run_identity": run_identity, "artifact_id": artifact["artifact_id"],
        "artifact_downloaded_bytes": artifact["downloaded_bytes"],
        "artifact_downloaded_archive_sha256": artifact["downloaded_archive_sha256"]}
    _must(review.get("bindings") == release_review_bindings, "RELEASE_REVIEW_BINDING_MISMATCH")

    # Current strict result, runtime index, build and all five native bodies remain exact.
    _must(refs["strict_result"] == inventory.get("current_strict_result_ref"), "STRICT_REF_NOT_IN_INVENTORY")
    _must(refs["runtime_index"] == inventory.get("current_runtime99_index_ref"), "RUNTIME_INDEX_REF_NOT_IN_INVENTORY")
    _must(refs["build_manifest"] == inventory.get("current_build_manifest_ref"), "BUILD_REF_NOT_IN_INVENTORY")
    _must(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION", "CURRENT_STRICT_NOT_QUALIFIED")
    generation = runtime_index.get("generation", {})
    _must(generation.get("source_freeze_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
          and generation.get("build_manifest_sha256") == "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b", "RUNTIME_GENERATION_CHANGED")
    lam = build.get("lambda_dir")
    _must(bool(lam), "BUILD_MANIFEST_SCHEMA")
    native = inventory.get("current_native_artifact_refs", [])
    _must(len(native) == 5, "NATIVE_ARTIFACT_COUNT")
    expected_paths = [build["worker_package_path"], build["telemetry_layer_path"], lam + "/bootstrap/bootstrap",
                      lam + "/telemetry-extension/bootstrap", str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher")]
    expected_hashes = [build["package_sha256"], build["telemetry_layer_sha256"], build["bootstrap_sha256"],
                       build["extension_sha256"], build["launcher_sha256"]]
    _must([r["path"] for r in native] == expected_paths and [r["sha256"] for r in native] == expected_hashes, "NATIVE_BINDING_CHANGED")
    for ref in native:
        stream_file_ref(ref)

    helper = pinned_helper()
    paths, identities = helper.validate_local_members({"members": eligible})
    helper.no_open_handles(paths)
    return {"status": "READ_ONLY_RELEASE_BRIDGE_PREFLIGHT_OK_NO_SIDECARS_NO_UNLINK", "inventory_ref": inv_ref,
            "adoption_ref": adoption_ref, "review_ref": review_ref, "hosted_audit_ref": audit_ref,
            "archive_sha256": obj["sha256"], "eligible_count": len(eligible),
            "eligible_bytes": sum(r["bytes"] for r in eligible), "context_retained_count": len(context),
            "local_member_count_verified": len(identities), "local_identities": identities,
            "run_identity": run_identity, "artifact_id": artifact["artifact_id"],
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
