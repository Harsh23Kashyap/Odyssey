#!/usr/bin/env python3
"""Create an immutable full-truststore source/package/binary input bundle for the selected current build."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[5]
OUT = ROOT / "evidence/build/full-truststore-v1"
FREEZE = ROOT / "evidence/source/freeze.json"
BUILD_MANIFEST = ROOT / "evidence/build/manifest.json"
PROBE_RECEIPT = ROOT / "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/protocol-build-output-current/protocol-current-binary-identity.json"
EXPECTED_FREEZE_SHA = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
EXPECTED_BUILD_SHA = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
sys.path.insert(0, str(ROOT / "python"))
FIXTURE_IMAGE = "python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        value = json.load(f)
    if not isinstance(value, dict):
        raise ValueError("EXPECTED_JSON_OBJECT:" + str(path))
    return value


def exact_repo_file_reference(root: Path, value: object, relative_path: str) -> bool:
    """Match an action input by resolved repository identity, never by suffix."""
    if not isinstance(value, str) or not value:
        return False
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = root / candidate
    expected = root / relative_path
    try:
        resolved_candidate = candidate.resolve(strict=True)
        resolved_expected = expected.resolve(strict=True)
        resolved_candidate.relative_to(root.resolve(strict=True))
    except (OSError, ValueError):
        return False
    return (resolved_candidate == resolved_expected and resolved_candidate.is_file()
            and not candidate.is_symlink() and not expected.is_symlink())


def action_input_rows(action: dict, root: Path, relative_path: str) -> list[dict]:
    return [row for row in (action.get("inputs") or [])
            if isinstance(row, dict)
            and exact_repo_file_reference(root, row.get("path"), relative_path)]


def action_path_matches(root: Path, path: Path, action: dict) -> bool:
    action_id = action.get("action_id")
    if not isinstance(action_id, str) or not action_id or Path(action_id).name != action_id:
        return False
    expected = root / "evidence/actions" / action_id / "terminal.json"
    try:
        return path.resolve(strict=True) == expected.resolve(strict=True)
    except OSError:
        return False


def require_action_matches(action: dict, *, action_kind: str, root: Path,
                           freeze_sha: str, build_sha: str | None = None,
                           probe_receipt_path: Path | None = None) -> None:
    if action.get("status") != "SUCCEEDED" or action.get("exit_code") != 0:
        raise ValueError(action_kind + "_ACTION_NOT_SUCCESSFUL")
    cwd = action.get("cwd")
    if not isinstance(cwd, str) or Path(cwd).resolve() != root.resolve():
        raise ValueError(action_kind + "_ACTION_CWD_MISMATCH")
    argv = action.get("argv")
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise ValueError(action_kind + "_ACTION_ARGV_MISSING")
    joined = "\0".join(argv)
    action_context = joined + "\0" + str(action.get("why", ""))
    if action_kind == "CANONICAL_BUILD":
        if (not any(exact_repo_file_reference(root, part, "python/campaign.py") for part in argv)
                or argv[-1:] != ["build"]
                or action.get("operation") != "build"
                or action.get("result", {}).get("status") != "BUILT_NOT_DEPLOYED"):
            raise ValueError("CANONICAL_BUILD_ACTION_COMMAND_OR_RESULT_MISMATCH")
        if not isinstance(build_sha, str) or build_sha != EXPECTED_BUILD_SHA:
            raise ValueError("CANONICAL_BUILD_EXPECTED_MANIFEST_PIN_MISMATCH")
        outputs = action.get("outputs") or []
        freeze_outputs = [row for row in outputs if isinstance(row, dict)
                          and exact_repo_file_reference(root, row.get("path"), "evidence/source/freeze.json")]
        if len(freeze_outputs) != 1 or freeze_outputs[0].get("sha256") != freeze_sha:
            raise ValueError("CANONICAL_BUILD_ACTION_DOES_NOT_BIND_FREEZE_OUTPUT")
        manifest_outputs = [row for row in outputs if isinstance(row, dict)
                            and exact_repo_file_reference(root, row.get("path"), "evidence/build/manifest.json")]
        if len(manifest_outputs) != 1 or manifest_outputs[0].get("sha256") != build_sha:
            raise ValueError("CANONICAL_BUILD_ACTION_DOES_NOT_BIND_MANIFEST")
    else:
        expected_script = "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/build_current_protocol_probes.py"
        build_flag_index = argv.index("--expected-build-manifest-sha256") if "--expected-build-manifest-sha256" in argv else -1
        if (action.get("operation") != "build-current-x86-protocol-probes"
                or not any(exact_repo_file_reference(root, part, expected_script) for part in argv)
                or build_flag_index < 0
                or argv[build_flag_index + 1:build_flag_index + 2] != [build_sha]):
            raise ValueError("PROBE_BUILD_ACTION_COMMAND_MISMATCH")
        script_path = root / expected_script
        if script_path.is_symlink() or not script_path.is_file():
            raise ValueError("PROBE_BUILD_SCRIPT_NOT_REGULAR")
        script_rows = action_input_rows(action, root, expected_script)
        if len(script_rows) != 1 or script_rows[0].get("sha256") != sha(script_path):
            raise ValueError("PROBE_BUILD_ACTION_DOES_NOT_BIND_CURRENT_BUILDER_SCRIPT")
        if probe_receipt_path is None or not probe_receipt_path.is_file():
            raise ValueError("PROBE_RECEIPT_MISSING_FOR_ACTION_BINDING")
        expected_inputs = {"evidence/source/freeze.json": freeze_sha,
                           "evidence/build/manifest.json": build_sha}
        for path, checksum in expected_inputs.items():
            matches = action_input_rows(action, root, path)
            if len(matches) != 1 or matches[0].get("sha256") != checksum:
                raise ValueError("PROBE_BUILD_ACTION_INPUT_IDENTITY_MISMATCH:" + path)
        if action.get("result", {}).get("status") != "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED":
            raise ValueError("PROBE_BUILD_ACTION_RESULT_STATUS_MISMATCH")


def selected_sources(freeze_obj: dict) -> tuple[list[str], dict]:
    entries = {row["path"]: row for row in freeze_obj["artifacts"]}
    paths = {p for p in entries if p.startswith("python/") and p.endswith(".py")}
    paths |= {p for p in entries if p.startswith(("src/", "crates/"))}
    fixed = (
        ".cargo/config.toml", "Cargo.lock", "Cargo.toml", "config/build-toolchain.json",
        "config/measurement-contract.json", "config/model-protocol.json",
        "config/telemetry-allocation-contract-v2.json", "config/telemetry-memory-pool-v1.json",
        "config/worker-measurement-catalog.json", "config/workloads.json",
        "vendor/instrumented-hook-catalog.json", "vendor/instrumented-source-manifest.json",
        "vendor/upstream-source-manifest.json",
    )
    paths |= {p for p in fixed if p in entries}
    paths |= {p for p in entries if p.startswith("config/sql/") and p.endswith(".sql")}
    paths |= {p for p in entries if p.startswith("vendor/lambda_runtime-0.14.4/")}
    catalog_row = entries.get("vendor/instrumented-hook-catalog.json")
    if not catalog_row:
        raise ValueError("FROZEN_INSTRUMENTED_HOOK_CATALOG_MISSING")
    catalog = json.loads((ROOT / catalog_row["archived_path"]).read_bytes())
    for location in catalog.get("source_locations", []):
        name = "vendor/" + location["file"]
        if name not in entries:
            raise ValueError("HOOK_SOURCE_NOT_IN_FREEZE:" + name)
        paths.add(name)
    if paths - entries.keys():
        raise ValueError("SELECTED_SOURCE_MISSING_FROM_FREEZE")
    return sorted(paths), entries


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-action", required=True, help="repo-relative evidence/actions/<id>/terminal.json")
    parser.add_argument("--probe-action", required=True, help="repo-relative evidence/actions/<id>/terminal.json")
    parser.add_argument(
        "--probe-receipt",
        default="evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/full-truststore-v1/"
        "protocol-build-output-current/protocol-current-binary-identity.json",
    )
    args = parser.parse_args()
    build_action_path = ROOT / args.build_action
    probe_action_path = ROOT / args.probe_action
    probe_receipt_path = ROOT / args.probe_receipt
    freeze_bytes = FREEZE.read_bytes()
    freeze_sha = sha_bytes(freeze_bytes)
    freeze_obj = json.loads(freeze_bytes)
    build_bytes = BUILD_MANIFEST.read_bytes()
    build = json.loads(build_bytes)
    if probe_receipt_path.is_symlink() or not probe_receipt_path.is_file():
        raise ValueError("PROBE_IDENTITY_RECEIPT_NOT_REGULAR")
    probe_bytes = probe_receipt_path.read_bytes()
    probe = json.loads(probe_bytes)
    build_action, probe_action = load(build_action_path), load(probe_action_path)
    if not action_path_matches(ROOT, build_action_path, build_action):
        raise ValueError("CANONICAL_BUILD_ACTION_PATH_ID_MISMATCH")
    from campaign import gate_is_current, require_gate
    if not gate_is_current(ROOT, "build"):
        raise ValueError("CURRENT_BUILD_GATE_REQUIRED")
    current_build_receipt_path = ROOT / require_gate(ROOT, "build")["receipt_path"]
    if build_action_path.resolve(strict=True) != current_build_receipt_path.resolve(strict=True):
        raise ValueError("CANONICAL_BUILD_ACTION_IS_NOT_CURRENT_GATE_RECEIPT")
    if not action_path_matches(ROOT, probe_action_path, probe_action):
        raise ValueError("PROBE_BUILD_ACTION_PATH_ID_MISMATCH")
    require_action_matches(build_action, action_kind="CANONICAL_BUILD", root=ROOT,
                           freeze_sha=freeze_sha, build_sha=sha_bytes(build_bytes))
    require_action_matches(probe_action, action_kind="PROBE_BUILD", root=ROOT,
                           freeze_sha=freeze_sha, build_sha=sha_bytes(build_bytes),
                           probe_receipt_path=probe_receipt_path)
    probe_identity_rel = probe_receipt_path.relative_to(ROOT).as_posix()
    probe_outputs = [row for row in probe_action.get("outputs", []) if isinstance(row, dict)
                     and exact_repo_file_reference(ROOT, row.get("path"), probe_identity_rel)]
    if (len(probe_outputs) != 1 or probe_outputs[0].get("bytes") != len(probe_bytes)
            or probe_outputs[0].get("sha256") != sha_bytes(probe_bytes)):
        raise ValueError("PROBE_ACTION_DOES_NOT_BIND_IDENTITY_RECEIPT_BYTES")
    output_rows = {}
    for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
        binary = probe.get("probe_binaries", {}).get(name)
        if isinstance(binary, dict):
            matches = [row for row in probe_action.get("outputs", []) if isinstance(row, dict)
                       and exact_repo_file_reference(ROOT, row.get("path"), binary.get("path", ""))]
            if len(matches) == 1:
                output_rows[binary["path"]] = matches[0]
    for name in ("remote_trace_probe", "remote_query_probe", "runtime_response_probe"):
        binary = probe.get("probe_binaries", {}).get(name)
        if not isinstance(binary, dict):
            raise ValueError("PROBE_RECEIPT_MISSING_BINARY:" + name)
        output = output_rows.get(binary.get("path"), {})
        if output.get("bytes") != binary.get("bytes") or output.get("sha256") != binary.get("sha256"):
            raise ValueError("PROBE_ACTION_DOES_NOT_BIND_BINARY_BYTES:" + name)
    if (sha_bytes(build_bytes) != EXPECTED_BUILD_SHA or freeze_sha != EXPECTED_FREEZE_SHA
            or build.get("schema_version") != 5 or build.get("source_freeze_sha256") != freeze_sha
            or probe.get("status") != "BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED"
            or probe.get("source_freeze_sha256") != freeze_sha
            or probe.get("canonical_build_manifest_sha256") != sha_bytes(build_bytes)):

        raise ValueError("BUILD_OR_PROBE_RECEIPT_NOT_BOUND_TO_CURRENT_CANONICAL_FREEZE")
    if sha(BUILD_MANIFEST) != sha_bytes(build_bytes) or sha(FREEZE) != freeze_sha:
        raise ValueError("IDENTITY_CHANGED_DURING_BUNDLE_PRECHECK")
    if OUT.exists() or OUT.is_symlink():
        raise ValueError("OUTPUT_EXISTS_PRESERVE_PRIOR_BUNDLE:" + str(OUT))

    selected, entries = selected_sources(freeze_obj)
    tmp_parent = Path(tempfile.mkdtemp(prefix="full-truststore-v1-", dir=ROOT / "evidence/build"))
    try:
        payload = tmp_parent / "full-truststore-v1"
        payload.mkdir()
        rows = []

        def add_bytes(rel: str, data: bytes, origin: str, source_path: str) -> None:
            target = payload / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            rows.append({"path": rel, "bytes": len(data), "sha256": sha_bytes(data),
                         "origin": origin, "source_path": source_path})

        for source_path in selected:
            frozen = entries[source_path]
            data = (ROOT / frozen["archived_path"]).read_bytes()
            current_path = ROOT / source_path
            if (len(data) != frozen["bytes"] or sha_bytes(data) != frozen["sha256"]
                    or not current_path.is_file() or sha(current_path) != frozen["sha256"]):
                raise ValueError("SOURCE_BYTES_DO_NOT_MATCH_FREEZE:" + source_path)
            add_bytes("source/" + source_path, data, "source_freeze", source_path)

        binaries = {}
        manifest_artifacts = {
            "bootstrap": (ROOT / "evidence/build/artifacts" / freeze_sha / "lambda/bootstrap/bootstrap",
                          build["bootstrap_sha256"], "canonical-build-manifest"),
            "telemetry_extension": (ROOT / "evidence/build/artifacts" / freeze_sha / "lambda/telemetry-extension/bootstrap",
                                    build["extension_sha256"], "canonical-build-manifest"),
            "telemetry_limit_launcher": (ROOT / "evidence/build/artifacts" / freeze_sha / "telemetry-limit-launcher",
                                         build["launcher_sha256"], "canonical-build-manifest"),
        }
        for name, (path, expected, origin) in manifest_artifacts.items():
            data = path.read_bytes()
            if sha_bytes(data) != expected:
                raise ValueError("CANONICAL_BINARY_HASH_MISMATCH:" + name)
            rel = "binaries/" + name.replace("_", "-")
            add_bytes(rel, data, origin, str(path.relative_to(ROOT)))
            (payload / rel).chmod(0o755)
            binaries[name] = {"path": rel, "bytes": len(data), "sha256": sha_bytes(data)}

        for name, record in probe["probe_binaries"].items():
            path = ROOT / record["path"]
            if "protocol-build-output-current" not in Path(record["path"]).parts:
                raise ValueError("PROBE_BINARY_NOT_FROM_ACTION_OUTPUT_002:" + name)
            data = path.read_bytes()
            if len(data) != record["bytes"] or sha_bytes(data) != record["sha256"]:
                raise ValueError("PROBE_BINARY_HASH_MISMATCH:" + name)
            rel = "binaries/" + name
            add_bytes(rel, data, "current-x86-protocol-probe-identity-receipt", record["path"])
            (payload / rel).chmod(0o755)
            binaries[name] = {"path": rel, "bytes": len(data), "sha256": sha_bytes(data)}

        packages = {}
        for key, (filename, expected_key) in {
            "worker_zip": ("worker.zip", "package_sha256"),
            "telemetry_layer_zip": ("telemetry-layer.zip", "telemetry_layer_sha256"),
        }.items():
            path = ROOT / "evidence/build/artifacts" / freeze_sha / filename
            data = path.read_bytes()
            expected = build[expected_key]
            if sha_bytes(data) != expected:
                raise ValueError("CANONICAL_PACKAGE_HASH_MISMATCH:" + key)
            rel = "canonical-packages/" + filename
            add_bytes(rel, data, "canonical-build-manifest", str(path.relative_to(ROOT)))
            packages[key] = {"path": rel, "bytes": len(data), "sha256": sha_bytes(data)}

        identity_files = {
            "source-freeze.json": ("evidence/source/freeze.json", freeze_bytes),
            "canonical-build-manifest.json": ("evidence/build/manifest.json", build_bytes),
            "full-truststore-current-protocol-binary-identity.json": (str(probe_receipt_path.relative_to(ROOT)), probe_bytes),
            "canonical-build-action.json": (str(build_action_path.relative_to(ROOT)), build_action_path.read_bytes()),
            "probe-build-action.json": (str(probe_action_path.relative_to(ROOT)), probe_action_path.read_bytes()),
            "build-toolchain.json": ("config/build-toolchain.json", (ROOT / "config/build-toolchain.json").read_bytes()),
        }
        for name, (source, data) in identity_files.items():
            add_bytes("build-identities/" + name, data, "build_identity", source)

        builder_bytes = Path(__file__).read_bytes()
        add_bytes("build-identities/prepare_full_truststore_bundle.py",
                  builder_bytes, "bundle_builder", str(Path(__file__).relative_to(ROOT)))

        source_link = {"schema_version": 1, "scope": "SELECTED_SOURCE_LINKED_TO_FULL_FREEZE",
                       "source_freeze_sha256": freeze_sha, "selected_source_file_count": len(selected),
                       "excluded": ["unrelated evidence", "credentials", "reserve data", "target directories"]}
        add_bytes("source-freeze-link.json", (json.dumps(source_link, indent=2, sort_keys=True) + "\n").encode(),
                  "generated_bundle_link", "")
        instructions = ("# Full-truststore x86 bundle\n\n"
                        f"Bound to source freeze `{freeze_sha}`, canonical build manifest `{sha_bytes(build_bytes)}`, "
                        f"and current x86 protocol probe identity `{sha_bytes(probe_bytes)}`. This input bundle is not runtime or "
                        "memory qualification. Use only with a separately regenerated actual-bootstrap fixture and "
                        "the reviewed no-NIC guest recipe.\n")
        add_bytes("QUALIFICATION-HOST.md", instructions.encode(), "generated_bundle_instructions", "")
        selected_manifest = {"schema_version": 4, "scope": "EXACT_CURRENT_FROZEN_SOURCE_CANONICAL_PACKAGE_AND_PROBES",
                             "source_freeze_sha256": freeze_sha,
                             "canonical_build_manifest_sha256": sha_bytes(build_bytes),
                             "probe_identity_receipt_sha256": sha_bytes(probe_bytes),
                             "pinned_fixture_image": FIXTURE_IMAGE,
                             "binaries": binaries, "packages": packages,
                             "files": sorted(rows, key=lambda row: row["path"])}
        selected_data = (json.dumps(selected_manifest, indent=2, sort_keys=True) + "\n").encode()
        add_bytes("selected-files.sha256.json", selected_data, "generated_bundle_manifest", "")

        archive_path = tmp_parent / "full-truststore-v1.tar.gz"
        with archive_path.open("wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz:
                with tarfile.open(fileobj=gz, mode="w|", format=tarfile.PAX_FORMAT) as archive:
                    for path in sorted(payload.rglob("*")):
                        if not path.is_file():
                            continue
                        info = archive.gettarinfo(str(path), arcname=path.relative_to(tmp_parent).as_posix())
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = 0
                        info.pax_headers = {}
                        with path.open("rb") as content:
                            archive.addfile(info, content)

        archive_sha = sha(archive_path)
        OUT.mkdir(parents=True)
        final_archive = OUT / archive_path.name
        shutil.copyfile(archive_path, final_archive)
        final_manifest = OUT / "selected-files.sha256.json"
        final_manifest.write_bytes(selected_data)
        receipt = {"schema_version": 1, "status": "BUNDLE_CREATED_NOT_EXECUTED",
                   "scope": "FULL_TRUSTSTORE_X86_FIXTURE_INPUT_ONLY",
                   "source_freeze_sha256": freeze_sha,
                   "canonical_build_manifest_sha256": sha_bytes(build_bytes),
                   "probe_identity_receipt_sha256": sha_bytes(probe_bytes),
                   "canonical_build_action_id": build_action["action_id"],
                   "probe_build_action_id": probe_action["action_id"],
                   "bundle_path": str(final_archive.relative_to(ROOT)),
                   "bundle_bytes": final_archive.stat().st_size, "bundle_sha256": sha(final_archive),
                   "archive_stream_sha256": archive_sha,
                   "selected_source_file_count": len(selected), "binaries": binaries, "packages": packages,
                   "selected_manifest_path": str(final_manifest.relative_to(ROOT)),
                   "selected_manifest_sha256": sha(final_manifest),
                   "builder_script_path": str(Path(__file__).relative_to(ROOT)),
                   "builder_script_sha256": sha_bytes(builder_bytes),
                   "execution_status": "NOT_RUN"}
        (OUT / "bundle-receipt.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
        shutil.copyfile(Path(__file__), OUT / "prepare_full_truststore_bundle.py")
        print(json.dumps(receipt, sort_keys=True))
    finally:
        shutil.rmtree(tmp_parent)


if __name__ == "__main__":
    main()
