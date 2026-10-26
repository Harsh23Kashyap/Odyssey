#!/usr/bin/env python3
"""Root-review-gated promoter for the controller-only readiness candidate.

This script is a prepared recipe, not an authorization to run. Promotion
requires a separate review receipt bound to the exact candidate, current source
freeze/build, and the preserved c8 canonical precondition. The promoter writes
only the local qualification receipt and history/approval records; it never
deploys or dispatches.
"""
from __future__ import annotations

import argparse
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
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
HISTORY = ROOT / "evidence/qualification/history"
BASELINE_CANONICAL_SHA = "c8c3a4c3044fe8c630f1af180c25f64dd600fed9db988547df4593bd86143e91"
OLD_FREEZE = "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705"
OLD_MANIFEST = "eaa172c70e78112f4bf7a881b34a17450e871924eafc2a3a38d6af17dae7f3a9"
EXPECTED_WORKER = "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea"
EXPECTED_BOOTSTRAP = "b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159"
EXPECTED_HELPER = "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
EXPECTED_LAYER = "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7"
EXPECTED_LAUNCHER = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
EXPECTED_CONTROLLER_ONLY_DELTA = sorted({
    "python/controller.py", "python/operations.py", "python/budget_policy.py",
    "python/archive.py", "python/campaign.py", "python/models.py",
    "python/readiness_cell_cap_amendment.json", "tests/test_archive_throughput_revision.py",
    "tests/test_cell_cap_amendment.py", "tests/test_models.py", "tests/test_model_source_pin.py",
    "tests/test_phase_continuation.py",
})
CONTRACT = ROOT / "config/telemetry-allocation-contract-v2.json"
POLICY_COPY = ROOT / "python/readiness_cell_cap_amendment.json"
POLICY_SHA = "6c79d5c811f3c0e4350b773f67e23cdb3a2b42e14f66ee81e923f91a8f7a88bf"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path, expected_sha: str | None = None) -> dict:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"MISSING_OR_NONREGULAR_INPUT:{path}")
    actual = sha(path)
    if expected_sha is not None and actual != expected_sha:
        raise RuntimeError(f"INPUT_HASH_MISMATCH:{path}")
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise RuntimeError(f"JSON_OBJECT_REQUIRED:{path}")
    return value


