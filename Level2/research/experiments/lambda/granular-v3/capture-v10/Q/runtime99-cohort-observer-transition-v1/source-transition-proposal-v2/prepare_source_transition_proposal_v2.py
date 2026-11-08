#!/usr/bin/env python3
"""Prepare, but never issue, a Q-only source-transition v3 proposal.

Run only after the approved staged source is installed and the real successor
freeze/build-candidate files exist. This tool refuses placeholders and checks
the complete 29-path cumulative source map, parent99 lineage, native-preserving
build rekey, and staged runtime-continuity refs. It writes only two Q proposal
files; root review and canonical selector installation are separate actions.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import types
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
CONTRACT_REL = "Q/runtime99-cohort-observer-transition-v1/source-contract-candidate-v8/source-contract-candidate-v1.json"
SOURCE_TRANSITION_DIR = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-cohort-observer-v1"
)
FREEZE_REL = "evidence/source/freeze.json"
BUILD_REL = "Q/runtime99-cohort-observer-transition-v1/postfreeze-build-candidate-v1.json"
OUT_DIR_REL = "Q/runtime99-cohort-observer-transition-v1/source-transition-proposal-v2"
CANDIDATE_PROPOSAL_REL = OUT_DIR_REL + "/source-transition-candidate-v3-proposal-v2.json"
REVIEW_PROPOSAL_REL = OUT_DIR_REL + "/source-transition-root-review-v3-proposal-v2.json"
RUNTIME_PARENT = {
    "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}


class ProposalError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ProposalError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_file(root: Path, rel: str, maximum: int) -> tuple[dict, bytes]:
    pure = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not pure.is_absolute()
         and pure.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in pure.parts), "PATH_INVALID:" + str(rel))
    path = root
    for part in pure.parts:
        path = path / part
        need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    need(path.is_file(), "FILE_MISSING:" + rel)
    before = path.stat()
    need(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= maximum,
         "FILE_SIZE_TYPE:" + rel)
    raw = path.read_bytes()
    after = path.stat()
    need(len(raw) == before.st_size == after.st_size
         and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
             (after.st_dev, after.st_ino, after.st_mtime_ns), "FILE_CHANGED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def fixed_file(root: Path, expected: dict, maximum: int) -> tuple[dict, bytes]:
    actual, raw = safe_file(root, expected["path"], maximum)
    need(actual == expected, "FIXED_REF_MISMATCH:" + expected["path"])
    return actual, raw


def json_object(raw: bytes, label: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ProposalError("JSON_INVALID:" + label) from exc
    need(isinstance(value, dict), "JSON_OBJECT_REQUIRED:" + label)
    return value


def source_rows(freeze: dict) -> dict:
    need(isinstance(freeze, dict) and isinstance(freeze.get("artifacts"), list), "FREEZE_SHAPE")
    rows = {}
    for row in freeze["artifacts"]:
        need(isinstance(row, dict), "FREEZE_ROW_SHAPE")
        path, size, digest = row.get("path"), row.get("bytes"), row.get("sha256")
        pure = PurePosixPath(path) if isinstance(path, str) else None
        need(pure is not None and not pure.is_absolute() and pure.as_posix() == path
             and all(part not in ("", ".", "..") for part in pure.parts), "FREEZE_PATH")
        need(type(size) is int and size >= 0 and isinstance(digest, str)
             and re.fullmatch(r"[0-9a-f]{64}", digest), "FREEZE_IDENTITY")
        need(path not in rows, "FREEZE_DUPLICATE:" + path)
        rows[path] = {"bytes": size, "sha256": digest}
    return rows


def validate_source_patch(contract: dict, parent_rows: dict, successor_rows: dict) -> list[str]:
    paths = contract.get("source_patch_paths")
    patch = contract.get("source_patch_map")
    need(isinstance(paths, list) and paths == sorted(set(paths)) and len(paths) == 29
         and isinstance(patch, dict) and sorted(patch) == paths, "CONTRACT_PATCH_SHAPE")
    changed = sorted(path for path in set(parent_rows) | set(successor_rows)
                     if parent_rows.get(path) != successor_rows.get(path))
    need(changed == paths, "SUCCESSOR_FREEZE_PATCH_SET")
    rows = {row.get("path"): row for row in contract.get("files", []) if isinstance(row, dict)}
    need(len(rows) == len(contract.get("files", [])), "CONTRACT_FILE_ROWS")
    for path in paths:
        expected = patch[path]
        need(expected == {"before": parent_rows.get(path),
                          "after": successor_rows.get(path)}, "CUMULATIVE_PATCH_ROW:" + path)
        file_row = rows.get(path)
        after = file_row.get("after") if isinstance(file_row, dict) else None
        need(isinstance(file_row, dict)
             and file_row.get("parent_runtime_before") == parent_rows.get(path)
             and isinstance(after, dict)
             and {key: after.get(key) for key in ("bytes", "sha256")} == successor_rows.get(path)
             and type(after.get("mode")) is int and 0 <= after["mode"] <= 0o777,
             "CONTRACT_FILE_ROW:" + path)
    return paths


def expected_build_rekey(parent_build: dict, freeze_sha256: str,
                         authority_sha256: str) -> dict:
    result = dict(parent_build)
    result["source_freeze_sha256"] = freeze_sha256
    result["previous_build_manifest_sha256"] = RUNTIME_PARENT["build_manifest_sha256"]
    result["controller_transition"] = {
        "authority_sha256": authority_sha256,
        "parent_build_sha256": RUNTIME_PARENT["build_manifest_sha256"],
    }
    return result


def verify_staged_contract_binding(contract_ref: dict, stage_ref: dict,
                                   preflight: dict, gate: types.ModuleType) -> None:
    """Bind the caller-selected contract to the actual staged gate constants."""
    need(contract_ref.get("path") == gate.RUNTIME99_SOURCE_CONTRACT_PATH
         and preflight.get("source_contract_ref") == contract_ref
         and preflight.get("manifest_ref") == stage_ref,
         "STAGED_CONTRACT_PATH_BINDING")


def make_candidate_data(contract: dict, preflight: dict, gate: types.ModuleType,
                        contract_ref: dict, successor_freeze_ref: dict,
                        successor_build_ref: dict, freeze: dict, build: dict,
                        parent_freeze: dict, parent_build: dict, root: Path) -> dict:
    need(contract.get("schema") == "runtime99-cohort-observer-source-contract-candidate-v1"
         and contract.get("status") == "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED"
         and contract.get("campaign_admission") is False
         and contract.get("deployment_authorized") is False
         and contract.get("native_requalification_claimed") is False,
         "SOURCE_CONTRACT_STATE")
    need(contract_ref["path"] == gate.RUNTIME99_SOURCE_CONTRACT_PATH,
         "SOURCE_CONTRACT_REF")
    need(contract.get("parent_runtime") == RUNTIME_PARENT
         and contract.get("source_authority_sha256") == gate.RUNTIME99_SOURCE_AUTHORITY_SHA256
         and contract.get("controller_source_parent") == gate.CONTROLLER_SOURCE_PARENT
         and contract.get("immutable_controller_source_parent_snapshots") ==
             gate.CONTROLLER_SOURCE_PARENT_HISTORY,
         "SOURCE_CONTRACT_PARENTS")
    need(preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
         and preflight.get("source_contract_ref") == contract_ref
         and preflight.get("runtime_parent") == RUNTIME_PARENT
         and preflight.get("controller_source_parent") == contract["controller_source_parent"]
         and preflight.get("source_patch_paths") == contract.get("source_patch_paths")
         and preflight.get("source_patch_map") == contract.get("source_patch_map")
         and preflight.get("candidate_written") is False
         and preflight.get("freeze_written") is False
         and preflight.get("build_written") is False,
         "STAGED_PREFLIGHT_BINDING")
    need(successor_freeze_ref["path"] == FREEZE_REL and successor_build_ref["path"] == BUILD_REL,
         "SUCCESSOR_REF_PATHS")
    parent_rows = source_rows(parent_freeze)
    successor_rows = source_rows(freeze)
    paths = validate_source_patch(contract, parent_rows, successor_rows)
    patch = contract["source_patch_map"]
    for path in paths:
        actual, _ = safe_file(root, path, 64 * 1024 * 1024)
        file_row = next(row for row in contract["files"] if row.get("path") == path)
        need(actual["bytes"] == successor_rows[path]["bytes"]
             and actual["sha256"] == successor_rows[path]["sha256"]
             and stat.S_IMODE((root / path).stat().st_mode) == file_row["after"]["mode"],
             "INSTALLED_SOURCE_BODY:" + path)
    # Confirm exact parent inputs and three-field metadata rekey only.
    need(isinstance(preflight.get("parent_refs"), dict)
         and set(preflight["parent_refs"]) == {"freeze", "build", "index"}
         and preflight["parent_refs"]["freeze"].get("sha256") == RUNTIME_PARENT["source_freeze_sha256"]
         and preflight["parent_refs"]["build"].get("sha256") == RUNTIME_PARENT["build_manifest_sha256"]
         and preflight["parent_refs"]["index"].get("sha256") == RUNTIME_PARENT["deployment_index_sha256"],
         "PARENT_REFS_SHAPE")
    parent_build_ref = preflight["parent_refs"]["build"]
    need(parent_build_ref["sha256"] == RUNTIME_PARENT["build_manifest_sha256"], "PARENT_BUILD_ID")
    expected_build = expected_build_rekey(parent_build, successor_freeze_ref["sha256"],
                                          gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
    need(build == expected_build
         and build.get("source_freeze_sha256") == successor_freeze_ref["sha256"]
         and build.get("previous_build_manifest_sha256") == RUNTIME_PARENT["build_manifest_sha256"],
         "SUCCESSOR_BUILD_NOT_EXACT_REKEY")
    continuity = {
        "contract_ref": {"path": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json", "bytes": 3642, "sha256": "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"},
        "verifier_ref": {"path": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py", "bytes": 30706, "sha256": "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a"},
        "result_ref": {"path": "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json", "bytes": 59716, "sha256": "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2"},
    }
    gate._verify_runtime99_continuity_refs(root, {"runtime_continuity": continuity})
    candidate = {
        "schema": "runtime99-controller-source-transition-candidate-v3",
        "status": "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION",
        "runtime_parent": RUNTIME_PARENT,
        "controller_source_parent": contract["controller_source_parent"],
        "parent_refs": preflight["parent_refs"],
        "parent_deployment_identity": preflight["parent_deployment_identity"],
        "native_parent_proof_refs": preflight["prior_native_proof_refs"],
        "successor_freeze_ref": successor_freeze_ref,
        "successor_build_ref": successor_build_ref,
        "source_contract_ref": contract_ref,
        "source_patch_paths": paths,
        "source_patch_map": patch,
        "runtime_continuity": continuity,
        "scientific_qualification_reuse": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "root_review_pending": True,
    }
    return candidate


def review_proposal(candidate: dict, candidate_bytes: bytes, candidate_ref: dict,
                    contract: dict, gate: types.ModuleType) -> dict:
    return {
        "schema": "runtime99-controller-source-review-proposal-v1",
        "status": "DRAFT_NOT_ROOT_REVIEWED",
        "proposed_review_schema": "native-readiness-epoch-source-review-v3",
        "proposed_review_status": "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3",
        "candidate_ref": candidate_ref,
        "authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
        "runtime_parent": candidate["runtime_parent"],
        "controller_source_parent": candidate["controller_source_parent"],
        "immutable_controller_source_parent_snapshots": contract["immutable_controller_source_parent_snapshots"],
        "successor_freeze_ref": candidate["successor_freeze_ref"],
        "successor_build_ref": candidate["successor_build_ref"],
        "source_contract_ref": candidate["source_contract_ref"],
        "source_patch_paths": candidate["source_patch_paths"],
        "source_patch_map": candidate["source_patch_map"],
        "native_parent_proof_refs": candidate["native_parent_proof_refs"],
        "scientific_qualification_reuse": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "review_decision": "PENDING_ROOT_REVIEW",
        "root_approval_issued": False,
        "canonical_selector_written": False,
    }


def prepare(root: Path, contract_rel: str = CONTRACT_REL,
            stage_rel: str | None = None, preflight_rel: str | None = None,
            raw_preflight_rel: str | None = None) -> dict:
    root = root.resolve(strict=True)
    sibling = str(PurePosixPath(contract_rel).parent)
    stage_rel = stage_rel or sibling + "/staged-manifest-v1.json"
    preflight_rel = preflight_rel or sibling + "/actual-staged-gate-preflight-v1.json"
    raw_preflight_rel = raw_preflight_rel or sibling + "/raw-hosted-prefreeze-result-v1.json"
    need(PurePosixPath(stage_rel).parent.as_posix() == sibling
         and PurePosixPath(preflight_rel).parent.as_posix() == sibling
         and PurePosixPath(raw_preflight_rel).parent.as_posix() == sibling,
         "STAGED_INPUTS_NOT_SIBLINGS")
    contract_ref, contract_raw = safe_file(root, contract_rel, 4 * 1024 * 1024)
    stage_ref, stage_raw = safe_file(root, stage_rel, 2 * 1024 * 1024)
    preflight_ref, preflight_raw = safe_file(root, preflight_rel, 2 * 1024 * 1024)
    raw_preflight_ref, raw_preflight_raw = safe_file(root, raw_preflight_rel, 2 * 1024 * 1024)
    contract = json_object(contract_raw, "source-contract")
    stage_manifest = json_object(stage_raw, "staged-manifest")
    preflight = json_object(preflight_raw, "actual-staged-preflight")
    raw_preflight = json_object(raw_preflight_raw, "raw-staged-gate-preflight")
    need(all(preflight.get(key) == value for key, value in raw_preflight.items()),
         "RAW_PREFLIGHT_WRAPPER_JOIN")
    need(stage_manifest.get("schema") == "runtime99-controller-successor-stage-manifest-v1"
         and stage_manifest.get("status") == "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"
         and preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW",
         "STAGED_INPUT_STATE")
    staged = {row.get("path"): row for row in stage_manifest.get("files", []) if isinstance(row, dict)}
    gate_row = staged.get("python/current_native_qualification_transition.py")
    need(isinstance(gate_row, dict), "STAGED_GATE_ROW")
    gate_rel = sibling + "/staged/python/current_native_qualification_transition.py"
    gate_actual, gate_raw = safe_file(root, gate_rel, 32 * 1024 * 1024)
    gate_path = root / gate_rel
    need(gate_actual["bytes"] == gate_row.get("staged_bytes")
         and gate_actual["sha256"] == gate_row.get("staged_sha256")
         and stat.S_IMODE(gate_path.stat().st_mode) == gate_row.get("staged_mode"),
         "STAGED_GATE_REF")
    gate_module = types.ModuleType("_cohort_observer_staged_gate")
    exec(compile(gate_raw, str(root / gate_rel), "exec"), gate_module.__dict__)
    verify_staged_contract_binding(contract_ref, stage_ref, preflight, gate_module)
    contract_stage_ref = contract.get("staged_manifest_ref")
    contract_preflight_ref = contract.get("staged_preflight_ref")
    if contract_stage_ref is not None:
        need(contract_stage_ref == stage_ref, "CONTRACT_STAGE_MANIFEST_BINDING")
    if contract_preflight_ref is not None:
        need(contract_preflight_ref == preflight_ref, "CONTRACT_STAGE_PREFLIGHT_BINDING")
    freeze_ref, freeze_raw = safe_file(root, FREEZE_REL, 32 * 1024 * 1024)
    build_ref, build_raw = safe_file(root, BUILD_REL, 2 * 1024 * 1024)
    freeze = json_object(freeze_raw, "successor-freeze")
    build = json_object(build_raw, "successor-build")
    parent_freeze_ref = preflight["parent_refs"]["freeze"]
    parent_build_ref = preflight["parent_refs"]["build"]
    actual_parent_freeze_ref, parent_freeze_raw = safe_file(
        root, parent_freeze_ref["path"], 32 * 1024 * 1024)
    actual_parent_build_ref, parent_build_raw = safe_file(
        root, parent_build_ref["path"], 2 * 1024 * 1024)
    need(actual_parent_freeze_ref == parent_freeze_ref
         and actual_parent_build_ref == parent_build_ref,
         "RUNTIME_PARENT_SOURCE_BYTES")
    parent_freeze = json_object(parent_freeze_raw, "runtime99-parent-freeze")
    parent_build = json_object(parent_build_raw, "runtime99-parent-build")
    candidate = make_candidate_data(contract, preflight, gate_module, contract_ref,
                                    freeze_ref, build_ref, freeze, build,
                                    parent_freeze, parent_build, root)
    candidate_bytes = canonical(candidate)
    canonical_candidate_ref = {
        "path": gate_module.RUNTIME99_SOURCE_CANDIDATE_PATH,
        "bytes": len(candidate_bytes), "sha256": sha(candidate_bytes),
    }
    review = review_proposal(candidate, candidate_bytes, canonical_candidate_ref, contract, gate_module)
    review_bytes = canonical(review)
    return {
        "status": "SOURCE_TRANSITION_PROPOSAL_VALIDATED_PENDING_ROOT_REVIEW",
        "candidate_proposal_ref": {"path": CANDIDATE_PROPOSAL_REL,
                                   "bytes": len(candidate_bytes), "sha256": sha(candidate_bytes)},
        "review_proposal_ref": {"path": REVIEW_PROPOSAL_REL,
                                "bytes": len(review_bytes), "sha256": sha(review_bytes)},
        "canonical_candidate_target_ref": canonical_candidate_ref,
        "source_contract_ref": contract_ref,
        "staged_preflight_ref": preflight_ref,
        "raw_staged_gate_preflight_ref": raw_preflight_ref,
        "staged_manifest_ref": stage_ref,
        "source_patch_count": len(candidate["source_patch_paths"]),
        "candidate_bytes": candidate_bytes,
        "review_bytes": review_bytes,
        "campaign_admission": False,
        "deployment_authorized": False,
        "canonical_selector_written": False,
        "root_approval_issued": False,
        "cloud_calls_performed": False,
        "query_invoked": False,
    }


def write_proposal(result: dict) -> None:
    out = CAP / OUT_DIR_REL
    need(not out.is_symlink(), "PROPOSAL_OUTPUT_SYMLINK")
    if out.exists():
        need(out.is_dir(), "PROPOSAL_OUTPUT_NOT_DIRECTORY")
    else:
        out.mkdir(parents=True, exist_ok=False)
    files = ((CANDIDATE_PROPOSAL_REL, result["candidate_bytes"]),
             (REVIEW_PROPOSAL_REL, result["review_bytes"]))
    for rel, body in files:
        path = CAP / rel
        need(path.parent == out and not path.is_symlink() and not path.exists(),
             "PROPOSAL_OUTPUT_EXISTS:" + rel)
        with path.open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    fd = os.open(out, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--write-q-proposal", action="store_true")
    parser.add_argument("--source-contract", default=CONTRACT_REL)
    parser.add_argument("--staged-manifest")
    parser.add_argument("--staged-preflight")
    args = parser.parse_args()
    try:
        need(args.plan_only != args.write_q_proposal, "CHOOSE_PLAN_ONLY_OR_WRITE_Q_PROPOSAL")
        result = prepare(CAP, args.source_contract, args.staged_manifest, args.staged_preflight)
        if args.write_q_proposal:
            write_proposal(result)
        rendered = {key: value for key, value in result.items()
                    if key not in ("candidate_bytes", "review_bytes")}
        print(json.dumps(rendered, sort_keys=True, indent=2))
        return 0
    except (ProposalError, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "candidate_written": False, "review_written": False,
                          "campaign_admission": False, "deployment_authorized": False,
                          "root_approval_issued": False, "query_invoked": False,
                          "cloud_calls_performed": False}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
