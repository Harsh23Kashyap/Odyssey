#!/usr/bin/env python3
"""Prepare a fresh local-readiness candidate after the controller-only build.

This evidence-only issuer requires explicit post-build hashes and current local
gates. It preserves the accepted f3 canonical receipt, verifies the strict
worker-input and binary parity against f3/eaa, carries forward the original
runtime proofs with their actual execution generation labeled, and writes a
noncanonical candidate. It never runs VMs, calls AWS, dispatches, deploys, or
promotes the canonical qualification receipt.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
H = ROOT / "evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1"
V2_DIR = H / "local-readiness-f3-v2"
V2_CANDIDATE = V2_DIR / "local-readiness-candidate-f3-v2-clean.json"
V2_CANDIDATE_SHA = "0c9c96a4b5cfd3f17bc110151236aa9a85f49b37a3a03b1b500e0703ebb0c15d"
V2_PROMOTION = V2_DIR / "promotion-result-v1.json"
V2_PROMOTION_SHA = "a72e9a7bab3eba1e8805f72fdd369f1b4d7f00e0ac0fbb36cad6e645e99468a2"
OLD_FREEZE = "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705"
OLD_MANIFEST = "eaa172c70e78112f4bf7a881b34a17450e871924eafc2a3a38d6af17dae7f3a9"
OLD_CANONICAL = "c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91"
OLD_BUILD = V2_DIR / "immutable-inputs" / OLD_MANIFEST / "evidence/build/manifest.json"
OLD_FREEZE_FILE = V2_DIR / "immutable-inputs" / OLD_FREEZE / "evidence/source/freeze.json"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"
CANONICAL_APPROVAL = ROOT / "evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json"
CANONICAL_APPROVAL_SHA = "6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf"
EXPECTED_WORKER = "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea"
EXPECTED_BOOTSTRAP = "b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159"
EXPECTED_HELPER = "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
EXPECTED_LAYER = "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7"
EXPECTED_LAUNCHER = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
EXPECTED_CONTROLLER_ONLY_DELTA = {
    "python/controller.py", "python/operations.py", "python/budget_policy.py",
    "python/archive.py", "python/campaign.py", "python/models.py",
    "python/readiness_cell_cap_amendment.json", "tests/test_archive_throughput_revision.py",
    "tests/test_cell_cap_amendment.py", "tests/test_models.py", "tests/test_model_source_pin.py",
    "tests/test_phase_continuation.py",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ref(path: Path, expected: str | None = None) -> dict:
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"MISSING_OR_NONREGULAR_EVIDENCE:{path}")
    actual = sha(path)
    if expected is not None and actual != expected:
        raise RuntimeError(f"EVIDENCE_HASH_MISMATCH:{path}:{actual}")
    return {"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size, "sha256": actual}


def load_json(path: Path, expected: str | None = None) -> tuple[dict, dict]:
    evidence = ref(path, expected)
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise RuntimeError(f"JSON_OBJECT_REQUIRED:{path}")
    return value, evidence


def write_exclusive(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def write_or_verify_immutable(path: Path, data: bytes) -> None:
    """Publish an immutable proof, accepting only identical prior bytes."""
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise RuntimeError(f"IMMUTABLE_OUTPUT_PATH_CONFLICT:{path}")
        return
    write_exclusive(path, data)


def source_rows(freeze: dict) -> dict[str, dict]:
    rows = freeze.get("artifacts")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("SOURCE_FREEZE_ARTIFACTS_MISSING")
    result = {}
    for row in rows:
        path = row.get("path")
        if (not isinstance(path, str) or Path(path).is_absolute() or ".." in Path(path).parts
                or path in result or not isinstance(row.get("sha256"), str)
                or type(row.get("bytes")) is not int):
            raise RuntimeError("SOURCE_FREEZE_ROW_INVALID_OR_DUPLICATED")
        result[path] = row
    return result


def immutable_snapshot(directory: Path, path: Path) -> dict:
    row = ref(path)
    target = directory / "immutable-inputs" / row["sha256"] / Path(row["path"])
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        ref(target, row["sha256"])
    else:
        write_exclusive(target, path.read_bytes())
        os.chmod(target, 0o444)
    return {"path": str(target.relative_to(ROOT)), "bytes": row["bytes"], "sha256": row["sha256"]}


def gate(root: Path, name: str, action_id: str, expected_operation: str,
         snapshot_root: Path) -> tuple[dict, dict, dict]:
    from campaign import gate_is_current
    if not gate_is_current(root, name):
        raise RuntimeError(f"REQUIRED_GATE_NOT_CURRENT:{name}")
    gate_path = root / "evidence/gates" / f"{name}.json"
    gate_row, _ = load_json(gate_path)
    terminal_path = root / gate_row["receipt_path"]
    terminal, terminal_row = load_json(terminal_path, gate_row.get("receipt_sha256"))
    if (terminal.get("status") != "SUCCEEDED" or terminal.get("exit_code") != 0
            or terminal.get("action_id") != action_id or terminal.get("operation") != expected_operation):
        raise RuntimeError(f"GATE_ACTION_BINDING_MISMATCH:{name}")
    gate_snapshot = immutable_snapshot(snapshot_root, gate_path)
    terminal_snapshot = immutable_snapshot(snapshot_root, terminal_path)
    return {"gate": gate_snapshot, "terminal": terminal_snapshot}, terminal_row, terminal


def copy_for_guard(temp_root: Path, source: Path, relative: str, *, hardlink: bool = False) -> None:
    target = temp_root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if hardlink:
        try:
            os.link(source, target)
            return
        except OSError:
            pass
    shutil.copyfile(source, target)


def check_normal_qualification_guard(candidate: dict, manifest: dict, manifest_path: Path,
                                    freeze_path: Path, contract: dict, artifacts: dict[str, Path]) -> None:
    """Run the normal guard in a disposable view; never replace the canonical file."""
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import require_telemetry_allocation_qualification
    with tempfile.TemporaryDirectory(prefix="local-readiness-guard-") as name:
        view = Path(name)
        copy_for_guard(view, freeze_path, "evidence/source/freeze.json")
        copy_for_guard(view, manifest_path, "evidence/build/manifest.json")
        copy_for_guard(view, CONTRACT, "config/telemetry-allocation-contract-v2.json")
        receipt = view / "evidence/qualification/telemetry-allocation-x86.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(json.dumps(candidate, sort_keys=True))
        for key in ("worker_package_path", "telemetry_layer_path"):
            relative = manifest[key]
            copy_for_guard(view, artifacts[key], relative, hardlink=True)
        require_telemetry_allocation_qualification(view, contract)


def prepare(args: argparse.Namespace, output: Path, parity_path: Path) -> dict:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import (build_artifact_path, configuration, gate_is_current,
                          require_telemetry_allocation_qualification, requires_worker_rebuild,
                          source_identity)

    if (args.canonical_precondition_sha256 != OLD_CANONICAL or CANONICAL.is_symlink()
            or sha(CANONICAL) != OLD_CANONICAL):
        raise RuntimeError("CURRENT_ACCEPTED_CANONICAL_PRECONDITION_CHANGED")
    canonical, canonical_ref = load_json(CANONICAL, OLD_CANONICAL)
    if (canonical.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or canonical.get("outcome") != "PASS"
            or canonical.get("source_freeze_sha256") != OLD_FREEZE
            or canonical.get("build_manifest_sha256") != OLD_MANIFEST
            or canonical.get("main_campaign_admitted") is not False):
        raise RuntimeError("ACCEPTED_F3_CANONICAL_SCOPE_INVALID")
    if CANONICAL_APPROVAL.is_symlink() or sha(CANONICAL_APPROVAL) != CANONICAL_APPROVAL_SHA:
        raise RuntimeError("OWNER_CAP_RECEIPT_AUTHORITY_CHANGED")
    prior, prior_ref = load_json(V2_CANDIDATE, V2_CANDIDATE_SHA)
    promotion, promotion_ref = load_json(V2_PROMOTION, V2_PROMOTION_SHA)
    if (promotion.get("status") != "CURRENT_F3_LOCAL_READINESS_ACCEPTED_NOT_MAIN_ADMISSION"
            or promotion.get("candidate_sha256") != V2_CANDIDATE_SHA
            or promotion.get("canonical_sha256") != OLD_CANONICAL
            or promotion.get("main_campaign_admitted") is not False
            or prior.get("outcome") != "PASS" or prior.get("main_campaign_admitted") is not False):
        raise RuntimeError("PREDECESSOR_F3_CANONICAL_OR_SCOPE_BINDING_INVALID")

    current_freeze_path = ROOT / "evidence/source/freeze.json"
    current_manifest_path = ROOT / "evidence/build/manifest.json"
    freeze, freeze_ref = load_json(current_freeze_path, args.source_freeze_sha256)
    manifest, manifest_ref = load_json(current_manifest_path, args.build_manifest_sha256)
    if (args.source_freeze_sha256 != sha(current_freeze_path)
            or manifest.get("source_freeze_sha256") != args.source_freeze_sha256
            or manifest.get("architecture") != "x86_64"
            or manifest.get("reuse_identical_worker_requested") is not True
            or manifest.get("reuse_reason") != "EXPLICIT_IDENTICAL_WORKER_OPT_IN"
            or manifest.get("build_mode") != "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
            or manifest.get("previous_build_manifest_sha256") != OLD_MANIFEST
            or not manifest.get("reuse_check")):
        raise RuntimeError("CURRENT_BUILD_NOT_STRICT_IDENTICAL_WORKER_REUSE")
    if (not gate_is_current(ROOT, "freeze-source") or not gate_is_current(ROOT, "verify-local")
            or not gate_is_current(ROOT, "build")):
        raise RuntimeError("FREEZE_VERIFY_BUILD_GATES_NOT_CURRENT")
    snapshot_root = HERE / ("inputs-" + args.source_freeze_sha256[:12])
    freeze_gate, freeze_terminal_row, freeze_action = gate(ROOT, "freeze-source", args.freeze_action_id, "freeze-source", snapshot_root)
    verify_gate, verify_terminal_row, verify_action = gate(ROOT, "verify-local", args.verify_local_action_id, "verify-local", snapshot_root)
    build_gate, build_terminal_row, build_action = gate(ROOT, "build", args.build_action_id, "build", snapshot_root)
    if build_action.get("result", {}).get("status") != "BUILT_NOT_DEPLOYED":
        raise RuntimeError("BUILD_ACTION_NOT_LOCAL_BUILT_NOT_DEPLOYED")

    old_freeze, old_freeze_ref = load_json(OLD_FREEZE_FILE, OLD_FREEZE)
    old_manifest, old_manifest_ref = load_json(OLD_BUILD, OLD_MANIFEST)
    old_rows, new_rows = source_rows(old_freeze), source_rows(freeze)

    def worker(path: str) -> bool:
        return requires_worker_rebuild(ROOT, ROOT / path)

    if (worker("python/readiness_cell_cap_amendment.json")
            or worker("python/controller.py") or worker("tests/test_models.py")
            or not worker("src/bin/bootstrap.rs")
            or not worker("crates/telemetry-fixed-heap/src/lib.rs")
            or not worker("Cargo.toml") or not worker("Cargo.lock")
            or not worker("config/campaign.json")
            or not worker("evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json")):
        raise RuntimeError("WORKER_INPUT_CLASSIFIER_SCOPE_CHANGED")
    old_worker = {p: row for p, row in old_rows.items() if worker(p)}
    new_worker = {p: row for p, row in new_rows.items() if worker(p)}
    if set(old_worker) != set(new_worker):
        raise RuntimeError("STRICT_WORKER_INPUT_SET_MISMATCH")
    worker_rows = []
    for path in sorted(old_worker):
        old, new = old_worker[path], new_worker[path]
        if (old.get("sha256"), old.get("bytes")) != (new.get("sha256"), new.get("bytes")):
            raise RuntimeError(f"STRICT_WORKER_INPUT_BYTES_MISMATCH:{path}")
        worker_rows.append({"path": path, "bytes": new["bytes"], "sha256": new["sha256"]})
    old_paths, new_paths = set(old_rows), set(new_rows)
    added, removed = new_paths - old_paths, old_paths - new_paths
    changed = {p for p in old_paths & new_paths
               if (old_rows[p].get("sha256"), old_rows[p].get("bytes")) !=
                  (new_rows[p].get("sha256"), new_rows[p].get("bytes"))}
    if added | removed | changed != EXPECTED_CONTROLLER_ONLY_DELTA or removed:
        raise RuntimeError(f"CONTROLLER_ONLY_SOURCE_DELTA_MISMATCH:{sorted(added | removed | changed)}")
    live_identity = source_identity(ROOT, allow_pending_approvals=True)
    if ([(r["path"], r["bytes"], r["sha256"]) for r in live_identity.get("artifacts", [])]
            != [(r["path"], r["bytes"], r["sha256"]) for r in freeze["artifacts"]]):
        raise RuntimeError("CURRENT_SOURCE_IDENTITY_DIFFERS_FROM_FROZEN_CLOSURE")
    source_identity_outputs = [item for item in verify_action.get("outputs", [])
                               if Path(item.get("path", "")).name == "verified-source-identity.json"]
    if len(source_identity_outputs) != 1:
        raise RuntimeError("VERIFY_LOCAL_SOURCE_IDENTITY_OUTPUT_MISSING")
    verified_identity_ref = ref(ROOT / source_identity_outputs[0]["path"], source_identity_outputs[0]["sha256"])
    verified_identity = json.loads((ROOT / source_identity_outputs[0]["path"]).read_text())
    if verified_identity != live_identity:
        raise RuntimeError("VERIFY_LOCAL_SOURCE_IDENTITY_DIFFERS_FROM_CURRENT")

    # Validate exact whole-package and component-byte reuse against the f3/eaa
    # predecessor, rather than relying only on the build manifest's statement.
    prior_lambda = ROOT / old_manifest["lambda_dir"]
    current_lambda = ROOT / manifest["lambda_dir"]
    def extension_path(lam: Path) -> Path:
        p = lam / "telemetry-extension/bootstrap"
        return p if p.is_file() else lam / "telemetry-extension/telemetry-extension"
    old_artifacts = {
        "worker_package_path": ROOT / old_manifest["worker_package_path"],
        "bootstrap_path": prior_lambda / "bootstrap/bootstrap",
        "helper_extension_path": extension_path(prior_lambda),
        "telemetry_layer_path": ROOT / old_manifest["telemetry_layer_path"],
        "launcher_path": prior_lambda.parent / "telemetry-limit-launcher",
    }
    current_artifacts = {
        "worker_package_path": build_artifact_path(ROOT, "worker_package_path", "worker.zip"),
        "bootstrap_path": current_lambda / "bootstrap/bootstrap",
        "helper_extension_path": extension_path(current_lambda),
        "telemetry_layer_path": build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip"),
        "launcher_path": current_lambda.parent / "telemetry-limit-launcher",
    }
    expected_binary_fields = {
        "worker_package_path": ("package_sha256", EXPECTED_WORKER),
        "bootstrap_path": ("bootstrap_sha256", EXPECTED_BOOTSTRAP),
        "helper_extension_path": ("extension_sha256", EXPECTED_HELPER),
        "telemetry_layer_path": ("telemetry_layer_sha256", EXPECTED_LAYER),
        "launcher_path": ("launcher_sha256", EXPECTED_LAUNCHER),
    }
    binary_proof = {}
    artifact_refs = []
    for name, (field, expected) in expected_binary_fields.items():
        before, after = old_artifacts[name], current_artifacts[name]
        if (before.is_symlink() or after.is_symlink() or not before.is_file() or not after.is_file()
                or sha(before) != expected or sha(after) != expected
                or old_manifest.get(field) != expected or manifest.get(field) != expected):
            raise RuntimeError(f"WORKER_BINARY_REUSE_MISMATCH:{name}")
        binary_proof[name] = {"prior": ref(before, expected), "current": ref(after, expected), "byte_identical": True}
        artifact_refs.extend([ref(before, expected), ref(after, expected)])
    if manifest.get("remote_trace_memory_identity") != old_manifest.get("remote_trace_memory_identity"):
        raise RuntimeError("WORKER_MEMORY_IDENTITY_CHANGED")

    contract, contract_ref = load_json(CONTRACT)
    if (contract.get("contract_id") != prior.get("contract_id")
            or contract.get("requested_scope") != prior.get("covered_scope")):
        raise RuntimeError("CURRENT_ALLOCATION_CONTRACT_SCOPE_CHANGED")
    config = configuration(ROOT)
    if config.get("attempt_ceiling") != 15584 or config.get("blocks", {}).get("readiness", {}).get("approved_cell_caps") != {
        "Q3-sf2-m10240-n1": 6, "Q6-sf2-m10240-n1": 4, "Q1-sf5-m10240-n1": 4,
    }:
        raise RuntimeError("CURRENT_CAMPAIGN_CAP_POLICY_NOT_AS_APPROVED")

    canonical_snapshot = immutable_snapshot(snapshot_root, CANONICAL)
    current_freeze_snapshot = immutable_snapshot(snapshot_root, current_freeze_path)
    current_manifest_snapshot = immutable_snapshot(snapshot_root, current_manifest_path)
    contract_snapshot = immutable_snapshot(snapshot_root, CONTRACT)
    current_refs = []
    for row in prior.get("evidence", []):
        path = ROOT / row["path"]
        verified = {**row, **ref(path, row["sha256"])}
        if verified.get("classification") == "current_f3_immutable_source_identity":
            verified["classification"] = "predecessor_f3_eaa_source_identity_snapshot"
        elif verified.get("classification") == "candidate_issuer":
            verified["classification"] = "predecessor_f3_candidate_issuer"
        current_refs.append(verified)
    historical_refs = []
    for row in prior.get("historical_context", {}).get("evidence_refs", []):
        historical_refs.append({**row, **ref(ROOT / row["path"], row["sha256"])})

    # Write a full path/hash record for the unchanged worker closure. It binds
    # the two source freezes and the exact classifier, not just a summary flag.
    parity = {
        "schema_version": 1,
        "status": "STRICT_WORKER_INPUT_AND_RUNTIME_BINARY_PARITY_VERIFIED",
        "prior_source_freeze_sha256": OLD_FREEZE,
        "current_source_freeze_sha256": args.source_freeze_sha256,
        "prior_build_manifest_sha256": OLD_MANIFEST,
        "current_build_manifest_sha256": args.build_manifest_sha256,
        "worker_input_count": len(worker_rows),
        "worker_input_set_sha256": hashlib.sha256(json.dumps(worker_rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "worker_input_rows": worker_rows,
        "worker_input_paths_equal": True,
        "worker_input_bytes_equal": True,
        "controller_only_changed_paths": sorted(added | removed | changed),
        "controller_only_changed_source_rows": [
            {"path": path,
             "prior": ({"bytes": old_rows[path]["bytes"], "sha256": old_rows[path]["sha256"]} if path in old_rows else None),
             "current": ({"bytes": new_rows[path]["bytes"], "sha256": new_rows[path]["sha256"]} if path in new_rows else None)}
            for path in sorted(added | removed | changed)],
        "worker_binaries": binary_proof,
        "reuse_build_manifest_fields": {k: manifest.get(k) for k in (
            "build_mode", "reuse_identical_worker_requested", "reuse_reason",
            "previous_build_manifest_sha256", "reuse_check")},
        "deployment_or_runtime_invoked": False,
    }
    parity_bytes = (json.dumps(parity, indent=2, sort_keys=True) + "\n").encode()
    parity_ref = {"path": str(parity_path.relative_to(ROOT)), "bytes": len(parity_bytes),
                  "sha256": hashlib.sha256(parity_bytes).hexdigest()}

    # Reclassify the predecessor's old evidence-index claims as execution-time
    # provenance. No claim says the AL2023 runs occurred after this controller
    # revision; only their worker bytes are rebound by the parity proof above.
    old_index = prior.get("qualification_evidence_index", {})
    inherited_runs = {}
    inherited_history = {}
    for key, value in old_index.items():
        if key == "current_worker_allocation_review":
            continue
        if key in ("current_source_delta_review", "current_package_identity_review", "current_build_gate"):
            inherited_history[key.removeprefix("current_")] = value
        else:
            inherited_runs["execution_f3_" + key.removeprefix("current_")] = value
    runtime_generation = {
        "execution_source_freeze_sha256": OLD_FREEZE,
        "execution_build_manifest_sha256": OLD_MANIFEST,
        "execution_worker_package_sha256": EXPECTED_WORKER,
        "execution_bootstrap_sha256": EXPECTED_BOOTSTRAP,
        "execution_helper_extension_sha256": EXPECTED_HELPER,
        "execution_telemetry_layer_sha256": EXPECTED_LAYER,
        "execution_launcher_sha256": EXPECTED_LAUNCHER,
        "execution_generation_note": "These Q3/Q9, protocol, and warm20 observations were produced under f3/eaa. They are carried forward only because the strict parity proof verifies identical worker inputs and identical worker package/bootstrap/helper/layer/launcher bytes for the controller-only build.",
        "new_runtime_runs_after_controller_revision": 0,
    }
    runtime_refs = []
    for row in prior.get("evidence", []):
        runtime_refs.append(ref(ROOT / row["path"], row["sha256"]))
    worker_review = old_index.get("current_worker_allocation_review")
    if not isinstance(worker_review, dict):
        raise RuntimeError("CURRENT_F3_WORKER_ALLOCATION_REVIEW_MISSING")

    current_build_evidence = {
        "source_freeze": current_freeze_snapshot,
        "build_manifest": current_manifest_snapshot,
        "freeze_gate": freeze_gate,
        "verify_local_gate": verify_gate,
        "build_gate": build_gate,
        "allocation_contract": contract_snapshot,
        "worker_input_parity": parity_ref,
        "verified_source_identity": verified_identity_ref,
        "worker_allocation_ownership_review": worker_review,
        "readiness_policy_copy": ref(ROOT / "python/readiness_cell_cap_amendment.json", CANONICAL_APPROVAL_SHA),
        "canonical_owner_approval": ref(CANONICAL_APPROVAL, CANONICAL_APPROVAL_SHA),
        "binary_artifacts": artifact_refs,
    }
    # A clean output gets source/build generation fields set explicitly; only
    # the run-provenance object contains the old execution IDs.
    candidate = {
        "schema_version": prior["schema_version"],
        "qualification_stage": prior["qualification_stage"],
        "outcome": prior["outcome"],
        "contract_id": contract["contract_id"],
        "covered_scope": contract["requested_scope"],
        "architecture": manifest["architecture"],
        "source_freeze_sha256": args.source_freeze_sha256,
        "build_manifest_sha256": args.build_manifest_sha256,
        "worker_package_sha256": manifest["package_sha256"],
        "telemetry_layer_sha256": manifest["telemetry_layer_sha256"],
        "remote_trace_memory_identity": manifest["remote_trace_memory_identity"],
        "build_profiles": {k: manifest[k] for k in (
            "bootstrap_build_profile", "extension_build_profile", "extension_profile_override")},
        "combined_allocation_cap_bytes": contract["combined_allocation_cap_bytes"],
        "accounting_envelope_bytes": contract["accounting_envelope_bytes"],
        "unassigned_headroom_bytes": contract["unassigned_headroom_bytes"],
        "scope_limits": copy.deepcopy(prior["scope_limits"]),
        "decision": "Controller-only source revision. Local Q3/Q9, protocol, and warm20 evidence is inherited from the original f3/eaa execution generation; the current source freeze and build are rebound through complete worker-input hash parity and exact worker package/bootstrap/helper/layer/launcher byte identity. No runtime run was repeated and this remains local readiness evidence only.",
        "qualification_evidence_index": {
            "current_source_build_and_worker_closure": current_build_evidence,
            "inherited_runtime_proofs": inherited_runs,
            "runtime_execution_generation": runtime_generation,
            "reviewer_history": inherited_history,
        },
        "full_truststore_pressure_evidence": {
            "classification": "CARRIED_FORWARD_F3_WARM20_DIAGNOSTIC_SAME_WORKER_BYTES_NOT_RERUN",
            "source_freeze_sha256": args.source_freeze_sha256,
            "build_manifest_sha256": args.build_manifest_sha256,
            "runtime_execution_generation": runtime_generation,
            "worker_binary_parity": parity_ref,
            "inherited_run": prior["full_truststore_pressure_evidence"],
            "limitations": copy.deepcopy(prior["full_truststore_pressure_evidence"].get("limitations", [])),
        },
        "local_readiness_source_delta": {
            "classification": "CONTROLLER_ONLY_WITH_STRICT_IDENTICAL_WORKER_INPUT_REUSE",
            "source_freeze_sha256": args.source_freeze_sha256,
            "build_manifest_sha256": args.build_manifest_sha256,
            "prior_source_freeze_sha256": OLD_FREEZE,
            "prior_build_manifest_sha256": OLD_MANIFEST,
            "changed_frozen_paths": sorted(added | removed | changed),
            "worker_input_changes": False,
            "worker_input_parity": parity_ref,
            "prior_worker_closure_reused": True,
            "old_runtime_source_delta_review": inherited_history.get("source_delta_review"),
            "raw_runtime_proof_bytes_rewritten": False,
        },
        "historical_context": {
            "predecessor_f3_v2_candidate": ref(V2_CANDIDATE, V2_CANDIDATE_SHA),
            "predecessor_accepted_canonical_snapshot": canonical_snapshot,
            "predecessor_candidate_sha256": V2_CANDIDATE_SHA,
            "canonical_receipt_precondition_sha256": OLD_CANONICAL,
            "historical_source_build_ids": {"source_freeze_sha256": OLD_FREEZE,
                "build_manifest_sha256": OLD_MANIFEST},
            "historical_context_from_predecessor": copy.deepcopy(prior.get("historical_context", {})),
            "evidence_refs": historical_refs,
            "excluded_stale_claims": ["controller-only identical-worker reuse claim before current parity was checked",
                "old f3/eaa current-source/current-build labels", "new runtime or warm20 runs after controller revision"],
        },
        "canonical_receipt_precondition_sha256": OLD_CANONICAL,
        "main_campaign_admitted": False,
        "physical_rss_hard_cap": False,
        "local_only": True,
        "candidate_only": True,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "review_script_sha256": sha(Path(__file__)),
        "root_review": {"status": "CANDIDATE_PREPARED_PENDING_REVIEW",
            "candidate_receipt_reviewed": False, "promotion_authorized": False,
            "normal_campaign_qualification_guard": "PASSED_IN_DISPOSABLE_VIEW"},
        "preparation": {"issuer": str(Path(__file__).relative_to(ROOT)),
            "issuer_sha256": sha(Path(__file__)), "recorded_command_required": True,
            "decision_scope": "noncanonical local pinned x86 readiness carryforward only"},
        "evidence": [],
    }

    # Bind every predecessor proof byte and every new source/build identity.
    new_refs = [
        parity_ref,
        current_freeze_snapshot, current_manifest_snapshot, canonical_snapshot, contract_snapshot,
        current_build_evidence["readiness_policy_copy"], current_build_evidence["canonical_owner_approval"],
        verified_identity_ref,
        *artifact_refs,
        ref(Path(__file__)), prior_ref, promotion_ref,
    ]
    new_refs += [r for group in (freeze_gate, verify_gate, build_gate) for r in group.values()]
    merged = {row["path"]: row for row in [*current_refs, *new_refs]}
    candidate["evidence"] = [merged[key] for key in sorted(merged)]
    # Resolve every reference before emission; none can silently inherit a
    # stale mutable path or a missing source copy.
    for row in candidate["evidence"]:
        if row["path"] != parity_ref["path"]:
            ref(ROOT / row["path"], row["sha256"])
    for row in candidate["historical_context"]["evidence_refs"]:
        ref(ROOT / row["path"], row["sha256"])
    if CANONICAL.is_symlink() or sha(CANONICAL) != OLD_CANONICAL:
        raise RuntimeError("CANONICAL_CHANGED_DURING_PREPARATION")

    # The ordinary qualification guard resolves all evidence references from
    # disk. Publish this immutable proof first; retries accept it only if the
    # exact same bytes were already written by a prior failed attempt.
    write_or_verify_immutable(parity_path, parity_bytes)
    ref(parity_path, parity_ref["sha256"])

    # Check the real campaign gate contract against a temporary candidate view.
    guard_artifacts = {
        "worker_package_path": current_artifacts["worker_package_path"],
        "telemetry_layer_path": current_artifacts["telemetry_layer_path"],
    }
    check_normal_qualification_guard(candidate, manifest, current_manifest_path,
                                    current_freeze_path, contract, guard_artifacts)
    encoded = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    write_exclusive(output, encoded)
    return {"status": "PREPARED_NONCANONICAL_CONTROLLER_ONLY_CARRYFORWARD",
        "candidate": ref(output), "worker_input_parity": ref(parity_path),
        "source_freeze_sha256": args.source_freeze_sha256,
        "build_manifest_sha256": args.build_manifest_sha256,
        "canonical_receipt_preserved_sha256": OLD_CANONICAL,
        "campaign_qualification_guard": "PASSED_IN_DISPOSABLE_VIEW",
        "new_runtime_runs": 0, "cloud_calls": 0, "deployment": "NONE",
        "promotion": "NOT_AUTHORIZED", "artifact_paths": [output, parity_path]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-freeze-sha256", required=True)
    ap.add_argument("--build-manifest-sha256", required=True)
    ap.add_argument("--canonical-precondition-sha256", required=True)
    ap.add_argument("--freeze-action-id", required=True)
    ap.add_argument("--verify-local-action-id", required=True)
    ap.add_argument("--build-action-id", required=True)
    args = ap.parse_args()
    output = HERE / f"candidate-controller-only-{args.source_freeze_sha256[:12]}.json"
    parity_path = HERE / f"worker-input-parity-{args.source_freeze_sha256[:12]}.json"
    if output.exists():
        raise RuntimeError("CANDIDATE_OUTPUT_EXISTS_PRESERVE_AND_VERSION")
    sys.path.insert(0, str(ROOT / "python"))
    from actions import campaign_lock, run_action
    inputs = [V2_CANDIDATE, V2_PROMOTION, CANONICAL, OLD_BUILD, OLD_FREEZE_FILE,
        CANONICAL_APPROVAL, ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
        CONTRACT, ROOT / "evidence/gates/freeze-source.json", ROOT / "evidence/gates/verify-local.json",
        ROOT / "evidence/gates/build.json", Path(__file__)]
    for gate_path in inputs[9:12]:
        if gate_path.is_file():
            try:
                gate_value = json.loads(gate_path.read_text())
                terminal = ROOT / gate_value.get("receipt_path", "")
                if terminal.is_file():
                    inputs.append(terminal)
            except (OSError, json.JSONDecodeError):
                pass
    with campaign_lock(ROOT):
        action = run_action(ROOT, "prepare-controller-only-local-readiness-carryforward", sys.argv,
            lambda _directory: prepare(args, output, parity_path), inputs=inputs,
            why="Prepare a noncanonical local readiness carryforward after current source, worker-input, exact binary parity, and disposable campaign-guard checks; no runtime, AWS, dispatch, deployment, or promotion.")
    print(json.dumps(action, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"CARRYFORWARD_CANDIDATE_NOT_WRITTEN: {exc}", file=sys.stderr)
        raise SystemExit(2)
