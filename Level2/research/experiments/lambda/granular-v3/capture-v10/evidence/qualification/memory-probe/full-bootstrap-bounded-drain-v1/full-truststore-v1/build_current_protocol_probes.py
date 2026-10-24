#!/usr/bin/env python3
"""Build current-freeze x86 protocol probes after the canonical build gate.

This creates binary identity evidence only. It does not execute probes, start a
VM, or qualify runtime behavior. Output is immutable and the command refuses to
reuse an existing output directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[5]
EXPECTED_BUILD_SHA256 = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
sys.path.insert(0, str(ROOT / "python"))
OUTPUT_RELATIVE = Path(
    "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/"
    "full-truststore-v1/protocol-build-output-current"
)
PROBES = (
    ("remote-trace-probe", "remote_trace_probe"),
    ("remote-query-probe", "remote_query_probe"),
    ("runtime-response-probe", "runtime_response_probe"),
)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_sha(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def executable_identity(root: Path, path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"EXPECTED_REGULAR_BINARY:{path}")
    with path.open("rb") as stream:
        header = stream.read(64)
    if (len(header) < 64 or header[:4] != b"\x7fELF" or header[4] != 2
            or header[5] != 1 or int.from_bytes(header[18:20], "little") != 62):
        raise RuntimeError(f"NOT_LITTLE_ENDIAN_X86_64_ELF:{path}")
    return {
        "path": str(path.relative_to(root)),
        "bytes": path.stat().st_size,
        "sha256": sha(path),
        "elf_class": "ELF64",
        "endianness": "little",
        "architecture": "x86_64",
    }


def worker_source_closure(root: Path) -> list[dict]:
    from archive import source_paths
    from campaign import requires_worker_rebuild
    rows = []
    for path in sorted(source_paths(root), key=lambda item: str(item.relative_to(root))):
        if requires_worker_rebuild(root, path):
            rows.append({
                "path": str(path.relative_to(root)),
                "bytes": path.stat().st_size,
                "sha256": sha(path),
            })
    return rows


def verify_current_build(root: Path, expected_manifest_sha: str) -> tuple[Path, Path, dict, dict]:
    from campaign import gate_is_current, require_gate
    from archive import verify_sources
    from actions import digest

    freeze_path = root / "evidence/source/freeze.json"
    manifest_path = root / "evidence/build/manifest.json"
    toolchain_path = root / "config/build-toolchain.json"
    if not all(path.is_file() and not path.is_symlink()
               for path in (freeze_path, manifest_path, toolchain_path)):
        raise RuntimeError("CURRENT_FREEZE_BUILD_MANIFEST_OR_TOOLCHAIN_MISSING")
    if (not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha)
            or expected_manifest_sha != EXPECTED_BUILD_SHA256):
        raise ValueError("EXPECTED_BUILD_MANIFEST_SHA256_INVALID")
    if not gate_is_current(root, "build"):
        raise RuntimeError("CURRENT_BUILD_GATE_REQUIRED")
    gate = require_gate(root, "build")
    gate_receipt_path = root / gate["receipt_path"]
    gate_receipt = json.loads(gate_receipt_path.read_text())
    manifest_sha = digest(manifest_path)
    if manifest_sha != expected_manifest_sha:
        raise RuntimeError("EXPECTED_CURRENT_BUILD_MANIFEST_SHA256_MISMATCH")
    if not any(item.get("path") == str(manifest_path.relative_to(root))
               and item.get("sha256") == manifest_sha
               for item in gate_receipt.get("outputs", [])):
        raise RuntimeError("BUILD_GATE_DOES_NOT_BIND_EXPECTED_MANIFEST")
    freeze_sha = verify_sources(root)
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("architecture") != "x86_64":
        raise RuntimeError("CURRENT_CANONICAL_BUILD_NOT_X86_64")
    if manifest.get("source_freeze_sha256") != freeze_sha:
        raise RuntimeError("CURRENT_BUILD_FREEZE_MISMATCH")
    return freeze_path, toolchain_path, manifest, {
        "build_gate_receipt_path": str(gate_receipt_path.relative_to(root)),
        "build_gate_receipt_sha256": digest(gate_receipt_path),
        "build_manifest_path": str(manifest_path.relative_to(root)),
        "build_manifest_sha256": manifest_sha,
        "source_freeze_sha256": freeze_sha,
    }


def perform_build(root: Path, expected_manifest_sha: str, action_dir: Path) -> dict:
    from actions import digest
    from archive import verify_sources
    from campaign import (BOOTSTRAP_BUILD_PROFILE, gate_is_current,
                          require_gate)

    freeze_path, toolchain_path, manifest, build_binding = verify_current_build(
        root, expected_manifest_sha
    )
    manifest_path = root / build_binding["build_manifest_path"]
    toolchain_sha_before = digest(toolchain_path)
    closure_before = worker_source_closure(root)
    closure_sha_before = canonical_sha(closure_before)
    toolchain = json.loads(toolchain_path.read_text())
    if toolchain.get("target") != "x86_64-unknown-linux-gnu":
        raise RuntimeError("PINNED_TOOLCHAIN_TARGET_MISMATCH")
    manifest_toolchain = manifest.get("build_toolchain", {})
    if (manifest_toolchain.get("target") != toolchain.get("target")
            or manifest_toolchain.get("cargo_lambda_version") != toolchain.get("cargo_lambda_version")
            or manifest_toolchain.get("zig_version") != toolchain.get("zig_version")):
        raise RuntimeError("CANONICAL_BUILD_TOOLCHAIN_MISMATCH")

    pinned_tools = {}
    for key in ("cargo_lambda_executable", "zig_executable"):
        spec = toolchain["tools"][key]
        canonical_spec = manifest_toolchain.get("tools", {}).get(key, {})
        if any(canonical_spec.get(field) != spec.get(field)
               for field in ("path", "bytes", "sha256")):
            raise RuntimeError(f"CANONICAL_BUILD_PINNED_TOOL_MISMATCH:{key}")
        path = root / spec["path"]
        if (path.is_symlink() or not path.is_file()
                or path.stat().st_size != spec["bytes"]
                or digest(path) != spec["sha256"]):
            raise RuntimeError(f"PINNED_BUILD_TOOL_IDENTITY_MISMATCH:{key}")
        pinned_tools[key] = {
            "path": spec["path"], "bytes": spec["bytes"], "sha256": spec["sha256"]
        }

    env = os.environ.copy()
    removed_environment = sorted(
        key for key in env
        if key.startswith("CARGO_PROFILE_")
        or key in {"RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS"}
        or (key.startswith("CARGO_TARGET_") and key.endswith("_RUSTFLAGS"))
    )
    for key in removed_environment:
        env.pop(key, None)
    cargo_lambda = root / toolchain["tools"]["cargo_lambda_executable"]["path"]
    zig = root / toolchain["tools"]["zig_executable"]["path"]
    env["PATH"] = os.pathsep.join((str(cargo_lambda.parent), str(zig.parent), env.get("PATH", "")))

    cargo_version = subprocess.check_output(["cargo", "--version"], cwd=root, env=env, text=True).strip()
    rustc_version = subprocess.check_output(["rustc", "--version"], cwd=root, env=env, text=True).strip()
    if cargo_version != toolchain.get("cargo_version") or rustc_version != toolchain.get("rustc_version"):
        raise RuntimeError("PINNED_CARGO_OR_RUSTC_VERSION_MISMATCH")

    output = root / OUTPUT_RELATIVE
    if not output.resolve().is_relative_to(root):
        raise RuntimeError("PROBE_OUTPUT_PATH_ESCAPES_ROOT")
    parent = output.parent
    while parent != root:
        if parent.is_symlink():
            raise RuntimeError("PROBE_OUTPUT_PATH_HAS_SYMLINK_ANCESTOR")
        parent = parent.parent
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"OUTPUT_ALREADY_EXISTS_PRESERVE_HISTORY:{output}")
    output.mkdir(parents=True)
    command_records = []
    for bin_name, output_name in PROBES:
        lambda_dir = output / bin_name
        command = [
            "cargo", "lambda", "build", "--release", "--locked", "--offline",
            "--x86-64", "--features", "lambda", "--bin", bin_name,
            "--lambda-dir", str(lambda_dir), "--output-format", "binary", "-j", "4",
        ]
        log_path = output / f"{bin_name}.build.log"
        with log_path.open("xb") as log:
            result = subprocess.run(command, cwd=root, env=env, stdout=log,
                                    stderr=subprocess.STDOUT, check=False)
        command_records.append({
            "argv": command,
            "exit_code": result.returncode,
            "log_path": str(log_path.relative_to(root)),
            "log_sha256": sha(log_path),
        })
        if result.returncode:
            raise subprocess.CalledProcessError(result.returncode, command)

    binaries = {
        output_name: executable_identity(root, output / bin_name / bin_name / "bootstrap")
        for bin_name, output_name in PROBES
    }
    freeze_sha_after = verify_sources(root)
    closure_after = worker_source_closure(root)
    closure_sha_after = canonical_sha(closure_after)
    if freeze_sha_after != build_binding["source_freeze_sha256"]:
        raise RuntimeError("SOURCE_FREEZE_CHANGED_DURING_PROBE_BUILDS")
    if closure_sha_after != closure_sha_before or closure_after != closure_before:
        raise RuntimeError("RUST_WORKER_SOURCE_CLOSURE_CHANGED_DURING_PROBE_BUILDS")
    if digest(manifest_path) != build_binding["build_manifest_sha256"]:
        raise RuntimeError("CANONICAL_BUILD_MANIFEST_CHANGED_DURING_PROBE_BUILDS")
    if digest(toolchain_path) != toolchain_sha_before:
        raise RuntimeError("PINNED_TOOLCHAIN_MANIFEST_CHANGED_DURING_PROBE_BUILDS")
    if not gate_is_current(root, "build"):
        raise RuntimeError("CURRENT_BUILD_GATE_CHANGED_DURING_PROBE_BUILDS")
    require_gate(root, "build")

    receipt_path = output / "protocol-current-binary-identity.json"
    receipt = {
        "schema_version": 1,
        "status": "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED",
        "scope": "X86_64_PROTOCOL_PROBE_BINARY_IDENTITY_ONLY",
        "source_freeze_sha256": build_binding["source_freeze_sha256"],
        "source_freeze_before_sha256": build_binding["source_freeze_sha256"],
        "source_freeze_after_sha256": freeze_sha_after,
        "worker_build_source_closure_sha256_before": closure_sha_before,
        "worker_build_source_closure_sha256_after": closure_sha_after,
        "worker_build_source_closure_before": closure_before,
        "worker_build_source_closure_after": closure_after,
        "build_binding": build_binding,
        "canonical_build_profile": BOOTSTRAP_BUILD_PROFILE,
        "probe_profile": {
            "profile": "release",
            "target": toolchain["target"],
            "features": ["lambda"],
            "locked": True,
            "offline": True,
            "jobs": 4,
            "profile_note": "Cargo release profile from the current canonical build; no probe-specific override",
        },
        "canonical_build_manifest_sha256": expected_manifest_sha,
        "pinned_toolchain_manifest_path": str(toolchain_path.relative_to(root)),
        "pinned_toolchain_manifest_sha256": toolchain_sha_before,
        "pinned_tools": pinned_tools,
        "cargo_version": cargo_version,
        "rustc_version": rustc_version,
        "removed_ambient_profile_override_names": removed_environment,
        "probe_build_commands": command_records,
        "probe_binaries": binaries,
        "execution_and_runtime_status": "NOT_RUN",
        "next_required_evidence": [
            "functional and fault fixtures bound to these exact probe binaries",
            "simultaneous worker/helper pressure and native RLIMIT_AS evidence",
            "full-bootstrap host fixture bound to the current worker and layer packages",
        ],
    }
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    artifact_paths = [receipt_path]
    for bin_name, output_name in PROBES:
        artifact_paths.extend((
            output / f"{bin_name}.build.log",
            output / bin_name / bin_name / "bootstrap",
        ))
    return {
        "status": receipt["status"],
        "source_freeze_sha256": build_binding["source_freeze_sha256"],
        "canonical_build_manifest_sha256": expected_manifest_sha,
        "probe_binaries": binaries,
        "artifact_paths": artifact_paths,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-build-manifest-sha256", default=EXPECTED_BUILD_SHA256)
    args = parser.parse_args()
    root = ROOT.resolve(strict=True)
    freeze = root / "evidence/source/freeze.json"
    manifest = root / "evidence/build/manifest.json"
    toolchain = root / "config/build-toolchain.json"
    gate = root / "evidence/gates/build.json"
    gate_record = json.loads(gate.read_text()) if gate.is_file() else {}
    gate_receipt = root / gate_record["receipt_path"] if gate_record.get("receipt_path") else None
    inputs = [Path(__file__).resolve(), freeze, manifest, toolchain]
    if gate.is_file():
        inputs.append(gate)
    if gate_receipt is not None:
        inputs.append(gate_receipt)
    from actions import run_action
    receipt = run_action(
        root,
        "build-current-x86-protocol-probes",
        [sys.executable, str(Path(__file__).resolve()),
         "--expected-build-manifest-sha256", args.expected_build_manifest_sha256],
        lambda action_dir: perform_build(root, args.expected_build_manifest_sha256, action_dir),
        inputs=inputs,
        why="Build the current frozen x86 protocol probe binaries after the canonical build gate; record identities only, without runtime execution.",
    )
    print(json.dumps({
        "action_id": receipt["action_id"],
        "status": receipt["status"],
        "receipt_path": str(root / "evidence/actions" / receipt["action_id"] / "terminal.json"),
        "probe_identity_path": str(root / OUTPUT_RELATIVE / "protocol-current-binary-identity.json"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
