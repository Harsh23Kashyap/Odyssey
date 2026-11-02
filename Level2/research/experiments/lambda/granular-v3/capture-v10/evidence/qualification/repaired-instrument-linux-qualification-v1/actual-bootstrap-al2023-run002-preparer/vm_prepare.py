#!/usr/bin/env python3
"""Prepare a fresh no-NIC overlay and NoCloud seed; never start QEMU."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import subprocess
import uuid


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def identity(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": sha256(path)}


def json_file(path: Path, cap: int = 16 * 1024 * 1024) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > cap:
        raise ValueError(f"expected bounded regular JSON file: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def verify_manifest(root: Path, name: str, expected_sha: str) -> dict:
    path = root / name
    if sha256(path) != expected_sha:
        raise ValueError(f"declared manifest SHA mismatch: {path}")
    manifest = json_file(path)
    rows = manifest.get("files")
    if not isinstance(rows, list) or len(rows) > 100_000:
        raise ValueError(f"invalid bounded file list: {path}")
    root = root.resolve(strict=True)
    for row in rows:
        rel = row.get("path") if isinstance(row, dict) else None
        p_rel = Path(rel) if isinstance(rel, str) else None
        if not p_rel or p_rel.is_absolute() or ".." in p_rel.parts:
            raise ValueError(f"unsafe manifest path: {rel!r}")
        probe = root
        for part in p_rel.parts:
            probe = probe / part
            if probe.is_symlink():
                raise ValueError(f"manifest member traverses symlink: {rel}")
        p = (root / p_rel).resolve(strict=True)
        p.relative_to(root)
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"manifest member is not a regular file: {rel}")
        if identity(p) != {"bytes": row.get("bytes"), "sha256": row.get("sha256")}:
            raise ValueError(f"manifest member hash mismatch: {rel}")
    return manifest


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--parent-disk", type=Path, required=True)
    p.add_argument("--parent-seal", type=Path, required=True)
    p.add_argument("--parent-sha256", required=True)
    p.add_argument("--fixture-root", type=Path, required=True)
    p.add_argument("--fixture-manifest-sha256", required=True)
    p.add_argument("--bundle-root", type=Path, required=True)
    p.add_argument("--al2023-image-root", type=Path, required=True)
    p.add_argument("--python-overlay", type=Path, required=True)
    p.add_argument("--overlay-manifest-sha256", required=True)
    p.add_argument("--bundle-manifest-sha256", required=True)
    p.add_argument("--host-guard", type=Path, required=True,
                   help="reviewed vm_guard.py used to bound QEMU host process lifetime")
    p.add_argument("--work-dir", type=Path, required=True)
    p.add_argument("--output-share", type=Path, required=True)
    a = p.parse_args()
    for name in ("parent_sha256", "fixture_manifest_sha256", "bundle_manifest_sha256", "overlay_manifest_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}", getattr(a, name)):
            p.error(f"--{name.replace('_','-')} must be lowercase SHA-256 hex")

    if a.overlay_manifest_sha256 != "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04":
        p.error("overlay manifest SHA differs from reviewed AL2023 Python overlay")
    if a.parent_disk.is_symlink():
        p.error("parent disk path must not be a symlink")
    parent = a.parent_disk.resolve(strict=True)
    if not parent.is_file() or sha256(parent) != a.parent_sha256:
        p.error("parent disk is not a regular file with the explicitly supplied SHA")
    seal = json_file(a.parent_seal)
    if (seal.get("schema_version") != 1 or seal.get("status") != "POWERED_OFF_AND_SEALED"
            or seal.get("test_done_marker") is not True or seal.get("offline_boot_completed") is not True
            or seal.get("parent_disk_sha256") != a.parent_sha256
            or seal.get("parent_disk_bytes") != parent.stat().st_size):
        p.error("parent seal must prove a completed, powered-off, consumed run-003 disk")

    if a.fixture_root.is_symlink() or a.bundle_root.is_symlink():
        p.error("fixture and bundle roots must not be symlinks")
    fixture = a.fixture_root.resolve(strict=True)
    bundle = a.bundle_root.resolve(strict=True)
    image_root = a.al2023_image_root.resolve(strict=True)
    python_overlay = a.python_overlay.resolve(strict=True)
    guard = a.host_guard.resolve(strict=True)
    image_archive = image_root / "provided-al2023-linux-amd64-v1.tar"
    if image_archive.is_symlink() or not image_archive.is_file() or sha256(image_archive) != "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091":
        p.error("pinned AL2023 image archive is missing or has a different SHA")
    overlay_manifest = python_overlay / "overlay-files.sha256.json"
    if overlay_manifest.is_symlink() or not overlay_manifest.is_file() or sha256(overlay_manifest) != a.overlay_manifest_sha256:
        p.error("Python overlay manifest is missing or has a different SHA")
    work = a.work_dir.resolve()
    output = a.output_share.resolve()

    def overlaps(left: Path, right: Path) -> bool:
        return left == right or left in right.parents or right in left.parents

    if overlaps(work, output) or any(overlaps(candidate, protected)
                                     for candidate in (work, output)
                                     for protected in (fixture, bundle)):
        p.error("work directory and output share must be disjoint and outside fixture/bundle trees")
    if guard.is_symlink() or not guard.is_file():
        p.error("host guard must be an existing regular file")
    if not fixture.is_dir() or not bundle.is_dir():
        p.error("fixture and bundle roots must be existing real directories")
    fixture_manifest = verify_manifest(fixture, "preparation-manifest.json", a.fixture_manifest_sha256)
    bundle_manifest = verify_manifest(bundle, "selected-files.sha256.json", a.bundle_manifest_sha256)
    fixture_paths = {row["path"] for row in fixture_manifest["files"]}
    bundle_paths = {row["path"] for row in bundle_manifest["files"]}
    required_fixture_paths = {"fixture-plan.json", "full_bootstrap_fixture.py", "full_bootstrap_container.py",
                              "input/lineitem.parquet", "input/Q6-SF1.json", "input/bootstrap",
                              "input/telemetry-limit-launcher", "input/telemetry-extension"}
    required_bundle_paths = {"build-identities/canonical-build-manifest.json", "source/python/controller.py",
                             "binaries/bootstrap", "binaries/telemetry-limit-launcher",
                             "binaries/telemetry-extension"}
    if not required_fixture_paths.issubset(fixture_paths):
        p.error("fixture preparation manifest does not bind every required runner, request, input, and executable")
    if not required_bundle_paths.issubset(bundle_paths):
        p.error("bundle manifest does not bind the build identity, frozen controller, and runtime executables")
    plan = json_file(fixture / "fixture-plan.json", cap=4 * 1024 * 1024)
    if (fixture_manifest.get("execution_status") != "NOT_RUN"
            or plan.get("execution_status") != "NOT_RUN"
            or plan.get("qualification_state") != "PREPARED_NOT_EXECUTED"):
        p.error("fixture must be unexecuted and explicitly prepared, not run")
    for rel in ("full_bootstrap_container.py", "input/lineitem.parquet", "input/telemetry-extension"):
        if not (fixture / rel).is_file():
            p.error(f"fixture is missing required file: {rel}")
    for rel in ("source/python/controller.py", "binaries/bootstrap", "binaries/telemetry-limit-launcher",
                "binaries/telemetry-extension"):
        if not (bundle / rel).is_file():
            p.error(f"canonical bundle is missing required member: {rel}")
    build_manifest = json_file(bundle / "build-identities/canonical-build-manifest.json")
    package_set = plan.get("packages")
    if (not isinstance(package_set, dict)
            or build_manifest.get("source_freeze_sha256") != plan.get("source_freeze_sha256")
            or build_manifest.get("package_sha256") != package_set.get("worker_zip", {}).get("sha256")
            or build_manifest.get("telemetry_layer_sha256") != package_set.get("telemetry_layer_zip", {}).get("sha256")):
        p.error("fixture plan and canonical build manifest identities do not match")
    bundle_rows = {row["path"]: row for row in bundle_manifest["files"]}
    for member in ("bootstrap", "telemetry-limit-launcher", "telemetry-extension"):
        expected = package_set.get("extracted_members", {}).get(member, {})
        actual = bundle_rows.get(f"binaries/{member}", {})
        if expected.get("sha256") != actual.get("sha256") or expected.get("bytes") != actual.get("bytes"):
            p.error(f"fixture executable and canonical bundle differ: {member}")

    work = a.work_dir.resolve()
    if work.exists() or work.is_symlink():
        p.error("work directory must be new; previous overlays and seeds are preserved")
    output = a.output_share.resolve()
    if output.exists() and (output.is_symlink() or not output.is_dir()):
        p.error("output share must be a directory, not a symlink or file")
    if not output.exists():
        output.mkdir(parents=True, mode=0o700)
    if os.path.samefile(parent, output) if output.exists() else False:
        p.error("parent disk cannot be used as output share")
    for tool in ("qemu-img", "hdiutil"):
        if shutil.which(tool) is None:
            p.error(f"missing required local preparation tool: {tool}")

    def backing_device(path):
        candidate=path
        while not candidate.exists():
            if candidate.parent==candidate:
                raise ValueError("no existing backing directory")
            candidate=candidate.parent
        return candidate.stat().st_dev
    if any(backing_device(path)!=parent.stat().st_dev for path in (work,output)):
        p.error("work and output must share the guarded parent backing filesystem")
    if shutil.disk_usage(parent.parent).free < 51539607552 + 3*1024**3:
        p.error("VM preparation requires unchanged floor plus 3 GiB headroom")
    def existing_ancestor(path):
        candidate = path
        while not candidate.exists():
            candidate = candidate.parent
        return candidate.resolve(strict=True)
    guarded_dev = parent.parent.stat().st_dev
    if existing_ancestor(work).stat().st_dev != guarded_dev or existing_ancestor(output).stat().st_dev != guarded_dev:
        p.error("work and output paths must share the guarded parent-disk filesystem")
    work.parent.mkdir(parents=True, exist_ok=True)
    work.mkdir(mode=0o700)
    tools_dir = work / "tools"
    seed = work / "seed"
    tools_dir.mkdir()
    seed.mkdir()
    guest_script = Path(__file__).with_name("guest_second_run.sh")
    shutil.copyfile(guest_script, tools_dir / guest_script.name)
    (tools_dir / guest_script.name).chmod(0o755)
    preflight_script = Path(__file__).with_name("al2023_target_preflight.py")
    shutil.copyfile(preflight_script, tools_dir / preflight_script.name)
    (tools_dir / preflight_script.name).chmod(0o644)
    runner_script = Path(__file__).with_name("al2023_guest_runner.py")
    shutil.copyfile(runner_script, tools_dir / runner_script.name)
    (tools_dir / runner_script.name).chmod(0o644)
    instance_id = "iid-edinburgh-full-bootstrap-" + uuid.uuid4().hex
    qmp = f"/tmp/edinburgh-qual-full-bootstrap-{uuid.uuid4().hex}.sock"
    user_data = Path(__file__).with_name("seed-user-data.yaml").read_text()
    user_data=(user_data.replace("__FIXTURE_SHA__",a.fixture_manifest_sha256)
               .replace("__BUNDLE_SHA__",a.bundle_manifest_sha256)
               .replace("__OVERLAY_SHA__",a.overlay_manifest_sha256))
    if "__" in user_data:
        p.error("unresolved NoCloud seed placeholder")
    (seed / "user-data").write_text(user_data)
    (seed / "meta-data").write_text(f"instance-id: {instance_id}\nlocal-hostname: full-bootstrap-x86-v6\n")
    iso = work / "seed.iso"
    subprocess.run(["hdiutil", "makehybrid", "-o", str(iso), "-iso", "-joliet",
                    "-default-volume-name", "CIDATA", str(seed)], check=True)
    overlay = work / "fresh-overlay.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                    str(parent), str(overlay), "16G"], check=True)
    runner = work / "run-fresh-no-nic.sh"
    runner.write_text(f'''#!/bin/bash
set -euo pipefail
umask 077
exec qemu-system-x86_64 \\
  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\
  -drive file='{overlay}',if=virtio,format=qcow2 \\
  -drive file='{iso}',media=cdrom,readonly=on \\
  -virtfs local,path='{fixture}',mount_tag=qual-input,security_model=none,readonly=on \\
  -virtfs local,path='{bundle}',mount_tag=qual-bundle,security_model=none,readonly=on \\
  -virtfs local,path='{image_root}',mount_tag=qual-images,security_model=none,readonly=on \\
  -virtfs local,path='{python_overlay}',mount_tag=qual-overlay,security_model=none,readonly=on \\
  -virtfs local,path='{tools_dir}',mount_tag=qual-tools,security_model=none,readonly=on \\
  -virtfs local,path='{output}',mount_tag=qual-output,security_model=none \\
  -nic none -nographic -monitor none \\
  -qmp unix:'{qmp}',server=on,wait=off \\
  -serial file:'{work / 'serial.log'}'
''')
    runner.chmod(0o700)
    qmp_pointer = work / "qmp-path.txt"
    qmp_pointer.write_text(qmp + "\n")
    host_launch = work / "launch-through-guard.sh"
    host_launch.write_text(f'''#!/bin/bash
set -euo pipefail
exec python3 '{guard}' --phase full-bootstrap-v6 --work '{work}' \\
  --max-seconds 1800 --qmp-path-file '{qmp_pointer}' -- '{runner}'
''')
    host_launch.chmod(0o700)
    storage_source=Path(__file__).resolve().parents[2]/"warm-off-vm-preparer-v6/storage_guard.py"
    if not storage_source.is_file() or storage_source.is_symlink():
        raise ValueError("reviewed storage guard missing")
    storage_guard=tools_dir/"storage_guard.py"
    shutil.copyfile(storage_source,storage_guard)
    storage_argv=["python3",str(storage_guard),"--work",str(work),"--root",str(parent.parent),
        "--floor-bytes","51539607552","--start-headroom-bytes",str(1024**3),
        "--stop-headroom-bytes",str(512*1024**2),"--poll-ms","100",
        "--receipt",str(work/"storage-guard-receipt.json"),
        "--cancel-receipt",str(work/"storage-cancel-receipt.json"),
        "--stdout",str(work/"storage-command.stdout.log"),"--stderr",str(work/"storage-command.stderr.log"),
        "--","bash",str(host_launch)]
    storage_launch=work/"launch-storage-guard.sh"
    storage_launch.write_text("#!/bin/bash\nset -Eeuo pipefail\nexec "+shlex.join(storage_argv)+"\n")
    storage_launch.chmod(0o700)
    receipt = {
        "schema_version": 1, "status": "PREPARED_NOT_LAUNCHED",
        "scope": "FRESH_NO_NIC_ACTUAL_BOOTSTRAP_HOST_FIXTURE",
        "parent_disk": {"path": str(parent), **identity(parent), "seal_receipt": str(a.parent_seal.resolve(strict=True)),
                        "seal_receipt_sha256": sha256(a.parent_seal.resolve(strict=True))},
        "fixture_root": str(fixture), "fixture_manifest_sha256": a.fixture_manifest_sha256,
        "fixture_plan_sha256": sha256(fixture / "fixture-plan.json"),
        "bundle_root": str(bundle), "bundle_manifest_sha256": a.bundle_manifest_sha256,
        "al2023_image_archive": {"path":str(image_archive), **identity(image_archive), "expected_docker_image_id":"sha256:cf372407df7d815064757de1f75ed003d020d5255f77b963f2da7583d00fdaaa"},
        "python_overlay_root": str(python_overlay), "python_overlay_manifest_sha256":a.overlay_manifest_sha256,
        "fixture_file_count": len(fixture_manifest["files"]), "bundle_file_count": len(bundle_manifest["files"]),
        "output_share": str(output), "overlay": {"path": str(overlay), **identity(overlay)},
        "seed_iso": {"path": str(iso), **identity(iso)}, "instance_id": instance_id,
        "qemu_wrapper": {"path": str(runner), **identity(runner)},
        "host_guard": {"path": str(guard), **identity(guard)},
        "guarded_launch_command": {"path": str(host_launch), **identity(host_launch)},
        "guest_limits": {"ram_bytes": 2 * 1024**3, "vcpus": 2, "nic": "none",
                         "docker_memory_bytes": 768 * 1024**2, "docker_cpus": 2,
                         "worker_fixed_heap_bytes": plan.get("worker_fixed_heap_bytes"),
                         "helper_address_space_limit_bytes": plan.get("helper_address_space_limit_bytes")},
        "storage_guard": {"path":str(storage_guard), **identity(storage_guard)},
        "storage_guarded_launch": {"path":str(storage_launch), **identity(storage_launch)},
        "qemu_started": False, "docker_started": False,
    }
    (work / "preparation-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
