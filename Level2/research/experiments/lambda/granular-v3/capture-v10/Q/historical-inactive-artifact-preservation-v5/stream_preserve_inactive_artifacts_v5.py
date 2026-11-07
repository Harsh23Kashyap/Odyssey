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
QDIR = CAP / "Q/historical-inactive-artifact-preservation-v5"
INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v5/inventory-v5.json"
INVENTORY_SHA = "959e42ee7b70b3359ab2d7e49428a77b5c6426c8916e33928296b9b74a87b436"
V4_INVENTORY_REL = "Q/historical-inactive-artifact-preservation-v4/inventory-v4.json"
V4_INVENTORY_SHA = "2a808a3ea972823ac81060985a4aa908c002def4c0589d548d95f170551878f3"
PRIOR_INVENTORY_REFS = (
    ("Q/historical-inactive-artifact-preservation-v1/inventory-v1.json", "7c5140fb56a10246d6e4efa84108a364e14fc73395b4053beee2f4e831f42e9b"),
    ("Q/historical-inactive-artifact-preservation-v2/inventory-v2.json", "751278a95afacc55ed44170d3741977e86689c3d610d5b7af43a73367461c60b"),
    ("Q/historical-inactive-artifact-preservation-v3/inventory-v3.json", "55ee29933588a0ba54fb36248f64d58704dc55e7656aef68913a2d27fd28fe57"),
    ("Q/historical-inactive-artifact-preservation-v3/additional-roots-inventory-v2.json", "d43761fb070581cc0c7617900d8f2950d3131109e5a97671dec96422e36fadb6"),
    (V4_INVENTORY_REL, V4_INVENTORY_SHA),
)
STRICT_REF = {
    "path": "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json",
    "schema": "runtime99-controller-source-transition-result-v1",
}
ACTIVE_BUILD_REF_PATH = "evidence/build/manifest.json"
INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
PROTECTED_PREFIXES = (
    "evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/",
    "evidence/qualification/current-output-w-functional-42305368965/",
    "evidence/qualification/current-output-w-rebuild-v1/",
    "evidence/qualification/current-output-w-registered-qualification-v17/",
    "evidence/qualification/current-output-w-registered-qualification-v18/",
    "evidence/qualification/current-output-w-registered-qualification-v19/",
)
ALLOWED_MEMBER_ROOTS = (
    "evidence/qualification/memory-probe/simultaneous-pressure-x86-v3/",
    "evidence/qualification/memory-probe/simultaneous-pressure-x86-v4/",
)
ARCHIVE_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/retired-build-artifacts-v5"
PART_SIZE = 8 * 1024 * 1024
MAX_RAW_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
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
    if got != INVENTORY_SHA or expected_sha != INVENTORY_SHA or path.relative_to(CAP).as_posix() != INVENTORY_REL or got != expected_sha:
        raise RuntimeError("INVENTORY_SHA_OR_PATH_MISMATCH")
    doc = json.loads(raw)
    if doc.get("schema_version") != "historical-inactive-build-artifact-preservation-plan-v5" or doc.get("status") != "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED":
        raise RuntimeError("INVENTORY_STATUS_REFUSED")
    flags = ("upload_started", "archive_created", "full_get_verified", "local_removal_performed", "query_invoked",
             "dispatch_authorized", "deployment_authorized", "campaign_admission", "reserve_paths_included",
             "source_objects_included", "trace_payloads_included", "scientific_measurements_included")
    if any(doc.get("scope", {}).get(k) is not False for k in flags):
        raise RuntimeError("INVENTORY_FORBIDDEN_SCOPE_FLAG")
    if doc.get("current_strict_result_ref", {}).get("path") != STRICT_REF["path"]:
        raise RuntimeError("STRICT_RESULT_PATH_MISMATCH")
    strict_path = require_nonsymlink_path(CAP / STRICT_REF["path"], CAP)
    strict_raw = strict_path.read_bytes()
    strict = json.loads(strict_raw)
    if ref(strict_path) != doc["current_strict_result_ref"] or strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_RESULT_DRIFT")
    proofs = strict.get("binding", {}).get("proof_refs", [])
    proof_paths = {x.get("path") for x in proofs if isinstance(x, dict)}
    if len(proofs) != 36 or len(proof_paths) != 36 or doc.get("current_strict_proof_ref_count") != 36 or sorted(proof_paths) != doc.get("current_strict_proof_paths"):
        raise RuntimeError("CURRENT_STRICT_PROOF_SET_DRIFT")

    build_path = require_nonsymlink_path(CAP / ACTIVE_BUILD_REF_PATH, CAP)
    build_raw = build_path.read_bytes()
    build = json.loads(build_raw)
    if ref(build_path) != doc.get("current_build_manifest_ref") or build.get("source_freeze_sha256") != doc.get("current_controller_source_freeze_sha256"):
        raise RuntimeError("CURRENT_BUILD_REF_DRIFT")

    v4_path = require_nonsymlink_path(CAP / V4_INVENTORY_REL, CAP)
    v4_raw = v4_path.read_bytes()
    if hashlib.sha256(v4_raw).hexdigest() != V4_INVENTORY_SHA:
        raise RuntimeError("V4_PROTECTED_BASE_DRIFT")
    v4 = json.loads(v4_raw)
    if doc.get("current_w_protected_prefixes") != v4.get("current_w_protected_prefixes"):
        raise RuntimeError("CURRENT_W_PROTECTED_PREFIX_DRIFT")

    prior_paths = set()
    expected_prior_refs = []
    for rel, expected in PRIOR_INVENTORY_REFS:
        p = require_nonsymlink_path(CAP / rel, CAP)
        raw_prior = p.read_bytes()
        actual_ref = {"path": rel, "bytes": len(raw_prior), "sha256": hashlib.sha256(raw_prior).hexdigest()}
        if actual_ref["sha256"] != expected:
            raise RuntimeError("PRIOR_INVENTORY_DRIFT:" + rel)
        expected_prior_refs.append(actual_ref)
        prior_doc = json.loads(raw_prior)
        for row in prior_doc.get("members", []) + prior_doc.get("excluded_and_retained_locally", []):
            if isinstance(row, dict) and isinstance(row.get("path"), str):
                prior_paths.add(row["path"])
    if doc.get("previous_inventory_refs") != expected_prior_refs or doc.get("previous_inventory_paths_kept_local_count") != len(prior_paths):
        raise RuntimeError("PRIOR_INVENTORY_BINDING_DRIFT")

    current_paths = native_paths(build)
    if sorted(current_paths) != doc.get("current_native_paths_protected"):
        raise RuntimeError("CURRENT_NATIVE_PATH_SET_DRIFT")
    native_expected = (
        (build["worker_package_path"], build["package_sha256"]),
        (build["telemetry_layer_path"], build["telemetry_layer_sha256"]),
        (posixpath.join(build["lambda_dir"], "bootstrap/bootstrap"), build["bootstrap_sha256"]),
        (posixpath.join(build["lambda_dir"], "telemetry-extension/bootstrap"), build["extension_sha256"]),
        (posixpath.join(posixpath.dirname(build["lambda_dir"]), "telemetry-limit-launcher"), build["launcher_sha256"]),
    )
    native_rows = []
    for rel, expected_sha in native_expected:
        p = require_nonsymlink_path(CAP / rel, CAP)
        size, digest = sha_file(p)
        if digest != expected_sha:
            raise RuntimeError("CURRENT_NATIVE_ARTIFACT_DRIFT:" + rel)
        native_rows.append({"path": rel, "bytes": size, "sha256": digest})
    if native_rows != doc.get("current_native_artifact_refs"):
        raise RuntimeError("CURRENT_NATIVE_REF_SET_DRIFT")

    toolchain_paths = set()
    def collect_tool_paths(value):
        if isinstance(value, dict):
            if isinstance(value.get("path"), str):
                toolchain_paths.add(value["path"])
            for child in value.values():
                collect_tool_paths(child)
        elif isinstance(value, list):
            for child in value:
                collect_tool_paths(child)
    collect_tool_paths(build.get("build_toolchain", {}))
    if sorted(toolchain_paths) != doc.get("current_toolchain_input_paths"):
        raise RuntimeError("TOOLCHAIN_INPUT_PATH_SET_DRIFT")

    index_ref = doc.get("current_runtime99_index_ref")
    index_path = require_nonsymlink_path(CAP / INDEX_REL, CAP)
    index_raw = index_path.read_bytes()
    if index_ref != {"path": INDEX_REL, "bytes": len(index_raw), "sha256": hashlib.sha256(index_raw).hexdigest()}:
        raise RuntimeError("RUNTIME99_INDEX_REF_DRIFT")
    index = json.loads(index_raw)
    generation = index.get("generation", {})
    if (generation.get("source_freeze_sha256") != "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
            or generation.get("build_manifest_sha256") != "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
            or generation.get("worker_package_sha256") != build.get("package_sha256")
            or generation.get("telemetry_layer_sha256") != build.get("telemetry_layer_sha256")):
        raise RuntimeError("RUNTIME99_INDEX_GENERATION_DRIFT")
    if any(row.get("package_sha256") != build.get("package_sha256") for row in index.get("functions", [])):
        raise RuntimeError("RUNTIME99_PACKAGE_IDENTITY_DRIFT")

    validate_member_rows(doc, prior_paths | proof_paths | current_paths | toolchain_paths)
    return doc, raw


