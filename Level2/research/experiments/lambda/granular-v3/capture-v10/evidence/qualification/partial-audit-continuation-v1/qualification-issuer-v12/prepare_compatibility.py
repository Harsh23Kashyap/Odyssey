#!/usr/bin/env python3
"""Prepare a V12 compatibility receipt and sidecar candidate only.

Run after the pinned local rotation copy is finalized, before verify-local,
freeze-source, and build. It makes no active-source/sidecar writes and no AWS
calls. The current V11 compatibility receipt and canonical qualification remain
the immutable ancestry inputs.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
BASE = ROOT / "evidence/qualification/in-region-archive-auditor-v1"
ROTATION = BASE / "session-rotation-v1"
PLAN = ROTATION / "promotion-recipe-v1/promotion-plan.json"
PLAN_FINAL_AUDIT = ROTATION / "promotion-recipe-v1/promotion-final-audit-v1.json"
V11_RECEIPT = BASE / "controller-stage/current-backend-binding-v1/candidate-v11/compatibility-receipt.json"
V11_PROOF = BASE / "controller-stage/root-promotion-v11/postfreeze-bridge-proof.json"
V11_IMMUTABLE = BASE / "controller-stage/root-promotion-v11/postfreeze-bridge-proof-immutable-inputs"
PREVIOUS_FREEZE = BASE / "controller-stage/root-promotion-v1/prior/evidence/source/freeze.json"
PREVIOUS_INDEX = ROOT / "evidence/deployment/generations/8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
READINESS = ROOT / "evidence/raw/readiness.jsonl"
ACTIVE_SIDECAR = ROOT / "python/archive_auditor_binding.json"
STAGE = BASE / "controller-stage"
OUTPUT = HERE / "compatibility-v12-r2"
NEW_PATH = "tests/test_session_rotation.py"
EXPECTED_PLAN = "92bc10052b493ae9c35461ed41a443ce161b18f3f88cabccc778cfaff89900c0"
EXPECTED_PROMOTION_FINAL_AUDIT = "2ac18accd0b7cf3872ae87cda4c65b404ade78581ac3fedcb672c96bdd7a518e"
EXPECTED_V11_RECEIPT = "eef2a087cac68c7f39a42c78c668653655b87ada333eae6403562e40742791b8"
EXPECTED_V11_PROOF = "00d2ff7370e3d737b3d6d695cb58bf217e622ff862922dac6c12f9d3ff5eafe2"
EXPECTED_CANONICAL = "05d51069f0fc79113a3f14bdc41b7115af14ea1cbb4ad2dfbb50728c1ffbfe51"
EXPECTED_PREVIOUS_FREEZE = "8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f"
EXPECTED_PREVIOUS_INDEX = "115868ff5590cc9ac94bcd90aa439bf17c075095fbf3423726ee14a9612b039d"
EXPECTED_V11_IDS = 18
EXPECTED_V12_IDS = 25
IDENTITY_FIELDS = (
    "worker_zip_sha256", "bootstrap_sha256", "helper_sha256", "telemetry_layer_sha256",
    "launcher_sha256", "config_sha256", "sql_sha256", "data_sha256", "plan_sha256",
    "trace_schema_sha256", "runtime_identity",
)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_SYMLINK_FILE:" + str(path))
    return sha_bytes(path.read_bytes())


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def load(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_SYMLINK_JSON:" + str(path))
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError("JSON_OBJECT_REQUIRED:" + str(path))
    return value


def root_path(relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("ROOT_RELATIVE_PATH_INVALID")
    p = ROOT
    for component in rel.parts:
        p = p / component
        if p.is_symlink():
            raise ValueError("ROOT_PATH_SYMLINK")
    if not p.is_file() or not p.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("ROOT_PATH_MISSING_OR_ESCAPES")
    return p


def verify_setup() -> dict:
    if (sha(PLAN) != EXPECTED_PLAN or sha(PLAN_FINAL_AUDIT) != EXPECTED_PROMOTION_FINAL_AUDIT
            or sha(V11_RECEIPT) != EXPECTED_V11_RECEIPT):
        raise ValueError("V12_PLAN_OR_V11_RECEIPT_PIN_CHANGED")
    if sha(V11_PROOF) != EXPECTED_V11_PROOF or sha(CANONICAL) != EXPECTED_CANONICAL:
        raise ValueError("V11_PROOF_OR_CANONICAL_PIN_CHANGED")
    if sha(PREVIOUS_FREEZE) != EXPECTED_PREVIOUS_FREEZE or sha(PREVIOUS_INDEX) != EXPECTED_PREVIOUS_INDEX:
        raise ValueError("PREVIOUS_DEPLOYMENT_PIN_CHANGED")
    plan = load(PLAN)
    final_audit = load(PLAN_FINAL_AUDIT)
    if (plan.get("status") != "LOCAL_COPY_APPLIED_FINAL_AUDIT_PENDING"
            or final_audit.get("status") != "LOCAL_SOURCE_PROMOTION_COPY_VERIFIED_GATES_NOT_RUN"
            or final_audit.get("promotion_plan", {}).get("sha256") != EXPECTED_PLAN
            or final_audit.get("aws_calls") != 0 or final_audit.get("reserve_access") is not False):
        raise ValueError("ROTATION_SOURCE_COPY_NOT_FINALIZED")
    for row in plan.get("source_inputs", []):
        staged = root_path(row["source"])
        active = root_path(row["target"])
        if (staged.stat().st_size != row["bytes"] or active.stat().st_size != row["bytes"]
                or sha(staged) != row["source_sha256"] or sha(active) != row["output_sha256"]):
            raise ValueError("ROTATION_COPY_BYTE_MISMATCH:" + row["target"])
    if sha(ACTIVE_SIDECAR) != "c9c10409fe7785b3c0fdf0fcca12ec2091065439d564330809a62e46824a31ab":
        raise ValueError("ACTIVE_V11_SIDECAR_CHANGED_BEFORE_RENEWAL")
    return {"plan": plan, "final_audit": final_audit}


def build_maps_and_accepted() -> tuple[dict, dict, list[str], dict, dict, dict]:
    sys.path[:0] = [str(ROOT / "python"), str(STAGE),
                    str(STAGE / "promotion-rebind-recipe-v1")]
    import archive
    import campaign
    import controller
    from archive_auditor_session import validate_worker_compatibility
    from promotion_rebind_recipe import validate_acyclic_binding

    old_map, _ = controller._source_map_from_freeze(ROOT, PREVIOUS_FREEZE, previous=True)
    current_map = {str(path.relative_to(ROOT)): archive.digest(path)
                   for path in archive.source_paths(ROOT)}
    current_map.pop("python/archive_auditor_binding.json", None)
    delta = sorted({path for path in set(old_map) | set(current_map)
                    if old_map.get(path) != current_map.get(path)}
                   | {"python/archive_auditor_binding.json"})
    old_receipt = load(V11_RECEIPT)
    expected_delta = sorted(set(old_receipt["controller_only_changed_paths"]) | {NEW_PATH})
    if delta != expected_delta:
        raise ValueError("V12_CONTROLLER_ONLY_DELTA_MISMATCH")
    worker_previous = {path: digest for path, digest in old_map.items()
                       if campaign.requires_worker_rebuild(ROOT, ROOT / path)}
    worker_current = {path: digest for path, digest in current_map.items()
                      if campaign.requires_worker_rebuild(ROOT, ROOT / path)}
    if worker_previous != worker_current:
        raise ValueError("V12_WORKER_INPUT_MAP_CHANGED")

    index = load(PREVIOUS_INDEX)
    order = json.loads((ROOT / "evidence/orders/readiness.json").read_bytes())
    memory_by_cell = {row["cell_id"]: row["memory_mb"] for row in order}
    function_by_memory = {row["memory_mb"]: row for row in index.get("functions", [])}
    rows = [json.loads(line) for line in READINESS.read_text().splitlines() if line.strip()]
    dispatches = {row["attempt_id"]: row for row in rows if row.get("record_type") == "DISPATCH"}
    outcomes = {row["attempt_id"]: row for row in rows if row.get("record_type") == "OUTCOME"}
    accepted = []
    for attempt, outcome in outcomes.items():
        dispatch = dispatches.get(attempt)
        if outcome.get("qualification", {}).get("benchmark_eligible") is not True or not dispatch:
            continue
        function = function_by_memory.get(memory_by_cell.get(dispatch.get("cell_id")))
        identity = {"function_name": function.get("function_name"),
                    "version": function.get("version"),
                    "package_sha256": function.get("package_sha256")} if function else None
        if function and dispatch.get("deployment_identity") == identity:
            accepted.append(attempt)
    accepted.sort()
    if len(accepted) != EXPECTED_V12_IDS or len(set(accepted)) != EXPECTED_V12_IDS:
        raise ValueError("V12_ACCEPTED_READINESS_COUNT_NOT_25")
    for attempt in accepted:
        matches = [row for row in rows if row.get("attempt_id") == attempt]
        dispatch_rows = [row for row in matches if row.get("record_type") == "DISPATCH"]
        outcome_rows = [row for row in matches if row.get("record_type") == "OUTCOME"]
        if (len(dispatch_rows) != 1 or len(outcome_rows) != 1
                or outcome_rows[0].get("block") != "readiness"
                or outcome_rows[0].get("qualification", {}).get("query_correct") is not True
                or outcome_rows[0].get("qualification", {}).get("benchmark_eligible") is not True):
            raise ValueError("V12_ACCEPTED_READINESS_LEDGER_ROW_INVALID")
    prior_ids = old_receipt.get("accepted_readiness_attempt_ids", [])
    if len(prior_ids) != EXPECTED_V11_IDS or not set(prior_ids).issubset(accepted):
        raise ValueError("V12_PRIOR_READINESS_SEEDS_NOT_PRESERVED")

    basis = {
        "sql": sorted(path for path in old_map if path.startswith("config/sql/")),
        "plan": sorted(path for path in old_map if path in {
            "config/model-protocol.json", "config/preinvoke-catalog.json",
            "config/auxiliary-preinvoke-catalog.json", "config/preinvoke-catalog.json",
            "config/worker-measurement-catalog.json", "config/workloads.json"}),
        "trace_schema": sorted(path for path in old_map if path in {
            "crates/granular-trace/src/wire.rs", "python/trace_reader.py",
            "src/bin/remote_trace_probe.rs", "src/bin/remote_trace_session.rs",
            "src/bin/worker_remote_trace.rs"}),
    }
    if any(not value for value in basis.values()):
        raise ValueError("V12_IDENTITY_SOURCE_SET_EMPTY")
    identity = {
        "worker_zip_sha256": old_receipt["worker_zip_sha256"],
        "bootstrap_sha256": old_receipt["bootstrap_sha256"],
        "helper_sha256": old_receipt["helper_sha256"],
        "telemetry_layer_sha256": old_receipt["telemetry_layer_sha256"],
        "launcher_sha256": old_receipt["launcher_sha256"],
        "config_sha256": old_map["config/campaign.json"],
        "sql_sha256": sha_bytes(json_bytes({path: old_map[path] for path in basis["sql"]})),
        "data_sha256": old_map["config/dataset-manifest.json"],
        "plan_sha256": sha_bytes(json_bytes({path: old_map[path] for path in basis["plan"]})),
        "trace_schema_sha256": sha_bytes(json_bytes({path: old_map[path] for path in basis["trace_schema"]})),
        "runtime_identity": old_receipt["runtime_identity"],
    }
    receipt = dict(old_receipt)
    receipt["accepted_readiness_attempt_ids"] = accepted
    receipt["controller_only_changed_paths"] = delta
    derivation = dict(receipt.get("identity_derivation", {}))
    derivation.update({
        "current_source_map_sha256": sha_bytes(json_bytes(current_map)),
        "current_source_map_count": len(current_map),
        "current_worker_input_map_sha256": sha_bytes(json_bytes(worker_current)),
        "current_worker_input_count": len(worker_current),
        "approved_test_fixture_paths": sorted(set(derivation.get("approved_test_fixture_paths", []))
                                               | {NEW_PATH}),
    })
    derivation["approved_test_fixture_sha256"] = {
        path: current_map[path] for path in derivation["approved_test_fixture_paths"]
        if path in current_map}
    receipt["identity_derivation"] = derivation
    for key in IDENTITY_FIELDS:
        if receipt.get(key) != identity[key]:
            raise ValueError("V12_HARD_IDENTITY_DRIFT:" + key)
    sidecar = load(ACTIVE_SIDECAR)
    compat = dict(sidecar.get("compatibility", {}))
    current_identity = {key: receipt[key] for key in IDENTITY_FIELDS}
    previous_identity = dict(current_identity,
        source_freeze_sha256=receipt["previous_source_freeze_sha256"],
        build_manifest_sha256=receipt["previous_build_manifest_sha256"])
    compat["previous_worker_identity"] = previous_identity
    compat["current_worker_identity"] = current_identity
    compat["previous_worker_inputs"] = dict(worker_previous)
    compat["current_worker_inputs"] = dict(worker_current)
    sidecar["compatibility"] = compat
    validate_worker_compatibility(
        receipt,
        previous=compat["previous_worker_identity"],
        current=compat["current_worker_identity"],
        worker_inputs_previous=worker_previous,
        worker_inputs_current=worker_current,
        source_paths_previous=old_map,
        source_paths_current=current_map,
        policy_sidecar_path="python/archive_auditor_binding.json")
    return old_map, current_map, accepted, receipt, sidecar, validate_acyclic_binding


def main() -> None:
    verify_setup()
    if OUTPUT.exists() or OUTPUT.is_symlink():
        raise RuntimeError("V12_COMPATIBILITY_OUTPUT_ALREADY_EXISTS")
    _old, _current, accepted, receipt, sidecar, validate_binding = build_maps_and_accepted()
    OUTPUT.mkdir(parents=True, exist_ok=False)
    receipt_path = OUTPUT / "compatibility-receipt.json"
    receipt["readiness_attempts_rerun"] = False
    receipt["feature_generation_changed"] = False
    receipt_bytes = json_bytes(receipt)
    receipt_sha = sha_bytes(receipt_bytes)
    receipt["controller_only_changed_paths"] = sorted(receipt["controller_only_changed_paths"])
    sidecar["compatibility"]["receipt_path"] = str(receipt_path.relative_to(ROOT))
    sidecar["compatibility"]["receipt_sha256"] = receipt_sha
    sidecar_bytes = json_bytes(sidecar)
    receipt_path.write_bytes(receipt_bytes)
    sidecar_path = OUTPUT / "archive_auditor_binding.json.candidate"
    sidecar_path.write_bytes(sidecar_bytes)
    validate_binding(receipt, sidecar, receipt_sha)
    # The candidate files are immutable evidence, never active source. Root must
    # review and explicitly install the sidecar candidate before source freeze.
    manifest = {
        "schema_version": 1,
        "status": "V12_COMPATIBILITY_AND_SIDECAR_CANDIDATE_PREPARED_NOT_INSTALLED",
        "compatibility_receipt": {"path": str(receipt_path.relative_to(ROOT)),
                                   "bytes": len(receipt_bytes), "sha256": receipt_sha},
        "sidecar_candidate": {"path": str(sidecar_path.relative_to(ROOT)),
                              "bytes": len(sidecar_bytes), "sha256": sha_bytes(sidecar_bytes)},
        "accepted_readiness_count": len(accepted),
        "accepted_attempt_ids": accepted,
        "prior_v11_receipt_sha256": EXPECTED_V11_RECEIPT,
        "prior_v11_proof_sha256": EXPECTED_V11_PROOF,
        "prior_canonical_sha256": EXPECTED_CANONICAL,
        "compatibility_delta_addition": [NEW_PATH],
        "active_sidecar_changed": False,
        "freeze_or_build_claimed": False,
        "aws_calls": 0,
        "reserve_access": False,
    }
    manifest_path = OUTPUT / "preparation-manifest.json"
    manifest_path.write_bytes(json_bytes(manifest))
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__":
    main()
