#!/usr/bin/env python3
"""Prepare and preflight the V4 input-ref proposal after V23 issuance.

This writes only proposal and preflight records under this isolated Q
directory. It never marks the proposal root-reviewed or publishes a build.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
VERIFY_REL = "Q/runtime99-native-build-rekey-v4/verify_runtime99_build_rekey_v4.py"
PUBLISH_REL = "Q/runtime99-native-build-rekey-v4/publish_runtime99_build_rekey_v4_candidate.py"
PROPOSAL_REL = "Q/runtime99-native-build-rekey-v4/input-manifest-proposal-v1.json"
PREFLIGHT_REL = "Q/runtime99-native-build-rekey-v4/input-preflight-v1.json"
V23_PREFIX = "Q/runtime99-controller-allowlist-v23/"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def exclusive_write(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def ref(root: Path, rel: str, cap: int) -> dict:
    return load_verify(root).read_bounded(root, rel, cap)[0]


def load_verify(root: Path):
    spec = importlib.util.spec_from_file_location("v4_input_ref_verifier", root / VERIFY_REL)
    if spec is None or spec.loader is None:
        raise RuntimeError("V4_VERIFIER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    sys.path.insert(0, str(ROOT / "python"))
    verify = load_verify(ROOT)
    expected = verify.verify_current_baseline(ROOT)
    # Require the source freeze that public verify/freeze just produced and
    # the exact known V23 issuance paths. Every identity is read from disk.
    source_freeze = ref(ROOT, verify.CANONICAL_SOURCE_FREEZE_REL, verify.MAX_FREEZE)
    candidate_path = verify.RUNTIME99_SOURCE_CANDIDATE_PATH if hasattr(verify, "RUNTIME99_SOURCE_CANDIDATE_PATH") else None
    if candidate_path is None:
        # The gate module, rather than the verifier, owns the selector paths.
        gate_raw = (ROOT / "python/current_native_qualification_transition.py").read_bytes()
        gate_path = ROOT / "python/current_native_qualification_transition.py"
        gate_spec = importlib.util.spec_from_file_location("v4_input_ref_gate", gate_path)
        if gate_spec is None or gate_spec.loader is None:
            raise RuntimeError("V23_GATE_IMPORT")
        gate = importlib.util.module_from_spec(gate_spec)
        sys.modules[gate_spec.name] = gate
        gate_spec.loader.exec_module(gate)
        candidate_path = gate.RUNTIME99_SOURCE_CANDIDATE_PATH
        review_path = gate.RUNTIME99_SOURCE_REVIEW_PATH
        if not gate_raw:
            raise RuntimeError("V23_GATE_EMPTY")
    else:
        review_path = verify.RUNTIME99_SOURCE_REVIEW_PATH
    successor = {
        "source_freeze": source_freeze,
        "source_candidate": ref(ROOT, candidate_path, verify.MAX_JSON),
        "source_review": ref(ROOT, review_path, verify.MAX_JSON),
        "strict_source_result": ref(ROOT, V23_PREFIX + "strict-source-transition-result-v1.json", verify.MAX_JSON),
        "strict_gate_module": ref(ROOT, "python/current_native_qualification_transition.py", verify.MAX_JSON),
        "build_candidate": ref(ROOT, V23_PREFIX + "postfreeze-build-candidate-v1.json", verify.MAX_JSON),
    }
    proposal = {
        "schema": "runtime99-build-rekey-v4-input-ref-manifest-v1",
        "status": verify.INPUT_PROPOSAL_STATUS,
        "schema_version": 1,
        "campaign_id": "lambda-granular-v3-capture-r10",
        "baseline": {
            "canonical_build": expected["canonical_build_ref"],
            "source_freeze": expected["current_source_freeze_ref"],
            "source_closure": expected["source_package_closure"]["closure_ref"],
            "native_parent": expected["native_parent_build_ref"],
        },
        "successor": successor,
        "successor_build_manifest_sha256": successor["build_candidate"]["sha256"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "reserve_opened": False,
        "publication_performed": False,
    }
    proposal_raw = encode(proposal)
    proposal_ref = {"path": PROPOSAL_REL, "bytes": len(proposal_raw), "sha256": sha(proposal_raw)}
    exclusive_write(ROOT / PROPOSAL_REL, proposal_raw)
    preflight_body = verify.verify(ROOT, PROPOSAL_REL, proposal_ref["sha256"],
                                   expected_input_status=verify.INPUT_PROPOSAL_STATUS)
    preflight_body.update({
        "schema": "runtime99-build-rekey-v4-input-preflight-v1",
        "status": "V4_SUCCESSOR_INPUTS_VERIFIED_NOT_REVIEWED_NOT_PUBLISHED",
        "input_manifest_ref": proposal_ref,
        "publication_performed": False,
    })
    preflight_raw = encode(preflight_body)
    preflight_ref = {"path": PREFLIGHT_REL, "bytes": len(preflight_raw), "sha256": sha(preflight_raw)}
    # No outputs are written unless every source ref, the V23 strict gate,
    # its reviewed candidate, and the three-field build rekey replay pass.
    exclusive_write(ROOT / PREFLIGHT_REL, preflight_raw)
    print(json.dumps({
        "status": "PREPARED_FOR_ROOT_REVIEW_NOT_APPROVED",
        "proposal_ref": proposal_ref,
        "preflight_ref": preflight_ref,
        "successor_build_manifest_sha256": successor["build_candidate"]["sha256"],
        "publication_performed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
        "reserve_opened": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
