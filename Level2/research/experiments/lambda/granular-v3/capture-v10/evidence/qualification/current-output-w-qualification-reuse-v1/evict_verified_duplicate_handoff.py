"""Evict one cache duplicate backed by the fully verified raw S3 ZIP."""
from pathlib import Path
import hashlib
import json
import shutil
from datetime import datetime, timezone

here = Path(__file__).resolve().parent
root = here.parents[2]
proof_path = here / "run-42244629873/original-archive-preservation.json"
proof = json.loads(proof_path.read_bytes())
assert proof["status"] == "ORIGINAL_BUILD_RAW_ZIP_FULL_S3_READBACK_VERIFIED"
assert proof["full_get_verified"] is True
assert proof["archive_sha256"] == "2f50f3312a039ca24b9fb59a9d8353ceee9da1c385cc7c52d1032703c3706756"
folder = root / "evidence/qualification/current-output-w-hosted-v1/run-42231803352/current-output-w-build-42231803352"
descriptor = json.loads((folder / "handoff.json").read_bytes())
path = folder / "build-fixture-handoff.tar.gz"
assert path.is_file() and not path.is_symlink()
assert path.stat().st_size == 138215456
digest = hashlib.file_digest(path.open("rb"), "sha256").hexdigest()
assert digest == "1b3a5a6a59d2193fd6f13727c416f1cc37cf5df0bad84d48729a30b0eb43edcd"
assert digest in json.dumps(descriptor), "Archived build handoff descriptor must bind this member"
receipt = {
    "schema": "verified-remote-duplicate-cache-eviction-v1",
    "started_utc": datetime.now(timezone.utc).isoformat(),
    "status": "CHECKED_NOT_YET_EVICTED",
    "local_path": str(path.relative_to(root)),
    "bytes": path.stat().st_size,
    "sha256": digest,
    "remote_container": {k: proof[k] for k in ("bucket", "key", "archive_bytes", "archive_sha256", "GET_request_id")},
    "archive_member": "build-fixture-handoff.tar.gz",
    "proof_sha256": hashlib.sha256(proof_path.read_bytes()).hexdigest(),
    "free_bytes_before": shutil.disk_usage(root).free,
    "authorization": "Owner-approved raw evidence on S3 with bounded local cache",
    "evidence_deleted_from_s3": False,
}
out = here / "verified-duplicate-handoff-cache-eviction-v1.json"
with out.open("x") as handle:
    handle.write(json.dumps(receipt, indent=2) + "\n")
path.unlink()
receipt.update(status="LOCAL_DUPLICATE_EVICTED_REMOTE_RAW_ZIP_RETAINED", completed_utc=datetime.now(timezone.utc).isoformat(), free_bytes_after=shutil.disk_usage(root).free)
out.write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps(receipt, indent=2))
