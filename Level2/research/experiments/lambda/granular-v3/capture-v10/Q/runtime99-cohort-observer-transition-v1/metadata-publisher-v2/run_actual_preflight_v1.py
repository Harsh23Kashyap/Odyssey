from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "python"))
PUBLISHER_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py"
MANIFEST_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/actual-input-refs-v1.json"
OUTPUT = HERE / "actual-publication-preflight-result-v1.json"

publisher_path = ROOT / PUBLISHER_REL
spec = importlib.util.spec_from_file_location("runtime99_rekey_v8_actual_preflight", publisher_path)
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)
manifest_ref, _ = publisher.file_ref(ROOT, MANIFEST_REL, 128 * 1024)
prepared = publisher.verify_candidate(ROOT, MANIFEST_REL, manifest_ref["sha256"])
assert prepared["status"] == "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED"
for field in ("campaign_admission", "deployment_authorized", "generation_index_created",
              "dispatch_authorized", "query_invoked", "reserve_opened", "fresh_native_build_performed"):
    assert prepared[field] is False, field

def ref(path: Path) -> dict:
    data = path.read_bytes()
    return {"path": path.relative_to(ROOT).as_posix(), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}

report = {
    "schema": "runtime99-build-rekey-v8-actual-readonly-preflight-result-v1",
    "status": prepared["status"],
    "publication_performed": False,
    "input_manifest_ref": manifest_ref,
    "publisher_ref": ref(publisher_path),
    "historical_replay_helper_ref": ref(HERE / "historical_predecessor_replay_v1.py"),
    "v7_publisher_preimage_ref": ref(ROOT / "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_build_rekey_v7_candidate.py"),
    "preflight_result": prepared,
    "aws_calls": 0,
    "lambda_calls": 0,
    "query_invoked": False,
    "reserve_access": False,
    "canonical_mutation": False,
}
raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
with OUTPUT.open("xb") as stream:
    stream.write(raw)
    stream.flush()
    os.fsync(stream.fileno())
descriptor = os.open(OUTPUT.parent, os.O_RDONLY)
os.fsync(descriptor)
os.close(descriptor)
print(json.dumps({"path": OUTPUT.relative_to(ROOT).as_posix(), "bytes": len(raw),
                  "sha256": hashlib.sha256(raw).hexdigest(), "status": prepared["status"]}, sort_keys=True))
