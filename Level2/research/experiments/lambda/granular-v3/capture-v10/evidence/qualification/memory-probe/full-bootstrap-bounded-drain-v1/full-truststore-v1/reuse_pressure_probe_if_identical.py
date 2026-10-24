#!/usr/bin/env python3
"""Rebind an old pressure probe only when its complete production input closure is byte-identical.

This evidence-only preparation emits a current-build-bound reuse receipt without running Cargo.
Any mismatch fails and requires build_pressure_probe.py for a fresh probe build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

ROOT = Path(__file__).resolve().parents[5]
EXPECTED_FREEZE = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
EXPECTED_BUILD = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
sys.path.insert(0, str(ROOT / "python"))


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f"expected bounded regular JSON: {path}")
    raw = path.read_bytes()
    value = json.loads(raw)
    if not isinstance(value, (dict, list)):
        raise ValueError(f"unexpected JSON root: {path}")
    return value, raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-build-dir", type=Path, required=True)
    parser.add_argument("--expected-build-manifest-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if (re.fullmatch(r"[0-9a-f]{64}", args.expected_build_manifest_sha256) is None
            or args.expected_build_manifest_sha256 != EXPECTED_BUILD):
        parser.error("expected build-manifest SHA-256 is required")
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(f"preserve prior probe evidence: {args.output}")

    from actions import digest
    from archive import verify_sources
    from campaign import gate_is_current, require_gate
    from build_pressure_probe import snapshot_inputs

    freeze_path = ROOT / "evidence/source/freeze.json"
    build_path = ROOT / "evidence/build/manifest.json"
    toolchain_path = ROOT / "config/build-toolchain.json"
    if digest(freeze_path) != EXPECTED_FREEZE:
        raise ValueError("current source freeze differs from pinned full-truststore freeze")
    if (not gate_is_current(ROOT, "build") or digest(build_path) != args.expected_build_manifest_sha256
            or verify_sources(ROOT) != EXPECTED_FREEZE):
        raise ValueError("successful current-source build gate and exact manifest are required")
    gate = require_gate(ROOT, "build")
    gate_receipt_path = ROOT / gate["receipt_path"]
    gate_receipt, _ = read_json(gate_receipt_path)
    if (gate_receipt.get("status") != "SUCCEEDED" or gate_receipt.get("exit_code") != 0
            or not any(row.get("path") == "evidence/build/manifest.json"
                       and row.get("sha256") == args.expected_build_manifest_sha256
                       for row in gate_receipt.get("outputs", []) if isinstance(row, dict))):
        raise ValueError("current build-gate receipt does not bind the selected manifest")
    freeze, _ = read_json(freeze_path)
    build, build_raw = read_json(build_path)
    toolchain, _ = read_json(toolchain_path)
    if (build.get("schema_version") != 5 or build.get("source_freeze_sha256") != EXPECTED_FREEZE
            or build.get("architecture") != "x86_64"):
        raise ValueError("current build manifest does not identify the pinned x86 freeze")

    old_dir = args.old_build_dir.resolve(strict=True)
    old_receipt, old_receipt_raw = read_json(old_dir / "build-receipt.json")
    before, _ = read_json(old_dir / "source-hashes-before.json")
    after, _ = read_json(old_dir / "source-hashes-after.json")
    old_snapshot_manifest, _ = read_json(old_dir / "source-snapshot/snapshot-manifest.json")
    if (old_receipt.get("exit_code") != 0 or old_receipt.get("phase") != "supplemental_x86_crossbuild"
            or before != after or old_snapshot_manifest.get("files") != before
            or old_snapshot_manifest.get("source_count") != 18
            or old_snapshot_manifest.get("matched_build_before_after") is not True):
        raise ValueError("old pressure build is incomplete or its source snapshot is unstable")

    current_rows = snapshot_inputs()
    if len(current_rows) != 18:
        raise ValueError(f"current probe input closure expected 18 rows, found {len(current_rows)}")
    freeze_rows = {row.get("path"): row for row in freeze.get("artifacts", []) if isinstance(row, dict)}
    current_by_path = {row["path"]: row for row in current_rows}
    old_by_path = {row["path"]: row for row in before}
    production_paths = [path for path in current_by_path if path.startswith(("src/", "crates/"))]
    if len(production_paths) != 14:
        raise ValueError(f"current production pressure input count expected 14, found {len(production_paths)}")
    mismatches = []
    for path in production_paths:
        current = current_by_path[path]
        old = old_by_path.get(path)
        frozen = freeze_rows.get(path)
        snap_path = old_dir / "source-snapshot" / path
        if (old != current or frozen is None
                or frozen.get("bytes") != current.get("bytes")
                or frozen.get("sha256") != current.get("sha256")
                or not snap_path.is_file() or snap_path.is_symlink()
                or snap_path.stat().st_size != current["bytes"] or sha(snap_path) != current["sha256"]):
            mismatches.append(path)
    # The 3 Cargo probe project inputs determine the executable; their bytes must also match.
    project_paths = [path for path in current_by_path
                     if path.endswith("/probe/Cargo.toml") or path.endswith("/probe/Cargo.lock")
                     or path.endswith("/probe/src/main.rs")]
    if len(project_paths) != 3:
        raise ValueError("current pressure probe Cargo source closure is incomplete")
    for path in project_paths:
        old_path = next((p for p in old_by_path if p.endswith(path.split("/pressure-current-v1/")[-1])), None)
        # Old build snapshot paths live in pressure-current-v1; compare by the stable tail.
        if old_path is None:
            old_path = next((p for p in old_by_path if p.endswith("/probe/" + path.rsplit("/probe/", 1)[1])), None)
        old_row = old_by_path.get(old_path) if old_path else None
        old_file = old_dir / "source-snapshot" / old_path if old_path else None
        current = current_by_path[path]
        if (old_row is None or old_row.get("bytes") != current["bytes"]
                or old_row.get("sha256") != current["sha256"] or old_file is None
                or not old_file.is_file() or old_file.is_symlink()
                or old_file.stat().st_size != current["bytes"] or sha(old_file) != current["sha256"]):
            mismatches.append(path)
    if mismatches:
        raise ValueError("REBUILD_REQUIRED_INPUT_BYTES_DIFFER:" + ",".join(sorted(set(mismatches))))

    current_toolchain_sha = digest(toolchain_path)
    current_cargo_config = ROOT / ".cargo/config.toml"
    current_cargo_config_sha = digest(current_cargo_config)
    if old_receipt.get("toolchain_manifest", {}).get("sha256") != current_toolchain_sha:
        raise ValueError("REBUILD_REQUIRED_PINNED_TOOLCHAIN_MANIFEST_CHANGED")
    prior_config_sha = old_receipt.get("cargo_source_config", {}).get("sha256")
    prior_config_binding = {"method": "prior_build_receipt_field", "sha256": prior_config_sha}
    if prior_config_sha is None:
        # This older successful receipt predates an explicit Cargo-config field.
        # Recover the exact build-time config only from its hash-bound source freeze;
        # do not infer it from today's workspace file alone.
        prior_freeze_sha = old_receipt.get("source_freeze_sha256")
        if (not isinstance(prior_freeze_sha, str)
                or re.fullmatch(r"[0-9a-f]{64}", prior_freeze_sha) is None
                or old_receipt.get("build_binding", {}).get("source_freeze_sha256") != prior_freeze_sha):
            raise ValueError("REBUILD_REQUIRED_PRIOR_CARGO_CONFIG_PROVENANCE_MISSING")
        prior_freeze_path = ROOT / "evidence/source/history" / f"freeze.json.{prior_freeze_sha}.json"
        prior_freeze, prior_freeze_raw = read_json(prior_freeze_path)
        if hashlib.sha256(prior_freeze_raw).hexdigest() != prior_freeze_sha:
            raise ValueError("REBUILD_REQUIRED_PRIOR_FREEZE_HASH_MISMATCH")
        prior_config_row = next((row for row in prior_freeze.get("artifacts", [])
                                 if isinstance(row, dict) and row.get("path") == ".cargo/config.toml"), None)
        if not isinstance(prior_config_row, dict):
            raise ValueError("REBUILD_REQUIRED_PRIOR_CARGO_CONFIG_NOT_FREEZE_BOUND")
        prior_config_object = ROOT / prior_config_row.get("archived_path", "")
        if (prior_config_object.is_symlink() or not prior_config_object.is_file()
                or prior_config_object.stat().st_size != prior_config_row.get("bytes")
                or sha(prior_config_object) != prior_config_row.get("sha256")
                or prior_config_row.get("sha256") != current_cargo_config_sha
                or current_cargo_config.is_symlink() or not current_cargo_config.is_file()
                or current_cargo_config.stat().st_size != prior_config_row.get("bytes")
                or sha(current_cargo_config) != prior_config_row.get("sha256")):
            raise ValueError("REBUILD_REQUIRED_PRIOR_CARGO_CONFIG_DIFFERS_FROM_CURRENT")
        prior_config_sha = prior_config_row["sha256"]
        prior_config_binding = {
            "method": "hash_bound_prior_source_freeze", "source_freeze_path": str(prior_freeze_path.relative_to(ROOT)),
            "source_freeze_sha256": prior_freeze_sha, "archived_config_path": prior_config_row["archived_path"],
            "cargo_config_path": ".cargo/config.toml", "sha256": prior_config_sha,
        }
    if prior_config_sha != current_cargo_config_sha:
        raise ValueError("REBUILD_REQUIRED_PINNED_CARGO_SOURCE_CONFIG_CHANGED")
    for name, version_key in (("cargo_lambda_executable", "cargo_lambda_version"),
                              ("zig_executable", "zig_version")):
        expected = toolchain.get("tools", {}).get(name, {})
        prior = old_receipt.get("pinned_tools", {}).get(name, {})
        tool_path = ROOT / expected.get("path", "")
        if (any(prior.get(key) != expected.get(key) for key in ("path", "bytes", "sha256"))
                or tool_path.is_symlink() or not tool_path.is_file()
                or tool_path.stat().st_size != expected.get("bytes") or sha(tool_path) != expected.get("sha256")):
            raise ValueError(f"REBUILD_REQUIRED_PINNED_TOOL_CHANGED:{name}")
    for key in ("cargo_version", "rustc_version", "zig_version"):
        if old_receipt.get(key) != toolchain.get(key):
            raise ValueError(f"REBUILD_REQUIRED_TOOL_VERSION_CHANGED:{key}")

    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output == ROOT:
        raise ValueError("output must be a new location inside repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(mode=0o700)
    old_binary_row = old_receipt.get("binary_outputs", [{}])[0]
    old_binary = old_dir / old_binary_row.get("path", "")
    if (old_binary.is_symlink() or not old_binary.is_file()
            or old_binary.stat().st_size != old_binary_row.get("size_bytes")
            or sha(old_binary) != old_binary_row.get("sha256")):
        raise ValueError("old pressure probe binary does not match its successful build receipt")
    binary = output / "pressure-probe-x86_64"
    shutil.copyfile(old_binary, binary)
    binary.chmod(0o755)
    for row in current_rows:
        source = ROOT / row["path"]
        if source.is_symlink() or not source.is_file() or source.stat().st_size != row["bytes"] or sha(source) != row["sha256"]:
            raise ValueError(f"current probe source changed during reuse preparation: {row['path']}")
    (output / "source-hashes-before.json").write_text(json.dumps(current_rows, indent=2, sort_keys=True) + "\n")
    (output / "source-hashes-after.json").write_text(json.dumps(current_rows, indent=2, sort_keys=True) + "\n")
    snapshot_root = output / "source-snapshot"
    for row in current_rows:
        source = ROOT / row["path"]
        target = snapshot_root / row["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    (snapshot_root / "snapshot-manifest.json").write_text(json.dumps({
        "schema_version": 1, "source_count": len(current_rows),
        "matched_build_before_after": True, "files": current_rows,
    }, indent=2, sort_keys=True) + "\n")
    probe_src = next(ROOT / r["path"] for r in current_rows if r["path"].endswith("/probe/src/main.rs"))
    probe_project = probe_src.parent.parent
    (output / "build-command.json").write_text(json.dumps({
        "mode": "STRICT_IDENTICAL_INPUT_BINARY_REUSE_NO_CARGO_EXECUTED",
        "previous_build_receipt_sha256": hashlib.sha256(old_receipt_raw).hexdigest(),
        "previous_binary_sha256": old_binary_row["sha256"],
        "expected_current_build_manifest_sha256": args.expected_build_manifest_sha256,
        "current_source_freeze_sha256": EXPECTED_FREEZE,
        "production_source_inputs_verified": 14,
        "probe_project_inputs_verified": 3,
        "argv_of_original_build": old_receipt.get("argv"),
    }, indent=2, sort_keys=True) + "\n")
    from build_pressure_probe import canonical_sha
    binary_record = {"path": binary.relative_to(output).as_posix(), "size_bytes": binary.stat().st_size, "sha256": sha(binary)}
    receipt = {
        "schema_version": 1, "status": "REUSED_IDENTICAL_BINARY_NOT_RUN_NOT_RUNTIME_QUALIFIED",
        "phase": "supplemental_x86_crossbuild", "exit_code": 0,
        "reuse_method": "strict byte-identity of 14 production Rust inputs, 3 supplemental Cargo project inputs, pinned tools, versions, Cargo source config; no new compilation",
        "source_freeze_sha256": EXPECTED_FREEZE,
        "canonical_build_manifest": {"path": "evidence/build/manifest.json", "sha256": args.expected_build_manifest_sha256},
        "build_binding": {"source_freeze_sha256": EXPECTED_FREEZE,
                          "build_manifest_path": "evidence/build/manifest.json",
                          "build_manifest_sha256": args.expected_build_manifest_sha256,
                          "build_gate_receipt_path": gate["receipt_path"],
                          "build_gate_receipt_sha256": digest(gate_receipt_path)},
        "toolchain_manifest": {"path": "config/build-toolchain.json", "sha256": current_toolchain_sha},
        "cargo_source_config": {"path": ".cargo/config.toml", "sha256": current_cargo_config_sha,
                                "prior_build_binding": prior_config_binding},
        "pinned_tools": old_receipt["pinned_tools"],
        "cargo_version": old_receipt["cargo_version"], "rustc_version": old_receipt["rustc_version"],
        "zig_version": old_receipt["zig_version"],
        "source_inputs_unchanged": True, "source_file_count": len(current_rows),
        "source_closure_sha256": canonical_sha(current_rows),
        "source_hashes_before_sha256": sha(output / "source-hashes-before.json"),
        "source_hashes_after_sha256": sha(output / "source-hashes-after.json"),
        "probe_source_path": str(snapshot_root / probe_src.relative_to(ROOT)),
        "probe_source_sha256": sha(probe_src),
        "probe_manifest_path": str(snapshot_root / probe_project.relative_to(ROOT) / "Cargo.toml"),
        "probe_manifest_sha256": sha(probe_project / "Cargo.toml"),
        "probe_lock_path": str(snapshot_root / probe_project.relative_to(ROOT) / "Cargo.lock"),
        "probe_lock_sha256": sha(probe_project / "Cargo.lock"),
        "source_snapshot_manifest_sha256": sha(snapshot_root / "snapshot-manifest.json"),
        "binary_outputs": [binary_record],
        "previous_build": {"path": str(old_dir / "build-receipt.json"),
                           "receipt_sha256": hashlib.sha256(old_receipt_raw).hexdigest(),
                           "binary_sha256": old_binary_row["sha256"]},
        "interpretation": "Current-source supplemental probe binary reused after exact production-source closure check; not a fresh build and not runtime qualification.",
    }
    (output / "build-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": receipt["status"], "binary_sha256": binary_record["sha256"],
                      "current_build_manifest_sha256": args.expected_build_manifest_sha256,
                      "output": str(output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
