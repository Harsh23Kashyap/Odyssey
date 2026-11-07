#!/usr/bin/env python3
"""Combine the verified base inventory and bounded 242-member cache delta."""
import hashlib
import json
import os
import pathlib
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
BASE_REL = "Q/historical-inactive-artifact-preservation-v3/inventory-v3.json"
BASE_SHA = "55ee29933588a0ba54fb36248f64d58704dc55e7656aef68913a2d27fd28fe57"
DELTA_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v2.json"
DELTA_SHA = "d43761fb070581cc0c7617900d8f2950d3131109e5a97671dec96422e36fadb6"
COUNT_REL = "evidence/actions/7242b81774014a2688ef26b57940b0ca/command.stdout.log"
COUNT_SHA = "af1ac7a3360be177add44c5cfc43aa9b43b147be3d4fe2f961ac862f7eacae53"
OUT_REL = "Q/historical-inactive-artifact-preservation-v4/inventory-v4.json"
BASE_COMPRESSED = 1487587630
DELTA_COMPRESSED = 569737396
METADATA_ALLOWANCE = 128 * 1024
MAX_RAW = 4 * 1024**3
MAX_COMPRESSED = 2 * 1024**3
EXCLUDED_LOCAL = {
    "path": "evidence/build/full-bootstrap-x86-v5/full-bootstrap-x86-v5.tar.gz",
    "bytes": 97060147,
    "sha256": "c21961eeb693e5984d90a92b648df2cc13ec9187cd6c451de8e3bb92fc243c1b",
}


def read_pinned(rel: str, expected: str) -> tuple[dict, bytes]:
    raw = (CAP / rel).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError(f"PIN_MISMATCH:{rel}")
    return json.loads(raw), raw


