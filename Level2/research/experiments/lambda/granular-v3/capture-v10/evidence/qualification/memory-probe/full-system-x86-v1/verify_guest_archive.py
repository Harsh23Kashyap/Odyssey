#!/usr/bin/env python3
"""Verify an archived offline x86 qualification run without extracting it."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
from typing import Any


GUEST_RESULTS = PurePosixPath("/var/lib/edinburgh-x86-qualification/results")
BASE_CASES = {
    "remote-warm-2", "remote-query-q6", "remote-query-q6-audit",
    "remote-fault-sink", "remote-fault-trace-cap", "runtime-response",
}
SUPPLEMENTAL_CASES = {"supplemental-rlimit-witness", "supplemental-fixed-heap-16m"}
RUN_ID_RE = re.compile(r"x86-tcg-\d{8}T\d{6}Z\Z")
SHA_RE = re.compile(r"[0-9a-f]{64}\Z")
MAX_MEMBERS = 20_000
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
MAX_SINGLE_FILE_BYTES = 512 * 1024 * 1024


class VerificationError(Exception):
    pass


def sha_stream(stream) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        size += len(block)
        digest.update(block)
    return digest.hexdigest(), size


def safe_member_name(name: str) -> str:
    if "\\" in name or name.startswith("/"):
        raise VerificationError(f"unsafe archive member path: {name!r}")
    parts = PurePosixPath(name).parts
    if any(part in ("..", "") for part in parts):
        raise VerificationError(f"unsafe archive member path: {name!r}")
    normalized = "/".join(part for part in parts if part not in (".", ""))
    return normalized


def read_member(tf: tarfile.TarFile, members: dict[str, tarfile.TarInfo], name: str,
                max_bytes: int = MAX_SINGLE_FILE_BYTES) -> bytes:
    member = members.get(name)
    if member is None or not member.isfile() or member.size > max_bytes:
        raise VerificationError(f"required regular archive file missing or oversized: {name}")
    stream = tf.extractfile(member)
    if stream is None:
        raise VerificationError(f"cannot read archive member: {name}")
    with stream:
        data = stream.read(max_bytes + 1)
    if len(data) != member.size or len(data) > max_bytes:
        raise VerificationError(f"archive member read length mismatch: {name}")
    return data


def json_member(tf: tarfile.TarFile, members: dict[str, tarfile.TarInfo], name: str) -> dict[str, Any]:
    try:
        value = json.loads(read_member(tf, members, name))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerificationError(f"invalid JSON archive member {name}: {exc}") from exc
    if not isinstance(value, dict):
        raise VerificationError(f"JSON archive member must be an object: {name}")
    return value


def parse_cases(data: bytes) -> tuple[dict[str, int], set[str], list[str], str | None]:
    outcomes: dict[str, int] = {}
    started: set[str] = set()
    skipped: list[str] = []
    candidate = None
    for raw in data.decode("utf-8").splitlines():
        fields = raw.split("\t")
        if len(fields) == 2 and fields[0] == "STARTED":
            if fields[1] in started:
                raise VerificationError(f"duplicate STARTED case row: {fields[1]}")
            started.add(fields[1])
        elif len(fields) == 2 and fields[0] == "overall_candidate_status":
            if candidate is not None:
                raise VerificationError("duplicate overall candidate status")
            candidate = fields[1]
        elif len(fields) == 2 and fields[0] in ("supplementals_skipped_count",):
            if fields[1] != "2":
                raise VerificationError("unexpected supplemental skip count")
        elif len(fields) == 2 and fields[1].startswith("SKIPPED_"):
            skipped.append(fields[0])
        elif len(fields) == 2 and fields[0] not in ("",):
            if fields[0] in outcomes:
                raise VerificationError(f"duplicate case outcome row: {fields[0]}")
            if not re.fullmatch(r"-?\d+", fields[1]):
                raise VerificationError(f"invalid case exit code row: {raw!r}")
            outcomes[fields[0]] = int(fields[1])
    if not started.issubset(outcomes):
        raise VerificationError("a case has STARTED but no terminal exit-code row")
    return outcomes, started, skipped, candidate


def validate_artifact_hashes(data: bytes, files: dict[str, tuple[str, int]]) -> dict[str, Any]:
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise VerificationError("artifact-hashes.tsv is not UTF-8") from exc
    recorded: dict[str, str] = {}
    previous = None
    for line in lines:
        match = re.fullmatch(r"([0-9a-f]{64})  (/.+)", line)
        if not match:
            raise VerificationError(f"invalid artifact hash line: {line!r}")
        digest, absolute = match.groups()
        path = PurePosixPath(absolute)
        try:
            relative = path.relative_to(GUEST_RESULTS)
        except ValueError as exc:
            raise VerificationError(f"artifact hash path outside guest results: {absolute}") from exc
        if not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
            raise VerificationError(f"unsafe guest artifact path: {absolute}")
        name = relative.as_posix()
        if name in recorded:
            raise VerificationError(f"duplicate guest artifact hash path: {name}")
        if previous is not None and absolute < previous:
            raise VerificationError("artifact hash rows are not lexically sorted")
        previous = absolute
        recorded[name] = digest
    expected = {name: identity[0] for name, identity in files.items() if name != "artifact-hashes.tsv"}
    if recorded != expected:
        missing = sorted(set(expected) - set(recorded))
        extra = sorted(set(recorded) - set(expected))
        wrong = sorted(name for name in set(expected) & set(recorded) if expected[name] != recorded[name])
        raise VerificationError(f"artifact hash inventory mismatch missing={missing[:5]} extra={extra[:5]} wrong={wrong[:5]}")
    return {"listed_file_count": len(recorded), "guest_root": str(GUEST_RESULTS), "paths_rebased_safely": True}


def validate_case_artifacts(tf: tarfile.TarFile, members: dict[str, tarfile.TarInfo],
                            expected_cases: set[str]) -> list[str]:
    errors: list[str] = []
    for case in sorted(expected_cases - {"remote-query-q6-audit", "runtime-response"} - SUPPLEMENTAL_CASES):
        name = f"{case}/runtime-receipt.json"
        try:
            receipt = json_member(tf, members, name)
            if receipt.get("status") != "SUCCEEDED" or receipt.get("exit_code") != 0:
                errors.append(f"{case}: runtime receipt not SUCCEEDED/0")
        except VerificationError as exc:
            errors.append(str(exc))

        if case in ("remote-warm-2", "remote-query-q6", "remote-fault-sink", "remote-fault-trace-cap"):
            evidence_name = f"{case}/result/fixture/evidence.json"
            try:
                evidence = json_member(tf, members, evidence_name)
                if evidence.get("complete") is not True:
                    errors.append(f"{case}: fixture evidence incomplete")
                if case == "remote-warm-2":
                    if len(evidence.get("sequential_rounds", [])) != 2 or evidence.get("sampler_clock_domains_distinct") is not True:
                        errors.append("remote-warm-2: sequential capture evidence incomplete")
                elif case == "remote-query-q6":
                    worker = evidence.get("worker_before_runtime_done", {})
                    if worker.get("workload") != "TINY_Q6_SNAPPY_LOCAL_ONLY" or worker.get("query_success") is not True or worker.get("correctness_success") is not True:
                        errors.append("remote-query-q6: tiny Q6 correctness evidence missing")
                elif case in ("remote-fault-sink", "remote-fault-trace-cap"):
                    fault = "collector_sink_failure" if case.endswith("sink") else "trace_cap"
                    worker = evidence.get("worker_before_runtime_done", {})
                    round_data = (evidence.get("sequential_rounds") or [{}])[0]
                    if worker.get("fault_case") != fault or worker.get("trace_complete") is not False:
                        errors.append(f"{case}: injected fault outcome mismatch")
                    if round_data.get("late_receipt", {}).get("status") != "INCOMPLETE" or round_data.get("retention_integrity", {}).get("audit", {}).get("complete") is not True:
                        errors.append(f"{case}: incomplete trace retention evidence missing")
            except VerificationError as exc:
                errors.append(str(exc))

    try:
        audit = json_member(tf, members, "remote-query-q6/query-evidence-audit.json")
        if audit.get("complete") is not True or audit.get("missing_required_boundaries"):
            errors.append("remote-query-q6: query-evidence-audit incomplete or missing boundaries")
    except VerificationError as exc:
        errors.append(str(exc))

    try:
        runtime = json_member(tf, members, "runtime-response/fixture/receipt.json")
        if runtime.get("status") != "SUCCEEDED" or runtime.get("errors") != []:
            errors.append("runtime-response: fixture receipt failed")
    except VerificationError as exc:
        errors.append(str(exc))
    return errors


def inspect_archive(archive_path: Path, guest_receipt_path: Path, expected_cases: set[str]) -> dict[str, Any]:
    receipt = json.loads(guest_receipt_path.read_text(encoding="utf-8"))
    if not isinstance(receipt, dict):
        raise VerificationError("guest receipt is not a JSON object")
    expected_name = receipt.get("archive")
    if expected_name != archive_path.name:
        raise VerificationError("guest receipt archive name does not match selected archive")
    with archive_path.open("rb") as stream:
        actual_sha, actual_bytes = sha_stream(stream)
    if actual_sha != receipt.get("archive_sha256") or actual_bytes != receipt.get("archive_bytes"):
        raise VerificationError("guest archive SHA-256/size differs from guest receipt")
    if receipt.get("status") not in ("RESULTS_ARCHIVED", "RESULTS_ARCHIVED_WITH_FAILURE"):
        raise VerificationError(f"unexpected guest archive status: {receipt.get('status')!r}")

    files: dict[str, tuple[str, int]] = {}
    directories: set[str] = set()
    with tarfile.open(archive_path, "r:gz") as tf:
        members: dict[str, tarfile.TarInfo] = {}
        total = 0
        all_members = tf.getmembers()
        if len(all_members) > MAX_MEMBERS:
            raise VerificationError("archive member count exceeds bound")
        for member in all_members:
            name = safe_member_name(member.name)
            if name == "":
                if member.isdir():
                    continue
                raise VerificationError("empty archive member name")
            if name in members or name in directories:
                raise VerificationError(f"duplicate normalized archive member: {name}")
            if member.isdir():
                directories.add(name)
                continue
            if not member.isfile():
                raise VerificationError(f"non-regular archive member rejected: {member.name}")
            if member.size < 0 or member.size > MAX_SINGLE_FILE_BYTES:
                raise VerificationError(f"archive member size outside bound: {name}")
            total += member.size
            if total > MAX_EXPANDED_BYTES:
                raise VerificationError("archive expanded size exceeds bound")
            members[name] = member
            stream = tf.extractfile(member)
            if stream is None:
                raise VerificationError(f"cannot read archive member {name}")
            with stream:
                files[name] = sha_stream(stream)

        if "artifact-hashes.tsv" not in members or "cases.tsv" not in members or "guest-exit-status.tsv" not in members:
            raise VerificationError("archive lacks required guest result ledgers")
        hash_report = validate_artifact_hashes(read_member(tf, members, "artifact-hashes.tsv"), files)
        outcomes, started, skipped, candidate = parse_cases(read_member(tf, members, "cases.tsv"))
        expected_with_optional = expected_cases
        valid_skips = {"remote-query-q6-audit"}
        if not expected_with_optional & SUPPLEMENTAL_CASES:
            valid_skips |= SUPPLEMENTAL_CASES
        completed_cases = set(outcomes) | set(skipped)
        missing = sorted(expected_with_optional - completed_cases)
        unexpected = sorted(completed_cases - expected_with_optional - valid_skips)
        if missing or unexpected:
            raise VerificationError(f"case set mismatch missing={missing} unexpected={unexpected}")
        if set(skipped) - valid_skips:
            raise VerificationError(f"unexpected skipped cases: {sorted(set(skipped) - valid_skips)}")
        bad = {name: code for name, code in outcomes.items() if code != 0}
        for name in skipped:
            if name not in SUPPLEMENTAL_CASES or expected_with_optional & SUPPLEMENTAL_CASES:
                bad[name] = "skipped"
        if candidate != "ALL_CASES_SUCCEEDED":
            bad["overall_candidate_status"] = candidate
        exit_status = read_member(tf, members, "guest-exit-status.tsv").decode("utf-8").splitlines()
        if exit_status != ["exit_code\t0"]:
            bad["guest-exit-status.tsv"] = exit_status
        evidence_errors = validate_case_artifacts(tf, members, expected_with_optional)
        if evidence_errors:
            bad["case_evidence"] = evidence_errors
        guest_exit = receipt.get("guest_exit_code")
        if guest_exit != 0:
            bad["guest_exit_code"] = guest_exit
        status = "SUCCEEDED" if not bad else "FAILED"
        return {
            "status": status,
            "run_id": archive_path.name.removesuffix(".tar.gz"),
            "archive": {"path": str(archive_path), "bytes": actual_bytes, "sha256": actual_sha},
            "guest_receipt": {"status": receipt.get("status"), "guest_exit_code": guest_exit},
            "cases": {"expected": sorted(expected_with_optional), "outcomes": outcomes,
                      "started": sorted(started), "skipped": skipped, "candidate": candidate},
            "artifact_hashes": hash_report,
            "errors": bad,
            "scope": receipt.get("scope"),
        }


def supplement_case_set(input_root: Path) -> tuple[set[str], list[str]]:
    manifest_path = input_root / "supplemental" / "supplemental-manifest.json"
    if not manifest_path.exists():
        return set(), ["supplemental mechanism witnesses absent; result is partial"]
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files")
    required = {"rlimit-witness-x86_64", "heap_qualify-x86_64"}
    if not isinstance(files, dict) or not required.issubset(files):
        raise VerificationError("supplemental manifest lacks both expected witness binaries")
    for name, identity in files.items():
        path = input_root / "supplemental" / name
        if path.is_symlink() or not path.is_file():
            raise VerificationError(f"supplemental manifest member missing or not regular: {name}")
        with path.open("rb") as stream:
            digest, size = sha_stream(stream)
        if digest != identity.get("sha256") or size != identity.get("bytes"):
            raise VerificationError(f"supplemental identity mismatch: {name}")
    return SUPPLEMENTAL_CASES, []


def validate_input_identities(input_root: Path) -> dict[str, Any]:
    bundle = input_root / "qualification-host-v1"
    manifest_path = bundle / "selected-files.sha256.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = manifest.get("files")
    if not isinstance(records, list) or not records:
        raise VerificationError("selected-files manifest has no file records")
    by_path: dict[str, dict[str, Any]] = {}
    for item in records:
        name = item.get("path")
        if not isinstance(name, str) or name in by_path:
            raise VerificationError("selected-files manifest has invalid or duplicate path")
        rel = PurePosixPath(name)
        if rel.is_absolute() or not rel.parts or any(part in ("", ".", "..") for part in rel.parts):
            raise VerificationError(f"unsafe selected-file path: {name!r}")
        path = bundle.joinpath(*rel.parts)
        if path.is_symlink() or not path.is_file():
            raise VerificationError(f"selected source member missing or not regular: {name}")
        with path.open("rb") as stream:
            digest, size = sha_stream(stream)
        if digest != item.get("sha256") or size != item.get("bytes"):
            raise VerificationError(f"selected source identity mismatch: {name}")
        by_path[name] = item
    build_path = bundle / "build-identities" / "canonical-build-manifest.json"
    build = json.loads(build_path.read_text(encoding="utf-8"))
    worker = by_path.get("canonical-packages/worker.zip")
    layer = by_path.get("canonical-packages/telemetry-layer.zip")
    if not worker or worker.get("sha256") != build.get("package_sha256"):
        raise VerificationError("worker package does not match canonical build manifest")
    if not layer or layer.get("sha256") != build.get("telemetry_layer_sha256"):
        raise VerificationError("telemetry layer does not match canonical build manifest")
    binary_manifest = json.loads((bundle / "build-identities" / "x86-v3-binaries.json").read_text(encoding="utf-8"))
    binaries = binary_manifest.get("binaries")
    if binary_manifest.get("architecture") != "x86_64" or not isinstance(binaries, dict):
        raise VerificationError("x86 binary identity manifest is invalid")
    binary_names = {
        "bootstrap": "binaries/bootstrap",
        "remote_query_probe": "binaries/remote-query-probe",
        "remote_trace_probe": "binaries/remote-trace-probe",
        "runtime_response_probe": "binaries/runtime-response-probe",
        "telemetry_extension": "binaries/telemetry-extension",
        "telemetry_limit_launcher": "binaries/telemetry-limit-launcher",
    }
    for key, path in binary_names.items():
        selected = by_path.get(path)
        declared = binaries.get(key)
        if not selected or not isinstance(declared, dict) or (
                selected.get("sha256") != declared.get("sha256")
                or selected.get("bytes") != declared.get("bytes")):
            raise VerificationError(f"binary does not match x86 identity manifest: {path}")
    freeze_link = json.loads((bundle / "source-freeze-link.json").read_text(encoding="utf-8"))
    expected_freeze = build.get("source_freeze_sha256")
    if freeze_link.get("source_freeze_sha256") != expected_freeze:
        raise VerificationError("source-freeze link and build manifest disagree")
    return {"selected_file_count": len(by_path), "source_freeze_sha256": expected_freeze,
            "build_manifest_sha256": hashlib.sha256(build_path.read_bytes()).hexdigest(),
            "worker_zip_sha256": worker["sha256"], "telemetry_layer_sha256": layer["sha256"]}


def choose_run(output_dir: Path, requested: str | None) -> tuple[Path, Path] | None:
    if requested is not None and not RUN_ID_RE.fullmatch(requested):
        raise VerificationError("run id does not match x86-tcg-YYYYMMDDTHHMMSSZ")
    archives = sorted(output_dir.glob("x86-tcg-*.tar.gz"))
    receipts = sorted(output_dir.glob("x86-tcg-*.receipt.json"))
    if requested:
        archives = [p for p in archives if p.name == requested + ".tar.gz"]
        receipts = [p for p in receipts if p.name == requested + ".receipt.json"]
    partials = list(output_dir.glob("x86-tcg-*.tar.gz.partial")) + list(output_dir.glob("x86-tcg-*.receipt.json.partial"))
    if partials:
        raise VerificationError(f"partial guest output exists: {[p.name for p in partials]}")
    if not archives and not receipts:
        return None
    if len(archives) != 1 or len(receipts) != 1:
        raise VerificationError(f"expected one archive/receipt pair; found {len(archives)}/{len(receipts)}")
    if archives[0].name.removesuffix(".tar.gz") != receipts[0].name.removesuffix(".receipt.json"):
        raise VerificationError("archive and receipt run ids differ")
    return archives[0], receipts[0]


def verify(output_dir: Path, input_root: Path, run_id: str | None = None) -> dict[str, Any]:
    output_dir = output_dir.resolve(strict=True)
    input_root = input_root.resolve(strict=True)
    result: dict[str, Any] = {"schema_version": 1, "status": "PARTIAL", "errors": [],
                              "scope": "Host-side verification of archived offline guest fixtures; not combined 64 MiB telemetry qualification."}
    try:
        result["input_identities"] = validate_input_identities(input_root)
        supplemental, notes = supplement_case_set(input_root)
        pair = choose_run(output_dir, run_id)
        if pair is None:
            result["errors"] = notes + ["guest archive and receipt are not present yet"]
            return result
        archive, receipt = pair
        expected = BASE_CASES | supplemental
        inspected = inspect_archive(archive, receipt, expected)
        result.update(inspected)
        result["errors"] = {**inspected.get("errors", {}), "notes": notes} if notes else inspected.get("errors", {})
        if notes and result["status"] == "SUCCEEDED":
            result["status"] = "PARTIAL"
        return result
    except (VerificationError, OSError, json.JSONDecodeError, tarfile.TarError, UnicodeDecodeError) as exc:
        result["status"] = "FAILED"
        result["errors"] = [f"{type(exc).__name__}: {exc}"]
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--input-root", required=True, type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    target = args.receipt or args.output_dir / "host-verification.json"
    if target.exists():
        parser.error(f"refusing to overwrite verification receipt: {target}")
    result = verify(args.output_dir, args.input_root, args.run_id)
    verifier_path = Path(__file__).resolve(strict=True)
    with verifier_path.open("rb") as stream:
        verifier_sha, verifier_bytes = sha_stream(stream)
    result["verifier_source"] = {"path": str(verifier_path), "bytes": verifier_bytes,
                                 "sha256": verifier_sha}
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    with target.open("x", encoding="utf-8") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": result["status"], "receipt": str(target)}, sort_keys=True))
    return 0 if result["status"] == "SUCCEEDED" else (3 if result["status"] == "PARTIAL" else 1)


if __name__ == "__main__":
    raise SystemExit(main())
