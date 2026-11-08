#!/usr/bin/env python3
"""Record actual current/native source identities for a future controller-only patch."""
from __future__ import annotations

import ast
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
Q = Path("Q/runtime99-cohort-observer-transition-v1")
OUT = Q / "transition-preimage-audit-v1.json"
NATIVE_FREEZE_SHA = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
NATIVE_BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
NATIVE_INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
NATIVE_PACKAGE_SHA = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
NATIVE_LAYER_SHA = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
NATIVE_FIELDS = {
    "bootstrap_sha256": "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf",
    "extension_sha256": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
}
V8_BASE = Path("Q/runtime99-source-delta-v1")
SOURCE_CONTRACT = Path("Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json")
GATE_SOURCE = Path("python/current_native_qualification_transition.py")


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ref(rel: Path | str, *, max_bytes: int = 64 * 1024 * 1024) -> dict:
    rel = PurePosixPath(rel.as_posix() if isinstance(rel, Path) else rel)
    if rel.is_absolute() or rel.as_posix() != str(rel) or any(p in ("", ".", "..") for p in rel.parts):
        raise ValueError("UNSAFE_REF_PATH:" + str(rel))
    path = CAP.joinpath(*rel.parts)
    if path.is_symlink() or not path.is_file():
        raise ValueError("EXPECTED_REGULAR_FILE:" + rel.as_posix())
    stat0 = path.stat()
    if stat0.st_size > max_bytes:
        raise ValueError("REF_SIZE_CAP:" + rel.as_posix())
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    stat1 = path.stat()
    if (stat0.st_dev, stat0.st_ino, stat0.st_size, stat0.st_mtime_ns) != (
        stat1.st_dev, stat1.st_ino, stat1.st_size, stat1.st_mtime_ns
    ):
        raise ValueError("FILE_CHANGED_DURING_AUDIT:" + rel.as_posix())
    return {"path": rel.as_posix(), "bytes": stat1.st_size, "sha256": h.hexdigest(),
            "mode": stat1.st_mode & 0o777}


def json_ref(rel: Path | str, *, max_bytes: int = 64 * 1024 * 1024) -> tuple[dict, dict]:
    identity = ref(rel, max_bytes=max_bytes)
    value = json.loads((CAP / identity["path"]).read_text())
    if not isinstance(value, dict):
        raise ValueError("EXPECTED_JSON_OBJECT:" + identity["path"])
    return identity, value


def assigned_constant(path: Path, name: str):
    tree = ast.parse((CAP / path).read_text())
    values = {}

    def literal(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name) and node.id in values:
            return values[node.id]
        if isinstance(node, ast.Set):
            return {literal(item) for item in node.elts}
        if isinstance(node, (ast.List, ast.Tuple)):
            items = [literal(item) for item in node.elts]
            return items if isinstance(node, ast.List) else tuple(items)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("frozenset", "set"):
            if not node.args:
                return frozenset() if node.func.id == "frozenset" else set()
            return frozenset(literal(node.args[0])) if node.func.id == "frozenset" else set(literal(node.args[0]))
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return literal(node.left) | literal(node.right)
        raise ValueError("NON_LITERAL_CONSTANT:" + name)

    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            try:
                value = literal(node.value)
            except ValueError:
                continue
            for target in targets:
                if isinstance(target, ast.Name):
                    values[target.id] = value
                    if target.id == name:
                        return value
    raise ValueError("CONSTANT_MISSING_OR_NONLITERAL:" + name)


