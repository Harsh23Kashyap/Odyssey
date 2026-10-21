#!/usr/bin/env python3
"""Recheck current freeze-1f9c protocol/pressure inputs before any VM launch.

This is a read-only prelaunch gate. Passing means the staged files and commands
are internally bound; it does not execute a fixture or qualify runtime behavior.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shlex
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]
EXPECTED_FREEZE = "1f9c308dd76e21cac6206e57ce91d3a978158faa35f459c6c9ea84c127a7948f"
EXPECTED_BUILD = "aa591fec9af9082f813bf0d35f499d15d5a060e872332d36c1ee28cc3fc8cdf3"
EXPECTED_BUNDLE = "7d805edcbb9e3930974e1039cb962978e2e9aaca3014940c3411619249583f51"
EXPECTED_LIMITS = {
    "worker_heap_bytes": 16 * 1024 * 1024,
    "helper_rust_allocator_bytes": 31 * 1024 * 1024,
    "helper_address_space_bytes": 40 * 1024 * 1024,
    "chunk_bytes": 8 * 1024 * 1024,
    "trace_cap_bytes": 16 * 1024**3,
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError(f"expected bounded regular JSON: {path}")
    result = json.loads(path.read_bytes())
    if not isinstance(result, dict):
        raise ValueError(f"expected JSON object: {path}")
    return result


def verify_rows(root: Path, rows: list[dict]) -> dict[str, dict]:
    if not isinstance(rows, list) or not rows or len(rows) > 100_000:
        raise ValueError("invalid bounded candidate inventory")
    root = root.resolve(strict=True)
    indexed: dict[str, dict] = {}
    for row in rows:
        rel = row.get("path") if isinstance(row, dict) else None
        pure = PurePosixPath(rel) if isinstance(rel, str) else None
        if (not pure or pure.is_absolute() or ".." in pure.parts or rel in indexed):
            raise ValueError(f"unsafe/duplicate candidate row: {rel!r}")
        path = root
        for part in pure.parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"candidate path traverses symlink: {rel}")
        path = path.resolve(strict=True)
        path.relative_to(root)
        if (not path.is_file() or path.stat().st_size != row.get("bytes")
                or digest(path) != row.get("sha256")):
            raise ValueError(f"candidate file identity mismatch: {rel}")
        indexed[rel] = row
    return indexed


def verify_virtfs(script: str, expected: dict[str, Path]) -> None:
    tokens = shlex.split(script.replace("\\\n", " "))
    exports = {}
    for index, token in enumerate(tokens[:-1]):
        if token == "-virtfs":
            fields = dict(part.split("=", 1) for part in tokens[index + 1].split(",") if "=" in part)
            tag = fields.get("mount_tag")
            if tag in exports:
                raise ValueError("duplicate virtfs tag: " + str(tag))
            exports[tag] = fields
    for tag, path in expected.items():
        row = exports.get(tag, {})
        if row.get("path") != str(path) or row.get("security_model") != "none":
            raise ValueError("wrong virtfs mapping: " + tag)
        if tag != "qual-output" and row.get("readonly") != "on":
            raise ValueError("input virtfs is not read-only: " + tag)


def check_protocol(candidate: Path, work: Path, freeze_sha: str,
                   build_sha: str, probe_sha: str, freeze_rows: dict[str, dict],
                   build: dict, probe: dict) -> dict:
    manifest = read_json(candidate / "candidate-manifest.json")
    if (manifest.get("status") != "PREPARED_NOT_EXECUTED"
            or manifest.get("admission_eligible") is not False
            or manifest.get("source_freeze_sha256") != freeze_sha
            or manifest.get("canonical_build_manifest_sha256") != build_sha
            or manifest.get("probe_identity_sha256") != probe_sha):
        raise ValueError("protocol candidate status or identity mismatch")
    rows = verify_rows(candidate, manifest.get("files"))
    expected = {
        "single-round-normal-trace": ("remote_trace_probe", 1, None),
        "two-round-same-worker-helper-warm-reuse": ("remote_trace_probe", 2, None),
        "tiny-q6-worker-query": ("remote_query_probe", 1, None),
        "collector-sink-failure": ("remote_trace_probe", 1, "collector_sink_failure"),
        "trace-cap-failure": ("remote_trace_probe", 1, "trace_cap"),
        "runtime-response-serialization": ("runtime_response_probe", None, None),
    }
    actual = {row.get("case"): row for row in manifest.get("required_cases", [])}
    if set(actual) != set(expected):
        raise ValueError("protocol suite case set differs from the six required cases")
    for name, (case_probe, rounds, fault) in expected.items():
        row = actual[name]
        if row.get("probe") != case_probe:
            raise ValueError(f"protocol case probe mismatch: {name}")
        if rounds is not None and row.get("rounds") != rounds:
            raise ValueError(f"protocol round count mismatch: {name}")
        if fault is not None and row.get("fault_case") != fault:
            raise ValueError(f"protocol fault type mismatch: {name}")
    for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
        binary = rows[f"binaries/{name}"]
        probe_record = probe.get("probe_binaries", {}).get(name)
        if (not isinstance(probe_record, dict)
                or probe_record.get("bytes") != binary.get("bytes")
                or probe_record.get("sha256") != binary.get("sha256")
                or manifest.get("binaries", {}).get(name) != binary.get("sha256")):
            raise ValueError(f"protocol probe identity mismatch: {name}")
    build_path = candidate / "identities/canonical-build-manifest.json"
    build_copy = read_json(build_path)
    if digest(build_path) != build_sha:
        raise ValueError("protocol canonical build manifest bytes mismatch")
    canonical_bins = {
        "bootstrap": build_copy.get("bootstrap_sha256"),
        "telemetry-extension": build_copy.get("extension_sha256"),
        "telemetry-limit-launcher": build_copy.get("launcher_sha256"),
    }
    if build_copy != build or any(rows[f"binaries/{name}"].get("sha256") != expected
                                  for name, expected in canonical_bins.items()):
        raise ValueError("protocol canonical executable identity differs from current build")
    freeze_path = candidate / "identities/source-freeze.json"
    if digest(freeze_path) != freeze_sha:
        raise ValueError("protocol source-freeze bytes mismatch")
    fixture_source_manifest = read_json(candidate / "identities/fixture-source-freeze-manifest.json")
    if fixture_source_manifest.get("source_freeze_sha256") != freeze_sha:
        raise ValueError("protocol fixture source closure is not freeze-bound")
    for row in fixture_source_manifest.get("files", []):
        frozen = freeze_rows.get(row.get("path"))
        source_path = candidate / "source" / row.get("path", "")
        if (not frozen or frozen.get("sha256") != row.get("sha256")
                or frozen.get("bytes") != row.get("bytes")
                or not source_path.is_file() or source_path.stat().st_size != row.get("bytes")
                or digest(source_path) != row.get("sha256")):
            raise ValueError(f"protocol frozen fixture source identity mismatch: {row.get('path')}")
    selected_manifest = candidate / "identities/selected-files.sha256.json"
    if digest(selected_manifest) != EXPECTED_BUNDLE:
        raise ValueError("protocol selected bundle manifest identity mismatch")
    action = read_json(candidate / "identities/canonical-build-action.json")
    probe_action = read_json(candidate / "identities/probe-build-action.json")
    if action.get("exit_code") != 0 or probe_action.get("status") != "SUCCEEDED":
        raise ValueError("protocol build action did not succeed")
    fixture = (candidate / "source/python/remote_trace_protocol_fixture.py").read_text()
    for assertion in (
        "expected_trace_complete = args.fault_case is None",
        'item["late_receipt"].get("trace_complete") is False',
        'item["late_receipt"].get("resources_complete") is True',
        'item["late_receipt"].get("archive_complete") is True',
        'item["late_receipt"].get("final_workspace_cleanup") is False',
        "helper_receipt_incomplete",
        "partial_workspace_retained",
    ):
        if assertion not in fixture:
            raise ValueError(f"protocol fixture expected-failure assertion missing: {assertion}")
    guest = (candidate / "guest_remote_protocol_suite.sh").read_text()
    if ("--network=none" not in guest or "--timeout-seconds 90" not in guest
            or "run_protocol_case collector-sink-failure remote_trace_probe 1 collector_sink_failure" not in guest
            or "run_protocol_case trace-cap-failure remote_trace_probe 1 trace_cap" not in guest):
        raise ValueError("protocol guest command/fault expectations changed")
    prep = read_json(work / "preparation-receipt.json")
    prep_bytes = (work / "preparation-receipt.json").read_bytes()
    tool_receipt = work / "tools/preparation-receipt.json"
    if (not tool_receipt.is_file() or tool_receipt.is_symlink()
            or tool_receipt.read_bytes() != prep_bytes):
        raise ValueError("protocol preparation receipt is not staged on the guest tools mount")
    for required_tool in ("guest_remote_protocol_suite.sh", "preparation-receipt.json"):
        if not (work / "tools" / required_tool).is_file():
            raise ValueError(f"protocol guest tools mount is missing {required_tool}")
    guard_wrapper = Path(prep["launch_command"]["path"])
    if digest(guard_wrapper) != prep["launch_command"]["sha256"]:
        raise ValueError("protocol guarded launch wrapper changed after preparation")
    wrapper_text = guard_wrapper.read_text()
    if "--max-seconds 5400" not in wrapper_text:
        raise ValueError("protocol guard deadline is not the selected 5400 seconds")
    qemu = Path(prep["qemu_wrapper"]["path"])
    if digest(qemu) != prep["qemu_wrapper"]["sha256"] or "-nic none" not in qemu.read_text():
        raise ValueError("protocol QEMU wrapper changed or enables networking")
    qemu_text = qemu.read_text()
    verify_virtfs(qemu_text, {"qual-candidate": candidate,
                              "qual-tools": work / "tools",
                              "qual-output": Path(prep["output_share"])})
    user_data = (work / "seed/user-data").read_text()
    protocol_guest = (work / "tools/guest_remote_protocol_suite.sh").read_text()
    if "qual-tools" not in user_data or "/mnt/qual-tools" not in user_data:
        raise ValueError("protocol cloud-init script does not mount the tools share")
    for mount_tag, mount_path in (("qual-candidate", "/mnt/qual-candidate"),
                                  ("qual-output", "/mnt/qual-output")):
        if mount_tag not in protocol_guest or mount_path not in protocol_guest:
            raise ValueError(f"protocol guest script lacks {mount_tag} -> {mount_path}")
    if "preparation-receipt.json" not in protocol_guest:
        raise ValueError("protocol tool-mount guest script does not consume the staged receipt")
    return {"candidate_manifest_sha256": digest(candidate / "candidate-manifest.json"),
            "file_count": len(rows), "case_count": len(expected),
            "guard_deadline_seconds": 5400, "network": "none"}


def check_pressure(candidate: Path, work: Path, freeze_rows: dict[str, dict],
                   freeze_sha: str, build_sha: str, probe_sha: str,
                   build: dict, probe: dict) -> dict:
    manifest = read_json(candidate / "candidate-manifest.json")
    if (manifest.get("classification") != "NOT_CANONICAL_NOT_ADMISSION"
            or manifest.get("admission_eligible") is not False
            or manifest.get("source_freeze_sha256") != freeze_sha
            or manifest.get("canonical_build_manifest_sha256") != build_sha
            or manifest.get("probe_identity_receipt_sha256") != probe_sha
            or manifest.get("limits") != EXPECTED_LIMITS):
        raise ValueError("pressure candidate status, identity, or memory limits mismatch")
    rows = verify_rows(candidate, manifest.get("files"))
    build_copy = read_json(candidate / "build-identities/canonical-build-manifest.json")
    probe_copy = read_json(candidate / "build-identities/probe-identity.json")
    if (digest(candidate / "build-identities/canonical-build-manifest.json") != build_sha
            or build_copy != build
            or digest(candidate / "build-identities/probe-identity.json") != probe_sha
            or probe_copy != probe
            or digest(candidate / "selected-files.sha256.json") != EXPECTED_BUNDLE):
        raise ValueError("pressure candidate copied build/probe/bundle identity mismatch")
    if (rows.get("binaries/telemetry-extension", {}).get("sha256") != build.get("extension_sha256")
            or rows.get("binaries/telemetry-limit-launcher", {}).get("sha256") != build.get("launcher_sha256")):
        raise ValueError("pressure helper/launcher differs from canonical build")
    for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
        row = rows.get(f"binaries/{name}", {})
        current = probe.get("probe_binaries", {}).get(name, {})
        if row.get("bytes") != current.get("bytes") or row.get("sha256") != current.get("sha256"):
            raise ValueError(f"pressure protocol probe differs from current probe receipt: {name}")
    pressure_probe = rows.get("supplemental/pressure-probe-x86_64", {})
    pressure_info = manifest.get("pressure_probe_build", {}).get("binary", {})
    if (pressure_probe.get("bytes") != pressure_info.get("bytes")
            or pressure_probe.get("sha256") != pressure_info.get("sha256")):
        raise ValueError("supplemental pressure executable differs from its successful build receipt")
    receipt = read_json(candidate / "supplemental/pressure-build-receipt.json")
    before = json.loads((candidate / "supplemental/pressure-source-hashes-before.json").read_text())
    after = json.loads((candidate / "supplemental/pressure-source-hashes-after.json").read_text())
    snap_root = candidate / "supplemental/pressure-source-snapshot"
    snapshot = read_json(snap_root / "snapshot-manifest.json")
    if (receipt.get("source_freeze_sha256") != freeze_sha
            or receipt.get("canonical_build_manifest", {}).get("sha256") != build_sha
            or receipt.get("exit_code") != 0 or before != after or len(before) != 18
            or snapshot.get("files") != before or snapshot.get("matched_build_before_after") is not True):
        raise ValueError("pressure probe receipt/source snapshot identity mismatch")
    build_outputs = receipt.get("binary_outputs", [])
    if (len(build_outputs) != 1 or build_outputs[0].get("sha256") != pressure_info.get("sha256")
            or build_outputs[0].get("size_bytes") != pressure_info.get("bytes")):
        raise ValueError("supplemental pressure executable is not bound to build receipt")
    production, harness = [], []
    for row in before:
        rel = row.get("path")
        if not isinstance(rel, str):
            raise ValueError("malformed pressure source input row")
        pure = PurePosixPath(rel)
        snapshot_file = snap_root.joinpath(*pure.parts)
        if not snapshot_file.is_file() or digest(snapshot_file) != row.get("sha256"):
            raise ValueError(f"pressure source snapshot hash mismatch: {rel}")
        if pure.parts[0] in {"src", "crates"}:
            frozen = freeze_rows.get(rel)
            staged = candidate / "source" / rel
            if (not frozen or frozen.get("sha256") != row.get("sha256")
                    or not staged.is_file() or digest(staged) != row.get("sha256")):
                raise ValueError(f"pressure production source no longer matches freeze: {rel}")
            production.append(rel)
        elif pure.parts[0] == "evidence":
            harness.append(rel)
        else:
            raise ValueError(f"unexpected pressure source role: {rel}")
    if (len(production) != 14 or len(harness) != 4
            or len(set(production)) != 14 or len(set(harness)) != 4):
        raise ValueError("pressure source closure is not 14 frozen + 4 supplemental inputs")
    prep = read_json(work / "preparation-receipt.json")
    prep_bytes = (work / "preparation-receipt.json").read_bytes()
    tool_receipt = work / "tools/preparation-receipt.json"
    if (not tool_receipt.is_file() or tool_receipt.is_symlink()
            or tool_receipt.read_bytes() != prep_bytes):
        raise ValueError("pressure preparation receipt is not staged on the guest tools mount")
    for required_tool in ("guest_pressure_v6.sh", "vm_guard.py", "preparation-receipt.json"):
        if not (work / "tools" / required_tool).is_file():
            raise ValueError(f"pressure guest tools mount is missing {required_tool}")
    if (prep.get("status") != "PREPARED_NOT_LAUNCHED"
            or prep.get("candidate_manifest_sha256") != digest(candidate / "candidate-manifest.json")
            or prep.get("vm_launched") is not False or prep.get("docker_started") is not False
            or prep.get("guest", {}).get("worker_fixed_heap_bytes") != EXPECTED_LIMITS["worker_heap_bytes"]
            or prep.get("guest", {}).get("helper_address_space_bytes") != EXPECTED_LIMITS["helper_address_space_bytes"]
            or prep.get("guest", {}).get("helper_rust_allocator_bytes") != EXPECTED_LIMITS["helper_rust_allocator_bytes"]
            or prep.get("guest", {}).get("producer_wait_ms") != 100):
        raise ValueError("pressure guest prep receipt identity/limits mismatch")
    guest = (candidate / "supplemental/guest_pressure_v6.sh").read_text()
    fixture = (candidate / "supplemental/pressure_v4_protocol_fixture.py").read_text()
    if ("--network=none" not in guest or "--timeout-seconds 90" not in guest
            or "--probe-binary /input/pressure-probe" not in guest
            or "--binary /input/telemetry-limit-launcher" not in guest
            or "pressure_overlap[\"verified\"]" not in fixture
            or "denied_allocations" not in fixture):
        raise ValueError("pressure guest fixture arguments or positive/fail-closed assertions changed")
    launch = Path(prep["launch_script"]["path"])
    if digest(launch) != prep["launch_script"]["sha256"]:
        raise ValueError("pressure guarded launch script changed after preparation")
    launch_text = launch.read_text()
    if "--max-seconds 3600" not in launch_text:
        raise ValueError("pressure guard deadline is not the selected 3600 seconds")
    wrapper = Path(prep["qemu_wrapper"]["path"])
    if digest(wrapper) != prep["qemu_wrapper"]["sha256"] or "-nic none" not in wrapper.read_text():
        raise ValueError("pressure QEMU wrapper changed or enables networking")
    wrapper_text = wrapper.read_text()
    verify_virtfs(wrapper_text, {"qual-candidate": candidate,
                                 "qual-tools": work / "tools",
                                 "qual-output": Path(prep["output_share"])})
    user_data = (work / "seed/user-data").read_text()
    for mount_tag, mount_path in (("qual-candidate", "/mnt/qual-candidate"),
                                  ("qual-tools", "/mnt/qual-tools"),
                                  ("qual-output", "/mnt/qual-output")):
        if mount_tag not in user_data or mount_path not in user_data:
            raise ValueError(f"pressure cloud-init script lacks {mount_tag} -> {mount_path}")
    guest_text = (work / "tools/guest_pressure_v6.sh").read_text()
    for guest_mount in ("$TOOLS/preparation-receipt.json",
                        "$WORK/candidate/supplemental/candidate_process_sampler.py"):
        if guest_mount not in guest_text:
            raise ValueError(f"pressure guest script references no staged candidate/tool file: {guest_mount}")
    if (guest_text.count("$WORK/candidate/candidate-id") < 2
            or guest_text.count("UNKNOWN_CANDIDATE_ID") < 2):
        raise ValueError("pressure final receipt does not safely resolve candidate ID in both archive paths")
    return {"candidate_manifest_sha256": digest(candidate / "candidate-manifest.json"),
            "file_count": len(rows), "pressure_source_inputs": 18,
            "production_source_inputs": 14, "supplemental_inputs": 4,
            "guard_deadline_seconds": 3600, "network": "none"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol-candidate", type=Path, required=True)
    parser.add_argument("--protocol-work", type=Path, required=True)
    parser.add_argument("--pressure-candidate", type=Path, required=True)
    parser.add_argument("--pressure-work", type=Path, required=True)
    parser.add_argument("--freeze-json", type=Path, default=ROOT / "evidence/source/freeze.json")
    parser.add_argument("--canonical-build-manifest", type=Path, default=ROOT / "evidence/build/manifest.json")
    parser.add_argument("--probe-identity", type=Path, default=ROOT / "evidence/qualification/memory-probe/remote-protocol-x86-v8/build-output-002/x86-v8-binary-identity.json")
    parser.add_argument("--bundle-manifest-sha256", default=EXPECTED_BUNDLE)
    args = parser.parse_args()

    freeze, build, probes = (args.freeze_json.resolve(strict=True),
                             args.canonical_build_manifest.resolve(strict=True),
                             args.probe_identity.resolve(strict=True))
    freeze_sha, build_sha, probe_sha = digest(freeze), digest(build), digest(probes)
    if (freeze_sha != EXPECTED_FREEZE or build_sha != EXPECTED_BUILD
            or args.bundle_manifest_sha256 != EXPECTED_BUNDLE):
        raise ValueError("live freeze/build/common-bundle identity differs from candidate series")
    probe = read_json(probes)
    if (probe.get("status") != "BUILT_NOT_EXECUTED_NOT_RUNTIME_QUALIFIED"
            or probe.get("source_freeze_sha256") != freeze_sha
            or probe.get("canonical_build_manifest_sha256") != build_sha):
        raise ValueError("current x86 probe receipt identity/status mismatch")
    freeze_doc = read_json(freeze)
    freeze_rows = {row.get("path"): row for row in freeze_doc.get("artifacts", [])
                   if isinstance(row, dict) and isinstance(row.get("path"), str)}
    build_doc = read_json(build)
    protocol = check_protocol(args.protocol_candidate.resolve(strict=True),
                              args.protocol_work.resolve(strict=True), freeze_sha, build_sha, probe_sha,
                              freeze_rows, build_doc, probe)
    pressure = check_pressure(args.pressure_candidate.resolve(strict=True),
                              args.pressure_work.resolve(strict=True), freeze_rows,
                              freeze_sha, build_sha, probe_sha, build_doc, probe)
    result = {"schema_version": 1,
              "status": "PRELAUNCH_INPUTS_VALID_NOT_RUNTIME_QUALIFIED",
              "classification": "PREPARATION_CHECK_ONLY",
              "admission_eligible": False,
              "source_freeze_sha256": freeze_sha,
              "canonical_build_manifest_sha256": build_sha,
              "probe_identity_sha256": probe_sha,
              "bundle_selected_manifest_sha256": args.bundle_manifest_sha256,
              "protocol": protocol, "pressure": pressure,
              "runtime_cases_executed": False,
              "interpretation": "All current candidate bytes, source identities, guest commands and bounded guard settings validated. No VM was launched; expected runtime faults remain unobserved."}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
