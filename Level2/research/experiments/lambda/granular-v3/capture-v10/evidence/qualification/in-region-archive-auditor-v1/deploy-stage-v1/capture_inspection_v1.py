"""Save fresh published-version and full-GET package evidence after creation."""
import hashlib
import json
from pathlib import Path
import time

import deploy_auditor


def main():
    output = Path(__file__).resolve().parent / "aws-deployment-v1/verified-inspection.json"
    if output.exists():
        raise ValueError("INSPECTION_ALREADY_RECORDED")
    spec = deploy_auditor.load_package()
    result = deploy_auditor.inspect(spec)
    published = result.get("function", {}).get("published_version_1", {})
    if published.get("state") != "Active" or result["s3_package"]["state"] != "VERIFIED":
        raise ValueError("DEPLOYMENT_NOT_ACTIVE_AND_VERIFIED")
    result["observed_utc_ns"] = time.time_ns()
    result["review_receipt_sha256"] = hashlib.sha256(
        (output.parent.parent / "root-review-deployment-v1.json").read_bytes()).hexdigest()
    raw = json.dumps(result, sort_keys=True, indent=2).encode() + b"\n"
    with output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps({"path": str(output), "sha256": hashlib.sha256(raw).hexdigest(),
                      "state": "Active", "mutations": 0, "lambda_invocations": 0}))


if __name__ == "__main__":
    main()
