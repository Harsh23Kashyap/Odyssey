#!/usr/bin/env python3
"""Prepare a durable replay of the unchanged reviewed no-NIC protocol suite bound to current source freeze 4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0.

This tool materializes and prepares only. It never starts QEMU, Docker, or a
probe. Output directories are create-once and prior runs remain untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import uuid


ROOT = Path(__file__).resolve().parents[5]
IMAGE = "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"
FREEZE_SHA = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
CANONICAL_BUILD_SHA = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
PROBE_IDENTITY_SHA = "ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857"
PROBE_BUILD_ACTION_ID = "99b56859b0b6426ba838a334f8f9097b"
PROBE_IDENTITY = ROOT / "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/protocol-build-output-current/protocol-current-binary-identity.json"


def sha(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            size += len(block)
            h.update(block)
    return size, h.hexdigest()


def identity(path: Path) -> dict:
    size, checksum = sha(path)
    return {"bytes": size, "sha256": checksum}


def checked_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f"expected bounded regular JSON: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def require_action_output(action: dict, relative_path: str, expected: dict) -> None:
    outputs = action.get("outputs")
    if not isinstance(outputs, list):
        raise ValueError("action receipt has no output list")
    matches = [row for row in outputs
               if isinstance(row, dict) and row.get("path") == relative_path]
    if len(matches) != 1 or any(matches[0].get(key) != value for key, value in expected.items()):
        raise ValueError(f"action output does not bind expected artifact: {relative_path}")


def require_action_input(action: dict, relative_path: str, checksum: str) -> None:
    inputs = action.get("inputs")
    if not isinstance(inputs, list):
        raise ValueError("action receipt has no input list")
    matches = [row for row in inputs
               if isinstance(row, dict)
               and (row.get("path") == relative_path
                    or row.get("path", "").endswith("/" + relative_path))]
    if len(matches) != 1 or matches[0].get("sha256") != checksum:
        raise ValueError(f"action input does not bind expected artifact: {relative_path}")


def materialize_frozen_fixture_sources(source_root: Path, freeze_path: Path) -> dict:
    """Add the Python/Rust/runtime fixture closure from bytes matching freeze."""
    freeze = checked_json(freeze_path)
    if sha(freeze_path)[1] != FREEZE_SHA:
        raise ValueError("source-freeze file SHA mismatch")
    rows = freeze.get("artifacts")
    if not isinstance(rows, list) or len(rows) > 100_000:
        raise ValueError("invalid frozen source artifact list")
    selected = []
    for row in rows:
        rel = row.get("path") if isinstance(row, dict) else None
        if not isinstance(rel, str):
            continue
        if (PurePosixPath(rel).name in {"Cargo.toml", "Cargo.lock"}
                or (rel.startswith("python/") and rel.endswith(".py"))
                or (rel.startswith(("src/", "crates/")) and rel.endswith((".rs", ".c")))
                or rel.startswith("vendor/lambda_runtime-0.14.4/")):
            selected.append(row)
    if not selected:
        raise ValueError("no frozen fixture source inputs selected")
    copied = []
    for row in selected:
        rel = row["path"]
        pure = PurePosixPath(rel)
        if pure.is_absolute() or ".." in pure.parts:
            raise ValueError(f"unsafe frozen source path: {rel}")
        source = ROOT.joinpath(*pure.parts)
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"frozen source input unavailable: {rel}")
        size, digest = sha(source)
        if size != row.get("bytes") or digest != row.get("sha256"):
            raise ValueError(f"working source bytes differ from freeze: {rel}")
        target = source_root.joinpath(*pure.parts)
        if target.exists() or target.is_symlink():
            if target.is_symlink() or not target.is_file() or sha(target) != (size, digest):
                raise ValueError(f"bundle source conflicts with frozen source: {rel}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        copied.append({"path": rel, "bytes": size, "sha256": digest})
    return {"source_freeze_sha256": FREEZE_SHA, "files": copied}


def verify_files(root: Path, manifest: dict) -> int:
    root = root.resolve(strict=True)
    rows = manifest.get("files")
    if not isinstance(rows, list) or len(rows) > 100_000:
        raise ValueError("invalid bounded file manifest")
    seen = set()
    for row in rows:
        rel = row.get("path") if isinstance(row, dict) else None
        pure = PurePosixPath(rel) if isinstance(rel, str) else None
        if not pure or pure.is_absolute() or ".." in pure.parts or rel in seen:
            raise ValueError(f"unsafe or duplicate manifest path: {rel!r}")
        seen.add(rel)
        path = root
        for part in pure.parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"manifest path traverses symlink: {rel}")
        path = path.resolve(strict=True)
        path.relative_to(root)
        if not path.is_file() or identity(path) != {"bytes": row.get("bytes"), "sha256": row.get("sha256")}:
            raise ValueError(f"manifest file identity mismatch: {rel}")
    return len(rows)


def make_candidate(bundle: Path, bundle_manifest_sha: str, canonical_build_sha: str,
                   probe_identity_path: Path, probe_identity_sha: str, freeze_path: Path,
                   canonical_build_action: Path, probe_build_action: Path,
                   candidate: Path, guest_script: Path,
                   seed_template: Path) -> dict:
    if candidate.exists() or candidate.is_symlink():
        raise FileExistsError(f"candidate output already exists: {candidate}")
    bundle = bundle.resolve(strict=True)
    source_manifest_path = bundle / "selected-files.sha256.json"
    if sha(source_manifest_path)[1] != bundle_manifest_sha:
        raise ValueError("canonical bundle selected manifest SHA mismatch")
    selected = checked_json(source_manifest_path)
    verify_files(bundle, selected)
    selected_freeze = selected.get("source_freeze_sha256", selected.get("source_freeze_manifest_sha256"))
    if (selected_freeze not in (None, FREEZE_SHA)
            or selected.get("canonical_build_manifest_sha256") != canonical_build_sha):
        raise ValueError("selected bundle manifest does not bind the expected freeze/build")
    build_path = bundle / "build-identities/canonical-build-manifest.json"
    build = checked_json(build_path)
    if sha(build_path)[1] != canonical_build_sha or build.get("source_freeze_sha256") != FREEZE_SHA:
        raise ValueError("canonical build manifest is not the selected freeze/build")
    if selected_freeze not in (None, FREEZE_SHA):
        raise ValueError("selected bundle belongs to a different source freeze")
    if probe_identity_path.is_symlink() or sha(probe_identity_path)[1] != probe_identity_sha:
        raise ValueError("probe identity receipt SHA does not match selected build receipt")
    for action_path in (canonical_build_action, probe_build_action):
        if action_path.is_symlink() or not action_path.is_file():
            raise ValueError(f"build action receipt is unavailable: {action_path}")
    canonical_action = checked_json(canonical_build_action)
    probe_action = checked_json(probe_build_action)
    freeze_identity = identity(freeze_path)
    for action, operation in ((canonical_action, "build"),
                              (probe_action, "build-current-x86-protocol-probes")):
        if (action.get("operation") != operation or action.get("status") != "SUCCEEDED"
                or action.get("exit_code") != 0
                or not isinstance(action.get("action_id"), str)):
            raise ValueError(f"{operation} action receipt must be successful and identified")
    if canonical_action.get("result", {}).get("status") != "BUILT_NOT_DEPLOYED":
        raise ValueError("canonical build action result is not BUILT_NOT_DEPLOYED")
    if probe_action.get("result", {}).get("status") != "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED":
        raise ValueError("probe build action result is not the expected identity-only status")
    require_action_output(canonical_action, "evidence/build/manifest.json",
                          {"bytes": build_path.stat().st_size, "sha256": canonical_build_sha})
    require_action_output(canonical_action, "evidence/source/freeze.json", freeze_identity)
    require_action_input(probe_action, "evidence/build/manifest.json", canonical_build_sha)
    require_action_input(probe_action, "evidence/source/freeze.json", freeze_identity["sha256"])
    probe_id = checked_json(probe_identity_path)
    if (probe_id.get("source_freeze_sha256") != FREEZE_SHA
            or probe_id.get("canonical_build_manifest_sha256") != canonical_build_sha
            or probe_id.get("status") != "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED"
            or probe_id.get("execution_and_runtime_status") != "NOT_RUN"):
        raise ValueError("probe identity receipt freeze/build/status mismatch")
    identity_relative = probe_identity_path.resolve(strict=True).relative_to(ROOT).as_posix()
    require_action_output(probe_action, identity_relative,
                          {"bytes": probe_identity_path.stat().st_size,
                           "sha256": probe_identity_sha})
    action_result = probe_action["result"]
    if (action_result.get("canonical_build_manifest_sha256") != canonical_build_sha
            or action_result.get("source_freeze_sha256") != FREEZE_SHA
            or action_result.get("probe_binaries") != probe_id.get("probe_binaries")):
        raise ValueError("probe action result does not bind the selected identity receipt")

    candidate.mkdir(parents=True, mode=0o700)
    (candidate / "source").mkdir()
    shutil.copytree(bundle / "source", candidate / "source", dirs_exist_ok=True)
    (candidate / "binaries").mkdir()
    binary_sources = {
        "bootstrap": bundle / "binaries/bootstrap",
        "telemetry-extension": bundle / "binaries/telemetry-extension",
        "telemetry-limit-launcher": bundle / "binaries/telemetry-limit-launcher",
    }
    probe_files = probe_id.get("probe_binaries", {})
    for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
        record = probe_files.get(name)
        if not isinstance(record, dict):
            raise ValueError(f"probe binary identity missing: {name}")
        src = Path(record["path"])
        if not src.is_absolute():
            src = ROOT / src
        src = src.resolve(strict=True)
        if identity(src) != {"bytes": record["bytes"], "sha256": record["sha256"]}:
            raise ValueError(f"probe binary does not match identity receipt: {name}")
        binary_sources[name] = src
    for name, src in binary_sources.items():
        if src.is_symlink() or not src.is_file():
            raise ValueError(f"candidate executable is not regular: {src}")
        shutil.copyfile(src, candidate / "binaries" / name)
        (candidate / "binaries" / name).chmod(0o755)
    identities = candidate / "identities"
    identities.mkdir()
    shutil.copyfile(build_path, identities / "canonical-build-manifest.json")
    shutil.copyfile(canonical_build_action, identities / "canonical-build-action.json")
    shutil.copyfile(probe_build_action, identities / "probe-build-action.json")
    frozen_identity = bundle / "build-identities/source-freeze.json"
    if frozen_identity.is_file() and not frozen_identity.is_symlink():
        shutil.copyfile(frozen_identity, identities / "source-freeze.json")
    else:
        if sha(freeze_path)[1] != FREEZE_SHA:
            raise ValueError("selected source-freeze input is not the expected freeze")
        shutil.copyfile(freeze_path, identities / "source-freeze.json")
    shutil.copyfile(source_manifest_path, identities / "selected-files.sha256.json")
    shutil.copyfile(probe_identity_path, identities / "x86-buffer-repair-probe-binary-identity.json")
    frozen_source_manifest = materialize_frozen_fixture_sources(candidate / "source", freeze_path)
    (identities / "fixture-source-freeze-manifest.json").write_text(
        json.dumps(frozen_source_manifest, indent=2, sort_keys=True) + "\n")
    shutil.copyfile(guest_script, candidate / "guest_remote_protocol_suite.sh")
    shutil.copyfile(seed_template, candidate / "seed-user-data.yaml")

    rows = []
    for path in sorted(candidate.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"candidate contains symlink: {path}")
        if path.is_file() and path.name != "candidate-manifest.json":
            size, checksum = sha(path)
            rows.append({"path": path.relative_to(candidate).as_posix(),
                         "bytes": size, "sha256": checksum})
    expected_bins = {
        "bootstrap": build["bootstrap_sha256"],
        "telemetry-extension": build["extension_sha256"],
        "telemetry-limit-launcher": build["launcher_sha256"],
        "remote_trace_probe": probe_files["remote_trace_probe"]["sha256"],
        "remote_query_probe": probe_files["remote_query_probe"]["sha256"],
        "runtime_response_probe": probe_files["runtime_response_probe"]["sha256"],
    }
    row_map = {row["path"]: row for row in rows}
    for name, expected in expected_bins.items():
        if row_map[f"binaries/{name}"]["sha256"] != expected:
            raise ValueError(f"staged binary hash differs from bound receipt: {name}")
    manifest = {
        "schema_version": 1,
        "candidate_id": "buffer-repair-current-x86-protocol-suite-v1",
        "status": "PREPARED_NOT_EXECUTED",
        "scope": "Local Runtime API/Telemetry API/mock TLS protocol integration; not combined 64 MiB qualification or Lambda deployment",
        "qualification_status": "NOT_QUALIFIED",
        "admission_eligible": False,
        "source_freeze_sha256": FREEZE_SHA,
        "canonical_build_manifest_sha256": canonical_build_sha,
        "canonical_build_action_sha256": sha(canonical_build_action)[1],
        "probe_identity_sha256": probe_identity_sha,
        "probe_build_action_sha256": sha(probe_build_action)[1],
        "container_image": IMAGE,
        "limits": {"worker_fixed_heap_bytes": 16 * 1024 * 1024,
                   "helper_rust_global_alloc_cap_bytes": 31 * 1024 * 1024,
                   "helper_process_rlimit_as_bytes": 40 * 1024 * 1024,
                   "container_memory_bytes": 192 * 1024 * 1024,
                   "container_pids_limit": 96},
        "required_cases": [
            {"case": "single-round-normal-trace", "probe": "remote_trace_probe", "rounds": 1},
            {"case": "two-round-same-worker-helper-warm-reuse", "probe": "remote_trace_probe", "rounds": 2},
            {"case": "tiny-q6-worker-query", "probe": "remote_query_probe", "rounds": 1,
             "scope_note": "synthetic 4096-row Snappy Q6 correctness/ownership fixture; not TPCH SF1"},
            {"case": "collector-sink-failure", "probe": "remote_trace_probe", "rounds": 1,
             "fault_case": "collector_sink_failure"},
            {"case": "trace-cap-failure", "probe": "remote_trace_probe", "rounds": 1,
             "fault_case": "trace_cap"},
            {"case": "runtime-response-serialization", "probe": "runtime_response_probe",
             "scope_note": "loopback Lambda Runtime API response ownership probe"},
        ],
        "binaries": expected_bins,
        "files": rows,
    }
    (candidate / "candidate-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-root", type=Path, required=True)
    parser.add_argument("--bundle-manifest-sha256", required=True)
    parser.add_argument("--canonical-build-manifest-sha256", required=True)
    parser.add_argument("--probe-identity", type=Path, required=True)
    parser.add_argument("--probe-identity-sha256", required=True)
    parser.add_argument("--freeze-json", type=Path, required=True)
    parser.add_argument("--canonical-build-action", type=Path, required=True)
    parser.add_argument("--probe-build-action", type=Path, required=True)
    parser.add_argument("--parent-disk", type=Path, required=True)
    parser.add_argument("--parent-disk-sha256", required=True)
    parser.add_argument("--parent-seal", type=Path, required=True)
    parser.add_argument("--host-guard", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--output-share", type=Path, required=True)
    args = parser.parse_args()

    if args.canonical_build_manifest_sha256 != CANONICAL_BUILD_SHA:
        raise ValueError("canonical build manifest differs from pinned buffer-repair-v1 build")
    if args.canonical_build_action.resolve(strict=True) != (ROOT / "evidence/actions/ad4680ad1d6d4178a51b59045710f3d0/terminal.json").resolve(strict=True):
        raise ValueError("canonical build receipt differs from pinned buffer-repair-v1 build action")
    if args.probe_identity.resolve(strict=True) != PROBE_IDENTITY.resolve(strict=True):
        raise ValueError("protocol identity path differs from pinned current probe build")
    if identity(args.probe_identity.resolve(strict=True))["sha256"] != PROBE_IDENTITY_SHA:
        raise ValueError("current protocol identity SHA mismatch")
    if args.probe_build_action.resolve(strict=True) != (ROOT / "evidence/actions" / PROBE_BUILD_ACTION_ID / "terminal.json").resolve(strict=True):
        raise ValueError("probe build receipt differs from pinned current action")

    if args.parent_disk.is_symlink() or identity(args.parent_disk.resolve(strict=True))["sha256"] != args.parent_disk_sha256:
        raise ValueError("parent disk SHA mismatch")
    seal = checked_json(args.parent_seal.resolve(strict=True))
    if (seal.get("status") != "POWERED_OFF_AND_SEALED" or seal.get("offline_boot_completed") is not True
            or seal.get("parent_disk_sha256") != args.parent_disk_sha256
            or seal.get("parent_disk_bytes") != args.parent_disk.stat().st_size):
        raise ValueError("parent seal does not identify the selected powered-off disk")
    guard = args.host_guard.resolve(strict=True)
    if not guard.is_file() or guard.is_symlink():
        raise ValueError("vm_guard.py must be a regular file")
    work = args.work_dir.resolve()
    output = args.output_share.resolve()
    candidate = args.candidate.resolve()
    for protected in (candidate, args.bundle_root.resolve(strict=True)):
        if work == protected or work in protected.parents or protected in work.parents:
            raise ValueError("work directory overlaps candidate/bundle")
        if output == protected or output in protected.parents or protected in output.parents:
            raise ValueError("output share overlaps candidate/bundle")
    if work == output or work in output.parents or output in work.parents:
        raise ValueError("work directory and output share must be disjoint")
    if work.exists() or work.is_symlink():
        raise FileExistsError(f"work directory must be fresh: {work}")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"output share must be fresh: {output}")
    for tool in ("qemu-img", "hdiutil"):
        if shutil.which(tool) is None:
            raise RuntimeError(f"missing preparation tool: {tool}")

    # Reuse the unchanged reviewed candidate; only VM work/output paths are new.
    manifest_path = candidate / "candidate-manifest.json"
    if identity(manifest_path)["sha256"] != "80c05a630a25dd22240a7f0774b7209f826900648aa7cb21f709f7d3d6bd05c4":
        raise ValueError("existing candidate manifest differs from reviewed candidate")
    manifest = checked_json(manifest_path)
    if manifest.get("source_freeze_sha256") != FREEZE_SHA or manifest.get("canonical_build_manifest_sha256") != CANONICAL_BUILD_SHA:
        raise ValueError("existing candidate source/build binding mismatch")
    for row in manifest["files"]:
        rel = PurePosixPath(row["path"])
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError("unsafe existing candidate path")
        file = candidate.joinpath(*rel.parts)
        if file.is_symlink() or not file.resolve(strict=True).is_relative_to(candidate) or identity(file) != {"bytes":row["bytes"],"sha256":row["sha256"]}:
            raise ValueError("existing candidate file identity mismatch: " + str(rel))


    work.mkdir(parents=True, mode=0o700)
    output.mkdir(parents=True, mode=0o700)
    tools = work / "tools"
    seed = work / "seed"
    tools.mkdir()
    seed.mkdir()
    guest_script = candidate / "guest_remote_protocol_suite.sh"
    shutil.copyfile(guest_script, tools / guest_script.name)
    (tools / guest_script.name).chmod(0o755)
    shutil.copyfile(candidate / "seed-user-data.yaml", seed / "user-data")
    instance = "iid-edinburgh-buffer-repair-protocol-v1-" + uuid.uuid4().hex
    (seed / "meta-data").write_text(f"instance-id: {instance}\nlocal-hostname: buffer-repair-protocol-v1\n")
    iso = work / "seed.iso"
    subprocess.run(["hdiutil", "makehybrid", "-o", str(iso), "-iso", "-joliet",
                    "-default-volume-name", "CIDATA", str(seed)], check=True)
    overlay = work / "fresh-overlay.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                    str(args.parent_disk.resolve(strict=True)), str(overlay), "16G"], check=True)
    qmp = f"/tmp/edinburgh-qual-protocol-{uuid.uuid4().hex[:20]}.sock"
    qmp_pointer = work / "qmp-path.txt"
    qmp_pointer.write_text(qmp + "\n")
    runner = work / "run-fresh-no-nic.sh"
    runner.write_text(f'''#!/bin/bash
set -euo pipefail
umask 077
exec qemu-system-x86_64 \\
  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\
  -drive file='{overlay}',if=virtio,format=qcow2 \\
  -drive file='{iso}',media=cdrom,readonly=on \\
  -virtfs local,path='{candidate}',mount_tag=qual-candidate,security_model=none,readonly=on \\
  -virtfs local,path='{tools}',mount_tag=qual-tools,security_model=none,readonly=on \\
  -virtfs local,path='{output}',mount_tag=qual-output,security_model=none \\
  -nic none -nographic -monitor none \\
  -qmp unix:'{qmp}',server=on,wait=off \\
  -serial file:'{work / 'serial.log'}'
''')
    runner.chmod(0o700)
    launch = work / "launch-through-guard.sh"
    launch.write_text(f'''#!/bin/bash
set -euo pipefail
exec python3 '{guard}' --phase buffer-repair-protocol-v1 --work '{work}' \\
  --max-seconds 5400 --qmp-path-file '{qmp_pointer}' -- '{runner}'
''')
    launch.chmod(0o700)
    receipt = {
        "schema_version": 1,
        "status": "PREPARED_NOT_LAUNCHED",
        "scope": "LOCAL_X86_PROTOCOL_SUITE_PREPARATION_ONLY",
        "classification": "NOT_QUALIFIED_NOT_ADMISSION",
        "parent_disk": {"path": str(args.parent_disk.resolve(strict=True)), **identity(args.parent_disk.resolve(strict=True))},
        "parent_seal": {"path": str(args.parent_seal.resolve(strict=True)), **identity(args.parent_seal.resolve(strict=True)),
                        "scope": seal.get("scope"), "test_done_marker_observation": seal.get("test_done_marker_observation")},
        "candidate": {"path": str(candidate), "manifest_sha256": sha(candidate / "candidate-manifest.json")[1],
                      "source_freeze_sha256": FREEZE_SHA, "canonical_build_manifest_sha256": args.canonical_build_manifest_sha256,
                      "probe_identity_sha256": args.probe_identity_sha256, "files": len(manifest["files"])},
        "preparer_script": {"path": str(Path(__file__).resolve()), **identity(Path(__file__).resolve())},
        "guest_limits": {"architecture": "x86_64", "accelerator": "tcg,thread=multi", "ram_bytes": 2 * 1024**3,
                         "vcpus": 2, "network": "none", "docker_memory_bytes": 192 * 1024**2,
                         "docker_pids_limit": 96, **manifest["limits"]},
        "overlay": {"path": str(overlay), **identity(overlay)},
        "seed_iso": {"path": str(iso), **identity(iso)},
        "host_guard": {"path": str(guard), **identity(guard)},
        "qemu_wrapper": {"path": str(runner), **identity(runner)},
        "launch_command": {"path": str(launch), **identity(launch)},
        "qmp_path_file": {"path": str(qmp_pointer), **identity(qmp_pointer)},
        "output_share": str(output),
        "vm_launched": False,
        "docker_started": False,
    }
    prep_path = work / "preparation-receipt.json"
    prep_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    receipt["preparation_receipt"] = {"path": str(prep_path), **identity(prep_path)}
    # The guest reads this file through the read-only qual-tools 9p mount.
    # Stage the finalized top-level receipt only after its bytes are written.
    shutil.copyfile(prep_path, tools / "preparation-receipt.json")
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
