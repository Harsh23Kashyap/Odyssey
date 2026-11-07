#!/usr/bin/env python3
"""Count compression for the new 243-member delta only, using the uploader encoder."""
import hashlib
import importlib.util
import json
import pathlib

CAP = pathlib.Path(__file__).resolve().parents[2]
INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v2.json"
INVENTORY_SHA = "d43761fb070581cc0c7617900d8f2950d3131109e5a97671dec96422e36fadb6"
UPLOADER_REL = "Q/historical-inactive-artifact-preservation-v3/stream_preserve_inactive_artifacts_v2.py"
UPLOADER_SHA = "4cef5dbe0cfb4b2525e882ff2aec8ca85416b8efcdbffa31def243b28ae0513d"
BASE_ARCHIVE_BYTES = 1487587630


def main() -> None:
    inv_raw = (CAP / INVENTORY_REL).read_bytes()
    if hashlib.sha256(inv_raw).hexdigest() != INVENTORY_SHA:
        raise RuntimeError("ADDITIONAL_INVENTORY_SHA_MISMATCH")
    inventory = json.loads(inv_raw)
    source = (CAP / UPLOADER_REL).read_bytes()
    if hashlib.sha256(source).hexdigest() != UPLOADER_SHA:
        raise RuntimeError("UPLOADER_SHA_MISMATCH")
    spec = importlib.util.spec_from_file_location("inactive_artifact_delta_streamer", CAP / UPLOADER_REL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    manifest = {"schema_version": "additional-roots-delta-compression-probe-v2",
                "member_count": len(inventory["members"]), "logical_bytes": inventory["logical_bytes"],
                "members": inventory["members"]}
    sink = mod.CountingSink(mod.MAX_ARCHIVE_BYTES)
    mod.stream_tar(manifest, sink)
    total_estimate = BASE_ARCHIVE_BYTES + sink.total + 128 * 1024
    print(json.dumps({"status": "ADDITIONAL_DELTA_EXACT_ENCODING_COUNTED_NO_ARCHIVE_NO_UPLOAD",
                      "inventory_ref": {"path": INVENTORY_REL, "bytes": len(inv_raw), "sha256": INVENTORY_SHA},
                      "uploader_ref": {"path": UPLOADER_REL, "bytes": len(source), "sha256": UPLOADER_SHA},
                      "additional_members": len(inventory["members"]),
                      "additional_raw_bytes": inventory["logical_bytes"],
                      "additional_compressed_bytes": sink.total,
                      "additional_compressed_sha256": sink.sha.hexdigest(),
                      "existing_exact_compressed_bytes": BASE_ARCHIVE_BYTES,
                      "combined_additive_estimate_with_128k_metadata_allowance": total_estimate,
                      "max_compressed_bytes": mod.MAX_ARCHIVE_BYTES,
                      "combined_estimate_within_limit": total_estimate <= mod.MAX_ARCHIVE_BYTES,
                      "archive_written": False, "upload_performed": False,
                      "local_removal_performed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
