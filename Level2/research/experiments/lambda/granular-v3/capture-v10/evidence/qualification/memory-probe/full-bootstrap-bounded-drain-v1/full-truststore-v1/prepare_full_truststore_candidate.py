#!/usr/bin/env python3
"""Assemble a supplemental pressure candidate bound to the current frozen source.

This tool only validates and copies evidence inputs. It does not build binaries,
create a VM, launch Docker, or execute the fixture. All inputs are explicit so
the run is bound to the current freeze/build/probe and supplemental probe build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[5]
HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template"
EXPECTED_FREEZE_SHA = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
EXPECTED_BUILD_SHA = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
MAX_JSON_BYTES = 32 * 1024 * 1024
MAX_BUNDLE_UNPACKED_BYTES = 512 * 1024 * 1024
sys.path.insert(0, str(ROOT / "python"))


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> tuple[dict, bytes]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"expected bounded regular JSON file: {path}")
    raw = path.read_bytes()
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError(f"expected JSON object: {path}")
    return obj, raw


def safe_rel(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if not value or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe relative path: {value!r}")
    return path


def extract_bundle(bundle_path: Path, expected_sha: str, expected_bytes: int,
                   destination: Path) -> dict[str, bytes]:
    if (bundle_path.is_symlink() or not bundle_path.is_file()
            or bundle_path.stat().st_size != expected_bytes
            or sha_file(bundle_path) != expected_sha):
        raise ValueError("bundle archive does not match its receipt")
    if destination.exists() or destination.is_symlink():
        raise ValueError("temporary bundle extraction destination must be new")
    destination.mkdir(parents=True)
    payload: dict[str, bytes] = {}
    unpacked_bytes = 0
    try:
        with tarfile.open(bundle_path, "r:gz") as archive:
            members = archive.getmembers()
            if len(members) > 100_000:
                raise ValueError("bundle member count exceeds bound")
            for member in members:
                rel = safe_rel(member.name)
                if not member.isfile():
                    if member.isdir():
                        continue
                    raise ValueError(f"unexpected non-file bundle member: {member.name}")
                if member.size < 0 or unpacked_bytes + member.size > MAX_BUNDLE_UNPACKED_BYTES:
                    raise ValueError("bundle unpacked size exceeds 512 MiB safety bound")
                name = rel.as_posix()
                if name in payload:
                    raise ValueError(f"duplicate bundle member: {name}")
                source = archive.extractfile(member)
                if source is None:
                    raise ValueError(f"unreadable bundle member: {name}")
                data = source.read()
                if len(data) != member.size:
                    raise ValueError(f"bundle member length mismatch: {name}")
                unpacked_bytes += len(data)
                payload[name] = data
                target = destination.joinpath(*rel.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
        return payload
    except BaseException:
        shutil.rmtree(destination, ignore_errors=True)
        raise


def verify_bundle(bundle_dir: Path, payload: dict[str, bytes], receipt: dict,
                  receipt_sha: str, current_freeze_sha: str,
                  current_build_sha: str, current_probe_sha: str,
                  expected_manifest_sha: str) -> dict:
    manifest_path = bundle_dir / "selected-files.sha256.json"
    manifest, manifest_raw = read_json(manifest_path)
    if (sha_bytes(manifest_raw) != expected_manifest_sha
            or sha_bytes(manifest_raw) != receipt.get("selected_manifest_sha256")
            or receipt.get("status") != "BUNDLE_CREATED_NOT_EXECUTED"
            or receipt.get("source_freeze_sha256") != current_freeze_sha
            or receipt.get("canonical_build_manifest_sha256") != current_build_sha
            or receipt.get("probe_identity_receipt_sha256") != current_probe_sha
            or manifest.get("source_freeze_sha256") != current_freeze_sha
            or manifest.get("canonical_build_manifest_sha256") != current_build_sha
            or manifest.get("probe_identity_receipt_sha256") != current_probe_sha):
        raise ValueError("bundle manifest/receipt is not bound to current build identities")
    expected_files = {row["path"]: row for row in manifest.get("files", [])
                      if isinstance(row, dict) and isinstance(row.get("path"), str)}
    if len(expected_files) != len(manifest.get("files", [])):
        raise ValueError("bundle manifest contains malformed or duplicate file rows")
    file_names = [name for name in payload if name != "selected-files.sha256.json"]
    roots = {PurePosixPath(name).parts[0] for name in file_names if PurePosixPath(name).parts}
    if len(roots) != 1:
        raise ValueError("bundle must contain one versioned top-level root")
    bundle_root_name = next(iter(roots))
    if any(not name.startswith(bundle_root_name + "/") for name in file_names):
        raise ValueError("archive contains a member outside the selected bundle root")
    actual_names = {name.removeprefix(bundle_root_name + "/") for name in file_names}
    if "selected-files.sha256.json" in payload:
        actual_names.add("selected-files.sha256.json")
    if actual_names != set(expected_files) | {"selected-files.sha256.json"}:
        raise ValueError("archive membership differs from the selected-file manifest")
    for name, row in expected_files.items():
        data = payload.get(bundle_root_name + "/" + name)
        if data is None or len(data) != row.get("bytes") or sha_bytes(data) != row.get("sha256"):
            raise ValueError(f"bundle member hash mismatch: {name}")
    archived_manifest = payload.get(bundle_root_name + "/selected-files.sha256.json",
                                    payload.get("selected-files.sha256.json"))
    if archived_manifest != manifest_raw:
        raise ValueError("selected-file manifest inside archive differs from staged manifest")
    return {"manifest": manifest, "manifest_sha256": sha_bytes(manifest_raw),
            "bundle_root_name": bundle_root_name,
            "bundle_receipt_sha256": receipt_sha,
            "member_count": len(expected_files)}


def verify_materialized_bundle(bundle_dir: Path, expected_manifest_sha: str,
                               current_freeze_sha: str, current_build_sha: str) -> dict:
    """Verify an already materialized selected bundle without changing it."""
    manifest_path = bundle_dir / "selected-files.sha256.json"
    manifest, raw = read_json(manifest_path)
    actual_manifest_sha = sha_bytes(raw)
    if actual_manifest_sha != expected_manifest_sha:
        raise ValueError("materialized bundle selected-manifest SHA mismatch")
    if (manifest.get("source_freeze_manifest_sha256", manifest.get("source_freeze_sha256"))
            not in (None, current_freeze_sha)
            or manifest.get("canonical_build_manifest_sha256") != current_build_sha):
        raise ValueError("materialized bundle is not bound to selected freeze/build")
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) > 100_000:
        raise ValueError("materialized bundle file list is malformed")
    seen: set[str] = set()
    root = bundle_dir.resolve(strict=True)
    for row in files:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            raise ValueError("malformed selected bundle file row")
        rel = safe_rel(row["path"])
        if rel.as_posix() in seen:
            raise ValueError("duplicate selected bundle path")
        seen.add(rel.as_posix())
        target = root
        for part in rel.parts:
            target = target / part
            if target.is_symlink():
                raise ValueError(f"selected bundle path traverses symlink: {rel}")
        target = target.resolve(strict=True)
        target.relative_to(root)
        if (not target.is_file() or target.stat().st_size != row.get("bytes")
                or sha_file(target) != row.get("sha256")):
            raise ValueError(f"selected bundle file identity mismatch: {rel}")
    return {"manifest": manifest, "manifest_sha256": actual_manifest_sha,
            "bundle_root_name": bundle_dir.name, "bundle_receipt_sha256": None,
            "member_count": len(files), "classification": "MATERIALIZED_SELECTED_BUNDLE"}


def materialize_frozen_source_closure(source_root: Path, freeze_path: Path,
                                      freeze_rows: dict[str, dict], freeze_sha: str) -> dict:
    if sha_file(freeze_path) != freeze_sha:
        raise ValueError("source-freeze JSON does not match selected identity")
    selected = []
    for rel, row in freeze_rows.items():
        if (PurePosixPath(rel).name in {"Cargo.toml", "Cargo.lock"}
                or (rel.startswith("python/") and rel.endswith(".py"))
                or (rel.startswith(("src/", "crates/")) and rel.endswith((".rs", ".c")))
                or rel.startswith("vendor/lambda_runtime-0.14.4/")):
            selected.append((rel, row))
    copied = []
    for rel, row in sorted(selected):
        pure = safe_rel(rel)
        source = ROOT.joinpath(*pure.parts)
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"frozen fixture source is unavailable: {rel}")
        if source.stat().st_size != row.get("bytes") or sha_file(source) != row.get("sha256"):
            raise ValueError(f"working fixture source differs from selected freeze: {rel}")
        target = source_root.joinpath(*pure.parts)
        if target.exists() or target.is_symlink():
            if target.is_symlink() or not target.is_file() or sha_file(target) != row.get("sha256"):
                raise ValueError(f"materialized bundle source conflicts with freeze: {rel}")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        copied.append({"path": rel, "bytes": row["bytes"], "sha256": row["sha256"]})
    return {"source_freeze_sha256": freeze_sha, "files": copied}


def validate_pressure_build(build_dir: Path, candidate_source: Path,
                            freeze_rows: dict[str, dict], freeze_sha: str,
                            canonical_build_sha: str, toolchain_path: Path) -> tuple[Path, dict]:
    receipt, receipt_raw = read_json(build_dir / "build-receipt.json")
    if receipt.get("exit_code") != 0 or receipt.get("phase") != "supplemental_x86_crossbuild":
        raise ValueError("supplemental pressure probe build receipt is not successful")
    if (receipt.get("source_freeze_sha256") != freeze_sha
            or receipt.get("canonical_build_manifest", {}).get("sha256") != canonical_build_sha):
        raise ValueError("pressure probe build is not bound to the selected freeze/canonical build")
    toolchain, _ = read_json(toolchain_path)
    if receipt.get("toolchain_manifest", {}).get("sha256") != sha_file(toolchain_path):
        raise ValueError("pressure probe build toolchain manifest is not current")
    for key in ("cargo_lambda_executable", "zig_executable"):
        expected = toolchain.get("tools", {}).get(key, {})
        actual = receipt.get("pinned_tools", {}).get(key, {})
        if any(actual.get(field) != expected.get(field) for field in ("path", "bytes", "sha256")):
            raise ValueError(f"pressure probe build has mismatched pinned tool identity: {key}")
        tool_path = ROOT / expected.get("path", "")
        if (tool_path.is_symlink() or not tool_path.is_file()
                or tool_path.stat().st_size != expected.get("bytes")
                or sha_file(tool_path) != expected.get("sha256")):
            raise ValueError(f"current pinned build tool is unavailable or changed: {key}")
    if (receipt.get("cargo_version") != toolchain.get("cargo_version")
            or receipt.get("rustc_version") != toolchain.get("rustc_version")
            or receipt.get("zig_version") != toolchain.get("zig_version")):
        raise ValueError("pressure probe build tool versions differ from the pinned toolchain")
    outputs = receipt.get("binary_outputs")
    if not isinstance(outputs, list) or len(outputs) != 1:
        raise ValueError("expected exactly one supplemental pressure probe output")
    output = outputs[0]
    rel = safe_rel(output.get("path", ""))
    binary = (build_dir / Path(*rel.parts)).resolve(strict=True)
    binary.relative_to(build_dir.resolve(strict=True))
    if (not binary.is_file() or binary.stat().st_size != output.get("size_bytes")
            or sha_file(binary) != output.get("sha256")):
        raise ValueError("pressure probe binary differs from its build receipt")
    before, _ = read_json_array(build_dir / "source-hashes-before.json")
    after, _ = read_json_array(build_dir / "source-hashes-after.json")
    snapshot_root = build_dir / "source-snapshot"
    snapshot_manifest, _ = read_json(snapshot_root / "snapshot-manifest.json")
    if (before != after or len(before) != 18 or snapshot_manifest.get("files") != before
            or snapshot_manifest.get("source_count") != 18
            or snapshot_manifest.get("matched_build_before_after") is not True):
        raise ValueError("supplemental probe build inputs lack a stable 18-file source snapshot")
    shared, harness = [], []
    probe_source = None
    for row in before:
        source_rel = safe_rel(row.get("path", ""))
        copied = snapshot_root.joinpath(*source_rel.parts)
        if not copied.is_file() or sha_file(copied) != row.get("sha256"):
            raise ValueError(f"supplemental probe source snapshot mismatch: {source_rel}")
        if source_rel.parts[0] in ("src", "crates"):
            frozen = freeze_rows.get(source_rel.as_posix())
            bundle_source = candidate_source.joinpath(*source_rel.parts)
            if (not frozen or frozen.get("sha256") != row.get("sha256")
                    or not bundle_source.is_file() or sha_file(bundle_source) != row.get("sha256")):
                raise ValueError(f"supplemental production source is not current-freeze-bound: {source_rel}")
            shared.append(row)
        elif source_rel.parts[0] == "evidence":
            harness.append(row)
            if source_rel.as_posix().endswith("/probe/src/main.rs"):
                probe_source = copied
        else:
            raise ValueError(f"unexpected supplemental probe input role: {source_rel}")
    if len(shared) != 14 or len(harness) != 4:
        raise ValueError("expected 14 current frozen production inputs and 4 supplemental harness inputs")
    if probe_source is None:
        raise ValueError("supplemental probe main source missing from the four harness inputs")
    probe_project = probe_source.parent.parent
    probe_manifest = probe_project / "Cargo.toml"
    probe_lock = probe_project / "Cargo.lock"
    if (not probe_manifest.is_file() or not probe_lock.is_file()
            or not any(row.get("path") == str(probe_manifest.relative_to(snapshot_root)) for row in before)
            or not any(row.get("path") == str(probe_lock.relative_to(snapshot_root)) for row in before)):
        raise ValueError("supplemental probe manifest/lock are absent from the build input snapshot")
    return binary, {"build_receipt_sha256": sha_bytes(receipt_raw),
                    "binary": {"path": str(binary), "bytes": binary.stat().st_size,
                               "sha256": sha_file(binary)},
                    "probe_source_path": str(probe_source),
                    "probe_source_sha256": sha_file(probe_source),
                    "probe_manifest_path": str(probe_manifest),
                    "probe_manifest_sha256": sha_file(probe_manifest),
                    "probe_lock_path": str(probe_lock),
                    "probe_lock_sha256": sha_file(probe_lock),
                    "build_input_count": len(before), "production_input_count": len(shared),
                    "supplemental_harness_input_count": len(harness),
                    "source_snapshot_manifest_sha256": sha_file(snapshot_root / "snapshot-manifest.json"),
                    "before_after_equal": True}


def read_json_array(path: Path) -> tuple[list, bytes]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"expected bounded regular JSON array: {path}")
    raw = path.read_bytes()
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ValueError(f"expected JSON array: {path}")
    return value, raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-dir", type=Path, required=True)
    parser.add_argument("--bundle-archive", type=Path)
    parser.add_argument("--bundle-manifest-sha256", required=True)
    parser.add_argument("--pressure-build", type=Path, required=True)
    parser.add_argument("--freeze-json", type=Path, required=True)
    parser.add_argument("--canonical-build-manifest", type=Path, required=True)
    parser.add_argument("--canonical-build-manifest-sha256", required=True)
    parser.add_argument("--probe-identity", type=Path, required=True)
    parser.add_argument("--probe-identity-sha256", required=True)
    parser.add_argument("--canonical-build-action", type=Path, required=True)
    parser.add_argument("--probe-build-action", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--candidate-id", default="bounded-drain-full-truststore-current-v1")
    args = parser.parse_args()

    freeze_path = args.freeze_json.resolve(strict=True)
    build_path = args.canonical_build_manifest.resolve(strict=True)
    probe_path = args.probe_identity.resolve(strict=True)
    freeze, freeze_raw = read_json(freeze_path)
    build, build_raw = read_json(build_path)
    probe, probe_raw = read_json(probe_path)
    canonical_action_path = args.canonical_build_action.resolve(strict=True)
    probe_action_path = args.probe_build_action.resolve(strict=True)
    canonical_action, canonical_action_raw = read_json(canonical_action_path)
    probe_action, probe_action_raw = read_json(probe_action_path)
    freeze_sha, build_sha, probe_sha = map(sha_bytes, (freeze_raw, build_raw, probe_raw))
    if (freeze_sha != EXPECTED_FREEZE_SHA
            or build_sha != args.canonical_build_manifest_sha256
            or build_sha != EXPECTED_BUILD_SHA
            or probe_sha != args.probe_identity_sha256
            or build.get("schema_version") != 5 or build.get("source_freeze_sha256") != freeze_sha
            or probe.get("status") != "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED"
            or probe.get("source_freeze_sha256") != freeze_sha
            or probe.get("canonical_build_manifest_sha256") != build_sha
            or canonical_action.get("exit_code") != 0
            or not isinstance(canonical_action.get("action_id"), str)
            or probe_action.get("status") != "SUCCEEDED"
            or not isinstance(probe_action.get("action_id"), str)):
        raise ValueError("current source/build/probe identities are not mutually bound")
    from campaign import gate_is_current, require_gate
    if not gate_is_current(ROOT, "build"):
        raise ValueError("current build gate is no longer current")
    current_build_receipt = ROOT / require_gate(ROOT, "build")["receipt_path"]
    if (sha_bytes(canonical_action_raw) != sha_file(current_build_receipt)
            or probe.get("build_binding", {}).get("build_gate_receipt_sha256")
            != sha_file(current_build_receipt)):
        raise ValueError("candidate canonical build action is not the current build-gate receipt")
    probe_identity_rel = probe_path.relative_to(ROOT).as_posix()
    probe_action_outputs = {row.get("path"): row for row in probe_action.get("outputs", [])
                            if isinstance(row, dict) and isinstance(row.get("path"), str)}
    identity_output = probe_action_outputs.get(probe_identity_rel, {})
    if (identity_output.get("sha256") != probe_sha
            or identity_output.get("bytes") != len(probe_raw)):
        raise ValueError("protocol probe action does not bind the selected probe identity receipt")
    for name, binary in probe.get("probe_binaries", {}).items():
        if not isinstance(binary, dict):
            raise ValueError(f"probe identity has malformed binary row: {name}")
        action_row = probe_action_outputs.get(binary.get("path"), {})
        if (action_row.get("sha256") != binary.get("sha256")
                or action_row.get("bytes") != binary.get("bytes")):
            raise ValueError(f"protocol probe action does not bind binary identity: {name}")

    extract_dir = args.output.parent / (args.output.name + ".bundle-extract-tmp")
    if args.bundle_archive is not None:
        bundle_receipt, bundle_receipt_raw = read_json(args.bundle_dir / "bundle-receipt.json")
        bundle_payload = extract_bundle(args.bundle_archive, bundle_receipt.get("bundle_sha256"),
                                        bundle_receipt.get("bundle_bytes"), extract_dir)
    else:
        if args.bundle_dir.is_symlink() or not args.bundle_dir.is_dir():
            raise ValueError("materialized bundle must be a regular directory")
        if extract_dir.exists() or extract_dir.is_symlink():
            raise FileExistsError(f"temporary bundle staging path must be new: {extract_dir}")
        extract_dir.mkdir(parents=True)
        staged_bundle = extract_dir / args.bundle_dir.name
        shutil.copytree(args.bundle_dir, staged_bundle, symlinks=True)
        bundle_receipt, bundle_receipt_raw = {}, b""
        bundle_payload = None
    try:
        if bundle_payload is not None:
            bundle_info = verify_bundle(args.bundle_dir, bundle_payload, bundle_receipt,
                                        sha_bytes(bundle_receipt_raw), freeze_sha, build_sha, probe_sha,
                                        args.bundle_manifest_sha256)
            bundle_root = extract_dir / bundle_info["bundle_root_name"]
        else:
            bundle_root = extract_dir / args.bundle_dir.name
            bundle_info = verify_materialized_bundle(bundle_root, args.bundle_manifest_sha256,
                                                     freeze_sha, build_sha)
        freeze_rows = {row.get("path"): row for row in freeze.get("artifacts", [])
                       if isinstance(row, dict) and isinstance(row.get("path"), str)}
        source_root = bundle_root / "source"
        frozen_source_manifest = materialize_frozen_source_closure(source_root, freeze_path,
                                                                   freeze_rows, freeze_sha)
        pressure_binary, pressure_info = validate_pressure_build(args.pressure_build.resolve(strict=True),
                                                                   source_root, freeze_rows,
                                                                   freeze_sha, build_sha,
                                                                   ROOT / "config/build-toolchain.json")
        if args.output.exists() or args.output.is_symlink():
            raise ValueError("candidate output already exists; preserve prior evidence")
    except BaseException:
        shutil.rmtree(extract_dir, ignore_errors=True)
        raise

    args.output.mkdir(parents=True)
    try:
        shutil.copytree(bundle_root, args.output, dirs_exist_ok=True)
        identities = args.output / "build-identities"
        identities.mkdir(exist_ok=True)
        shutil.copyfile(freeze_path, identities / "source-freeze.json")
        shutil.copyfile(build_path, identities / "canonical-build-manifest.json")
        shutil.copyfile(args.canonical_build_action, identities / "canonical-build-action.json")
        shutil.copyfile(args.probe_identity, identities / "probe-identity.json")
        shutil.copyfile(args.probe_build_action, identities / "probe-build-action.json")
        (identities / "fixture-source-freeze-manifest.json").write_text(
            json.dumps(frozen_source_manifest, indent=2, sort_keys=True) + "\n")
        supplemental = args.output / "supplemental"
        supplemental.mkdir()
        shutil.copyfile(pressure_binary, supplemental / "pressure-probe-x86_64")
        (supplemental / "pressure-probe-x86_64").chmod(0o755)
        for source, name in (
            (TEMPLATE / "harness/pressure_v4_protocol_fixture.py", "pressure_v4_protocol_fixture.py"),
            (TEMPLATE / "host-tools/candidate_process_sampler.py", "candidate_process_sampler.py"),
            (TEMPLATE / "verifier/verify_pressure_v4_archive.py", "verify_pressure_v4_archive.py"),
            (TEMPLATE / "guest_full_truststore_v1.sh",
             "guest_full_truststore_v1.sh"),
            (HERE / "adaptation-provenance.json",
             "full-truststore-adaptation-provenance.json"),
        ):
            shutil.copyfile(source, supplemental / name)
        shutil.copytree(args.pressure_build / "source-snapshot", supplemental / "pressure-source-snapshot")
        probe_project = supplemental / "pressure-probe-source"
        (probe_project / "src").mkdir(parents=True)
        shutil.copyfile(Path(pressure_info["probe_source_path"]), probe_project / "src/main.rs")
        shutil.copyfile(Path(pressure_info["probe_manifest_path"]), probe_project / "Cargo.toml")
        shutil.copyfile(Path(pressure_info["probe_lock_path"]), probe_project / "Cargo.lock")
        shutil.copyfile(args.pressure_build / "build-receipt.json", supplemental / "pressure-build-receipt.json")
        shutil.copyfile(args.pressure_build / "source-hashes-before.json", supplemental / "pressure-source-hashes-before.json")
        shutil.copyfile(args.pressure_build / "source-hashes-after.json", supplemental / "pressure-source-hashes-after.json")
        for source in (TEMPLATE / "harness/pressure_v4_protocol_fixture.py",
                       TEMPLATE / "host-tools/candidate_process_sampler.py",
                       TEMPLATE / "verifier/verify_pressure_v4_archive.py",
                       TEMPLATE / "guest_full_truststore_v1.sh",
                       HERE / "adaptation-provenance.json",
                       Path(pressure_info["probe_source_path"]),
                       Path(pressure_info["probe_manifest_path"]),
                       Path(pressure_info["probe_lock_path"])):
            if not source.is_file():
                raise ValueError(f"required current-pressure harness/source input missing: {source}")
        guest_text = (supplemental / "guest_full_truststore_v1.sh").read_text()
        fixture_text = (supplemental / "pressure_v4_protocol_fixture.py").read_text()
        required_guest_contract = (
            "--binary /input/telemetry-limit-launcher",
            "--probe-binary /input/pressure-probe",
            "--supplemental-probe-source /input/pressure-probe-source/src/main.rs",
            "dst=/opt/granular-telemetry/telemetry-extension,readonly",
            "dst=/input/telemetry-limit-launcher,readonly",
            "dst=/input/pressure-probe,readonly",
            "'files':len(rows)",
            "'launcher_sha256':indexed['binaries/telemetry-limit-launcher']['sha256']",
            "'gate_harness_sha256':fixture",
            "'helper_rust_allocator_bytes':32505856",
            "'worker_fixed_heap_bytes':16777216",
            "'producer_arena_bytes':m['limits']['producer_arena_bytes']",
            "'producer_wait_ms':m['limits']['producer_wait_ms']",
            "--env PYTHONPATH=/sources/python",
            "QUALIFICATION_CONTAINER_IMAGE=\"$IMAGE\"",
            "container-image-inspect.json",
        )
        if any(fragment not in guest_text for fragment in required_guest_contract):
            raise ValueError("guest recipe does not satisfy the pressure fixture/verifier input contract")
        if ("parser.add_argument(\"--binary\"" not in fixture_text
                or "subprocess.Popen([str(extension)]" not in fixture_text
                or "repo / \"python/actions.py\"" not in fixture_text
                or "repo / \"python/telemetry_memory_fixture.py\"" not in fixture_text
                or "Path(__file__).resolve().parent / \"actions.py\"" in fixture_text
                or "Path(__file__).resolve().parent / \"telemetry_memory_fixture.py\"" in fixture_text
                or "--preflight-only" not in fixture_text
                or "DEFAULT_CA_BUNDLE = Path(\"/etc/ssl/certs/ca-certificates.crt\")" not in fixture_text
                or "ssl.create_default_context(cafile=str(combined_truststore))" not in fixture_text
                or "Path(f\"/proc/{extension_process.pid}/environ\")" not in fixture_text):
            raise ValueError("pressure fixture no longer starts exactly the supplied launcher binary")
        selected_manifest = json.loads((args.output / "selected-files.sha256.json").read_text())
        canonical_probe_binaries = {}
        for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
            record = probe.get("probe_binaries", {}).get(name)
            if not isinstance(record, dict):
                raise ValueError(f"current probe identity lacks {name}")
            source = Path(record.get("path", "")).resolve(strict=True)
            if source.stat().st_size != record.get("bytes") or sha_file(source) != record.get("sha256"):
                raise ValueError(f"probe binary differs from current identity: {name}")
            shutil.copyfile(source, args.output / "binaries" / name)
            (args.output / "binaries" / name).chmod(0o755)
            canonical_probe_binaries[name] = {"bytes": record["bytes"], "sha256": record["sha256"]}
        source_manifest_rows = []
        for path in sorted(args.output.rglob("*")):
            if path.is_file() and not path.is_symlink() and path.name != "candidate-manifest.json":
                source_manifest_rows.append({"path": path.relative_to(args.output).as_posix(),
                                             "bytes": path.stat().st_size, "sha256": sha_file(path)})
        candidate_manifest = {
            "schema_version": 1,
            "candidate_id": args.candidate_id,
            "classification": "NOT_CANONICAL_NOT_ADMISSION",
            "admission_eligible": False,
            "scope": "SUPPLEMENTAL_PRESSURE_PROTOCOL_CANDIDATE_ONLY",
            "source_freeze_sha256": freeze_sha,
            "canonical_build_manifest_sha256": build_sha,
            "probe_identity_receipt_sha256": probe_sha,
            "canonical_build_action_sha256": sha_bytes(canonical_action_raw),
            "canonical_build_action_id": canonical_action["action_id"],
            "probe_build_action_sha256": sha_bytes(probe_action_raw),
            "probe_build_action_id": probe_action["action_id"],
            "bundle_receipt_sha256": bundle_info["bundle_receipt_sha256"],
            "bundle_selected_manifest_sha256": bundle_info["manifest_sha256"],
            "pressure_probe_build": pressure_info,
            "canonical_build": {key: build.get(key) for key in
                                ("package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
                                 "extension_sha256", "launcher_sha256")},
            "pressure_harness": {"fixture_sha256": sha_file(supplemental / "pressure_v4_protocol_fixture.py"),
                                 "sampler_sha256": sha_file(supplemental / "candidate_process_sampler.py"),
                                 "verifier_sha256": sha_file(supplemental / "verify_pressure_v4_archive.py"),
                                 "guest_recipe_sha256": sha_file(supplemental / "guest_full_truststore_v1.sh"),
                                 "truststore_provenance_sha256": sha_file(supplemental / "full-truststore-adaptation-provenance.json"),
                                 "container_image": "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d",
                                 "classification": "SUPPLEMENTAL_EVIDENCE_NOT_PRODUCTION_SOURCE"},
            "limits": {"worker_heap_bytes": 16 * 1024 * 1024,
                       "producer_arena_bytes": 4 * 1024 * 1024,
                       "producer_wait_ms": 100,
                       "helper_rust_allocator_bytes": 31 * 1024 * 1024,
                       "helper_address_space_bytes": 40 * 1024 * 1024,
                       "chunk_bytes": 8 * 1024 * 1024,
                       "trace_cap_bytes": 16 * 1024**3},
            "canonical_probe_binaries": canonical_probe_binaries,
            "probe_binaries": canonical_probe_binaries,
            "files": source_manifest_rows,
        }
        manifest_raw = (json.dumps(candidate_manifest, indent=2, sort_keys=True) + "\n").encode()
        (args.output / "candidate-manifest.json").write_bytes(manifest_raw)
        receipt = {"schema_version": 1, "status": "CANDIDATE_ASSEMBLED_NOT_LAUNCHED",
                   "classification": "NOT_CANONICAL_NOT_ADMISSION", "admission_eligible": False,
                   "candidate_id": args.candidate_id,
                   "candidate_manifest_sha256": sha_bytes(manifest_raw),
                   "source_freeze_sha256": freeze_sha,
                   "canonical_build_manifest_sha256": build_sha,
                   "probe_identity_receipt_sha256": probe_sha,
                   "bundle": bundle_info, "pressure_probe": pressure_info,
                   "preparer_script": {"path": str(Path(__file__).resolve()),
                                       "bytes": Path(__file__).stat().st_size,
                                       "sha256": sha_file(Path(__file__).resolve())},
                   "output_path": str(args.output), "vm_launched": False,
                   "docker_started": False, "execution_status": "NOT_RUN"}
        (args.output / "candidate-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        print(json.dumps(receipt, sort_keys=True))
        return 0
    except BaseException:
        # Preserve the partial candidate for inspection; never silently delete evidence.
        raise
    finally:
        shutil.rmtree(extract_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