def main() -> int:
    if (CAP / OUT).exists() or (CAP / OUT).is_symlink():
        raise ValueError("OUTPUT_ALREADY_EXISTS")

    current_freeze_ref, current_freeze = json_ref("evidence/source/freeze.json", max_bytes=32 * 1024 * 1024)
    current_build_ref, current_build = json_ref("evidence/build/manifest.json", max_bytes=2 * 1024 * 1024)
    parent_freeze_ref, parent_freeze = json_ref(
        "evidence/source/objects/" + NATIVE_FREEZE_SHA, max_bytes=32 * 1024 * 1024)
    parent_build_path = ("evidence/qualification/readiness-budget-epoch-v1/"
                         "cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json")
    parent_build_ref, parent_build = json_ref(parent_build_path, max_bytes=2 * 1024 * 1024)
    index_path = f"evidence/deployment/generations/{NATIVE_FREEZE_SHA}/{NATIVE_BUILD_SHA}/index.json"
    index_ref, index = json_ref(index_path, max_bytes=4 * 1024 * 1024)
    if (parent_freeze_ref["sha256"] != NATIVE_FREEZE_SHA
            or parent_build_ref["sha256"] != NATIVE_BUILD_SHA
            or index_ref["sha256"] != NATIVE_INDEX_SHA
            or current_build.get("source_freeze_sha256") != current_freeze_ref["sha256"]
            or current_build.get("package_sha256") != NATIVE_PACKAGE_SHA
            or current_build.get("telemetry_layer_sha256") != NATIVE_LAYER_SHA
            or parent_build.get("source_freeze_sha256") != NATIVE_FREEZE_SHA
            or parent_build.get("package_sha256") != NATIVE_PACKAGE_SHA
            or parent_build.get("telemetry_layer_sha256") != NATIVE_LAYER_SHA):
        raise ValueError("CURRENT_OR_NATIVE_PARENT_BINDING_MISMATCH")

    current_rows = {r["path"]: r for r in current_freeze.get("artifacts", [])}
    native_rows = {r["path"]: r for r in parent_freeze.get("artifacts", [])}
    if not current_rows or not native_rows:
        raise ValueError("FREEZE_ARTIFACT_ROWS_MISSING")
    changed_controller_sources = []
    source_preimages = {}
    for rel in ("python/campaign.py", "python/platform_logs.py", "tests/test_campaign.py",
                "tests/test_platform_logs.py", GATE_SOURCE.as_posix(),
                "python/runtime99_controller_bridge.py", "python/readiness_cell_cap_extension.py"):
        live = ref(rel, max_bytes=2 * 1024 * 1024)
        row = current_rows.get(rel)
        if not row or row.get("bytes") != live["bytes"] or row.get("sha256") != live["sha256"]:
            raise ValueError("CURRENT_FREEZE_ROW_MISMATCH:" + rel)
        native = native_rows.get(rel)
        source_preimages[rel] = {"current_ref": live, "native_parent_row": native}
        if native is None or {"bytes": live["bytes"], "sha256": live["sha256"]} != {
            "bytes": native.get("bytes"), "sha256": native.get("sha256")
        }:
            changed_controller_sources.append(rel)

    native_lambda = parent_build.get("lambda_dir")
    current_lambda = current_build.get("lambda_dir")
    if not isinstance(native_lambda, str) or not isinstance(current_lambda, str):
        raise ValueError("LAMBDA_DIR_MISSING")
    roles = {
        "worker_package": current_build.get("worker_package_path"),
        "telemetry_layer": current_build.get("telemetry_layer_path"),
        "worker_elf": native_lambda + "/bootstrap/bootstrap",
        "helper_elf": native_lambda + "/telemetry-extension/bootstrap",
        "launcher_elf": str(PurePosixPath(native_lambda).parent / "telemetry-limit-launcher"),
    }
    role_hashes = {
        "worker_package": NATIVE_PACKAGE_SHA, "telemetry_layer": NATIVE_LAYER_SHA,
        "worker_elf": NATIVE_FIELDS["bootstrap_sha256"],
        "helper_elf": NATIVE_FIELDS["extension_sha256"],
        "launcher_elf": NATIVE_FIELDS["launcher_sha256"],
    }
    native_artifacts = {}
    for role, rel in roles.items():
        if not isinstance(rel, str):
            raise ValueError("NATIVE_PATH_MISSING:" + role)
        body_ref = ref(rel, max_bytes=128 * 1024 * 1024)
        if body_ref["sha256"] != role_hashes[role]:
            raise ValueError("NATIVE_BODY_HASH_MISMATCH:" + role)
        native_artifacts[role] = body_ref

    if current_build.get("controller_transition") != {
        "authority_sha256": assigned_constant(GATE_SOURCE, "RUNTIME99_SOURCE_AUTHORITY_SHA256"),
        "parent_build_sha256": NATIVE_BUILD_SHA,
    } or current_build.get("previous_build_manifest_sha256") != NATIVE_BUILD_SHA:
        raise ValueError("CURRENT_BUILD_NATIVE_REKEY_SHAPE")

    source_contract_ref, contract = json_ref(SOURCE_CONTRACT, max_bytes=4 * 1024 * 1024)
    patch_allowlist = assigned_constant(GATE_SOURCE, "RUNTIME99_PATCH_ALLOWLIST")
    if (contract.get("schema") != "runtime99-v8-controller-source-contract-v1"
            or contract.get("status") != "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED"
            or len(contract.get("source_patch_paths", [])) != 25
            or "python/platform_logs.py" not in native_rows
            or "python/platform_logs.py" in patch_allowlist):
        raise ValueError("EXPECTED_V8_ALLOWLIST_GAP_CHANGED")

    gate_ref = ref(GATE_SOURCE)
    gate_raw = (CAP / GATE_SOURCE).read_bytes()
    authority = assigned_constant(GATE_SOURCE, "RUNTIME99_SOURCE_AUTHORITY_SHA256")
    normalized, n = re.subn(
        rb'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$',
        b"RUNTIME99_SOURCE_AUTHORITY_SHA256=None", gate_raw)
    if n != 1 or hashlib.sha256(normalized).hexdigest() != authority:
        raise ValueError("CURRENT_GATE_AUTHORITY_NOT_SELF_CONSISTENT")

    archive_refs = {}
    for rel in (
        V8_BASE / "package-v8-candidate/manifest-v8-candidate.json",
        V8_BASE / "package-v8-candidate/local-audit-v8-candidate.json",
        V8_BASE / "package-v8-candidate/descriptor-v8-candidate.json",
        V8_BASE / "package-v8-preservation-candidate/remote-closure-v8-candidate.json",
        V8_BASE / "package-v8-preservation-candidate/s3-preservation-proof-v8-candidate.json",
        V8_BASE / "package-v8-inputs/root-reviewed-input-manifest-v1.json",
    ):
        archive_refs[rel.as_posix()] = ref(rel, max_bytes=16 * 1024 * 1024)
    closure = json.loads((CAP / (V8_BASE / "package-v8-preservation-candidate/remote-closure-v8-candidate.json")).read_text())
    descriptor = json.loads((CAP / (V8_BASE / "package-v8-candidate/descriptor-v8-candidate.json")).read_text())
    if (descriptor.get("source_body_count") != 25 or descriptor.get("status") != "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
            or closure.get("status") != "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
            or closure.get("member_count") != 102
            or closure.get("source_freeze_sha256") != current_freeze_ref["sha256"]
            or closure.get("build_manifest_sha256") != current_build_ref["sha256"]):
        raise ValueError("V8_PARENT_ARCHIVE_CLOSURE_MISMATCH")

    out = {
        "schema": "runtime99-cohort-observer-transition-preimage-audit-v1",
        "status": "PREIMAGES_VERIFIED_CANDIDATE_BYTES_NOT_YET_PROVIDED",
        "source_changes_applied": False,
        "candidate_future_hashes_invented": False,
        "current_controller_source": {"freeze_ref": current_freeze_ref, "build_ref": current_build_ref,
            "campaign_and_observer_preimages": source_preimages},
        "native_runtime_parent": {"source_freeze_ref": parent_freeze_ref,
            "build_manifest_ref": parent_build_ref, "deployment_index_ref": index_ref,
            "native_artifacts": native_artifacts,
            "runtime_identity": {"source_freeze_sha256": NATIVE_FREEZE_SHA,
                "build_manifest_sha256": NATIVE_BUILD_SHA, "deployment_index_sha256": NATIVE_INDEX_SHA,
                "worker_package_sha256": NATIVE_PACKAGE_SHA, "telemetry_layer_sha256": NATIVE_LAYER_SHA,
                "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"}},
        "current_transition_gate": {"gate_source_ref": gate_ref, "normalized_authority_sha256": authority,
            "source_contract_ref": source_contract_ref,
            "source_patch_paths": contract["source_patch_paths"],
            "allowed_source_path_count": len(patch_allowlist),
            "platform_logs_is_current_native_source": True,
            "platform_logs_in_current_allowlist": False},
        "verified_v8_archive_lineage_refs": archive_refs,
        "v8_archive_lineage": {"member_count": closure["member_count"],
            "source_freeze_sha256": closure["source_freeze_sha256"],
            "build_manifest_sha256": closure["build_manifest_sha256"],
            "status": closure["status"], "source_body_count": descriptor["source_body_count"]},
        "actual_cumulative_delta_implication": {
            "native_parent_to_current_changed_paths": contract["source_patch_paths"],
            "additional_path_if_platform_logs_changes": "python/platform_logs.py",
            "campaign_path_already_changed_since_native_parent": True,
            "final_patch_map_count_not_assumed": True,
        },
        "required_transition_controls": [
            "wait_for_overhead_run_72481_terminal_or_root_recorded_graceful_stop_before_canonical_mutation",
            "preserve_current_75d_freeze_and_60f_build_plus_exact_campaign_platform_logs_and_test_preimages",
            "derive_source_patch_map_from_actual_parent99_and_successor_freeze_bytes",
            "version_gate_bridge_contract_cap_and_graph_selector_paths; add platform_logs only as explicit reviewed path",
            "recompute_normalized_gate_authority_and_cap_source_pins_from_actual_final_bytes",
            "reuse_native_2731_build_rekey_exactly; retain five native body pins and deployment index identity",
            "nest_verified_v8_archive_closure_in_successor_archive_and_retain_all_five_native_bodies",
        ],
        "native_build_or_deployment_needed_by_this_controller_only_change": False,
        "source_candidate_bytes_available": False,
    }
    sys.path.insert(0, str(CAP / "python"))
    from actions import atomic_create_json, run_action

    def action(_directory: Path) -> dict:
        atomic_create_json(CAP / OUT, out)
        return {"status": out["status"], "current_source_freeze_sha256": current_freeze_ref["sha256"],
            "current_build_manifest_sha256": current_build_ref["sha256"],
            "native_parent_build_sha256": NATIVE_BUILD_SHA,
            "native_artifact_roles_verified": len(native_artifacts),
            "v8_archive_member_count": closure["member_count"],
            "source_candidate_bytes_available": False,
            "artifact_paths": [OUT]}

    inputs = [Path(__file__).resolve(), Path("evidence/source/freeze.json"),
        Path("evidence/build/manifest.json"), Path("evidence/source/objects/" + NATIVE_FREEZE_SHA),
        Path(parent_build_path), Path(index_path), GATE_SOURCE, SOURCE_CONTRACT,
        Path("python/runtime99_controller_bridge.py"), Path("python/readiness_cell_cap_extension.py"),
        Path("python/campaign.py"), Path("python/platform_logs.py"),
        Path("Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json"),
        Path("Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json"),
        Path("Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json"),
        Path("Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"),
        Path("Q/runtime99-source-delta-v1/package-v8-preservation-candidate/s3-preservation-proof-v8-candidate.json")]
    result = run_action(CAP, "audit-runtime99-cohort-observer-transition-preimages", sys.argv,
        action, inputs=inputs,
        why="Record exact current controller and native runtime preimages plus the existing V8 archive lineage before preparing a reviewed controller-only source successor.")
    print(json.dumps({"action_id": result["action_id"], "status": result["status"],
        "result": result.get("result")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
