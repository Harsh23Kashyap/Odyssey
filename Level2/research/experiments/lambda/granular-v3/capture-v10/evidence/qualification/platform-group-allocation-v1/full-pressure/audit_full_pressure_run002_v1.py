#!/usr/bin/env python3
"""Independent raw-archive audit with truststore validation and guest-to-host PID mapping for the current schema-2 component candidate.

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
import ssl
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "python"))
BASE = Path(__file__).resolve().parent
RELATIVE_BASE = BASE.relative_to(ROOT)
CANDIDATE = None
CANDIDATE_ROOT = None
STRICT_VERIFIER = None
EXPECTED_FREEZE = None
PINNED_FREEZE = "8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3"
PINNED_BUILD = "058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976"
EXPECTED_BUILD = None
EXPECTED_CANDIDATE = None
EXPECTED_RAW_ARCHIVE = None
EXPECTED_ORIGINAL_FAILURE = None
EXPECTED_HELPER = None
EXPECTED_HELPER_BYTES = None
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
    path = CANDIDATE_ROOT / relative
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



def verify_full_truststore_payload(payload, verifier, expected_container_image):
    """Verify archived default CA bytes, mock append, strict TLS and helper inheritance."""
    try:
        metadata = verifier.json_member(payload, "pressure-overlap/truststore-metadata.json")
        inherited = verifier.json_member(payload, "pressure-overlap/helper-inherited-environment.json")
        fixture_report = verifier.json_member(payload, "pressure-overlap/report.json")
        default_ca = payload["pressure-overlap/default-ca-certificates.crt"]
        mock_pem = payload["pressure-overlap/public-certificate.pem"]
        combined = payload["pressure-overlap/combined-truststore.pem"]
        image_inspect = json.loads(payload["container-image-inspect.json"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return False, {"reason": "missing_or_invalid_truststore_archive_evidence", "error": str(exc)}
    marker = b"-----BEGIN CERTIFICATE-----"
    try:
        mock_der = ssl.PEM_cert_to_DER_cert(mock_pem.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        return False, {"reason": "mock_certificate_pem_invalid", "error": str(exc)}
    expected_combined = default_ca.rstrip() + b"\n" + mock_pem.lstrip()
    checks = {
        "default_ca_source_path": metadata.get("default_ca_bundle_source_path") == "/etc/ssl/certs/ca-certificates.crt",
        "default_ca_exact_archived_bytes": metadata.get("default_ca_bundle_archived_path") == "/output/pressure-overlap/default-ca-certificates.crt",
        "default_ca_size_sha_count": (metadata.get("default_ca_bundle_bytes") == len(default_ca)
            and metadata.get("default_ca_bundle_sha256") == sha_bytes(default_ca)
            and metadata.get("default_ca_certificate_count") == default_ca.count(marker)
            and default_ca.count(marker) > 0),
        "mock_cert_size_sha_count": (metadata.get("mock_certificate_bytes") == len(mock_pem)
            and metadata.get("mock_certificate_sha256") == sha_bytes(mock_pem)
            and metadata.get("mock_certificate_count") == 1
            and mock_pem.count(marker) == 1),
        "combined_exact_append_and_hash_count": (combined == expected_combined
            and metadata.get("combined_truststore_path") == "/output/pressure-overlap/combined-truststore.pem"
            and metadata.get("combined_truststore_bytes") == len(combined)
            and metadata.get("combined_truststore_sha256") == sha_bytes(combined)
            and metadata.get("combined_certificate_count") == combined.count(marker)
            and combined.count(marker) == default_ca.count(marker) + 1),
        "pinned_container_identity": (metadata.get("container_image") == expected_container_image
            and fixture_report.get("container_image") == expected_container_image
            and image_inspect.get("Architecture") == "amd64"
            and image_inspect.get("Os") == "linux"
            and any(isinstance(item, str) and item.endswith(expected_container_image.split("@", 1)[1])
                    for item in image_inspect.get("RepoDigests", []))),
        "tls_peer_verified_from_mock_certificate": (metadata.get("tls_verification", "").startswith("required;")
            and metadata.get("verified_tls_peer_certificate_sha256") == sha_bytes(mock_der)),
        "helper_inherited_ssl_cert_file": (inherited.get("verification") == "PASS"
            and inherited.get("ssl_cert_file_expected") == metadata.get("ssl_cert_file_environment_variable")
            and inherited.get("ssl_cert_file_observed") == metadata.get("ssl_cert_file_environment_variable")
            and inherited.get("container_image_expected") == expected_container_image
            and inherited.get("container_image_observed") == expected_container_image),
    }
    return all(checks.values()), {"checks": checks,
        "default_ca_bytes": len(default_ca), "default_ca_sha256": sha_bytes(default_ca),
        "default_ca_certificate_count": default_ca.count(marker),
        "mock_certificate_bytes": len(mock_pem), "mock_certificate_sha256": sha_bytes(mock_pem),
        "combined_truststore_bytes": len(combined), "combined_truststore_sha256": sha_bytes(combined),
        "combined_certificate_count": combined.count(marker), "container_image_inspect": image_inspect}


def main() -> int:
    global CANDIDATE_ROOT, STRICT_VERIFIER, EXPECTED_FREEZE, EXPECTED_BUILD
    global EXPECTED_CANDIDATE, EXPECTED_RAW_ARCHIVE, EXPECTED_ORIGINAL_FAILURE
    global EXPECTED_HELPER, EXPECTED_HELPER_BYTES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--archive-receipt", type=Path, required=True)
    parser.add_argument("--preparation-receipt", type=Path, required=True)
    parser.add_argument("--host-guard-receipt", type=Path, required=True)
    parser.add_argument("--candidate-manifest", type=Path, required=True)
    parser.add_argument("--candidate-manifest-sha256", required=True)
    parser.add_argument("--strict-verification-report", type=Path, required=True)
    parser.add_argument("--strict-verification-report-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error("output must be a new path; preserve prior audit reports")
    for path in (args.archive, args.archive_receipt, args.preparation_receipt,
                 args.host_guard_receipt, args.candidate_manifest, args.strict_verification_report,
                 ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json"):
        regular_file(path)
    candidate_raw = regular_file(args.candidate_manifest)
    if sha_bytes(candidate_raw) != args.candidate_manifest_sha256:
        raise AuditError("candidate manifest SHA-256 mismatch")
    candidate = json.loads(candidate_raw)
    archive_receipt = json.loads(regular_file(args.archive_receipt))
    strict_raw = regular_file(args.strict_verification_report)
    if sha_bytes(strict_raw) != args.strict_verification_report_sha256:
        raise AuditError("strict verification report SHA-256 mismatch")
    strict_report = json.loads(strict_raw)
    EXPECTED_FREEZE = candidate.get("source_freeze_sha256")
    EXPECTED_BUILD = candidate.get("canonical_build_manifest_sha256")
    EXPECTED_CANDIDATE = args.candidate_manifest_sha256
    EXPECTED_RAW_ARCHIVE = archive_receipt.get("archive_sha256")
    EXPECTED_ORIGINAL_FAILURE = args.strict_verification_report_sha256
    if (EXPECTED_FREEZE != PINNED_FREEZE
            or not isinstance(EXPECTED_FREEZE, str) or not re.fullmatch(r"[0-9a-f]{64}", EXPECTED_FREEZE)
            or not isinstance(EXPECTED_BUILD, str) or EXPECTED_BUILD != PINNED_BUILD
            or not re.fullmatch(r"[0-9a-f]{64}", EXPECTED_BUILD)
            or not isinstance(EXPECTED_RAW_ARCHIVE, str) or not re.fullmatch(r"[0-9a-f]{64}", EXPECTED_RAW_ARCHIVE)
            or type(archive_receipt.get("archive_bytes")) is not int
            or args.archive.stat().st_size != archive_receipt["archive_bytes"]
            or sha_file(args.archive) != EXPECTED_RAW_ARCHIVE):
        raise AuditError("raw archive is not bound to its guest receipt")
    if (sha_file(ROOT / "evidence/source/freeze.json") != EXPECTED_FREEZE
            or sha_file(ROOT / "evidence/build/manifest.json") != EXPECTED_BUILD):
        raise AuditError("candidate freeze/build identities are not the current checked-in evidence")
    build = json.loads((ROOT / "evidence/build/manifest.json").read_text())
    if build.get("source_freeze_sha256") != EXPECTED_FREEZE:
        raise AuditError("current build/source-freeze identities differ")
    from campaign import gate_is_current, require_gate
    if not gate_is_current(ROOT, "build"):
        raise AuditError("current build gate is not current")
    gate = require_gate(ROOT, "build")
    gate_receipt = json.loads((ROOT / gate["receipt_path"]).read_text())
    if (gate_receipt.get("status") != "SUCCEEDED" or gate_receipt.get("exit_code") != 0
            or not any(row.get("path") == "evidence/build/manifest.json"
                       and row.get("sha256") == EXPECTED_BUILD
                       for row in gate_receipt.get("outputs", []) if isinstance(row, dict))):
        raise AuditError("current successful build gate does not bind the manifest")
    CANDIDATE_ROOT = args.candidate_manifest.resolve(strict=True).parent
    helper_row = next((row for row in candidate.get("files", [])
                       if isinstance(row, dict) and row.get("path") == "binaries/telemetry-extension"), {})
    EXPECTED_HELPER = helper_row.get("sha256")
    EXPECTED_HELPER_BYTES = helper_row.get("bytes")
    if (not isinstance(EXPECTED_HELPER, str) or not re.fullmatch(r"[0-9a-f]{64}", EXPECTED_HELPER)
            or type(EXPECTED_HELPER_BYTES) is not int):
        raise AuditError("candidate helper identity is absent or invalid")
    STRICT_VERIFIER = CANDIDATE_ROOT / "supplemental/verify_pressure_v4_archive.py"
    _, strict_verifier_row = verify_frozen_candidate_file(candidate, "supplemental/verify_pressure_v4_archive.py")
    fixture_path, _ = verify_frozen_candidate_file(candidate, "supplemental/pressure_v4_protocol_fixture.py")
    sampler_path, _ = verify_frozen_candidate_file(candidate, "supplemental/candidate_process_sampler.py")
    guest_path, _ = verify_frozen_candidate_file(candidate, "supplemental/guest_full_truststore_v1.sh")
    truststore_provenance, _ = verify_frozen_candidate_file(candidate, "supplemental/full-truststore-adaptation-provenance.json")
    fixture_text = fixture_path.read_text(encoding="utf-8")
    sampler_text = sampler_path.read_text(encoding="utf-8")
    guest_text = guest_path.read_text(encoding="utf-8")
    if "time.monotonic_ns()" not in fixture_text or "time.monotonic_ns()" not in sampler_text:
        raise AuditError("fixture and outer sampler do not both use monotonic_ns")
    docker_lines = [line for line in guest_text.splitlines() if "docker run " in line]
    if len(docker_lines) != 1 or any(token == "--time" or token.startswith("--time=") for token in shlex.split(docker_lines[0])):
        raise AuditError("guest Docker recipe changed time namespace behavior")
    provenance = json.loads(truststore_provenance.read_text(encoding="utf-8"))
    expected_container_image = "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"
    if (provenance.get("status") != "PREPARED_NOT_EXECUTED"
            or provenance.get("container_image", {}).get("reference") != expected_container_image
            or f"IMAGE='{expected_container_image}'" not in guest_text
            or 'docker image inspect --format' not in guest_text):
        raise AuditError("candidate truststore recipe provenance does not pin the reviewed container")
    host_guard = json.loads(regular_file(args.host_guard_receipt))
    if (host_guard.get("phase") != "simultaneous-full-truststore-v1-run-002"
            or host_guard.get("status") != "PROCESS_EXITED"
            or host_guard.get("process_exit_code") != 0
            or host_guard.get("process_reaped") is not True):
        raise AuditError("host guard receipt does not prove successful guarded VM process completion")
    if (strict_report.get("archive_integrity", {}).get("archive_sha256") != EXPECTED_RAW_ARCHIVE
            or strict_report.get("archive_integrity", {}).get("archive_bytes") != archive_receipt.get("archive_bytes")
            or strict_report.get("status") not in ("SUPPLEMENTAL_VERIFICATION_FAILED",
                                                    "SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION")):
        raise AuditError("strict verifier report is missing or bound to different raw evidence")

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
    truststore_ok, truststore_detail = verify_full_truststore_payload(
        verifier.read_verified_archive(args.archive, EXPECTED_RAW_ARCHIVE, archive_receipt["archive_bytes"])[0],
        verifier, expected_container_image)
    result.setdefault("checks", {})["full_default_truststore_and_helper_inheritance"] = truststore_ok
    result.setdefault("notes", {})["full_default_truststore_and_helper_inheritance"] = truststore_detail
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
            "guest_recipe_source": "supplemental/guest_full_truststore_v1.sh",
            "guest_recipe_source_sha256": sha_file(guest_path),
            "interpretation": "Both monotonic_ns readings are taken on the same Linux VM kernel. The frozen Docker invocation does not request a separate time namespace, so this is a same-kernel monotonic comparison, not a cross-machine clock comparison.",
        },
        "strict_verification_report_path": str(args.strict_verification_report.relative_to(ROOT)),
        "strict_verification_report_sha256": EXPECTED_ORIGINAL_FAILURE,
        "candidate_manifest_sha256": EXPECTED_CANDIDATE,
        "source_freeze_sha256": EXPECTED_FREEZE,
        "build_manifest_sha256": EXPECTED_BUILD,
        "archive_sha256": EXPECTED_RAW_ARCHIVE,
        "truststore_provenance_sha256": sha_file(truststore_provenance),
        "host_guard_receipt_sha256": sha_file(args.host_guard_receipt),
        "host_guard_status": host_guard["status"],
    }
    all_checks_pass = bool(result.get("checks")) and all(result["checks"].values())
    result["status"] = ("SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION"
                         if all_checks_pass and mapping_record.get("status") == "MAPPED_UNIQUE_OUTER_PROCESS"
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
