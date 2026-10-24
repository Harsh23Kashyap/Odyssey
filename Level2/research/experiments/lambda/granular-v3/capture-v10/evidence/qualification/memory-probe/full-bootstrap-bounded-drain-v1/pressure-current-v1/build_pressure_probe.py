#!/usr/bin/env python3
"""Build a supplemental x86 pressure probe against the current frozen source.

This is a build-only action. It does not run the probe, Docker, or a VM and
does not establish qualification. The receipt is intentionally compatible with
the current-pressure candidate preparer's source-snapshot checks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
EXPECTED_FREEZE_SHA = "a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1"
EXPECTED_BUILD_SHA = "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da"
DEFAULT_OUTPUT = HERE / "build-output-001"
sys.path.insert(0, str(ROOT / "python"))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_sha(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def snapshot_inputs() -> list[dict[str, object]]:
    inputs = [
        HERE / "build_pressure_probe.py",
        HERE / "probe" / "Cargo.toml",
        HERE / "probe" / "Cargo.lock",
        HERE / "probe" / "src" / "main.rs",
        ROOT / "src" / "worker_chunk_ipc.rs",
        ROOT / "src" / "bin" / "worker_remote_trace.rs",
    ]
    for crate in ("granular-trace", "telemetry-fixed-heap", "telemetry-shared-ring"):
        crate_root = ROOT / "crates" / crate
        inputs.extend(crate_root.glob("Cargo.toml"))
        inputs.extend((crate_root / "src").rglob("*.rs"))
    rows = []
    for path in sorted(set(inputs), key=lambda p: p.relative_to(ROOT).as_posix()):
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"PRESSURE_INPUT_NOT_REGULAR:{path}")
        rows.append({"path": path.relative_to(ROOT).as_posix(), "bytes": path.stat().st_size, "sha256": sha(path)})
    if len(rows) != 18:
        raise RuntimeError(f"PRESSURE_SOURCE_CLOSURE_COUNT_EXPECTED_18_GOT_{len(rows)}")
    return rows


def verify_build_binding(expected_manifest_sha: str) -> tuple[dict, dict, dict, Path, Path]:
    from actions import digest
    from archive import verify_sources
    from campaign import gate_is_current, require_gate

    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    toolchain_path = ROOT / "config/build-toolchain.json"
    if not re.fullmatch(r"[0-9a-f]{64}", expected_manifest_sha):
        raise ValueError("EXPECTED_BUILD_MANIFEST_SHA256_INVALID")
    if not all(p.is_file() and not p.is_symlink() for p in (freeze_path, manifest_path, toolchain_path)):
        raise RuntimeError("CURRENT_FREEZE_BUILD_MANIFEST_OR_TOOLCHAIN_MISSING")
    if not gate_is_current(ROOT, "build"):
        raise RuntimeError("CURRENT_BUILD_GATE_REQUIRED")
    gate = require_gate(ROOT, "build")
    gate_path = ROOT / gate["receipt_path"]
    gate_receipt = json.loads(gate_path.read_text())
    manifest_sha = digest(manifest_path)
    if manifest_sha != expected_manifest_sha or manifest_sha != EXPECTED_BUILD_SHA:
        raise RuntimeError("EXPECTED_CURRENT_BUILD_MANIFEST_SHA256_MISMATCH")
    if not any(row.get("path") == "evidence/build/manifest.json" and row.get("sha256") == manifest_sha
               for row in gate_receipt.get("outputs", [])):
        raise RuntimeError("BUILD_GATE_DOES_NOT_BIND_EXPECTED_MANIFEST")
    freeze_sha = verify_sources(ROOT)
    manifest = json.loads(manifest_path.read_text())
    toolchain = json.loads(toolchain_path.read_text())
    if freeze_sha != EXPECTED_FREEZE_SHA or manifest.get("source_freeze_sha256") != freeze_sha:
        raise RuntimeError("CURRENT_BUILD_FREEZE_MISMATCH")
    if manifest.get("architecture") != "x86_64" or manifest.get("schema_version") != 5:
        raise RuntimeError("CURRENT_CANONICAL_BUILD_PROFILE_MISMATCH")
    if toolchain.get("target") != "x86_64-unknown-linux-gnu":
        raise RuntimeError("PINNED_TOOLCHAIN_TARGET_MISMATCH")
    manifest_toolchain = manifest.get("build_toolchain", {})
    pinned = {}
    for key in ("cargo_lambda_executable", "zig_executable"):
        spec = toolchain.get("tools", {}).get(key, {})
        canonical = manifest_toolchain.get("tools", {}).get(key, {})
        if any(canonical.get(k) != spec.get(k) for k in ("path", "bytes", "sha256")):
            raise RuntimeError(f"CANONICAL_PINNED_TOOL_MISMATCH:{key}")
        path = ROOT / spec.get("path", "")
        if path.is_symlink() or not path.is_file() or path.stat().st_size != spec.get("bytes") or digest(path) != spec.get("sha256"):
            raise RuntimeError(f"PINNED_TOOL_IDENTITY_MISMATCH:{key}")
        pinned[key] = {"path": spec["path"], "bytes": spec["bytes"], "sha256": spec["sha256"]}
    if (manifest_toolchain.get("target") != toolchain.get("target")
            or manifest_toolchain.get("cargo_lambda_version") != toolchain.get("cargo_lambda_version")
            or manifest_toolchain.get("zig_version") != toolchain.get("zig_version")):
        raise RuntimeError("CANONICAL_TOOLCHAIN_VERSION_MISMATCH")
    binding = {
        "source_freeze_sha256": freeze_sha,
        "build_manifest_path": "evidence/build/manifest.json",
        "build_manifest_sha256": manifest_sha,
        "build_gate_receipt_path": gate_path.relative_to(ROOT).as_posix(),
        "build_gate_receipt_sha256": digest(gate_path),
        "toolchain_manifest_path": "config/build-toolchain.json",
        "toolchain_manifest_sha256": digest(toolchain_path),
    }
    return manifest, toolchain, {"pinned_tools": pinned, "binding": binding}, freeze_path, toolchain_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-build-manifest-sha256", default=EXPECTED_BUILD_SHA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output == ROOT:
        raise RuntimeError("PRESSURE_OUTPUT_MUST_BE_INSIDE_REPOSITORY")
    cursor = output.parent
    while cursor != ROOT:
        if cursor.is_symlink():
            raise RuntimeError("PRESSURE_OUTPUT_HAS_SYMLINK_ANCESTOR")
        cursor = cursor.parent
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"OUTPUT_ALREADY_EXISTS_PRESERVE_EVIDENCE:{output}")

    from actions import digest
    from archive import verify_sources
    from campaign import gate_is_current, require_gate
    manifest, toolchain, identity, freeze_path, toolchain_path = verify_build_binding(
        args.expected_build_manifest_sha256
    )
    before_freeze = verify_sources(ROOT)
    before = snapshot_inputs()
    cargo_config = ROOT / ".cargo/config.toml"
    if cargo_config.is_symlink() or not cargo_config.is_file():
        raise RuntimeError("ROOT_CARGO_SOURCE_CONFIGURATION_MISSING")
    cargo_config_sha_before = sha(cargo_config)
    freeze_obj = json.loads(freeze_path.read_text())
    freeze_rows = {row.get("path"): row for row in freeze_obj.get("artifacts", []) if isinstance(row, dict)}
    for row in before:
        rel = row["path"]
        if rel.startswith(("src/", "crates/")):
            frozen = freeze_rows.get(rel)
            if not frozen or frozen.get("bytes") != row["bytes"] or frozen.get("sha256") != row["sha256"]:
                raise RuntimeError(f"PRESSURE_PRODUCTION_INPUT_NOT_FREEZE_BOUND:{rel}")

    toolchain_sha = digest(toolchain_path)
    tool_specs = toolchain["tools"]
    cargo_lambda = ROOT / tool_specs["cargo_lambda_executable"]["path"]
    zig = ROOT / tool_specs["zig_executable"]["path"]
    env = os.environ.copy()
    removed_env = sorted(k for k in env if k.startswith("CARGO_PROFILE_")
                         or k in {"RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS"}
                         or (k.startswith("CARGO_TARGET_") and k.endswith("_RUSTFLAGS")))
    for key in removed_env:
        env.pop(key, None)
    env["PATH"] = os.pathsep.join((str(cargo_lambda.parent), str(zig.parent), env.get("PATH", "")))
    cargo_version = subprocess.check_output(["cargo", "--version"], cwd=ROOT, env=env, text=True).strip()
    rustc_version = subprocess.check_output(["rustc", "--version"], cwd=ROOT, env=env, text=True).strip()
    zig_version = subprocess.check_output([str(zig), "version"], cwd=ROOT, env=env, text=True).strip()
    if (cargo_version != toolchain.get("cargo_version") or rustc_version != toolchain.get("rustc_version")
            or zig_version != toolchain.get("zig_version")):
        raise RuntimeError("PINNED_CARGO_RUSTC_OR_ZIG_VERSION_MISMATCH")

    output.mkdir(parents=True)
    before_path = output / "source-hashes-before.json"
    before_path.write_text(json.dumps(before, indent=2, sort_keys=True) + "\n")
    lambda_dir = output / "lambda"
    command = [str(cargo_lambda), "lambda", "build", "--release", "--locked", "--offline",
               "--manifest-path", str(HERE / "probe" / "Cargo.toml"),
               "--bin", "supplemental-telemetry-pressure-probe", "--x86-64",
               "--output-format", "Binary", "--lambda-dir", str(lambda_dir), "--compiler", "zig"]
    (output / "build-command.json").write_text(json.dumps({"argv": command, "cwd": str(ROOT)}, indent=2) + "\n")
    with (output / "build.log").open("xb") as log:
        result = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, check=False)
    after = snapshot_inputs()
    (output / "source-hashes-after.json").write_text(json.dumps(after, indent=2, sort_keys=True) + "\n")
    same = before == after
    if not same:
        raise RuntimeError("PRESSURE_SOURCE_INPUTS_CHANGED_DURING_BUILD")
    if result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, command)
    if (verify_sources(ROOT) != before_freeze or not gate_is_current(ROOT, "build")
            or sha(cargo_config) != cargo_config_sha_before):
        raise RuntimeError("CURRENT_BUILD_OR_FREEZE_CHANGED_DURING_PRESSURE_BUILD")
    require_gate(ROOT, "build")
    if digest(toolchain_path) != toolchain_sha or digest(ROOT / "evidence/build/manifest.json") != args.expected_build_manifest_sha256:
        raise RuntimeError("BUILD_OR_TOOLCHAIN_IDENTITY_CHANGED_DURING_PRESSURE_BUILD")

    binary = lambda_dir / "supplemental-telemetry-pressure-probe" / "bootstrap"
    if binary.is_symlink() or not binary.is_file():
        raise RuntimeError("PRESSURE_PROBE_OUTPUT_MISSING_OR_NOT_REGULAR")
    with binary.open("rb") as stream:
        header = stream.read(64)
    if len(header) < 64 or header[:4] != b"\x7fELF" or header[4] != 2 or header[5] != 1 or int.from_bytes(header[18:20], "little") != 62:
        raise RuntimeError("PRESSURE_PROBE_NOT_X86_64_ELF")
    rows = after
    snapshot_root = output / "source-snapshot"
    snapshot_root.mkdir()
    for row in rows:
        source = ROOT / row["path"]
        target = snapshot_root / row["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if target.stat().st_size != row["bytes"] or sha(target) != row["sha256"]:
            raise RuntimeError(f"PRESSURE_SNAPSHOT_HASH_MISMATCH:{row['path']}")
    (snapshot_root / "snapshot-manifest.json").write_text(json.dumps({
        "schema_version": 1, "source_count": len(rows), "matched_build_before_after": True,
        "files": rows,
    }, indent=2, sort_keys=True) + "\n")
    probe_source = snapshot_root / (HERE / "probe" / "src" / "main.rs").relative_to(ROOT)
    probe_project = probe_source.parent.parent
    binary_row = {"path": binary.relative_to(output).as_posix(), "size_bytes": binary.stat().st_size, "sha256": sha(binary)}
    receipt = {
        "schema_version": 1,
        "status": "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED",
        "phase": "supplemental_x86_crossbuild",
        "exit_code": result.returncode,
        "source_freeze_sha256": before_freeze,
        "canonical_build_manifest": {"path": "evidence/build/manifest.json", "sha256": args.expected_build_manifest_sha256},
        "build_binding": identity["binding"],
        "toolchain_manifest": {"path": "config/build-toolchain.json", "sha256": toolchain_sha},
        "cargo_source_config": {"path": ".cargo/config.toml", "sha256": cargo_config_sha_before},
        "pinned_tools": identity["pinned_tools"],
        "cargo_version": cargo_version,
        "rustc_version": rustc_version,
        "zig_version": zig_version,
        "removed_ambient_profile_override_names": removed_env,
        "argv": command,
        "cwd": str(ROOT),
        "source_inputs_unchanged": same,
        "source_file_count": len(rows),
        "source_hashes_before_sha256": sha(before_path),
        "source_hashes_after_sha256": sha(output / "source-hashes-after.json"),
        "source_closure_sha256": canonical_sha(rows),
        "probe_source_path": str(probe_source),
        "probe_manifest_path": str(probe_project / "Cargo.toml"),
        "probe_lock_path": str(probe_project / "Cargo.lock"),
        "source_snapshot_manifest_sha256": sha(snapshot_root / "snapshot-manifest.json"),
        "binary_outputs": [binary_row],
        "interpretation": "supplemental current-source pressure-probe build only; not production binary, no VM/container execution, no runtime qualification",
    }
    with (output / "build-receipt.json").open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
