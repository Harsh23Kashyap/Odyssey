#!/usr/bin/env python3
"""Inactive, exact-artifact hosted retention for one failed Phase B run."""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
DOWNLOADER = BASE / "toolchain-hosted-archive-audit-v1/hosted_audit.py"
DOWNLOADER_SHA = "0ef18331a62bb97824d5e89c643ff927b7187e13539f5e6cdfef48d9d16828d7"
TRANSPORT = BASE / "toolchain-hosted-archive-audit-v1/preserve_verified_zip.py"
TRANSPORT_SHA = "391197d9e8472469cc1ca7b4182a4602c0cfd5707c659468558725b6c6acdc34"
REPO = "Harsh23Kashyap/Odyssey"
RUN = 42070439729
ARTIFACT = 13435447109
ARTIFACT_NAME = "native54-packages-42070439729"
HEAD_SHA = "9aea357ce5c0067afe5a00aacfb66a1ccdcabd0c"
ARTIFACT_BYTES = 35681860
ARTIFACT_SHA = "9541a66c4544baf483ab425689e56c96723953ef8673e84b60a1d6a107b65821"
BUCKET = "harsh-lambda-full-v1-356764711652"
KEY = "campaigns/lambda-granular-v3-capture-r10/qualification/native-packages/run-42070439729/artifact-13435447109.zip"
OWNER = "356764711652"
MAX_ZIP = 256 * 1024**2
MAX_SELECTED = 2 * 1024**2
MAX_SELECTED_MEMBER = 512 * 1024


class Refusal(Exception):
    pass


def sha_file(path):
    h = hashlib.sha256()
    n = 0
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024**2), b""):
            n += len(block)
            if n > MAX_ZIP:
                raise Refusal("ZIP_SIZE_CAP")
            h.update(block)
    return h.hexdigest(), n


def import_pinned(name, path, digest):
    if sha_file(path)[0] != digest:
        raise Refusal("PINNED_HELPER_SHA_MISMATCH")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Refusal("PINNED_HELPER_IMPORT_FAILED")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_review(review_bytes, review_sha, runner_sha):
    if len(review_bytes) > 65536 or hashlib.sha256(review_bytes).hexdigest() != review_sha:
        raise Refusal("ROOT_REVIEW_SHA")
    row = json.loads(review_bytes)
    expected = {
        "schema": "hosted-native-package-retention-review-v1",
        "status": "ROOT_APPROVED_NATIVE_PACKAGE_RETENTION",
        "run_id": RUN,
        "artifact_id": ARTIFACT,
        "artifact_sha256": ARTIFACT_SHA,
        "artifact_bytes": ARTIFACT_BYTES,
        "head_sha": HEAD_SHA,
        "bucket": BUCKET,
        "key": KEY,
        "runner_sha256": runner_sha,
        "campaign_admission": False,
        "lambda_invoked": False,
    }
    if any(row.get(k) != v for k, v in expected.items()):
        raise Refusal("ROOT_REVIEW_BINDING")
    return row


def validate_metadata(artifact, run):
    if artifact.get("id") != ARTIFACT or artifact.get("name") != ARTIFACT_NAME:
        raise Refusal("GITHUB_ARTIFACT_IDENTITY")
    if artifact.get("size_in_bytes") != ARTIFACT_BYTES or artifact.get("digest") != "sha256:" + ARTIFACT_SHA:
        raise Refusal("GITHUB_ARTIFACT_BYTES_OR_SHA")
    if artifact.get("expired") is not False or artifact.get("workflow_run", {}).get("id") != RUN:
        raise Refusal("GITHUB_ARTIFACT_RUN_BINDING")
    if run.get("id") != RUN or run.get("status") != "completed" or run.get("conclusion") != "success" or run.get("head_sha") != HEAD_SHA:
        raise Refusal("GITHUB_RUN_BINDING")


def inspect_zip(path, output_dir):
    selected_dir = output_dir / "selected"
    selected_dir.mkdir()
    rows = []
    seen = set()
    total = 0
    with zipfile.ZipFile(path, "r") as z:
        entries = z.infolist()
        if len(entries) > 50000:
            raise Refusal("ZIP_ENTRY_COUNT_CAP")
        for index, entry in enumerate(entries):
            name = entry.filename
            p = PurePosixPath(name)
            if not name or p.is_absolute() or "\\" in name or any(part in ("", ".", "..") for part in name.rstrip("/").split("/")):
                raise Refusal("ZIP_MEMBER_PATH")
            if name in seen:
                raise Refusal("ZIP_DUPLICATE_MEMBER")
            seen.add(name)
            mode = (entry.external_attr >> 16) & 0xFFFF
            kind = mode & 0o170000
            if kind not in (0, 0o100000, 0o040000):
                raise Refusal("ZIP_SPECIAL_MEMBER")
            suffix = p.suffix.lower()
            eligible = suffix in (".json", ".log", ".txt") and not entry.is_dir()
            row = {"path": name, "compressed_bytes": entry.compress_size, "bytes": entry.file_size, "crc32": format(entry.CRC, "08x")}
            if not eligible:
                row["selection"] = "EXCLUDED_NON_TEXT"
            elif entry.file_size > MAX_SELECTED_MEMBER:
                row["selection"] = "OMITTED_MEMBER_LIMIT"
            elif total + entry.file_size > MAX_SELECTED:
                row["selection"] = "OMITTED_TOTAL_LIMIT"
            else:
                data = z.read(entry)
                if len(data) != entry.file_size:
                    raise Refusal("ZIP_SELECTED_LENGTH")
                filename = f"{index:05d}-" + re.sub(r"[^A-Za-z0-9._-]", "_", p.name)[:100]
                (selected_dir / filename).write_bytes(data)
                total += len(data)
                row.update(selection="SAVED", selected_path="selected/" + filename, sha256=hashlib.sha256(data).hexdigest())
            rows.append(row)
    return {"member_count": len(rows), "selected_bytes": total, "members": rows}


