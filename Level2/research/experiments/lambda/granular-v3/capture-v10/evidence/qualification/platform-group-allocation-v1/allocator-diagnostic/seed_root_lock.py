#!/usr/bin/env python3
"""Seed the diagnostic lock from the frozen root lock, adding only its package node."""
from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ROOT_LOCK = ROOT / "Cargo.lock"
CURRENT_LOCK = HERE / "Cargo.lock"
GENERATED_LOCK = HERE / "Cargo.lock.offline-v1"
OUTPUT = HERE / "Cargo.lock.root-seed-v2"
EXPECTED_ROOT_PACKAGES = 450


def quote(value: str) -> str:
    return json.dumps(value)


def main() -> None:
    if OUTPUT.exists() or OUTPUT.is_symlink():
        raise SystemExit("SEEDED_LOCK_ALREADY_EXISTS")
    root_text = ROOT_LOCK.read_text()
    root_data = tomllib.loads(root_text)
    generated_data = tomllib.loads(GENERATED_LOCK.read_text())
    current_data = tomllib.loads(CURRENT_LOCK.read_text())
    if len(root_data["package"]) != EXPECTED_ROOT_PACKAGES:
        raise SystemExit("ROOT_LOCK_PACKAGE_COUNT_CHANGED")
    if [p for p in current_data["package"] if p["name"] == "syn" and p["version"] == "3.0.6"]:
        # Current Cargo update chose a newer proc-macro even though the frozen
        # root lock already carries the compatible syn 3.0.5 node.
        pass
    added = [p for p in generated_data["package"] if p["name"] == "telemetry-allocator-diagnostic"]
    if len(added) != 1:
        raise SystemExit("DIAGNOSTIC_PACKAGE_NODE_NOT_UNIQUE")
    package = added[0]
    root_nodes = {(p["name"], p["version"]) for p in root_data["package"]}
    for dependency in package.get("dependencies", []):
        fields = dependency.split()
        name = fields[0]
        version = fields[1] if len(fields) > 1 and fields[1][0].isdigit() else None
        if version is not None and (name, version) not in root_nodes:
            raise SystemExit(f"DIAGNOSTIC_DEPENDENCY_ABSENT_FROM_ROOT_LOCK:{dependency}")
    if ("syn", "3.0.5") not in root_nodes or ("syn", "3.0.6") in root_nodes:
        raise SystemExit("ROOT_SYN_PIN_UNEXPECTED")
    block = "\n[[package]]\n"
    block += f"name = {quote(package['name'])}\n"
    block += f"version = {quote(package['version'])}\n"
    block += "dependencies = [\n"
    for dependency in package.get("dependencies", []):
        block += f" {quote(dependency)},\n"
    block += "]\n"
    data = (root_text.rstrip() + "\n" + block).encode()
    with OUTPUT.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": "ROOT_LOCK_SEEDED_WITH_DIAGNOSTIC_NODE",
        "root_lock_packages": len(root_data["package"]), "added_package": package["name"],
        "added_dependencies": len(package.get("dependencies", [])),
        "syn_version": "3.0.5", "path": str(OUTPUT.relative_to(ROOT))}, sort_keys=True))


if __name__ == "__main__":
    main()
