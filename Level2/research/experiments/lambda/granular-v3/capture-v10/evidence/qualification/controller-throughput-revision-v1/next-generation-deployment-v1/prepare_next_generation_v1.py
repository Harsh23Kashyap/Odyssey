#!/usr/bin/env python3
"""Read-only local preparation of the next immutable deployment identity plan.

This script performs no AWS operations and does not create deployment resources.
It is deliberately not run while the identical-worker build is still active.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXPECTED_FREEZE = "8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f"
EXPECTED_BUILD = "223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8"
EXPECTED_OLD_STOP_REQUEST_SHA256 = "05952a787ddab1725009b7151061d1daa1e18d3c41f631e8cf1cd362d333cb33"
EXPECTED_PRIOR_F3_RESUME_SHA256 = "54a1cccf4a7111340e5842490bb95cbd0c6bf4c2a8e08ff6609f830bf9b4acaa"
PLAN_PATH = HERE / "next-generation-plan.json"
PREP_PATH = HERE / "plan-preparation-receipt.json"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def load(path: Path, code: str):
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def main() -> None:
    sys.path.insert(0, str(ROOT / "python"))
    from archive import source_paths, verify_sources
    from campaign import (configuration, launch_preconditions, requires_worker_rebuild,
                          require_gate)
    from controller import (build_artifact_path, ledger_path, platform_capture_mode)
    from deployment_generation import resolve_generation
    from budget_policy import approved_cell_caps

    require(not PLAN_PATH.exists() and not PLAN_PATH.is_symlink(), "PLAN_ALREADY_EXISTS_REVIEW_EXISTING")
    require(not PREP_PATH.exists() and not PREP_PATH.is_symlink(), "PREPARATION_RECEIPT_ALREADY_EXISTS")
    config = configuration(ROOT)
    launch_preconditions(ROOT)
    require_gate(ROOT, "build")
    require(verify_sources(ROOT) == EXPECTED_FREEZE, "SOURCE_FREEZE_NOT_THE_REVIEWED_VERIFICATION")

    freeze_path = ROOT / "evidence/source/freeze.json"
    build_path = ROOT / "evidence/build/manifest.json"
    qualification_path = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
    require(sha_file(freeze_path) == EXPECTED_FREEZE, "FREEZE_BYTES_MISMATCH")
    manifest = load(build_path, "BUILD_MANIFEST_INVALID")
    build_sha = sha_file(build_path)
    require(manifest.get("source_freeze_sha256") == EXPECTED_FREEZE, "BUILD_SOURCE_FREEZE_MISMATCH")
    require(build_sha == EXPECTED_BUILD, "BUILD_MANIFEST_NOT_THE_REVIEWED_SUCCESSFUL_REUSE")
    require(manifest.get("build_mode") == "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
            and manifest.get("reuse_identical_worker_requested") is True
            and isinstance(manifest.get("previous_build_manifest_sha256"), str),
            "STRICT_IDENTICAL_WORKER_REUSE_NOT_PROVEN")

    previous_sha = manifest["previous_build_manifest_sha256"]
    previous_path = ROOT / "evidence/build/history" / ("manifest.json." + previous_sha + ".json")
    require(previous_path.is_file() and not previous_path.is_symlink()
            and sha_file(previous_path) == previous_sha, "PRIOR_BUILD_MANIFEST_HASH_NOT_RECOVERABLE")
    previous_manifest = load(previous_path, "PRIOR_BUILD_MANIFEST_INVALID")
    previous_freeze_path = ROOT / "evidence/source/history" / ("freeze.json." + previous_manifest.get("source_freeze_sha256", "") + ".json")
    require(previous_freeze_path.is_file() and not previous_freeze_path.is_symlink()
            and sha_file(previous_freeze_path) == previous_manifest.get("source_freeze_sha256"),
            "PRIOR_FREEZE_HASH_NOT_RECOVERABLE")
    old_rows = {row["path"]: row for row in load(previous_freeze_path, "PRIOR_FREEZE_INVALID")["artifacts"]}
    current_files = {str(path.relative_to(ROOT)): path for path in source_paths(ROOT)}
    current_worker_paths = {name for name, path in current_files.items() if requires_worker_rebuild(ROOT, path)}
    prior_worker_paths = {name for name in old_rows if requires_worker_rebuild(ROOT, ROOT / name)}
    require(current_worker_paths == prior_worker_paths, "WORKER_INPUT_PATH_SET_CHANGED")
    for name in sorted(current_worker_paths):
        path = current_files[name]
        row = old_rows.get(name)
        require(row is not None and row.get("bytes") == path.stat().st_size
                and row.get("sha256") == sha_file(path), "WORKER_INPUT_BYTES_CHANGED:" + name)

    package = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer = build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    generation = resolve_generation(ROOT, config, package, layer)
    require((generation.source_freeze_sha256, generation.build_manifest_sha256,
             generation.worker_package_sha256, generation.telemetry_layer_sha256)
            == (EXPECTED_FREEZE, build_sha, manifest.get("package_sha256"), manifest.get("telemetry_layer_sha256")),
            "RESOLVED_GENERATION_MISMATCH")
    require(manifest.get("reuse_reason") == "EXPLICIT_IDENTICAL_WORKER_OPT_IN",
            "BUILD_REUSE_REASON_NOT_EXPLICIT")

    qualification = load(qualification_path, "QUALIFICATION_RECEIPT_INVALID")
    require(qualification.get("outcome") == "PASS"
            and qualification.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and qualification.get("source_freeze_sha256") == generation.source_freeze_sha256
            and qualification.get("build_manifest_sha256") == generation.build_manifest_sha256
            and qualification.get("worker_package_sha256") == generation.worker_package_sha256
            and qualification.get("telemetry_layer_sha256") == generation.telemetry_layer_sha256
            and qualification.get("main_campaign_admitted") is False,
            "CURRENT_GENERATION_LOCAL_QUALIFICATION_MISSING_OR_MISMATCHED")
    for ref in qualification.get("evidence", []):
        path = Path(ref["path"])
        path = path if path.is_absolute() else ROOT / path
        require(path.is_file() and not path.is_symlink()
                and path.stat().st_size == ref["bytes"] and sha_file(path) == ref["sha256"],
                "QUALIFICATION_EVIDENCE_CHANGED:" + str(path))

    stop_path = ROOT / "evidence/control/stop-request.json"
    resume_path = ROOT / "evidence/control/stop-resumed.json"
    stop = load(stop_path, "STOP_REQUEST_INVALID")
    prior_resume = load(resume_path, "PRIOR_RESUME_ACK_INVALID")
    require(sha_file(stop_path) == EXPECTED_OLD_STOP_REQUEST_SHA256
            and sha_file(resume_path) == EXPECTED_PRIOR_F3_RESUME_SHA256
            and prior_resume.get("stop_request_sha256") == EXPECTED_OLD_STOP_REQUEST_SHA256
            and prior_resume.get("source_freeze_sha256") == "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705",
            "PRESERVE_AND_REVIEW_NEW_GENERATION_STOP_ACK")
    require(prior_resume.get("stop_request_sha256") == EXPECTED_OLD_STOP_REQUEST_SHA256,
            "ORIGINAL_STOP_ACKNOWLEDGEMENT_CHANGED")
    # The next-generation history review and stop-resume acknowledgement follow
    # deployment. This preparation records the old acknowledgement and requires
    # root to create a separate generation-bound acknowledgement before readiness.

    readiness = ledger_path(ROOT, "readiness")
    raw = readiness.read_bytes()
    require(raw.endswith(b"\n"), "READINESS_LEDGER_TORN")
    lines = raw.splitlines(keepends=True)
    rows = [json.loads(line) for line in lines]
    dispatch = {row["attempt_id"]: row for row in rows if row.get("record_type") == "DISPATCH"}
    terminals = {row["attempt_id"]: row for row in rows if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    require(set(dispatch) == set(terminals), "UNPAIRED_READINESS_ATTEMPT")
    cap_overrides = approved_cell_caps(ROOT, config)
    expected_overrides = {"Q3-sf2-m10240-n1": 6,
                          "Q6-sf2-m10240-n1": 4,
                          "Q1-sf5-m10240-n1": 4}
    require(cap_overrides == expected_overrides, "APPROVED_READINESS_CELL_CAPS_CHANGED")
    default_cap = config["blocks"]["readiness"]["cap"]
    counts = {}
    for row in dispatch.values():
        cell = row.get("cell_id")
        require(isinstance(cell, str) and bool(cell), "READINESS_CELL_ID_MISSING")
        counts[cell] = counts.get(cell, 0) + 1
    observed_caps = {cell: cap_overrides.get(cell, default_cap) for cell in counts}
    require(all(counts[cell] <= observed_caps[cell] for cell in counts), "READINESS_LIFETIME_CAP_EXCEEDED")
    e760_rows = [row for row in dispatch.values() if row.get("attempt_id", "").startswith("e760")]
    require(len(e760_rows) == 1 and e760_rows[0].get("cell_id") == "Q6-sf5-m10240-n2",
            "E760_CHARGE_NOT_BOUND_TO_EXPECTED_CELL")
    require(all(row.get("deployment_identity") for row in dispatch.values()), "READINESS_DEPLOYMENT_IDENTITY_MISSING")

    plan = {
        "schema_version": 1,
        "status": "PREPARED_LOCAL_ONLY_NOT_DEPLOYED",
        "campaign_id": config["campaign_id"],
        "aws": {key: config["aws"][key] for key in ("account", "region", "profile", "bucket", "function_prefix")},
        "generation": {
            "source_freeze_sha256": generation.source_freeze_sha256,
            "build_manifest_sha256": generation.build_manifest_sha256,
            "worker_package_sha256": generation.worker_package_sha256,
            "worker_package_bytes": package.stat().st_size,
            "telemetry_layer_sha256": generation.telemetry_layer_sha256,
            "telemetry_layer_bytes": layer.stat().st_size,
            "function_prefix": generation.function_prefix,
            "function_names": [generation.function_prefix + "-m" + str(memory) for memory in config["matrix"]["memory_mb"]],
            "generation_directory": str(generation.directory.relative_to(ROOT)),
            "generation_index": str((generation.directory / "index.json").relative_to(ROOT)),
        },
        "qualification": {"path": str(qualification_path.relative_to(ROOT)), "sha256": sha_file(qualification_path)},
        "strict_worker_reuse": {
            "reuse_requested": manifest["reuse_identical_worker_requested"],
            "reuse_reason": manifest["reuse_reason"],
            "previous_build_manifest_sha256": previous_sha,
            "current_worker_input_count": len(current_worker_paths),
            "prior_worker_input_count": len(prior_worker_paths),
            "worker_input_set_equal": True,
            "worker_input_bytes_equal": True,
        },
        "s3": {
            "helper": "evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py",
            "helper_sha256": "8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578",
            "object_key_prefix": f"campaigns/{config['campaign_id']}/deployment/{generation.source_freeze_sha256}/{generation.build_manifest_sha256}/{generation.worker_package_sha256}",
            "must_full_get_verify_worker_and_layer": True,
            "must_record_key_version_etag_bytes_sha256": True,
        },
        "readiness_history": {
            "cap_approval_sources": {
                "base_path": "python/readiness_cell_approval.json",
                "base_sha256": sha_file(ROOT / "python/readiness_cell_approval.json"),
                "amendment_path": "python/readiness_cell_cap_amendment.json",
                "amendment_sha256": sha_file(ROOT / "python/readiness_cell_cap_amendment.json"),
                "policy_path": "python/budget_policy.py",
                "policy_sha256": sha_file(ROOT / "python/budget_policy.py"),
            },
            "ledger_path": str(readiness.relative_to(ROOT)),
            "prefix_bytes": len(raw),
            "prefix_sha256": sha_bytes(raw),
            "dispatch_count": len(dispatch),
            "terminal_count": len(terminals),
            "lifetime_counts": counts,
            "approved_cell_cap_overrides": cap_overrides,
            "default_cell_cap": default_cap,
            "effective_observed_cell_caps": observed_caps,
            "e760_consumed": True,
            "e760_cell_id": e760_rows[0]["cell_id"],
            "e760_cell_remaining": observed_caps[e760_rows[0]["cell_id"]] - counts[e760_rows[0]["cell_id"]],
            "ledger_must_remain_unchanged_before_review": True,
        },
        "stop_control": {
            "original_stop_request_sha256": EXPECTED_OLD_STOP_REQUEST_SHA256,
            "prior_resume_ack_sha256": EXPECTED_PRIOR_F3_RESUME_SHA256,
            "prior_resume_ack_must_be_preserved": True,
            "new_root_reviewed_resume_ack_required": True,
            "new_resume_must_bind_generation_index_and_history_review": True,
            "new_history_review_pending_until_deployment": True,
            "main_campaign_admitted": False,
        },
        "invoked": False,
        "aws_calls_made": False,
    }
    plan_bytes = (json.dumps(plan, indent=2, sort_keys=True) + "\n").encode()
    prep = {
        "schema_version": 1,
        "status": "PREPARATION_COMPLETE_NO_AWS",
        "plan_path": str(PLAN_PATH.relative_to(ROOT)),
        "plan_sha256": sha_bytes(plan_bytes),
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "qualification_sha256": sha_file(qualification_path),
        "readiness_prefix_sha256": sha_bytes(raw),
        "aws_calls_made": False,
        "created_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
    }
    for path, data in ((PLAN_PATH, plan_bytes), (PREP_PATH, (json.dumps(prep, indent=2, sort_keys=True) + "\n").encode())):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("." + path.name + ".pending")
        with tmp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    print(json.dumps(prep, sort_keys=True))


if __name__ == "__main__":
    main()
