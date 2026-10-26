#!/usr/bin/env python3
"""Offline preflight and post-freeze proof for the staged auditor promotion.

This recipe never copies code into the active source tree and never calls AWS.
It snapshots the prior active inputs only when explicitly asked, validates the
acyclic receipt/sidecar binding, and can issue an external bridge proof after
verify/freeze/build gates have completed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
ROOT = HERE.parents[4]
EXPECTED_SERVER_CLOSURE = "dd4127d611fdcbea4e9e8f45a99d0f279fd80c49580958b09a1b29f083a01e06"
POLICY_PATH = "python/archive_auditor_binding.json"
ACTIVE_PATHS = {
    "python/controller.py": STAGE / "controller.py",
    "python/remote_archive.py": STAGE / "remote_archive.py",
    "python/helper_capture.py": STAGE / "helper_capture.py",
    "python/archive_auditor_session.py": STAGE / "archive_auditor_session.py",
    POLICY_PATH: STAGE / "archive_auditor_binding.json",
}
REQUIRED_DIFF_MARKERS = (
    "def resolve_controller_generation(", "def load_archive_auditor_policy(",
    "def shared_budget_summary(", "session_dispatches = _auditor_session_dispatch_count",
    "total_dispatches = query_dispatches + session_dispatches",
    "ARCHIVE_AUDITOR_POLICY_PATH", "generation_bridge",
    "ARCHIVE_AUDITOR_SESSION_LEDGER",
)
FORBIDDEN_RECEIPT_CURRENT_PINS = (
    "current_generation_sha256", "current_source_freeze_sha256",
    "current_build_manifest_sha256",
)
HARD_IDENTITIES = (
    "worker_zip_sha256", "bootstrap_sha256", "helper_sha256",
    "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
    "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256",
    "runtime_identity",
)


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(code) from None


def verify_stage() -> dict[str, Any]:
    pins_path = STAGE / "source-pins.json"
    pins = load_json(pins_path, "SOURCE_PINS_MISSING_OR_INVALID")
    require(pins.get("status") == "STAGE_ONLY", "SOURCE_PINS_NOT_STAGE_ONLY")
    for row in pins.get("files", []):
        source = ROOT / row["staged_path"]
        require(source.is_file() and not source.is_symlink()
                and sha_file(source) == row["staged_sha256"],
                "STAGED_SOURCE_PIN_MISMATCH:" + row.get("staged_path", "?"))
    for row in pins.get("stage_only_files", []):
        source = ROOT / row["path"]
        require(source.is_file() and not source.is_symlink()
                and source.stat().st_size == row["bytes"]
                and sha_file(source) == row["sha256"],
                "STAGE_ONLY_FILE_PIN_MISMATCH:" + row.get("path", "?"))
    server = pins.get("server_stage", {})
    require(server.get("source_closure_sha256") == EXPECTED_SERVER_CLOSURE,
            "SERVER_CLOSURE_PIN_MISMATCH")
    for row in server.get("closure_files", []):
        source = ROOT / row["path"]
        require(source.is_file() and source.stat().st_size == row["bytes"]
                and sha_file(source) == row["sha256"],
                "SERVER_SOURCE_PIN_MISMATCH:" + row.get("path", "?"))
    for row in pins.get("review_artifacts", []):
        source = ROOT / row["path"]
        require(source.is_file() and not source.is_symlink()
                and source.stat().st_size == row["bytes"]
                and sha_file(source) == row["sha256"],
                "REVIEW_ARTIFACT_PIN_MISMATCH:" + row.get("path", "?"))
    diff = (STAGE / "integration.diff").read_text()
    missing = [marker for marker in REQUIRED_DIFF_MARKERS if marker not in diff]
    require(not missing, "INTEGRATION_DIFF_MISSING_LATEST_GATE_WIRING:" + ",".join(missing))
    return {"status": "STAGE_PINS_VERIFIED", "source_pins_sha256": sha_file(pins_path),
            "server_source_closure_sha256": server["source_closure_sha256"],
            "integration_diff_sha256": sha_file(STAGE / "integration.diff")}


def validate_acyclic_binding(receipt: dict[str, Any], sidecar: dict[str, Any], receipt_sha256: str) -> None:
    """Require receipt -> sidecar -> freeze/build -> external proof DAG.

    The immutable compatibility receipt may bind the *previous* generation and
    stable worker/query identities. Current source/build hashes are always
    recomputed from the current freeze/build after the sidecar is frozen.
    """
    require(receipt.get("kind") == "ARCHIVE_AUDITOR_CONTROLLER_ONLY_COMPATIBILITY",
            "COMPATIBILITY_RECEIPT_KIND_INVALID")
    require(all(key not in receipt or receipt[key] is None
                for key in FORBIDDEN_RECEIPT_CURRENT_PINS),
            "COMPATIBILITY_RECEIPT_HAS_CYCLIC_CURRENT_PIN")
    require(all(isinstance(receipt.get(key), str) and len(receipt[key]) == 64
                for key in ("previous_generation_sha256", "previous_source_freeze_sha256",
                            "previous_build_manifest_sha256")),
            "COMPATIBILITY_RECEIPT_PREVIOUS_PINS_MISSING")
    compat = sidecar.get("compatibility")
    require(isinstance(compat, dict), "SIDECAR_COMPATIBILITY_MISSING")
    receipt_path = compat.get("receipt_path")
    receipt_sha = compat.get("receipt_sha256")
    require(isinstance(receipt_path, str) and receipt_path
            and receipt_path != POLICY_PATH and receipt_sha == receipt_sha256,
            "SIDECAR_RECEIPT_REFERENCE_MISMATCH")
    for identity_name in ("previous_worker_identity", "current_worker_identity"):
        identity = compat.get(identity_name)
        require(isinstance(identity, dict), "SIDECAR_WORKER_IDENTITY_MISSING:" + identity_name)
        require(all(key not in identity or identity[key] is None
                    for key in FORBIDDEN_RECEIPT_CURRENT_PINS),
                "SIDECAR_CURRENT_IDENTITY_HAS_FREEZE_BUILD_SELF_PIN")
        require(all(key in identity and identity[key] == receipt.get(key)
                    for key in HARD_IDENTITIES),
                "SIDECAR_HARD_IDENTITY_DIFFERS_FROM_RECEIPT:" + identity_name)
    require(receipt.get("accepted_readiness_attempt_ids")
            and isinstance(receipt["accepted_readiness_attempt_ids"], list),
            "RECEIPT_READINESS_SET_MISSING")


def check_current_gates() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import gate_is_current, require_gate
    result = {}
    for name in ("verify-local", "freeze-source", "build"):
        require(gate_is_current(ROOT, name), "PROMOTION_GATE_NOT_CURRENT:" + name)
        gate = require_gate(ROOT, name)
        terminal_path = ROOT / gate["receipt_path"]
        terminal = load_json(terminal_path, "PROMOTION_GATE_TERMINAL_INVALID:" + name)
        require(terminal.get("status") == "SUCCEEDED",
                "PROMOTION_GATE_NOT_SUCCEEDED:" + name)
        result[name] = {"gate_sha256": sha_file(ROOT / "evidence/gates" / (name + ".json")),
                        "terminal_path": str(terminal_path.relative_to(ROOT)),
                        "terminal_sha256": sha_file(terminal_path),
                        "action_id": terminal.get("action_id")}
    return result


def _snapshot_inputs(proof_path: Path, inputs: dict[str, Path]) -> dict[str, dict[str, Any]]:
    """Create exact evidence copies before writing the external proof."""
    directory = proof_path.parent / (proof_path.stem + "-immutable-inputs")
    require(not directory.exists() and not directory.is_symlink(), "PROOF_SNAPSHOT_DIRECTORY_EXISTS")
    directory.mkdir(parents=True, exist_ok=False)
    result = {}
    for label, source in inputs.items():
        require(source.is_file() and not source.is_symlink(), "PROOF_SNAPSHOT_SOURCE_INVALID:" + label)
        data = source.read_bytes()
        target = directory / (label + ".bin")
        with target.open("xb") as stream:
            stream.write(data); stream.flush()
        result[label] = {"path": str(target.relative_to(ROOT)), "bytes": len(data),
                         "sha256": sha_bytes(data)}
    return result


def verify_postfreeze(receipt_path: Path, proof_path: Path, qualification_path: Path) -> dict[str, Any]:
    """Verify current frozen identity and local generation bridge; no AWS calls."""
    proof_path = proof_path.resolve()
    require(proof_path.is_relative_to(ROOT) and not proof_path.exists()
            and not proof_path.is_symlink(), "PROOF_OUTPUT_UNSAFE_OR_EXISTS")
    proof_path.parent.mkdir(parents=True, exist_ok=True)
    sys.path[:0] = [str(STAGE), str(ROOT / "python")]
    from campaign import configuration
    from archive import verify_sources
    import controller
    from controller import build_artifact_path
    from deployment_generation import generation_index_path

    gates = check_current_gates()
    receipt_path = receipt_path if receipt_path.is_absolute() else ROOT / receipt_path
    require(receipt_path.is_file() and receipt_path.is_relative_to(ROOT)
            and not receipt_path.is_symlink(), "COMPATIBILITY_RECEIPT_PATH_INVALID")
    cursor = ROOT
    relative_receipt = receipt_path.relative_to(ROOT)
    for component in relative_receipt.parts:
        cursor = cursor / component
        if cursor != receipt_path:
            require(not cursor.is_symlink(), "COMPATIBILITY_RECEIPT_PATH_SYMLINK")
    receipt = load_json(receipt_path, "COMPATIBILITY_RECEIPT_INVALID")
    policy_path = ROOT / POLICY_PATH
    sidecar = load_json(policy_path, "ACTIVE_SIDECAR_INVALID")
    require(sidecar.get("compatibility", {}).get("receipt_path")
            == str(receipt_path.relative_to(ROOT)), "SIDECAR_RECEIPT_PATH_MISMATCH")
    validate_acyclic_binding(receipt, sidecar, sha_file(receipt_path))
    require(sidecar.get("status") == "REVIEWED_ENABLED",
            "SIDECAR_NOT_REVIEWED_ENABLED")
    stage = verify_stage()
    for target, staged in ACTIVE_PATHS.items():
        active = ROOT / target
        require(active.is_file() and not active.is_symlink()
                and sha_file(active) == sha_file(staged),
                "PROMOTED_BYTES_DIFFER_FROM_REVIEWED_STAGE:" + target)

    freeze_path = ROOT / "evidence/source/freeze.json"
    build_path = ROOT / "evidence/build/manifest.json"
    freeze_sha, build_sha = sha_file(freeze_path), sha_file(build_path)
    require(verify_sources(ROOT) == freeze_sha, "SOURCE_FREEZE_NOT_VERIFIED")
    build = load_json(build_path, "BUILD_MANIFEST_INVALID")
    require(build.get("source_freeze_sha256") == freeze_sha,
            "BUILD_NOT_BOUND_TO_CURRENT_FREEZE")
    freeze = load_json(freeze_path, "SOURCE_FREEZE_INVALID")
    frozen_policy = [row for row in freeze.get("artifacts", [])
                     if row.get("path") == POLICY_PATH]
    require(len(frozen_policy) == 1 and frozen_policy[0].get("sha256") == sha_file(policy_path),
            "SIDECAR_NOT_EXACTLY_FROZEN")

    config = configuration(ROOT)
    worker = build_artifact_path(ROOT, "worker_package_path", "worker.zip")
    layer = build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip")
    old_generation, bridge = controller.resolve_controller_generation(ROOT, config, worker, layer)
    prior = receipt["previous_deployment_generation"]
    require(old_generation.source_freeze_sha256 == prior["source_freeze_sha256"]
            and old_generation.build_manifest_sha256 == prior["build_manifest_sha256"]
            and bridge["status"] == "IDENTICAL_NATIVE_RUNTIME_CONTROLLER_ONLY_BRIDGE",
            "GENERATION_BRIDGE_NOT_RETAINING_PREVIOUS_IDENTITY")
    index = generation_index_path(old_generation)
    require(sha_file(index) == prior["index_sha256"], "PREVIOUS_GENERATION_INDEX_CHANGED")

    # Refresh readiness identity after pilot/batch settlement. This reads only
    # the readiness ledger and cohort, never the sealed reserve ledger.
    from controller import deployment_generation_cohort, ledger_path, read_records
    order_path = ROOT / "evidence/orders/readiness.json"
    order = load_json(order_path, "READINESS_ORDER_INVALID")
    readiness_path = ledger_path(ROOT, "readiness")
    readiness_rows = read_records(readiness_path)
    cohort = deployment_generation_cohort(ROOT, config, "readiness", order, readiness_rows,
        require_restart_review=True, generation_override=old_generation,
        generation_bridge=bridge)
    require(cohort is not None, "READINESS_COHORT_NOT_REPRODUCIBLE")
    current_ids = set(cohort.get("current_attempt_ids") or [])
    accepted = sorted(row["attempt_id"] for row in readiness_rows
        if row.get("record_type") == "OUTCOME" and row.get("attempt_id") in current_ids
        and row.get("qualification", {}).get("benchmark_eligible") is True)
    require(accepted == sorted(receipt["accepted_readiness_attempt_ids"]),
            "FRESH_READINESS_ID_SET_DIFFERS_FROM_COMPATIBILITY_RECEIPT")

    qualification_path = qualification_path.resolve()
    require(qualification_path.is_file() and qualification_path.is_relative_to(ROOT),
            "ORIGINAL_QUALIFICATION_PATH_INVALID")
    snapshots = _snapshot_inputs(proof_path, {
        "compatibility-receipt": receipt_path, "current-sidecar": policy_path,
        "current-source-freeze": freeze_path, "current-build-manifest": build_path,
        "previous-generation-index": index})
    proof = {"schema_version": 1,
        "status": "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF",
        "claim_scope": "No fresh runtime qualification; prior native/runtime observations retain original generation identity.",
        "original_qualification": {"path": str(qualification_path.relative_to(ROOT)),
                                   "sha256": sha_file(qualification_path),
                                   "bytes": qualification_path.stat().st_size},
        "compatibility_receipt": snapshots["compatibility-receipt"],
        "sidecar": snapshots["current-sidecar"],
        "current_source_freeze": snapshots["current-source-freeze"],
        "current_build_manifest": snapshots["current-build-manifest"],
        "prior_generation_index": snapshots["previous-generation-index"],
        "immutable_input_snapshots": str((proof_path.parent / (proof_path.stem + "-immutable-inputs")).relative_to(ROOT)),
        "generation_bridge": bridge,
        "readiness_ledger": {"path": str(readiness_path.relative_to(ROOT)),
            "sha256": sha_file(readiness_path), "accepted_attempt_ids": accepted,
            "cohort_identity": cohort.get("identity")},
        "gates": gates, "stage_pins": stage,
        "worker_runtime_reused": True, "fresh_runtime_qualification_claimed": False,
        "deployment_changed": False, "aws_calls": 0}
    proof_path.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n")
    return {"status": proof["status"], "proof_path": str(proof_path.relative_to(ROOT)),
            "proof_sha256": sha_file(proof_path), "source_freeze_sha256": freeze_sha,
            "build_manifest_sha256": build_sha, "deployed_source_freeze_sha256": old_generation.source_freeze_sha256,
            "deployed_build_manifest_sha256": old_generation.build_manifest_sha256,
            "accepted_readiness_count": len(accepted), "aws_calls": 0}



def prepare_qualification_rebind(qualification_path: Path, proof_path: Path, output_path: Path) -> dict[str, Any]:
    """Write a noncanonical rebind candidate without replacing the qualification."""
    qualification_path = qualification_path.resolve(); proof_path = proof_path.resolve()
    require(qualification_path.is_file() and qualification_path.is_relative_to(ROOT),
            "QUALIFICATION_INPUT_PATH_INVALID")
    require(proof_path.is_file() and proof_path.is_relative_to(ROOT), "BRIDGE_PROOF_PATH_INVALID")
    qualification = load_json(qualification_path, "ORIGINAL_QUALIFICATION_INVALID")
    proof = load_json(proof_path, "BRIDGE_PROOF_INVALID")
    require(proof.get("status") == "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF"
            and proof.get("fresh_runtime_qualification_claimed") is False
            and proof.get("deployment_changed") is False and proof.get("aws_calls") == 0,
            "BRIDGE_PROOF_SCOPE_INVALID")
    require(proof.get("original_qualification", {}).get("path")
            == str(qualification_path.relative_to(ROOT))
            and proof["original_qualification"].get("sha256") == sha_file(qualification_path),
            "ORIGINAL_QUALIFICATION_BYTES_CHANGED_SINCE_PROOF")
    require(qualification.get("outcome") == "PASS"
            and qualification.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and qualification.get("main_campaign_admitted") is False,
            "ORIGINAL_QUALIFICATION_SCOPE_INVALID")
    require(qualification.get("controller_context_rebind") in (None, {}),
            "QUALIFICATION_ALREADY_HAS_CONTROLLER_REBIND")
    evidence = qualification.get("evidence")
    require(isinstance(evidence, list) and evidence, "ORIGINAL_QUALIFICATION_EVIDENCE_MISSING")
    evidence_refs = { (row.get("path"), row.get("bytes"), row.get("sha256"))
                      for row in evidence if isinstance(row, dict) }
    require(len(evidence_refs) == len(evidence), "ORIGINAL_QUALIFICATION_EVIDENCE_ROWS_INVALID")
    # These historical paths are required to be snapshots, not mutable canonical files.
    require(not any(path in {"evidence/source/freeze.json", "evidence/build/manifest.json"}
                    for path, _, _ in evidence_refs),
            "ORIGINAL_QUALIFICATION_HAS_MUTABLE_FREEZE_OR_BUILD_REFERENCE")
    snapshot_root = ROOT / proof["immutable_input_snapshots"]
    additions = []
    for label in ("compatibility-receipt", "current-sidecar", "current-source-freeze",
                  "current-build-manifest", "previous-generation-index"):
        ref = proof.get({"compatibility-receipt": "compatibility_receipt",
                         "current-sidecar": "sidecar", "current-source-freeze": "current_source_freeze",
                         "current-build-manifest": "current_build_manifest",
                         "previous-generation-index": "prior_generation_index"}[label])
        require(isinstance(ref, dict), "BRIDGE_PROOF_SNAPSHOT_REFERENCE_MISSING:" + label)
        path = ROOT / ref["path"]
        require(path.is_file() and path.stat().st_size == ref["bytes"]
                and sha_file(path) == ref["sha256"] and path.parent == snapshot_root,
                "BRIDGE_PROOF_SNAPSHOT_BYTES_MISMATCH:" + label)
        additions.append({"path": ref["path"], "bytes": ref["bytes"], "sha256": ref["sha256"]})
    additions.append({"path": str(proof_path.relative_to(ROOT)),
                       "bytes": proof_path.stat().st_size, "sha256": sha_file(proof_path)})
    candidate = dict(qualification)
    candidate["source_freeze_sha256"] = proof["current_source_freeze"]["sha256"]
    candidate["build_manifest_sha256"] = proof["current_build_manifest"]["sha256"]
    candidate["evidence"] = [*evidence, *additions]
    candidate["candidate_only"] = True
    candidate["main_campaign_admitted"] = False
    candidate["controller_context_rebind"] = {
        "status": "PREPARED_NOT_APPLIED",
        "proof_path": str(proof_path.relative_to(ROOT)),
        "proof_sha256": sha_file(proof_path),
        "original_qualification_path": str(qualification_path.relative_to(ROOT)),
        "original_qualification_sha256": sha_file(qualification_path),
        "previous_runtime_generation": {
            "source_freeze_sha256": proof["generation_bridge"]["deployed_source_freeze_sha256"],
            "build_manifest_sha256": proof["generation_bridge"]["deployed_build_manifest_sha256"],
            "worker_package_sha256": proof["generation_bridge"]["deployed_worker_package_sha256"],
            "telemetry_layer_sha256": proof["generation_bridge"]["deployed_telemetry_layer_sha256"]},
        "current_controller_source_freeze_sha256": proof["current_source_freeze"]["sha256"],
        "current_controller_build_manifest_sha256": proof["current_build_manifest"]["sha256"],
        "accepted_readiness_attempt_ids": proof["readiness_ledger"]["accepted_attempt_ids"],
        "readiness_ledger_sha256": proof["readiness_ledger"]["sha256"],
        "original_evidence_rows_preserved": len(evidence),
        "runtime_evidence_unchanged": True, "worker_build_inputs_unchanged": True,
        "binary_bytes_identical": True, "fresh_runtime_qualification_claimed": False,
        "deployment_changed": False, "main_campaign_admitted": False}
    output_path = output_path.resolve()
    require(output_path.is_relative_to(ROOT) and not output_path.exists() and not output_path.is_symlink(),
            "REBIND_CANDIDATE_OUTPUT_EXISTS_OR_ESCAPES_ROOT")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
    return {"status": "QUALIFICATION_REBIND_CANDIDATE_PREPARED_NOT_APPLIED",
            "candidate_path": str(output_path.relative_to(ROOT)),
            "candidate_sha256": sha_file(output_path), "original_evidence_rows_preserved": len(evidence),
            "new_evidence_rows": len(additions), "canonical_qualification_changed": False,
            "fresh_runtime_qualification_claimed": False, "main_campaign_admitted": False}

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-stage", action="store_true", help="offline stage/diff/server pin check")
    parser.add_argument("--validate-binding", nargs=2, metavar=("RECEIPT", "SIDECAR"),
                        help="check acyclic immutable receipt and sidecar JSON")
    parser.add_argument("--verify-postfreeze", nargs=3, metavar=("RECEIPT", "OUTPUT", "QUALIFICATION"),
                        help="verify local gates and generation bridge after freeze/build; no AWS")
    parser.add_argument("--prepare-qualification-rebind", nargs=3,
                        metavar=("QUALIFICATION", "PROOF", "OUTPUT"),
                        help="write a noncanonical same-bytes rebind candidate; no apply/deploy")
    args = parser.parse_args()
    if args.verify_stage:
        print(json.dumps(verify_stage(), sort_keys=True)); return 0
    if args.validate_binding:
        receipt = load_json(Path(args.validate_binding[0]), "COMPATIBILITY_RECEIPT_INVALID")
        sidecar = load_json(Path(args.validate_binding[1]), "SIDECAR_INVALID")
        validate_acyclic_binding(receipt, sidecar, sha_file(Path(args.validate_binding[0])))
        print(json.dumps({"status": "ACYCLIC_BINDING_VALID"}, sort_keys=True)); return 0
    if args.verify_postfreeze:
        result = verify_postfreeze(Path(args.verify_postfreeze[0]), Path(args.verify_postfreeze[1]),
                                   Path(args.verify_postfreeze[2]))
        print(json.dumps(result, sort_keys=True)); return 0
    if args.prepare_qualification_rebind:
        result = prepare_qualification_rebind(*(Path(item) for item in args.prepare_qualification_rebind))
        print(json.dumps(result, sort_keys=True)); return 0
    parser.error("select --verify-stage, --validate-binding, --verify-postfreeze, or --prepare-qualification-rebind")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
