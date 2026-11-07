#!/usr/bin/env python3
"""Fail-closed Q-only issuer for the Runtime99 V24 source-transition packet.

`prepare` consumes a root-reviewed, post-freeze input manifest and writes only
the proposed source candidate and exact native2731 three-field build rekey
under Q. It never writes canonical selectors. `verify-installed` is a separate
post-review step: it requires byte-identical installed candidate bytes and a
root review at the fixed selectors, then calls the exact installed gate and
writes only the V24 strict-result receipt under Q.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2"
QDIR = "Q/runtime99-controller-allowlist-v24"
INPUT_REL = QDIR + "/postfreeze-inputs-v3.json"
PREFLIGHT_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3.json"
STAGED_MANIFEST_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v2.json"
PREFLIGHT_DERIVATION_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3-derivation.json"
CONTRACT_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json"
STAGED_GATE_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/staged/python/current_native_qualification_transition.py"
CANONICAL_GATE_REL = "python/current_native_qualification_transition.py"
CANDIDATE_REL = DIR + "/source-transition-candidate-v2.json"
REVIEW_REL = DIR + "/source-transition-root-review-v2.json"
BUILD_PARENT_REL = "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
BUILD_CANDIDATE_REL = QDIR + "/postfreeze-build-candidate-v1.json"
PROPOSED_CANDIDATE_REL = QDIR + "/source-transition-candidate-v2-proposed-v1.json"
STRICT_RESULT_REL = QDIR + "/strict-source-transition-result-v1.json"
PARENT = {
    "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
HISTORICAL_CONTROLLER_PARENT = {
    "source_freeze_ref": {"path":"evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref": {"path":"evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
CONTROLLER_PARENT_SNAPSHOTS = {
    "source_freeze_ref": {"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json","bytes":15145652,"sha256":"c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"},
    "build_manifest_ref": {"path":"Q/current-output-role-pretransition-source-bytes-v1/evidence/build/manifest.json","bytes":12278,"sha256":"38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"},
}
NATIVE_FIELDS = (
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256", "extension_sha256",
    "launcher_sha256", "remote_trace_memory_identity", "build_toolchain", "architecture",
    "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
)


class PacketError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise PacketError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_ref(root: Path, ref: object, limit: int = 32 * 1024 * 1024) -> bytes:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    rel = ref.get("path")
    need(isinstance(rel, str) and rel and "\\" not in rel, "REF_PATH")
    p = PurePosixPath(rel)
    parts = {part.casefold() for part in p.parts}
    need(not p.is_absolute() and p.as_posix() == rel
         and all(part not in ("", ".", "..") for part in p.parts)
         and not (parts & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "REF_PATH_SCOPE")
    path = root
    for part in p.parts:
        path = path / part
        need(not path.is_symlink(), "REF_SYMLINK:" + rel)
    st = path.lstat()
    need(path.is_file() and st.st_size <= limit, "REF_FILE:" + rel)
    raw = path.read_bytes()
    need(len(raw) == ref.get("bytes") and sha(raw) == ref.get("sha256"), "REF_IDENTITY:" + rel)
    return raw


def ref_for(root: Path, rel: str, limit: int = 32 * 1024 * 1024) -> dict:
    path = root / rel
    raw = read_ref(root, {"path":rel,"bytes":path.stat().st_size,"sha256":sha(path.read_bytes())}, limit)
    return {"path":rel,"bytes":len(raw),"sha256":sha(raw)}


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def load_json(raw: bytes, code: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PacketError(code) from None
    need(isinstance(value, dict), code)
    return value


def load_reviewed_input(root: Path, manifest_ref: dict) -> tuple[dict, bytes]:
    need(isinstance(manifest_ref, dict) and manifest_ref.get("path") == INPUT_REL, "INPUT_MANIFEST_PATH")
    try:
        raw = read_ref(root, manifest_ref, 128 * 1024)
    except OSError:
        raise PacketError("POSTFREEZE_INPUT_MANIFEST_UNAVAILABLE") from None
    manifest = load_json(raw, "INPUT_MANIFEST_JSON")
    need(manifest.get("schema") == "runtime99-v24-postfreeze-packet-input-v2"
         and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_V24_POSTFREEZE_PACKET_INPUTS_V2"
         and manifest.get("reviewed_by") == "root", "INPUT_MANIFEST_NOT_REVIEWED")
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked"):
        need(manifest.get(flag) is False, "INPUT_AUTHORITY_FLAG:" + flag)
    return manifest, raw


def require_public_gates(root: Path, manifest: dict, contract: dict) -> dict:
    """Require exact current verify-local and freeze-source gate evidence."""
    names = ("verify-local", "freeze-source")
    for name in names:
        path = root / ("evidence/gates/" + name + ".json")
        need(path.is_file() and not path.is_symlink(), "PUBLIC_GATE_MISSING:" + name)
    rows = {row.get("path"): row for row in contract.get("files", []) if isinstance(row, dict)}
    campaign_row = rows.get("python/campaign.py")
    need(isinstance(campaign_row, dict) and isinstance(campaign_row.get("after"), dict),
         "CAMPAIGN_SOURCE_CONTRACT_ROW")
    after = campaign_row["after"]
    campaign_source_ref = {"path":"python/campaign.py","bytes":after.get("bytes"),"sha256":after.get("sha256")}
    need(manifest.get("campaign_source_ref") == campaign_source_ref, "CAMPAIGN_SOURCE_REF")
    need(ref_for(root, "python/campaign.py", 2 * 1024 * 1024) == campaign_source_ref,
         "CAMPAIGN_SOURCE_DRIFT")
    campaign, _campaign_raw = load_source_module(root, "python/campaign.py", "runtime99_v24_exact_campaign")
    try:
        campaign.require_verified_sources(root)
    except (RuntimeError, ValueError, KeyError, OSError, TypeError):
        raise PacketError("PUBLIC_SOURCE_VERIFICATION_NOT_CURRENT") from None
    declared = manifest.get("public_gate_refs")
    need(isinstance(declared, dict) and set(declared) == set(names), "PUBLIC_GATE_REF_SET")
    actual = {}
    for name in names:
        require_current_gate(campaign, root, name)
        try:
            gate = campaign.require_gate(root, name)
        except (RuntimeError, ValueError, KeyError, OSError, TypeError):
            raise PacketError("PUBLIC_GATE_INVALID:" + name) from None
        gate_ref = ref_for(root, "evidence/gates/" + name + ".json", 2 * 1024 * 1024)
        receipt_path = gate.get("receipt_path")
        need(isinstance(receipt_path, str), "PUBLIC_GATE_RECEIPT_PATH:" + name)
        receipt_ref = ref_for(root, receipt_path, 4 * 1024 * 1024)
        actual[name] = {"gate_ref":gate_ref,"terminal_ref":receipt_ref}
        need(declared[name] == actual[name], "PUBLIC_GATE_REF_MISMATCH:" + name)
    return actual


def require_current_gate(campaign, root: Path, name: str) -> None:
    if campaign.gate_is_current(root, name) is not True:
        raise PacketError("PUBLIC_GATE_NOT_CURRENT:" + name)


def exact_native_rekey(native_build: dict, successor_freeze_sha256: str,
                       authority_sha256: str) -> dict:
    """Return the only permitted build change: the V24 three-field rekey."""
    need(isinstance(native_build, dict), "NATIVE_BUILD_OBJECT")
    need(re.fullmatch(r"[0-9a-f]{64}", successor_freeze_sha256 or "") is not None,
         "SUCCESSOR_FREEZE_SHA_SCHEMA")
    need(re.fullmatch(r"[0-9a-f]{64}", authority_sha256 or "") is not None, "AUTHORITY_SHA_SCHEMA")
    result = dict(native_build)
    result["source_freeze_sha256"] = successor_freeze_sha256
    result["previous_build_manifest_sha256"] = PARENT["build_manifest_sha256"]
    result["controller_transition"] = {"authority_sha256":authority_sha256,
                                        "parent_build_sha256":PARENT["build_manifest_sha256"]}
    need(set(result) == set(native_build) | {"previous_build_manifest_sha256", "controller_transition"},
         "BUILD_REKEY_KEYS")
    return result


def validate_staged_map(staged_manifest: dict, contract: dict) -> None:
    need(staged_manifest.get("source_patch_paths") == contract.get("source_patch_paths")
         and staged_manifest.get("source_patch_map") == contract.get("source_patch_map"),
         "STAGED_MANIFEST_CONTRACT_MAP")


def validate_preflight_binding(preflight: dict, staged_manifest: dict,
                               contract: dict, staged_ref: dict) -> None:
    """Require a bare gate result, exact refreshed map and correct staged ref."""
    validate_staged_map(staged_manifest, contract)
    need(preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
         and preflight.get("staged_manifest_ref") == staged_ref
         and preflight.get("source_patch_paths") == contract.get("source_patch_paths")
         and preflight.get("source_patch_map") == contract.get("source_patch_map")
         and preflight.get("runtime_parent") == contract.get("parent_runtime")
         and preflight.get("controller_source_parent") == contract.get("controller_source_parent")
         and preflight.get("campaign_admission") is False
         and preflight.get("deployment_authorized") is False,
         "PREFLIGHT_BINDING")


def validate_prefreeze_metadata(root: Path, manifest: dict, contract: dict) -> tuple[dict, dict]:
    """Check the exact metadata-only preflight derivation used by the input.

    The canonical freeze has advanced, so no live prefreeze replay is valid.
    This accepts only the recorded wrapper result rebound to the one refreshed
    staged-manifest ref, where v1/v2 manifest bytes differ solely in the
    top-level patch map and that map is exactly the source-contract map.
    """
    staged_ref = manifest.get("staged_manifest_ref")
    need(staged_ref == ref_for(root, STAGED_MANIFEST_REL, 4 * 1024 * 1024),
         "STAGED_MANIFEST_REF")
    preflight_ref = manifest.get("preflight_ref")
    need(preflight_ref == ref_for(root, PREFLIGHT_REL, 4 * 1024 * 1024), "PREFLIGHT_REF")
    derivation_ref = manifest.get("preflight_derivation_ref")
    need(derivation_ref == ref_for(root, PREFLIGHT_DERIVATION_REL, 512 * 1024),
         "PREFLIGHT_DERIVATION_REF")

    preflight = load_json(read_ref(root, preflight_ref, 4 * 1024 * 1024), "PREFLIGHT_JSON")
    staged_manifest = load_json(read_ref(root, staged_ref, 4 * 1024 * 1024), "STAGED_MANIFEST_JSON")
    derivation = load_json(read_ref(root, derivation_ref, 512 * 1024), "PREFLIGHT_DERIVATION_JSON")
    need(derivation.get("schema") == "runtime99-prefreeze-result-manifest-ref-rebind-v1"
         and derivation.get("status") == "SAVED_ROOT_PREFLIGHT_REBOUND_TO_MAP_ONLY_REFRESHED_MANIFEST_NOT_REEXECUTED",
         "PREFLIGHT_DERIVATION_STATE")
    need(derivation.get("preflight_result_ref") == preflight_ref
         and derivation.get("refreshed_staged_manifest_ref") == staged_ref
         and derivation.get("source_contract_ref") == manifest.get("source_contract_ref")
         and derivation.get("changed_saved_result_fields") == ["staged_manifest_ref"]
         and derivation.get("manifest_v1_v2_changed_fields") == ["source_patch_map"],
         "PREFLIGHT_DERIVATION_BINDING")
    need(derivation.get("campaign_admission") is False
         and derivation.get("deployment_authorized") is False
         and derivation.get("dispatch_authorized") is False
         and derivation.get("query_invoked") is False,
         "PREFLIGHT_DERIVATION_AUTHORITY")
    need(isinstance(derivation.get("reason_not_reexecuted"), str)
         and "REF_BYTES" in derivation["reason_not_reexecuted"],
         "PREFLIGHT_DERIVATION_EXPLANATION")

    v1_rel = "Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v1.json"
    v1_ref = ref_for(root, v1_rel, 4 * 1024 * 1024)
    v1 = load_json(read_ref(root, v1_ref, 4 * 1024 * 1024), "STAGED_MANIFEST_V1_JSON")
    wrapper_rel = "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v2.json"
    wrapper_ref = ref_for(root, wrapper_rel, 4 * 1024 * 1024)
    wrapper = load_json(read_ref(root, wrapper_ref, 4 * 1024 * 1024), "PREFLIGHT_WRAPPER_JSON")
    need(wrapper.get("schema") == "runtime99-v8-refreshed-root-preflight-v1"
         and wrapper.get("status") == "PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
         and wrapper.get("canonical_selectors_written") is False
         and wrapper.get("campaign_admission") is False
         and wrapper.get("deployment_authorized") is False
         and wrapper.get("query_invoked") is False,
         "PREFLIGHT_WRAPPER_STATE")
    gate_rel = "Q/runtime99-v8-controller-transition-v1/source-contract/staged/python/current_native_qualification_transition.py"
    gate_path = root / gate_rel
    gate_ref = {"path": gate_rel, "bytes": gate_path.stat().st_size, "sha256": sha(gate_path.read_bytes())}
    need(derivation.get("saved_wrapper_ref") == wrapper_ref
         and derivation.get("saved_gate_source_ref") == wrapper.get("gate_source_ref") == gate_ref,
         "PREFLIGHT_DERIVATION_ORIGIN")
    need(derivation.get("old_staged_manifest_ref") == v1_ref
         and wrapper.get("staged_manifest_ref") == v1_ref,
         "PREFLIGHT_DERIVATION_OLD_MANIFEST")
    # Compare all manifest fields other than the declared map refresh.
    v2_as_v1 = dict(staged_manifest)
    v2_as_v1["source_patch_map"] = v1.get("source_patch_map")
    need(v2_as_v1 == v1, "STAGED_MANIFEST_DIFF_NOT_MAP_ONLY")
    contract_ref = ref_for(root, CONTRACT_REL, 4 * 1024 * 1024)
    need(manifest.get("source_contract_ref") == contract_ref
         and derivation.get("saved_source_patch_paths") == contract.get("source_patch_paths")
         and derivation.get("saved_source_patch_map") == contract.get("source_patch_map"),
         "STAGED_MANIFEST_CONTRACT_MAP")
    need(len(contract.get("source_patch_paths", [])) == 25
         and contract.get("source_patch_paths") == sorted(contract.get("source_patch_paths", [])),
         "STAGED_MANIFEST_EXPECTED_SCOPE")

    saved_result = wrapper.get("preflight")
    need(isinstance(saved_result, dict), "SAVED_PREFLIGHT_RESULT")
    expected = dict(saved_result)
    expected["staged_manifest_ref"] = staged_ref
    need(expected == preflight, "PREFLIGHT_RESULT_DIFF_NOT_REF_ONLY")
    validate_preflight_binding(preflight, staged_manifest, contract, staged_ref)

    rows = {row.get("path"): row for row in staged_manifest.get("files", []) if isinstance(row, dict)}
    if set(rows) != set(contract.get("source_patch_paths", [])):
        raise PacketError("STAGED_MANIFEST_FILE_PATHSET")
    declared_source_rows = []
    for rel in contract["source_patch_paths"]:
        row = rows[rel]
        expected_after = preflight["source_patch_map"][rel]["after"]
        need(expected_after == {"bytes": row.get("staged_bytes"), "sha256": row.get("staged_sha256")},
             "STAGED_MANIFEST_AFTER_ROW:" + rel)
        staged_rel = (Path(STAGED_MANIFEST_REL).parent / "staged" / rel).as_posix()
        for live_rel in (staged_rel, rel):
            observed = ref_for(root, live_rel, 32 * 1024 * 1024)
            live_path = root / live_rel
            need(observed["bytes"] == row.get("staged_bytes")
                 and observed["sha256"] == row.get("staged_sha256")
                 and stat.S_IMODE(live_path.stat().st_mode) == row.get("staged_mode"),
                 "CURRENT_SOURCE_ROW_MISMATCH:" + rel)
        declared_source_rows.append({"path": rel, "bytes": row["staged_bytes"],
                                     "sha256": row["staged_sha256"], "mode": row["staged_mode"]})
    need(derivation.get("source_rows") == declared_source_rows
         and derivation.get("source_patch_count") == 25
         and derivation.get("saved_preflight_result_sha256") == sha(json_bytes(saved_result))
         and derivation.get("saved_source_patch_map_sha256") == sha(json_bytes(contract["source_patch_map"])),
         "PREFLIGHT_DERIVATION_SOURCE_ROWS")
    return preflight, staged_manifest


def verify_candidate_proposal(installed_raw: bytes, proposed_raw: bytes) -> None:
    need(installed_raw == proposed_raw, "INSTALLED_CANDIDATE_DIFFERS_FROM_PROPOSAL")


def verify_candidate_selector(root: Path) -> bytes:
    candidate_path = root / CANDIDATE_REL
    proposed_rel = PROPOSED_CANDIDATE_REL
    proposed_path = root / proposed_rel
    candidate_raw = read_ref(root, {"path":CANDIDATE_REL,"bytes":candidate_path.stat().st_size,
                                    "sha256":sha(candidate_path.read_bytes())}, 2 * 1024 * 1024)
    proposed_raw = read_ref(root, {"path":proposed_rel,"bytes":proposed_path.stat().st_size,
                                   "sha256":sha(proposed_path.read_bytes())}, 2 * 1024 * 1024)
    verify_candidate_proposal(candidate_raw, proposed_raw)
    return candidate_raw


def verify_gate_authority(gate, raw: bytes, expected_authority: str) -> None:
    need(gate.normalized_runtime99_gate_sha256(raw) == expected_authority, "INSTALLED_GATE_AUTHORITY_DRIFT")


def load_source_module(root: Path, rel: str, name: str):
    path = root / rel
    raw = read_ref(root, {"path":rel,"bytes":path.stat().st_size,"sha256":sha(path.read_bytes())}, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location(name, path)
    need(spec is not None, "GATE_MODULE_SPEC")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module, raw


def exclusive_write(root: Path, rel: str, raw: bytes) -> dict:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    need(not path.exists() and not path.is_symlink(), "OUTPUT_EXISTS:" + rel)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"path":rel,"bytes":len(raw),"sha256":sha(raw)}


def prepare(root: Path, manifest_ref: dict) -> dict:
    manifest, manifest_raw = load_reviewed_input(root, manifest_ref)

    sys.path.insert(0, str(root / "python"))
    gate, gate_raw = load_source_module(root, STAGED_GATE_REL, "runtime99_v24_staged_gate")
    authority = gate.normalized_runtime99_gate_sha256(gate_raw)
    contract_ref = ref_for(root, CONTRACT_REL, 4 * 1024 * 1024)
    need(manifest.get("source_contract_ref") == contract_ref, "SOURCE_CONTRACT_REF")
    contract = load_json(read_ref(root, contract_ref, 4 * 1024 * 1024), "SOURCE_CONTRACT_JSON")
    need(contract.get("schema") == "runtime99-v8-controller-source-contract-v1"
         and contract.get("status") == "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED"
         and contract.get("parent_runtime") == PARENT
         and contract.get("controller_source_parent") == HISTORICAL_CONTROLLER_PARENT
         and contract.get("immutable_controller_source_parent_snapshots") == CONTROLLER_PARENT_SNAPSHOTS
         and contract.get("allowed_source_paths") == sorted(gate.RUNTIME99_PATCH_ALLOWLIST), "SOURCE_CONTRACT_BINDING")
    need(contract.get("campaign_admission") is False and contract.get("deployment_authorized") is False
         and contract.get("native_requalification_claimed") is False, "SOURCE_CONTRACT_FLAGS")
    public_gate_refs = require_public_gates(root, manifest, contract)

    preflight, staged_manifest = validate_prefreeze_metadata(root, manifest, contract)
    preflight_ref = manifest["preflight_ref"]
    staged_manifest_ref = manifest["staged_manifest_ref"]

    successor_freeze_ref = manifest.get("successor_freeze_ref")
    need(isinstance(successor_freeze_ref, dict) and successor_freeze_ref.get("path") == "evidence/source/freeze.json",
         "SUCCESSOR_FREEZE_PATH")
    successor_freeze = load_json(read_ref(root, successor_freeze_ref, 32 * 1024 * 1024), "SUCCESSOR_FREEZE_JSON")
    successor_rows = gate.source_rows(successor_freeze)
    native_freeze_ref = preflight["parent_refs"]["freeze"]
    native_freeze = load_json(read_ref(root, native_freeze_ref, 32 * 1024 * 1024), "NATIVE_FREEZE_JSON")
    native_rows = gate.source_rows(native_freeze)
    patch_map = {}
    for path in sorted(set(native_rows) | set(successor_rows)):
        before, after = native_rows.get(path), successor_rows.get(path)
        if before != after:
            patch_map[path] = {"before": before, "after": after}
    patch_paths = sorted(patch_map)
    gate._controller_patch_rows(native_rows, successor_rows, patch_map)
    need(patch_map == contract.get("source_patch_map") and patch_paths == contract.get("source_patch_paths"),
         "SUCCESSOR_FREEZE_NOT_CONTRACT_SOURCE")

    continuity = manifest.get("runtime_continuity")
    candidate_stub = {"runtime_continuity": continuity}
    gate._verify_runtime99_continuity_refs(root, candidate_stub)
    native_parent_ref = ref_for(root, BUILD_PARENT_REL, 2 * 1024 * 1024)
    need(native_parent_ref["sha256"] == PARENT["build_manifest_sha256"], "NATIVE_BUILD_PARENT_IDENTITY")
    native_build = load_json(read_ref(root, native_parent_ref, 2 * 1024 * 1024), "NATIVE_BUILD_JSON")
    build = exact_native_rekey(native_build, successor_freeze_ref["sha256"], authority)
    build_raw = json_bytes(build)
    build_ref = {"path":BUILD_CANDIDATE_REL,"bytes":len(build_raw),"sha256":sha(build_raw)}

    candidate = {
        "schema":"runtime99-controller-source-transition-candidate-v2",
        "status":"RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION",
        "runtime_parent":PARENT,
        "controller_source_parent":HISTORICAL_CONTROLLER_PARENT,
        "parent_refs":preflight.get("parent_refs"),
        "parent_deployment_identity":preflight.get("parent_deployment_identity"),
        "native_parent_proof_refs":preflight.get("prior_native_proof_refs"),
        "successor_freeze_ref":successor_freeze_ref,
        "successor_build_ref":build_ref,
        "source_contract_ref":contract_ref,
        "source_patch_paths":patch_paths,
        "source_patch_map":patch_map,
        "runtime_continuity":continuity,
        "scientific_qualification_reuse":False,
        "campaign_admission":False,
        "deployment_authorized":False,
    }
    candidate_raw = json_bytes(candidate)
    build_written_ref = exclusive_write(root, BUILD_CANDIDATE_REL, build_raw)
    candidate_written_ref = exclusive_write(root, PROPOSED_CANDIDATE_REL, candidate_raw)
    need(build_written_ref == build_ref, "BUILD_CANDIDATE_WRITE_IDENTITY")
    return {"status":"V24_Q_ONLY_SOURCE_CANDIDATE_AND_BUILD_PACKET_PREPARED_NOT_INSTALLED",
            "input_manifest_ref":manifest_ref,"successor_freeze_ref":successor_freeze_ref,
            "source_contract_ref":contract_ref,"preflight_ref":preflight_ref,"authority_sha256":authority,
            "candidate_proposal_ref":candidate_written_ref,"successor_build_candidate_ref":build_written_ref,
            "public_gate_refs":public_gate_refs,
            "source_patch_count":len(patch_paths),"source_patch_paths":patch_paths,
            "canonical_writes_performed":False,"root_review_issued":False,
            "campaign_admission":False,"deployment_authorized":False,"dispatch_authorized":False,
            "query_invoked":False}


def verify_installed(root: Path, manifest_ref: dict) -> dict:
    """Run the exact installed selector gate after root review/install only."""
    manifest, _manifest_raw = load_reviewed_input(root, manifest_ref)
    contract_ref = ref_for(root, CONTRACT_REL, 4 * 1024 * 1024)
    contract = load_json(read_ref(root, contract_ref, 4 * 1024 * 1024), "SOURCE_CONTRACT_JSON")
    sys.path.insert(0, str(root / "python"))
    public_gate_refs = require_public_gates(root, manifest, contract)
    need(manifest.get("public_gate_refs") == public_gate_refs, "INSTALLED_PUBLIC_GATE_BINDING")
    candidate_raw = verify_candidate_selector(root)
    candidate = load_json(candidate_raw, "INSTALLED_CANDIDATE_JSON")
    need(candidate.get("successor_freeze_ref") == manifest.get("successor_freeze_ref")
         and candidate.get("source_contract_ref") == manifest.get("source_contract_ref")
         and candidate.get("runtime_continuity") == manifest.get("runtime_continuity"),
         "INSTALLED_CANDIDATE_INPUT_BINDING")
    review_raw = read_ref(root, {"path":REVIEW_REL,"bytes":(root/REVIEW_REL).stat().st_size,
                                 "sha256":sha((root/REVIEW_REL).read_bytes())}, 2 * 1024 * 1024)
    review = load_json(review_raw, "ROOT_REVIEW_JSON")
    candidate_ref = {"path":CANDIDATE_REL,"bytes":len(candidate_raw),"sha256":sha(candidate_raw)}
    need(review.get("schema") == "native-readiness-epoch-source-review-v2"
         and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2"
         and review.get("candidate_ref") == candidate_ref, "ROOT_REVIEW_CANDIDATE_BINDING")
    sys.path.insert(0, str(root / "python"))
    gate_path = root / CANONICAL_GATE_REL
    gate_raw = read_ref(root, {"path":CANONICAL_GATE_REL,"bytes":gate_path.stat().st_size,
                               "sha256":sha(gate_path.read_bytes())}, 2 * 1024 * 1024)
    gate, loaded_raw = load_source_module(root, CANONICAL_GATE_REL, "runtime99_v24_installed_gate")
    need(loaded_raw == gate_raw, "INSTALLED_GATE_EXACT_BYTES")
    verify_gate_authority(gate, gate_raw, gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
    allocation = json.loads(read_ref(root, {"path":"config/telemetry-allocation-contract-v2.json",
        "bytes":(root/"config/telemetry-allocation-contract-v2.json").stat().st_size,
        "sha256":sha((root/"config/telemetry-allocation-contract-v2.json").read_bytes())}, 2 * 1024 * 1024))
    result = gate.verify(root, allocation)
    need(result.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and result.get("campaign_admission") is False and result.get("deployment_authorized") is False
         and result.get("scientific_qualification_reuse") is False, "STRICT_GATE_RESULT")
    result_raw = json_bytes(result)
    out = exclusive_write(root, STRICT_RESULT_REL, result_raw)
    return {"status":"V24_STRICT_GATE_VERIFIED_NOT_ADMISSION","strict_result_ref":out,
            "gate_ref":{"path":CANONICAL_GATE_REL,"bytes":len(gate_raw),"sha256":sha(gate_raw)},
            "campaign_admission":False,"deployment_authorized":False,"query_invoked":False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--verify-installed", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    try:
        ref = ref_for(root, INPUT_REL, 128 * 1024)
        need(ref["sha256"] == args.input_manifest_sha256, "INPUT_MANIFEST_CLI_SHA")
        result = verify_installed(root, ref) if args.verify_installed else prepare(root, ref)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (PacketError, OSError, KeyError, TypeError, ValueError) as exc:
        print(json.dumps({"status":"REFUSED","error":str(exc),"canonical_writes_performed":False,
                          "campaign_admission":False,"deployment_authorized":False,"query_invoked":False},sort_keys=True),file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
