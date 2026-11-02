"""Fresh full-range SHA-256 verification of canonical SF1 lineitem in S3.

This is a qualification-only path. It stores no archive/data file and does not
delete local fixture copies. The result is explicitly a complete range proof,
not a single full-object GET proof.
"""
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

from botocore.config import Config
import boto3

ROOT = Path.cwd().resolve()
OUT = ROOT / "evidence/qualification/canonical-fixture-cache-preservation-v1"
POLICY_PATH = OUT / "source-policy.json"


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write(name, value):
    path = OUT / name
    with path.open("x") as f:
        json.dump(value, f, indent=2, sort_keys=True, default=str)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(OUT, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def head_identity(response):
    return {
        key: response.get(key)
        for key in ("ContentLength", "ETag", "VersionId", "LastModified", "Metadata",
                    "ChecksumType", "ChecksumCRC32", "ChecksumCRC32C", "ChecksumSHA256")
    }


policy = json.loads(POLICY_PATH.read_bytes())
reader_dir = ROOT / "evidence/qualification/ranged-archive-readback-v1"
reader_path = ROOT / policy["range_reader_path"]
assert sha_file(reader_path) == policy["range_reader_sha256"]
assert not (OUT / "remote-proof.json").exists()

manifest_path = ROOT / policy["dataset_manifest_path"]
manifest_raw = manifest_path.read_bytes()
assert hashlib.sha256(manifest_raw).hexdigest() == policy["dataset_manifest_sha256"]
manifest = json.loads(manifest_raw)
matches = [row for row in manifest["files"]
           if row["scale_factor"] == policy["scale_factor"] and row["table"] == policy["table"]]
assert len(matches) == 1
item = matches[0]
assert (item["size_bytes"], item["sha256"], item["local_path"], item["s3_key"]) == (
    policy["expected_bytes"], policy["expected_sha256"],
    policy["expected_source_local_path"], "sf1/lineitem.parquet")

remote_path = ROOT / "evidence/inputs/remote-full.json"
remote_raw = remote_path.read_bytes()
remote = json.loads(remote_raw)
remote_rows = [row for row in remote["files"]
               if row["scale_factor"] == policy["scale_factor"] and row["table"] == policy["table"]]
assert len(remote_rows) == 1
prior = remote_rows[0]
assert (prior["bucket"], prior["key"], prior["bytes"], prior["expected_sha256"],
        prior["manifest_sha256"], prior["version_id"], prior["version_state"]) == (
    policy["expected_bucket"], policy["expected_key"], policy["expected_bytes"],
    policy["expected_sha256"], policy["dataset_manifest_sha256"],
    policy["expected_version_id"], policy["expected_version_state"])
expected_etag = prior["etag"]
assert isinstance(expected_etag, str) and expected_etag

campaign = json.loads((ROOT / "config/campaign.json").read_bytes())
assert campaign["aws"]["bucket"] == policy["expected_bucket"]
region = campaign["aws"]["region"]
session = boto3.Session(profile_name=campaign["aws"]["profile"], region_name=region)
config = Config(connect_timeout=10, read_timeout=90,
                retries={"total_max_attempts": 1}, max_pool_connections=policy["workers"])
sts = session.client("sts", config=config).get_caller_identity()
assert sts["Account"] == "356764711652"
client = session.client("s3", config=config)

sys.path.insert(0, str(reader_dir))
from reader import OrderedRangeReader, validate_head_response  # noqa: E402

assert not (OUT / "intent.json").exists()
args = {"Bucket": policy["expected_bucket"], "Key": policy["expected_key"],
        "ExpectedBucketOwner": sts["Account"], "IfMatch": expected_etag}
if policy["expected_version_id"] is not None:
    args["VersionId"] = policy["expected_version_id"]

started = time.monotonic()
before = client.head_object(**args)
head_before = validate_head_response(
    before, bucket=policy["expected_bucket"], key=policy["expected_key"],
    owner=sts["Account"], expected_bytes=policy["expected_bytes"],
    expected_etag=expected_etag, version_id=policy["expected_version_id"])
write("intent.json", {
    "status": "STARTED_FRESH_CANONICAL_INPUT_RANGE_SHA_VERIFICATION",
    "bucket": policy["expected_bucket"], "key": policy["expected_key"],
    "expected_bytes": policy["expected_bytes"], "expected_sha256": policy["expected_sha256"],
    "dataset_manifest_sha256": policy["dataset_manifest_sha256"],
    "historical_remote_full_sha256": hashlib.sha256(remote_raw).hexdigest(),
    "expected_etag": expected_etag, "version_id": policy["expected_version_id"],
    "head_before": head_identity(before), "head_before_request": head_before,
    "workers": policy["workers"], "range_bytes": policy["range_bytes"],
    "range_reader_sha256": policy["range_reader_sha256"],
    "single_full_get": False, "local_files_written": False, "deleted": False,
})

reader = OrderedRangeReader(
    client, policy["expected_bucket"], policy["expected_key"], sts["Account"],
    policy["expected_bytes"], expected_etag,
    version_id=policy["expected_version_id"], workers=policy["workers"],
    range_bytes=policy["range_bytes"],
)
digest = hashlib.sha256()
count = 0
next_report = 16 * 1024**2
try:
    while True:
        block = reader.read(1024 * 1024)
        if not block:
            break
        count += len(block)
        if count > policy["expected_bytes"]:
            raise ValueError("RANGE_STREAM_OVERFLOW")
        digest.update(block)
        if count >= next_report:
            with (OUT / "progress.jsonl").open("a") as f:
                f.write(json.dumps({"bytes": count, "elapsed_seconds": time.monotonic() - started}) + "\n")
                f.flush()
                os.fsync(f.fileno())
            next_report = count + 16 * 1024**2
    range_proof = reader.proof()
    if count != policy["expected_bytes"] or digest.hexdigest() != policy["expected_sha256"]:
        raise ValueError("CANONICAL_INPUT_RANGE_SHA_MISMATCH")
    after = client.head_object(**args)
    head_after = validate_head_response(
        after, bucket=policy["expected_bucket"], key=policy["expected_key"],
        owner=sts["Account"], expected_bytes=policy["expected_bytes"],
        expected_etag=expected_etag, version_id=policy["expected_version_id"])
    if head_identity(after) != head_identity(before):
        raise ValueError("CANONICAL_INPUT_HEAD_CHANGED_DURING_RANGE_READ")
    if (range_proof["status"] != "RANGE_GET_OBJECT_COMPLETE_NOT_SINGLE_FULL_GET"
            or range_proof["completed_bytes"] != count
            or range_proof["completed_range_count"] != range_proof["range_count"]
            or range_proof["eof_observed"] is not True):
        raise ValueError("RANGE_ACCOUNTING_INCOMPLETE")
    write("range-accounting.json", range_proof)
    write("remote-proof.json", {
        "status": "FRESH_CANONICAL_INPUT_RANGE_SHA256_VERIFIED_NOT_SINGLE_FULL_GET",
        "bucket": policy["expected_bucket"], "key": policy["expected_key"],
        "bytes": count, "sha256": digest.hexdigest(), "etag": expected_etag,
        "version_id": policy["expected_version_id"],
        "dataset_manifest_sha256": policy["dataset_manifest_sha256"],
        "historical_remote_full_sha256": hashlib.sha256(remote_raw).hexdigest(),
        "head_before": head_before, "head_before_identity": head_identity(before),
        "head_after": head_after, "head_after_identity": head_identity(after),
        "range_count": range_proof["range_count"],
        "single_full_get": False, "local_files_written": False, "deleted": False,
        "elapsed_seconds": time.monotonic() - started,
    })
    print("FRESH_CANONICAL_INPUT_RANGE_SHA256_VERIFIED_NOT_SINGLE_FULL_GET", count, digest.hexdigest())
except BaseException as exc:
    write("failed.json", {
        "status": "FAILED_FRESH_CANONICAL_INPUT_RANGE_SHA_VERIFICATION",
        "error_type": type(exc).__name__, "message": str(exc),
        "bytes_consumed": count, "local_files_written": False, "deleted": False,
    })
    raise
finally:
    reader.close()
