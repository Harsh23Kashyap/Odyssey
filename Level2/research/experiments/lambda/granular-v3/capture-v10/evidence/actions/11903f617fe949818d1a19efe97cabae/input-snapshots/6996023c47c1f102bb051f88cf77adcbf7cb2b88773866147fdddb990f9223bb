"""Run isolated telemetry foundations on native Linux without AWS access.

This qualifies the supplied binary and fixture, not a production memory policy.
All source and binary bytes used by the fixture are copied before execution.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone


IMAGE = "python@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258"
ROOT = Path(__file__).resolve().parents[1]


def utc():
    return datetime.now(timezone.utc).isoformat()


def identity(path):
    return {"bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("heap", "ring", "target"), required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    crate_name = "telemetry-fixed-heap" if args.kind == "heap" else "telemetry-shared-ring"
    crate = ROOT if args.kind == "target" else ROOT / "crates" / crate_name
    source = output / "source-snapshot"
    source.mkdir()
    inputs = output / "input"
    inputs.mkdir()
    result = output / "result"
    result.mkdir()
    source_index = {}
    source_paths = ([crate / name for name in ("Cargo.toml", "Cargo.lock", "src/resources.rs",
                    "src/resources/target_process.rs", "src/bin/target_process_probe.rs")]
                    if args.kind == "target" else sorted(crate.rglob("*")))
    for path in source_paths:
        relative = path.relative_to(crate)
        if not path.is_file() or "target" in relative.parts:
            continue
        if relative.parts[0] != "src" and str(relative) not in ("Cargo.toml", "Cargo.lock", "README.md"):
            continue
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        source_index[str(relative)] = identity(target)
    binary = inputs / {"heap": "heap_qualify", "ring": "ring_qualify", "target": "target-process-probe"}[args.kind]
    shutil.copyfile(args.binary.resolve(strict=True), binary)
    binary.chmod(0o755)
    shutil.copyfile(Path(__file__), inputs / "native_foundation_runner.py")
    if args.kind == "ring":
        shutil.copyfile(ROOT / "python/shared_ring_fixture.py", inputs / "shared_ring_fixture.py")
        inner = ["python3", "/input/shared_ring_fixture.py", "--binary", "/input/ring_qualify",
                 "--source-root", "/sources", "--output", "/output/fixture"]
    elif args.kind == "target":
        shutil.copyfile(ROOT / "python/target_process_fixture.py", inputs / "target_process_fixture.py")
        inner = ["python3", "/input/target_process_fixture.py", "--binary", "/input/target-process-probe",
                 "--output", "/output/fixture"]
    else:
        inner = ["/input/heap_qualify", "--run"]
    container = "edinburgh-telemetry-foundation-" + uuid.uuid4().hex
    command = ["docker", "run", "--name", container, "--rm", "--pull=never", "--platform=linux/arm64", "--network=none", "--read-only",
               "--memory=128m", "--memory-swap=128m", "--cpus=1", "--pids-limit=64",
               "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user", f"{os.getuid()}:{os.getgid()}",
               "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m", "--env", "PYTHONDONTWRITEBYTECODE=1",
               "--mount", f"type=bind,src={inputs},dst=/input,readonly",
               "--mount", f"type=bind,src={source},dst=/sources,readonly",
               "--mount", f"type=bind,src={result},dst=/output", IMAGE, *inner]
    receipt = {"schema": "native-foundation-qualification/v1", "kind": args.kind,
               "started_utc": utc(), "status": "STARTED", "command": command,
               "binary": identity(binary), "source_files": source_index,
               "runner": identity(inputs / "native_foundation_runner.py"),
               "scope": "Isolated foundation; no worker integration or total-memory admission"}
    if args.kind == "ring":
        receipt["fixture"] = identity(inputs / "shared_ring_fixture.py")
    elif args.kind == "target":
        receipt["fixture"] = identity(inputs / "target_process_fixture.py")
    receipt_path = output / "runtime-receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    try:
        with binary.open("rb") as stream:
            header = stream.read(64)
        machine = int.from_bytes(header[18:20], "little") if len(header) >= 20 else None
        receipt["elf_machine"] = machine
        if len(header) < 64 or header[:6] != b"\x7fELF\x02\x01" or machine != 183:
            raise RuntimeError("Native qualification requires a 64-bit little-endian AArch64 ELF binary")
        info = subprocess.run(["docker", "info", "--format", "{{.OSType}}/{{.Architecture}} {{.ServerVersion}}"],
                              capture_output=True, text=True, timeout=20, check=True)
        receipt["docker_engine"] = info.stdout.strip()
        if not info.stdout.startswith("linux/aarch64 "):
            raise RuntimeError("This runner requires native Linux/aarch64 Docker; refusing an emulated claim")
        with (result / "stdout.txt").open("wb") as stdout, (result / "stderr.txt").open("wb") as stderr:
            completed = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=180)
        receipt["exit_code"] = completed.returncode
        receipt["status"] = "PASSED" if completed.returncode == 0 else "FAILED"
    except Exception as error:
        receipt["status"] = "FAILED"
        receipt["error"] = f"{type(error).__name__}: {error}"
    finally:
        # subprocess timeout kills the Docker client, which need not stop its
        # container. Remove only this run's unique container before returning.
        try:
            cleanup = subprocess.run(["docker", "rm", "--force", container],
                                     capture_output=True, text=True, timeout=20)
            receipt["cleanup"] = {"exit_code": cleanup.returncode,
                                  "stdout": cleanup.stdout, "stderr": cleanup.stderr}
            if cleanup.returncode and "No such container" not in cleanup.stderr:
                receipt["status"] = "FAILED"
        except Exception as error:
            receipt["cleanup"] = {"error": f"{type(error).__name__}: {error}"}
            receipt["status"] = "FAILED"
        receipt["ended_utc"] = utc()
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({"status": receipt["status"], "receipt": str(receipt_path)}))
    return 0 if receipt["status"] == "PASSED" else 1


if __name__ == "__main__":
    sys.exit(main())
