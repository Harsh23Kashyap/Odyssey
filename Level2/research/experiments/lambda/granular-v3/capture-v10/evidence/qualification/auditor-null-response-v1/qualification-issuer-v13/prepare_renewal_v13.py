#!/usr/bin/env python3
"""V13 controller-context proof and noncanonical candidate preparation.

The proof operation executes the existing production bridge verifier with the
four reviewed V13 candidate paths and installed sidecar. Candidate preparation
preserves every V12 evidence row and ancestry object, writes an exact historical
canonical snapshot when absent, and emits only a noncanonical candidate. Neither
operation issues a qualification, calls AWS, or reads reserve observations.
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
PLAN = HERE.parent / "v13-promotion-v2/promotion-plan.json"
PROMOTION_RECEIPT = HERE.parent / "v13-promotion-v2/promotion-receipt.json"
BRIDGE = BASE / "controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
SIDECAR = ROOT / "python/archive_auditor_binding.json"
FREEZE = ROOT / "evidence/source/freeze.json"
BUILD = ROOT / "evidence/build/manifest.json"
READINESS = ROOT / "evidence/raw/readiness.jsonl"
OLD_CANONICAL_SHA256 = "47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d"
OLD_BRIDGE_SHA256 = "53adcc3b817f11f964056a44109a9bf14259dacd62587a9357b0de695bfba2e2"
PLAN_SHA256 = "a3a6c7023253192ec140d8c889af88c3713f13fa3891a75495e1014e1aa09f76"
V12_RECEIPT = ROOT / "evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/compatibility-v12-r2/compatibility-receipt.json"
V12_BRIDGE = ROOT / "evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v12/postfreeze-proof-v12.json"
HISTORY_DIR = ROOT / "evidence/qualification/history"
NEW_ACCEPTED_COUNT = 26
ALLOWED_PROMOTION_PATHS = {"python/controller.py", "python/archive_auditor_session.py", "tests/test_archive_auditor_session.py", "tests/test_controller_auditor_recovery.py"}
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
        raise RuntimeError("V13_BRIDGE_HELPER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_promotion_inputs(*, require_promoted: bool) -> dict:
    if sha(PLAN) != PLAN_SHA256:
        raise ValueError("V13_PROMOTION_PLAN_HASH_MISMATCH")
    plan = load_json(PLAN, "V13_PROMOTION_PLAN_INVALID")
    if {row.get("active_path") for row in plan.get("source_files", [])} != ALLOWED_PROMOTION_PATHS:
        raise ValueError("V13_PROMOTION_PATH_SET_CHANGED")
    promotion = load_json(PROMOTION_RECEIPT, "V13_PROMOTION_RECEIPT_MISSING")
    if (promotion.get("status") != "REVIEWED_PYTHON_ONLY_CANDIDATE_APPLIED_NOT_QUALIFIED"
            or promotion.get("source_files") != plan["source_files"]
            or promotion.get("native_inputs_changed") is not False
            or promotion.get("lambda_invocations") != 0
            or promotion.get("main_campaign_admitted") is not False):
        raise ValueError("V13_PROMOTION_RECEIPT_SCOPE_INVALID")
    mapping = {}
    for row in plan["source_files"]:
        staged = checked_root_path(row["candidate_path"])
        if sha(staged) != row["candidate_sha256"] or staged.stat().st_size != row["candidate_bytes"]:
            raise ValueError("V13_STAGED_SOURCE_CHANGED")
        if require_promoted and sha(checked_root_path(row["active_path"])) != row["candidate_sha256"]:
            raise ValueError("V13_ACTIVE_SOURCE_NOT_PROMOTED")
        mapping[row["active_path"]] = staged
    bridge = load_bridge_module()
    stage_pins = bridge.verify_stage()
    # The four reviewed candidates are checked above. Unchanged native helper
    # and remote-archive code remain bound to their independently pinned stage.
    sidecar = load_json(SIDECAR, "V13_SIDECAR_INVALID")
    receipt_path = checked_root_path(sidecar["compatibility"]["receipt_path"])
    candidate_sidecar = receipt_path.parent / "archive_auditor_binding.json.candidate"
    if sha(candidate_sidecar) != sha(SIDECAR):
        raise ValueError("V13_REVIEWED_SIDECAR_NOT_INSTALLED")
    bridge.ACTIVE_PATHS = {
        "python/controller.py": mapping["python/controller.py"],
        "python/archive_auditor_session.py": mapping["python/archive_auditor_session.py"],
        "python/helper_capture.py": BASE / "controller-stage/helper_capture.py",
        "python/remote_archive.py": BASE / "controller-stage/remote_archive.py",
        "python/archive_auditor_binding.json": candidate_sidecar,
    }
    return {"bridge": bridge, "plan": plan, "stage_pins": stage_pins}

def verify_prior_rebind(canonical: dict) -> tuple[dict, dict]:
    old_rebind = canonical.get("controller_context_rebind")
    if not isinstance(old_rebind, dict) or old_rebind.get("status") != "CANONICAL_LOCAL_QUALIFICATION_REBOUND":
        raise ValueError("V12_CANONICAL_REBIND_MISSING")
    if (old_rebind.get("proof_path") != str(V12_BRIDGE.relative_to(ROOT))
            or sha(V12_BRIDGE) != OLD_BRIDGE_SHA256
            or old_rebind.get("proof_sha256") != OLD_BRIDGE_SHA256):
        raise ValueError("V12_CANONICAL_REBIND_PROOF_MISMATCH")
    old_bridge = load_json(V12_BRIDGE, "V13_BRIDGE_PROOF_INVALID")
    prior_ids = old_rebind.get("accepted_readiness_attempt_ids")
    old_compat = load_json(V12_RECEIPT, "V12_COMPATIBILITY_RECEIPT_INVALID")
    if (not isinstance(prior_ids, list) or len(prior_ids) != 25 or len(set(prior_ids)) != 25
            or prior_ids != old_compat.get("accepted_readiness_attempt_ids")
            or old_rebind.get("previous_runtime_generation") is None):
        raise ValueError("V12_PRIOR_ACCEPTED_SET_OR_GENERATION_INVALID")
    return old_rebind, old_bridge


def prepare_candidate(proof_path: Path, output_path: Path) -> dict:
    verify_promotion_inputs(require_promoted=True)
    if sha(CANONICAL) != OLD_CANONICAL_SHA256:
        raise ValueError("V13_CANONICAL_PRECONDITION_CHANGED")
    canonical = load_json(CANONICAL, "CANONICAL_QUALIFICATION_INVALID")
    if (len(canonical.get("evidence", [])) != 1577
            or canonical.get("outcome") != "PASS"
            or canonical.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or canonical.get("main_campaign_admitted") is not False):
        raise ValueError("V13_CANONICAL_SCOPE_OR_EVIDENCE_COUNT_INVALID")
    old_rebind, old_bridge = verify_prior_rebind(canonical)
    proof_path = proof_path if proof_path.is_absolute() else ROOT / proof_path
    if proof_path.is_symlink() or not proof_path.is_file() or not proof_path.resolve().is_relative_to(ROOT):
        raise ValueError("V13_BRIDGE_PROOF_PATH_INVALID")
    output_path = output_path if output_path.is_absolute() else ROOT / output_path
    if output_path.is_symlink() or output_path.exists() or not output_path.resolve().is_relative_to(ROOT):
        raise ValueError("V13_CANDIDATE_OUTPUT_EXISTS_OR_ESCAPES_ROOT")
    proof = load_json(proof_path, "V13_BRIDGE_PROOF_INVALID")
    if (proof.get("status") != "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF"
            or proof.get("fresh_runtime_qualification_claimed") is not False
            or proof.get("deployment_changed") is not False or proof.get("aws_calls") != 0
            or proof.get("worker_runtime_reused") is not True):
        raise ValueError("V13_BRIDGE_PROOF_SCOPE_INVALID")
    if (proof.get("original_qualification", {}).get("path") != str(CANONICAL.relative_to(ROOT))
            or proof.get("original_qualification", {}).get("sha256") != OLD_CANONICAL_SHA256
            or proof.get("original_qualification", {}).get("bytes") != CANONICAL.stat().st_size):
        raise ValueError("V13_BRIDGE_ORIGINAL_CANONICAL_BINDING_MISMATCH")
    accepted = proof.get("readiness_ledger", {}).get("accepted_attempt_ids")
    bridge_validation = proof.get("generation_bridge", {}).get("compatibility_validation", {})
    compat_path = proof.get("generation_bridge", {}).get("compatibility_receipt_path")
    if not isinstance(compat_path, str):
        raise ValueError("V13_COMPATIBILITY_PATH_MISSING")
    compat = load_json(checked_root_path(compat_path), "V13_COMPATIBILITY_RECEIPT_INVALID")
    if (not isinstance(accepted, list) or len(accepted) != NEW_ACCEPTED_COUNT
            or len(set(accepted)) != NEW_ACCEPTED_COUNT or accepted != sorted(accepted)
            or accepted != compat.get("accepted_readiness_attempt_ids")
            or accepted != bridge_validation.get("accepted_readiness_attempt_ids")
            or not set(old_rebind["accepted_readiness_attempt_ids"]).issubset(accepted)
            or compat.get("readiness_attempts_rerun") is not False):
        raise ValueError("V13_ACCEPTED_READINESS_SET_INVALID")
    old_delta = set(old_bridge.get("generation_bridge", {}).get("compatibility_validation", {}).get(
        "controller_only_changed_paths", []))
    new_delta = set(bridge_validation.get("controller_only_changed_paths", []))
    if new_delta != old_delta:
        raise ValueError("V13_CONTROLLER_COMPATIBILITY_DELTA_INVALID")
    for key in HARD_IDENTITIES:
        if compat.get(key) != old_compat_value(key):
            raise ValueError("V13_HARD_IDENTITY_CHANGED:" + key)
    if compat.get("feature_generation_changed") is not False:
        raise ValueError("V13_FEATURE_GENERATION_CHANGE_FORBIDDEN")
    ledger_ref = proof.get("readiness_ledger", {})
    if ledger_ref.get("path") != str(READINESS.relative_to(ROOT)) or sha(READINESS) != ledger_ref.get("sha256"):
        raise ValueError("V13_READINESS_LEDGER_BINDING_MISMATCH")
    _verify_accepted_ledger(accepted)

    bridge = proof.get("generation_bridge", {})
    current_build_ref = proof.get("current_build_manifest") or {}
    current_freeze_ref = proof.get("current_source_freeze") or {}
    sidecar_ref = proof.get("sidecar") or {}
    if (current_build_ref.get("sha256") != sha(BUILD)
            or current_freeze_ref.get("sha256") != sha(FREEZE)
            or sidecar_ref.get("sha256") != sha(SIDECAR)
            or load_json(BUILD, "BUILD_MANIFEST_INVALID").get("source_freeze_sha256") != sha(FREEZE)):
        raise ValueError("V13_CURRENT_FREEZE_BUILD_SIDECAR_NOT_LIVE_BOUND")
    sidecar = load_json(SIDECAR, "SIDECAR_INVALID")
    if (sidecar.get("status") != "REVIEWED_ENABLED"
            or sidecar.get("reserve_integrity_only_enabled") is not True
            or sidecar.get("compatibility", {}).get("receipt_path") != compat_path
            or sidecar.get("compatibility", {}).get("receipt_sha256") != sha(checked_root_path(compat_path))):
        raise ValueError("V13_SIDECAR_RECEIPT_BINDING_INVALID")
    deployed = bridge.get("deployed_worker_package_sha256"), bridge.get("deployed_telemetry_layer_sha256")
    old_runtime = old_rebind.get("previous_runtime_generation", {})
    if deployed != (old_runtime.get("worker_package_sha256"), old_runtime.get("telemetry_layer_sha256")):
        raise ValueError("V13_PREVIOUS_NATIVE_RUNTIME_CHANGED")

    snapshot_root = ROOT / proof.get("immutable_input_snapshots", "")
    if not snapshot_root.is_dir() or snapshot_root.is_symlink() or not snapshot_root.resolve().is_relative_to(ROOT):
        raise ValueError("V13_PROOF_SNAPSHOT_ROOT_INVALID")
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
            raise ValueError("V13_DUPLICATE_EVIDENCE_PATH")
        seen.add(ref["path"])
        additions.append({"path": ref["path"], "bytes": ref["bytes"], "sha256": ref["sha256"]})
    proof_ref = {"path": str(proof_path.relative_to(ROOT),),
                 "bytes": proof_path.stat().st_size, "sha256": sha(proof_path)}
    if proof_ref["path"] in seen:
        raise ValueError("V13_DUPLICATE_BRIDGE_EVIDENCE_PATH")
    additions.append(proof_ref)
    if len(additions) != 6:
        raise ValueError("V13_EVIDENCE_ADDITION_COUNT_INVALID")

    history_path = HISTORY_DIR / f"telemetry-allocation-x86.json.{OLD_CANONICAL_SHA256}.json"
    if history_path.exists():
        if history_path.is_symlink() or sha(history_path) != OLD_CANONICAL_SHA256 or history_path.read_bytes() != CANONICAL.read_bytes():
            raise ValueError("V13_PRIOR_CANONICAL_HISTORY_COLLISION")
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
    candidate_preparation["v13_renewal_preparer_sha256"] = sha(Path(__file__))
    issuer_path = HERE / "issue_local_qualification_v13.py"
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
    # Chain assertion: prior evidence bytes and all 1,577 row objects survive.
    if candidate["evidence"][:len(canonical["evidence"])] != canonical["evidence"]:
        raise ValueError("V13_PRIOR_EVIDENCE_ROWS_NOT_PRESERVED")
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
    return load_json(V12_RECEIPT, "V12_COMPATIBILITY_RECEIPT_INVALID")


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
                or any(outs[0].get("qualification", {}).get(key) is not True for key in ("query_correct", "trace_complete", "archive_complete", "collector_s3_capture_complete", "platform_join_complete", "identity_complete", "cleanup_success", "benchmark_eligible"))
                or outs[0].get("qualification", {}).get("qualification_errors") != []):
            raise ValueError("V13_ACCEPTED_READINESS_LEDGER_ROW_INVALID")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-stage", action="store_true",
                        help="verify baseline pins and V13 staged/promoted bytes")
    parser.add_argument("--verify-postfreeze", nargs=3, metavar=("RECEIPT", "OUTPUT", "QUALIFICATION"),
                        help="run the production bridge verifier after current freeze/build; no AWS")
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
