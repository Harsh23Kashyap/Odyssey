#!/usr/bin/env python3
"""Evidence-only V12 controller-context renewal preparation.

This tool never writes active source, sidecar, freeze/build, canonical
qualification, AWS, or reserve data. It reuses the V11 local generation-bridge
verifier with the V12 promotion plan's exact staged files, then can write only a
noncanonical qualification candidate and content-addressed prior snapshot.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
BASE = ROOT / "evidence/qualification/in-region-archive-auditor-v1"
ROTATION = BASE / "session-rotation-v1"
PLAN = ROTATION / "promotion-recipe-v1/promotion-plan.json"
PROMOTION_FINAL_AUDIT = ROTATION / "promotion-recipe-v1/promotion-final-audit-v1.json"
BRIDGE = BASE / "controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
SIDECAR = ROOT / "python/archive_auditor_binding.json"
FREEZE = ROOT / "evidence/source/freeze.json"
BUILD = ROOT / "evidence/build/manifest.json"
READINESS = ROOT / "evidence/raw/readiness.jsonl"
OLD_CANONICAL_SHA256 = "05d51069f0fc79113a3f14bdc41b7115af14ea1cbb4ad2dfbb50728c1ffbfe51"
OLD_BRIDGE_SHA256 = "00d2ff7370e3d737b3d6d695cb58bf217e622ff862922dac6c12f9d3ff5eafe2"
PLAN_SHA256 = "92bc10052b493ae9c35461ed41a443ce161b18f3f88cabccc778cfaff89900c0"
PROMOTION_FINAL_AUDIT_SHA256 = "2ac18accd0b7cf3872ae87cda4c65b404ade78581ac3fedcb672c96bdd7a518e"
V11_RECEIPT = BASE / "controller-stage/current-backend-binding-v1/candidate-v11/compatibility-receipt.json"
V11_BRIDGE = BASE / "controller-stage/root-promotion-v11/postfreeze-bridge-proof.json"
HISTORY_DIR = ROOT / "evidence/qualification/history"
NEW_ACCEPTED_COUNT = 25
NEW_COMPATIBILITY_PATH = "tests/test_session_rotation.py"
HARD_IDENTITIES = (
    "worker_zip_sha256", "bootstrap_sha256", "helper_sha256",
    "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
    "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256",
    "runtime_identity",
)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_SYMLINK_FILE:" + str(path))
    return sha_bytes(path.read_bytes())


def canonical_json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def load_json(path: Path, code: str) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(code)
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(code)
    return value


def checked_root_path(relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("EVIDENCE_PATH_INVALID:" + relative)
    cursor = ROOT
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("EVIDENCE_PATH_SYMLINK:" + relative)
    if not cursor.is_file() or not cursor.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("EVIDENCE_PATH_MISSING_OR_ESCAPES_ROOT:" + relative)
    return cursor


def verify_reference(ref: dict, *, parent: Path | None = None) -> Path:
    if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
        raise ValueError("PROOF_REFERENCE_INVALID")
    path = checked_root_path(ref["path"])
    if (type(ref.get("bytes")) is not int or path.stat().st_size != ref["bytes"]
            or sha(path) != ref.get("sha256")):
        raise ValueError("PROOF_REFERENCE_HASH_OR_SIZE_MISMATCH:" + ref["path"])
    if parent is not None and path.parent != parent:
        raise ValueError("PROOF_REFERENCE_NOT_IN_IMMUTABLE_SNAPSHOT_DIRECTORY")
    return path


def load_bridge_module():
    spec = importlib.util.spec_from_file_location("v11_promotion_rebind_recipe", BRIDGE)
    if spec is None or spec.loader is None:
        raise RuntimeError("V11_BRIDGE_HELPER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_promotion_inputs(*, require_promoted: bool) -> dict:
    if sha(PLAN) != PLAN_SHA256:
        raise ValueError("ROTATION_PROMOTION_PLAN_HASH_MISMATCH")
    plan = load_json(PLAN, "ROTATION_PROMOTION_PLAN_INVALID")
    if (plan.get("status") != "LOCAL_COPY_APPLIED_FINAL_AUDIT_PENDING"
            or plan.get("deployment_or_cloud_actions") is not False
            or plan.get("worker_model_configuration_changes") is not False
            or plan.get("compatibility_delta_addition") != [NEW_COMPATIBILITY_PATH]
            or plan.get("accepted_native_compatible_readiness_count_to_rebind") != NEW_ACCEPTED_COUNT):
        raise ValueError("ROTATION_PROMOTION_PLAN_SCOPE_CHANGED")
    if PROMOTION_FINAL_AUDIT.is_symlink() or not PROMOTION_FINAL_AUDIT.is_file():
        raise ValueError("ROTATION_PROMOTION_FINAL_AUDIT_MISSING")
    if sha(PROMOTION_FINAL_AUDIT) != PROMOTION_FINAL_AUDIT_SHA256:
        raise ValueError("ROTATION_PROMOTION_FINAL_AUDIT_HASH_CHANGED")
    promotion_audit = load_json(PROMOTION_FINAL_AUDIT, "ROTATION_PROMOTION_FINAL_AUDIT_INVALID")
    if (promotion_audit.get("status") != "LOCAL_SOURCE_PROMOTION_COPY_VERIFIED_GATES_NOT_RUN"
            or promotion_audit.get("promotion_plan", {}).get("sha256") != PLAN_SHA256
            or promotion_audit.get("campaign_gates_run") is not False
            or promotion_audit.get("aws_calls") != 0
            or promotion_audit.get("reserve_access") is not False):
        raise ValueError("ROTATION_PROMOTION_FINAL_AUDIT_SCOPE_INVALID")
    original_verify_stage = None
    bridge = load_bridge_module()
    original_verify_stage = bridge.verify_stage
    # Keep the V11 baseline pin verification, then independently bind the V12
    # staged inputs and active files. V11's fixed ACTIVE_PATHS are deliberately
    # not used because the reviewed rotation client is a new evidence-stage.
    baseline_pins = original_verify_stage()
    mapping = {}
    for row in plan.get("source_inputs", []):
        if (not isinstance(row, dict) or row.get("source_sha256") != row.get("output_sha256")
                or type(row.get("bytes")) is not int):
            raise ValueError("ROTATION_PLAN_SOURCE_ROW_INVALID")
        staged = checked_root_path(row["source"])
        if staged.stat().st_size != row["bytes"] or sha(staged) != row["source_sha256"]:
            raise ValueError("ROTATION_STAGED_SOURCE_MISMATCH:" + row.get("source", "?"))
        target = checked_root_path(row["target"])
        if require_promoted:
            if target.stat().st_size != row["bytes"] or sha(target) != row["output_sha256"]:
                raise ValueError("ROTATION_ACTIVE_SOURCE_NOT_PROMOTED:" + row["target"])
        mapping[row["target"]] = staged
    if set(mapping) != {
        "python/controller.py", "python/archive_auditor_session.py",
        "tests/test_archive_auditor_session.py",
        "tests/test_controller_auditor_generation_bridge.py",
        "tests/test_session_rotation.py",
    }:
        raise ValueError("ROTATION_PROMOTION_PATH_SET_CHANGED")
    bridge.ACTIVE_PATHS = {
        "python/controller.py": mapping["python/controller.py"],
        "python/archive_auditor_session.py": mapping["python/archive_auditor_session.py"],
        "python/helper_capture.py": BASE / "controller-stage/helper_capture.py",
        "python/remote_archive.py": BASE / "controller-stage/remote_archive.py",
        "python/archive_auditor_binding.json": HERE / "compatibility-v12-r2/archive_auditor_binding.json.candidate",
    }
    def verify_v12_stage() -> dict:
        result = dict(baseline_pins)
        result.update({"status": "V11_BASELINE_AND_ROTATION_V12_STAGE_VERIFIED",
                       "rotation_promotion_plan_sha256": PLAN_SHA256,
                       "rotation_promotion_final_audit_sha256": sha(PROMOTION_FINAL_AUDIT),
                       "rotation_inputs": [
                           {"path": row["source"], "target": row["target"],
                            "bytes": row["bytes"], "sha256": row["source_sha256"]}
                           for row in plan["source_inputs"]]})
        return result
    bridge.verify_stage = verify_v12_stage
    return {"bridge": bridge, "plan": plan, "stage_pins": verify_v12_stage()}


def verify_prior_rebind(canonical: dict) -> tuple[dict, dict]:
    old_rebind = canonical.get("controller_context_rebind")
    if not isinstance(old_rebind, dict) or old_rebind.get("status") != "CANONICAL_LOCAL_QUALIFICATION_REBOUND":
        raise ValueError("V11_CANONICAL_REBIND_MISSING")
    if (old_rebind.get("proof_path") != str(V11_BRIDGE.relative_to(ROOT))
            or sha(V11_BRIDGE) != OLD_BRIDGE_SHA256
            or old_rebind.get("proof_sha256") != OLD_BRIDGE_SHA256):
        raise ValueError("V11_CANONICAL_REBIND_PROOF_MISMATCH")
    old_bridge = load_json(V11_BRIDGE, "V11_BRIDGE_PROOF_INVALID")
    prior_ids = old_rebind.get("accepted_readiness_attempt_ids")
    old_compat = load_json(V11_RECEIPT, "V11_COMPATIBILITY_RECEIPT_INVALID")
    if (not isinstance(prior_ids, list) or len(prior_ids) != 18 or len(set(prior_ids)) != 18
            or prior_ids != old_compat.get("accepted_readiness_attempt_ids")
            or old_rebind.get("previous_runtime_generation") is None):
        raise ValueError("V11_PRIOR_ACCEPTED_SET_OR_GENERATION_INVALID")
    return old_rebind, old_bridge


def prepare_candidate(proof_path: Path, output_path: Path) -> dict:
    verify_promotion_inputs(require_promoted=True)
    if sha(CANONICAL) != OLD_CANONICAL_SHA256:
        raise ValueError("V12_CANONICAL_PRECONDITION_CHANGED")
    canonical = load_json(CANONICAL, "CANONICAL_QUALIFICATION_INVALID")
    if (len(canonical.get("evidence", [])) != 1571
            or canonical.get("outcome") != "PASS"
            or canonical.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or canonical.get("main_campaign_admitted") is not False):
        raise ValueError("V12_CANONICAL_SCOPE_OR_EVIDENCE_COUNT_INVALID")
    old_rebind, old_bridge = verify_prior_rebind(canonical)
    proof_path = proof_path if proof_path.is_absolute() else ROOT / proof_path
    if proof_path.is_symlink() or not proof_path.is_file() or not proof_path.resolve().is_relative_to(ROOT):
        raise ValueError("V12_BRIDGE_PROOF_PATH_INVALID")
    output_path = output_path if output_path.is_absolute() else ROOT / output_path
    if output_path.is_symlink() or output_path.exists() or not output_path.resolve().is_relative_to(ROOT):
        raise ValueError("V12_CANDIDATE_OUTPUT_EXISTS_OR_ESCAPES_ROOT")
    proof = load_json(proof_path, "V12_BRIDGE_PROOF_INVALID")
    if (proof.get("status") != "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF"
            or proof.get("fresh_runtime_qualification_claimed") is not False
            or proof.get("deployment_changed") is not False or proof.get("aws_calls") != 0
            or proof.get("worker_runtime_reused") is not True):
        raise ValueError("V12_BRIDGE_PROOF_SCOPE_INVALID")
    if (proof.get("original_qualification", {}).get("path") != str(CANONICAL.relative_to(ROOT))
            or proof.get("original_qualification", {}).get("sha256") != OLD_CANONICAL_SHA256
            or proof.get("original_qualification", {}).get("bytes") != CANONICAL.stat().st_size):
        raise ValueError("V12_BRIDGE_ORIGINAL_CANONICAL_BINDING_MISMATCH")
    accepted = proof.get("readiness_ledger", {}).get("accepted_attempt_ids")
    bridge_validation = proof.get("generation_bridge", {}).get("compatibility_validation", {})
    compat_path = proof.get("generation_bridge", {}).get("compatibility_receipt_path")
    if not isinstance(compat_path, str):
        raise ValueError("V12_COMPATIBILITY_PATH_MISSING")
    compat = load_json(checked_root_path(compat_path), "V12_COMPATIBILITY_RECEIPT_INVALID")
    if (not isinstance(accepted, list) or len(accepted) != NEW_ACCEPTED_COUNT
            or len(set(accepted)) != NEW_ACCEPTED_COUNT or accepted != sorted(accepted)
            or accepted != compat.get("accepted_readiness_attempt_ids")
            or accepted != bridge_validation.get("accepted_readiness_attempt_ids")
            or not set(old_rebind["accepted_readiness_attempt_ids"]).issubset(accepted)
            or compat.get("readiness_attempts_rerun") is not False):
        raise ValueError("V12_ACCEPTED_READINESS_SET_INVALID")
    old_delta = set(old_bridge.get("generation_bridge", {}).get("compatibility_validation", {}).get(
        "controller_only_changed_paths", []))
    new_delta = set(bridge_validation.get("controller_only_changed_paths", []))
    if new_delta != old_delta | {NEW_COMPATIBILITY_PATH}:
        raise ValueError("V12_CONTROLLER_COMPATIBILITY_DELTA_INVALID")
    for key in HARD_IDENTITIES:
        if compat.get(key) != old_compat_value(key):
            raise ValueError("V12_HARD_IDENTITY_CHANGED:" + key)
    if compat.get("feature_generation_changed") is not False:
        raise ValueError("V12_FEATURE_GENERATION_CHANGE_FORBIDDEN")
    ledger_ref = proof.get("readiness_ledger", {})
    if ledger_ref.get("path") != str(READINESS.relative_to(ROOT)) or sha(READINESS) != ledger_ref.get("sha256"):
        raise ValueError("V12_READINESS_LEDGER_BINDING_MISMATCH")
    _verify_accepted_ledger(accepted)

    bridge = proof.get("generation_bridge", {})
    current_build_ref = proof.get("current_build_manifest") or {}
    current_freeze_ref = proof.get("current_source_freeze") or {}
    sidecar_ref = proof.get("sidecar") or {}
    if (current_build_ref.get("sha256") != sha(BUILD)
            or current_freeze_ref.get("sha256") != sha(FREEZE)
            or sidecar_ref.get("sha256") != sha(SIDECAR)
            or load_json(BUILD, "BUILD_MANIFEST_INVALID").get("source_freeze_sha256") != sha(FREEZE)):
        raise ValueError("V12_CURRENT_FREEZE_BUILD_SIDECAR_NOT_LIVE_BOUND")
    sidecar = load_json(SIDECAR, "SIDECAR_INVALID")
    if (sidecar.get("status") != "REVIEWED_ENABLED"
            or sidecar.get("reserve_integrity_only_enabled") is not True
            or sidecar.get("compatibility", {}).get("receipt_path") != compat_path
            or sidecar.get("compatibility", {}).get("receipt_sha256") != sha(checked_root_path(compat_path))):
        raise ValueError("V12_SIDECAR_RECEIPT_BINDING_INVALID")
    deployed = bridge.get("deployed_worker_package_sha256"), bridge.get("deployed_telemetry_layer_sha256")
    old_runtime = old_rebind.get("previous_runtime_generation", {})
    if deployed != (old_runtime.get("worker_package_sha256"), old_runtime.get("telemetry_layer_sha256")):
        raise ValueError("V12_PREVIOUS_NATIVE_RUNTIME_CHANGED")

    snapshot_root = ROOT / proof.get("immutable_input_snapshots", "")
    if not snapshot_root.is_dir() or snapshot_root.is_symlink() or not snapshot_root.resolve().is_relative_to(ROOT):
        raise ValueError("V12_PROOF_SNAPSHOT_ROOT_INVALID")
    refs = {
        "compatibility_receipt": proof.get("compatibility_receipt"),
        "current_sidecar": proof.get("sidecar"),
        "current_source_freeze": proof.get("current_source_freeze"),
        "current_build_manifest": proof.get("current_build_manifest"),
        "previous_generation_index": proof.get("prior_generation_index"),
    }
    additions = []
    seen = set()
    for ref in refs.values():
        item = verify_reference(ref, parent=snapshot_root)
        if ref["path"] in seen:
            raise ValueError("V12_DUPLICATE_EVIDENCE_PATH")
        seen.add(ref["path"])
        additions.append({"path": ref["path"], "bytes": ref["bytes"], "sha256": ref["sha256"]})
    proof_ref = {"path": str(proof_path.relative_to(ROOT),),
                 "bytes": proof_path.stat().st_size, "sha256": sha(proof_path)}
    if proof_ref["path"] in seen:
        raise ValueError("V12_DUPLICATE_BRIDGE_EVIDENCE_PATH")
    additions.append(proof_ref)
    if len(additions) != 6:
        raise ValueError("V12_EVIDENCE_ADDITION_COUNT_INVALID")

    history_path = HISTORY_DIR / f"telemetry-allocation-x86.json.{OLD_CANONICAL_SHA256}.json"
    if history_path.exists():
        if history_path.is_symlink() or sha(history_path) != OLD_CANONICAL_SHA256 or history_path.read_bytes() != CANONICAL.read_bytes():
            raise ValueError("V12_PRIOR_CANONICAL_HISTORY_COLLISION")
    else:
        history_path.parent.mkdir(parents=True, exist_ok=True)
        with history_path.open("xb") as stream:
            stream.write(CANONICAL.read_bytes())
            stream.flush()
    prior_context = {
        "schema_version": 1,
        "canonical_sha256": OLD_CANONICAL_SHA256,
        "history_path": str(history_path.relative_to(ROOT)),
        "history_sha256": OLD_CANONICAL_SHA256,
        "canonical_issuance": canonical.get("canonical_issuance"),
        "root_review": canonical.get("root_review"),
        "controller_context_rebind": canonical.get("controller_context_rebind"),
        "source_freeze_sha256": canonical.get("source_freeze_sha256"),
        "build_manifest_sha256": canonical.get("build_manifest_sha256"),
        "evidence_row_count": len(canonical["evidence"]),
        "previous_prior_canonical_context": canonical.get("prior_canonical_context"),
    }
    candidate = dict(canonical)
    candidate_preparation = dict(canonical.get("preparation", {}))
    candidate_preparation["v12_renewal_preparer_sha256"] = sha(Path(__file__))
    issuer_path = HERE / "issue_local_qualification_v12.py"
    candidate_preparation["issuer_sha256"] = sha(issuer_path)
    candidate.update({
        "source_freeze_sha256": current_freeze_ref["sha256"],
        "build_manifest_sha256": current_build_ref["sha256"],
        "canonical_receipt_precondition_sha256": OLD_CANONICAL_SHA256,
        "prior_canonical_context": prior_context,
        "evidence": [*canonical["evidence"], *additions],
        "candidate_only": True,
        "main_campaign_admitted": False,
        "review_script_sha256": sha(issuer_path),
        "preparation": candidate_preparation,
        "controller_context_rebind": {
            "status": "PREPARED_NOT_APPLIED",
            "proof_path": str(proof_path.relative_to(ROOT)),
            "proof_sha256": sha(proof_path),
            "original_qualification_path": str(CANONICAL.relative_to(ROOT)),
            "original_qualification_sha256": OLD_CANONICAL_SHA256,
            "previous_runtime_generation": {
                "source_freeze_sha256": bridge.get("deployed_source_freeze_sha256"),
                "build_manifest_sha256": bridge.get("deployed_build_manifest_sha256"),
                "worker_package_sha256": bridge.get("deployed_worker_package_sha256"),
                "telemetry_layer_sha256": bridge.get("deployed_telemetry_layer_sha256"),
            },
            "current_controller_source_freeze_sha256": current_freeze_ref["sha256"],
            "current_controller_build_manifest_sha256": current_build_ref["sha256"],
            "accepted_readiness_attempt_ids": accepted,
            "readiness_ledger_sha256": ledger_ref["sha256"],
            "prior_canonical_context_preserved": True,
            "prior_canonical_issuance_sha256": sha_bytes(canonical_json(canonical.get("canonical_issuance"))),
            "prior_rebind_sha256": sha_bytes(canonical_json(old_rebind)),
            "previous_context_rebind": old_rebind,
            "runtime_evidence_unchanged": True,
            "worker_build_inputs_unchanged": True,
            "binary_bytes_identical": True,
            "fresh_runtime_qualification_claimed": False,
            "deployment_changed": False,
            "main_campaign_admitted": False,
        },
    })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
    # Chain assertion: prior evidence bytes and all 1,571 row objects survive.
    if candidate["evidence"][:len(canonical["evidence"])] != canonical["evidence"]:
        raise ValueError("V12_PRIOR_EVIDENCE_ROWS_NOT_PRESERVED")
    return {"status": "QUALIFICATION_RENEWAL_CANDIDATE_PREPARED_NOT_APPLIED",
            "candidate_path": str(output_path.relative_to(ROOT)),
            "candidate_sha256": sha(output_path),
            "preserved_evidence_rows": len(canonical["evidence"]),
            "added_evidence_rows": len(additions),
            "evidence_rows_total": len(candidate["evidence"]),
            "accepted_readiness_count": len(accepted),
            "previous_rebind_preserved": True,
            "canonical_qualification_changed": False,
            "fresh_runtime_qualification_claimed": False,
            "main_campaign_admitted": False}


def old_compatibility() -> dict:
    return load_json(V11_RECEIPT, "V11_COMPATIBILITY_RECEIPT_INVALID")


def old_compat_value(key: str):
    return old_compatibility().get(key)


def _verify_accepted_ledger(accepted: list[str]) -> None:
    rows = [json.loads(line) for line in READINESS.read_text().splitlines() if line.strip()]
    dispatches = {}
    outcomes = {}
    for row in rows:
        attempt = row.get("attempt_id")
        if row.get("record_type") == "DISPATCH":
            dispatches.setdefault(attempt, []).append(row)
        elif row.get("record_type") == "OUTCOME":
            outcomes.setdefault(attempt, []).append(row)
    for attempt in accepted:
        ds, outs = dispatches.get(attempt, []), outcomes.get(attempt, [])
        if (len(ds) != 1 or len(outs) != 1 or outs[0].get("block") != "readiness"
                or outs[0].get("qualification", {}).get("query_correct") is not True
                or outs[0].get("qualification", {}).get("benchmark_eligible") is not True):
            raise ValueError("V12_ACCEPTED_READINESS_LEDGER_ROW_INVALID")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-stage", action="store_true",
                        help="verify V11 baseline pins and V12 staged/promoted bytes")
    parser.add_argument("--verify-postfreeze", nargs=3, metavar=("RECEIPT", "OUTPUT", "QUALIFICATION"),
                        help="reuse the V11 bridge verifier after freeze/build; no AWS")
    parser.add_argument("--prepare-candidate", nargs=2, metavar=("PROOF", "OUTPUT"),
                        help="write a noncanonical renewal candidate preserving the current chain")
    args = parser.parse_args()
    if args.verify_stage:
        state = verify_promotion_inputs(require_promoted=True)
        print(json.dumps(state["stage_pins"], sort_keys=True))
        return 0
    if args.verify_postfreeze:
        state = verify_promotion_inputs(require_promoted=True)
        result = state["bridge"].verify_postfreeze(
            Path(args.verify_postfreeze[0]), Path(args.verify_postfreeze[1]),
            Path(args.verify_postfreeze[2]))
        print(json.dumps(result, sort_keys=True))
        return 0
    if args.prepare_candidate:
        print(json.dumps(prepare_candidate(Path(args.prepare_candidate[0]),
                                           Path(args.prepare_candidate[1])), sort_keys=True))
        return 0
    parser.error("select one operation")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
