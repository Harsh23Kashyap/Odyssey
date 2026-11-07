#!/usr/bin/env python3
"""Prepare a bounded inventory or stream a reviewed cache archive to S3.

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

CAP = pathlib.Path(__file__).resolve().parents[3]
QDIR = CAP / "Q/retired-build-cache-retention-v1/v2"
ROOTS = (
    "evidence/build/full-bootstrap-x86-v3",
    "evidence/build/full-truststore-candidate-v1",
    "evidence/build/output-role-candidate",
)
STRICT_REF = {
    "path": "Q/runtime99-controller-allowlist-v23/strict-source-transition-result-v1.json",
    "schema": "runtime99-controller-source-transition-result-v1",
}
ACTIVE_BUILD_REF_PATH = "evidence/build/manifest.json"
PROTECTED_PREFIXES = (
    "evidence/build/artifacts/7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d/",
    "evidence/qualification/current-output-w-functional-42305368965/",
    "evidence/qualification/current-output-w-rebuild-v1/",
    "evidence/qualification/current-output-w-registered-qualification-v17/",
    "evidence/qualification/current-output-w-registered-qualification-v18/",
    "evidence/qualification/current-output-w-registered-qualification-v19/",
)
ARCHIVE_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/retired-build-cache-v2"
PART_SIZE = 8 * 1024 * 1024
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


def safe_rel(root: pathlib.Path, path: pathlib.Path) -> str:
    return path.relative_to(root).as_posix()


def build_inventory() -> dict:
    cap_real = CAP.resolve(strict=True)
    members = []
    total = 0
    for relroot in ROOTS:
        root = CAP / relroot
        if not root.is_dir() or root.is_symlink():
            raise RuntimeError(f"EXPECTED_REAL_DIRECTORY:{relroot}")
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            d = pathlib.Path(dirpath)
            for name in sorted(dirs):
                p = d / name
                if p.is_symlink():
                    raise RuntimeError(f"SYMLINK_DIRECTORY_REFUSED:{p}")
            for name in sorted(files):
                p = d / name
                rel = safe_rel(CAP, p)
                if any(rel.startswith(prefix) for prefix in PROTECTED_PREFIXES):
                    raise RuntimeError(f"PROTECTED_PATH_IN_SELECTION:{rel}")
                st = p.lstat()
                if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                    raise RuntimeError(f"NONREGULAR_OR_HARDLINK_REFUSED:{rel}")
                resolved = p.resolve(strict=True)
                resolved.relative_to(cap_real)
                n, digest = sha_file(p)
                if n != st.st_size:
                    raise RuntimeError(f"FILE_CHANGED_WHILE_HASHING:{rel}")
                members.append({
                    "path": rel,
                    "bytes": n,
                    "sha256": digest,
                    "mode": stat.S_IMODE(st.st_mode),
                    "mtime_ns": st.st_mtime_ns,
                    "uid": st.st_uid,
                    "gid": st.st_gid,
                    "device": st.st_dev,
                    "inode": st.st_ino,
                })
                total += n
    members.sort(key=lambda x: x["path"])
    strict_path = CAP / STRICT_REF["path"]
    strict_raw = strict_path.read_bytes()
    strict = json.loads(strict_raw)
    if strict.get("status") != "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION":
        raise RuntimeError("CURRENT_STRICT_RESULT_STATUS_MISMATCH")
    proof_refs = strict.get("binding", {}).get("proof_refs", [])
    for ref in proof_refs:
        refpath = ref.get("path") if isinstance(ref, dict) else ref
        if isinstance(refpath, str) and any(refpath == root or refpath.startswith(root + "/") for root in ROOTS):
            raise RuntimeError(f"SELECTED_CACHE_IS_CURRENT_STRICT_PROOF:{refpath}")
    active_raw = (CAP / ACTIVE_BUILD_REF_PATH).read_bytes()
    active = json.loads(active_raw)
    lam = active["lambda_dir"]
    active_files = (
        (active["worker_package_path"], active["package_sha256"]),
        (active["telemetry_layer_path"], active["telemetry_layer_sha256"]),
        (lam + "/bootstrap/bootstrap", active["bootstrap_sha256"]),
        (lam + "/telemetry-extension/bootstrap", active["extension_sha256"]),
        (str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher"), active["launcher_sha256"]),
    )
    protected_active = []
    for path, expected_sha in active_files:
        n, digest = sha_file(CAP / path)
        if digest != expected_sha:
            raise RuntimeError(f"ACTIVE_NATIVE_ARTIFACT_DRIFT:{path}")
        protected_active.append({"path": path, "bytes": n, "sha256": digest})
    manifest = {
        "schema_version": "retired-build-cache-retention-manifest-v2",
        "status": "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "selection": list(ROOTS),
        "member_count": len(members),
        "logical_bytes": total,
        "members": members,
        "current_strict_result_ref": {
            "path": STRICT_REF["path"],
            "bytes": len(strict_raw),
            "sha256": hashlib.sha256(strict_raw).hexdigest(),
            "status": strict.get("status"),
        },
        "current_native_build_manifest_ref": {"path": ACTIVE_BUILD_REF_PATH, "bytes": len(active_raw), "sha256": hashlib.sha256(active_raw).hexdigest()},
        "protected_current_native_artifacts": protected_active,
        "direct_current_strict_proof_overlap": False,
        "protected_prefixes": list(PROTECTED_PREFIXES),
        "archive_key_prefix": ARCHIVE_PREFIX,
        "upload_policy": {
            "multipart_part_bytes": PART_SIZE,
            "complete_only_after_all_members_and_tar_producer_succeed": True,
            "local_archive_file_created": False,
            "local_files_removed": False,
            "upload_performed": False,
        },
    }
    return manifest


def dump_manifest(path: pathlib.Path) -> None:
    manifest = build_inventory()
    raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"manifest_path": str(path), "manifest_bytes": len(raw), "manifest_sha256": hashlib.sha256(raw).hexdigest(), "members": manifest["member_count"], "logical_bytes": manifest["logical_bytes"], "status": manifest["status"]}, sort_keys=True))


def load_exact_manifest(path: pathlib.Path, expected_sha: str) -> tuple[dict, bytes]:
    require_nonsymlink_path(path, CAP)
    raw = path.read_bytes()
    got = hashlib.sha256(raw).hexdigest()
    if got != expected_sha:
        raise RuntimeError("MANIFEST_SHA_MISMATCH")
    doc = json.loads(raw)
    if doc.get("schema_version") != "retired-build-cache-retention-manifest-v2" or doc.get("status") != "LOCAL_INVENTORY_PREPARED_NOT_UPLOADED_NOT_RELEASED":
        raise RuntimeError("MANIFEST_STATUS_REFUSED")
    if doc.get("selection") != list(ROOTS) or doc.get("direct_current_strict_proof_overlap") is not False:
        raise RuntimeError("MANIFEST_SCOPE_REFUSED")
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
    for proof in strict_proofs:
        proof_path = proof.get("path") if isinstance(proof, dict) else proof
        if isinstance(proof_path, str) and any(proof_path == root or proof_path.startswith(root + "/") for root in ROOTS):
            raise RuntimeError("SELECTED_CACHE_BECAME_CURRENT_STRICT_PROOF")
    active_ref = doc.get("current_native_build_manifest_ref")
    active_raw = (CAP / ACTIVE_BUILD_REF_PATH).read_bytes()
    if active_ref != {"path": ACTIVE_BUILD_REF_PATH, "bytes": len(active_raw), "sha256": hashlib.sha256(active_raw).hexdigest()}:
        raise RuntimeError("ACTIVE_BUILD_MANIFEST_DRIFT")
    active = json.loads(active_raw)
    lam = active["lambda_dir"]
    expected_active = (
        (active["worker_package_path"], active["package_sha256"]),
        (active["telemetry_layer_path"], active["telemetry_layer_sha256"]),
        (lam + "/bootstrap/bootstrap", active["bootstrap_sha256"]),
        (lam + "/telemetry-extension/bootstrap", active["extension_sha256"]),
        (str(pathlib.PurePosixPath(lam).parent / "telemetry-limit-launcher"), active["launcher_sha256"]),
    )
    actual_active = []
    for active_path, expected_sha in expected_active:
        n, digest = sha_file(CAP / active_path)
        if digest != expected_sha:
            raise RuntimeError("ACTIVE_NATIVE_ARTIFACT_DRIFT")
        actual_active.append({"path": active_path, "bytes": n, "sha256": digest})
    if actual_active != doc.get("protected_current_native_artifacts"):
        raise RuntimeError("PROTECTED_ACTIVE_NATIVE_REF_MISMATCH")
    members = doc.get("members")
    if not isinstance(members, list) or len(members) != doc.get("member_count"):
        raise RuntimeError("MANIFEST_MEMBER_COUNT_MISMATCH")
    paths = []
    total = 0
    for row in members:
        rel = row.get("path") if isinstance(row, dict) else None
        if not isinstance(rel, str) or rel.startswith("/") or "\\" in rel or posixpath.normpath(rel) != rel or any(part in {"", ".", "..", "reserve", "sealed-reserve"} for part in rel.split("/")):
            raise RuntimeError("MANIFEST_UNSAFE_MEMBER_PATH")
        if not any(rel.startswith(root + "/") for root in ROOTS) or any(rel.startswith(p) for p in PROTECTED_PREFIXES):
            raise RuntimeError("MANIFEST_MEMBER_OUTSIDE_APPROVED_ROOTS")
        p = CAP / rel
        current = CAP
        for part in pathlib.PurePosixPath(rel).parts:
            current = current / part
            if current.is_symlink():
                raise RuntimeError("MANIFEST_MEMBER_SYMLINK_COMPONENT")
        st = p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise RuntimeError("MANIFEST_MEMBER_NOT_PRIVATE_REGULAR_FILE")
        if st.st_size != row.get("bytes") or stat.S_IMODE(st.st_mode) != row.get("mode"):
            raise RuntimeError("MANIFEST_MEMBER_STAT_MISMATCH")
        paths.append(rel)
        total += row["bytes"]
    if paths != sorted(set(paths)) or total != doc.get("logical_bytes"):
        raise RuntimeError("MANIFEST_MEMBER_ORDER_OR_TOTAL_MISMATCH")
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


class MultipartStream:
    """Small sequential multipart sink. It never retries or completes on error."""
    def __init__(self, client, bucket: str, key: str, upload_id: str, receipt_path: pathlib.Path, part_size: int = PART_SIZE, max_bytes: int = 1024 * 1024 * 1024):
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


def reviewed_upload(manifest_path: pathlib.Path, manifest_sha: str, review_path: pathlib.Path, review_sha: str, receipt_dir: pathlib.Path) -> dict:
    doc, manifest_raw = load_exact_manifest(manifest_path, manifest_sha)
    verify_member_sources(doc)
    require_nonsymlink_path(review_path, CAP)
    review_raw = review_path.read_bytes()
    if hashlib.sha256(review_raw).hexdigest() != review_sha:
        raise RuntimeError("ROOT_REVIEW_SHA_MISMATCH")
    review = json.loads(review_raw)
    if review.get("schema_version") != "retired-build-cache-retention-root-review-v2" or review.get("status") != "ROOT_REVIEWED_EXACT_BUILD_CACHE_MULTIPART_PRESERVATION_V2":
        raise RuntimeError("ROOT_REVIEW_STATUS_REFUSED")
    expected_manifest_ref = {"path": manifest_path.relative_to(CAP).as_posix(), "bytes": len(manifest_raw), "sha256": manifest_sha}
    expected_source_ref = ref(pathlib.Path(__file__).resolve())
    for key, expected in (("manifest_ref", expected_manifest_ref), ("uploader_ref", expected_source_ref)):
        if review.get(key) != expected:
            raise RuntimeError(f"ROOT_REVIEW_{key.upper()}_MISMATCH")
    if review.get("profile") != AWS_PROFILE or review.get("region") != AWS_REGION or review.get("bucket") != AWS_BUCKET or review.get("account") != AWS_ACCOUNT:
        raise RuntimeError("ROOT_REVIEW_AWS_TARGET_MISMATCH")
    key_prefix = f"{ARCHIVE_PREFIX}/{manifest_sha}/"
    key = review.get("key")
    if (not isinstance(key, str) or not key.startswith(key_prefix) or not key.endswith("/build-caches.tar.gz")
            or review.get("key_prefix") != key_prefix or review.get("max_member_count") != doc["member_count"]
            or review.get("max_logical_bytes") != doc["logical_bytes"] or not 0 < review.get("max_archive_bytes", 0) <= 1024 * 1024 * 1024):
        raise RuntimeError("ROOT_REVIEW_SCOPE_MISMATCH")
    uuid_part = key[len(key_prefix):-len("/build-caches.tar.gz")]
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
    identity = sts.get_caller_identity()
    if identity.get("Account") != AWS_ACCOUNT or not review.get("principal_arn") or identity.get("Arn") != review["principal_arn"]:
        raise RuntimeError("AWS_CALLER_IDENTITY_REFUSED")
    s3 = session.client("s3", region_name=AWS_REGION, config=Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 1, "mode": "standard"}, s3={"addressing_style": "path"}))
    append_receipt(receipt_dir / "operations.jsonl", {"status": "STARTED", "operation": "bounded-build-cache-multipart-upload-v2", "manifest_ref": expected_manifest_ref, "review_ref": {"path": review_path.relative_to(CAP).as_posix(), "bytes": len(review_raw), "sha256": review_sha}, "uploader_ref": expected_source_ref, "bucket": AWS_BUCKET, "key": key, "account": identity["Account"], "principal_arn": identity["Arn"], "started_utc": datetime.now(timezone.utc).isoformat(), "part_size": PART_SIZE, "max_objects": 1, "max_member_count": doc["member_count"], "max_logical_bytes": doc["logical_bytes"], "local_removal": False, "query_invoked": False})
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
        create = s3.create_multipart_upload(Bucket=AWS_BUCKET, Key=key, ExpectedBucketOwner=AWS_ACCOUNT, ContentType="application/gzip", Metadata={"manifest-sha256": manifest_sha, "retention-scope": "historical-build-cache"})
        upload_id = create["UploadId"]
        atomic_receipt(receipt_dir / "upload-started.json", {"status": "MULTIPART_STARTED_NOT_COMPLETE", "bucket": AWS_BUCKET, "key": key, "upload_id": upload_id, "manifest_sha256": manifest_sha, "created_utc": datetime.now(timezone.utc).isoformat()})
        upload_result = stream_multipart_and_complete(doc, s3, AWS_BUCKET, key, upload_id, receipt_dir / "operations.jsonl", review["max_archive_bytes"])
        stream_summary = upload_result["stream"]
        # A single conditional complete; no retry or abort on ambiguous outcome.
        result = upload_result["complete_response"]
        out = {"status": "MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING", "bucket": AWS_BUCKET, "key": key, "etag": result.get("ETag"), "version_id": result.get("VersionId"), "archive_bytes": stream_summary["bytes"], "archive_sha256": stream_summary["sha256"], "manifest_sha256": manifest_sha, "member_count": doc["member_count"], "logical_bytes": doc["logical_bytes"], "object_count": 1, "upload_id": upload_id, "local_removal": False, "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False, "native_recompiled_by_archiver": False}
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
    p = sub.add_parser("prepare", help="hash and write exact local inventory only")
    p.add_argument("--output", default=str(QDIR / "manifest-v2.json"))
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
    if args.command == "prepare":
        dump_manifest(pathlib.Path(args.output))
        return 0
    doc, raw = load_exact_manifest(pathlib.Path(args.manifest), args.manifest_sha256)
    if args.execute:
        result = reviewed_upload(pathlib.Path(args.manifest), args.manifest_sha256, pathlib.Path(args.review), args.review_sha256, pathlib.Path(args.receipt_dir))
        print(json.dumps(result, sort_keys=True))
        return 0
    print(json.dumps({"status": "DRY_RUN_SCOPE_VALIDATED_NO_UPLOAD", "manifest_sha256": hashlib.sha256(raw).hexdigest(), "member_count": doc["member_count"], "logical_bytes": doc["logical_bytes"], "bucket": args.bucket, "region": args.region}, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"RETIRED_CACHE_RETENTION_REFUSED:{type(exc).__name__}:{exc}", file=sys.stderr)
        raise SystemExit(2)
