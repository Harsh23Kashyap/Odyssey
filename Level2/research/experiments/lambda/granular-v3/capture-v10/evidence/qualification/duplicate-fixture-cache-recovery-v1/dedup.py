"""Preserve exact old fixture bodies remotely before removing duplicate cache copies."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
BUCKET = "harsh-lambda-full-v1-356764711652"
CURRENT_WORKER_SHA = "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"
sys.path.insert(0, str(ROOT / "python"))
from actions import campaign_lock


def sha_file(path):
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for data in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def source_ref(path):
    path = Path(path)
    relative = path.relative_to(ROOT)
    current = ROOT
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("SYMLINK_SOURCE")
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError("SOURCE_NOT_INDEPENDENT_REGULAR_FILE")
    digest = sha_file(path)
    after = path.stat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns", "st_mode", "st_nlink")
    if any(getattr(before, field) != getattr(after, field) for field in fields):
        raise ValueError("SOURCE_CHANGED_DURING_HASH")
    if digest == CURRENT_WORKER_SHA:
        raise ValueError("CURRENT_WORKER_EXCLUDED")
    return {"path": str(relative), "bytes": after.st_size, "sha256": digest,
            "mode": stat.S_IMODE(after.st_mode), "device": after.st_dev,
            "inode": after.st_ino, "mtime_ns": after.st_mtime_ns,
            "ctime_ns": after.st_ctime_ns, "nlink": after.st_nlink}


def save_new(path, value):
    with path.open("x") as handle:
        json.dump(value, handle, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())


def free_bytes():
    info = os.statvfs(ROOT)
    return info.f_bavail * info.f_frsize


def prepare():
    candidates = []
    for base, directories, names in os.walk(ROOT / "evidence/qualification"):
        directories[:] = [name for name in directories if name not in ("reserve", "sealed-reserve", "sealed", "__pycache__")]
        if "bootstrap" in names:
            path = Path(base) / "bootstrap"
            if not path.is_symlink() and path.stat().st_size in (86285416, 86268696):
                candidates.append(path)
    prefix = ROOT / "evidence/qualification/platform-group-allocation-v1"
    for relative in ("worker-fixtures/q9-001", "worker-fixtures/q3-004",
                     "helper-small-arena-v1/query-fixtures-002/q9", "helper-small-arena-v1/query-fixtures-002/q3",
                     "checksum-requalification-v1/query-fixtures-001/q9", "checksum-requalification-v1/query-fixtures-001/q3"):
        candidates.append(prefix / relative / "fixture/input/docker-image.tar")
    groups = {}
    for path in sorted(candidates):
        row = source_ref(path)
        groups.setdefault((row["sha256"], row["mode"]), []).append(row)
    selected = [{"sha256": sha, "mode": mode, "retained": rows[0], "aliases": rows[1:]}
                for (sha, mode), rows in sorted(groups.items()) if len(rows) > 1]
    if not selected or len(candidates) > 50:
        raise ValueError("UNEXPECTED_CANDIDATE_SCOPE")
    plan = {"schema": "granular-v3-lossless-fixture-cache-dedup-v1",
            "campaign_id": "lambda-granular-v3-capture-r10", "status": "PREPARED_NOT_EXECUTED",
            "groups": selected, "logical_reclaim_bytes": sum(row["bytes"] for group in selected for row in group["aliases"]),
            "free_before_bytes": free_bytes(), "unique_bytes_must_be_retained": True,
            "all_bodies_require_full_s3_get_before_unlink": True, "lambda_invoked": False}
    save_new(HERE / "plan.json", plan)
    print(json.dumps({"status": plan["status"], "groups": len(selected),
                      "aliases": sum(len(group["aliases"]) for group in selected),
                      "logical_reclaim_bytes": plan["logical_reclaim_bytes"],
                      "plan_sha256": sha_file(HERE / "plan.json")}))


def execute(expected):
    import boto3
    from botocore.config import Config
    path = HERE / "plan.json"
    if sha_file(path) != expected:
        raise ValueError("PLAN_PIN")
    plan = json.loads(path.read_text())
    review = json.loads((HERE / "root-review.json").read_text())
    if review != {"status": "ROOT_REVIEWED_EXACT_LOSSLESS_CACHE_DEDUP", "plan_sha256": expected,
                  "remote_full_get_required": True, "unique_bytes_retained": True}:
        raise ValueError("ROOT_REVIEW_REQUIRED")
    if (HERE / "unlink-intent.json").exists() or (HERE / "result.json").exists():
        raise ValueError("EXPLICIT_RECONCILIATION_REQUIRED")
    with campaign_lock(ROOT):
        for group in plan["groups"]:
            for row in [group["retained"], *group["aliases"]]:
                if source_ref(ROOT / row["path"]) != row:
                    raise ValueError("SOURCE_DRIFT")
        session = boto3.Session(profile_name="edinburgh-shyam", region_name="us-west-1")
        config = Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1})
        who = session.client("sts", config=config).get_caller_identity()
        if who["Account"] != "356764711652" or who["Arn"] != "arn:aws:iam::356764711652:user/harsh":
            raise ValueError("AWS_IDENTITY")
        s3 = session.client("s3", config=config)
        proofs = {}
        for group in plan["groups"]:
            sha = group["sha256"]
            if sha in proofs:
                continue
            row = group["retained"]
            key = "campaigns/lambda-granular-v3-capture-r10/qualification/fixture-cache-bodies-v1/" + sha + "/body.bin"
            try:
                with (ROOT / row["path"]).open("rb") as source:
                    s3.put_object(Bucket=BUCKET, Key=key, Body=source, IfNoneMatch="*", Metadata={"sha256": sha})
            except s3.exceptions.ClientError as exc:
                if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
                    raise
            response = s3.get_object(Bucket=BUCKET, Key=key)
            h = hashlib.sha256()
            count = 0
            try:
                for part in iter(lambda: response["Body"].read(1024 * 1024), b""):
                    count += len(part)
                    if count > row["bytes"]:
                        raise ValueError("REMOTE_SIZE_CAP")
                    h.update(part)
            finally:
                response["Body"].close()
            if count != row["bytes"] or h.hexdigest() != sha:
                raise ValueError("REMOTE_BODY_IDENTITY")
            proofs[sha] = {"bucket": BUCKET, "key": key, "bytes": count, "sha256": sha,
                           "etag": response.get("ETag"), "version_id": response.get("VersionId"),
                           "get_request_id": response["ResponseMetadata"]["RequestId"]}
        save_new(HERE / "remote-body-proofs.json", proofs)
        save_new(HERE / "unlink-intent.json", {"plan_sha256": expected, "remote_proofs_sha256": sha_file(HERE / "remote-body-proofs.json"),
                                                 "free_before_bytes": free_bytes(), "status": "STARTED_BEFORE_UNLINK"})
        removed = []
        for group in plan["groups"]:
            retained = ROOT / group["retained"]["path"]
            if source_ref(retained) != group["retained"]:
                raise ValueError("RETAINED_SOURCE_DRIFT")
            for row in group["aliases"]:
                target = ROOT / row["path"]
                if source_ref(target) != row:
                    raise ValueError("ALIAS_DRIFT")
                target.unlink()
                removed.append(row["path"])
        result = {"schema": "granular-v3-lossless-cache-dedup-result-v1", "campaign_id": plan["campaign_id"],
                  "status": "DUPLICATE_ALIASES_REMOVED_UNIQUE_BODIES_RETAINED_LOCALLY_AND_FULL_GET_VERIFIED_ON_S3",
                  "removed_paths": removed, "plan_sha256": expected, "remote_proofs_sha256": sha_file(HERE / "remote-body-proofs.json"),
                  "free_after_bytes": free_bytes(), "free_floor_bytes": 48 * 1024**3,
                  "restoration": "For each alias in plan.json, copy its retained path or download its SHA-keyed remote body; verify SHA256 and size, then restore recorded mode and mtime. Do not restore by hardlink into mutable fixtures.",
                  "lambda_invoked": False}
        save_new(HERE / "result.json", result)
        print(json.dumps({key: result[key] for key in ("status", "free_after_bytes", "free_floor_bytes")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--expected-plan-sha256")
    args = parser.parse_args()
    if args.execute:
        execute(args.expected_plan_sha256)
    else:
        prepare()
