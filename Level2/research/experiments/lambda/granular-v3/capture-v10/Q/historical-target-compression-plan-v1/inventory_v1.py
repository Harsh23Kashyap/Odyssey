"""Read-only inventory of historical ELF aliases and compiler target outputs."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess

ROOTS = [
    "crates/granular-trace/target",
    "crates/telemetry-fixed-heap/target",
    "crates/telemetry-shared-ring/target",
    "evidence/qualification/bounded-async-chunk-commit-v1/crate-test-run002/target",
    "evidence/qualification/bounded-async-chunk-commit-v1/linux-test-elf-run001/target",
    "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1/probe/target",
    "evidence/qualification/memory-probe/simultaneous-pressure-x86-v1/probe/target",
    "evidence/qualification/memory-probe/simultaneous-pressure-x86-v5/probe/target",
    "evidence/qualification/platform-group-allocation-v1/al2023-analysis/warm20-diagnostic-build-001/target",
    "evidence/qualification/platform-group-allocation-v1/checksum-requalification-v1/pressure-probe-source-006/target",
    "evidence/qualification/remote-trace-session-lifecycle-candidate-v1/native-helper-test-harness-v1/crates/granular-trace/target",
    "evidence/qualification/remote-trace-session-lifecycle-candidate-v1/native-helper-test-harness-v1/crates/telemetry-fixed-heap/target",
    "evidence/qualification/remote-trace-session-lifecycle-candidate-v1/native-helper-test-harness-v1/crates/telemetry-shared-ring/target",
    "evidence/qualification/repaired-instrument-warm-protocol-v1/build-input-current-v1/target",
    "evidence/qualification/repaired-instrument-warm-protocol-v2/build-input-v2/target",
]
ELFS = [
    "evidence/build/artifacts/49d0034d624da176c077b4a115f920286d2fed12fc421443c6b04624279dae6a/lambda/bootstrap/bootstrap",
    "evidence/build/artifacts/0112c6d3b98e886f74629788a92294096b0b4b4fe8c96753b398d627c58362da/lambda/bootstrap/bootstrap",
]


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def identity(path: Path) -> dict:
    st = path.stat(follow_symlinks=False)
    return {
        "path": str(path),
        "bytes": st.st_size,
        "allocated_bytes": st.st_blocks * 512,
        "mode": st.st_mode & 0o7777,
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "nlink": st.st_nlink,
        "flags": getattr(st, "st_flags", None),
        "sha256": digest(path),
    }


def main() -> None:
    print("ELF_IDENTITIES")
    for raw in ELFS:
        p = Path(raw)
        print(json.dumps(identity(p), sort_keys=True))

    ps = subprocess.run(["/bin/ps", "-axo", "pid,command"], check=True, capture_output=True, text=True).stdout
    matches = [line for line in ps.splitlines() if any(x in line.lower() for x in ("cargo", "rustc", "zig", "cmake", "make -j"))]
    print("COMPILER_PROCESS_MATCHES", json.dumps(matches))

    rows = []
    root_checks = []
    for raw_root in ROOTS:
        root = Path(raw_root)
        if not root.is_dir():
            continue
        lsof = subprocess.run(["/usr/sbin/lsof", "+D", str(root)], capture_output=True, text=True, timeout=30)
        root_checks.append({"path": str(root), "lsof_rc": lsof.returncode, "open_rows": max(0, len(lsof.stdout.splitlines()) - 1), "stderr": lsof.stderr[:160]})
        for directory, names, files in os.walk(root, followlinks=False):
            names[:] = [name for name in names if not (Path(directory) / name).is_symlink()]
            for name in files:
                path = Path(directory) / name
                try:
                    st = path.stat(follow_symlinks=False)
                    if not stat.S_ISREG(st.st_mode) or st.st_size < 2 * 1024 * 1024 or st.st_nlink != 1:
                        continue
                    row = identity(path)
                    row["root"] = raw_root
                    rows.append(row)
                except OSError:
                    continue
    print("TARGET_ROOT_LSOF", json.dumps(root_checks, sort_keys=True))
    print("TARGET_FILES_GE_2M_NLINK1", len(rows))
    for row in sorted(rows, key=lambda item: item["allocated_bytes"], reverse=True)[:40]:
        print(json.dumps(row, sort_keys=True))


if __name__ == "__main__":
    main()
