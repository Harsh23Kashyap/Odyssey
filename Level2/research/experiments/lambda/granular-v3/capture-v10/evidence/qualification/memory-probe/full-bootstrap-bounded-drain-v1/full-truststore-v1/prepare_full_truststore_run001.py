#!/usr/bin/env python3
"""Prepare a fresh no-NIC x86 guest for the current bounded-drain pressure candidate.

This creates a qcow2 overlay, NoCloud seed and guarded launch script only. It
never starts QEMU, Docker or the pressure fixture.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[5]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f"expected bounded regular JSON file: {path}")
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def validate_candidate(root: Path, expected_sha: str) -> dict:
    manifest_path = root / "candidate-manifest.json"
    if manifest_path.is_symlink() or sha(manifest_path) != expected_sha:
        raise ValueError("candidate manifest SHA mismatch")
    manifest = read_json(manifest_path)
    if (manifest.get("classification") != "NOT_CANONICAL_NOT_ADMISSION"
            or manifest.get("admission_eligible") is not False):
        raise ValueError("candidate is not explicitly noncanonical/nonadmission")
    rows = manifest.get("files")
    if not isinstance(rows, list) or len(rows) > 100_000:
        raise ValueError("candidate file inventory invalid")
    seen = set()
    for row in rows:
        rel = row.get("path") if isinstance(row, dict) else None
        path = PurePosixPath(rel) if isinstance(rel, str) else None
        if (path is None or not rel or path.is_absolute() or ".." in path.parts or rel in seen):
            raise ValueError(f"unsafe or duplicate candidate path: {rel!r}")
        seen.add(rel)
        target = root
        for part in path.parts:
            target = target / part
            if target.is_symlink():
                raise ValueError(f"candidate path traverses a symlink: {rel}")
        target = target.resolve(strict=True)
        target.relative_to(root)
        if (not target.is_file() or target.stat().st_size != row.get("bytes")
                or sha(target) != row.get("sha256")):
            raise ValueError(f"candidate file identity mismatch: {rel}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent-disk", "parent-seal", "parent-guard-receipt", "candidate-root",
                 "host-guard", "work-dir", "output-share"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--parent-sha256", required=True)
    parser.add_argument("--candidate-manifest-sha256", required=True)
    parser.add_argument("--run-label", required=True, help="fresh guest evidence label, for example run-003")
    args = parser.parse_args()
    for name in ("parent_sha256", "candidate_manifest_sha256"):
        if re.fullmatch(r"[0-9a-f]{64}", getattr(args, name)) is None:
            parser.error(f"--{name.replace('_', '-')} must be a SHA-256 hex digest")
    if re.fullmatch(r"run-[0-9]{3}", args.run_label) is None:
        parser.error("--run-label must match run-NNN")

    parent = args.parent_disk.resolve(strict=True)
    seal_path = args.parent_seal.resolve(strict=True)
    guard_path = args.parent_guard_receipt.resolve(strict=True)
    if args.parent_disk.is_symlink() or not parent.is_file() or sha(parent) != args.parent_sha256:
        parser.error("parent disk does not match the supplied SHA-256")
    seal, guard = read_json(seal_path), read_json(guard_path)
    seal_sha = seal.get("sha256", seal.get("parent_disk_sha256"))
    seal_bytes = seal.get("bytes", seal.get("parent_disk_bytes"))
    if (seal.get("status") not in ("POWERED_OFF_AND_SEALED", "PARENT_DISK_SEALED")
            or seal.get("offline_boot_completed") is not True
            or seal_sha != args.parent_sha256 or seal_bytes != parent.stat().st_size
            or guard.get("status") != "PROCESS_EXITED"
            or guard.get("process_exit_code") != 0 or guard.get("process_reaped") is not True):
        parser.error("parent seal or completed parent guard receipt is invalid")
    candidate = args.candidate_root.resolve(strict=True)
    if args.candidate_root.is_symlink():
        parser.error("candidate root must not be a symlink")
    manifest = validate_candidate(candidate, args.candidate_manifest_sha256)
    work = args.work_dir.resolve()
    output = args.output_share.resolve()
    if work.exists() or work.is_symlink() or output.exists() or output.is_symlink():
        parser.error("work directory and output share must both be new")
    host_guard = args.host_guard.resolve(strict=True)
    if args.host_guard.is_symlink() or not host_guard.is_file():
        parser.error("host guard must be a regular non-symlink file")
    for tool in ("qemu-img", "hdiutil", "qemu-system-x86_64"):
        if shutil.which(tool) is None:
            parser.error(f"required local preparation tool unavailable: {tool}")

    work.mkdir(parents=True, mode=0o700)
    output.mkdir(parents=True)
    tools = work / "tools"
    seed = work / "seed"
    tools.mkdir()
    seed.mkdir()
    script = candidate / "supplemental/guest_full_truststore_v1.sh"
    if not script.is_file() or script.is_symlink():
        parser.error("candidate is missing its reviewed full-truststore guest recipe")
    shutil.copyfile(script, tools / "guest_full_truststore_v1.sh")
    shutil.copyfile(host_guard, tools / "vm_guard.py")
    shutil.copyfile(candidate / "supplemental/candidate_process_sampler.py",
                    tools / "candidate_process_sampler.py")
    shutil.copyfile(candidate / "supplemental/verify_pressure_v4_archive.py",
                    tools / "verify_pressure_v4_archive.py")
    (seed / "meta-data").write_text(
        f"instance-id: iid-edinburgh-full-truststore-v1-{uuid.uuid4().hex}\nlocal-hostname: full-truststore-v1\n")
    (seed / "user-data").write_text(f"""#cloud-config
