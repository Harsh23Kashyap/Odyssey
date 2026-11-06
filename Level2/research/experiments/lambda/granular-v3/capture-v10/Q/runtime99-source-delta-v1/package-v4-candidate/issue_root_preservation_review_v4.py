"""Issue the root-reviewed, exact six-object preservation scope locally."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
assert hashlib.sha256((here / "preserve_runtime99_source_package_v4_candidate.py").read_bytes()).hexdigest() == "ce8d6f9fd6569d1cd990ab04e6d7d60b0b5b1879f3aa4b3105a709db7c414a4e"
spec = importlib.util.spec_from_file_location("reviewed_uploader", here / "preserve_runtime99_source_package_v4_candidate.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.verify_local()
root = module.ROOT
paths = [module.PACKAGE_REL + "/" + module.ARCHIVE_NAME, module.MANIFEST_REL,
         module.AUDIT_REL, module.DESCRIPTOR_REL,
         module.PACKAGE_REL + "/preserve_runtime99_source_package_v4_candidate.py"]
refs = []
for path in paths:
    raw = (root / path).read_bytes()
    refs.append({"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "object_name": Path(path).name})
review = {
    "schema": "runtime99-source-package-root-s3-preservation-review-v4",
    "status": "ROOT_APPROVED_RUNTIME99_V4_SOURCE_PACKAGE_S3_PRESERVATION_ONLY",
    "campaign_id": "lambda-granular-v3-runtime99-controller-allowlist-v21", "schema_version": 4,
    "reviewed_by": "root", "reviewed_utc": datetime.now(timezone.utc).isoformat(),
    "descriptor_ref": {k: refs[3][k] for k in ("path", "bytes", "sha256")},
    "uploader_ref": {k: refs[4][k] for k in ("path", "bytes", "sha256")},
    "approved_object_refs": refs, "bucket": module.BUCKET, "account": module.ACCOUNT,
    "principal_arn": module.ARN, "profile": module.PROFILE, "region": module.REGION,
    "key_prefix": module.KEY_ROOT + "/" + module.ARCHIVE_SHA + "/", "max_objects": 6,
    "review_object_name": Path(module.REVIEW_REL).name,
    "limits": {"deadline_seconds": 300, "maximum_total_bytes": 41943040,
               "conditional_put_per_object": 1, "complete_get_per_object": 1, "sdk_total_attempts": 1},
    "evidence": {"root_local_archive_verification": "f22401e3d6c248a4993d1e32dc2bf9cb",
                 "scope": "Exact source archive and sidecars only; all originals retained"},
    "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
    "full_qualification_claim": False, "lambda_invoked": False, "reserve_access": False,
}
raw = (json.dumps(review, sort_keys=True, indent=2) + "\n").encode()
review_sha = hashlib.sha256(raw).hexdigest()
module.make_plan(raw, review_sha)
with (root / module.REVIEW_REL).open("xb") as stream:
    stream.write(raw)
print(json.dumps({"path": module.REVIEW_REL, "bytes": len(raw), "sha256": review_sha}))
