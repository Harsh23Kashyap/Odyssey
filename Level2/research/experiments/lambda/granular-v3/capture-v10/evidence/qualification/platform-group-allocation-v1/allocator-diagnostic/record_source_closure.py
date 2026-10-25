#!/usr/bin/env python3
"""Write an immutable source closure receipt for this unbuilt diagnostic prototype."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUTPUT = HERE / "source-closure-v4.json"
EXPECTED_FREEZE = "8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3"
EXPECTED_MANIFEST = "058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976"
EXPECTED_LAUNCHER = "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"

PATHS = (
    "Cargo.toml",
    "Cargo.lock",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.lock.offline-v1",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.lock.root-seed-v2",
    "src/bin/telemetry_extension.rs",
    "src/bin/telemetry_extension_allocator.rs",
    "src/bin/telemetry_process_limit.rs",
    "src/bin/telemetry_extension_main.rs",
    "src/bin/telemetry_limit_launcher.c",
    "evidence/source/freeze.json",
    "evidence/build/manifest.json",
    "evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-limit-launcher",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/source-closure.json",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/source-closure-v2.json",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.toml",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.lock",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/src/main.rs",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/README.md",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/record_source_closure.py",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/seed_root_lock.py",
    "evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/source-closure-v3.json",
    "tools/cargo-lambda-v1.9.2/cargo-lambda",
    "tools/zig/0.14.1/ziglang/zig",
)


def main() -> None:
    if OUTPUT.exists() or OUTPUT.is_symlink():
        raise SystemExit("SOURCE_CLOSURE_ALREADY_EXISTS")
    freeze = ROOT / "evidence/source/freeze.json"
    manifest = ROOT / "evidence/build/manifest.json"
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    if sha(freeze) != EXPECTED_FREEZE or sha(manifest) != EXPECTED_MANIFEST:
        raise SystemExit("ROOT_FROZEN_BUILD_IDENTITY_CHANGED")
    manifest_value = json.loads(manifest.read_text())
    if manifest_value.get("launcher_sha256") != EXPECTED_LAUNCHER or manifest_value.get("launcher_rlimit_as_bytes") != 40 * 1024 * 1024:
        raise SystemExit("UNCHANGED_LAUNCHER_PIN_MISMATCH")
    items = []
    for relative in PATHS:
        path = ROOT / relative
        if not path.is_file() or path.is_symlink():
            raise SystemExit("SOURCE_CLOSURE_INPUT_MISSING_OR_SYMLINK:" + relative)
        items.append({"path": relative, "bytes": path.stat().st_size, "sha256": sha(path)})
    receipt = {
        "schema_version": 1,
        "status": "UNBUILT_LOCAL_ALLOCATOR_DIAGNOSTIC_SOURCE_CLOSURE",
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_MANIFEST,
        "launcher_sha256": EXPECTED_LAUNCHER,
        "launcher_rlimit_as_bytes": 40 * 1024 * 1024,
        "build_performed": False,
        "runtime_execution_performed": False,
        "cloud_invocation_performed": False,
        "limit_changes": False,
        "items": items,
    }
    data = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    with OUTPUT.open("xb") as stream:
        stream.write(data)
        stream.flush()
        import os
        os.fsync(stream.fileno())
    print(json.dumps({"status": receipt["status"], "path": str(OUTPUT.relative_to(ROOT)),
                      "sha256": hashlib.sha256(data).hexdigest(), "items": len(items)}, sort_keys=True))


if __name__ == "__main__":
    main()
