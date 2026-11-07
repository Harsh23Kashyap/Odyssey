#!/usr/bin/env python3
"""Version the exact v2 preservation inventory with GET-verifier totals."""
import hashlib
import json
import os
import pathlib
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
PARENT_REL = "Q/historical-inactive-artifact-preservation-v2/inventory-v2.json"
PARENT_SHA = "751278a95afacc55ed44170d3741977e86689c3d610d5b7af43a73367461c60b"
OUT_REL = "Q/historical-inactive-artifact-preservation-v3/inventory-v3.json"


def main() -> None:
    parent_raw = (CAP / PARENT_REL).read_bytes()
    if hashlib.sha256(parent_raw).hexdigest() != PARENT_SHA:
        raise RuntimeError("PARENT_INVENTORY_HASH_MISMATCH")
    doc = json.loads(parent_raw)
    if len(doc.get("members", [])) != 186 or doc.get("size_estimate", {}).get("logical_bytes") != 3011223351:
        raise RuntimeError("PARENT_INVENTORY_SCOPE_MISMATCH")
    if sum(1 for row in doc["members"] if row.get("release_eligible") is True) != 137:
        raise RuntimeError("PARENT_RELEASE_SCOPE_MISMATCH")
    if sum(1 for row in doc["members"] if row.get("release_eligible") is False) != 49:
        raise RuntimeError("PARENT_HISTORY_SCOPE_MISMATCH")
    doc["schema_version"] = "historical-inactive-build-artifact-preservation-plan-v3"
    doc["parent_inventory_ref"] = {"path": PARENT_REL, "bytes": len(parent_raw), "sha256": PARENT_SHA}
    doc["created_v3_utc"] = datetime.now(timezone.utc).isoformat()
    doc["member_count"] = len(doc["members"])
    doc["logical_bytes"] = doc["size_estimate"]["logical_bytes"]
    doc["max_raw_archive_bytes"] = 4 * 1024**3
    doc["max_compressed_archive_bytes"] = 2 * 1024**3
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    out = CAP / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with tmp.open("xb") as f:
        view = memoryview(raw)
        while view:
            n = f.write(view)
            if n is None or n <= 0:
                raise OSError("SHORT_WRITE")
            view = view[n:]
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, out)
    dfd = os.open(out.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"path": OUT_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                      "members": doc["member_count"], "logical_bytes": doc["logical_bytes"],
                      "status": doc["status"], "upload_performed": False, "local_removal_performed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
