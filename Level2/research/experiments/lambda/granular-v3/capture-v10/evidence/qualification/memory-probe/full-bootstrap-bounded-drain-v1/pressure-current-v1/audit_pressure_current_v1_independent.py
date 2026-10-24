#!/usr/bin/env python3
"""Independent raw-archive audit with explicit guest-to-host PID mapping.

The frozen candidate verifier compares a container-local PID identity directly
to outer-VM /proc data. This auditor preserves its checks and corrects only that
coordinate translation. It never upgrades the result beyond supplemental local
pressure-overlap evidence or campaign admission.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import sys

ROOT = Path(__file__).resolve().parents[5]
BASE = ROOT / "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1"
RELATIVE_BASE = Path("evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/pressure-current-v1")
CANDIDATE = BASE / "candidate-001/candidate-manifest.json"
STRICT_VERIFIER = BASE / "candidate-001/supplemental/verify_pressure_v4_archive.py"
EXPECTED_FREEZE = "a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1"
EXPECTED_BUILD = "b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da"
EXPECTED_CANDIDATE = "fc6f6dea65aff26386c99fa2021eccbb234aa6b6f70e568bb35f0d21e08a68ae"
EXPECTED_RAW_ARCHIVE = "de6db92f058828d7a01d579750a2d6e966d20b401f10382ac9be75e3d775f3b9"
EXPECTED_ORIGINAL_FAILURE = "0651af99b97a3ac28b0ac151ac861b4c10d425a5a8f9e7405ee7884bbbc13f93"
EXPECTED_HELPER = "420612739ee0c0aa3234d5c0128a84f4ed59dee15ae0b42db2af6609849bf263"
EXPECTED_HELPER_BYTES = 14_480_808
MIN_OVERLAP_SAMPLES = 3


class AuditError(ValueError):
    pass


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def regular_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise AuditError(f"EXPECTED_NON_SYMLINK_REGULAR_FILE:{path}")
    return path.read_bytes()


def load_verifier():
    spec = importlib.util.spec_from_file_location("pressure_v4_strict_verifier", STRICT_VERIFIER)
    if spec is None or spec.loader is None:
        raise AuditError("STRICT_VERIFIER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_frozen_candidate_file(candidate, relative):
    rows = {row.get("path"): row for row in candidate.get("files", [])
            if isinstance(row, dict) and isinstance(row.get("path"), str)}
    row = rows.get(relative)
    path = BASE / "candidate-001" / relative
    if (not isinstance(row, dict) or path.is_symlink() or not path.is_file()
            or path.stat().st_size != row.get("bytes") or sha_file(path) != row.get("sha256")):
        raise AuditError(f"candidate file differs from pinned manifest: {relative}")
    return path, row


def parse_nspid(value):
    if not isinstance(value, str):
        return None
    parts = value.split()
    if not parts or any(not part.isdigit() or int(part) <= 0 for part in parts):
        return None
    return tuple(map(int, parts))


def parse_vmsize(process):
    status = process.get("status_values")
    value = status.get("VmSize") if isinstance(status, dict) else None
    if not isinstance(value, str):
        return None
    parts = value.split()
    if len(parts) < 2 or not parts[0].isdigit() or parts[1] != "kB":
        return None
    return int(parts[0])


def derive_host_identity(rows, guest_identity, helper_sha256, helper_bytes,
                         overlap_monotonic_ns, max_vm_kib=40 * 1024):
    """Resolve the guest PID to one stable outer PID/NSpid tuple.

    A candidate row is selected by the PID leaf in NSpid. Every row with that
    leaf must describe the same host process, start time, executable and bytes;
    all must remain within the AS cap. At least three independent sampler rows
    must overlap the runtime's held-PUT interval. PID reuse or ambiguity fails.
    """
    guest_pid = guest_identity.get("namespace_pid") if isinstance(guest_identity, dict) else None
    guest_start = guest_identity.get("start_ticks") if isinstance(guest_identity, dict) else None
    guest_path = guest_identity.get("exe") if isinstance(guest_identity, dict) else None
    guest_hierarchy = guest_identity.get("nspid_hierarchy") if isinstance(guest_identity, dict) else None
    if (type(guest_pid) is not int or guest_pid <= 0
            or type(guest_start) is not int or guest_start <= 0
            or guest_path != "/opt/granular-telemetry/telemetry-extension"
            or guest_identity.get("host_pid") != guest_pid
            or guest_hierarchy != [guest_pid]
            or helper_sha256 != EXPECTED_HELPER or helper_bytes != EXPECTED_HELPER_BYTES):
        return None, {"status": "FAIL", "reason": "invalid_guest_identity_or_expected_helper"}
    if (not isinstance(overlap_monotonic_ns, list) or len(overlap_monotonic_ns) < 3
            or any(type(value) is not int or value <= 0 for value in overlap_monotonic_ns)):
        return None, {"status": "FAIL", "reason": "missing_or_invalid_held_put_sample_window"}

    low, high = min(overlap_monotonic_ns), max(overlap_monotonic_ns)
    candidates = []
    malformed_leaf_rows = 0
    for entry in rows:
        process = entry.get("helper") if isinstance(entry, dict) else None
        if not isinstance(process, dict):
            continue
        nspid = parse_nspid(process.get("nspid"))
        # A malformed namespace chain cannot be associated with the target PID.
        if nspid is not None and nspid[-1] == guest_pid:
            candidates.append((entry, process, nspid))
        elif process.get("nspid") and isinstance(process.get("nspid"), str):
            tokens = process["nspid"].split()
            if tokens and tokens[-1] == str(guest_pid):
                malformed_leaf_rows += 1
    if not candidates or malformed_leaf_rows:
        return None, {"status": "FAIL", "reason": "missing_or_malformed_target_pid_rows",
                      "candidate_rows": len(candidates), "malformed_leaf_rows": malformed_leaf_rows}

    identities = set()
    overlap_samples = set()
    maps_rows = 0
    max_seen_vm_kib = 0
    errors = []
    for entry, process, nspid in candidates:
        pid = process.get("pid")
        start = process.get("start_ticks")
        identity = (pid, start, nspid, process.get("exe"), process.get("exe_sha256"),
                    process.get("exe_hash_bytes"))
        identities.add(identity)
        if (type(pid) is not int or pid <= 0 or nspid[0] != pid
                or type(start) is not int or start != guest_start
                or nspid[-1] != guest_pid):
            errors.append("host_identity_or_guest_start_tick_mismatch")
        if (process.get("exe") != guest_path
                or process.get("exe_sha256") != helper_sha256
                or process.get("exe_sha256_matches_expected") is not True
                or process.get("exe_hash_bytes") != helper_bytes
                or process.get("exe_hash_error") is not None):
            errors.append("live_executable_identity_mismatch")
        vm_kib = parse_vmsize(process)
        if vm_kib is None or vm_kib > max_vm_kib:
            errors.append("missing_or_over_cap_vmsize")
        else:
            max_seen_vm_kib = max(max_seen_vm_kib, vm_kib)
        sample_clock = entry.get("monotonic_ns") if isinstance(entry, dict) else None
        sample_id = entry.get("sample") if isinstance(entry, dict) else None
        if (type(sample_clock) is int and low <= sample_clock <= high
                and type(sample_id) is int and sample_id >= 0):
            overlap_samples.add(sample_id)
        snapshot = process.get("maps_snapshot")
        if isinstance(snapshot, dict):
            maps_rows += 1

    if len(identities) != 1:
        errors.append("ambiguous_or_reused_namespace_pid")
    if len(overlap_samples) < MIN_OVERLAP_SAMPLES:
        errors.append("too_few_outer_sampler_rows_during_held_put")
    if maps_rows == 0:
        errors.append("no_maps_snapshot_for_target")
    if errors:
        return None, {
            "status": "FAIL", "reason": ";".join(sorted(set(errors)),),
            "candidate_rows": len(candidates), "unique_outer_identity_count": len(identities),
            "overlap_sample_count": len(overlap_samples), "maps_snapshot_rows": maps_rows,
            "max_vmsize_kib": max_seen_vm_kib or None,
        }
    pid, start, nspid, exe, exe_hash, exe_bytes = next(iter(identities))
    mapped = {
        "namespace_pid": guest_pid,
        "host_pid": pid,
        "start_ticks": start,
        "nspid_hierarchy": list(nspid),
        "exe": exe,
    }
    return mapped, {
        "status": "MAPPED_UNIQUE_OUTER_PROCESS",
        "guest_runtime_identity": guest_identity,
        "outer_sampler_identity": mapped,
        "outer_exe_sha256": exe_hash,
        "outer_exe_bytes": exe_bytes,
        "target_leaf_pid_rows": len(candidates),
        "unique_outer_identity_count": 1,
        "distinct_outer_samples_during_held_put": len(overlap_samples),
        "held_put_sample_clock_min_ns": low,
        "held_put_sample_clock_max_ns": high,
        "maps_snapshot_rows": maps_rows,
        "max_vmsize_kib": max_seen_vm_kib,
        "max_vmsize_cap_kib": max_vm_kib,
        "pid_reuse_or_ambiguity": False,
    }


def main() -> int:
    default_archive = Path("/tmp/edinburgh-qual/pressure-current-v1/run001-output/pressure-current-v1-run-001-73e495ad-b024-4e07-be82-1b8d3eef94dc.tar.gz")
    default_receipt = default_archive.with_name(default_archive.name.removesuffix(".tar.gz") + ".receipt.json")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=default_archive)
    parser.add_argument("--archive-receipt", type=Path, default=default_receipt)
    parser.add_argument("--preparation-receipt", type=Path, default=Path("/tmp/edinburgh-qual/pressure-current-v1/run001/vm/preparation-receipt.json"))
    parser.add_argument("--host-guard-receipt", type=Path, default=Path("/tmp/edinburgh-qual/pressure-current-v1/run001/vm/host-guard-simultaneous-pressure-current-v1-run-001.json"))
    parser.add_argument("--candidate-manifest", type=Path, default=CANDIDATE)
    parser.add_argument("--original-failure-report", type=Path, default=BASE / "verification-run001.json")
    parser.add_argument("--output", type=Path, default=BASE / "independent-audit-run001-v1.json")
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("output must be a new path; preserve prior audit reports")

    for path, expected, label in [
        (args.archive, EXPECTED_RAW_ARCHIVE, "raw archive"),
        (args.candidate_manifest, EXPECTED_CANDIDATE, "candidate manifest"),
        (args.original_failure_report, EXPECTED_ORIGINAL_FAILURE, "original strict failure report"),
        (ROOT / "evidence/source/freeze.json", EXPECTED_FREEZE, "source freeze"),
        (ROOT / "evidence/build/manifest.json", EXPECTED_BUILD, "build manifest"),
    ]:
        regular_file(path)
        if sha_file(path) != expected:
            raise AuditError(f"{label} SHA-256 mismatch")
    candidate = json.loads(args.candidate_manifest.read_text())
    build = json.loads((ROOT / "evidence/build/manifest.json").read_text())
    if (candidate.get("source_freeze_sha256") != EXPECTED_FREEZE
            or candidate.get("canonical_build_manifest_sha256") != EXPECTED_BUILD
            or build.get("source_freeze_sha256") != EXPECTED_FREEZE):
        raise AuditError("candidate/build/source-freeze identities are not one current build")
    helper_row = next((row for row in candidate.get("files", [])
                       if row.get("path") == "binaries/telemetry-extension"), {})
    if helper_row.get("sha256") != EXPECTED_HELPER or helper_row.get("bytes") != EXPECTED_HELPER_BYTES:
        raise AuditError("candidate helper identity differs from pinned package review")

    # Bind the verifier bytes to the immutable candidate manifest before importing
    # any of its code. Also bind both clock-producing sources and the guest
    # launcher recipe used to run them.
    _, strict_verifier_row = verify_frozen_candidate_file(
        candidate, "supplemental/verify_pressure_v4_archive.py")
    if STRICT_VERIFIER != BASE / "candidate-001" / "supplemental/verify_pressure_v4_archive.py":
        raise AuditError("strict verifier import path differs from candidate manifest path")
    fixture_path, _ = verify_frozen_candidate_file(
        candidate, "supplemental/pressure_v4_protocol_fixture.py")
    sampler_path, _ = verify_frozen_candidate_file(
        candidate, "supplemental/candidate_process_sampler.py")
    guest_path, _ = verify_frozen_candidate_file(
        candidate, "supplemental/guest_pressure_current_v1.sh")
    fixture_text = fixture_path.read_text(encoding="utf-8")
    sampler_text = sampler_path.read_text(encoding="utf-8")
    guest_text = guest_path.read_text(encoding="utf-8")
    if "time.monotonic_ns()" not in fixture_text or "time.monotonic_ns()" not in sampler_text:
        raise AuditError("guest fixture and outer sampler do not both use monotonic_ns")
    docker_lines = [line for line in guest_text.splitlines() if "docker run " in line]
    if len(docker_lines) != 1 or any(token == "--time" or token.startswith("--time=") for token in shlex.split(docker_lines[0])):
        raise AuditError("guest Docker recipe changed time namespace behavior")

    host_guard = json.loads(regular_file(args.host_guard_receipt))
    if (host_guard.get("phase") != "simultaneous-pressure-current-v1-run-001"
            or host_guard.get("status") != "PROCESS_EXITED"
            or host_guard.get("process_exit_code") != 0
            or host_guard.get("process_reaped") is not True):
        raise AuditError("host guard receipt does not prove successful guarded VM process completion")

    original_failure = json.loads(args.original_failure_report.read_text())
    if (original_failure.get("status") != "SUPPLEMENTAL_VERIFICATION_FAILED"
            or original_failure.get("archive_integrity", {}).get("archive_sha256") != EXPECTED_RAW_ARCHIVE):
        raise AuditError("original strict failure is absent or not bound to this exact raw archive")

    verifier = load_verifier()
    old_validate = verifier.validate_helper_process_rows
    old_maps = verifier._verify_maps_files
    mapping_record = {}

    def map_from_rows(rows, guest_identity, helper_sha256, helper_bytes):
        first, detail = verifier.read_verified_archive(
            args.archive, json.loads(args.archive_receipt.read_text()).get("archive_sha256"),
            json.loads(args.archive_receipt.read_text()).get("archive_bytes"))
        report = verifier.json_member(first, "pressure-overlap/report.json")
        overlap = report.get("simultaneous_pressure_overlap") or {}
        window = [sample.get("monotonic_ns") for sample in overlap.get("helper_vm_samples_during_held_put", [])
                  if isinstance(sample, dict)]
        mapped, proof = derive_host_identity(rows, guest_identity, helper_sha256, helper_bytes, window)
        if mapped is not None:
            mapping_record.update(proof)
        return mapped, proof

    def mapped_validate(rows, guest_identity, expected_exe_sha256, expected_exe_bytes,
                        max_vm_kib=verifier.MAX_HELPER_VM_KIB,
                        expected_exe=verifier.HELPER_EXE):
        mapped, proof = map_from_rows(rows, guest_identity, expected_exe_sha256, expected_exe_bytes)
        if mapped is None:
            return False, {"reason": proof.get("reason", "guest_to_host_identity_mapping_failed"),
                           "mapping": proof}
        if mapped.get("exe") != expected_exe:
            return False, {"reason": "mapped_executable_path_mismatch", "mapping": proof}
        ok, details = old_validate(rows, mapped, expected_exe_sha256, expected_exe_bytes,
                                   max_vm_kib=max_vm_kib, expected_exe=expected_exe)
        details["guest_to_host_mapping"] = proof
        return ok, details

    def mapped_maps(payload, rows, guest_identity, expected_exe_sha256, expected_exe_bytes):
        mapped, proof = map_from_rows(rows, guest_identity, expected_exe_sha256, expected_exe_bytes)
        if mapped is None:
            mapping_record.update(proof)
            return False
        mapping_record.update(proof)
        return old_maps(payload, rows, mapped, expected_exe_sha256, expected_exe_bytes)

    verifier.validate_helper_process_rows = mapped_validate
    verifier._verify_maps_files = mapped_maps
    result = verifier.verify(args.archive, args.archive_receipt, args.preparation_receipt,
                             args.candidate_manifest)
    result["identity_mapping"] = mapping_record
    result["independent_audit"] = {
        "method": "Strict candidate verifier with guest-to-outer-VM PID/NSpid coordinate translation only",
        "strict_verifier_path": str(STRICT_VERIFIER.relative_to(ROOT)),
        "strict_verifier_sha256": sha_file(STRICT_VERIFIER),
        "strict_verifier_manifest_sha256": strict_verifier_row["sha256"],
        "monotonic_clock_basis": {
            "fixture_source": "supplemental/pressure_v4_protocol_fixture.py",
            "fixture_source_sha256": sha_file(fixture_path),
            "outer_sampler_source": "supplemental/candidate_process_sampler.py",
            "outer_sampler_source_sha256": sha_file(sampler_path),
            "guest_recipe_source": "supplemental/guest_pressure_current_v1.sh",
            "guest_recipe_source_sha256": sha_file(guest_path),
            "interpretation": "Both monotonic_ns readings are taken on the same Linux VM kernel. The frozen Docker invocation does not request a separate time namespace, so this is a same-kernel monotonic comparison, not a cross-machine clock comparison.",
        },
        "original_failed_report_path": str(args.original_failure_report.relative_to(ROOT)),
        "original_failed_report_sha256": EXPECTED_ORIGINAL_FAILURE,
        "candidate_manifest_sha256": EXPECTED_CANDIDATE,
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_BUILD,
        "archive_sha256": EXPECTED_RAW_ARCHIVE,
        "host_guard_receipt_sha256": sha_file(args.host_guard_receipt),
        "host_guard_status": host_guard["status"],
    }
    result["status"] = ("SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
                         if result.get("narrow_pass") and mapping_record.get("status") == "MAPPED_UNIQUE_OUTER_PROCESS"
                         else "SUPPLEMENTAL_VERIFICATION_FAILED")
    result["narrow_pass"] = result["status"] == "SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
    result["admission_eligible"] = False
    result["combined_64_mib_qualified"] = False
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, indent=2, sort_keys=True)
        output.write("\n")
    print(json.dumps({"status": result["status"], "narrow_pass": result["narrow_pass"],
                      "failed_checks": [key for key, passed in result.get("checks", {}).items() if not passed],
                      "identity_mapping": mapping_record,
                      "output": str(args.output)}, sort_keys=True))
    return 0 if result["narrow_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