def evidence_ref(item: dict) -> Path:
    if not isinstance(item, dict) or not isinstance(item.get("path"), str):
        raise RuntimeError("CANDIDATE_EVIDENCE_REFERENCE_INVALID")
    relative = Path(item["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise RuntimeError("CANDIDATE_EVIDENCE_PATH_INVALID")
    path = ROOT / relative
    if (path.is_symlink() or not path.is_file() or path.stat().st_size != item.get("bytes")
            or sha(path) != item.get("sha256")):
        raise RuntimeError(f"CANDIDATE_EVIDENCE_BYTES_CHANGED:{relative}")
    return path


def atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        dirfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def expected_binary_hashes(parity: dict) -> None:
    expected = {
        "worker_package_path": EXPECTED_WORKER,
        "bootstrap_path": EXPECTED_BOOTSTRAP,
        "helper_extension_path": EXPECTED_HELPER,
        "telemetry_layer_path": EXPECTED_LAYER,
        "launcher_path": EXPECTED_LAUNCHER,
    }
    actual = parity.get("worker_binaries", {})
    if set(actual) != set(expected):
        raise RuntimeError("PARITY_BINARY_INVENTORY_MISMATCH")
    for name, digest in expected.items():
        row = actual[name]
        if (row.get("byte_identical") is not True or row.get("prior", {}).get("sha256") != digest
                or row.get("current", {}).get("sha256") != digest):
            raise RuntimeError("PARITY_BINARY_SHA_MISMATCH:" + name)
        evidence_ref(row["prior"])
        evidence_ref(row["current"])


def freeze_rows(freeze: dict) -> dict[str, dict]:
    rows = freeze.get("artifacts")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("SOURCE_FREEZE_ARTIFACT_LIST_MISSING")
    result = {}
    for row in rows:
        path = row.get("path")
        if (not isinstance(path, str) or Path(path).is_absolute() or ".." in Path(path).parts
                or path in result or type(row.get("bytes")) is not int
                or not isinstance(row.get("sha256"), str)):
            raise RuntimeError("SOURCE_FREEZE_ARTIFACT_ROW_INVALID")
        result[path] = row
    return result


def validate_candidate(candidate_path: Path, candidate_sha: str, freeze_sha: str,
                       manifest_sha: str, review_path: Path, review_sha: str) -> tuple[dict, dict, dict]:
    if (not candidate_path.resolve().is_relative_to(ROOT)
            or not review_path.resolve().is_relative_to(ROOT)):
        raise RuntimeError("CANDIDATE_AND_REVIEW_MUST_BE_LOCAL_EVIDENCE")
    if CANONICAL.is_symlink() or sha(CANONICAL) != BASELINE_CANONICAL_SHA:
        raise RuntimeError("CANONICAL_PRECONDITION_CHANGED")
    if candidate_path.is_symlink() or not candidate_path.is_file() or sha(candidate_path) != candidate_sha:
        raise RuntimeError("CANDIDATE_PRECONDITION_CHANGED")
    candidate = read_json(candidate_path, candidate_sha)
    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    freeze = read_json(freeze_path, freeze_sha)
    manifest = read_json(manifest_path, manifest_sha)
    if (manifest.get("source_freeze_sha256") != freeze_sha
            or candidate.get("source_freeze_sha256") != freeze_sha
            or candidate.get("build_manifest_sha256") != manifest_sha
            or candidate.get("canonical_receipt_precondition_sha256") != BASELINE_CANONICAL_SHA
            or candidate.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or candidate.get("outcome") != "PASS"
            or candidate.get("main_campaign_admitted") is not False
            or candidate.get("local_only") is not True or candidate.get("candidate_only") is not True
            or candidate.get("physical_rss_hard_cap") is not False):
        raise RuntimeError("CANDIDATE_SCOPE_OR_CURRENT_IDENTITY_MISMATCH")
    if (candidate.get("architecture") != manifest.get("architecture")
            or candidate.get("worker_package_sha256") != manifest.get("package_sha256")
            or candidate.get("telemetry_layer_sha256") != manifest.get("telemetry_layer_sha256")
            or candidate.get("remote_trace_memory_identity") != manifest.get("remote_trace_memory_identity")):
        raise RuntimeError("CANDIDATE_CURRENT_BUILD_ARTIFACT_BINDING_MISMATCH")
    truststore = candidate.get("full_truststore_pressure_evidence", {})
    delta = candidate.get("local_readiness_source_delta", {})
    if (truststore.get("source_freeze_sha256") != freeze_sha
            or truststore.get("build_manifest_sha256") != manifest_sha
            or delta.get("source_freeze_sha256") != freeze_sha
            or delta.get("build_manifest_sha256") != manifest_sha
            or delta.get("worker_input_changes") is not False
            or delta.get("prior_worker_closure_reused") is not True
            or delta.get("changed_frozen_paths") != EXPECTED_CONTROLLER_ONLY_DELTA):
        raise RuntimeError("CANDIDATE_CURRENT_SOURCE_BUILD_CLAIMS_INVALID")
    execution = candidate.get("qualification_evidence_index", {}).get("runtime_execution_generation", {})
    if (execution.get("execution_source_freeze_sha256") != OLD_FREEZE
            or execution.get("execution_build_manifest_sha256") != OLD_MANIFEST
            or execution.get("new_runtime_runs_after_controller_revision") != 0):
        raise RuntimeError("RUNTIME_EXECUTION_GENERATION_PROVENANCE_INVALID")

    parity_ref = candidate.get("qualification_evidence_index", {}).get("current_source_build_and_worker_closure", {}).get("worker_input_parity")
    if not isinstance(parity_ref, dict):
        raise RuntimeError("CURRENT_WORKER_INPUT_PARITY_REFERENCE_MISSING")
    parity = read_json(evidence_ref(parity_ref), parity_ref.get("sha256"))
    if (parity.get("status") != "STRICT_WORKER_INPUT_AND_RUNTIME_BINARY_PARITY_VERIFIED"
            or parity.get("prior_source_freeze_sha256") != OLD_FREEZE
            or parity.get("current_source_freeze_sha256") != freeze_sha
            or parity.get("prior_build_manifest_sha256") != OLD_MANIFEST
            or parity.get("current_build_manifest_sha256") != manifest_sha
            or parity.get("worker_input_paths_equal") is not True
            or parity.get("worker_input_bytes_equal") is not True
            or parity.get("controller_only_changed_paths") != EXPECTED_CONTROLLER_ONLY_DELTA
            or parity.get("deployment_or_runtime_invoked") is not False):
        raise RuntimeError("STRICT_WORKER_INPUT_PARITY_PROOF_INVALID")
    worker_rows = parity.get("worker_input_rows")
    if (not isinstance(worker_rows, list) or len(worker_rows) != parity.get("worker_input_count")
            or worker_rows != sorted(worker_rows, key=lambda row: row.get("path", ""))
            or len({row.get("path") for row in worker_rows}) != len(worker_rows)
            or hashlib.sha256(json.dumps(worker_rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
               != parity.get("worker_input_set_sha256")):
        raise RuntimeError("WORKER_INPUT_PARITY_SET_DIGEST_INVALID")
    expected_binary_hashes(parity)

    current_refs = candidate.get("evidence", [])
    historical_refs = candidate.get("historical_context", {}).get("evidence_refs", [])
    if not current_refs or not isinstance(historical_refs, list):
        raise RuntimeError("CANDIDATE_EVIDENCE_INDEX_EMPTY")
    for row in [*current_refs, *historical_refs]:
        evidence_ref(row)
    if POLICY_COPY.is_symlink() or sha(POLICY_COPY) != POLICY_SHA:
        raise RuntimeError("APPROVED_POLICY_SOURCE_COPY_CHANGED")

    review = read_json(review_path, review_sha)
    if (review.get("status") != "ROOT_REVIEWED_LOCAL_READINESS_PROMOTION_AUTHORIZED"
            or review.get("candidate_sha256") != candidate_sha
            or review.get("source_freeze_sha256") != freeze_sha
            or review.get("build_manifest_sha256") != manifest_sha
            or review.get("canonical_precondition_sha256") != BASELINE_CANONICAL_SHA
            or review.get("promotion_authorized") is not True
            or review.get("main_campaign_admitted") is not False):
        raise RuntimeError("INDEPENDENT_ROOT_REVIEW_RECEIPT_INVALID")
    return candidate, manifest, {"freeze_path": freeze_path, "manifest_path": manifest_path,
        "contract": read_json(CONTRACT), "review": review, "parity": parity}


def promote(args: argparse.Namespace, action_dir: Path) -> dict:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import (gate_is_current, require_telemetry_allocation_qualification,
                          requires_worker_rebuild, source_identity)
    candidate_path = Path(args.candidate)
    if not candidate_path.is_absolute():
        candidate_path = ROOT / candidate_path
    review_path = Path(args.review_receipt)
    if not review_path.is_absolute():
        review_path = ROOT / review_path
    candidate, manifest, validated = validate_candidate(candidate_path, args.candidate_sha256,
        args.source_freeze_sha256, args.build_manifest_sha256, review_path, args.review_receipt_sha256)
    if not all(gate_is_current(ROOT, name) for name in ("freeze-source", "verify-local", "build")):
        raise RuntimeError("CURRENT_FREEZE_VERIFY_BUILD_GATES_REQUIRED")
    old_freeze_path = HERE.parent / "local-readiness-f3-v2/immutable-inputs" / OLD_FREEZE / "evidence/source/freeze.json"
    old_freeze = read_json(old_freeze_path, OLD_FREEZE)
    current_freeze = read_json(ROOT / "evidence/source/freeze.json", args.source_freeze_sha256)
    old_rows, new_rows = freeze_rows(old_freeze), freeze_rows(current_freeze)
    worker = lambda relative: requires_worker_rebuild(ROOT, ROOT / relative)
    if (worker("python/readiness_cell_cap_amendment.json")
            or worker("python/controller.py") or worker("tests/test_models.py")
            or not worker("src/bin/bootstrap.rs") or not worker("Cargo.toml")
            or not worker("config/campaign.json")
            or not worker("evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json")):
        raise RuntimeError("WORKER_INPUT_CLASSIFIER_SCOPE_CHANGED")
    old_worker = {path: row for path, row in old_rows.items() if worker(path)}
    new_worker = {path: row for path, row in new_rows.items() if worker(path)}
    if set(old_worker) != set(new_worker):
        raise RuntimeError("PROMOTION_WORKER_INPUT_PATH_SET_MISMATCH")
    recomputed_rows = []
    for path in sorted(old_worker):
        old, new = old_worker[path], new_worker[path]
        if (old.get("bytes"), old.get("sha256")) != (new.get("bytes"), new.get("sha256")):
            raise RuntimeError("PROMOTION_WORKER_INPUT_BYTES_CHANGED:" + path)
        recomputed_rows.append({"path": path, "bytes": new["bytes"], "sha256": new["sha256"]})
    if recomputed_rows != validated["parity"].get("worker_input_rows"):
        raise RuntimeError("PROMOTION_WORKER_INPUT_PARITY_PROOF_DIFFERS_FROM_FREEZES")
    added = set(new_rows) - set(old_rows)
    removed = set(old_rows) - set(new_rows)
    changed = {
        path for path in set(old_rows) & set(new_rows)
        if (old_rows[path].get("bytes"), old_rows[path].get("sha256"))
        != (new_rows[path].get("bytes"), new_rows[path].get("sha256"))
    }
    observed_delta = sorted(added | removed | changed)
    if (removed or observed_delta != EXPECTED_CONTROLLER_ONLY_DELTA
            or validated["parity"].get("controller_only_changed_paths") != observed_delta):
        raise RuntimeError("PROMOTION_FROZEN_SOURCE_DELTA_MISMATCH")
    live_identity = source_identity(ROOT, allow_pending_approvals=True)
    if ([(row["path"], row["bytes"], row["sha256"]) for row in live_identity.get("artifacts", [])]
            != [(row["path"], row["bytes"], row["sha256"]) for row in current_freeze.get("artifacts", [])]):
        raise RuntimeError("PROMOTION_CURRENT_SOURCE_IDENTITY_DIFFERS_FROM_FREEZE")
    if (manifest.get("package_sha256") != EXPECTED_WORKER
            or manifest.get("telemetry_layer_sha256") != EXPECTED_LAYER
            or manifest.get("bootstrap_sha256") != EXPECTED_BOOTSTRAP
            or manifest.get("extension_sha256") != EXPECTED_HELPER
            or manifest.get("launcher_sha256") != EXPECTED_LAUNCHER
            or manifest.get("reuse_identical_worker_requested") is not True
            or manifest.get("reuse_reason") != "EXPLICIT_IDENTICAL_WORKER_OPT_IN"):
        raise RuntimeError("CURRENT_BUILD_BINARY_OR_REUSE_IDENTITY_INVALID")

    old_bytes = CANONICAL.read_bytes()
    historical = HISTORY / f"telemetry-allocation-x86.json.{BASELINE_CANONICAL_SHA}.json"
    result_dir = HERE / ("promotion-" + args.source_freeze_sha256[:12])
    approved = result_dir / "promotion-approved.json"
    promotion = result_dir / "promotion-result.json"
    if result_dir.exists() or approved.exists() or promotion.exists():
        raise RuntimeError("PROMOTION_OUTPUT_EXISTS_PRESERVE_AND_VERSION")
    HISTORY.mkdir(parents=True, exist_ok=True)
    if historical.exists():
        if historical.is_symlink() or sha(historical) != BASELINE_CANONICAL_SHA or historical.read_bytes() != old_bytes:
            raise RuntimeError("HISTORICAL_CANONICAL_PATH_CONFLICT")
    else:
        fd = os.open(historical, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(old_bytes)
            out.flush()
            os.fsync(out.fileno())

    atomic_write(CANONICAL, candidate_path.read_bytes())
    stage_dir = None
    try:
        allocation = validated["contract"]
        require_telemetry_allocation_qualification(ROOT, allocation)
        if not all(gate_is_current(ROOT, name) for name in ("freeze-source", "verify-local", "build")):
            raise RuntimeError("LOCAL_GATES_CHANGED_DURING_PROMOTION")

        stage_dir = Path(tempfile.mkdtemp(prefix=".promotion-stage-", dir=HERE))
        common = {
            "source_freeze_sha256": args.source_freeze_sha256,
            "build_manifest_sha256": args.build_manifest_sha256,
            "candidate_sha256": args.candidate_sha256,
            "canonical_sha256": sha(CANONICAL),
            "historical_canonical_path": str(historical.relative_to(ROOT)),
            "historical_canonical_sha256": BASELINE_CANONICAL_SHA,
            "review_receipt_path": str(review_path.resolve().relative_to(ROOT)),
            "review_receipt_sha256": args.review_receipt_sha256,
            "action_id": action_dir.name,
            "main_campaign_admitted": False,
            "deployment_status": "NOT_DEPLOYED",
            "created_utc": datetime.now(timezone.utc).isoformat(),
        }
        write_pair = [
            ("promotion-approved.json", {"status": "LOCAL_PINNED_X86_READINESS_ACCEPTED_NOT_MAIN_ADMISSION", **common}),
            ("promotion-result.json", {"status": "CONTROLLER_ONLY_LOCAL_READINESS_REBOUND", **common}),
        ]
        for filename, value in write_pair:
            path = stage_dir / filename
            data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
        dirfd = os.open(stage_dir, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
        os.replace(stage_dir, result_dir)
        stage_dir = None
        dirfd = os.open(HERE, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    except BaseException:
        atomic_write(CANONICAL, old_bytes)
        if stage_dir is not None:
            shutil.rmtree(stage_dir, ignore_errors=True)
        raise
    return {"status": "PROMOTED_LOCAL_READINESS_ONLY",
        "candidate_sha256": args.candidate_sha256,
        "canonical_sha256": sha(CANONICAL),
        "historical_canonical_sha256": BASELINE_CANONICAL_SHA,
        "main_campaign_admitted": False, "deployment_status": "NOT_DEPLOYED",
        "artifact_paths": [CANONICAL, historical, approved, promotion]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--candidate-sha256", required=True)
    ap.add_argument("--source-freeze-sha256", required=True)
    ap.add_argument("--build-manifest-sha256", required=True)
    ap.add_argument("--canonical-precondition-sha256", required=True)
    ap.add_argument("--review-receipt", required=True)
    ap.add_argument("--review-receipt-sha256", required=True)
    args = ap.parse_args()
    if args.canonical_precondition_sha256 != BASELINE_CANONICAL_SHA:
        raise RuntimeError("EXACT_CANONICAL_PRECONDITION_REQUIRED")
    sys.path.insert(0, str(ROOT / "python"))
    from actions import campaign_lock, run_action
    candidate_path = Path(args.candidate)
    if not candidate_path.is_absolute():
        candidate_path = ROOT / candidate_path
    review_path = Path(args.review_receipt)
    if not review_path.is_absolute():
        review_path = ROOT / review_path
    if (not candidate_path.is_file() or not review_path.is_file()
            or not candidate_path.resolve().is_relative_to(ROOT)
            or not review_path.resolve().is_relative_to(ROOT)):
        raise RuntimeError("CANDIDATE_OR_REVIEW_RECEIPT_MISSING")
    inputs = [candidate_path, review_path, CANONICAL, CONTRACT, POLICY_COPY,
        ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
        ROOT / "evidence/gates/freeze-source.json", ROOT / "evidence/gates/verify-local.json",
        ROOT / "evidence/gates/build.json", Path(__file__)]
    for gate_path in inputs[7:10]:
        if gate_path.is_file():
            try:
                gate_value = json.loads(gate_path.read_text())
                terminal = ROOT / gate_value.get("receipt_path", "")
                if terminal.is_file():
                    inputs.append(terminal)
            except (OSError, json.JSONDecodeError):
                pass
    with campaign_lock(ROOT):
        action = run_action(ROOT, "promote-root-reviewed-controller-only-local-readiness", sys.argv,
            lambda action_dir: promote(args, action_dir), inputs=inputs,
            why="Promote only a separately root-reviewed local readiness receipt; canonical bytes are preserved and validated; no AWS, dispatch, deployment, or main-campaign admission.")
    print(json.dumps(action, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"PROMOTION_NOT_COMPLETED:{exc}", file=sys.stderr)
        raise SystemExit(2)
