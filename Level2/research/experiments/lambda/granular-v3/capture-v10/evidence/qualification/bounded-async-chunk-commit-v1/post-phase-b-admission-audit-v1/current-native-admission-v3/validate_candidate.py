#!/usr/bin/env python3
"""Evidence-only verifier for the current native helper generation.

It never writes a canonical receipt, deploys, invokes Lambda, or admits a
campaign. The legacy v3 category validator is reused only for compatible
categories; fresh GitHub-hosted controls and current bootstrap FULL_GET are
validated here with their actual schemas.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import tarfile
import importlib.util
import json
import math
import os
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[5]
NS = Path(__file__).resolve().parent
CONTRACT_PATH = NS / "contract-v3.json"
CONTRACT_SHA256 = "2398c298615a9d3052c4d607a790ddea4834a9ecb10ad9d1e1527498f8e4516d"
LEGACY_PATH = ROOT / "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/validate_candidate.py"
LEGACY_SHA256 = "83ae0ddcce211954ae5917084829a6351732e19865bbc6c87ec1502ca2f92286"
TRACE_READER_PATH = "python/trace_reader.py"
TRACE_READER_SHA256 = "8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501"
CATEGORIES = (
    "actual_bootstrap_full_trace", "warm_trace_on", "warm_trace_off",
    "fresh_controls", "whole_memory_scope", "producer_wait",
    "failure_teardown", "archive_identity",
)
REQUIRED_CURRENT_SOURCE_PATHS = frozenset((
    "Cargo.toml", "Cargo.lock", "python/exporter_memory_fixture.py",
    "python/telemetry_memory_fixture.py", "python/remote_trace_protocol_fixture.py",
    "python/helper_capture.py", "python/actions.py", "src/bin/telemetry_extension.rs",
    "src/bin/worker_remote_trace.rs", "src/worker_chunk_ipc.rs",
    "src/bin/remote_trace_session.rs", "src/collector_s3.rs", "src/resources.rs",
    "src/s3.rs", "src/lib.rs", "src/bin/telemetry_extension_main.rs",
    "src/bin/telemetry_process_limit.rs", "src/bin/telemetry_limit_launcher.c",
    "src/bin/telemetry_extension_allocator.rs", "src/resources/target_process.rs",
    "src/telemetry_allocations.rs", "crates/granular-trace/Cargo.toml",
    "crates/granular-trace/src/lib.rs", "crates/telemetry-fixed-heap/Cargo.toml",
    "crates/telemetry-fixed-heap/src/lib.rs", "crates/telemetry-shared-ring/Cargo.toml",
    "crates/telemetry-shared-ring/src/lib.rs",
))
ID_FIELDS = (
    "source_freeze_sha256", "build_manifest_sha256", "worker_package_sha256",
    "telemetry_layer_sha256", "bootstrap_sha256", "telemetry_extension_sha256",
    "telemetry_limit_launcher_sha256", "probe_sha256",
)
MIB = 1024 * 1024
ALLOCATION_CONTRACT_ID = "lambda-granular-v3-remote-helper-telemetry-allocation-v1"
REQUESTED_SCOPE = (
    "worker telemetry allocations",
    "AWS SDK allocations used by telemetry export",
    "TLS allocations used by telemetry export",
    "telemetry exporter runtime allocations",
    "native allocation paths and process memory observations",
    "cross-process shared trace ring mapping",
)


class Pending(ValueError):
    pass


def need(ok: bool, reason: str) -> None:
    if not ok:
        raise Pending(reason)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _safe_path(rel: str) -> Path:
    if not isinstance(rel, str) or not rel:
        raise Pending("PATH_MISSING_OR_INVALID")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or pure.as_posix() != rel or any(x in ("", ".", "..") for x in pure.parts):
        raise Pending("PATH_NOT_CANONICAL_RELATIVE")
    if any(x.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"} for x in pure.parts):
        raise Pending("RESERVED_PATH_FORBIDDEN")
    path = ROOT
    for part in pure.parts:
        path = path / part
        try:
            info = path.lstat()
        except OSError as exc:
            raise Pending("PATH_MISSING:" + rel) from exc
        if stat.S_ISLNK(info.st_mode):
            raise Pending("SYMLINK_PATH:" + rel)
    if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_nlink != 1:
        raise Pending("PATH_NOT_UNIQUE_REGULAR_FILE:" + rel)
    return path


def _hash_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            h.update(block)
    return h.hexdigest(), total


def _read_json(path: Path, cap: int = 32 * MIB) -> dict:
    if path.stat().st_size > cap:
        raise Pending("JSON_SIZE_CAP:" + str(path))
    raw = path.read_bytes()
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise Pending("JSON_INVALID:" + str(path)) from exc
    if not isinstance(value, dict):
        raise Pending("JSON_OBJECT_REQUIRED:" + str(path))
    return value


def verify_ref(row: dict, *, json_cap: int = 32 * MIB) -> tuple[Path, dict | None]:
    if not isinstance(row, dict):
        raise Pending("REPORT_REF_INVALID")
    rel, size, expected = row.get("path"), row.get("bytes"), row.get("sha256")
    need(type(size) is int and size >= 0, "REPORT_BYTES_INVALID")
    need(isinstance(expected, str) and len(expected) == 64, "REPORT_SHA_INVALID")
    path = _safe_path(rel)
    actual, actual_size = _hash_file(path)
    need((actual, actual_size) == (expected, size), "REPORT_BYTES_OR_SHA_MISMATCH:" + rel)
    doc = _read_json(path, json_cap) if path.suffix.lower() == ".json" else None
    return path, doc


def load_contract() -> dict:
    raw = CONTRACT_PATH.read_bytes()
    need(sha_bytes(raw) == CONTRACT_SHA256, "CONTRACT_BYTES_CHANGED")
    value = json.loads(raw)
    need(value.get("schema") == "current-native-admission-contract-v3"
         and value.get("status") == "DRAFT_EVIDENCE_ONLY_NOT_ADMISSION",
         "CONTRACT_SCHEMA_OR_STATUS")
    return value


def _load_legacy():
    path = _safe_path(str(LEGACY_PATH.relative_to(ROOT)))
    actual, _ = _hash_file(path)
    need(actual == LEGACY_SHA256, "LEGACY_SEMANTIC_MODULE_CHANGED")
    spec = importlib.util.spec_from_file_location("pinned_local_candidate_v3", path)
    need(spec is not None and spec.loader is not None, "LEGACY_MODULE_LOAD_FAILED")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_rich_probe_build(contract: dict) -> dict:
    pin = contract["rich_probe_build"]
    def pinned_file(path_key: str, sha_key: str, bytes_key: str | None = None) -> Path:
        path = _safe_path(pin[path_key])
        digest, size = _hash_file(path)
        need(digest == pin[sha_key], "RICH_PROBE_FILE_SHA:" + path_key)
        if bytes_key:
            need(size == pin[bytes_key], "RICH_PROBE_FILE_BYTES:" + path_key)
        return path
    original_source = _safe_path(pin["original_probe_source_path"])
    original_sha, original_bytes = _hash_file(original_source)
    need((original_sha, original_bytes) == (pin["original_probe_source_sha256"], pin["original_probe_source_bytes"]),
         "RICH_PROBE_ORIGINAL_SOURCE_IDENTITY")
    derivation_path = _safe_path(contract["probe_source_derivation"]["root_review_path"])
    derivation_sha, _ = _hash_file(derivation_path)
    derivation = _read_json(derivation_path, 1 * MIB)
    need(derivation_sha == pin["derivation_review_sha256"]
         and derivation.get("status") == "PATH_ONLY_DERIVATION_AND_CURRENT_DEPENDENCIES_VERIFIED_NOT_COMPILED"
         and derivation.get("original_sha256") == pin["original_probe_source_sha256"]
         and derivation.get("derived_sha256") == pin["probe_source_sha256"]
         and derivation.get("derived_bytes") == pin["probe_source_bytes"]
         and derivation.get("only_two_module_path_replacements") is True
         and derivation.get("campaign_admission") is False and derivation.get("lambda_invoked") is False,
         "RICH_PROBE_DERIVATION_REVIEW")
    archive_path = pinned_file("artifact_path", "artifact_sha256", "artifact_bytes")
    cache_path = pinned_file("cache_proof_path", "cache_proof_sha256")
    get_path = pinned_file("full_get_proof_path", "full_get_proof_sha256")
    receipt_path = pinned_file("build_receipt_path", "build_receipt_sha256")
    smoke_path = pinned_file("smoke_receipt_path", "smoke_receipt_sha256")
    cache = _read_json(cache_path, 64 * 1024)
    remote = _read_json(get_path, 256 * 1024)
    receipt = _read_json(receipt_path, 256 * 1024)
    smoke = _read_json(smoke_path, 64 * 1024)
    need(cache.get("run_id") == pin["run_id"] and cache.get("artifact_id") == pin["artifact_id"]
         and cache.get("bytes") == pin["artifact_bytes"] and cache.get("sha256") == pin["artifact_sha256"]
         and cache.get("whole_zip_sha256_verified") is True, "RICH_PROBE_CACHE_PROOF")
    need(remote.get("schema") == "rich-pressure-probe-raw-full-s3-readback-v1"
         and remote.get("status") == "FULL_REMOTE_RAW_ARTIFACT_VERIFIED"
         and remote.get("run_id") == pin["run_id"] and remote.get("artifact_id") == pin["artifact_id"]
         and remote.get("bucket") == pin["bucket"] and remote.get("key") == pin["key"]
         and remote.get("etag", "").strip('"') == pin["etag"]
         and remote.get("full_get", {}).get("bytes") == pin["artifact_bytes"]
         and remote.get("full_get", {}).get("sha256") == pin["artifact_sha256"]
         and remote.get("lambda_invoked") is False and remote.get("campaign_admission") is False,
         "RICH_PROBE_FULL_GET_PROOF")
    need(receipt.get("schema") == "hosted-rich-pressure-probe-build-receipt-v1"
         and receipt.get("status") == "RICH_PRESSURE_PROBE_BUILT_NOT_QUALIFIED"
         and receipt.get("build_executed") is True and receipt.get("lambda_invoked") is False
         and receipt.get("campaign_admission") is False
         and receipt.get("source_candidate_sha256") == contract["source_candidate_manifest_sha256"]
         and receipt.get("source_review_sha256") == pin["source_review_sha256"]
         and receipt.get("source_archive_sha256") == pin["source_archive_sha256"]
         and receipt.get("toolchain_manifest_sha256") == pin["toolchain_manifest_sha256"]
         and receipt.get("toolchain_review_sha256") == pin["toolchain_review_sha256"]
         and receipt.get("probe_derivation_review_sha256") == pin["derivation_review_sha256"]
         and receipt.get("source_members") == 24408
         and receipt.get("source_bytes") == 438547105
         and receipt.get("overlay", {}).get("sha256") == pin["probe_source_sha256"]
         and receipt.get("overlay", {}).get("bytes") == pin["probe_source_bytes"],
         "RICH_PROBE_BUILD_RECEIPT")
    build = receipt.get("build", {})
    elf = build.get("elf", {})
    need(build.get("status") == "RICH_PRESSURE_PROBE_BUILT_NOT_QUALIFIED"
         and build.get("build_executed") is True
         and elf.get("sha256") == pin["probe_elf_sha256"] and elf.get("bytes") == pin["probe_elf_bytes"]
         and elf.get("mode") == 0o755 and build.get("machine", {}).get("system") == "Linux"
         and build.get("machine", {}).get("machine") == "x86_64"
         and build.get("source_after_build", {}).get("derived_source_unchanged_after_build") is True
         and build.get("source_after_build", {}).get("member_count") == 24408,
         "RICH_PROBE_BUILD_ELF_OR_SOURCE_RECEIPT")
    expected_smoke = build.get("smoke", {})
    need(smoke.get("schema") == "rich-pressure-probe-build-smoke-v1"
         and smoke.get("status") == "PROBE_SMOKE_PASSED" and smoke.get("exit_code") == 0
         and smoke.get("timed_out") is False and smoke.get("timeout_seconds") == 10
         and smoke.get("observed_marker") is True and smoke.get("fallback_marker") is True
         and expected_smoke == smoke, "RICH_PROBE_SMOKE_RECEIPT")
    with zipfile.ZipFile(archive_path, "r") as outer:
        names = outer.namelist()
        need(len(names) == len(set(names)) and "hosted-native-result.tar.gz" in names,
             "RICH_PROBE_ARCHIVE_LAYOUT")
        raw_tar = outer.read("hosted-native-result.tar.gz")
    need(len(raw_tar) <= 32 * MIB, "RICH_PROBE_TAR_SIZE_CAP")
    with tarfile.open(fileobj=io.BytesIO(raw_tar), mode="r:gz") as tar:
        members = tar.getmembers()
        names = [x.name for x in members]
        need(len(names) == len(set(names)) and len(names) <= 64, "RICH_PROBE_TAR_DUPLICATE_OR_COUNT")
        table = {m.name: m for m in members}
        for member in members:
            pure = PurePosixPath(member.name)
            need(not pure.is_absolute() and all(x not in ("", ".", "..") for x in pure.parts)
                 and (member.isfile() or member.isdir()) and not member.issym() and not member.islnk(),
                 "RICH_PROBE_TAR_UNSAFE_MEMBER")
        elf_member = table.get(pin["probe_elf_member"])
        need(elf_member is not None and elf_member.isfile() and elf_member.size == pin["probe_elf_bytes"]
             and stat.S_IMODE(elf_member.mode) == 0o755, "RICH_PROBE_TAR_ELF_MEMBER")
        elf_stream = tar.extractfile(elf_member)
        need(elf_stream is not None, "RICH_PROBE_TAR_ELF_READ")
        eh = hashlib.sha256(); en = 0
        for block in iter(lambda: elf_stream.read(1024 * 1024), b""):
            eh.update(block); en += len(block)
        need((eh.hexdigest(), en) == (pin["probe_elf_sha256"], pin["probe_elf_bytes"]),
             "RICH_PROBE_TAR_ELF_HASH")
        stdout_name = "native-output/probe-smoke.stdout.log"
        stdout_member = table.get(stdout_name)
        need(stdout_member is not None and stdout_member.isfile()
             and stdout_member.size == expected_smoke["logs"]["stdout"]["saved"],
             "RICH_PROBE_TAR_SMOKE_LOG")
        stdout_file = tar.extractfile(stdout_member)
        smoke_stdout = stdout_file.read(65537) if stdout_file else b""
        need(hashlib.sha256(smoke_stdout).hexdigest() == expected_smoke["logs"]["stdout"]["sha256"]
             and len(smoke_stdout) == expected_smoke["logs"]["stdout"]["saved"]
             and b"observed=true" in smoke_stdout
             and b"IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in smoke_stdout,
             "RICH_PROBE_TAR_SMOKE_OUTPUT")
        receipt_member = table.get("native-output/probe-build-receipt.json")
        smoke_receipt_member = table.get("native-output/probe-smoke-receipt.json")
        need(receipt_member is not None and smoke_receipt_member is not None,
             "RICH_PROBE_TAR_RECEIPTS_MISSING")
        raw_build = tar.extractfile(receipt_member).read()
        raw_smoke = tar.extractfile(smoke_receipt_member).read()
        need(json.loads(raw_build) == receipt and json.loads(raw_smoke) == smoke,
             "RICH_PROBE_TAR_RECEIPT_MISMATCH")
    return {"status":"BUILD_AND_FULL_GET_CHECKED_NOT_PRESSURE_QUALIFIED",
            "elf_sha256":pin["probe_elf_sha256"],"elf_bytes":pin["probe_elf_bytes"],
            "smoke_passed":True,"archive_sha256":pin["artifact_sha256"]}


def check_actual_identity(contract: dict) -> dict:
    rich_probe_build = check_rich_probe_build(contract)
    freeze_path = _safe_path("evidence/source/freeze.json")
    build_path = _safe_path("evidence/build/manifest.json")
    freeze_sha, _ = _hash_file(freeze_path)
    build_sha, _ = _hash_file(build_path)
    need(freeze_sha == contract["source_freeze_sha256"], "CURRENT_FREEZE_CHANGED")
    need(build_sha == contract["build_manifest_sha256"], "CURRENT_BUILD_MANIFEST_CHANGED")
    build = _read_json(build_path, 2 * MIB)
    need(build.get("source_freeze_sha256") == freeze_sha and build.get("architecture") == "x86_64",
         "BUILD_FREEZE_OR_ARCHITECTURE_MISMATCH")
    memory = contract["memory_envelope"]
    need(build.get("remote_trace_memory_identity") == {
        "worker_fixed_heap_bytes": memory["worker_fixed_heap_bytes"],
        "worker_producer_arena_bytes": memory["worker_producer_arena_bytes"],
        "helper_rlimit_as_bytes": memory["helper_rlimit_as_bytes"],
        "helper_rust_global_alloc_cap_bytes": memory["helper_rust_global_alloc_cap_bytes"],
        "shared_ring_mapping_bytes": memory["shared_ring_mapping_bytes"],
        "ring_slots": memory["ring_slots"],
        "ring_record_bytes": memory["ring_record_bytes"],
        "trace_protocol_version": memory["trace_protocol_version"],
        "producer_wait_ms": memory["producer_wait_ms"],
    }, "BUILD_MEMORY_IDENTITY_MISMATCH")
    need(build.get("launcher_rlimit_as_bytes") == memory["helper_rlimit_as_bytes"],
         "LAUNCHER_RLIMIT_MISMATCH")
    fault_recipe = contract["fault_recipe_source"]
    recipe_path = _safe_path(fault_recipe["path"])
    recipe_sha, recipe_bytes = _hash_file(recipe_path)
    need(recipe_sha == fault_recipe["sha256"], "FAULT_RECIPE_BYTES_CHANGED")
    frozen = _read_json(_safe_path("evidence/source/freeze.json"), 32 * MIB)
    frozen_rows = {row.get("path"): row for row in frozen.get("artifacts", []) if isinstance(row, dict)}
    need(frozen_rows.get(fault_recipe["path"], {}).get("sha256") == recipe_sha
         and frozen_rows.get(fault_recipe["path"], {}).get("bytes") == recipe_bytes,
         "FAULT_RECIPE_NOT_IN_CURRENT_FREEZE")
    for recipe_key in ("pressure_recipe_source", "matrix_recipe_source"):
        recipe = contract[recipe_key]
        path = _safe_path(recipe["path"])
        digest, size = _hash_file(path)
        need(digest == recipe["sha256"] and size == recipe["bytes"],
             "HOSTED_RECIPE_BYTES_MISMATCH:" + recipe_key)
    actual = {
        "source_freeze_sha256": freeze_sha,
        "build_manifest_sha256": build_sha,
        "worker_package_sha256": build.get("package_sha256"),
        "telemetry_layer_sha256": build.get("telemetry_layer_sha256"),
        "bootstrap_sha256": build.get("bootstrap_sha256"),
        "telemetry_extension_sha256": build.get("extension_sha256"),
        "telemetry_limit_launcher_sha256": build.get("launcher_sha256"),
        "probe_sha256": contract["probe_sha256"],
    }
    for key in ID_FIELDS:
        need(actual[key] == contract[key], "CURRENT_IDENTITY_MISMATCH:" + key)
    binding_row = contract["current_binding_plan"]
    binding_path = _safe_path(binding_row["path"])
    binding_sha, binding_size = _hash_file(binding_path)
    need(binding_sha == binding_row["sha256"], "CURRENT_BINDING_PLAN_BYTES_CHANGED")
    binding = _read_json(binding_path, 2 * MIB)
    need(binding.get("schema") == "current-native-pressure-binding-plan-v2"
         and binding.get("status") == "CURRENT_SOURCE_AND_BUILD_BOUND_CANDIDATE_NOT_EXECUTION_AUTHORIZATION"
         and binding.get("campaign_admission") is False
         and binding.get("source_freeze", {}).get("sha256") == freeze_sha
         and binding.get("build_manifest", {}).get("sha256") == build_sha
         and binding.get("source_path_count") == contract["source_path_count"] == 27,
         "CURRENT_BINDING_PLAN_SCOPE_OR_IDENTITY")
    current_binaries = binding.get("current_binaries", {})
    binary_map = {
        "worker": ("bootstrap_sha256", "bootstrap"),
        "worker_package": ("worker_package_sha256", "worker_package"),
        "helper": ("telemetry_extension_sha256", "telemetry_extension"),
        "launcher": ("telemetry_limit_launcher_sha256", "telemetry_limit_launcher"),
        "probe": ("probe_sha256", "probe"),
    }
    for role, (sha_key, bytes_key) in binary_map.items():
        row = current_binaries.get(role, {})
        need(row.get("sha256") == contract[sha_key]
             and row.get("bytes") == contract["binary_bytes"][bytes_key],
             "CURRENT_BINDING_BINARY_MISMATCH:" + role)
    binding_probe_sha256 = current_binaries.get("probe", {}).get("sha256")
    need(binding_probe_sha256 == contract["probe_sha256"], "CURRENT_BINDING_PROBE_MISMATCH")
    derivation = binding.get("probe_source_derivation", {})
    need(derivation == contract["probe_source_derivation"], "PROBE_DERIVATION_BINDING_MISMATCH")
    review_path = _safe_path(derivation["root_review_path"])
    review_sha, _ = _hash_file(review_path)
    review = _read_json(review_path, 1 * MIB)
    need(review_sha == derivation["root_review_sha256"]
         and review.get("status") == "PATH_ONLY_DERIVATION_AND_CURRENT_DEPENDENCIES_VERIFIED_NOT_COMPILED"
         and review.get("derived_sha256") == contract["supplemental_probe_files"][2]["sha256"]
         and review.get("lambda_invoked") is False,
         "PROBE_DERIVATION_ROOT_REVIEW_INVALID")
    source_rows = binding.get("current_probe_sources")
    need(isinstance(source_rows, list) and len(source_rows) == 27,
         "CURRENT_BINDING_SOURCE_ROW_COUNT")
    freeze_by_path = {row.get("path"): row for row in frozen.get("artifacts", []) if isinstance(row, dict)}
    source_paths = set()
    for row in source_rows:
        need(isinstance(row, dict) and isinstance(row.get("path"), str)
             and row["path"] not in source_paths, "CURRENT_BINDING_SOURCE_ROW_INVALID")
        source_paths.add(row["path"])
        frozen_row = freeze_by_path.get(row["path"])
        need(frozen_row is not None and frozen_row.get("bytes") == row.get("bytes")
             and frozen_row.get("sha256") == row.get("sha256"),
             "CURRENT_BINDING_SOURCE_NOT_FROZEN:" + row["path"])
        local_path = _safe_path(row["path"])
        local_sha, local_bytes = _hash_file(local_path)
        need((local_sha, local_bytes) == (row["sha256"], row["bytes"]),
             "CURRENT_BINDING_SOURCE_LOCAL_BYTES_MISMATCH:" + row["path"])
    need(source_paths == REQUIRED_CURRENT_SOURCE_PATHS,
         "CURRENT_BINDING_SOURCE_SET_INVALID")
    need(binding.get("supplemental_probe_files") == contract["supplemental_probe_files"]
         and binding.get("supplemental_path_count") == 3,
         "SUPPLEMENTAL_PROBE_INPUT_SET_MISMATCH")
    for row in contract["supplemental_probe_files"]:
        local_path = _safe_path(row["path"])
        local_sha, local_bytes = _hash_file(local_path)
        need((local_sha, local_bytes) == (row["sha256"], row["bytes"]),
             "SUPPLEMENTAL_PROBE_LOCAL_BYTES_MISMATCH:" + row["path"])
    for name, path_key, hash_key in (
        ("worker_package", "worker_package_path", "package_sha256"),
        ("telemetry_layer", "telemetry_layer_path", "telemetry_layer_sha256"),
        ("bootstrap", None, "bootstrap_sha256"),
        ("telemetry_extension", None, "extension_sha256"),
        ("telemetry_limit_launcher", None, "launcher_sha256"),
    ):
        if path_key:
            rel = build.get(path_key)
        elif name == "bootstrap":
            rel = f"evidence/build/artifacts/{freeze_sha}/lambda/bootstrap/bootstrap"
        elif name == "telemetry_extension":
            rel = f"evidence/build/artifacts/{freeze_sha}/lambda/telemetry-extension/bootstrap"
        else:
            rel = f"evidence/build/artifacts/{freeze_sha}/telemetry-limit-launcher"
        path = _safe_path(rel)
        actual_sha, actual_bytes = _hash_file(path)
        need(actual_sha == build.get(hash_key), "BUILD_ARTIFACT_BYTES_MISMATCH:" + name)
        actual[name + "_bytes"] = actual_bytes
    actual["rich_probe_build"] = rich_probe_build
    return actual


def _validate_report_source_closure(report: dict, contract: dict) -> None:
    binding_path = _safe_path(contract["current_binding_plan"]["path"])
    binding = _read_json(binding_path, 2 * MIB)
    frozen = _read_json(_safe_path("evidence/source/freeze.json"), 32 * MIB)
    frozen_rows = {r.get("path"): r for r in frozen.get("artifacts", []) if isinstance(r, dict)}
    expected = {r["path"]: r for r in binding["current_probe_sources"]}
    snapshots = report.get("source_snapshots")
    need(isinstance(snapshots, list), "REPORT_SOURCE_SNAPSHOTS_MISSING")
    seen = {}
    for row in snapshots:
        need(isinstance(row, dict) and isinstance(row.get("path"), str)
             and row["path"] not in seen, "REPORT_SOURCE_SNAPSHOT_ROW_INVALID")
        seen[row["path"]] = row
    need(set(expected).issubset(seen), "REPORT_PRODUCTION_SOURCE_SNAPSHOT_MISSING")
    for rel, plan_row in expected.items():
        row = seen[rel]
        frozen_row = frozen_rows.get(rel)
        need(frozen_row is not None and plan_row.get("bytes") == frozen_row.get("bytes")
             and plan_row.get("sha256") == frozen_row.get("sha256")
             and row.get("bytes") == plan_row["bytes"] and row.get("sha256") == plan_row["sha256"],
             "REPORT_SOURCE_SNAPSHOT_NOT_CURRENT_FROZEN_BYTES:" + rel)
    supplemental = contract["supplemental_probe_files"]
    supplemental_rows = {r["staged_path"]: r for r in supplemental}
    for staged, binding_row in supplemental_rows.items():
        row = seen.get("SUPPLEMENTAL/" + ("pressure_probe.rs" if staged == "src/remote_trace_probe.rs"
                                          else staged))
        if staged == "src/remote_trace_probe.rs":
            need(row is not None and row.get("bytes") == binding_row["bytes"]
                 and row.get("sha256") == binding_row["sha256"],
                 "REPORT_SUPPLEMENTAL_PROBE_SOURCE_MISMATCH")
        else:
            expected_name = "SUPPLEMENTAL/" + Path(staged).name
            row = seen.get(expected_name)
            need(row is not None and row.get("bytes") == binding_row["bytes"]
                 and row.get("sha256") == binding_row["sha256"],
                 "REPORT_SUPPLEMENTAL_CARGO_INPUT_MISMATCH:" + staged)
    need(set(seen) == set(expected) | {"SUPPLEMENTAL/pressure_probe.rs",
                                      "SUPPLEMENTAL/Cargo.toml", "SUPPLEMENTAL/Cargo.lock"},
         "REPORT_SOURCE_SNAPSHOT_SET_NOT_EXACT")
    need(report.get("fixture_sha256") == contract["pressure_recipe_source"]["sha256"]
         and report.get("extension_sha256") == contract["telemetry_extension_sha256"]
         and report.get("launcher_sha256") == contract["telemetry_limit_launcher_sha256"]
         and report.get("probe_sha256") == contract["probe_sha256"],
         "REPORT_FIXTURE_OR_BINARY_HASHES_MISMATCH")
    executed = report.get("executed_fixture_inputs")
    need(isinstance(executed, list) and len(executed) == 5,
         "REPORT_EXECUTED_FIXTURE_INPUTS_MISSING")
    executed_basenames = set()
    expected_executed = {
        "pressure_fixture.py": (contract["pressure_recipe_source"]["bytes"],
                                 contract["pressure_recipe_source"]["sha256"]),
        "exporter_memory_fixture.py": (34507, "689de44199893d8db64e46786e2f3588878eeadc930dfa995c08aaad30762e6e"),
        "helper_capture.py": (20914, "31b9f0528d1a81b28f44dc154844f592bba27d3fe3d24c04f8d9667af2789208"),
        "actions.py": (17402, "6bdaad17db405d4195b3b068fd8e8de2f2d855501f75f0c19a800f224408a575"),
        "telemetry_memory_fixture.py": (10285, "5552449e333ebeb354073932b665ccea92e98ff655444217da8de71b18a05e66"),
    }
    for row in executed:
        need(isinstance(row, dict) and isinstance(row.get("path"), str),
             "REPORT_EXECUTED_FIXTURE_INPUT_ROW")
        name = Path(row["path"]).name
        need(name not in executed_basenames, "REPORT_EXECUTED_FIXTURE_INPUT_DUPLICATE")
        executed_basenames.add(name)
        expected_bytes, expected_sha = expected_executed.get(name, (None, None))
        need(expected_bytes is not None and row.get("bytes") == expected_bytes
             and row.get("sha256") == expected_sha,
             "REPORT_EXECUTED_FIXTURE_INPUT_IDENTITY:" + name)
        if name != "pressure_fixture.py":
            plan_row = expected.get("python/" + name)
            need(plan_row is not None and row.get("bytes") == plan_row["bytes"]
                 and row.get("sha256") == plan_row["sha256"],
                 "REPORT_EXECUTED_PYTHON_DEPENDENCY_MISMATCH:" + name)
    need(executed_basenames == set(expected_executed),
         "REPORT_EXECUTED_FIXTURE_INPUT_SET")
    derivation = contract["probe_source_derivation"]
    probe = report.get("supplemental_probe_binding", {})
    need(probe.get("source_sha256") == derivation["derived_source_sha256"]
         and probe.get("source_bytes") == derivation["derived_source_bytes"]
         and probe.get("binary_sha256") == contract["probe_sha256"]
         and probe.get("binary_bytes") == contract["binary_bytes"]["probe"],
         "REPORT_SUPPLEMENTAL_PROBE_BINDING_MISMATCH")
    cargo_inputs = {Path(r["path"]).name: r for r in supplemental if Path(r["path"]).name in ("Cargo.toml", "Cargo.lock")}
    need(probe.get("manifest_sha256") == cargo_inputs["Cargo.toml"]["sha256"]
         and probe.get("lock_sha256") == cargo_inputs["Cargo.lock"]["sha256"],
         "REPORT_SUPPLEMENTAL_PROBE_LOCK_IDENTITY")


def check_global_proofs(contract: dict) -> dict:
    # Reuse only the fixed Phase B and package full-GET readers. They validate
    # the actual proof documents and do not call the legacy category delegate.
    from types import SimpleNamespace
    old = _load_v1_proof_reader(contract)
    old_contract = {
        "phase_b_proof": contract["phase_b_proof"],
        "native_package_proof": contract["native_package_proof"],
        "source_freeze_sha256": contract["source_freeze_sha256"],
        "build_manifest_sha256": contract["build_manifest_sha256"],
        "worker_package_sha256": contract["worker_package_sha256"],
        "telemetry_layer_sha256": contract["telemetry_layer_sha256"],
        "binary_sha256": contract["binary_sha256"],
    }
    phase = old.check_phase_b(old_contract)
    package = old.check_native_package(old_contract)
    return {"phase_b": phase, "native_package": package}


def _load_v1_proof_reader(contract: dict):
    rel = contract["phase_b_proof_reader"]["path"]
    path = _safe_path(rel)
    actual, _ = _hash_file(path)
    need(actual == contract["phase_b_proof_reader"]["sha256"], "V1_PROOF_READER_BYTES_CHANGED")
    spec = importlib.util.spec_from_file_location("pinned_current_native_v1_proof_reader", path)
    need(spec is not None and spec.loader is not None, "V1_PROOF_READER_LOAD_FAILED")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _report_docs(entry: dict) -> tuple[list[dict], dict[str, dict]]:
    reports = entry.get("reports")
    if not isinstance(reports, list) or not reports:
        raise Pending("CATEGORY_REPORTS_MISSING")
    docs = []
    by_role = {}
    for row in reports:
        if not isinstance(row, dict) or not isinstance(row.get("role"), str):
            raise Pending("CATEGORY_REPORT_ROLE_REQUIRED")
        _, doc = verify_ref(row)
        need(doc is not None, "CATEGORY_REPORT_JSON_REQUIRED:" + row["role"])
        need(row["role"] not in by_role, "CATEGORY_REPORT_ROLE_DUPLICATE:" + row["role"])
        docs.append(doc)
        by_role[row["role"]] = doc
    return docs, by_role


def _positive_int(value) -> bool:
    return type(value) is int and value > 0


def _hosted_run(run: dict, contract: dict, expected_scenario: str) -> tuple[dict, dict, dict]:
    """Bind a raw pressure report to its guarded process receipt and host job."""
    need(isinstance(run, dict) and run.get("scenario_id") == expected_scenario,
         "HOSTED_SCENARIO_ID_MISMATCH")
    _, report = verify_ref(run.get("report"))
    _, runner = verify_ref(run.get("runner_receipt"))
    _, matrix = verify_ref(run.get("matrix_receipt"))
    _, binding = verify_ref(run.get("host_binding"))
    need(all(isinstance(x, dict) for x in (report, runner, matrix, binding)),
         "HOSTED_RUN_JSON_RECEIPT_REQUIRED")
    sc = runner.get("scenario")
    need(isinstance(sc, dict) and sc.get("id") == expected_scenario,
         "HOSTED_RUNNER_SCENARIO_MISMATCH")
    if expected_scenario.endswith("warm20"):
        mode = expected_scenario.split("-", 1)[0]
        expected_scenario_doc = {"id": expected_scenario, "trace_mode": mode, "rounds": 20,
                                 "fresh_process": False, "kind": "warm"}
    elif expected_scenario.startswith("failure-"):
        fault = expected_scenario.removeprefix("failure-")
        expected_scenario_doc = {"id": expected_scenario, "trace_mode": "on", "rounds": 1,
                                 "fresh_process": True, "kind": "failure", "fault_case": fault}
    else:
        mode = expected_scenario.split("-", 1)[0]
        expected_scenario_doc = {"id": expected_scenario, "trace_mode": mode, "rounds": 1,
                                 "fresh_process": True, "kind": "fresh", "fresh_index": int(expected_scenario[-1])}
    need(sc == expected_scenario_doc, "HOSTED_RUNNER_RECIPE_MISMATCH")
    need(runner.get("exit_code") == 0 and runner.get("timed_out") is False
         and runner.get("passed") is True and runner.get("drains_done") is True,
         "HOSTED_RUNNER_DID_NOT_SETTLE_SUCCESSFULLY")
    teardown = runner.get("teardown", {})
    need(teardown.get("group_stopped") is True and teardown.get("remaining_live_group_members") == [],
         "HOSTED_RUNNER_PROCESS_GROUP_NOT_STOPPED")
    for stream in (runner.get("stdout"), runner.get("stderr")):
        need(isinstance(stream, dict) and type(stream.get("bytes_seen")) is int
             and type(stream.get("saved_bytes")) is int and 0 <= stream["saved_bytes"] <= stream["bytes_seen"]
             and isinstance(stream.get("sha256"), str) and len(stream["sha256"]) == 64,
             "HOSTED_RUNNER_LOG_BINDING_INVALID")
    need(matrix.get("status") == "SCENARIO_COMPLETE" and matrix.get("scenario_count") == 1
         and matrix.get("scenario_id") == expected_scenario and matrix.get("passed_count") == 1
         and matrix.get("scenarios") == [{"id": expected_scenario, "passed": True}],
         "HOSTED_MATRIX_RECEIPT_MISMATCH")
    need(runner.get("result") == report, "HOSTED_REPORT_RUNNER_RESULT_MISMATCH")
    need(report.get("source_freeze_sha256") == contract["source_freeze_sha256"]
         and report.get("build_manifest_sha256") == contract["build_manifest_sha256"]
         and report.get("helper_sha256") == contract["telemetry_extension_sha256"]
         and report.get("launcher_sha256") == contract["telemetry_limit_launcher_sha256"],
         "HOSTED_REPORT_CURRENT_IDENTITY_MISMATCH")
    _validate_report_source_closure(report, contract)
    need(binding.get("schema") == "current-native-pressure-host-binding-v1"
         and binding.get("status") == "HOST_JOB_IDENTITIES_RECORDED_NOT_ADMISSION"
         and binding.get("scenario_id") == expected_scenario,
         "HOST_BINDING_SCHEMA_OR_SCENARIO")
    gh, host, container, inputs = (binding.get(x, {}) for x in ("github", "host", "container", "inputs"))
    need(type(gh.get("run_id")) is int and gh["run_id"] > 0
         and type(gh.get("run_attempt")) is int and gh["run_attempt"] > 0
         and isinstance(gh.get("job_id"), (str, int)) and str(gh["job_id"])
         and isinstance(gh.get("workflow_ref"), str) and gh["workflow_ref"]
         and isinstance(gh.get("sha"), str) and len(gh["sha"]) == 40,
         "HOST_BINDING_GITHUB_IDENTITY")
    need(host.get("os", "").lower() == "linux" and host.get("arch") in ("x86_64", "amd64")
         and isinstance(host.get("boot_id"), str) and host["boot_id"]
         and _positive_int(host.get("controller_pid")) and _positive_int(host.get("controller_start_ticks")),
         "HOST_BINDING_LINUX_PROCESS_IDENTITY")
    need(_positive_int(container.get("host_pid")) and _positive_int(container.get("host_start_ticks"))
         and _positive_int(container.get("container_pid")) and _positive_int(container.get("container_start_ticks"))
         and isinstance(container.get("container_id"), str) and len(container["container_id"]) >= 12
         and container.get("image_id") == contract["container_image_id"],
         "HOST_BINDING_CONTAINER_IDENTITY")
    allowance = container.get("hosting_allowance")
    need(allowance == contract["hosting_allowance"], "HOSTED_CONTAINER_ALLOWANCE_MISMATCH")
    cleanup = binding.get("cleanup", {})
    need(cleanup.get("container_absent") is True and cleanup.get("watch_errors") == []
         and cleanup.get("tls_private_key_uploaded") is False,
         "HOSTED_CONTAINER_CLEANUP_OR_TLS_PRIVATE_KEY")
    need(inputs == {
        "source_freeze_sha256": contract["source_freeze_sha256"],
        "build_manifest_sha256": contract["build_manifest_sha256"],
        "worker_sha256": contract["bootstrap_sha256"],
        "worker_package_sha256": contract["worker_package_sha256"],
        "helper_sha256": contract["telemetry_extension_sha256"],
        "launcher_sha256": contract["telemetry_limit_launcher_sha256"],
        "probe_sha256": contract["probe_sha256"],
    }, "HOST_BINDING_BINARY_IDENTITIES")
    need(report.get("trace_mode") == expected_scenario_doc["trace_mode"]
         and report.get("requested_rounds") == expected_scenario_doc["rounds"]
         and report.get("fresh_process") is expected_scenario_doc["fresh_process"],
         "HOSTED_REPORT_TREATMENT_MISMATCH")
    return report, binding, runner


def _all_rounds(report: dict) -> list[dict]:
    rounds = report.get("sequential_rounds")
    need(isinstance(rounds, list) and rounds, "PRESSURE_ROUND_ROWS_MISSING")
    return rounds


def _validate_pressure_round(report: dict, round_row: dict, contract: dict, *, mode: str,
                             fault_case: str | None = None) -> dict:
    need(isinstance(round_row, dict), "PRESSURE_ROUND_INVALID")
    worker = round_row.get("worker_before_runtime_done", {})
    index = round_row.get("trace_index_before_runtime_done", {})
    expected_worker_status = "incomplete" if fault_case else "complete"
    need(isinstance(worker, dict) and isinstance(index, dict)
         and worker.get("status") == expected_worker_status
         and _positive_int(worker.get("worker_pid")) and _positive_int(worker.get("worker_start_ticks")),
         "PRESSURE_WORKER_IDENTITY_OR_STATUS")
    need(worker.get("trace_mode") == mode, "PRESSURE_WORKER_TRACE_MODE")
    if fault_case:
        expected = contract["fault_recipe_source"]["expected_attempted_events"][fault_case]
        need(worker.get("fault_case") == fault_case
             and worker.get("trace_status") == "incomplete"
             and worker.get("trace_complete") is False
             and worker.get("attempted_event_count") == expected
             and type(worker.get("written_event_count")) is int
             and 0 <= worker["written_event_count"] <= expected,
             "FAULT_WORKER_EVENT_COUNTS_OR_CASE")
        need(index.get("attempted_events") == expected
             and type(index.get("written_events")) is int
             and 0 <= index["written_events"] <= expected
             and index.get("complete") is False,
             "FAULT_INDEX_PARTIAL_COUNTS")
    elif mode == "on":
        need(worker.get("trace_status") == "complete" and worker.get("trace_complete") is True
             and worker.get("attempted_event_count") == 50_000
             and worker.get("written_event_count") == 50_000
             and index.get("attempted_events") == index.get("written_events") == 50_000
             and index.get("complete") is True,
             "PRESSURE_TRACE_ON_COUNTS")
    else:
        need(worker.get("attempted_event_count") == worker.get("written_event_count") == 0
             and index.get("attempted_events") == index.get("written_events") == 0
             and index.get("enabled") is False and index.get("complete") is True,
             "PRESSURE_TRACE_OFF_NOT_ZERO")
    need(index.get("rejected_events") == 0 and index.get("open_spans") == 0,
         "PRESSURE_INDEX_REJECTIONS_OR_OPEN_SPANS")
    heap = worker.get("heap", {})
    need(heap.get("capacity_bytes") == 16 * MIB and type(heap.get("charged_peak_bytes")) is int
         and 0 <= heap["charged_peak_bytes"] <= 16 * MIB
         and heap.get("denied_allocations") == 0,
         "PRESSURE_WORKER_HEAP_LIMIT")
    need(index.get("remote_producer_arena_bytes") == 4 * MIB
         and index.get("configured_producer_wait_ms") == 100,
         "PRESSURE_PRODUCER_ARENA_OR_WAIT_CONFIG")
    return {"worker": worker, "index": index}


def _validate_overlap(report: dict, *, expected_required: bool) -> None:
    overlap = report.get("simultaneous_pressure_overlap", {})
    rows = overlap.get("rounds")
    need(isinstance(rows, list) and len(rows) == report.get("requested_rounds"),
         "PRESSURE_OVERLAP_ROUND_COVERAGE")
    if not expected_required:
        need(overlap.get("applicability") == "NOT_APPLICABLE" and overlap.get("verified") is False
             and all(r.get("applicability") == "NOT_APPLICABLE" and r.get("verified") is False
                     and r.get("gate_observed") is False and r.get("observed_worker_chunk_put_count") == 0
                     for r in rows), "PRESSURE_OVERLAP_NOT_APPLICABLE_SCOPE")
        return
    need(overlap.get("applicability") == "REQUIRED" and overlap.get("verified") is True,
         "PRESSURE_OVERLAP_REQUIRED_NOT_VERIFIED")
    for row in rows:
        need(row.get("applicability") == "REQUIRED" and row.get("verified") is True
             and row.get("gate_observed") is True
             and type(row.get("s3_response_hold_ns")) is int
             and row["s3_response_hold_ns"] >= 400_000_000,
             "PRESSURE_GATE_OR_RESPONSE_HOLD_INVALID")
        identity = row.get("helper_target_identity", {})
        samples = row.get("helper_vm_samples_during_held_put")
        need(_positive_int(identity.get("host_pid")) and _positive_int(identity.get("namespace_pid"))
             and _positive_int(identity.get("start_ticks"))
             and identity.get("exe") == "/opt/granular-telemetry/telemetry-extension"
             and isinstance(samples, list) and len(samples) >= 3,
             "PRESSURE_HELPER_PROCESS_SAMPLES_MISSING")
        observed_ids = set()
        for sample in samples:
            hierarchy = sample.get("nspid_hierarchy")
            need(sample.get("pid") == identity["namespace_pid"]
                 and sample.get("start_ticks") == identity["start_ticks"]
                 and sample.get("exe") == identity["exe"]
                 and sample.get("within_40_mib_vmsize") is True
                 and type(sample.get("vmsize_kib")) is int
                 and 0 < sample["vmsize_kib"] * 1024 <= 40 * MIB
                 and isinstance(hierarchy, list) and hierarchy
                 and hierarchy[0] == identity["host_pid"]
                 and hierarchy[-1] == identity["namespace_pid"],
                 "PRESSURE_HELPER_LIMIT_OR_IDENTITY_MISMATCH")
            observed_ids.add((sample["pid"], sample["start_ticks"], sample["exe"],
                              tuple(sample["nspid_hierarchy"])))
        need(len(observed_ids) == 1, "PRESSURE_HELPER_IDENTITY_CHANGED_DURING_GATE")
        need(type(row.get("worker_capacity_bytes")) is int
             and row["worker_capacity_bytes"] == 16 * MIB
             and type(row.get("worker_charged_live_bytes_at_hold")) is int
             and 12 * MIB <= row["worker_charged_live_bytes_at_hold"] <= 16 * MIB
             and type(row.get("worker_charged_peak_bytes_at_hold")) is int
             and row["worker_charged_peak_bytes_at_hold"] >= 12 * MIB,
             "PRESSURE_WORKER_OVERLAP_ALLOCATION_MISSING")


def _check_actual_bootstrap(entry: dict, contract: dict) -> dict:
    refs = entry.get("artifact_refs")
    if not isinstance(refs, dict):
        raise Pending("Q6_ARTIFACT_REFS_MISSING")
    archive_path, _ = verify_ref(refs.get("archive"), json_cap=1)
    cache_path, cache = verify_ref(refs.get("cache_proof"))
    get_path, get_proof = verify_ref(refs.get("full_get_proof"))
    need(cache is not None and get_proof is not None, "Q6_CACHE_OR_FULL_GET_PROOF_REQUIRED")
    archive_sha, archive_bytes = _hash_file(archive_path)
    need(cache.get("status") == "FULL_ARTIFACT_SHA_VERIFIED_METADATA_EXTRACTED"
         and cache.get("sha256") == archive_sha and cache.get("bytes") == archive_bytes,
         "Q6_CACHE_PROOF_MISMATCH")
    need(get_proof.get("schema") == "current-bootstrap-raw-full-s3-readback-v1"
         and get_proof.get("status") == "FULL_REMOTE_RAW_ARTIFACT_VERIFIED"
         and get_proof.get("full_get", {}).get("sha256") == archive_sha
         and get_proof.get("full_get", {}).get("bytes") == archive_bytes
         and get_proof.get("sha256") == archive_sha
         and get_proof.get("bytes") == archive_bytes
         and get_proof.get("lambda_invoked") is False,
         "Q6_FULL_GET_PROOF_MISMATCH")
    q6_pin = contract["q6_raw_proof"]
    need(get_proof.get("run_id") == q6_pin["run_id"]
         and get_proof.get("artifact_id") == q6_pin["artifact_id"]
         and cache.get("artifact_id") == q6_pin["artifact_id"]
         and get_proof.get("bucket") == q6_pin["bucket"]
         and get_proof.get("key") == q6_pin["key"]
         and get_proof.get("etag", "").strip('"') == q6_pin["etag"]
         and _hash_file(cache_path)[0] == q6_pin["cache_proof_sha256"]
         and _hash_file(get_path)[0] == q6_pin["full_get_proof_sha256"]
         and archive_bytes == q6_pin["artifact_bytes"]
         and archive_sha == q6_pin["artifact_sha256"],
         "Q6_RUN_ARTIFACT_ID_MISMATCH")
    with zipfile.ZipFile(archive_path, "r") as archive:
        infos = archive.infolist()
        names = [i.filename for i in infos]
        need(sum(i.file_size for i in infos) <= 512 * MIB, "Q6_ZIP_EXPANDED_SIZE_CAP")
        need(len(names) == len(set(names)), "Q6_ZIP_DUPLICATE_MEMBER")
        for info in infos:
            p = PurePosixPath(info.filename)
            need(not p.is_absolute() and all(x not in ("", ".", "..") for x in p.parts),
                 "Q6_ZIP_UNSAFE_MEMBER")
            mode = info.external_attr >> 16
            need(not stat.S_ISLNK(mode), "Q6_ZIP_SYMLINK_MEMBER")
        required = {"execution.json", "runtime-response.json", "observation.json",
                    "helper-capture-receipt.json", "s3-events.json", "verified-s3-artifacts.json"}
        need(required.issubset(set(names)), "Q6_ZIP_REQUIRED_MEMBERS_MISSING")
        execution = json.loads(archive.read("execution.json"))
        runtime = json.loads(archive.read("runtime-response.json"))
        helper = json.loads(archive.read("helper-capture-receipt.json"))
        events = json.loads(archive.read("s3-events.json"))
        verified_artifacts = json.loads(archive.read("verified-s3-artifacts.json"))
        need(isinstance(verified_artifacts, list), "Q6_VERIFIED_ARTIFACTS_LIST")
        verified_by_key = {}
        for item in verified_artifacts:
            need(isinstance(item, dict) and isinstance(item.get("key"), str)
                 and isinstance(item.get("local_object_path"), str), "Q6_VERIFIED_ARTIFACT_ROW")
            need(item["key"] not in verified_by_key, "Q6_VERIFIED_ARTIFACT_DUPLICATE")
            verified_by_key[item["key"]] = item
        need(execution.get("schema") == "current-native-bootstrap-execution-v1"
             and execution.get("status") == "ACTUAL_BOOTSTRAP_FULL_TRACE_FIXTURE_SUCCEEDED_NOT_ADMISSION"
             and execution.get("source_freeze_sha256") == contract["source_freeze_sha256"]
             and execution.get("build_manifest_sha256") == contract["build_manifest_sha256"]
             and execution.get("query_success") is True
             and execution.get("correctness_success") is True
             and execution.get("cleanup_complete") is True
             and execution.get("combined_memory_admitted") is False
             and execution.get("campaign_admission") is False
             and execution.get("lambda_invoked") is False
             and execution.get("physical_rss_hard_cap") is False
             and execution.get("test_private_key_deleted") is True
             and execution.get("private_material_scan", {}).get("found") is False,
             "Q6_EXECUTION_SEMANTICS")
        need(runtime.get("query_success") is True and runtime.get("correctness_success") is True
             and runtime.get("trace_complete") is True and runtime.get("archive_complete") is True,
             "Q6_RUNTIME_SEMANTICS")
        need(helper.get("archive_complete") is True, "Q6_HELPER_ARCHIVE_INCOMPLETE")
        need(isinstance(events, list), "Q6_S3_EVENT_LIST_REQUIRED")
        event_by_key = {}
        for row in events:
            if not isinstance(row, dict) or row.get("method") != "PUT":
                continue
            key, path = row.get("key"), row.get("path")
            if isinstance(key, str) and isinstance(path, str):
                need(key not in event_by_key, "Q6_DUPLICATE_S3_PUT_KEY")
                event_by_key[key] = (row, path)
        helper_artifacts = helper.get("artifacts")
        need(isinstance(helper_artifacts, list), "Q6_HELPER_ARTIFACT_ROWS")
        artifact_by_suffix = {}
        helper_by_key = {}
        for row in helper_artifacts:
            key = row.get("key")
            if isinstance(key, str):
                artifact_by_suffix[key.rsplit("/", 1)[-1]] = row
                need(key not in helper_by_key, "Q6_HELPER_ARTIFACT_DUPLICATE_KEY")
                helper_by_key[key] = row
        need(set(helper_by_key) == set(event_by_key) & set(verified_by_key),
             "Q6_HELPER_EVENT_AND_VERIFICATION_COVERAGE")
        for key, row in helper_by_key.items():
            event, event_path = event_by_key[key]
            verified = verified_by_key[key]
            need(event_path == verified.get("local_object_path"), "Q6_HELPER_OBJECT_PATH_MISMATCH")
            member_name = event_path.removeprefix("/output/")
            need(member_name in names, "Q6_HELPER_MEMBER_MISSING")
            member_bytes = archive.read(member_name)
            need(len(member_bytes) == row.get("bytes") == event.get("bytes") == verified.get("bytes")
                 and sha_bytes(member_bytes) == row.get("sha256") == event.get("sha256")
                 == verified.get("sha256"), "Q6_HELPER_MEMBER_IDENTITY")
        index_rows = [r for r in helper_artifacts if str(r.get("key", "")).endswith("/trace/trace-index.json")]
        need(len(index_rows) == 1, "Q6_TRACE_INDEX_ARTIFACT_MISSING")
        index_row = index_rows[0]
        index_key = index_row["key"]
        need(index_key in event_by_key, "Q6_TRACE_INDEX_PUT_MISSING")
        need(index_key in verified_by_key, "Q6_TRACE_INDEX_VERIFIED_ARTIFACT_MISSING")
        index_event, index_zip_path = event_by_key[index_key]
        verified_index = verified_by_key[index_key]
        need(verified_index.get("local_object_path") == index_zip_path,
             "Q6_TRACE_INDEX_OBJECT_MAP_DISAGREEMENT")
        member = index_zip_path.removeprefix("/output/")
        need(member in names, "Q6_TRACE_INDEX_MEMBER_MISSING")
        index_raw = archive.read(member)
        need(len(index_raw) == index_row.get("bytes") == index_event.get("bytes")
             and sha_bytes(index_raw) == index_row.get("sha256") == index_event.get("sha256"),
             "Q6_TRACE_INDEX_MEMBER_IDENTITY")
        index = json.loads(index_raw)
        need(index.get("complete") is True and index.get("enabled") is True
             and index.get("attempted_events") == index.get("encoded_events") == index.get("written_events")
             and type(index.get("written_events")) is int and index["written_events"] >= 177_000
             and index.get("rejected_events") == 0 and index.get("open_spans") == 0,
             "Q6_TRACE_INDEX_NOT_COMPLETE")
        chunks = index.get("chunks")
        need(isinstance(chunks, list) and chunks, "Q6_TRACE_CHUNK_ROWS_MISSING")
        expected_sequence = 0
        total_chunk_events = 0
        chunk_dir = Path(tempfile.mkdtemp(prefix="current-native-q6-trace-"))
        try:
            (chunk_dir / "trace-index.json").write_bytes(index_raw)
            for ordinal, chunk in enumerate(chunks):
                need(isinstance(chunk, dict) and chunk.get("ordinal") == ordinal
                     and chunk.get("first_sequence") == expected_sequence
                     and type(chunk.get("events")) is int and chunk["events"] > 0
                     and type(chunk.get("last_sequence")) is int
                     and chunk["last_sequence"] >= expected_sequence,
                     "Q6_CHUNK_SEQUENCE_INVALID")
                expected_sequence = chunk["last_sequence"] + 1
                total_chunk_events += chunk["events"]
                filename = chunk.get("filename")
                need(isinstance(filename, str) and PurePosixPath(filename).name == filename
                     and filename.startswith("chunk-") and filename.endswith(".gtrace"),
                     "Q6_CHUNK_FILENAME_INVALID")
                key = index_key.rsplit("/", 1)[0] + "/" + filename
                need(key in event_by_key, "Q6_CHUNK_PUT_MISSING:" + filename)
                event, zip_path = event_by_key[key]
                member = zip_path.removeprefix("/output/")
                need(member in names, "Q6_CHUNK_MEMBER_MISSING:" + filename)
                raw = archive.read(member)
                need(len(raw) == chunk.get("bytes") == event.get("bytes")
                     and sha_bytes(raw) == chunk.get("sha256") == event.get("sha256"),
                     "Q6_CHUNK_MEMBER_IDENTITY:" + filename)
                (chunk_dir / filename).write_bytes(raw)
            need(total_chunk_events == index["written_events"]
                 and expected_sequence == index["written_events"], "Q6_CHUNK_EVENT_COVERAGE")
            trace_reader_path = _safe_path(TRACE_READER_PATH)
            reader_sha, _ = _hash_file(trace_reader_path)
            need(reader_sha == contract["q6_raw_proof"]["trace_reader_sha256"],
                 "TRACE_READER_BYTES_CHANGED")
            spec = importlib.util.spec_from_file_location(
                "pinned_current_trace_reader", trace_reader_path)
            need(spec is not None and spec.loader is not None, "TRACE_READER_IMPORT")
            reader = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(reader)
            for chunk in chunks:
                actual_rows = reader.events(chunk_dir, dict(index, chunks=[chunk]))
                first_sequence = None
                last_sequence = None
                actual_count = 0
                for event in actual_rows:
                    if first_sequence is None:
                        first_sequence = event["sequence"]
                    last_sequence = event["sequence"]
                    actual_count += 1
                need((first_sequence, last_sequence, actual_count) ==
                     (chunk["first_sequence"], chunk["last_sequence"], chunk["events"]),
                     "Q6_CHUNK_SEQUENCE_RANGE_OR_COUNT_MISMATCH")
            audit = reader.inspect(chunk_dir, integrity_only=False)
            cov = audit.get("identity_coverage", {})
            counts = cov.get("checked_boundary_event_counts", {})
            need(audit.get("complete") is True and audit.get("errors") == []
                 and audit.get("events") == index["written_events"]
                 and audit.get("unfinished_spans") == 0
                 and cov.get("complete") is True and cov.get("errors") == []
                 and cov.get("contract") == "parquet-reader-page-batch-v1"
                 and cov.get("distinct_pages", 0) > 0,
                 "Q6_TRACE_SEQUENCE_OR_PAGE_IDENTITY_AUDIT")
            return {"status": "SEMANTICS_AND_FULL_GET_CHECKED", "events": audit["events"],
                    "chunks": len(chunks), "distinct_pages": cov["distinct_pages"],
                    "archive_sha256": archive_sha, "full_get_sha256": get_proof["full_get"]["sha256"]}
        finally:
            import shutil
            shutil.rmtree(chunk_dir)


def _check_fresh_controls(entry: dict, contract: dict) -> dict:
    runs = entry.get("runs")
    if not isinstance(runs, list) or len(runs) != 4:
        raise Pending("FRESH_CONTROLS_REQUIRE_FOUR_RUNS")
    expected = {"on-fresh1", "on-fresh2", "off-fresh1", "off-fresh2"}
    seen = set()
    jobs, boots, controllers, containers, workers, helpers = set(), set(), set(), set(), set(), set()
    modes = {"on": 0, "off": 0}
    for run in runs:
        if not isinstance(run, dict):
            raise Pending("FRESH_CONTROL_RUN_BINDING_INVALID")
        scenario = run.get("scenario_id")
        need(scenario in expected and scenario not in seen, "FRESH_CONTROL_SCENARIO_INVALID_OR_DUPLICATE")
        seen.add(scenario)
        report, binding, runner = _hosted_run(run, contract, scenario)
        gh, host, container = (binding.get(x, {}) for x in ("github", "host", "container"))
        mode = "on" if scenario.startswith("on-") else "off"
        modes[mode] += 1
        need(report.get("complete") is True and report.get("error") is None,
             "FRESH_CONTROL_REPORT_SEMANTICS")
        rounds = _all_rounds(report)
        need(len(rounds) == 1, "FRESH_CONTROL_ONE_ROUND_REQUIRED")
        observed = _validate_pressure_round(report, rounds[0], contract, mode=mode)
        worker, idx = observed["worker"], observed["index"]
        overlap = report.get("simultaneous_pressure_overlap", {})
        overlap_rounds = overlap.get("rounds", [])
        need(worker.get("status") == "complete" and type(worker.get("worker_pid")) is int
             and type(worker.get("worker_start_ticks")) is int and overlap.get("verified") is True
             and len(overlap_rounds) == 1, "FRESH_CONTROL_WORKER_OR_HELPER_OBSERVATION")
        _validate_overlap(report, expected_required=True)
        helper = overlap_rounds[0].get("helper_target_identity", {})
        need(type(helper.get("host_pid")) is int and type(helper.get("start_ticks")) is int
             and helper.get("exe") == "/opt/granular-telemetry/telemetry-extension",
             "FRESH_CONTROL_HELPER_PROCESS_IDENTITY")
        run_key = (gh["run_id"], gh["run_attempt"], str(gh["job_id"]))
        job_key = str(gh["job_id"])
        controller_key = (host["boot_id"], host["controller_pid"], host["controller_start_ticks"])
        container_key = (host["boot_id"], container["host_pid"], container["host_start_ticks"],
                         container["container_pid"], container["container_start_ticks"], container["container_id"])
        worker_key = (host["boot_id"], worker["worker_pid"], worker["worker_start_ticks"])
        helper_key = (host["boot_id"], helper["host_pid"], helper["start_ticks"])
        need(run_key not in jobs and job_key not in jobs and host["boot_id"] not in boots
             and controller_key not in controllers and container_key not in containers
             and worker_key not in workers and helper_key not in helpers,
             "FRESH_CONTROL_HOST_OR_JOB_REUSED")
        jobs.add(run_key); jobs.add(job_key); boots.add(host["boot_id"])
        controllers.add(controller_key); containers.add(container_key)
        workers.add(worker_key); helpers.add(helper_key)
    need(seen == expected and modes == {"on": 2, "off": 2}, "FRESH_CONTROL_TREATMENT_COVERAGE")
    return {"status": "SEMANTICS_CHECKED", "runs": 4, "on": 2, "off": 2}


def _check_whole_memory(entry: dict, contract: dict) -> dict:
    runs = entry.get("runs")
    expected_scenarios = {"on-warm20", "off-warm20", "on-fresh1", "on-fresh2",
                          "off-fresh1", "off-fresh2", "failure-trace_cap",
                          "failure-collector_sink_failure"}
    need(isinstance(runs, list) and len(runs) == len(expected_scenarios),
         "MEMORY_SCOPE_REQUIRES_ALL_EIGHT_HOSTED_RUNS")
    memory = contract["memory_envelope"]
    need(memory["worker_fixed_heap_bytes"] + memory["helper_rlimit_as_bytes"]
         + memory["unassigned_headroom_bytes"] == memory["combined_allocation_cap_bytes"]
         and memory["accounted_bytes"] == memory["worker_fixed_heap_bytes"]
         + memory["helper_rlimit_as_bytes"] == 56 * MIB
         and memory["worker_producer_arena_bytes"] <= memory["worker_fixed_heap_bytes"]
         and memory["helper_rust_global_alloc_cap_bytes"] <= memory["helper_rlimit_as_bytes"]
         and memory["helper_arena_bytes"] <= memory["helper_rlimit_as_bytes"]
         and memory["shared_ring_mapping_bytes"] <= memory["helper_rlimit_as_bytes"],
         "MEMORY_CONTRACT_ARITHMETIC")
    seen = set()
    for row in runs:
        scenario = row.get("scenario_id") if isinstance(row, dict) else None
        need(scenario in expected_scenarios and scenario not in seen, "MEMORY_RUN_SET_INVALID")
        seen.add(scenario)
        report, _, _ = _hosted_run(row, contract, scenario)
        rounds = _all_rounds(report)
        expected_rounds = 20 if scenario.endswith("warm20") else 1
        need(len(rounds) == expected_rounds, "MEMORY_ROUND_COUNT_MISMATCH")
        rlimit = report.get("helper_launcher_rlimit", {})
        snapshots = report.get("helper_allocator_snapshots", [])
        need(rlimit.get("requested_bytes") == 40 * MIB
             and rlimit.get("effective_bytes") == 40 * MIB
             and rlimit.get("hard_bytes") == 40 * MIB,
             "MEMORY_HELPER_WHOLE_PROCESS_LIMIT")
        need(isinstance(snapshots, list) and {x.get("boundary") for x in snapshots if isinstance(x, dict)}
             == {"startup", "shutdown"}
             and all(x.get("cap_bytes") == 31 * MIB
                     and type(x.get("high_water_bytes")) is int
                     and 0 <= x["high_water_bytes"] <= 31 * MIB
                     and x.get("denied_allocations") == 0 for x in snapshots),
             "MEMORY_ALLOCATOR_BOUNDARIES_OR_CAP")
        mode = "on" if scenario.startswith("on-") or scenario.startswith("failure-") else "off"
        fault = scenario.removeprefix("failure-") if scenario.startswith("failure-") else None
        for round_row in rounds:
            observed = _validate_pressure_round(report, round_row, contract, mode=mode, fault_case=fault)
            idx = observed["index"]
            need(idx.get("telemetry_arena_capacity_bytes") == 10 * MIB
                 and idx.get("shared_ring_mapping_bytes") == memory["shared_ring_mapping_bytes"],
                 "MEMORY_HELPER_ARENA_OR_RING_BINDING")
            worker = observed["worker"]
            need(worker.get("heap", {}).get("charged_peak_bytes", 0) >= 12 * MIB,
                 "MEMORY_WORKER_PRESSURE_NOT_HELD")
        _validate_overlap(report, expected_required=scenario != "failure-collector_sink_failure")
    need(seen == expected_scenarios, "MEMORY_SCENARIO_COVERAGE")
    return {"status": "SEMANTICS_CHECKED", "total_bytes": 64 * MIB,
            "accounted_bytes": 56 * MIB, "physical_rss_hard_cap": False}


def _check_warm(entry: dict, contract: dict, legacy, name: str, pins: dict,
                candidate: dict) -> dict:
    expected = "on-warm20" if name == "warm_trace_on" else "off-warm20"
    runs = entry.get("runs")
    need(isinstance(runs, list) and len(runs) == 1, "WARM_ONE_HOSTED_JOB_REQUIRED")
    report, _, _ = _hosted_run(runs[0], contract, expected)
    # Reuse the old, precise 20-round diagnostic checks, then bind all round
    # count, heap, producer and process observations to current report bytes.
    legacy.check_report(name, [runs[0]["report"]], pins, entry, candidate)
    rounds = _all_rounds(report)
    need(len(rounds) == 20, "WARM_REQUIRES_TWENTY_ROUNDS")
    mode = "on" if name == "warm_trace_on" else "off"
    for round_row in rounds:
        _validate_pressure_round(report, round_row, contract, mode=mode)
    return {"status": "SEMANTICS_CHECKED", "rounds": 20, "scenario_id": expected}


def _check_producer_wait(entry: dict, contract: dict) -> dict:
    runs = entry.get("runs")
    expected = {"on-warm20", "off-warm20", "on-fresh1", "on-fresh2",
                "off-fresh1", "off-fresh2", "failure-trace_cap",
                "failure-collector_sink_failure"}
    need(isinstance(runs, list) and len(runs) == len(expected),
         "PRODUCER_WAIT_REQUIRES_ALL_EIGHT_HOSTED_RUNS")
    seen, measurements = set(), []
    for row in runs:
        scenario = row.get("scenario_id") if isinstance(row, dict) else None
        need(scenario in expected and scenario not in seen, "PRODUCER_WAIT_SCENARIO_SET_INVALID")
        seen.add(scenario)
        report, _, _ = _hosted_run(row, contract, scenario)
        mode = "on" if scenario.startswith("on-") or scenario.startswith("failure-") else "off"
        fault = scenario.removeprefix("failure-") if scenario.startswith("failure-") else None
        for round_row in _all_rounds(report):
            idx = _validate_pressure_round(report, round_row, contract, mode=mode, fault_case=fault)["index"]
            wait_ns = idx.get("producer_max_wait_ns")
            configured = idx.get("configured_producer_wait_ms")
            need(type(wait_ns) is int and wait_ns >= 0 and configured == 100
                 and wait_ns <= 100_000_000,
                 "PRODUCER_WAIT_LIMIT_OR_CONFIGURATION")
            measurements.append(wait_ns)
    need(seen == expected and measurements, "PRODUCER_WAIT_COVERAGE_MISSING")
    return {"status": "SEMANTICS_CHECKED", "observations": len(measurements),
            "configured_wait_ms": 100,
            "max_observed_wait_ms": max(measurements) / 1_000_000,
            "saturation_demonstrated": False}


def _check_failure_teardown(entry: dict, contract: dict) -> dict:
    runs = entry.get("runs")
    expected = {"failure-trace_cap", "failure-collector_sink_failure"}
    need(isinstance(runs, list) and len(runs) == 2, "FAILURE_REQUIRES_TWO_FAULT_JOBS")
    seen, host_jobs, boots = set(), set(), set()
    for row in runs:
        scenario = row.get("scenario_id") if isinstance(row, dict) else None
        need(scenario in expected and scenario not in seen, "FAILURE_SCENARIO_DUPLICATE_OR_UNKNOWN")
        seen.add(scenario)
        fault = scenario.removeprefix("failure-")
        report, binding, runner = _hosted_run(row, contract, scenario)
        need(report.get("complete") is True and report.get("failure_case") == fault
             and report.get("fault_triggered") is True
             and report.get("failure_type") == ("TRACE_CAP" if fault == "trace_cap" else "COLLECTOR_SINK_FAILURE")
             and report.get("helper_teardown_complete") is True
             and report.get("worker_teardown_complete") is True
             and report.get("partial_evidence_retained") is True,
             "FAILURE_EXPECTED_CASE_OR_TEARDOWN")
        rounds = _all_rounds(report)
        need(len(rounds) == 1, "FAILURE_ONE_ROUND_REQUIRED")
        observed = _validate_pressure_round(report, rounds[0], contract, mode="on", fault_case=fault)
        rr = rounds[0]
        need(rr.get("helper_receipt_settled") is True and rr.get("helper_receipt_incomplete") is True
             and rr.get("partial_workspace_retained") is True,
             "FAILURE_RECEIPT_OR_WORKSPACE_RETENTION")
        late = rr.get("late_receipt", {})
        need(late.get("status") == "INCOMPLETE" and late.get("trace_complete") is False
             and late.get("resources_complete") is True and late.get("archive_complete") is True
             and late.get("final_workspace_cleanup") is False,
             "FAILURE_PARTIAL_RECEIPT_SEMANTICS")
        audit = rr.get("retention_integrity", {}).get("audit", {})
        need(audit.get("complete") is True and audit.get("errors") == [],
             "FAILURE_PARTIAL_RETENTION_INTEGRITY")
        index = observed["index"]
        need(index.get("attempted_events") == report["sequential_rounds"][0]["worker_before_runtime_done"].get("attempted_event_count")
             and index.get("written_events") == report["sequential_rounds"][0]["worker_before_runtime_done"].get("written_event_count"),
             "FAILURE_RETAINED_INDEX_WORKER_COUNT_MISMATCH")
        gh, host = binding["github"], binding["host"]
        job = (gh["run_id"], gh["run_attempt"], str(gh["job_id"]))
        need(job not in host_jobs and host["boot_id"] not in boots,
             "FAILURE_HOST_OR_JOB_REUSED")
        host_jobs.add(job); boots.add(host["boot_id"])
        _validate_overlap(report, expected_required=fault != "collector_sink_failure")
        need(runner.get("result", {}).get("probe_exit_code") == 0
             and runner.get("result", {}).get("extension_exit_code") == 0,
             "FAILURE_PROBE_OR_HELPER_EXIT_NOT_ZERO")
    need(seen == expected, "FAILURE_SCENARIO_COVERAGE")
    return {"status": "SEMANTICS_CHECKED", "faults": sorted(seen),
            "partial_retention_verified": True}


def _canonical_sha(value) -> str:
    return sha_bytes(json.dumps(value, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False).encode("utf-8"))


def _archive_ref(entry: dict, key: str) -> tuple[Path, dict]:
    row = entry.get(key)
    need(isinstance(row, dict), "CURRENT_ARCHIVE_REF_MISSING:" + key)
    cap = 64 * MIB if key in ("manifest", "local_member_audit") else 2 * MIB
    path, doc = verify_ref(row, json_cap=cap)
    need(doc is not None, "CURRENT_ARCHIVE_JSON_REQUIRED:" + key)
    return path, doc


def _same_local_ref(descriptor_ref: dict, candidate_ref: dict) -> bool:
    return (isinstance(descriptor_ref, dict) and isinstance(candidate_ref, dict)
            and Path(descriptor_ref.get("path", "")).name == Path(candidate_ref.get("path", "")).name
            and descriptor_ref.get("bytes") == candidate_ref.get("bytes")
            and descriptor_ref.get("sha256") == candidate_ref.get("sha256"))


def _expected_frozen_source_rows(frozen_rows: list) -> tuple[list, int]:
    need(isinstance(frozen_rows, list), "CURRENT_FREEZE_ROWS_INVALID")
    expected, seen, total = [], set(), 0
    for frozen in frozen_rows:
        need(isinstance(frozen, dict), "CURRENT_FREEZE_ROW_INVALID")
        rel = frozen.get("path")
        need(isinstance(rel, str) and rel not in seen, "CURRENT_FREEZE_PATH_DUPLICATE")
        seen.add(rel)
        # The archive body proves content against the frozen SHA; this binds the saved
        # mode to the current no-symlink path metadata without trusting the audit JSON.
        live = _safe_source_metadata_path(rel)
        mode = stat.S_IMODE(live.stat().st_mode)
        row = {"path":rel,"archive_member":rel,"type":"file","mode":mode,
               "bytes":frozen.get("bytes"),"sha256":frozen.get("sha256"),
               "archived_path":frozen.get("archived_path")}
        need(type(row["bytes"]) is int and row["bytes"] >= 0
             and isinstance(row["sha256"],str) and len(row["sha256"]) == 64
             and isinstance(row["archived_path"],str), "CURRENT_FREEZE_ROW_IDENTITY")
        expected.append(row)
        total += row["bytes"]
    expected.sort(key=lambda r:r["path"])
    return expected, total


def _safe_source_metadata_path(rel: str) -> Path:
    """Stat a frozen source path without following links; regular hardlinks are valid."""
    if not isinstance(rel, str) or not rel:
        raise Pending("SOURCE_PATH_MISSING_OR_INVALID")
    pure = PurePosixPath(rel)
    if pure.is_absolute() or pure.as_posix() != rel or any(x in ("", ".", "..") for x in pure.parts):
        raise Pending("SOURCE_PATH_NOT_CANONICAL_RELATIVE")
    if any(x.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"} for x in pure.parts):
        raise Pending("RESERVED_PATH_FORBIDDEN")
    path = ROOT
    for index, part in enumerate(pure.parts):
        path = path / part
        try:
            info = path.lstat()
        except OSError as exc:
            raise Pending("SOURCE_PATH_MISSING:" + rel) from exc
        if stat.S_ISLNK(info.st_mode):
            raise Pending("SOURCE_PATH_SYMLINK:" + rel)
        if index < len(pure.parts) - 1 and not stat.S_ISDIR(info.st_mode):
            raise Pending("SOURCE_PATH_PARENT_NOT_DIRECTORY:" + rel)
    if not stat.S_ISREG(info.st_mode):
        raise Pending("SOURCE_PATH_NOT_REGULAR:" + rel)
    return path


def _validate_frozen_source_rows(frozen_rows: list, source_rows: list) -> tuple[list, int]:
    expected, total = _expected_frozen_source_rows(frozen_rows)
    need(source_rows == expected, "CURRENT_ARCHIVE_SOURCE_ROWS_DIFFER_FROM_FREEZE")
    return expected, total


def _require_exact_archive_members(all_rows: list, source_rows: list, control_rows: list) -> list:
    expected = sorted(source_rows + control_rows, key=lambda r:r["archive_member"])
    need(all_rows == expected, "CURRENT_ARCHIVE_MEMBER_ROWS_MISMATCH")
    return expected


def _check_current_source_control_archive(entry: dict, contract: dict) -> dict:
    """Verify exact current freeze/build members and independent remote FULL_GET."""
    refs = entry.get("current_archive")
    need(isinstance(refs, dict), "CURRENT_SOURCE_ARCHIVE_BINDING_MISSING")
    descriptor_path, descriptor = _archive_ref(refs, "descriptor")
    manifest_path, manifest = _archive_ref(refs, "manifest")
    audit_path, audit = _archive_ref(refs, "local_member_audit")
    proof_path, proof = _archive_ref(refs, "remote_proof")
    auditor_row = refs.get("remote_auditor")
    need(isinstance(auditor_row, dict), "CURRENT_ARCHIVE_REMOTE_AUDITOR_REF_MISSING")
    auditor_path = _safe_path(auditor_row.get("path"))
    auditor_sha, auditor_bytes = _hash_file(auditor_path)
    need(type(auditor_row.get("bytes")) is int and auditor_row["bytes"] == auditor_bytes
         and auditor_row.get("sha256") == auditor_sha, "CURRENT_ARCHIVE_REMOTE_AUDITOR_REF_MISMATCH")
    auditor_source = auditor_path.read_text(encoding="utf-8")
    need('ACCOUNT = "356764711652"' in auditor_source
         and "ExpectedBucketOwner" in auditor_source
         and "get_caller_identity" in auditor_source,
         "CURRENT_ARCHIVE_REMOTE_AUDITOR_OWNER_GUARD")
    archive_ref = refs.get("archive")
    need(isinstance(archive_ref, dict), "CURRENT_SOURCE_ARCHIVE_BYTES_REF_MISSING")
    archive_path = _safe_path(archive_ref.get("path"))
    need(archive_path.stat().st_size <= 1024**3, "CURRENT_SOURCE_ARCHIVE_COMPRESSED_CAP")
    archive_sha, archive_bytes = _hash_file(archive_path)
    need(type(archive_ref.get("bytes")) is int and archive_ref["bytes"] == archive_bytes
         and archive_ref.get("sha256") == archive_sha, "CURRENT_SOURCE_ARCHIVE_BYTES_MISMATCH")

    freeze_path = _safe_path("evidence/source/freeze.json")
    build_path = _safe_path("evidence/build/manifest.json")
    freeze_sha, freeze_bytes = _hash_file(freeze_path)
    build_sha, build_bytes = _hash_file(build_path)
    need(freeze_sha == contract["source_freeze_sha256"]
         and build_sha == contract["build_manifest_sha256"], "CURRENT_ARCHIVE_PARENT_IDENTITY")
    freeze = _read_json(freeze_path, 32 * MIB)
    build_doc = _read_json(build_path, 2 * MIB)
    need(build_doc.get("source_freeze_sha256") == freeze_sha, "CURRENT_ARCHIVE_BUILD_FREEZE_BINDING")

    need(manifest.get("schema") == "current-source-control-archive-manifest-v1"
         and manifest.get("status") == "CURRENT_FREEZE_AND_BUILD_MEMBERS_PINNED"
         and manifest.get("source_freeze_sha256") == freeze_sha
         and manifest.get("build_manifest_sha256") == build_sha
         and manifest.get("source_freeze") == {"path":"evidence/source/freeze.json","bytes":freeze_bytes,"sha256":freeze_sha}
         and manifest.get("build_manifest") == {"path":"evidence/build/manifest.json","bytes":build_bytes,"sha256":build_sha}
         and manifest.get("campaign_admission") is False and manifest.get("lambda_invoked") is False,
         "CURRENT_ARCHIVE_MANIFEST_PARENT_BINDING")
    frozen_rows = freeze.get("artifacts")
    source_rows = manifest.get("source_members")
    control_rows = manifest.get("control_members")
    all_rows = manifest.get("members")
    need(isinstance(frozen_rows, list) and len(frozen_rows) == 45999
         and isinstance(source_rows, list) and len(source_rows) == 45999,
         "CURRENT_ARCHIVE_SOURCE_ROW_COUNT")
    need(isinstance(control_rows, list) and len(control_rows) == 2
         and isinstance(all_rows, list) and len(all_rows) == 46001,
         "CURRENT_ARCHIVE_TOTAL_ROW_COUNT")
    expected_sources, source_bytes = _validate_frozen_source_rows(frozen_rows, source_rows)
    expected_controls = []
    for archive_member, rel, raw, size in (
        ("__closure_control__/evidence/source/freeze.json", "evidence/source/freeze.json", freeze_path.read_bytes(), freeze_bytes),
        ("__closure_control__/evidence/build/manifest.json", "evidence/build/manifest.json", build_path.read_bytes(), build_bytes),
    ):
        expected_controls.append({"path":archive_member,"archive_member":archive_member,"type":"file",
                                  "mode":0o644,"bytes":size,"sha256":sha_bytes(raw),"archived_path":None})
    need(control_rows == expected_controls, "CURRENT_ARCHIVE_CONTROL_ROWS_MISMATCH")
    expected_members = _require_exact_archive_members(all_rows, expected_sources, expected_controls)
    source_rows_sha = _canonical_sha(expected_sources)
    all_rows_sha = _canonical_sha(expected_members)
    raw_bytes = source_bytes + freeze_bytes + build_bytes
    need(manifest.get("source_member_count") == 45999
         and manifest.get("source_path_bytes") == source_bytes
         and manifest.get("source_rows_sha256") == source_rows_sha
         and manifest.get("control_member_count") == 2
         and manifest.get("archive_member_count") == 46001
         and manifest.get("raw_member_bytes") == raw_bytes
         and manifest.get("rows_sha256") == all_rows_sha
         and manifest.get("archive") == {"path":"current-source-control.tar.gz","bytes":archive_bytes,"sha256":archive_sha},
         "CURRENT_ARCHIVE_MANIFEST_COUNTS_OR_DIGESTS")

    need(descriptor.get("schema") == "current-source-control-archive-descriptor-v1"
         and descriptor.get("status") == "LOCAL_FULL_ARCHIVE_AND_ALL_MEMBERS_VERIFIED_PENDING_REMOTE_GET"
         and descriptor.get("source_freeze_sha256") == freeze_sha
         and descriptor.get("build_manifest_sha256") == build_sha
         and descriptor.get("source_freeze") == {"path":"evidence/source/freeze.json","bytes":freeze_bytes,"sha256":freeze_sha}
         and descriptor.get("build_manifest") == {"path":"evidence/build/manifest.json","bytes":build_bytes,"sha256":build_sha}
         and _same_local_ref(descriptor.get("manifest"), refs["manifest"])
         and _same_local_ref(descriptor.get("local_member_audit"), refs["local_member_audit"])
         and Path(descriptor.get("archive", {}).get("path", "")).name == Path(archive_ref["path"]).name
         and descriptor.get("archive", {}).get("bytes") == archive_bytes
         and descriptor.get("archive", {}).get("sha256") == archive_sha
         and descriptor.get("member_count") == 46001
         and descriptor.get("source_member_count") == 45999
         and descriptor.get("control_member_count") == 2
         and descriptor.get("source_path_bytes") == source_bytes
         and descriptor.get("raw_member_bytes") == raw_bytes
         and descriptor.get("rows_sha256") == all_rows_sha
         and descriptor.get("local_member_audit_status") == "ALL_FROZEN_MEMBERS_AND_CONTROLS_VERIFIED"
         and descriptor.get("local_all_members_verified") is True
         and descriptor.get("remote_full_get") is None
         and descriptor.get("campaign_admission") is False and descriptor.get("lambda_invoked") is False,
         "CURRENT_ARCHIVE_DESCRIPTOR_BINDING")

    need(audit.get("schema") == "current-source-control-local-member-audit-v1"
         and audit.get("status") == "ALL_FROZEN_MEMBERS_AND_CONTROLS_VERIFIED"
         and audit.get("archive_sha256") == archive_sha and audit.get("archive_bytes") == archive_bytes
         and audit.get("manifest_sha256") == refs["manifest"].get("sha256")
         and audit.get("member_count") == 46001 and audit.get("source_member_count") == 45999
         and audit.get("control_member_count") == 2 and audit.get("raw_member_bytes") == raw_bytes
         and audit.get("source_path_bytes") == source_bytes and audit.get("rows_sha256") == all_rows_sha
         and audit.get("all_members_verified") is True and audit.get("streaming_readback") is True
         and audit.get("campaign_admission") is False and audit.get("lambda_invoked") is False
         and audit.get("members") == expected_members,
         "CURRENT_ARCHIVE_LOCAL_AUDIT_BINDING")

    # Independently inspect the actual gzip/tar bytes, rather than trusting the local audit.
    seen = set()
    expected_by_member = {r["archive_member"]: r for r in expected_members}
    with tarfile.open(archive_path, mode="r|gz") as tar:
        for info in tar:
            name = info.name
            need(name in expected_by_member and name not in seen,
                 "CURRENT_ARCHIVE_UNEXPECTED_OR_DUPLICATE_MEMBER")
            row = expected_by_member[name]
            need(info.isfile() and not info.issym() and not info.islnk()
                 and info.size == row["bytes"] and stat.S_IMODE(info.mode) == row["mode"],
                 "CURRENT_ARCHIVE_MEMBER_HEADER:" + name)
            fp = tar.extractfile(info)
            need(fp is not None, "CURRENT_ARCHIVE_MEMBER_UNREADABLE:" + name)
            h = hashlib.sha256(); total = 0
            while True:
                block = fp.read(1024 * 1024)
                if not block: break
                total += len(block); h.update(block)
            need(total == row["bytes"] and h.hexdigest() == row["sha256"],
                 "CURRENT_ARCHIVE_MEMBER_CONTENT:" + name)
            seen.add(name)
    need(seen == {r["archive_member"] for r in expected_members}, "CURRENT_ARCHIVE_MEMBER_COVERAGE")

    expected_remote_key = (
        "campaigns/lambda-granular-v3-capture-r10/qualification/current-source-control-archive-v1/"
        + archive_sha + "/current-source-control.tar.gz")
    need(proof.get("schema") == "source-control-full-s3-readback-v1"
         and proof.get("status") == "FULL_REMOTE_ARCHIVE_AND_ALL_MEMBERS_VERIFIED"
         and proof.get("bytes") == archive_bytes and proof.get("sha256") == archive_sha
         and proof.get("bucket") == "harsh-lambda-full-v1-356764711652"
         and proof.get("key") == expected_remote_key
         and proof.get("etag") and proof.get("full_get") == {"bytes":archive_bytes,"sha256":archive_sha}
         and isinstance(proof.get("get_request_id"), str) and bool(proof.get("get_request_id"))
         and type(proof.get("put_performed")) is bool
         and proof.get("auditor_sha256") == auditor_sha
         and proof.get("manifest_sha256") == refs["manifest"].get("sha256")
         and proof.get("source_freeze_sha256") == freeze_sha
         and proof.get("build_manifest_sha256") == build_sha
         and proof.get("lambda_invoked") is False and proof.get("campaign_admission") is False,
         "CURRENT_ARCHIVE_REMOTE_FULL_GET")
    remote_audit = proof.get("member_audit", {})
    need(remote_audit.get("member_count") == 46001 and remote_audit.get("raw_bytes") == raw_bytes
         and remote_audit.get("rows_sha256") == source_rows_sha
         and remote_audit.get("all_rows_sha256") == all_rows_sha
         and remote_audit.get("all_members_verified") is True,
         "CURRENT_ARCHIVE_REMOTE_MEMBER_AUDIT")
    return {"status":"SEMANTICS_AND_FULL_GET_ARCHIVE_CLOSURE_CHECKED",
            "source_member_count":45999,"member_count":46001,
            "source_bytes":source_bytes,"raw_member_bytes":raw_bytes,
            "archive_sha256":archive_sha,"archive_bytes":archive_bytes,
            "source_rows_sha256":source_rows_sha,"rows_sha256":all_rows_sha,
            "remote_full_get_verified":True}


def _check_category(name: str, entry: dict, pins: dict, candidate: dict, legacy, contract: dict) -> dict:
    if name == "actual_bootstrap_full_trace":
        return _check_actual_bootstrap(entry, contract)
    if name in ("warm_trace_on", "warm_trace_off"):
        return _check_warm(entry, contract, legacy, name, pins, candidate)
    if name == "fresh_controls":
        return _check_fresh_controls(entry, contract)
    if name == "whole_memory_scope":
        return _check_whole_memory(entry, contract)
    if name == "producer_wait":
        return _check_producer_wait(entry, contract)
    if name == "failure_teardown":
        return _check_failure_teardown(entry, contract)
    if name == "archive_identity":
        return _check_current_source_control_archive(entry, contract)
    raise Pending("UNKNOWN_CATEGORY:" + name)


def validate(candidate: dict) -> dict:
    category_status = {}
    pending = []
    try:
        contract = load_contract()
        actual = check_actual_identity(contract)
        need(candidate.get("schema") == "current-native-candidate-input-v3", "CANDIDATE_SCHEMA_MISMATCH")
        identity = candidate.get("identity")
        need(isinstance(identity, dict) and all(identity.get(k) == v for k, v in actual.items() if k in ID_FIELDS),
             "CANDIDATE_IDENTITY_MISMATCH")
        need(candidate.get("contract_sha256") == CONTRACT_SHA256, "CANDIDATE_CONTRACT_BINDING")
        global_proofs = check_global_proofs(contract)
        legacy = _load_legacy()
        legacy_manifest = dict(candidate)
        legacy_manifest["schema"] = "current-local-candidate-input-v1"
        legacy_manifest["identity"] = {
            "source_freeze_sha256": actual["source_freeze_sha256"],
            "build_manifest_sha256": actual["build_manifest_sha256"],
            "worker_package_sha256": actual["worker_package_sha256"],
            "telemetry_layer_sha256": actual["telemetry_layer_sha256"],
        }
        pins = legacy.check_identity(legacy_manifest)
    except (Pending, OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        return {
            "schema": "current-native-admission-verification-result-v3",
            "status": "PENDING_EVIDENCE_OR_VALIDATION",
            "category_results": {},
            "pending_reasons": [str(exc)],
            "global_proofs": {},
            "canonical_receipt_written": False,
            "campaign_admission": False,
            "lambda_invoked": False,
            "deployment_authorized": False,
        }
    categories = candidate.get("categories")
    if not isinstance(categories, dict) or set(categories) != set(CATEGORIES):
        return {
            "schema": "current-native-admission-verification-result-v3",
            "status": "PENDING_EVIDENCE_OR_VALIDATION",
            "category_results": {},
            "pending_reasons": ["EIGHT_CATEGORY_SET_MISMATCH"],
            "global_proofs": global_proofs,
            "canonical_receipt_written": False,
            "campaign_admission": False,
            "lambda_invoked": False,
            "deployment_authorized": False,
        }
    for name in CATEGORIES:
        entry = categories.get(name)
        if not isinstance(entry, dict):
            pending.append(name + ":CATEGORY_ENTRY_MISSING")
            category_status[name] = "PENDING"
            continue
        try:
            category_status[name] = _check_category(name, entry, pins, legacy_manifest, legacy, contract)
        except (Pending, legacy.Pending, OSError, ValueError, KeyError, TypeError, ImportError, zipfile.BadZipFile) as exc:
            category_status[name] = {"status": "PENDING", "reason": str(exc)}
            pending.append(name + ":" + str(exc))
    ready = len(pending) == 0 and all(v.get("status", "").startswith("SEMANTICS") for v in category_status.values())
    return {
        "schema": "current-native-admission-verification-result-v3",
        "status": "READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" if ready else "PENDING_EVIDENCE_OR_VALIDATION",
        "category_results": category_status,
        "pending_reasons": pending,
        "identity": actual,
        "contract_id": ALLOCATION_CONTRACT_ID,
        "requested_scope": list(REQUESTED_SCOPE),
        "global_proofs": global_proofs,
        "canonical_receipt_written": False,
        "campaign_admission": False,
        "lambda_invoked": False,
        "deployment_authorized": False,
        "physical_rss_hard_cap": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args(argv)
    try:
        rel = args.candidate
        if rel.is_absolute():
            rel = rel.resolve(strict=True).relative_to(ROOT)
        candidate_path = _safe_path(str(rel))
        doc = _read_json(candidate_path)
        result = validate(doc)
        candidate_sha, candidate_bytes = _hash_file(candidate_path)
        validator_path = _safe_path(str(Path(__file__).resolve().relative_to(ROOT)))
        validator_sha, validator_bytes = _hash_file(validator_path)
        result["candidate_ref"] = {"path":str(rel),"bytes":candidate_bytes,"sha256":candidate_sha}
        result["validator_ref"] = {"path":str(validator_path.relative_to(ROOT)),
                                   "bytes":validator_bytes,"sha256":validator_sha}
    except (Pending, OSError, ValueError, KeyError, TypeError) as exc:
        result = {
            "schema": "current-native-admission-verification-result-v3",
            "status": "PENDING_EVIDENCE_OR_VALIDATION",
            "category_results": {},
            "pending_reasons": [str(exc)],
            "canonical_receipt_written": False,
            "campaign_admission": False,
            "lambda_invoked": False,
            "deployment_authorized": False,
        }
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["status"] == "READY_FOR_INDEPENDENT_REVIEW_NOT_ADMISSION" else 2


if __name__ == "__main__":
    raise SystemExit(main())
