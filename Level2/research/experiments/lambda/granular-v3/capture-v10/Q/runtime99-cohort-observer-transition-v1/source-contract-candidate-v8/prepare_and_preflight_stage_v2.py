#!/usr/bin/env python3
"""Build and run the staged source-gate preflight on the exact Q-only stage."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

CAP = Path(__file__).resolve().parents[3]
BASE = CAP / "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8"
STAGE = BASE / "staged"
CONTRACT = BASE / "source-contract-candidate-v1.json"
MANIFEST = BASE / "staged-manifest-v1.json"
RESULT = BASE / "actual-staged-gate-preflight-v1.json"
GATE_REL = "python/current_native_qualification_transition.py"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def main() -> None:
    if RESULT.exists():
        raise SystemExit("RESULT_ALREADY_EXISTS")
    contract_raw = CONTRACT.read_bytes()
    contract = json.loads(contract_raw)
    if contract.get("schema") != "runtime99-cohort-observer-source-contract-candidate-v1" or contract.get("status") != "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED":
        raise SystemExit("CONTRACT_STATE")
    rows = []
    for row in contract["files"]:
        rel = row["path"]
        staged_path = STAGE / rel
        raw = staged_path.read_bytes()
        st = staged_path.stat()
        parent = row["parent_runtime_before"]
        current = row["current_controller_before"]
        rows.append({
            "path": rel,
            "parent_freeze_sha256": contract["parent_runtime"]["source_freeze_sha256"],
            "candidate_new_file": parent is None,
            "parent_source_bytes": None if parent is None else parent["bytes"],
            "parent_source_sha256": None if parent is None else parent["sha256"],
            "current_controller_source": None if current is None else {"bytes": current["bytes"], "sha256": current["sha256"]},
            "staged_bytes": len(raw),
            "staged_sha256": digest(raw),
            "staged_mode": st.st_mode & 0o777,
        })
    manifest = {
        "schema": "runtime99-controller-successor-stage-manifest-v1",
        "status": "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW",
        "parent_freeze_sha256": contract["parent_runtime"]["source_freeze_sha256"],
        "controller_source_parent": contract["controller_source_parent"],
        "files": rows,
    }
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    if MANIFEST.exists():
        if MANIFEST.read_bytes() != manifest_raw:
            raise SystemExit("STAGED_MANIFEST_PREEXISTING_BYTES_MISMATCH")
    else:
        fd = os.open(MANIFEST, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(manifest_raw); stream.flush(); os.fsync(stream.fileno())

    manifest_ref = {"path": MANIFEST.relative_to(CAP).as_posix(), "bytes": len(manifest_raw), "sha256": digest(manifest_raw)}
    sys.path.insert(0, str(CAP / "python"))
    allocation = json.loads((CAP / "config/telemetry-allocation-contract-v2.json").read_bytes())
    gate_raw = (STAGE / GATE_REL).read_bytes()
    gate_name = "cohort_stage_candidate_transition_gate"
    gate_spec = importlib.util.spec_from_file_location(gate_name, STAGE / GATE_REL)
    gate = importlib.util.module_from_spec(gate_spec)
    sys.modules[gate_name] = gate
    exec(compile(gate_raw, str(STAGE / GATE_REL), "exec"), gate.__dict__)
    result = gate.preflight_runtime99_controller_successor(CAP, allocation, manifest_ref)
    result.update({"manifest_ref": manifest_ref,
                   "source_contract_ref": {"path": CONTRACT.relative_to(CAP).as_posix(), "bytes": len(contract_raw), "sha256": digest(contract_raw)},
                   "source_candidate_path": GATE_REL,
                   "source_candidate_sha256": digest(gate_raw),
                   "canonical_changed": False,
                   "candidate_written": False,
                   "freeze_written": False,
                   "build_written": False,
                   "deployment_authorized": False,
                   "campaign_admission": False,
                   "cloud_calls_performed": False,
                   "query_invoked": False,
                   "lambda_invoked": False,
                   "reserve_access": False,
                   "scientific_qualification_reuse": False})
    result_raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(RESULT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(result_raw); stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({"status": result["status"], "source_paths": len(rows),
                      "manifest_ref": manifest_ref,
                      "preflight_ref": {"path": RESULT.relative_to(CAP).as_posix(), "bytes": len(result_raw), "sha256": digest(result_raw)},
                      "changed_paths": len(result.get("source_patch_paths", [])),
                      "authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256}, sort_keys=True))


if __name__ == "__main__":
    main()
