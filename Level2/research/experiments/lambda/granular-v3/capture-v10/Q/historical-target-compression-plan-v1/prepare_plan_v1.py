"""Prepare a read-only APFS compression plan for two old ELF aliases and target caches."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

CAP = Path(__file__).resolve().parents[2]
OUT = CAP / "Q/historical-target-compression-plan-v1/plan-v1.json"
COMPRESSION_FLAG = 32
MINIMUM_BYTES = 2 * 1024 * 1024
MAX_TARGET_FILES = 30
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
ELF_PATHS = [
    "evidence/build/artifacts/49d0034d624da176c077b4a115f920286d2fed12fc421443c6b04624279dae6a/lambda/bootstrap/bootstrap",
    "evidence/build/artifacts/0112c6d3b98e886f74629788a92294096b0b4b4fe8c96753b398d627c58362da/lambda/bootstrap/bootstrap",
]
ELF_MANIFESTS = [
    "evidence/build/history/manifest.json.303aabd83a9d49d94f000172aed7c258b5c15129d539815b63f5b94940b2a806.json",
    "evidence/build/history/manifest.json.d69bf9bafb3a59fde6a752cf617dd0e86362dd2dacee80309f5846e9d574c8b1.json",
]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def xattrs(path: Path) -> dict[str, str]:
    names = subprocess.run(["/usr/bin/xattr", str(path)], capture_output=True, text=True, timeout=20, check=True).stdout.splitlines()
    return {
        name: hashlib.sha256(subprocess.run(["/usr/bin/xattr", "-p", name, str(path)], capture_output=True, timeout=20, check=True).stdout).hexdigest()
        for name in sorted(names)
    }


def row(path: Path, root: str | None = None) -> dict:
    st = path.stat(follow_symlinks=False)
    value = {
        "path": path.relative_to(CAP).as_posix(),
        "logical_bytes": st.st_size,
        "allocated_bytes": st.st_blocks * 512,
        "sha256": sha(path),
        "mode": st.st_mode & 0o7777,
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "nlink": st.st_nlink,
        "inode": st.st_ino,
        "flags": getattr(st, "st_flags", None),
        "xattr_sha256": xattrs(path),
    }
    if root is not None:
        value["generated_target_root"] = root
    return value


def lsof(path: Path, directory: bool = False) -> dict:
    argv = ["/usr/sbin/lsof", "+D", str(path)] if directory else ["/usr/sbin/lsof", "--", str(path.resolve())]
    result = subprocess.run(argv, capture_output=True, text=True, timeout=45)
    return {"path": str(path.relative_to(CAP)), "returncode": result.returncode, "open_rows": max(0, len(result.stdout.splitlines()) - (1 if directory else 0)), "stderr": result.stderr[:200]}


def main() -> None:
    if OUT.exists() or OUT.is_symlink():
        raise SystemExit(f"PLAN_ALREADY_EXISTS: {OUT}")

    ps = subprocess.run(["/bin/ps", "-axo", "pid,command"], capture_output=True, text=True, check=True).stdout
    process_matches = [line for line in ps.splitlines() if any(token in line.lower() for token in ("cargo", "rustc", "zig", "cmake", "make -j"))]

    root_checks = []
    cache_rows = []
    for root_rel in ROOTS:
        root = CAP / root_rel
        if not root.is_dir() or root.is_symlink():
            continue
        root_checks.append(lsof(root, directory=True))
        for directory, names, files in os.walk(root, followlinks=False):
            names[:] = [name for name in names if not (Path(directory) / name).is_symlink()]
            for name in files:
                path = Path(directory) / name
                try:
                    st = path.stat(follow_symlinks=False)
                    if (not stat.S_ISREG(st.st_mode) or st.st_size < MINIMUM_BYTES or st.st_nlink != 1
                            or getattr(st, "st_flags", 0) & COMPRESSION_FLAG):
                        continue
                    cache_rows.append(row(path, root_rel))
                except OSError:
                    continue
    cache_rows.sort(key=lambda item: item["allocated_bytes"], reverse=True)
    cache_rows = cache_rows[:MAX_TARGET_FILES]

    elf_rows = [row(CAP / path) for path in ELF_PATHS]
    elf_path_checks = [lsof(CAP / path) for path in ELF_PATHS]
    manifest_refs = []
    for rel in ELF_MANIFESTS:
        path = CAP / rel
        raw = path.read_bytes()
        document = json.loads(raw)
        manifest_refs.append({
            "path": rel,
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "source_freeze_sha256": document.get("source_freeze_sha256"),
            "bootstrap_sha256": document.get("bootstrap_sha256"),
            "bootstrap_path": document.get("lambda_dir", "") + "/bootstrap/bootstrap",
        })

    if len(elf_rows) != 2 or len({(item["inode"], item["nlink"], item["sha256"]) for item in elf_rows}) != 1:
        raise SystemExit("ELF_PAIR_IDENTITY_OR_HARDLINK_MISMATCH")
    if not 1 <= len(cache_rows) <= MAX_TARGET_FILES:
        raise SystemExit(f"UNEXPECTED_TARGET_FILE_COUNT_{len(cache_rows)}")

    doc = {
        "schema": "historical-elf-and-generated-target-transparent-compression-plan-v1",
        "status": "READ_ONLY_CANDIDATE_PLAN_NOT_APPLIED",
        "scope": {
            "historical_elf_hardlink_group_count": 1,
            "historical_elf_paths": ELF_PATHS,
            "generated_target_roots_scanned": [x["path"] for x in root_checks],
            "generated_target_roots_eligible": len(root_checks),
            "target_files_selected": len(cache_rows),
            "target_file_minimum_bytes": MINIMUM_BYTES,
            "target_file_limit": MAX_TARGET_FILES,
            "excluded_target_named_source_roots": [
                "evidence/qualification/output-only-deployment-v2/source-candidates/archived-r3/vendor/registry-vendored/cc-1.4.5/src/target",
                "evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/vendor/registry-vendored/cc-1.4.5/src/target",
                "tools/zig/0.14.1/ziglang/lib/std/target",
                "vendor/registry-vendored/cc-1.4.5/src/target",
            ],
        },
        "historical_build_manifest_refs": manifest_refs,
        "historical_elf_hardlink_group": {
            "path_rows": elf_rows,
            "expected_shared_inode": elf_rows[0]["inode"],
            "expected_nlink": 2,
            "unique_logical_bytes": elf_rows[0]["logical_bytes"],
            "operation_constraint": "MUST_PROCESS_AS_ONE_GROUP_AND_PRESERVE_BOTH_PATHS_AS_ONE_HARDLINK_INODE; SINGLE_PATH_REPLACEMENT_IS_REFUSED",
            "lsof_checks": elf_path_checks,
        },
        "generated_target_files": cache_rows,
        "generated_target_lsof_checks": root_checks,
        "compiler_process_matches": process_matches,
        "estimated_logical_bytes": elf_rows[0]["logical_bytes"] + sum(item["logical_bytes"] for item in cache_rows),
        "estimated_allocated_bytes": elf_rows[0]["allocated_bytes"] + sum(item["allocated_bytes"] for item in cache_rows),
        "decision": {
            "transparent_compression_only": True,
            "logical_bytes_or_hashes_changed": False,
            "deletion_performed": False,
            "cloud_calls": False,
            "queries_or_dispatch": False,
            "source_or_gate_changes": False,
            "current_native_five_artifacts_touched": False,
            "reserve_access": False,
            "root_review_required_before_any_compression": True,
            "hardlink_group_helper_required_before_elf_pair_compression": True,
        },
    }
    raw = (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(raw)
    print(json.dumps({"path": str(OUT.relative_to(CAP)), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "target_files": len(cache_rows), "target_allocated_bytes": sum(r["allocated_bytes"] for r in cache_rows), "elf_unique_allocated_bytes": elf_rows[0]["allocated_bytes"], "process_matches": len(process_matches), "lsof_roots": len(root_checks), "lsof_elf_paths": len(elf_path_checks)}, sort_keys=True))


if __name__ == "__main__":
    main()
