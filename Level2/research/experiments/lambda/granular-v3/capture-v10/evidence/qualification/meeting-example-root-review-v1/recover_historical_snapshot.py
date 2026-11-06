"""Recover one checksum-pinned historical pre-execution object; never invoke Lambda."""
import hashlib
import itertools
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY = "pre-execution/lambda-model-v2/confirmation/Q3-sf10-m6144-n2/821a8229-885e-4026-9ca1-37704dd7cf89.json"
EXPECTED = "6a608ed81927cf22a5153ab84c505140a789e14b1acffb80db4a865944fa0644"
LEDGER_SHA = "92c4f721fdcf60c615a8b0fc566bea5c1ac4c8c501f9d11506b9cc8c29ce477b"
LINE_SHA = "21a44cd6f0437b3d15bef67dab0e28069f6edc30a6dd86025cead489b6d8525c"
CAP = 8 * 1024 * 1024


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for part in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(part)
    return h.hexdigest()


def main():
    import boto3
    from botocore.config import Config
    ledger = ROOT / "evidence/historical-import/v2/raw/confirmation.jsonl"
    if ledger.is_symlink() or sha_file(ledger) != LEDGER_SHA:
        raise ValueError("HISTORICAL_LEDGER_IDENTITY")
    with ledger.open("rb") as handle:
        line = next(itertools.islice(handle, 25, 26))
    if hashlib.sha256(line).hexdigest() != LINE_SHA:
        raise ValueError("HISTORICAL_RECORD_IDENTITY")
    observation = json.loads(line)["observation"]
    payload = observation["payload"]
    if (payload["pre_execution_key"] != KEY or payload["pre_execution_sha256"] != EXPECTED
            or observation["campaign_id"] != "lambda-model-v2"):
        raise ValueError("HISTORICAL_PREEXECUTION_REFERENCE")
    target = HERE / "historical-q3-sf10-preexecution.json"
    receipt = HERE / "historical-q3-sf10-preexecution-recovery.json"
    if target.exists() or receipt.exists():
        raise FileExistsError("RECOVERY_OUTPUT_EXISTS")
    session = boto3.Session(profile_name="edinburgh-shyam", region_name="us-west-1")
    config = Config(connect_timeout=5, read_timeout=30, retries={"total_max_attempts": 1})
    identity = session.client("sts", config=config).get_caller_identity()
    if (identity["Account"] != "356764711652" or
            identity["Arn"] != "arn:aws:iam::356764711652:user/harsh"):
        raise ValueError("AWS_PRINCIPAL_MISMATCH")
    response = session.client("s3", config=config).get_object(Bucket=BUCKET, Key=KEY)
    body = response["Body"]
    try:
        if response["ContentLength"] > CAP:
            raise ValueError("SNAPSHOT_SIZE_CAP")
        raw = body.read(CAP + 1)
    finally:
        body.close()
    actual = hashlib.sha256(raw).hexdigest()
    if len(raw) != response["ContentLength"] or len(raw) > CAP or actual != EXPECTED:
        raise ValueError("FULL_SNAPSHOT_IDENTITY")
    document = json.loads(raw)
    if not isinstance(document, dict):
        raise ValueError("SNAPSHOT_OBJECT_REQUIRED")
    with target.open("xb") as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    proof = {
        "schema": "granular-v3-historical-preexecution-recovery-v1",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "historical_campaign_id": "lambda-model-v2",
        "status": "EXACT_HISTORICAL_PREEXECUTION_BYTES_RECOVERED_NOT_CURRENT_CAMPAIGN_ADMISSION",
        "bucket": BUCKET, "key": KEY, "bytes": len(raw), "sha256": actual,
        "etag": response.get("ETag"), "version_id": response.get("VersionId"),
        "get_request_id": response["ResponseMetadata"]["RequestId"],
        "source_ledger_sha256": LEDGER_SHA, "source_line": 26, "source_line_sha256": LINE_SHA,
        "snapshot_path": str(target.relative_to(ROOT)),
        "lambda_invoked": False, "reserve_access": False, "model_fit": False,
    }
    with receipt.open("x") as handle:
        json.dump(proof, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps({"status": proof["status"], "bytes": len(raw), "sha256": actual,
                      "receipt": str(receipt.relative_to(ROOT)), "lambda_invoked": False}))


if __name__ == "__main__":
    main()