def main() -> None:
    base, base_raw = read_pinned(BASE_REL, BASE_SHA)
    delta, delta_raw = read_pinned(DELTA_REL, DELTA_SHA)
    count_raw = (CAP / COUNT_REL).read_bytes()
    if COUNT_SHA and hashlib.sha256(count_raw).hexdigest() != COUNT_SHA:
        raise RuntimeError("COMPRESSION_COUNT_RECEIPT_DRIFT")
    count = json.loads(count_raw)
    if (count.get("inventory_ref") != {"path": DELTA_REL, "bytes": len(delta_raw), "sha256": DELTA_SHA}
            or count.get("additional_compressed_bytes") != DELTA_COMPRESSED
            or count.get("existing_exact_compressed_bytes") != BASE_COMPRESSED
            or count.get("combined_estimate_within_limit") is not True):
        raise RuntimeError("DELTA_COMPRESSION_COUNT_BINDING_MISMATCH")
    base_members = base["members"]
    delta_members = delta["members"]
    if len(base_members) != 186 or len(delta_members) != 242:
        raise RuntimeError("INPUT_MEMBER_COUNT_MISMATCH")
    by_path = {r["path"]: dict(r) for r in base_members}
    if len(by_path) != len(base_members):
        raise RuntimeError("DUPLICATE_BASE_PATH")
    for row in delta_members:
        if row["path"] in by_path:
            raise RuntimeError(f"DUPLICATE_PATH:{row['path']}")
        by_path[row["path"]] = dict(row)
    members = [by_path[p] for p in sorted(by_path)]
    if len(members) != 428:
        raise RuntimeError("FINAL_MEMBER_COUNT_MISMATCH")
    excluded_rows = [r for r in delta.get("excluded_and_retained_local", []) if r.get("path") == EXCLUDED_LOCAL["path"]]
    if len(excluded_rows) != 1 or any(excluded_rows[0].get(k) != v for k, v in EXCLUDED_LOCAL.items()):
        raise RuntimeError("V5_LOCAL_RETENTION_RECORD_MISMATCH")
    if any(r["path"] == EXCLUDED_LOCAL["path"] for r in members):
        raise RuntimeError("V5_ARCHIVE_MUST_REMAIN_LOCAL")
    if sum(r["bytes"] for r in members) != 3760822162:
        raise RuntimeError("FINAL_LOGICAL_BYTES_MISMATCH")
    release = [r for r in members if r.get("release_eligible") is True]
    context = [r for r in members if r.get("release_eligible") is False]
    if len(release) != 152 or len(context) != 276:
        raise RuntimeError("FINAL_RETENTION_CLASS_COUNTS_MISMATCH")
    estimate = BASE_COMPRESSED + DELTA_COMPRESSED + METADATA_ALLOWANCE
    if estimate > MAX_COMPRESSED:
        raise RuntimeError("COMPRESSED_ESTIMATE_EXCEEDS_FIXED_LIMIT")
    doc = {
        "schema_version": "historical-inactive-build-artifact-preservation-plan-v4",
        "status": "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "parent_inventory_refs": [
            {"path": BASE_REL, "bytes": len(base_raw), "sha256": BASE_SHA},
            {"path": DELTA_REL, "bytes": len(delta_raw), "sha256": DELTA_SHA},
            {"path": COUNT_REL, "bytes": len(count_raw), "sha256": hashlib.sha256(count_raw).hexdigest()},
        ],
        "current_strict_result_ref": base["current_strict_result_ref"],
        "source_inventory_ref": base["source_inventory_ref"],
        "current_w_and_runtime99_protected_overlap": False,
        "current_build_manifest_ref": base["current_build_manifest_ref"],
        "immutable_c0_build_snapshot_ref": base["immutable_c0_build_snapshot_ref"],
        "current_runtime99_index_ref": base["current_runtime99_index_ref"],
        "current_native_artifact_paths": base["current_native_artifact_paths"],
        "immutable_c0_native_artifact_paths": base["immutable_c0_native_artifact_paths"],
        "current_native_artifact_refs": base["current_native_artifact_refs"],
        "current_w_protected_prefixes": base["current_w_protected_prefixes"],
        "current_strict_proof_ref_count": base["current_strict_proof_ref_count"],
        "current_strict_proof_exact_path_overlap_count": 0,
        "current_w_protected_exact_path_overlap_count": 0,
        "current_runtime99_index_exact_path_overlap_count": 0,
        "current_native_build_exact_path_overlap_count": 0,
        "immutable_c0_native_build_exact_path_overlap_count": 0,
        "member_count": len(members),
        "logical_bytes": sum(r["bytes"] for r in members),
        "release_eligible_body_count": len(release),
        "release_eligible_body_bytes": sum(r["bytes"] for r in release),
        "context_member_count": len(context),
        "members": members,
        "excluded_and_retained_locally": [EXCLUDED_LOCAL],
        "scope": {
            "campaign_admission": False, "deployment_authorized": False,
            "dispatch_authorized": False, "query_invoked": False,
            "native_recompiled_by_archiver": False, "source_objects_included": False,
            "reserve_paths_included": False, "local_removal_performed": False,
            "current_w_and_runtime99_protected_overlap": False,
        },
        "size_estimate": {
            "method": "exact previous base stream count plus exact delta-only stream count plus fixed 128KiB metadata allowance",
            "base_exact_compressed_bytes": BASE_COMPRESSED,
            "delta_exact_compressed_bytes": DELTA_COMPRESSED,
            "metadata_allowance_bytes": METADATA_ALLOWANCE,
            "compressed_bytes_counting_sink": estimate,
            "compressed_bytes_within_2gib_limit": estimate <= MAX_COMPRESSED,
            "logical_bytes": sum(r["bytes"] for r in members),
            "max_raw_bytes": MAX_RAW,
            "max_compressed_bytes": MAX_COMPRESSED,
            "archive_written_for_estimate": False,
        },
        "max_raw_archive_bytes": MAX_RAW,
        "max_compressed_archive_bytes": MAX_COMPRESSED,
        "upload_performed": False,
        "local_removal_performed": False,
    }
    out = CAP / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    tmp = out.with_suffix(".json.tmp")
    with tmp.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, out)
    dfd = os.open(out.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"path": OUT_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                      "members": len(members), "logical_bytes": doc["logical_bytes"],
                      "release_eligible": len(release), "context": len(context),
                      "compressed_estimate": estimate, "excluded_local": EXCLUDED_LOCAL,
                      "upload_performed": False, "local_removal_performed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