runcmd:
  - [ bash, -ec, "systemctl disable --now edinburgh-x86-qualification.service || true" ]
  - [ bash, -ec, "test -e /var/lib/edinburgh-x86-qualification/test-done" ]
  - [ bash, -ec, "mkdir -p /mnt/qual-candidate /mnt/qual-tools /mnt/qual-output && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-candidate /mnt/qual-candidate && mount -t 9p -o trans=virtio,version=9p2000.L,ro qual-tools /mnt/qual-tools && mount -t 9p -o trans=virtio,version=9p2000.L qual-output /mnt/qual-output && PRESSURE_RUN_LABEL={args.run_label} exec bash /mnt/qual-tools/guest_full_truststore_v1.sh" ]
""")
    iso = work / "seed.iso"
    subprocess.run(["hdiutil", "makehybrid", "-o", str(iso), "-iso", "-joliet",
                    "-default-volume-name", "CIDATA", str(seed)], check=True)
    overlay = work / "full-truststore-v1-overlay.qcow2"
    subprocess.run(["qemu-img", "create", "-f", "qcow2", "-F", "qcow2", "-b",
                    str(parent), str(overlay), "16G"], check=True)
    nonce = uuid.uuid4().hex
    qmp = f"/tmp/edinburgh-qual-full-truststore-v1-{nonce}.sock"
    qmp_file = work / "qmp-path.txt"
    qmp_file.write_text(qmp + "\n")
    wrapper = work / "run-full-truststore-v1-no-nic.sh"
    wrapper.write_text("#!/bin/bash\nset -euo pipefail\numask 077\nexec qemu-system-x86_64 \\\n  -machine q35 -accel tcg,thread=multi -cpu max -smp 2 -m 2G \\\n  -drive file=" + shlex.quote(str(overlay)) + ",if=virtio,format=qcow2 \\\n  -drive file=" + shlex.quote(str(iso)) + ",media=cdrom,readonly=on \\\n  -virtfs local,path=" + shlex.quote(str(candidate)) + ",mount_tag=qual-candidate,security_model=none,readonly=on \\\n  -virtfs local,path=" + shlex.quote(str(tools)) + ",mount_tag=qual-tools,security_model=none,readonly=on \\\n  -virtfs local,path=" + shlex.quote(str(output)) + ",mount_tag=qual-output,security_model=none \\\n  -nic none -nographic -monitor none -qmp unix:" + shlex.quote(qmp) + ",server=on,wait=off \\\n  -serial file:" + shlex.quote(str(work / "serial.log")) + "\n")
    wrapper.chmod(0o700)
    launch = work / "launch-through-guard.sh"
    launch.write_text("#!/bin/bash\nset -euo pipefail\nexec python3 " + shlex.quote(str(tools / "vm_guard.py"))
                      + " --phase simultaneous-full-truststore-v1-" + args.run_label + " --work " + shlex.quote(str(work))
                      + " --max-seconds 5400 --qmp-path-file " + shlex.quote(str(qmp_file))
                      + " -- " + shlex.quote(str(wrapper)) + "\n")
    launch.chmod(0o700)
    candidate_rows = {row["path"]: row for row in manifest["files"]}
    gate_harness = candidate_rows.get("supplemental/pressure_v4_protocol_fixture.py")
    if not isinstance(gate_harness, dict) or not isinstance(gate_harness.get("sha256"), str):
        parser.error("candidate lacks its bound pressure gate harness row")
    receipt = {"schema_version": 1, "status": "PREPARED_NOT_LAUNCHED",
               "classification": "NOT_CANONICAL_NOT_ADMISSION", "admission_eligible": False,
               "candidate_id": manifest.get("candidate_id"),
               "run_label": args.run_label,
               "candidate_manifest_sha256": args.candidate_manifest_sha256,
               "candidate_path": str(candidate),
               "preparer_script": {"path": str(Path(__file__).resolve()),
                                   "bytes": Path(__file__).stat().st_size,
                                   "sha256": sha(Path(__file__).resolve())},
               "gate_harness": {"path": "supplemental/pressure_v4_protocol_fixture.py",
                                "sha256": gate_harness["sha256"],
                                "bytes": gate_harness["bytes"]},
               "parent_disk": {"path": str(parent), "bytes": parent.stat().st_size, "sha256": sha(parent)},
               "parent_seal": {"path": str(seal_path), "sha256": sha(seal_path)},
               "parent_guard_receipt": {"path": str(guard_path), "sha256": sha(guard_path)},
               "host_guard": {"path": str(host_guard), "sha256": sha(host_guard)},
               "work_dir": str(work), "output_share": str(output),
               "guest": {"architecture": "x86_64", "accelerator": "tcg,thread=multi",
                         "vcpus": 2, "ram_bytes": 2 * 1024**3, "nic": "none",
                         "docker_memory_bytes": 192 * 1024**2,
                         "helper_rust_allocator_bytes": manifest["limits"]["helper_rust_allocator_bytes"],
                         "helper_address_space_bytes": manifest["limits"]["helper_address_space_bytes"],
                         "worker_fixed_heap_bytes": manifest["limits"]["worker_heap_bytes"],
                         "chunk_bytes": manifest["limits"]["chunk_bytes"],
                         "trace_cap_bytes": 16 * 1024**3,
                         "producer_arena_bytes": 4 * 1024 * 1024,
                         "producer_wait_ms": 100},
               "overlay": {"path": str(overlay), "bytes": overlay.stat().st_size, "sha256": sha(overlay)},
               "seed_iso": {"path": str(iso), "bytes": iso.stat().st_size, "sha256": sha(iso)},
               "qmp_path": qmp, "qemu_wrapper": {"path": str(wrapper), "sha256": sha(wrapper)},
               "launch_script": {"path": str(launch), "sha256": sha(launch)},
               "vm_launched": False, "docker_started": False}
    receipt_raw = (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()
    (work / "preparation-receipt.json").write_bytes(receipt_raw)
    (tools / "preparation-receipt.json").write_bytes(receipt_raw)
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