def execute(args):
    if sys.platform != "linux" or os.uname().machine != "x86_64" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise Refusal("HOSTED_LINUX_X86_ONLY")
    if not 0 < ARTIFACT_BYTES <= MAX_ZIP:
        raise Refusal("PINNED_ARTIFACT_SIZE_CAP")
    if args.temp.exists() or args.output.exists():
        raise Refusal("OUTPUT_ALREADY_EXISTS")
    runner_sha = sha_file(__file__)[0]
    review_bytes = args.review.read_bytes()
    validate_review(review_bytes, args.review_sha256, runner_sha)
    deadline = time.monotonic() + 1080
    args.temp.mkdir(parents=True)
    args.output.mkdir(parents=True)
    downloader = import_pinned("phase_b_bounded_gh", DOWNLOADER, DOWNLOADER_SHA)
    artifact_meta = args.temp / "artifact.json"
    run_meta = args.temp / "run.json"
    downloader.bounded_gh(["repos/" + REPO + "/actions/artifacts/" + str(ARTIFACT)], artifact_meta, 1024**2, 30, deadline)
    downloader.bounded_gh(["repos/" + REPO + "/actions/runs/" + str(RUN)], run_meta, 1024**2, 30, deadline)
    artifact = json.loads(artifact_meta.read_bytes())
    run = json.loads(run_meta.read_bytes())
    validate_metadata(artifact, run)
    zip_path = args.temp / "phase-b-artifact.zip"
    downloader.bounded_gh(["repos/" + REPO + "/actions/artifacts/" + str(ARTIFACT) + "/zip"], zip_path, MAX_ZIP, 600, deadline)
    actual_sha, actual_bytes = sha_file(zip_path)
    if (actual_sha, actual_bytes) != (ARTIFACT_SHA, ARTIFACT_BYTES):
        raise Refusal("DOWNLOADED_ZIP_IDENTITY")
    transport = import_pinned("phase_b_s3_transport", TRANSPORT, TRANSPORT_SHA)
    transport.EXPECTED_BYTES = ARTIFACT_BYTES
    transport.EXPECTED_SHA256 = ARTIFACT_SHA
    transport.EXPECTED_BUCKET_OWNER = OWNER
    transport.EXPECTED_S3_HOST = BUCKET + ".s3.us-west-1.amazonaws.com"
    transport.EXPECTED_S3_PATH = "/" + KEY
    receipt_path = args.output / "s3-retention.json"
    state = {"schema": "hosted-native-package-retention-receipt-v1", "status": "PUT_STARTED", "run_id": RUN, "artifact_id": ARTIFACT, "artifact_sha256": ARTIFACT_SHA, "artifact_bytes": ARTIFACT_BYTES, "bucket": BUCKET, "key": KEY, "campaign_admission": False, "lambda_invoked": False, "urls_or_tokens_persisted": False}
    transport.write_receipt(receipt_path, state)
    try:
        put = transport.put_archive(zip_path, os.environ.get("NATIVE_PACKAGE_ARCHIVE_PUT_URL"), deadline)
    except transport.PreserveError as exc:
        state.update(status="PUT_FAILED_OR_UNKNOWN_RECONCILE_ONLY", error_code=exc.code)
        transport.write_receipt(receipt_path, state, replace=True)
        raise Refusal("S3_PUT_REQUIRES_RECONCILIATION") from None
    state.update(status="PUT_ACKNOWLEDGED", put=put)
    transport.write_receipt(receipt_path, state, replace=True)
    try:
        get = transport.verify_get(os.environ.get("NATIVE_PACKAGE_ARCHIVE_GET_URL"), put, deadline)
    except transport.PreserveError as exc:
        state.update(status="PUT_ACKNOWLEDGED_GET_FAILED", error_code=exc.code)
        transport.write_receipt(receipt_path, state, replace=True)
        raise Refusal("S3_READBACK_REQUIRES_RECONCILIATION") from None
    state.update(status="PRESERVED_FULL_GET_VERIFIED", get=get)
    transport.write_receipt(receipt_path, state, replace=True)
    summary = inspect_zip(zip_path, args.output)
    metadata = {"schema": "hosted-native-package-retention-metadata-v1", "status": "RAW_ZIP_PRESERVED_AND_FULL_GET_VERIFIED", "run_id": RUN, "artifact_id": ARTIFACT, "artifact_name": ARTIFACT_NAME, "head_sha": HEAD_SHA, "artifact_sha256": ARTIFACT_SHA, "artifact_bytes": ARTIFACT_BYTES, "s3_bucket": BUCKET, "s3_key": KEY, "s3_etag": get.get("etag"), "s3_version_id": get.get("version_id"), **summary, "campaign_admission": False, "lambda_invoked": False}
    meta_raw = (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode()
    if len(meta_raw) > MAX_SELECTED:
        raise Refusal("SELECTED_METADATA_OUTPUT_CAP")
    (args.output / "metadata.json").write_bytes(meta_raw)
    print("PHASE_B_RAW_ARTIFACT_PRESERVED_FULL_GET_VERIFIED")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--review-sha256", required=True)
    parser.add_argument("--temp", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        execute(args)
    except Exception as exc:
        code = exc.code if hasattr(exc, "code") else (str(exc) if isinstance(exc, Refusal) else type(exc).__name__)
        print("phase_b_raw_retention: " + code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
