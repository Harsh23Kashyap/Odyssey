#!/usr/bin/env python3
"""Stream a reviewed inactive-artifact inventory to S3 without local tar files.

This tool deliberately never writes a local archive and never removes local
inputs. Upload mode requires a separate root review binding the exact
manifest, uploader source, destination, and account profile.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import pathlib
import posixpath
import stat
import sys
import tarfile
import uuid
from datetime import datetime, timezone

CAP = pathlib.Path(__file__).resolve().parents[2]
QDIR = CAP / "Q/historical-inactive-artifact-preservation-v4"
INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v4/inventory-v4.json"
INVENTORY_SHA = "2a808a3ea972823ac81060985a4aa908c002def4c0589d548d95f170551878f3"
SOURCE_INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v1/inventory-v1.json"
SOURCE_INVENTORY_SHA = "7c5140fb56a10246d6e4efa84108a364e14fc73395b4053beee2f4e831f42e9b"
BASE_INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v3/inventory-v3.json"
BASE_INVENTORY_SHA = "55ee29933588a0ba54fb36248f64d58704dc55e7656aef68913a2d27fd28fe57"
DELTA_INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v2.json"
DELTA_INVENTORY_SHA = "d43761fb070581cc0c7617900d8f2950d3131109e5a97671dec96422e36fadb6"
STRICT_REF = {
    "path": "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json",
    "schema": "runtime99-controller-source-transition-result-v1",
}
ACTIVE_BUILD_REF_PATH = "evidence/build/manifest.json"
PARENT_BUILD_SNAPSHOT_REL = "Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json"
INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
PROTECTED_PREFIXES = (
    "evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/",
    "evidence/qualification/current-output-w-functional-42305368965/",
    "evidence/qualification/current-output-w-rebuild-v1/",
    "evidence/qualification/current-output-w-registered-qualification-v17/",
    "evidence/qualification/current-output-w-registered-qualification-v18/",
    "evidence/qualification/current-output-w-registered-qualification-v19/",
)
ARCHIVE_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/retired-build-artifacts-v1"
PART_SIZE = 8 * 1024 * 1024
MAX_RAW_BYTES = 4 * 1024 * 1024 * 1024
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024 * 1024
AWS_ACCOUNT = "356764711652"
AWS_REGION = "us-west-1"
AWS_PROFILE = "edinburgh-shyam"
AWS_BUCKET = "harsh-lambda-full-v1-356764711652"


def sha_file(path: pathlib.Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            size += len(b)
            h.update(b)
    return size, h.hexdigest()


def native_paths(manifest: dict) -> set[str]:
    lam = manifest["lambda_dir"]
    return {manifest["worker_package_path"], manifest["telemetry_layer_path"],
            posixpath.join(lam, "bootstrap/bootstrap"),
            posixpath.join(lam, "telemetry-extension/bootstrap"),
            posixpath.join(posixpath.dirname(lam), "telemetry-limit-launcher")}


def build_inventory() -> dict:
    doc, _raw = load_exact_manifest(CAP / INVENTORY_REL, INVENTORY_SHA)
    return doc


def load_exact_manifest(path: pathlib.Path, expected_sha: str) -> tuple[dict, bytes]:
    require_nonsymlink_path(path, CAP)
    raw = path.read_bytes()
    got = hashlib.sha256(raw).hexdigest()
    if got != expected_sha or path.relative_to(CAP).as_posix() != INVENTORY_REL or expected_sha != INVENTORY_SHA:
        raise RuntimeError("INVENTORY_SHA_OR_PATH_MISMATCH")
    doc = json.loads(raw)
    if doc.get("schema_version") != "historical-inactive-build-artifact-preservation-plan-v4" or doc.get("status") != "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED":
        raise RuntimeError("INVENTORY_STATUS_REFUSED")
    if any(doc.get("scope", {}).get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "reserve_paths_included", "source_objects_included")):
        raise RuntimeError("INVENTORY_FORBIDDEN_SCOPE_FLAG")
    source_ref = doc.get("source_inventory_ref")
    source_raw = (CAP / SOURCE_INVENTORY_REL).read_bytes()
    if source_ref != {"path": SOURCE_INVENTORY_REL, "bytes": len(source_raw), "sha256": SOURCE_INVENTORY_SHA} or hashlib.sha256(source_raw).hexdigest() != SOURCE_INVENTORY_SHA:
        raise RuntimeError("SOURCE_INVENTORY_REFERENCE_DRIFT")
    if doc.get("scope", {}).get("current_w_and_runtime99_protected_overlap") is not False:
        raise RuntimeError("INVENTORY_PROTECTED_SCOPE_FLAG")
    if doc.get("current_w_protected_prefixes") != list(PROTECTED_PREFIXES):
        raise RuntimeError("INVENTORY_W_PROTECTED_PREFIXES_MISMATCH")
    strict_ref = doc.get("current_strict_result_ref")
    if not isinstance(strict_ref, dict) or strict_ref.get("path") != STRICT_REF["path"]:
        raise RuntimeError("MANIFEST_STRICT_REF_MISMATCH")
    strict_path = CAP / STRICT_REF["path"]
    strict_raw = strict_path.read_bytes()
    strict_live = json.loads(strict_raw)
    if (len(strict_raw) != strict_ref.get("bytes") or hashlib.sha256(strict_raw).hexdigest() != strict_ref.get("sha256")
            or strict_live.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"):
        raise RuntimeError("CURRENT_STRICT_RESULT_DRIFT")
    strict_proofs = strict_live.get("binding", {}).get("proof_refs", [])
    member_paths = {x.get("path") for x in doc.get("members", []) if isinstance(x, dict)}
    strict_proof_paths = {x.get("path") for x in strict_proofs if isinstance(x, dict)}
    if len(strict_proofs) != 35 or member_paths & strict_proof_paths or doc.get("current_strict_proof_exact_path_overlap_count") != 0:
        raise RuntimeError("SELECTED_PATH_IS_CURRENT_STRICT_PROOF")
    if doc.get("current_strict_proof_ref_count") != len(strict_proofs):
        raise RuntimeError("STRICT_PROOF_REF_COUNT_DRIFT")
    # Reconstruct the exact approved 428-row inventory from its immutable inputs.
    base_path = require_nonsymlink_path(CAP / BASE_INVENTORY_REL, CAP)
    base_raw = base_path.read_bytes()
    delta_path = require_nonsymlink_path(CAP / DELTA_INVENTORY_REL, CAP)
    delta_raw = delta_path.read_bytes()
    expected_parents = [
        {"path": BASE_INVENTORY_REL, "bytes": len(base_raw), "sha256": BASE_INVENTORY_SHA},
        {"path": DELTA_INVENTORY_REL, "bytes": len(delta_raw), "sha256": DELTA_INVENTORY_SHA},
    ]
    if hashlib.sha256(base_raw).hexdigest() != BASE_INVENTORY_SHA or hashlib.sha256(delta_raw).hexdigest() != DELTA_INVENTORY_SHA:
        raise RuntimeError("INVENTORY_PARENT_BYTES_DRIFT")
    parents = doc.get("parent_inventory_refs")
    if not isinstance(parents, list) or parents[:2] != expected_parents:
        raise RuntimeError("INVENTORY_PARENT_REF_MISMATCH")
    base_doc, delta_doc = json.loads(base_raw), json.loads(delta_raw)
    expected_rows = {r["path"]: r for r in base_doc["members"]}
    if len(expected_rows) != len(base_doc["members"]):
        raise RuntimeError("BASE_INVENTORY_DUPLICATE_PATH")
    for row in delta_doc["members"]:
        if row["path"] in expected_rows:
            raise RuntimeError("DELTA_INVENTORY_PATH_COLLISION")
        expected_rows[row["path"]] = row
    if doc.get("members") != [expected_rows[p] for p in sorted(expected_rows)] or len(expected_rows) != 428:
        raise RuntimeError("COMBINED_INVENTORY_ROWS_NOT_EXACT_PARENT_UNION")
    excluded = doc.get("excluded_and_retained_locally")
    expected_excluded = {"path": "evidence/build/full-bootstrap-x86-v5/full-bootstrap-x86-v5.tar.gz", "bytes": 97060147,
                         "sha256": "c21961eeb693e5984d90a92b648df2cc13ec9187cd6c451de8e3bb92fc243c1b"}
    if excluded != [expected_excluded] or expected_excluded["path"] in expected_rows:
        raise RuntimeError("EXCLUDED_V5_TAR_MUST_REMAIN_LOCAL")
    active_ref = doc.get("current_build_manifest_ref")
    active_raw = (CAP / ACTIVE_BUILD_REF_PATH).read_bytes()
    if active_ref != {"path": ACTIVE_BUILD_REF_PATH, "bytes": len(active_raw), "sha256": hashlib.sha256(active_raw).hexdigest()}:
        raise RuntimeError("ACTIVE_BUILD_MANIFEST_DRIFT")
    active = json.loads(active_raw)
    parent_ref = doc.get("immutable_c0_build_snapshot_ref")
    parent_raw = (CAP / PARENT_BUILD_SNAPSHOT_REL).read_bytes()
    if parent_ref != {"path": PARENT_BUILD_SNAPSHOT_REL, "bytes": len(parent_raw), "sha256": hashlib.sha256(parent_raw).hexdigest()}:
        raise RuntimeError("C0_BUILD_SNAPSHOT_DRIFT")
    parent = json.loads(parent_raw)
    current_paths = native_paths(active)
    parent_paths = native_paths(parent)
    if current_paths != parent_paths or member_paths & current_paths or member_paths & parent_paths:
        raise RuntimeError("ACTIVE_NATIVE_PATH_COLLISION")
    if sorted(current_paths) != doc.get("current_native_artifact_paths") or sorted(parent_paths) != doc.get("immutable_c0_native_artifact_paths"):
        raise RuntimeError("NATIVE_PATH_SET_DRIFT")
    if doc.get("current_native_build_exact_path_overlap_count") != 0 or doc.get("immutable_c0_native_build_exact_path_overlap_count") != 0:
        raise RuntimeError("NATIVE_PATH_OVERLAP_FLAG")
    expected_active = (
        (active["worker_package_path"], active["package_sha256"]),
        (active["telemetry_layer_path"], active["telemetry_layer_sha256"]),
        (posixpath.join(active["lambda_dir"], "bootstrap/bootstrap"), active["bootstrap_sha256"]),
        (posixpath.join(active["lambda_dir"], "telemetry-extension/bootstrap"), active["extension_sha256"]),
        (posixpath.join(posixpath.dirname(active["lambda_dir"]), "telemetry-limit-launcher"), active["launcher_sha256"]),
    )
    actual_active = []
    for active_path, expected_sha in expected_active:
        n, digest = sha_file(CAP / active_path)
        if digest != expected_sha:
            raise RuntimeError("ACTIVE_NATIVE_ARTIFACT_DRIFT")
        actual_active.append({"path": active_path, "bytes": n, "sha256": digest})
    index_ref = doc.get("current_runtime99_index_ref")
    index_raw = (CAP / INDEX_REL).read_bytes()
    if index_ref != {"path": INDEX_REL, "bytes": len(index_raw), "sha256": hashlib.sha256(index_raw).hexdigest()}:
        raise RuntimeError("RUNTIME99_INDEX_REF_DRIFT")
    index = json.loads(index_raw)
    generation = index.get("generation", {})
    if (generation.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
            or generation.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
            or generation.get("worker_package_sha256") != active.get("package_sha256")
            or generation.get("telemetry_layer_sha256") != active.get("telemetry_layer_sha256")):
        raise RuntimeError("RUNTIME99_INDEX_GENERATION_DRIFT")
    if any(row.get("package_sha256") != active.get("package_sha256") for row in index.get("functions", [])):
        raise RuntimeError("RUNTIME99_PACKAGE_IDENTITY_DRIFT")
    members = doc.get("members")
    if not isinstance(members, list) or len(members) != 428 or doc.get("member_count") != len(members):
        raise RuntimeError("MANIFEST_MEMBER_COUNT_MISMATCH")
    paths = []
    total = 0
    for row in members:
        rel = row.get("path") if isinstance(row, dict) else None
        if not isinstance(rel, str) or rel.startswith("/") or "\\" in rel or posixpath.normpath(rel) != rel or any(part in {"", ".", "..", "reserve", "sealed-reserve"} for part in rel.split("/")):
            raise RuntimeError("MANIFEST_UNSAFE_MEMBER_PATH")
        expected_row = expected_rows.get(rel)
        if expected_row is None or row != expected_row:
            raise RuntimeError("MANIFEST_ROW_NOT_FROM_PINNED_PARENT_INVENTORY")
        is_base_artifact = rel.startswith("evidence/build/artifacts/") and not rel.startswith("evidence/build/history/")
        is_delta_release = any(r["path"] == rel and r.get("release_eligible") is True for r in delta_doc["members"])
        if row.get("release_eligible") is not (is_base_artifact or is_delta_release):
            raise RuntimeError("MANIFEST_MEMBER_CLASS_MISMATCH")
        if any(rel.startswith(p) for p in PROTECTED_PREFIXES):
            raise RuntimeError("MANIFEST_MEMBER_IS_PROTECTED")
        p = CAP / rel
        current = CAP
        for part in pathlib.PurePosixPath(rel).parts:
            current = current / part
            if current.is_symlink():
                raise RuntimeError("MANIFEST_MEMBER_SYMLINK_COMPONENT")
        st = p.lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != row.get("bytes")
                or stat.S_IMODE(st.st_mode) != row.get("mode") or st.st_mtime_ns != row.get("mtime_ns")
                or st.st_uid != row.get("uid") or st.st_gid != row.get("gid")
                or st.st_dev != row.get("device") or st.st_ino != row.get("inode")):
            raise RuntimeError("MANIFEST_MEMBER_NOT_PRIVATE_REGULAR_FILE")
        paths.append(rel)
        total += row["bytes"]
    if (paths != sorted(set(paths)) or total != 3760822162 or doc.get("logical_bytes") != total or total > MAX_RAW_BYTES
            or sum(1 for x in members if x["release_eligible"]) != 152
            or sum(1 for x in members if not x["release_eligible"]) != 276):
        raise RuntimeError("MANIFEST_MEMBER_ORDER_OR_TOTAL_MISMATCH")
    if doc.get("size_estimate", {}).get("compressed_bytes_within_2gib_limit") is not True:
        raise RuntimeError("COMPRESSED_ESTIMATE_OVER_LIMIT")
    if doc.get("size_estimate", {}).get("compressed_bytes_counting_sink", MAX_ARCHIVE_BYTES + 1) > MAX_ARCHIVE_BYTES:
        raise RuntimeError("COMPRESSED_ESTIMATE_OVER_LIMIT")
    if actual_active != doc.get("current_native_artifact_refs"):
        raise RuntimeError("PROTECTED_ACTIVE_NATIVE_REF_MISMATCH")
    if doc.get("current_native_build_exact_path_overlap_count") != 0 or doc.get("immutable_c0_native_build_exact_path_overlap_count") != 0:
        raise RuntimeError("NATIVE_PATH_OVERLAP_FLAG")
    if doc.get("current_w_protected_exact_path_overlap_count") != 0 or doc.get("current_runtime99_index_exact_path_overlap_count") != 0:
        raise RuntimeError("PROTECTED_SCOPE_OVERLAP_FLAG")
    return doc, raw


def require_nonsymlink_path(path: pathlib.Path, base: pathlib.Path) -> pathlib.Path:
    base_real = base.resolve(strict=True)
    absolute = path if path.is_absolute() else base / path
    try:
        absolute.relative_to(base)
    except ValueError:
        raise RuntimeError("PATH_OUTSIDE_APPROVED_ROOT")
    current = base
    for part in absolute.relative_to(base).parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError("SYMLINK_COMPONENT_REFUSED")
    resolved = absolute.resolve(strict=True)
    resolved.relative_to(base_real)
    if not stat.S_ISREG(absolute.lstat().st_mode):
        raise RuntimeError("REGULAR_FILE_REQUIRED")
    return absolute


def verify_member_sources(manifest: dict) -> None:
    """Read and hash every listed local file before making any S3 request."""
    for row in manifest["members"]:
        p = CAP / row["path"]
        st = p.lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != row["bytes"]
                or stat.S_IMODE(st.st_mode) != row["mode"] or st.st_mtime_ns != row["mtime_ns"]
                or st.st_uid != row["uid"] or st.st_gid != row["gid"]
                or st.st_dev != row["device"] or st.st_ino != row["inode"]):
            raise RuntimeError(f"MEMBER_METADATA_DRIFT:{row['path']}")
        size, digest = sha_file(p)
        if size != row["bytes"] or digest != row["sha256"]:
            raise RuntimeError(f"MEMBER_BYTES_DRIFT:{row['path']}")
    paths = [CAP / row["path"] for row in manifest["members"]]
    for start in range(0, len(paths), 64):
        proc = __import__("subprocess").run(["lsof", "-t", *map(str, paths[start:start + 64])], capture_output=True, text=True, check=False)
        if proc.returncode not in (0, 1) or proc.stdout.strip():
            raise RuntimeError("MEMBER_OPEN_HANDLE_OR_LSOF_FAILURE")


class MultipartStream:
    """Small sequential multipart sink. It never retries or completes on error."""
    def __init__(self, client, bucket: str, key: str, upload_id: str, receipt_path: pathlib.Path, part_size: int = PART_SIZE, max_bytes: int = MAX_ARCHIVE_BYTES):
        self.client, self.bucket, self.key, self.upload_id = client, bucket, key, upload_id
        self.receipt_path = receipt_path
        self.part_size = part_size
        self.max_bytes = max_bytes
        self.buf = bytearray()
        self.parts = []
        self.sha = hashlib.sha256()
        self.total = 0

    def write(self, data: bytes) -> int:
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("BYTES_REQUIRED")
        if self.total + len(data) > self.max_bytes:
            raise RuntimeError("STREAM_MAX_BYTES_EXCEEDED")
        self.sha.update(data)
        self.total += len(data)
        self.buf.extend(data)
        while len(self.buf) >= self.part_size:
            self._send(bytes(self.buf[:self.part_size]))
            del self.buf[:self.part_size]
        return len(data)

    def _send(self, payload: bytes) -> None:
        number = len(self.parts) + 1
        if number > 10000:
            raise RuntimeError("S3_MULTIPART_PART_LIMIT")
        part_sha = hashlib.sha256(payload).hexdigest()
        part_started = {"status": "PART_STARTED", "upload_id": self.upload_id, "bucket": self.bucket, "key": self.key,
                        "PartNumber": number, "bytes": len(payload), "sha256": part_sha,
                        "started_utc": datetime.now(timezone.utc).isoformat()}
        append_receipt(self.receipt_path, part_started)
        response = self.client.upload_part(Bucket=self.bucket, Key=self.key, UploadId=self.upload_id,
                                           PartNumber=number, Body=payload, ExpectedBucketOwner=AWS_ACCOUNT)
        etag = response.get("ETag")
        if not etag:
            raise RuntimeError("UPLOAD_PART_MISSING_ETAG")
        part = {"PartNumber": number, "ETag": etag, "bytes": len(payload), "sha256": part_sha,
                "request_id": response.get("ResponseMetadata", {}).get("RequestId")}
        self.parts.append(part)
        append_receipt(self.receipt_path, {"status": "PART_UPLOADED", "upload_id": self.upload_id, "bucket": self.bucket, "key": self.key, **part, "recorded_utc": datetime.now(timezone.utc).isoformat()})

    def finish(self) -> dict:
        if self.buf:
            self._send(bytes(self.buf))
            self.buf.clear()
        if not self.parts:
            raise RuntimeError("EMPTY_STREAM_REFUSED")
        return {"parts": self.parts, "bytes": self.total, "sha256": self.sha.hexdigest()}


class CountingSink:
    """Compression size probe; no archive file or network object is written."""
    def __init__(self, max_bytes: int = MAX_ARCHIVE_BYTES):
        self.total = 0
        self.max_bytes = max_bytes
        self.sha = hashlib.sha256()

    def write(self, data: bytes) -> int:
        self.total += len(data)
        if self.total > self.max_bytes:
            raise RuntimeError("STREAM_MAX_BYTES_EXCEEDED")
        self.sha.update(data)
        return len(data)

    def flush(self) -> None:
        return None


def stream_tar(manifest: dict, sink: MultipartStream) -> None:
    """Tar the exact manifest members, streaming through gzip into sink."""
    bypath = {row["path"]: row for row in manifest["members"]}
    # gzip mtime=0, PAX format, stable order; no temporary archive.
    gz = gzip.GzipFile(fileobj=sink, mode="wb", mtime=0, filename="")
    try:
        with tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as tf:
            raw_manifest = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
            info = tarfile.TarInfo("_retention/manifest.json")
            info.size = len(raw_manifest)
            info.mode = 0o444
            info.mtime = 0
            tf.addfile(info, io.BytesIO(raw_manifest))
            for rel in sorted(bypath):
                p = CAP / rel
                row = bypath[rel]
                st = p.lstat()
                if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != row["bytes"]
                        or stat.S_IMODE(st.st_mode) != row["mode"] or st.st_mtime_ns != row["mtime_ns"]
                        or st.st_uid != row["uid"] or st.st_gid != row["gid"]
                        or st.st_dev != row["device"] or st.st_ino != row["inode"]):
                    raise RuntimeError(f"SOURCE_STAT_DRIFT:{rel}")
                info = tarfile.TarInfo(rel)
                info.size = row["bytes"]
                info.mode = row["mode"]
                info.mtime = row["mtime_ns"] // 1_000_000_000
                info.uid, info.gid = row["uid"], row["gid"]
                with p.open("rb") as src:
                    h = hashlib.sha256()
                    class HashingReader:
                        def read(self, n=-1):
                            chunk = src.read(n)
                            h.update(chunk)
                            return chunk
                    tf.addfile(info, HashingReader())
                    if h.hexdigest() != row["sha256"]:
                        raise RuntimeError(f"SOURCE_SHA_DRIFT:{rel}")
                now = p.lstat()
                if (now.st_mtime_ns != row["mtime_ns"] or now.st_size != row["bytes"]
                        or stat.S_IMODE(now.st_mode) != row["mode"] or now.st_uid != row["uid"]
                        or now.st_gid != row["gid"] or now.st_dev != row["device"]
                        or now.st_ino != row["inode"] or now.st_nlink != 1):
                    raise RuntimeError(f"SOURCE_CHANGED_DURING_STREAM:{rel}")
    finally:
        gz.close()


def stream_multipart_and_complete(manifest: dict, client, bucket: str, key: str, upload_id: str, receipt_path: pathlib.Path, max_bytes: int) -> dict:
    """Complete exactly once, and only after the tar producer and all parts succeed."""
    sink = MultipartStream(client, bucket, key, upload_id, receipt_path, max_bytes=max_bytes)
    try:
        stream_tar(manifest, sink)
        stream = sink.finish()
    except BaseException as exc:
        append_receipt(receipt_path, {"status": "PRODUCER_OR_PART_FAILURE_INCOMPLETE_MULTIPART_LEFT_FOR_REVIEW", "upload_id": upload_id, "error_type": type(exc).__name__, "recorded_utc": datetime.now(timezone.utc).isoformat()})
        raise
    model = client.meta.service_model.operation_model("CompleteMultipartUpload")
    if "IfNoneMatch" not in model.input_shape.members:
        raise RuntimeError("SDK_HAS_NO_CONDITIONAL_MULTIPART_COMPLETE")
    completion = {"status": "COMPLETE_STARTED", "upload_id": upload_id, "bucket": bucket, "key": key,
                  "archive_bytes": stream["bytes"], "archive_sha256": stream["sha256"],
                  "parts": stream["parts"], "started_utc": datetime.now(timezone.utc).isoformat()}
    append_receipt(receipt_path, completion)
    try:
        response = client.complete_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id,
            MultipartUpload={"Parts": [{"PartNumber": x["PartNumber"], "ETag": x["ETag"]} for x in stream["parts"]]},
            ExpectedBucketOwner=AWS_ACCOUNT, IfNoneMatch="*")
    except BaseException as exc:
        append_receipt(receipt_path, {"status": "COMPLETE_AMBIGUOUS_REQUIRES_READ_ONLY_RECONCILIATION", "upload_id": upload_id,
                                      "bucket": bucket, "key": key, "archive_bytes": stream["bytes"],
                                      "archive_sha256": stream["sha256"], "error_type": type(exc).__name__,
                                      "recorded_utc": datetime.now(timezone.utc).isoformat()})
        raise
    append_receipt(receipt_path, {"status": "COMPLETE_SUCCEEDED", "upload_id": upload_id, "bucket": bucket,
                                  "key": key, "archive_bytes": stream["bytes"], "archive_sha256": stream["sha256"],
                                  "etag": response.get("ETag"), "version_id": response.get("VersionId"),
                                  "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
                                  "recorded_utc": datetime.now(timezone.utc).isoformat()})
    return {"stream": stream, "complete_response": response}


def ref(path: pathlib.Path) -> dict:
    raw = path.read_bytes()
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def append_receipt(path: pathlib.Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        write_all(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_receipt(path: pathlib.Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    raw = (json.dumps(row, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        write_all(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("SHORT_WRITE")
        view = view[written:]


def start_and_verify_identity(sts_client, receipt_path: pathlib.Path, started: dict,
                              expected_account: str, expected_principal: str) -> dict:
    """Persist intent before STS, then persist the exact identity readback."""
    append_receipt(receipt_path, {**started, "status": "STARTED",
                                  "expected_account": expected_account,
                                  "expected_principal_arn": expected_principal,
                                  "started_utc": datetime.now(timezone.utc).isoformat()})
    identity = sts_client.get_caller_identity()
    if identity.get("Account") != expected_account or identity.get("Arn") != expected_principal:
        append_receipt(receipt_path, {"status": "IDENTITY_REFUSED", "actual_account": identity.get("Account"),
                                      "actual_principal_arn": identity.get("Arn"),
                                      "recorded_utc": datetime.now(timezone.utc).isoformat()})
        raise RuntimeError("AWS_CALLER_IDENTITY_REFUSED")
    append_receipt(receipt_path, {"status": "IDENTITY_VERIFIED", "account": identity["Account"],
                                  "principal_arn": identity["Arn"],
                                  "recorded_utc": datetime.now(timezone.utc).isoformat()})
    return identity


def create_multipart_with_receipts(client, bucket: str, key: str, expected_bucket_owner: str,
                                   metadata: dict, receipt_path: pathlib.Path,
                                   upload_started_path: pathlib.Path, manifest_sha: str) -> str:
    """Journal the exact key before create; retain the ID before the sidecar write."""
    append_receipt(receipt_path, {"status": "CREATE_MULTIPART_STARTED", "bucket": bucket,
                                  "key": key, "expected_bucket_owner": expected_bucket_owner,
                                  "metadata": metadata, "inventory_sha256": manifest_sha,
                                  "recorded_utc": datetime.now(timezone.utc).isoformat()})
    response = client.create_multipart_upload(Bucket=bucket, Key=key,
        ExpectedBucketOwner=expected_bucket_owner, ContentType="application/gzip", Metadata=metadata)
    upload_id = response.get("UploadId")
    if not isinstance(upload_id, str) or not upload_id:
        append_receipt(receipt_path, {"status": "CREATE_MULTIPART_RESPONSE_MISSING_UPLOAD_ID_RECONCILE_READ_ONLY",
                                      "bucket": bucket, "key": key,
                                      "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
                                      "recorded_utc": datetime.now(timezone.utc).isoformat()})
        raise RuntimeError("CREATE_MULTIPART_UPLOAD_ID_MISSING")
    append_receipt(receipt_path, {"status": "CREATE_MULTIPART_RETURNED", "bucket": bucket,
                                  "key": key, "upload_id": upload_id,
                                  "request_id": response.get("ResponseMetadata", {}).get("RequestId"),
                                  "recorded_utc": datetime.now(timezone.utc).isoformat()})
    # If this secondary atomic sidecar fails, operations.jsonl already has the ID.
    atomic_receipt(upload_started_path, {"status": "MULTIPART_STARTED_NOT_COMPLETE", "bucket": bucket,
        "key": key, "upload_id": upload_id, "inventory_sha256": manifest_sha,
        "created_utc": datetime.now(timezone.utc).isoformat()})
    return upload_id


def reviewed_upload(manifest_path: pathlib.Path, manifest_sha: str, review_path: pathlib.Path, review_sha: str, receipt_dir: pathlib.Path) -> dict:
    doc, manifest_raw = load_exact_manifest(manifest_path, manifest_sha)
    verify_member_sources(doc)
    require_nonsymlink_path(review_path, CAP)
    review_raw = review_path.read_bytes()
    if hashlib.sha256(review_raw).hexdigest() != review_sha:
        raise RuntimeError("ROOT_REVIEW_SHA_MISMATCH")
    review = json.loads(review_raw)
    if review.get("schema_version") != "inactive-build-artifact-preservation-root-review-v1" or review.get("status") != "ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_MULTIPART_PRESERVATION_V1":
        raise RuntimeError("ROOT_REVIEW_STATUS_REFUSED")
    expected_manifest_ref = {"path": INVENTORY_REL, "bytes": len(manifest_raw), "sha256": manifest_sha}
    expected_source_ref = ref(pathlib.Path(__file__).resolve())
    for key, expected in (("inventory_ref", expected_manifest_ref), ("uploader_ref", expected_source_ref)):
        if review.get(key) != expected:
            raise RuntimeError(f"ROOT_REVIEW_{key.upper()}_MISMATCH")
    if review.get("profile") != AWS_PROFILE or review.get("region") != AWS_REGION or review.get("bucket") != AWS_BUCKET or review.get("account") != AWS_ACCOUNT:
        raise RuntimeError("ROOT_REVIEW_AWS_TARGET_MISMATCH")
    key_prefix = f"{ARCHIVE_PREFIX}/{manifest_sha}/"
    key = review.get("key")
    if (not isinstance(key, str) or not key.startswith(key_prefix) or not key.endswith("/inactive-build-artifacts.tar.gz")
            or review.get("key_prefix") != key_prefix or review.get("max_member_count") != len(doc["members"])
            or review.get("max_logical_bytes") != doc["size_estimate"]["logical_bytes"] or not 0 < review.get("max_archive_bytes", 0) <= MAX_ARCHIVE_BYTES
            or review.get("max_raw_bytes") != MAX_RAW_BYTES):
        raise RuntimeError("ROOT_REVIEW_SCOPE_MISMATCH")
    uuid_part = key[len(key_prefix):-len("/inactive-build-artifacts.tar.gz")]
    try:
        if str(uuid.UUID(uuid_part)) != uuid_part:
            raise ValueError("noncanonical uuid")
    except (ValueError, AttributeError):
        raise RuntimeError("ROOT_REVIEW_KEY_UUID_INVALID")
    if review.get("current_strict_result_ref") != doc["current_strict_result_ref"]:
        raise RuntimeError("ROOT_REVIEW_STRICT_RESULT_MISMATCH")
    if review.get("protected_prefixes") != list(PROTECTED_PREFIXES):
        raise RuntimeError("ROOT_REVIEW_PROTECTED_PATHS_MISMATCH")
    if any(review.get(flag) is not False for flag in ("local_removal", "campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked", "native_recompiled_by_archiver")):
        raise RuntimeError("ROOT_REVIEW_FORBIDDEN_FLAG")
    receipt_dir = receipt_dir.absolute()
    try:
        receipt_dir.relative_to(QDIR)
    except ValueError:
        raise RuntimeError("RECEIPT_DIR_OUTSIDE_V2_ROOT")
    current = CAP
    for part in receipt_dir.relative_to(CAP).parts:
        current = current / part
        if current.is_symlink():
            raise RuntimeError("RECEIPT_DIR_SYMLINK_COMPONENT")
    receipt_dir = receipt_dir.resolve()
    receipt_dir.relative_to(QDIR.resolve())
    if receipt_dir.exists():
        raise RuntimeError("RECEIPT_DIR_ALREADY_EXISTS_NO_RESUME")

    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    session = boto3.Session(profile_name=AWS_PROFILE, region_name=AWS_REGION)
    sts = session.client("sts", region_name=AWS_REGION, config=Config(connect_timeout=5, read_timeout=20, retries={"total_max_attempts": 1, "mode": "standard"}))
    expected_principal = review.get("principal_arn")
    if not isinstance(expected_principal, str) or not expected_principal:
        raise RuntimeError("ROOT_REVIEW_PRINCIPAL_MISSING")
    identity = start_and_verify_identity(sts, receipt_dir / "operations.jsonl", {
        "operation": "inactive-build-artifact-preservation-upload-v1",
        "inventory_ref": expected_manifest_ref,
        "review_ref": {"path": review_path.relative_to(CAP).as_posix(), "bytes": len(review_raw), "sha256": review_sha},
        "uploader_ref": expected_source_ref, "bucket": AWS_BUCKET, "key": key,
        "part_size": PART_SIZE, "max_objects": 1, "max_member_count": len(doc["members"]),
        "max_logical_bytes": doc["size_estimate"]["logical_bytes"],
        "max_archive_bytes": review["max_archive_bytes"], "local_removal": False, "query_invoked": False,
    }, AWS_ACCOUNT, expected_principal)
    s3 = session.client("s3", region_name=AWS_REGION, config=Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1, "mode": "standard"}, s3={"addressing_style": "path"}))
    try:
        try:
            s3.head_object(Bucket=AWS_BUCKET, Key=key, ExpectedBucketOwner=AWS_ACCOUNT)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code not in {"404", "NoSuchKey", "NotFound"} or status != 404:
                raise
        else:
            raise RuntimeError("DESTINATION_EXISTS_NO_OVERWRITE")
        upload_id = create_multipart_with_receipts(s3, AWS_BUCKET, key, AWS_ACCOUNT,
            {"inventory-sha256": manifest_sha, "retention-scope": "inactive-build-artifact-preservation"},
            receipt_dir / "operations.jsonl", receipt_dir / "upload-started.json", manifest_sha)
        upload_result = stream_multipart_and_complete(doc, s3, AWS_BUCKET, key, upload_id, receipt_dir / "operations.jsonl", review["max_archive_bytes"])
        stream_summary = upload_result["stream"]
        # A single conditional complete; no retry or abort on ambiguous outcome.
        result = upload_result["complete_response"]
        out = {"status": "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING", "bucket": AWS_BUCKET, "key": key, "etag": result.get("ETag"), "version_id": result.get("VersionId"), "archive_bytes": stream_summary["bytes"], "archive_sha256": stream_summary["sha256"], "inventory_sha256": manifest_sha, "member_count": len(doc["members"]), "logical_bytes": doc["size_estimate"]["logical_bytes"], "object_count": 1, "upload_id": upload_id, "local_removal": False, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "native_recompiled_by_archiver": False}
        atomic_receipt(receipt_dir / "result-v1.json", out)
        append_receipt(receipt_dir / "operations.jsonl", {"status": out["status"], "bucket": AWS_BUCKET, "key": key, "etag": out["etag"], "version_id": out["version_id"], "archive_bytes": out["archive_bytes"], "archive_sha256": out["archive_sha256"], "completed_utc": datetime.now(timezone.utc).isoformat()})
        return out
    except BaseException as exc:
        # Keep the durable STARTED record and any multipart ID; never retry or abort.
        try:
            append_receipt(receipt_dir / "operations.jsonl", {"status": "FAILED_OR_AMBIGUOUS_REQUIRES_READ_ONLY_RECONCILIATION", "error_type": type(exc).__name__, "completed_utc": datetime.now(timezone.utc).isoformat()})
        except Exception:
            pass
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("preflight", help="verify pinned inventory/member bytes only; no AWS")
    e = sub.add_parser("estimate", help="stream exact archive encoding to a counting sink only")
    u = sub.add_parser("upload", help="requires exact root-reviewed S3 authority")
    u.add_argument("--manifest", required=True)
    u.add_argument("--manifest-sha256", required=True)
    u.add_argument("--review", required=True)
    u.add_argument("--review-sha256", required=True)
    u.add_argument("--profile", required=True)
    u.add_argument("--region", required=True)
    u.add_argument("--bucket", required=True)
    u.add_argument("--bucket-owner", required=True)
    u.add_argument("--receipt-dir", required=True)
    u.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    if args.command == "upload" and (args.profile != AWS_PROFILE or args.region != AWS_REGION or args.bucket != AWS_BUCKET or args.bucket_owner != AWS_ACCOUNT):
        raise RuntimeError("CLI_AWS_TARGET_REFUSED")
    if args.command == "preflight":
        doc = build_inventory()
        verify_member_sources(doc)
        print(json.dumps({"status": "LOCAL_INVENTORY_AND_MEMBER_BYTES_VERIFIED_NO_UPLOAD", "inventory_sha256": INVENTORY_SHA, "member_count": len(doc["members"]), "logical_bytes": doc["size_estimate"]["logical_bytes"], "local_removal": False, "upload_performed": False}, sort_keys=True))
        return 0
    if args.command == "estimate":
        doc = build_inventory()
        sink = CountingSink()
        stream_tar(doc, sink)
        print(json.dumps({"status": "EXACT_ARCHIVE_ENCODING_COUNTED_NO_LOCAL_ARCHIVE_NO_UPLOAD", "inventory_sha256": INVENTORY_SHA, "member_count": len(doc["members"]), "raw_logical_bytes": doc["size_estimate"]["logical_bytes"], "compressed_bytes": sink.total, "compressed_sha256": sink.sha.hexdigest(), "max_compressed_bytes": MAX_ARCHIVE_BYTES, "archive_written": False, "upload_performed": False, "local_removal_performed": False}, sort_keys=True))
        return 0
    doc, raw = load_exact_manifest(pathlib.Path(args.manifest), args.manifest_sha256)
    if args.execute:
        result = reviewed_upload(pathlib.Path(args.manifest), args.manifest_sha256, pathlib.Path(args.review), args.review_sha256, pathlib.Path(args.receipt_dir))
        print(json.dumps(result, sort_keys=True))
        return 0
    print(json.dumps({"status": "DRY_RUN_SCOPE_VALIDATED_NO_UPLOAD", "inventory_sha256": hashlib.sha256(raw).hexdigest(), "member_count": len(doc["members"]), "logical_bytes": doc["size_estimate"]["logical_bytes"], "bucket": args.bucket, "region": args.region}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"RETIRED_CACHE_RETENTION_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
