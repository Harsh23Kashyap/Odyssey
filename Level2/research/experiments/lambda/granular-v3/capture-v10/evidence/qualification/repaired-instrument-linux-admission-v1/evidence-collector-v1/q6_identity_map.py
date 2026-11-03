"""Build a bounded Q6-to-current-build identity map; no admission decision."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile
import time

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
Q6 = ROOT / "evidence/qualification/repaired-instrument-linux-qualification-v1"
WORK = Q6 / "actual-bootstrap-al2023-run003-work"
OUTPUT = Q6 / "actual-bootstrap-al2023-run003-output"
FIXTURE = Q6 / "actual-bootstrap-al2023-v2"
BUNDLE = Q6 / "actual-bootstrap-al2023-bundle"
BUILD = ROOT / "evidence/build/manifest.json"
MAX_JSON = 4 * 1024 * 1024
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024


def require(ok: bool, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def sha(path: Path, cap: int | None = None) -> str:
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and not path.is_symlink(), "EXPECTED_REGULAR:" + str(path))
    require(cap is None or st.st_size <= cap, "HASH_SIZE_LIMIT:" + str(path))
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    after = path.lstat()
    require((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) ==
            (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "CHANGED_WHILE_HASHING:" + str(path))
    return h.hexdigest()


def json_file(path: Path) -> dict:
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and not path.is_symlink() and 0 < st.st_size <= MAX_JSON,
            "JSON_SIZE_OR_TYPE:" + str(path))
    data = path.read_bytes()
    require(len(data) == st.st_size, "JSON_SHORT_READ:" + str(path))
    value = json.loads(data)
    require(isinstance(value, dict), "JSON_ROOT:" + str(path))
    return value


def artifact_row(name: str, q6_rel: str, current_rel: Path, expected: str,
                 selected_rows: dict, fixture_rows: dict | None = None) -> dict:
    q6_path = BUNDLE / q6_rel
    current_path = ROOT / current_rel
    observed_q6 = sha(q6_path)
    observed_current = sha(current_path)
    q6_row = selected_rows.get(q6_rel, {})
    fixture_rel = {
        "bootstrap": "input/bootstrap",
        "telemetry-extension": "input/telemetry-extension",
        "telemetry-limit-launcher": "input/telemetry-limit-launcher",
    }.get(name)
    fixture_path = FIXTURE / fixture_rel if fixture_rel else None
    fixture_sha = sha(fixture_path) if fixture_path else None
    fixture_row = (fixture_rows or {}).get(fixture_rel, {})
    return {
        "name": name,
        "current_artifact_path": current_rel.as_posix(),
        "current_manifest_sha256": expected,
        "current_observed_sha256": observed_current,
        "q6_bundle_path": q6_path.relative_to(ROOT).as_posix(),
        "q6_bundle_observed_sha256": observed_q6,
        "q6_selected_manifest_sha256": q6_row.get("sha256"),
        "q6_selected_manifest_bytes": q6_row.get("bytes"),
        "q6_selected_manifest_matches_observed": (
            q6_row.get("sha256") == observed_q6 and q6_row.get("bytes") == q6_path.stat().st_size),
        "q6_fixture_path": fixture_path.relative_to(ROOT).as_posix(),
        "q6_fixture_observed_sha256": fixture_sha,
        "q6_fixture_manifest_sha256": fixture_row.get("sha256"),
        "q6_fixture_manifest_matches_observed": (
            fixture_row.get("sha256") == fixture_sha
            and fixture_row.get("bytes") == fixture_path.stat().st_size),
        "current_matches_manifest": observed_current == expected,
        "q6_bundle_matches_current": observed_q6 == observed_current,
        "q6_fixture_matches_current": fixture_sha == observed_current,
        "bytes": current_path.stat().st_size,
    }


def build_map() -> dict:
    build = json_file(BUILD)
    current_manifest_sha = sha(BUILD)
    preparation = json_file(WORK / "preparation-receipt.json")
    fixture_manifest_path = FIXTURE / "preparation-manifest.json"
    fixture_plan_path = FIXTURE / "fixture-plan.json"
    bundle_selected_path = BUNDLE / "selected-files.sha256.json"
    bundle_build_path = BUNDLE / "build-identities/canonical-build-manifest.json"
    fixture_manifest = json_file(fixture_manifest_path)
    fixture_plan = json_file(fixture_plan_path)
    selected_manifest = json_file(bundle_selected_path)
    q6_build = json_file(bundle_build_path)
    repair_manifest_path = Q6 / "actual-bootstrap-al2023-run003-preparer/repair-manifest.json"
    repair_manifest = json_file(repair_manifest_path)
    fixture_rows = {r["path"]: r for r in fixture_manifest["files"]}
    selected_rows = {r["path"]: r for r in selected_manifest["files"]}
    require(sha(fixture_manifest_path) == preparation["fixture_manifest_sha256"],
            "Q6_FIXTURE_MANIFEST_PIN")
    require(sha(fixture_plan_path) == preparation["fixture_plan_sha256"], "Q6_FIXTURE_PLAN_PIN")
    require(sha(bundle_selected_path) == preparation["bundle_manifest_sha256"],
            "Q6_BUNDLE_MANIFEST_PIN")
    require(sha(bundle_build_path) == current_manifest_sha, "Q6_BUILD_MANIFEST_NOT_CURRENT")
    require(q6_build == build, "Q6_CANONICAL_BUILD_MANIFEST_DIFFERENT")
    require(fixture_plan.get("source_freeze_sha256") == build.get("source_freeze_sha256"),
            "Q6_FIXTURE_FREEZE_NOT_CURRENT")
    require(fixture_plan.get("packages", {}).get("build_manifest_identity", {}).get("sha256")
            == current_manifest_sha, "Q6_FIXTURE_BUILD_MANIFEST_NOT_CURRENT")

    lambda_dir = Path(build["lambda_dir"])
    artifacts = [
        artifact_row("bootstrap", "binaries/bootstrap", lambda_dir / "bootstrap/bootstrap",
                     build["bootstrap_sha256"], selected_rows, fixture_rows),
        artifact_row("telemetry-extension", "binaries/telemetry-extension",
                     lambda_dir / "telemetry-extension/bootstrap",
                     build["extension_sha256"], selected_rows, fixture_rows),
        artifact_row("telemetry-limit-launcher", "binaries/telemetry-limit-launcher",
                     lambda_dir.parent / "telemetry-limit-launcher",
                     build["launcher_sha256"], selected_rows, fixture_rows),
    ]
    extracted = fixture_plan.get("packages", {}).get("extracted_members", {})
    for row in artifacts:
        expected = extracted.get(row["name"], {})
        require(expected.get("sha256") == row["current_manifest_sha256"]
                and expected.get("bytes") == row["bytes"], "Q6_PLAN_MEMBER_MISMATCH:" + row["name"])

    package_paths = {
        "worker_package": (build["worker_package_path"], build["package_sha256"]),
        "telemetry_layer": (build["telemetry_layer_path"], build["telemetry_layer_sha256"]),
    }
    package_rows = {}
    for name, (rel, expected) in package_paths.items():
        observed = sha(ROOT / rel)
        q6_included = any(Path(r["path"]).name == Path(rel).name for r in selected_manifest["files"])
        package_rows[name] = {
            "current_path": rel, "expected_sha256": expected, "observed_sha256": observed,
            "current_matches_manifest": observed == expected,
            "present_as_zip_in_q6_selected_file_manifest": q6_included,
            "q6_runtime_identity": "EXECUTED_EXTRACTED_MEMBER_HASHES_RECORDED_SEPARATELY",
        }

    archive_path = next(OUTPUT.glob("*.tar.gz"))
    archive_receipt_path = next(OUTPUT.glob("*.receipt.json"))
    archive_receipt = json_file(archive_receipt_path)
    proof_path = OUTPUT / "s3-preservation-proof.json"
    proof = json_file(proof_path)
    assessment_path = OUTPUT / "actual-assessment.json"
    assessment = json_file(assessment_path)
    trace_path = OUTPUT / "trace-integrity-audit.json"
    trace = json_file(trace_path)
    trace_dir = OUTPUT / "trace-audit-input"
    trace_files = []
    trace_total = 0
    for p in sorted(trace_dir.iterdir()):
        st = p.lstat()
        require(stat.S_ISREG(st.st_mode) and not p.is_symlink(), "Q6_TRACE_MEMBER_TYPE")
        trace_total += st.st_size
        trace_files.append({"path": p.relative_to(ROOT).as_posix(), "bytes": st.st_size})
    require(len(trace_files) <= 64, "Q6_TRACE_MEMBER_COUNT")
    archive_sha = sha(archive_path, MAX_ARCHIVE_BYTES)
    archive_bytes = archive_path.stat().st_size
    require(archive_receipt.get("archive") == archive_path.name
            and archive_receipt.get("archive_sha256") == archive_sha
            and archive_receipt.get("archive_bytes") == archive_bytes,
            "Q6_ARCHIVE_RECEIPT_DOES_NOT_MATCH_LOCAL")
    require(proof.get("sha256") == archive_sha and proof.get("bytes") == archive_bytes
            and proof.get("checksum_type") == "FULL_OBJECT", "Q6_S3_PROOF_DOES_NOT_MATCH_LOCAL")
    require(assessment.get("archive_sha256") == archive_sha
            and assessment.get("archive_bytes") == archive_bytes, "Q6_ASSESSMENT_ARCHIVE_BINDING")

    base_receipt = {
        "path": preparation["bundle_root"] + "/selected-files.sha256.json",
        "sha256": preparation["bundle_manifest_sha256"],
        "file_count": preparation["bundle_file_count"],
        "q6_preparation_receipt_path": (WORK / "preparation-receipt.json").relative_to(ROOT).as_posix(),
        "q6_preparation_receipt_sha256": sha(WORK / "preparation-receipt.json"),
        "q6_fixture_manifest_path": fixture_manifest_path.relative_to(ROOT).as_posix(),
        "q6_fixture_manifest_sha256": sha(fixture_manifest_path),
        "q6_fixture_plan_path": fixture_plan_path.relative_to(ROOT).as_posix(),
        "q6_fixture_plan_sha256": sha(fixture_plan_path),
        "q6_selected_manifest_path": bundle_selected_path.relative_to(ROOT).as_posix(),
        "q6_selected_manifest_sha256": sha(bundle_selected_path),
        "q6_canonical_build_manifest_path": bundle_build_path.relative_to(ROOT).as_posix(),
        "q6_canonical_build_manifest_sha256": sha(bundle_build_path),
        "q6_binary_rows": artifacts,
        "q6_zip_artifacts": package_rows,
        "source_freeze_sha256": build["source_freeze_sha256"],
        "verified_source_identity_sha256": build.get("verified_source_identity_sha256"),
        "architecture": build.get("architecture"),
        "runtime_overlay": {
            "source_path": "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-preparer/full_bootstrap_container-runtime-v3.py",
            "source_sha256": sha(Q6 / "actual-bootstrap-al2023-run003-preparer/full_bootstrap_container-runtime-v3.py"),
            "repair_manifest_sha256": repair_manifest["files"]["full_bootstrap_container-runtime-v3.py"]["sha256"],
            "executed_archive_member_sha256": None,
        },
        "repair_manifest_path": repair_manifest_path.relative_to(ROOT).as_posix(),
        "repair_manifest_sha256": sha(repair_manifest_path),
        "repair_runner_sources": repair_manifest["files"],
        "runtime_environment": {
            "image_archive_path": preparation["al2023_image_archive"]["path"],
            "image_archive_sha256": preparation["al2023_image_archive"]["sha256"],
            "docker_image_id": preparation["al2023_image_archive"]["expected_docker_image_id"],
            "python_overlay_manifest_sha256": preparation["python_overlay_manifest_sha256"],
            "parent_disk_sha256_from_preparation": preparation["parent_disk"]["sha256"],
            "network": preparation["guest_limits"]["nic"],
            "ram_bytes": preparation["guest_limits"]["ram_bytes"],
            "worker_fixed_heap_bytes": preparation["guest_limits"]["worker_fixed_heap_bytes"],
            "helper_address_space_limit_bytes": preparation["guest_limits"]["helper_address_space_limit_bytes"],
        },
    }
    with tarfile.open(archive_path, "r:gz") as archive:
        names = {m.name.lstrip("./"): m for m in archive.getmembers()}
        member = names.get("executed-full_bootstrap_container.py")
        if member:
            stream = archive.extractfile(member)
            require(stream is not None, "Q6_RUNTIME_OVERLAY_ARCHIVE_MEMBER")
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
            executed_overlay_sha = h.hexdigest()
            base_receipt["runtime_overlay"]["executed_archive_member_sha256"] = executed_overlay_sha
            require(executed_overlay_sha == base_receipt["runtime_overlay"]["source_sha256"]
                    == base_receipt["runtime_overlay"]["repair_manifest_sha256"],
                    "Q6_EXECUTED_RUNTIME_OVERLAY_IDENTITY")
        run_member = names.get("run-receipt.json")
        require(run_member is not None and run_member.size <= MAX_JSON, "Q6_ARCHIVE_RUN_RECEIPT")
        run_data = json.loads(archive.extractfile(run_member).read())
        image_id = run_data.get("container_image_id")
        require(image_id == preparation["al2023_image_archive"]["expected_docker_image_id"],
                "Q6_CONTAINER_IMAGE_ID")
        base_receipt["runtime_environment"]["executed_container_image_id"] = image_id
        require(len(names) <= 128, "Q6_ARCHIVE_MEMBER_COUNT")

    base_receipt["trace_archive_evidence"] = {
        "assessment_path": assessment_path.relative_to(ROOT).as_posix(),
        "assessment_sha256": sha(assessment_path),
        "assessment_source_state": assessment.get("status"),
        "assessment_non_admission_flags": {
            "benchmark_eligible": assessment.get("benchmark_eligible"),
            "platform_join_complete": assessment.get("platform_join_complete"),
            "main_campaign_admission": assessment.get("main_campaign_admission"),
        },
        "trace_integrity_audit_path": trace_path.relative_to(ROOT).as_posix(),
        "trace_integrity_audit_sha256": sha(trace_path),
        "trace_audit_complete_field": trace.get("complete"),
        "trace_event_count": trace.get("events"),
        "trace_unfinished_spans": trace.get("unfinished_spans"),
        "trace_error_count": len(trace.get("errors", [])),
        "trace_audit_input_file_count": len(trace_files),
        "trace_audit_input_bytes": trace_total,
        "trace_audit_input_files": trace_files,
        "archive_path": archive_path.relative_to(ROOT).as_posix(),
        "archive_bytes": archive_bytes,
        "archive_sha256": archive_sha,
        "archive_receipt_path": archive_receipt_path.relative_to(ROOT).as_posix(),
        "archive_receipt_sha256": sha(archive_receipt_path),
        "s3_proof_path": proof_path.relative_to(ROOT).as_posix(),
        "s3_proof_sha256": sha(proof_path),
        "s3_proof_source_state": proof.get("status"),
        "s3_proof_checksum_type": proof.get("checksum_type"),
        "s3_proof_bucket": proof.get("bucket"),
        "s3_proof_key": proof.get("key"),
        "s3_proof_version_id": proof.get("version_id"),
        "local_archive_matches_receipt_and_proof": True,
        "memory_observations_path": (OUTPUT / "memory-observations.json").relative_to(ROOT).as_posix(),
        "memory_observations_sha256": sha(OUTPUT / "memory-observations.json"),
        "memory_sampling_path": (OUTPUT / "helper-sampled-resources.json").relative_to(ROOT).as_posix(),
        "memory_sampling_sha256": sha(OUTPUT / "helper-sampled-resources.json"),
        "warm_stability_proven": False,
    }
    return {
        "schema": "q6-current-build-identity-map-v1",
        "state": "IDENTITY_MAP_ONLY_NOT_ADMISSION",
        "created_utc_ns": time.time_ns(),
        "current_source_build_identity": {
            "build_manifest_path": BUILD.relative_to(ROOT).as_posix(),
            "build_manifest_sha256": current_manifest_sha,
            "source_freeze_sha256": build["source_freeze_sha256"],
            "verified_source_identity_sha256": build.get("verified_source_identity_sha256"),
            "architecture": build.get("architecture"),
            "launcher_rlimit_as_bytes": build.get("launcher_rlimit_as_bytes"),
            "remote_trace_memory_identity": build.get("remote_trace_memory_identity"),
        },
        "q6_current_build_identity": base_receipt,
        "trace_archive_evidence": base_receipt["trace_archive_evidence"],
        "limitations": [
            "Q6 preparation receipt itself does not state source-freeze or build-manifest hashes; exact binding is transitive through the Q6 fixture plan, copied canonical build manifest, selected-file manifest, and binary rows.",
            "The worker ZIP and telemetry layer ZIP are current-source artifacts, but Q6 selected files contain extracted runtime binaries rather than ZIP files.",
            "Q6 is one local functional capture; its memory summaries explicitly do not establish warm stability or campaign admission.",
            "This identity map does not update requirements.json or any canonical qualification receipt.",
        ],
        "admission_gate_changed": False,
        "main_admission": False,
        "cloud_or_vm_action": False,
    }


def main() -> int:
    out = HERE / "q6-current-build-identity-map-v1.json"
    value = build_map()
    raw = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            count = os.write(fd, view)
            if count <= 0:
                raise OSError("MAP_WRITE_NO_PROGRESS")
            view = view[count:]
        os.fsync(fd)
    finally:
        os.close(fd)
    dfd = os.open(HERE, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    print(json.dumps({"state": value["state"], "path": str(out),
                      "binary_count": len(value["q6_current_build_identity"]["q6_binary_rows"]),
                      "archive_complete": value["trace_archive_evidence"]["local_archive_matches_receipt_and_proof"],
                      "main_admission": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
