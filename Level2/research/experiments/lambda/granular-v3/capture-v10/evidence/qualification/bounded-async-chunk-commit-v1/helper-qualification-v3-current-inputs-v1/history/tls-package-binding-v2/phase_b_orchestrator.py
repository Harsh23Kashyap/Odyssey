"""Root-reviewed AL2023 Phase B orchestrator. No data query or cloud API calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid

import sys
sys.dont_write_bytecode = True
PHASE_B_DRIVER_DIR = Path(__file__).resolve().parent.parent / "helper-qualification-v3-runner-v1"
sys.path.insert(0, str(PHASE_B_DRIVER_DIR))
import phase_b_driver

HERE = Path(__file__).resolve().parent
POLICY = HERE / "runner-policy-v2.json"
CANDIDATE = HERE / "candidate.json"
EXPECTED_CANDIDATE_SHA256 = "faef92e68488ca9b06938122edfa26a8da1955c71247396bd274ee1df20dee9d"
MAX_REVIEW_BYTES = 256 * 1024
MAX_OVERLAY_FILES = 20_000
MAX_OVERLAY_BYTES = 2 * 1024 * 1024 * 1024
CONTAINER_TIMEOUT_SECONDS = 300
CONTAINER_IMAGE_ID = "sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
IMAGE_SHA256 = "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"
IMAGE_CONFIG_SHA256 = "5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
IMAGE_IDENTITY_PROOF_SHA256 = "5a497a84743c05db76dad00c0bc41798b45f87f03f6270b3a983d12a3aace43b"
OVERLAY_SHA256 = "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
HISTORICAL_HELPER_SHA256 = "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
PRODUCTION_SOURCE_PATHS = (
    "Cargo.toml", "Cargo.lock", "python/exporter_memory_fixture.py",
    "python/remote_trace_protocol_fixture.py", "python/helper_capture.py",
    "python/actions.py", "src/bin/telemetry_extension.rs",
    "src/bin/worker_remote_trace.rs", "src/worker_chunk_ipc.rs",
    "src/bin/remote_trace_session.rs", "src/collector_s3.rs", "src/resources.rs",
    "src/s3.rs", "src/lib.rs", "src/bin/telemetry_extension_main.rs",
    "src/bin/telemetry_process_limit.rs", "src/bin/telemetry_limit_launcher.c",
    "src/bin/telemetry_extension_allocator.rs", "src/resources/target_process.rs",
    "src/telemetry_allocations.rs", "crates/granular-trace/Cargo.toml",
    "crates/granular-trace/src/lib.rs", "crates/telemetry-fixed-heap/Cargo.toml",
    "crates/telemetry-fixed-heap/src/lib.rs", "crates/telemetry-shared-ring/Cargo.toml",
    "crates/telemetry-shared-ring/src/lib.rs",
)
OPTIONAL_PRODUCTION_SOURCE_PATHS = ("src/bin/remote_query_probe.rs",)


class Refusal(RuntimeError):
    pass


def selected_candidate(root: Path, candidate_path: Path) -> Path:
    root = Path(root).resolve(strict=True)
    candidate_path = Path(candidate_path)
    if not candidate_path.is_absolute():
        candidate_path = root / candidate_path
    expected = CANDIDATE.resolve(strict=True)
    try:
        selected = candidate_path.resolve(strict=True)
        selected.relative_to(root)
    except (OSError, ValueError) as error:
        raise Refusal("CANDIDATE_PATH_UNSAFE") from error
    if selected != expected:
        raise Refusal("CANDIDATE_PATH_NOT_ALLOWLISTED")
    if sha_file(selected) != EXPECTED_CANDIDATE_SHA256:
        raise Refusal("CANDIDATE_SHA_MISMATCH")
    return selected


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path, cap: int = MAX_REVIEW_BYTES) -> tuple[dict, bytes]:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise Refusal("REVIEW_NOT_REGULAR")
    before = path.stat()
    if not 0 < before.st_size <= cap:
        raise Refusal("REVIEW_SIZE")
    raw = path.read_bytes()
    after = path.stat()
    if len(raw) != before.st_size or (before.st_dev, before.st_ino, before.st_size,
            before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise Refusal("REVIEW_CHANGED_DURING_READ")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise Refusal("REVIEW_JSON") from error
    if not isinstance(value, dict):
        raise Refusal("REVIEW_OBJECT_REQUIRED")
    return value, raw


def safe_relative(root: Path, value: object, *, must_be_dir: bool = False) -> Path:
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise Refusal("PATH_MUST_BE_RELATIVE")
    root = Path(root).resolve(strict=True)
    if value == "." and must_be_dir:
        return root
    parts = Path(value).parts
    if any(part in ("", ".", "..") or part.lower() in ("reserve", "sealed-reserve")
           for part in parts):
        raise Refusal("PATH_COMPONENT_REJECTED")
    cursor = root
    for part in parts:
        cursor = cursor / part
        info = cursor.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise Refusal("PATH_SYMLINK")
    if must_be_dir and not cursor.is_dir():
        raise Refusal("DIRECTORY_REQUIRED")
    if not must_be_dir and not cursor.is_file():
        raise Refusal("FILE_REQUIRED")
    try:
        cursor.resolve(strict=True).relative_to(root)
    except ValueError as error:
        raise Refusal("PATH_ESCAPES_ROOT") from error
    return cursor.resolve(strict=True)


def new_output_path(root: Path, value: str) -> Path:
    if not isinstance(value, str) or Path(value).is_absolute():
        raise Refusal("OUTPUT_PATH_RELATIVE_REQUIRED")
    path = Path(value)
    if any(part in ("", ".", "..") or part.lower() in ("reserve", "sealed-reserve")
           for part in path.parts):
        raise Refusal("OUTPUT_PATH_COMPONENT_REJECTED")
    parent_rel = Path(*path.parts[:-1]).as_posix() if len(path.parts) > 1 else "."
    parent = safe_relative(root, parent_rel, must_be_dir=True)
    target = parent / path.name
    if target.exists() or target.is_symlink():
        raise Refusal("OUTPUT_PATH_ALREADY_EXISTS")
    return target


def verify_production_sources(root: Path, source_root: Path, generation_ref: dict) -> dict:
    generation_path = safe_relative(root, generation_ref.get("path"), must_be_dir=False)
    generation, _ = read_json(generation_path, 32 * 1024 * 1024)
    if generation.get("status") != "FROZEN" or type(generation.get("artifacts")) is not list:
        raise Refusal("SOURCE_GENERATION_NOT_FROZEN")
    artifacts = generation["artifacts"]
    if not artifacts or len(artifacts) > 100_000:
        raise Refusal("SOURCE_GENERATION_ARTIFACT_COUNT")
    by_path = {}
    for row in artifacts:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise Refusal("SOURCE_GENERATION_ROW")
        if row["path"] in by_path:
            raise Refusal("SOURCE_GENERATION_DUPLICATE_PATH")
        by_path[row["path"]] = row
    selected = list(PRODUCTION_SOURCE_PATHS)
    selected.extend(path for path in OPTIONAL_PRODUCTION_SOURCE_PATHS if path in by_path)
    checked = []
    for rel in selected:
        row = by_path.get(rel)
        if (not isinstance(row, dict) or type(row.get("bytes")) is not int
                or row["bytes"] < 0 or not isinstance(row.get("sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise Refusal(f"FROZEN_SOURCE_ROW_MISSING_OR_INVALID:{rel}")
        path = safe_relative(source_root, rel, must_be_dir=False)
        info = path.stat()
        digest = sha_file(path)
        if info.st_size != row["bytes"] or digest != row["sha256"]:
            raise Refusal(f"FROZEN_SOURCE_BYTES_MISMATCH:{rel}")
        checked.append({"path": rel, "bytes": info.st_size, "sha256": digest,
                        "mode": stat.S_IMODE(info.st_mode)})
    canonical = json.dumps(checked, sort_keys=True, separators=(",", ":")).encode()
    return {"count": len(checked), "files": checked,
            "selected_sha256": hashlib.sha256(canonical).hexdigest()}


def validate_loaded_image_identity(output: str, expected_id: str) -> None:
    if not isinstance(output, str) or len(output) > 4096:
        raise Refusal("PINNED_IMAGE_INSPECT_OUTPUT")
    fields=output.strip().split("|")
    if fields != [expected_id, "linux", "amd64"]:
        raise Refusal("PINNED_IMAGE_IDENTITY_MISMATCH")


def validate_execution_review(root: Path, review_path: Path, preflight: dict,
                              candidate_path: Path, input_review_path: Path, source_manifest_sha: str,
                              source_root_rel: str, policy_path: Path = POLICY) -> dict:
    review_path = Path(review_path)
    if review_path.is_absolute():
        try:
            review_rel = review_path.resolve(strict=True).relative_to(
                Path(root).resolve(strict=True)).as_posix()
        except ValueError as error:
            raise Refusal("EXECUTION_REVIEW_OUTSIDE_ROOT") from error
    else:
        review_rel = review_path.as_posix()
    review_path = safe_relative(root, review_rel, must_be_dir=False)
    review, raw = read_json(review_path)
    policy_sha = sha_file(policy_path)
    expected = {
        "schema": "phase-b-execution-review-v2",
        "status": "ROOT_REVIEWED_PHASE_B_EXECUTION_V2",
        "execution_allowed": True,
        "scope": "AL2023_LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD",
        "input_review_sha256": sha_file(input_review_path),
        "candidate_sha256": sha_file(candidate_path),
        "source_manifest_sha256": source_manifest_sha,
        "source_generation_sha256": preflight["source_generation"]["sha256"],
        "production_source_root": source_root_rel,
        "runner_sha256": sha_file(Path(__file__)),
        "runner_policy_sha256": policy_sha,
        "helper_sha256": preflight["new_helper"]["sha256"],
        "helper_mode": preflight["new_helper"]["mode"],
        "launcher_sha256": preflight["launcher"]["sha256"],
        "launcher_mode": preflight["launcher"]["mode"],
        "probe_sha256": preflight["synthetic_probe_elf"]["sha256"],
        "probe_mode": preflight["synthetic_probe_elf"]["mode"],
        "image_sha256": IMAGE_SHA256,
        "overlay_manifest_sha256": OVERLAY_SHA256,
        "image_id": CONTAINER_IMAGE_ID,
        "image_config_sha256": IMAGE_CONFIG_SHA256,
        "image_identity_proof_sha256": IMAGE_IDENTITY_PROOF_SHA256,
        "image_os": "linux",
        "image_architecture": "amd64",
        "healthy_rounds": 2,
        "healthy_events_per_round": 50_000,
        "fault_case": "trace_cap",
        "fault_rounds": 1,
    }
    for key, wanted in expected.items():
        if review.get(key) != wanted:
            raise Refusal(f"EXECUTION_REVIEW_BINDING:{key}")
    resources = review.get("container_resources")
    if resources != {"memory_bytes": 192 * 1024 * 1024,
                     "memory_swap_bytes": 192 * 1024 * 1024,
                     "cpus": 2, "pids": 96, "tmpfs_bytes": 96 * 1024 * 1024,
                     "user": "65534:65534", "network": "none",
                     "read_only_root": True, "cap_drop_all": True,
                     "no_new_privileges": True}:
        raise Refusal("EXECUTION_REVIEW_RESOURCE_CONTRACT")
    if review.get("main_admission") is not False or review.get("lambda_invocation") is not False:
        raise Refusal("EXECUTION_REVIEW_SCOPE_FLAG")
    review["review_sha256"] = hashlib.sha256(raw).hexdigest()
    return review


def verify_runtime_package(review: dict) -> Path:
    package = HERE / "runtime-package-v2"
    manifest_path = HERE / "runtime-package-manifest-v2.json"
    if sha_file(manifest_path) != review.get("runtime_package_manifest_sha256"):
        raise Refusal("RUNTIME_PACKAGE_MANIFEST_BINDING")
    manifest, _ = read_json(manifest_path, 1024 * 1024)
    rows = _member_rows(manifest.get("files"))
    actual = {}
    for current, dirs, files in os.walk(package, followlinks=False):
        for name in dirs:
            if (Path(current) / name).is_symlink():
                raise Refusal("RUNTIME_PACKAGE_DIRECTORY_SYMLINK")
        for name in files:
            path = Path(current) / name
            if path.is_symlink() or not path.is_file() or name.endswith(".pyc"):
                raise Refusal("RUNTIME_PACKAGE_FILE_TYPE")
            rel = path.relative_to(package).as_posix()
            info = path.stat()
            actual[rel] = {"path": rel, "bytes": info.st_size,
                           "sha256": sha_file(path), "mode": stat.S_IMODE(info.st_mode)}
    if actual != rows or "fixture/protocol_fixture.py" not in rows:
        raise Refusal("RUNTIME_PACKAGE_SOURCE_IDENTITY")
    if ("phase_b_driver.py" not in rows
            or sha_file(Path(phase_b_driver.__file__)) != rows["phase_b_driver.py"]["sha256"]):
        raise Refusal("OUTER_DRIVER_RUNTIME_SOURCE_BINDING")
    return package


def stage_verified_source_tree(source_root: Path, source_files: list[dict],
                               destination: Path) -> dict:
    source_root = Path(source_root).resolve(strict=True)
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise Refusal("SOURCE_STAGE_DESTINATION_EXISTS")
    destination.mkdir(mode=0o700, parents=False)
    total = 0
    staged = []
    for row in source_files:
        rel = row.get("path")
        source = safe_relative(source_root, rel, must_be_dir=False)
        if (type(row.get("bytes")) is not int or type(row.get("mode")) is not int
                or not isinstance(row.get("sha256"), str)):
            raise Refusal("SOURCE_STAGE_ROW")
        source_info = source.stat()
        if (source_info.st_size != row["bytes"]
                or stat.S_IMODE(source_info.st_mode) != row["mode"]
                or sha_file(source) != row["sha256"]):
            raise Refusal(f"SOURCE_STAGE_INPUT_CHANGED:{rel}")
        target = destination / rel
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        cursor = destination
        for part in Path(rel).parts[:-1]:
            cursor = cursor / part
            if cursor.is_symlink() or not cursor.is_dir():
                raise Refusal(f"SOURCE_STAGE_PARENT_UNSAFE:{rel}")
        digest = hashlib.sha256()
        copied = 0
        with source.open("rb") as inp, target.open("xb") as out:
            while block := inp.read(1024 * 1024):
                out.write(block)
                digest.update(block)
                copied += len(block)
                if copied > row["bytes"]:
                    raise Refusal(f"SOURCE_STAGE_GREW_DURING_COPY:{rel}")
        if copied != row["bytes"] or digest.hexdigest() != row["sha256"]:
            raise Refusal(f"SOURCE_STAGE_COPY_MISMATCH:{rel}")
        target.chmod(row["mode"])
        total += copied
        staged.append({"path": rel, "bytes": copied, "sha256": digest.hexdigest(),
                       "mode": row["mode"]})
    for current, dirs, files in os.walk(destination, topdown=False, followlinks=False):
        current_path = Path(current)
        for name in dirs:
            item = current_path / name
            if item.is_symlink() or not item.is_dir():
                raise Refusal("SOURCE_STAGE_SYMLINK_OR_NONDIR")
            item.chmod(0o555)
        current_path.chmod(0o555)
    for row in staged:
        copied_path = destination / row["path"]
        if sha_file(copied_path) != row["sha256"]:
            raise Refusal(f"SOURCE_STAGE_READBACK_MISMATCH:{row['path']}")
    raw = json.dumps(staged, sort_keys=True, separators=(",", ":")).encode()
    return {"status": "FIXED_FROZEN_SOURCE_FILES_STAGED",
            "file_count": len(staged), "bytes": total,
            "files_sha256": hashlib.sha256(raw).hexdigest(), "files": staged}


def _member_rows(rows: object) -> dict[str, dict]:
    if type(rows) is not list or not rows or len(rows) > MAX_OVERLAY_FILES:
        raise Refusal("OVERLAY_MEMBER_LIST")
    normalized = {}
    total = 0
    for row in rows:
        if not isinstance(row, dict):
            raise Refusal("OVERLAY_MEMBER_ROW")
        rel = row.get("path")
        size, digest, mode = row.get("bytes"), row.get("sha256"), row.get("mode")
        if not isinstance(rel, str) or rel in normalized:
            raise Refusal("OVERLAY_MEMBER_DUPLICATE")
        if (type(size) is not int or size < 0 or type(mode) is not int or mode < 0
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise Refusal("OVERLAY_MEMBER_METADATA")
        normalized[rel] = {"path": rel, "bytes": size, "sha256": digest, "mode": mode}
        total += size
        if total > MAX_OVERLAY_BYTES:
            raise Refusal("OVERLAY_TOTAL_SIZE_CAP")
    return normalized


def verify_overlay(root: Path, overlay_root_rel: object, members: object, directory_members: object = None) -> Path:
    overlay_root = safe_relative(root, overlay_root_rel, must_be_dir=True)
    reviewed = _member_rows(members)
    manifest = overlay_root / "overlay-files.sha256.json"
    if manifest.is_symlink() or not manifest.is_file() or sha_file(manifest) != OVERLAY_SHA256:
        raise Refusal("OVERLAY_MANIFEST_MISMATCH")
    manifest_doc, _ = read_json(manifest, 8 * 1024 * 1024)
    entries = manifest_doc.get("entries")
    if not isinstance(entries, list) or len(entries) > MAX_OVERLAY_FILES:
        raise Refusal("OVERLAY_PINNED_ENTRIES_SCHEMA")
    files = []
    for row in entries:
        if not isinstance(row, dict) or row.get("type") not in ("file", "directory"):
            raise Refusal("OVERLAY_PINNED_ENTRY_TYPE")
        if row["type"] == "file":
            mode = row.get("mode")
            if not isinstance(mode, str) or not re.fullmatch(r"0o[0-7]{3,4}", mode):
                raise Refusal("OVERLAY_PINNED_MODE")
            files.append({"path": row.get("path"), "bytes": row.get("bytes"),
                          "sha256": row.get("sha256"), "mode": int(mode, 8)})
    manifest_rows = _member_rows(files)
    if reviewed != manifest_rows:
        raise Refusal("OVERLAY_REVIEW_MANIFEST_ROWS_MISMATCH")
    if not isinstance(directory_members, list):
        raise Refusal("OVERLAY_DIRECTORY_REVIEW_REQUIRED")
    reviewed_dirs = {}
    for row in directory_members:
        if (not isinstance(row, dict) or not isinstance(row.get("path"), str)
                or type(row.get("mode")) is not int or row["path"] in reviewed_dirs):
            raise Refusal("OVERLAY_DIRECTORY_REVIEW_ROW")
        reviewed_dirs[row["path"]] = row["mode"]
    declared_dirs = {row["path"]: int(row["mode"], 8) for row in entries
                     if row["type"] == "directory"}
    if (set(reviewed_dirs) != set(declared_dirs) | {"bin", "lib", "lib/python3.12"}
            or any(reviewed_dirs.get(k) != v for k, v in declared_dirs.items())):
        raise Refusal("OVERLAY_DECLARED_DIRECTORY_BINDING")
    actual = {}
    actual_dirs = {}
    for current, dirs, files in os.walk(overlay_root, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirs):
            child = current_path / dirname
            info = child.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise Refusal("OVERLAY_DIRECTORY_SYMLINK")
            actual_dirs[child.relative_to(overlay_root).as_posix()] = stat.S_IMODE(info.st_mode)
        for filename in files:
            child = current_path / filename
            info = child.lstat()
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise Refusal("OVERLAY_NONREGULAR_MEMBER")
            rel = child.relative_to(overlay_root).as_posix()
            if rel == manifest.name:
                continue
            if rel.lower().split("/")[-1] in ("reserve", "sealed-reserve"):
                raise Refusal("OVERLAY_RESERVED_COMPONENT")
            if rel in actual:
                raise Refusal("OVERLAY_DUPLICATE_PATH")
            actual[rel] = child
            if len(actual) > MAX_OVERLAY_FILES:
                raise Refusal("OVERLAY_FILE_COUNT_CAP")
    if set(actual) != set(reviewed):
        raise Refusal("OVERLAY_EXTRA_OR_MISSING_FILE")
    for rel, path in actual.items():
        row = reviewed[rel]
        info = path.stat()
        if (info.st_size != row["bytes"] or stat.S_IMODE(info.st_mode) != row["mode"]
                or sha_file(path) != row["sha256"]):
            raise Refusal(f"OVERLAY_MEMBER_MISMATCH:{rel}")
    if actual_dirs != reviewed_dirs or stat.S_IMODE(overlay_root.stat().st_mode) != 0o755:
        raise Refusal("OVERLAY_DIRECTORY_SET_OR_MODE_CHANGED")
    return overlay_root


def docker_run_argv(image_id: str, *, helper: Path, launcher: Path, probe: Path,
                    package: Path, source_root: Path, overlay: Path,
                    tls_dir: Path, output: Path, name: str) -> list[str]:
    script = ("set -eu; p=/var/lang/bin/python3.12; "
              "$p /qualification/phase-b/fixture/protocol_fixture.py "
              "--binary /opt/granular-telemetry/telemetry-extension "
              "--launcher-binary /qualification/telemetry-limit-launcher "
              "--probe-binary /qualification/remote-trace-probe "
              "--source-root /qualification/source-root --output /output/healthy --rounds 2; "
              "$p /qualification/phase-b/fixture/protocol_fixture.py "
              "--binary /opt/granular-telemetry/telemetry-extension "
              "--launcher-binary /qualification/telemetry-limit-launcher "
              "--probe-binary /qualification/remote-trace-probe "
              "--source-root /qualification/source-root --output /output/trace-cap "
              "--rounds 1 --fault-case trace_cap")
    return [
        "docker", "run", "--name", name, "--pull=never", "--platform=linux/amd64",
        "--network=none", "--read-only", "--memory=192m", "--memory-swap=192m",
        "--cpus=2", "--pids-limit=96", "--cap-drop=ALL",
        "--security-opt=no-new-privileges", "--user=65534:65534",
        "--add-host=sandbox.localdomain:127.0.0.1",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=96m",
        "--mount", f"type=bind,src={overlay},dst=/var/lang,readonly",
        "--mount", f"type=bind,src={helper},dst=/opt/granular-telemetry/telemetry-extension,readonly",
        "--mount", f"type=bind,src={launcher},dst=/qualification/telemetry-limit-launcher,readonly",
        "--mount", f"type=bind,src={probe},dst=/qualification/remote-trace-probe,readonly",
        "--mount", f"type=bind,src={package},dst=/qualification/phase-b,readonly",
        "--mount", f"type=bind,src={source_root},dst=/qualification/source-root,readonly",
        "--mount", f"type=bind,src={tls_dir},dst=/fixture-tls,readonly",
        "--mount", f"type=bind,src={output},dst=/output",
        "--env", "QUALIFICATION_TLS_CERTIFICATE=/fixture-tls/server-cert.pem",
        "--env", "QUALIFICATION_TLS_PRIVATE_KEY=/fixture-tls/server-key.pem",
        "--env", "QUALIFICATION_TLS_SETUP_RECEIPT=/fixture-tls/openssl-setup.json",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--env", "PYTHONHOME=/var/lang", "--env", "LD_LIBRARY_PATH=/var/lang/lib",
        "--env", "PYTHONPATH=/qualification/phase-b/fixture:/qualification/phase-b",
        "--entrypoint", "/bin/sh", image_id, "-euc", script,
    ]


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")
    os.replace(temporary, path)


def require_privileged_outer_guest() -> None:
    if os.geteuid() != 0:
        raise Refusal("OUTER_GUEST_ROOT_REQUIRED_USE_SUDO_N")


def export_owner() -> tuple[int, int]:
    if os.geteuid() != 0:
        raise Refusal("OUTER_GUEST_ROOT_REQUIRED_USE_SUDO_N")
    sudo_uid, sudo_gid = os.environ.get("SUDO_UID"), os.environ.get("SUDO_GID")
    if sudo_uid is not None or sudo_gid is not None:
        try:
            uid, gid = int(sudo_uid), int(sudo_gid)
        except (TypeError, ValueError) as error:
            raise Refusal("SUDO_EXPORT_IDENTITY_INVALID") from error
        if uid < 0 or gid < 0:
            raise Refusal("SUDO_EXPORT_IDENTITY_INVALID")
        return uid, gid
    return os.getuid(), os.getgid()


def restore_export_permissions(root: Path, *, max_files: int = 50_000,
                               max_total_bytes: int = 4 * 1024 * 1024 * 1024) -> dict:
    uid, gid = export_owner()
    root = Path(root)
    if root.is_symlink():
        raise Refusal("EXPORT_ROOT_UNSAFE")
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise Refusal("EXPORT_ROOT_UNSAFE")
    files = []
    directories = []
    total = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        for dirname in list(dirs):
            item = current_path / dirname
            info = item.lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise Refusal("EXPORT_DIRECTORY_NOT_REGULAR")
            directories.append(item)
        for name in names:
            item = current_path / name
            info = item.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise Refusal("EXPORT_MEMBER_NOT_REGULAR")
            if item.name == "server-key.pem":
                raise Refusal("TLS_PRIVATE_KEY_REMAINS")
            total += info.st_size
            if total > max_total_bytes:
                raise Refusal("EXPORT_TOTAL_BYTES_CAP")
            files.append(item)
            if len(files) > max_files:
                raise Refusal("EXPORT_FILE_COUNT_CAP")
    for item in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        os.chown(item, uid, gid)
        os.chmod(item, 0o750)
    for item in files:
        os.chown(item, uid, gid)
        os.chmod(item, 0o640)
    os.chown(root, uid, gid)
    os.chmod(root, 0o750)
    return {"status": "HOST_EXPORT_PERMISSIONS_RESTORED",
            "owner_uid": uid, "owner_gid": gid, "file_count": len(files),
            "directory_count": len(directories), "regular_bytes": total,
            "private_key_present": False}


def set_fixture_permissions(output: Path, tls: Path, cert: Path, key: Path,
                            setup: Path) -> None:
    # The fixture runs as the dedicated unprivileged container UID 65534.
    os.chown(output, 65534, 65534)
    os.chmod(output, 0o770)
    os.chown(tls, 65534, 65534)
    os.chmod(tls, 0o700)
    os.chown(key, 65534, 65534)
    os.chmod(key, 0o600)
    os.chown(cert, 65534, 65534)
    os.chmod(cert, 0o644)
    os.chown(setup, 65534, 65534)
    os.chmod(setup, 0o644)


def _terminate_group(process: subprocess.Popen, grace_seconds: float = 0.5) -> None:
    # The leader can exit before descendants that inherited the capture pipes.
    # Always address the owned process group, even when the Popen leader is done.
    try:
        os.killpg(process.pid, 15)
    except ProcessLookupError:
        if process.poll() is None:
            process.wait()
        return
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.025)
    else:
        try:
            os.killpg(process.pid, 9)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.wait(timeout=5)


def _run(command: list[str], *, timeout: int, stdout_path: Path,
         stderr_path: Path, env: dict | None = None, cap_bytes: int = 32 * 1024 * 1024) -> int:
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True, env=env)
    counts = {"stdout": 0, "stderr": 0}
    exceeded = threading.Event()
    def drain(pipe, path, key):
        with path.open("xb") as stream:
            while True:
                block = pipe.read(64 * 1024)
                if not block:
                    return
                remaining = max(0, cap_bytes - counts[key])
                if remaining:
                    stream.write(block[:remaining])
                    counts[key] += min(remaining, len(block))
                if len(block) > remaining:
                    exceeded.set()
    readers = [
        threading.Thread(target=drain, args=(process.stdout, stdout_path, "stdout"), daemon=True),
        threading.Thread(target=drain, args=(process.stderr, stderr_path, "stderr"), daemon=True),
    ]
    for reader in readers:
        reader.start()
    deadline = time.monotonic() + timeout
    reason = None
    while process.poll() is None:
        if exceeded.is_set():
            reason = 125
            _terminate_group(process)
            break
        if time.monotonic() >= deadline:
            reason = 124
            _terminate_group(process)
            break
        time.sleep(0.05)
    process.wait()
    for reader in readers:
        reader.join(timeout=0.25)
    if any(reader.is_alive() for reader in readers):
        reason = reason or 125
        _terminate_group(process)
        for reader in readers:
            reader.join(timeout=5)
    if any(reader.is_alive() for reader in readers) or exceeded.is_set():
        reason = reason or 125
    process.stdout.close()
    process.stderr.close()
    if reason is not None:
        return reason
    return process.returncode


def _run_container_with_cleanup(docker: str, name: str, argv: list[str], output: Path,
                               command_runner=_run) -> tuple[int, dict]:
    run_rc = None
    run_error = None
    cleanup_rc = None
    try:
        run_rc = command_runner(argv, timeout=CONTAINER_TIMEOUT_SECONDS,
                                stdout_path=output / "container.stdout.log",
                                stderr_path=output / "container.stderr.log")
    except Exception as error:
        run_error = f"{type(error).__name__}:{error}"
    finally:
        try:
            cleanup_rc = command_runner(
                [docker, "rm", "-f", name], timeout=15,
                stdout_path=output / "container-cleanup.stdout.log",
                stderr_path=output / "container-cleanup.stderr.log", cap_bytes=1024 * 1024)
        except Exception as error:
            if run_error is None:
                run_error = f"CLEANUP:{type(error).__name__}:{error}"
    cleanup = {"attempted": True, "exit_code": cleanup_rc,
               "run_error": run_error, "succeeded": cleanup_rc == 0}
    return (run_rc if run_rc is not None else 125), cleanup


def validate_fixture_reports(healthy: dict, fault: dict) -> dict:
    if (healthy.get("complete") is not True or healthy.get("fault_case") is not None
            or type(healthy.get("sequential_rounds")) is not list
            or len(healthy["sequential_rounds"]) != 2):
        raise Refusal("HEALTHY_FIXTURE_REPORT_CONTRACT")
    if (healthy.get("worker_identity_same_across_rounds") is not True
            or healthy.get("helper_pid_same_across_rounds") is not True
            or healthy.get("sampler_clock_domains_distinct") is not True):
        raise Refusal("HEALTHY_SAME_PROCESS_CONTRACT")
    for row in healthy["sequential_rounds"]:
        index = row.get("uploaded_trace_index_validation")
        if (not isinstance(index, dict)
                or index.get("status") != "PHASE_B_TRACE_INDEX_VALIDATED"
                or index.get("attempted_events") != 50_000
                or index.get("encoded_events") != 50_000
                or index.get("durable_events") != 50_000
                or index.get("rejected_events") != 0
                or type(index.get("committed_chunks")) is not int
                or index["committed_chunks"] < 3):
            raise Refusal("HEALTHY_TRACE_INDEX_CONTRACT")
    helper = healthy.get("helper_process_validation")
    if (not isinstance(helper, dict)
            or helper.get("status") != "PHASE_B_HELPER_MEMORY_OBSERVATION_VALIDATED"
            or helper.get("rlimit_as_bytes") != 40 * 1024 * 1024
            or type(helper.get("max_vm_peak_bytes")) is not int
            or not 0 < helper["max_vm_peak_bytes"] <= 40 * 1024 * 1024):
        raise Refusal("HEALTHY_HELPER_MEMORY_CONTRACT")
    if (fault.get("complete") is not True or fault.get("fault_case") != "trace_cap"
            or type(fault.get("sequential_rounds")) is not list
            or len(fault["sequential_rounds"]) != 1):
        raise Refusal("FAULT_FIXTURE_COMPLETION_CONTRACT")
    round_row = fault["sequential_rounds"][0]
    index = round_row.get("uploaded_trace_index_validation")
    receipt = round_row.get("late_receipt")
    retention = round_row.get("retention_integrity")
    if (not isinstance(index, dict)
            or index.get("status") != "PHASE_B_TRACE_INDEX_VALIDATED"
            or index.get("attempted_events") != 50_000
            or type(index.get("encoded_events")) is not int
            or type(index.get("durable_events")) is not int
            or not 0 < index["durable_events"] < index["encoded_events"] <= 50_000
            or type(index.get("committed_chunks")) is not int
            or index["committed_chunks"] <= 0):
        raise Refusal("FAULT_DURABLE_PREFIX_CONTRACT")
    if (not isinstance(receipt, dict) or receipt.get("status") != "INCOMPLETE"
            or receipt.get("trace_complete") is not False
            or receipt.get("resources_complete") is not True
            or receipt.get("archive_complete") is not True
            or receipt.get("final_workspace_cleanup") is not False):
        raise Refusal("FAULT_RECEIPT_CONTRACT")
    if (not isinstance(retention, dict)
            or not isinstance(retention.get("audit"), dict)
            or retention["audit"].get("complete") is not True
            or round_row.get("partial_workspace_retained") is not True):
        raise Refusal("FAULT_RETENTION_CONTRACT")
    return {"status": "PHASE_B_HEALTHY_AND_FAULT_REPORTS_VALIDATED",
            "healthy_rounds": 2, "fault_case": "trace_cap",
            "healthy_committed_chunks": [
                row["uploaded_trace_index_validation"]["committed_chunks"]
                for row in healthy["sequential_rounds"]],
            "fault_durable_events": index["durable_events"],
            "fault_encoded_events": index["encoded_events"]}


def execute(root: Path, candidate_path: Path, input_review_path: Path, execution_review_path: Path,
            output_rel: str, source_root_rel: str, overlay_root_rel: str,
            *, command_runner=_run) -> dict:
    require_privileged_outer_guest()
    root = Path(root).resolve(strict=True)
    candidate_path = selected_candidate(root, candidate_path)
    preflight = phase_b_driver.validate_reviewed_inputs(
        root, candidate_path, input_review_path)
    source_manifest = preflight["source_manifest"]
    source_root = safe_relative(root, source_root_rel, must_be_dir=True)
    review = validate_execution_review(root, execution_review_path, preflight,
                                       candidate_path, input_review_path, source_manifest["sha256"],
                                       source_root_rel)
    production_sources = verify_production_sources(
        root, source_root, preflight["source_generation"])
    overlay = verify_overlay(root, overlay_root_rel, review.get("overlay_members"), review.get("overlay_directory_members"))
    runtime_package = verify_runtime_package(review)
    output = new_output_path(root, output_rel)
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise Refusal("OUTER_GUEST_MUST_BE_LINUX_X86_64")
    docker = shutil.which("docker")
    if not docker:
        raise Refusal("DOCKER_NOT_FOUND")
    info = subprocess.run([docker, "info", "--format", "{{.Architecture}}"],
                          capture_output=True, text=True, timeout=15, check=False)
    if (info.returncode != 0 or len(info.stdout) > 4096
            or info.stdout.strip() not in ("x86_64", "amd64")):
        raise Refusal("DOCKER_SERVER_MUST_BE_X86_64")
    run_id = str(uuid.uuid4())
    name = "phase-b-" + run_id
    output.mkdir(mode=0o770)
    os.chown(output, 65534, 65534)
    os.chmod(output, 0o770)
    receipt = {"schema": "phase-b-orchestration-run-v1", "run_id": run_id,
               "status": "STARTED", "preflight_status": preflight["status"],
               "execution_review_sha256": review["review_sha256"],
               "production_sources_sha256": production_sources["selected_sha256"],
               "production_source_file_count": production_sources["count"],
               "query_performed": False, "cloud_calls_performed": False,
               "main_admission": False, "lambda_invocation": False,
               "container_cleanup": {"attempted": False},
               "started_monotonic_ns": time.monotonic_ns()}
    receipt_path = output / "orchestration-receipt.json"
    _write_json(receipt_path, receipt)
    staged_source_root = output / "production-source"
    source_stage = stage_verified_source_tree(source_root, production_sources["files"],
                                               staged_source_root)
    receipt["production_source_stage"] = {
        key: value for key, value in source_stage.items() if key != "files"}
    _write_json(receipt_path, receipt)
    tls = output / "tls-private"
    tls.mkdir(mode=0o700)
    key = tls / "server-key.pem"
    cert = tls / "server-cert.pem"
    setup = tls / "openssl-setup.json"
    run_rc = None
    cleanup = {"attempted": False}
    try:
        openssl_rc = command_runner(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1,DNS:localhost",
             "-addext", "basicConstraints=critical,CA:FALSE", "-addext",
             "extendedKeyUsage=serverAuth", "-keyout", str(key), "-out", str(cert)],
            timeout=30, stdout_path=output / "tls.stdout.log",
            stderr_path=output / "tls.stderr.log", cap_bytes=1024 * 1024)
        if openssl_rc != 0 or not cert.is_file() or not key.is_file():
            raise Refusal("TLS_ASSET_CREATION_FAILED")
        cert_hash, key_hash = sha_file(cert), sha_file(key)
        _write_json(setup, {"status": "OUTER_GUEST_OPENSSL_TLS_ASSETS_READY",
                            "public_certificate_sha256": cert_hash,
                            "test_private_key_sha256": key_hash,
                            "private_key_archived": False})
        set_fixture_permissions(output, tls, cert, key, setup)
        image_archive = root / preflight["al2023_image_archive"]["path"]
        load_rc = command_runner([docker, "load", "--input", str(image_archive)], timeout=60,
                                 stdout_path=output / "image-load.stdout.log",
                                 stderr_path=output / "image-load.stderr.log",
                                 cap_bytes=1024 * 1024)
        if load_rc != 0:
            raise Refusal("PINNED_IMAGE_LOAD_FAILED")
        inspect = subprocess.run([docker, "image", "inspect", "--format", "{{.Id}}|{{.Os}}|{{.Architecture}}",
                                  CONTAINER_IMAGE_ID], capture_output=True, text=True,
                                 timeout=15, check=False)
        if inspect.returncode != 0 or len(inspect.stdout) > 4096:
            raise Refusal("PINNED_IMAGE_INSPECT_FAILED")
        validate_loaded_image_identity(inspect.stdout, CONTAINER_IMAGE_ID)
        command = docker_run_argv(
            CONTAINER_IMAGE_ID, helper=root / preflight["new_helper"]["path"],
            launcher=root / preflight["launcher"]["path"],
            probe=root / preflight["synthetic_probe_elf"]["path"],
            package=runtime_package, source_root=staged_source_root, overlay=overlay,
            tls_dir=tls, output=output, name=name)
        run_rc, cleanup = _run_container_with_cleanup(docker, name, command, output, command_runner)
        receipt["container_cleanup"] = cleanup
        if run_rc == 124:
            raise Refusal("CONTAINER_TIMEOUT")
        if run_rc == 125:
            raise Refusal("CONTAINER_LOG_CAP_OR_RUNNER_ERROR")
        if run_rc != 0:
            raise Refusal(f"CONTAINER_FAILED:{run_rc}")
        if cleanup["exit_code"] != 0:
            raise Refusal("CONTAINER_CLEANUP_FAILED")
        healthy, _ = read_json(output / "healthy/report.json", 8 * 1024 * 1024)
        fault, _ = read_json(output / "trace-cap/report.json", 8 * 1024 * 1024)
        report_validation = validate_fixture_reports(healthy, fault)
        receipt.update({"status": "LOCAL_PHASE_B_FIXTURE_SUCCEEDED_NOT_ADMISSION",
                        "container_exit_code": run_rc,
                        "report_validation": report_validation,
                        "healthy_report_sha256": sha_file(output / "healthy/report.json"),
                        "fault_report_sha256": sha_file(output / "trace-cap/report.json")})
        return receipt
    except Exception as error:
        receipt.update({"status": "LOCAL_PHASE_B_FIXTURE_FAILED",
                        "error": f"{type(error).__name__}:{error}",
                        "container_cleanup": cleanup})
        raise
    finally:
        key.unlink(missing_ok=True)
        receipt["private_key_archived"] = False
        receipt["finished_monotonic_ns"] = time.monotonic_ns()
        receipt["artifact_export"] = {"status": "PENDING"}
        _write_json(receipt_path, receipt)
        if not cleanup.get("attempted") or cleanup.get("succeeded"):
            try:
                receipt["artifact_export"] = restore_export_permissions(output)
            except Exception as export_error:
                receipt["artifact_export"] = {
                    "status": "FAILED",
                    "error": f"{type(export_error).__name__}:{export_error}"}
                _write_json(receipt_path, receipt)
                raise
            _write_json(receipt_path, receipt)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, required=True,
                        help="capture-v10 root; fixed candidate and review refs are beneath it")
    parser.add_argument("--candidate", type=Path, required=True, help="explicit reviewed candidate path; no legacy fallback")
    parser.add_argument("--input-review", type=Path, required=True)
    parser.add_argument("--execution-review", type=Path, required=True)
    parser.add_argument("--source-root", required=True,
                        help="capture-root-relative frozen production source tree")
    parser.add_argument("--overlay-root", required=True,
                        help="capture-root-relative pinned Python overlay root")
    parser.add_argument("--output-dir", required=True,
                        help="new empty capture-root-relative evidence directory")
    parser.add_argument("--preflight-only", action="store_true",
                        help="validate approved input set but do not create files or run Docker")
    args = parser.parse_args(argv)
    try:
        if args.preflight_only:
            selected = selected_candidate(args.repo_root, args.candidate)
            result = phase_b_driver.validate_reviewed_inputs(
                args.repo_root, selected, args.input_review)
            source = safe_relative(args.repo_root, args.source_root, must_be_dir=True)
            review = validate_execution_review(
                args.repo_root, args.execution_review, result, selected,
                args.input_review, result["source_manifest"]["sha256"], args.source_root)
            verify_production_sources(args.repo_root, source, result["source_generation"])
            verify_overlay(args.repo_root, args.overlay_root, review.get("overlay_members"), review.get("overlay_directory_members"))
            verify_runtime_package(review)
            result["execution_review_and_runtime_sources_verified"] = True
            print(json.dumps(result, sort_keys=True))
            return 0
        result = execute(args.repo_root, args.candidate, args.input_review, args.execution_review,
                         args.output_dir, args.source_root, args.overlay_root)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, Refusal, phase_b_driver.Refusal) as error:
        print(json.dumps({"status": "REFUSED", "reason": str(error)}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