def validate_member_rows(doc: dict, protected_paths: set[str]) -> None:
    members = doc.get("members")
    if not isinstance(members, list) or len(members) != 22 or doc.get("member_count") != 22:
        raise RuntimeError("MANIFEST_MEMBER_COUNT_MISMATCH")
    paths = []
    total = 0
    for row in members:
        rel = row.get("path") if isinstance(row, dict) else None
        if not isinstance(rel, str) or rel.startswith("/") or "\\" in rel or posixpath.normpath(rel) != rel or any(part in {"", ".", "..", "reserve", "sealed-reserve"} for part in rel.split("/")):
            raise RuntimeError("MANIFEST_UNSAFE_MEMBER_PATH")
        if not rel.startswith(ALLOWED_MEMBER_ROOTS):
            raise RuntimeError("MANIFEST_MEMBER_OUTSIDE_ALLOWED_ROOT")
        if set(pathlib.PurePosixPath(rel).parts) & {"raw", "trace", "traces", "s3-objects", "lineitem", "parquet", "results", "result", "capture", "source", "objects"}:
            raise RuntimeError("MANIFEST_FORBIDDEN_MEMBER_CLASS")
        if rel in protected_paths or any(rel.startswith(prefix) for prefix in PROTECTED_PREFIXES):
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
                or st.st_dev != row.get("device") or st.st_ino != row.get("inode")
                or row.get("kind") not in {"elf", "zip"}):
            raise RuntimeError("MANIFEST_MEMBER_NOT_PRIVATE_REGULAR_FILE")
        paths.append(rel)
        total += row["bytes"]
    if paths != sorted(set(paths)) or total != 391718533 or doc.get("logical_bytes") != total or total > MAX_RAW_BYTES:
        raise RuntimeError("MANIFEST_MEMBER_ORDER_OR_TOTAL_MISMATCH")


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
    if review.get("schema_version") != "inactive-build-artifact-preservation-root-review-v5" or review.get("status") != "ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_MULTIPART_PRESERVATION_V5":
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
    if (not isinstance(key, str) or not key.startswith(key_prefix) or not key.endswith("/inactive-build-artifacts-v5.tar.gz")
            or review.get("key_prefix") != key_prefix or review.get("max_member_count") != len(doc["members"])
            or review.get("max_logical_bytes") != doc["logical_bytes"] or not 0 < review.get("max_archive_bytes", 0) <= MAX_ARCHIVE_BYTES
            or review.get("max_raw_bytes") != MAX_RAW_BYTES):
        raise RuntimeError("ROOT_REVIEW_SCOPE_MISMATCH")
    uuid_part = key[len(key_prefix):-len("/inactive-build-artifacts-v5.tar.gz")]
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
        raise RuntimeError("RECEIPT_DIR_OUTSIDE_V5_ROOT")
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
        "operation": "inactive-build-artifact-preservation-upload-v5",
        "inventory_ref": expected_manifest_ref,
        "review_ref": {"path": review_path.relative_to(CAP).as_posix(), "bytes": len(review_raw), "sha256": review_sha},
        "uploader_ref": expected_source_ref, "bucket": AWS_BUCKET, "key": key,
        "part_size": PART_SIZE, "max_objects": 1, "max_member_count": len(doc["members"]),
        "max_logical_bytes": doc["logical_bytes"],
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
            {"inventory-sha256": manifest_sha, "retention-scope": "inactive-build-artifact-preservation-v5"},
            receipt_dir / "operations.jsonl", receipt_dir / "upload-started.json", manifest_sha)
        upload_result = stream_multipart_and_complete(doc, s3, AWS_BUCKET, key, upload_id, receipt_dir / "operations.jsonl", review["max_archive_bytes"])
        stream_summary = upload_result["stream"]
        # A single conditional complete; no retry or abort on ambiguous outcome.
        result = upload_result["complete_response"]
        out = {"status": "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING", "bucket": AWS_BUCKET, "key": key, "etag": result.get("ETag"), "version_id": result.get("VersionId"), "archive_bytes": stream_summary["bytes"], "archive_sha256": stream_summary["sha256"], "inventory_sha256": manifest_sha, "member_count": len(doc["members"]), "logical_bytes": doc["logical_bytes"], "object_count": 1, "upload_id": upload_id, "local_removal": False, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "native_recompiled_by_archiver": False}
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
        print(json.dumps({"status": "LOCAL_INVENTORY_AND_MEMBER_BYTES_VERIFIED_NO_UPLOAD", "inventory_sha256": INVENTORY_SHA, "member_count": len(doc["members"]), "logical_bytes": doc["logical_bytes"], "local_removal": False, "upload_performed": False}, sort_keys=True))
        return 0
    if args.command == "estimate":
        doc = build_inventory()
        sink = CountingSink()
        stream_tar(doc, sink)
        print(json.dumps({"status": "EXACT_ARCHIVE_ENCODING_COUNTED_NO_LOCAL_ARCHIVE_NO_UPLOAD", "inventory_sha256": INVENTORY_SHA, "member_count": len(doc["members"]), "raw_logical_bytes": doc["logical_bytes"], "compressed_bytes": sink.total, "compressed_sha256": sink.sha.hexdigest(), "max_compressed_bytes": MAX_ARCHIVE_BYTES, "archive_written": False, "upload_performed": False, "local_removal_performed": False}, sort_keys=True))
        return 0
    doc, raw = load_exact_manifest(pathlib.Path(args.manifest), args.manifest_sha256)
    if args.execute:
        result = reviewed_upload(pathlib.Path(args.manifest), args.manifest_sha256, pathlib.Path(args.review), args.review_sha256, pathlib.Path(args.receipt_dir))
        print(json.dumps(result, sort_keys=True))
        return 0
    print(json.dumps({"status": "DRY_RUN_SCOPE_VALIDATED_NO_UPLOAD", "inventory_sha256": hashlib.sha256(raw).hexdigest(), "member_count": len(doc["members"]), "logical_bytes": doc["logical_bytes"], "bucket": args.bucket, "region": args.region}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"RETIRED_CACHE_RETENTION_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
