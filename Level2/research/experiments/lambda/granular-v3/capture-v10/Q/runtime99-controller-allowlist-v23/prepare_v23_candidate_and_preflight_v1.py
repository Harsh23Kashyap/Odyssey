"""Prepare a V23 successor from the immutable V22 manifest and raw read-only preflight."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
Q = ROOT / "Q"
PARENT_MANIFEST = Q / "runtime99-controller-allowlist-v22/candidate-v1/staged-manifest-v22.json"
PARENT_MANIFEST_SHA256 = "5aab391b3166a89dec030fd9a203ca35da6a97af72e75d9c0487e24f64b106af"
OUT = Q / "runtime99-controller-allowlist-v23/candidate-v1"
MANIFEST_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/staged-manifest-v23.json"
RAW_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-raw-v1.json"
META_REL = "Q/runtime99-controller-allowlist-v23/candidate-v1/preflight-metadata-v1.json"
CHANGED = {
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_cell_cap_extension.py",
    "tests/test_readiness_budget_epoch_admission.py",
}
REQUIRED_SUCCESSOR_PINS = {
    "python/readiness_budget_epoch_admission.py":
        (68149, "f2c24fc324d385b9d222745a661fca60ef91cccd07167caa4db2d28777c70f82"),
    "python/readiness_cell_cap_extension.py":
        (39502, "03549156af37a8abc6825265bbdfd81530f9b494e28e6fd96df3fe5491705159"),
    "tests/test_readiness_budget_epoch_admission.py":
        (65655, "cc12df2658a51d9064c5ef3312dcf6a8b2e488025233153295e713c94f9eabef"),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def atomic_exclusive_json(path: Path, value: object) -> tuple[int, str]:
    encoded = json.dumps(value, sort_keys=True, indent=2).encode() + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "wb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    return len(encoded), sha(encoded)


def main() -> None:
    if OUT.exists() or OUT.is_symlink():
        raise SystemExit("V23_OUTPUT_ALREADY_EXISTS")
    parent_raw = PARENT_MANIFEST.read_bytes()
    if sha(parent_raw) != PARENT_MANIFEST_SHA256:
        raise SystemExit("V22_PARENT_MANIFEST_PIN_MISMATCH")
    parent = json.loads(parent_raw)
    rows = parent.get("files")
    if not isinstance(rows, list) or len(rows) != 12:
        raise SystemExit("V22_PARENT_FILE_COUNT")
    row_paths = [row.get("path") for row in rows if isinstance(row, dict)]
    if len(row_paths) != 12 or len(set(row_paths)) != 12 or set(row_paths) != {
        "python/campaign.py",
        "python/controller.py",
        "python/current_generation_archive_auditor.py",
        "python/current_native_qualification_transition.py",
        "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
        "python/readiness_budget_epoch_admission.py",
        "python/readiness_cell_cap_extension.py",
        "python/runtime99_controller_bridge.py",
        "python/runtime99_readiness_continuity.py",
        "tests/test_readiness_budget_epoch_admission.py",
        "tests/test_readiness_budget_epoch_policy.py",
        "tests/test_runtime99_controller_bridge.py",
    }:
        raise SystemExit("V22_PARENT_PATH_SET_MISMATCH")
    OUT.mkdir(parents=True)
    stage = OUT / "staged"
    for row in rows:
        rel = row["path"]
        source = ROOT / rel
        if source.is_symlink() or not source.is_file():
            raise SystemExit("LIVE_SOURCE_INVALID:" + rel)
        body = source.read_bytes()
        mode = stat.S_IMODE(source.stat().st_mode)
        body_sha = sha(body)
        if rel in CHANGED:
            prior = (row["staged_bytes"], row["staged_sha256"])
            if prior == (len(body), body_sha):
                raise SystemExit("EXPECTED_SUCCESSOR_NOT_INSTALLED:" + rel)
            if rel in REQUIRED_SUCCESSOR_PINS:
                expected_bytes, expected_sha = REQUIRED_SUCCESSOR_PINS[rel]
                if body_sha != expected_sha or (expected_bytes is not None and len(body) != expected_bytes):
                    raise SystemExit("SUCCESSOR_PIN_MISMATCH:" + rel)
        elif (len(body) != row["staged_bytes"] or body_sha != row["staged_sha256"]
              or mode != row["staged_mode"]):
            raise SystemExit("UNEXPECTED_NON_TARGET_CHANGE:" + rel)
        target = stage / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        target.chmod(mode)
        if rel in CHANGED:
            row["staged_bytes"] = len(body)
            row["staged_mode"] = mode
            row["staged_sha256"] = body_sha
    # Parent and authorization fields are inherited byte-for-byte in meaning.
    # These selector/authority fields are retained unchanged from the parent.
    expected_fields = json.loads(parent_raw)
    for field in ("schema", "status", "parent_freeze_sha256",
                  "scientific_qualification_reuse", "campaign_admission",
                  "deployment_authorized"):
        if parent.get(field) != expected_fields.get(field):
            raise SystemExit("PARENT_FIELD_CHANGED:" + field)
    manifest_path = OUT / "staged-manifest-v23.json"
    manifest_size, manifest_sha = atomic_exclusive_json(manifest_path, parent)
    manifest_ref = {"path": MANIFEST_REL, "bytes": manifest_size, "sha256": manifest_sha}

    # Load the installed live gate and run only its read-only staged-source
    # preflight.  The raw result is written unannotated; metadata is separate.
    import sys
    sys.path.insert(0, str(ROOT / "python"))
    gate_path = ROOT / "python/current_native_qualification_transition.py"
    spec = importlib.util.spec_from_file_location("runtime99_v22_readonly_gate", gate_path)
    if spec is None or spec.loader is None:
        raise SystemExit("GATE_IMPORT_FAILED")
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    allocation = json.loads((ROOT / "config/telemetry-allocation-contract-v2.json").read_bytes())
    result = gate.preflight_runtime99_controller_successor(ROOT, allocation, manifest_ref)
    raw_size, raw_sha = atomic_exclusive_json(OUT / "preflight-raw-v1.json", result)
    metadata = {
        "schema": "runtime99-controller-v23-preflight-metadata-v1",
        "status": "READ_ONLY_PREFLIGHT_RESULT_RECORDED_NOT_REVIEWED_NOT_FROZEN",
        "candidate_manifest_ref": manifest_ref,
        "raw_preflight_ref": {"path": RAW_REL, "bytes": raw_size, "sha256": raw_sha},
        "changed_paths": sorted(CHANGED),
        "unchanged_paths": sorted(set(row_paths) - CHANGED),
        "preflight_status": result.get("status"),
        "campaign_admission": result.get("campaign_admission"),
        "deployment_authorized": result.get("deployment_authorized"),
        "query_invoked": False,
    }
    meta_size, meta_sha = atomic_exclusive_json(OUT / "preflight-metadata-v1.json", metadata)
    print(json.dumps({
        "status": metadata["status"],
        "candidate_manifest_ref": manifest_ref,
        "raw_preflight_ref": metadata["raw_preflight_ref"],
        "metadata_ref": {"path": META_REL, "bytes": meta_size, "sha256": meta_sha},
        "changed_paths": metadata["changed_paths"],
        "unchanged_path_count": len(metadata["unchanged_paths"]),
        "preflight_status": metadata["preflight_status"],
        "campaign_admission": False,
        "deployment_authorized": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
