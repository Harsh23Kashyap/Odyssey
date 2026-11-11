"""Isolated controller-only bridge for the exact deployed runtime99 generation.

This candidate never promotes old 551-generation rows.  It returns the pinned
runtime99 DeploymentGeneration only after the source-transition and bridge
review/activation chains agree with the current controller successor.  It does
not dispatch, deploy, or change budget policy.
"""
from __future__ import annotations

import hashlib
import json
import stat
import importlib.util
from pathlib import Path, PurePosixPath

DIR = "Q/recorder-backpressure-review-20261109-v1/activation-v12/bridge"
CANDIDATE_REL = DIR + "/bridge-candidate-v12.json"
REVIEW_REL = DIR + "/bridge-root-review-v12.json"
ACTIVATION_REL = DIR + "/bridge-activation-v12.json"
SOURCE_TRANSITION_CANDIDATE_REL = "Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/source-transition-candidate-v12.json"
SOURCE_TRANSITION_REVIEW_REL = "Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/source-transition-root-review-v12.json"
CONTINUITY_CONTRACT_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json"
CONTINUITY_RESULT_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/validation-result-v2.json"
CONTINUITY_VERIFIER_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v2/python/runtime99_readiness_continuity.py"
OWNER_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/owner-consent-v1.json"
PROPOSAL_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/proposal-v2.json"

PARENT_FREEZE = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
PARENT_BUILD = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
PARENT_INDEX = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
PARENT_PACKAGE = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
PARENT_LAYER = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
PARENT_PREFIX = "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"
CONTINUITY_RESULT_SHA = "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2"
CONTINUITY_RESULT_BYTES = 59716
CONTINUITY_CONTRACT_SHA = "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
CONTINUITY_CONTRACT_BYTES = 3642
CONTINUITY_VERIFIER_SHA = "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a"
CONTINUITY_VERIFIER_BYTES = 30706
OWNER_SHA = "108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85"
OWNER_BYTES = 1383
PROPOSAL_SHA = "81a2fd0f8d2c892fa0c170316458c17ac2e2e350adf1777e2c940ae99e7d9a56"
PROPOSAL_BYTES = 3709

ALLOWED_CONTROLLER_PATCHES = frozenset({
    "python/platform_logs.py",
    "tests/test_platform_scope.py",
    "tests/test_qualification_stress_alias.py",
    "tests/test_supplemental_archive_index.py",
    "python/auxiliary_roles.py",
    "python/campaign.py",
    "python/controller.py",
    "python/current-stress-policy-v2.json",
    "python/current_generation_archive_auditor.py",
    "python/current_native_qualification_transition.py",
    "python/expected_failure_accounting.py",
    "python/expected_fault_accounting.py",
    "python/fault_capture_binding_producer_v3.py",
    "python/readiness_budget_epoch_admission.py",
    "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
    "python/readiness_cell_cap_extension.py",
    "python/runtime99_controller_bridge.py",
    "python/runtime99_readiness_continuity.py",
    "python/t_witness.py",
    "tests/test_accounting_source_pins.py",
    "tests/test_auxiliary_schema.py",
    "tests/test_campaign.py",
    "tests/test_expected_failure_qualification_integration.py",
    "tests/test_fault_capture_binding_producer_v3.py",
    "tests/test_model_source_pin.py",
    "tests/test_operations.py",
    "tests/test_readiness_budget_epoch_admission.py",
    "tests/test_readiness_budget_epoch_policy.py",
    "tests/test_runtime99_controller_bridge.py",
    "python/application_timing.py",
    "tests/test_controller_current_generation_auditor.py",
    'tests/test_recorder_capacity_review.py',
    'tests/fixtures/recorder-capacity-loss-v1.json',
})

class Runtime99BridgeError(ValueError):
    pass

def _need(ok, code):
    if not ok:
        raise Runtime99BridgeError(code)

def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def _stat_identity(path: Path) -> dict:
    st = path.lstat()
    _need(stat.S_ISREG(st.st_mode), "LOCKED_PROOF_NOT_REGULAR")
    return {"device": st.st_dev, "inode": st.st_ino, "mode": stat.S_IMODE(st.st_mode),
            "bytes": st.st_size, "mtime_ns": st.st_mtime_ns}

def _ref(rel: str, raw: bytes) -> dict:
    return {"path": rel, "bytes": len(raw), "sha256": _sha(raw)}

def _read(root: Path, rel: str, maximum: int) -> bytes:
    p = PurePosixPath(rel) if isinstance(rel, str) else None
    _need(p is not None and not p.is_absolute() and p.as_posix() == rel
          and "\\" not in rel and all(x not in ("", ".", "..") for x in p.parts), "PATH_INVALID")
    path = root
    for part in p.parts:
        path = path / part
        _need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    _need(path.is_file(), "PATH_MISSING:" + rel)
    st = path.stat()
    _need(stat.S_ISREG(st.st_mode) and st.st_size <= maximum, "PATH_SIZE_OR_TYPE:" + rel)
    raw = path.read_bytes()
    _need(len(raw) == st.st_size, "PATH_CHANGED:" + rel)
    return raw

def _json(raw: bytes, label: str) -> dict:
    try:
        obj = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise Runtime99BridgeError(label + "_JSON") from exc
    _need(isinstance(obj, dict), label + "_OBJECT")
    return obj

def _read_ref(root: Path, ref: dict, maximum: int) -> bytes:
    _need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    raw = _read(root, ref["path"], maximum)
    _need(type(ref["bytes"]) is int and len(raw) == ref["bytes"]
          and ref["sha256"] == _sha(raw), "REF_IDENTITY")
    return raw

def runtime99_bridge_authority_selected(root: Path) -> bool:
    """Select the new bridge only when a bridge-chain document (or symlink) exists.

    Source-transition draft/review files alone are not bridge activation. Any
    bridge candidate/review/activation, including a malformed partial chain,
    selects strict validation and therefore fails closed if incomplete.
    """
    root = Path(root).resolve(strict=True)
    for rel in (CANDIDATE_REL, REVIEW_REL, ACTIVATION_REL):
        q = PurePosixPath(rel)
        path = root
        for part in q.parts:
            path = path / part
            if path.is_symlink():
                return True
        if path.exists():
            return True
    return False

def _matching_generation_row(index: dict, deployment: dict, label: str) -> dict:
    _need(isinstance(deployment, dict), label + "_DEPLOYMENT_SHAPE")
    identity = tuple(deployment.get(k) for k in ("function_name", "version", "package_sha256"))
    rows = [row for row in index.get("functions", [])
            if tuple(row.get(k) for k in ("function_name", "version", "package_sha256")) == identity]
    _need(len(rows) == 1, label + "_DEPLOYMENT_NOT_UNIQUE")
    return rows[0]

def _load_active_bridge(root: Path, current_generation=None, current_index=None,
                        deployment=None) -> dict:
    """Validate immutable bridge authority and optionally the live runtime view.

    The full 37-row continuity audit is run while preparing the source-transition
    review. Runtime calls recheck the exact result/verifier/contract bytes and all
    selector references, then compare the active runtime99 index and deployment.
    """
    root = Path(root).resolve(strict=True)
    candidate_raw = _read(root, CANDIDATE_REL, 2 * 1024 * 1024)
    candidate = _json(candidate_raw, "BRIDGE_CANDIDATE")
    _need(candidate.get("schema") == "runtime99-controller-bridge-candidate-v3"
          and candidate.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V3_NOT_ACTIVE",
          "BRIDGE_CANDIDATE_STATE")
    review_raw = _read(root, REVIEW_REL, 1024 * 1024)
    review = _json(review_raw, "BRIDGE_REVIEW")
    activation_raw = _read(root, ACTIVATION_REL, 1024 * 1024)
    activation = _json(activation_raw, "BRIDGE_ACTIVATION")
    candidate_ref = _ref(CANDIDATE_REL, candidate_raw)
    review_ref = _ref(REVIEW_REL, review_raw)
    _need(review.get("schema") == "runtime99-controller-bridge-root-review-v3"
          and review.get("status") == "ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3"
          and review.get("candidate_ref") == candidate_ref, "BRIDGE_REVIEW_BINDING")
    _need(activation.get("schema") == "runtime99-controller-bridge-activation-v3"
          and activation.get("status") == "ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V3"
          and activation.get("candidate_ref") == candidate_ref
          and activation.get("root_review_ref") == review_ref, "BRIDGE_ACTIVATION_BINDING")
    continuity = candidate.get("runtime_continuity")
    _need(isinstance(continuity, dict), "BRIDGE_CONTINUITY_REFS")
    owner_ref = candidate.get("owner_consent_ref")
    source_transition_candidate_ref = candidate.get("source_transition_candidate_ref")
    source_transition_ref = candidate.get("source_transition_review_ref")
    successor_freeze_ref = candidate.get("successor_freeze_ref")
    successor_build_ref = candidate.get("successor_build_ref")
    _need(review.get("owner_consent_ref") == owner_ref
          and review.get("runtime_continuity_result_ref") == continuity.get("result_ref")
          and review.get("source_transition_candidate_ref") == source_transition_candidate_ref
          and review.get("source_transition_review_ref") == source_transition_ref
          and review.get("successor_freeze_ref") == successor_freeze_ref
          and review.get("successor_build_ref") == successor_build_ref
          and review.get("controller_patch_paths") == candidate.get("controller_patch_paths"),
          "BRIDGE_REVIEW_CHAIN_BINDING")
    _need(activation.get("owner_consent_ref") == owner_ref
          and activation.get("runtime_continuity_result_ref") == continuity.get("result_ref")
          and activation.get("source_transition_candidate_ref") == source_transition_candidate_ref
          and activation.get("source_transition_review_ref") == source_transition_ref
          and activation.get("successor_freeze_ref") == successor_freeze_ref
          and activation.get("successor_build_ref") == successor_build_ref,
          "BRIDGE_ACTIVATION_CHAIN_BINDING")
    for doc in (candidate, review, activation):
        _need(doc.get("campaign_admission") is False
              and doc.get("deployment_authorized") is False
              and doc.get("scientific_qualification_reuse") is False,
              "BRIDGE_AUTHORITY_FLAGS")
    _need(owner_ref == {"path": OWNER_REL, "bytes": OWNER_BYTES, "sha256": OWNER_SHA},
          "BRIDGE_OWNER_REF")
    owner = _json(_read_ref(root, owner_ref, 64 * 1024), "BRIDGE_OWNER")
    _need(owner.get("schema") == "readiness-three-cell-owner-consent-v1"
          and owner.get("status") == "OWNER_APPROVED_NOT_ACTIVATED"
          and owner.get("lambda_invocation_authorized_by_this_receipt_alone") is False
          and owner.get("activation_issued") is False
          and owner.get("cells") == [
              {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5,
               "new_absolute_cap": 7, "additional_attempts_max": 2},
              {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5,
               "new_absolute_cap": 7, "additional_attempts_max": 2},
              {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4,
               "new_absolute_cap": 6, "additional_attempts_max": 2},
          ]
          and owner.get("maximum_additional_attempts") == 6
          and owner.get("shared_readiness_ceiling") == 231
          and owner.get("global_attempt_ceiling") == 15584
          and owner.get("proposal_ref") == {"path": PROPOSAL_REL, "bytes": PROPOSAL_BYTES,
                                             "sha256": PROPOSAL_SHA}
          and owner.get("all_other_cells_unchanged") is True
          and owner.get("all_previous_dispatches_remain_charged") is True
          and owner.get("dispatch_refunds") is False,
          "BRIDGE_OWNER_STATUS")
    _read_ref(root, owner["proposal_ref"], 64 * 1024)
    expected = {
        "contract_ref": {"path": CONTINUITY_CONTRACT_REL, "bytes": CONTINUITY_CONTRACT_BYTES,
                         "sha256": CONTINUITY_CONTRACT_SHA},
        "verifier_ref": {"path": CONTINUITY_VERIFIER_REL, "bytes": CONTINUITY_VERIFIER_BYTES,
                         "sha256": CONTINUITY_VERIFIER_SHA},
        "result_ref": {"path": CONTINUITY_RESULT_REL, "bytes": CONTINUITY_RESULT_BYTES,
                       "sha256": CONTINUITY_RESULT_SHA},
    }
    for key, pin in expected.items():
        value = continuity.get(key)
        _need(isinstance(value, dict) and all(value.get(k) == v for k, v in pin.items()),
              "BRIDGE_CONTINUITY_PIN:" + key)
        _read_ref(root, value, 32 * 1024 * 1024)
    result = _json(_read_ref(root, continuity["result_ref"], 2 * 1024 * 1024), "BRIDGE_CONTINUITY_RESULT")
    _need(result.get("schema") == "readiness-runtime99-continuity-result-v1"
          and result.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION"
          and result.get("source_freeze_sha256") == PARENT_FREEZE
          and result.get("build_manifest_sha256") == PARENT_BUILD
          and result.get("deployment_index_sha256") == PARENT_INDEX
          and result.get("current_dispatches") == result.get("current_settled") == result.get("current_eligible") == 37
          and result.get("new_native_qualification_claimed") is False
          and result.get("query_invoked") is False
          and result.get("trace_reaudit_performed") is False
          and result.get("reserve_opened") is False
          and result.get("campaign_admission") is False
          and result.get("deployment_authorized") is False,
          "BRIDGE_CONTINUITY_RESULT_STATE")
    parent = candidate.get("parent_runtime")
    _need(parent == {"source_freeze_sha256": PARENT_FREEZE,
                     "build_manifest_sha256": PARENT_BUILD,
                     "deployment_index_sha256": PARENT_INDEX,
                     "worker_package_sha256": PARENT_PACKAGE,
                     "telemetry_layer_sha256": PARENT_LAYER,
                     "function_prefix": PARENT_PREFIX}, "BRIDGE_PARENT_RUNTIME")
    _need(isinstance(source_transition_ref, dict), "BRIDGE_SOURCE_TRANSITION_REF")
    source_transition = _json(_read_ref(root, source_transition_ref, 1024 * 1024), "BRIDGE_SOURCE_TRANSITION_REVIEW")
    _need(isinstance(source_transition_candidate_ref, dict)
          and source_transition_candidate_ref.get("path") == SOURCE_TRANSITION_CANDIDATE_REL,
          "BRIDGE_SOURCE_TRANSITION_CANDIDATE_REF")
    source_transition_candidate = _json(_read_ref(root, source_transition_candidate_ref, 2 * 1024 * 1024),
                                        "BRIDGE_SOURCE_TRANSITION_CANDIDATE")
    _need(source_transition_candidate.get("schema") == "runtime99-controller-source-transition-candidate-v3"
          and source_transition_candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION"
          and source_transition_candidate.get("runtime_parent") == source_transition.get("runtime_parent")
          and source_transition_candidate.get("successor_freeze_ref") == candidate.get("successor_freeze_ref")
          and source_transition_candidate.get("successor_build_ref") == candidate.get("successor_build_ref"),
          "BRIDGE_SOURCE_TRANSITION_CANDIDATE_BINDING")
    _need(source_transition.get("schema") == "native-readiness-epoch-source-review-v3"
          and source_transition.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3"
          and source_transition.get("successor_freeze_ref") == candidate.get("successor_freeze_ref")
          and source_transition.get("successor_build_ref") == candidate.get("successor_build_ref"),
          "BRIDGE_SOURCE_TRANSITION_BINDING")
    _need(source_transition.get("runtime_parent") == {
          "source_freeze_sha256": PARENT_FREEZE,
          "build_manifest_sha256": PARENT_BUILD,
          "deployment_index_sha256": PARENT_INDEX,
          "worker_package_sha256": PARENT_PACKAGE,
          "telemetry_layer_sha256": PARENT_LAYER,
          "function_prefix": PARENT_PREFIX}, "BRIDGE_SOURCE_TRANSITION_PARENT")
    native_parent_proof_refs = source_transition_candidate.get("native_parent_proof_refs")
    _need(isinstance(native_parent_proof_refs, list) and native_parent_proof_refs
          and source_transition.get("native_parent_proof_refs") == native_parent_proof_refs
          and native_parent_proof_refs == sorted(native_parent_proof_refs, key=lambda x:x.get("path", "")),
          "BRIDGE_NATIVE_PARENT_PROOF_REF_BINDING")
    for proof_ref in native_parent_proof_refs:
        _read_ref(root, proof_ref, 32 * 1024 * 1024)
    successor_freeze = successor_freeze_ref
    successor_build = successor_build_ref
    _need(isinstance(successor_freeze, dict) and isinstance(successor_build, dict), "BRIDGE_SUCCESSOR_REFS")
    _read_ref(root, successor_freeze, 32 * 1024 * 1024)
    build = _json(_read_ref(root, successor_build, 2 * 1024 * 1024), "BRIDGE_SUCCESSOR_BUILD")
    _need(build.get("source_freeze_sha256") == successor_freeze["sha256"]
          and build.get("package_sha256") == PARENT_PACKAGE
          and build.get("telemetry_layer_sha256") == PARENT_LAYER,
          "BRIDGE_SUCCESSOR_NATIVE_IDENTITY")
    active_freeze_raw = _read(root, "evidence/source/freeze.json", 32 * 1024 * 1024)
    active_build_raw = _read(root, "evidence/build/manifest.json", 2 * 1024 * 1024)
    _need(_sha(active_freeze_raw) == successor_freeze["sha256"]
          and _sha(active_build_raw) == successor_build["sha256"],
          "BRIDGE_ACTIVE_SOURCE_BUILD_MISMATCH")
    patch_paths = candidate.get("controller_patch_paths")
    _need(isinstance(patch_paths, list) and patch_paths
          and len(set(patch_paths)) == len(patch_paths)
          and set(patch_paths) <= ALLOWED_CONTROLLER_PATCHES,
          "BRIDGE_PATCH_ALLOWLIST")
    _need(candidate.get("current_runtime_identity_unchanged") is True
          and candidate.get("predecessor_551_rows_eligible") is False
          and candidate.get("new_measurements_claimed") is False,
          "BRIDGE_COHORT_FLAGS")

    from deployment_generation import DeploymentGeneration, validate_generation_index
    old_build_ref = candidate.get("parent_build_ref")
    old_index_ref = candidate.get("parent_index_ref")
    old_freeze_ref = candidate.get("parent_freeze_ref")
    for ref, sha in ((old_freeze_ref, PARENT_FREEZE), (old_build_ref, PARENT_BUILD), (old_index_ref, PARENT_INDEX)):
        _need(isinstance(ref, dict) and ref.get("sha256") == sha, "BRIDGE_PARENT_REF")
    freeze = _json(_read_ref(root, old_freeze_ref, 32 * 1024 * 1024), "BRIDGE_PARENT_FREEZE")
    old_build_doc = _json(_read_ref(root, old_build_ref, 2 * 1024 * 1024), "BRIDGE_PARENT_BUILD")
    index = _json(_read_ref(root, old_index_ref, 4 * 1024 * 1024), "BRIDGE_PARENT_INDEX")
    _need(old_build_doc.get("source_freeze_sha256") == PARENT_FREEZE
          and old_build_doc.get("package_sha256") == PARENT_PACKAGE
          and old_build_doc.get("telemetry_layer_sha256") == PARENT_LAYER,
          "BRIDGE_PARENT_BUILD_IDENTITY")
    native_fields = ("bootstrap_sha256", "extension_sha256", "launcher_sha256",
        "remote_trace_memory_identity", "build_toolchain", "architecture",
        "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
        "extension_payload_install_path", "launcher_rlimit_as_bytes")
    _need(all(old_build_doc.get(key) == build.get(key) for key in native_fields),
          "BRIDGE_SUCCESSOR_NATIVE_FIELDS_CHANGED")
    generation = DeploymentGeneration(PARENT_FREEZE, PARENT_BUILD, PARENT_PACKAGE, PARENT_LAYER,
        PARENT_PREFIX, root / "evidence/deployment/generations" / PARENT_FREEZE / PARENT_BUILD)
    validate_generation_index(index, generation, json.loads((root / "config/campaign.json").read_bytes()))
    if current_generation is not None:
        _need((current_generation.source_freeze_sha256, current_generation.build_manifest_sha256,
               current_generation.worker_package_sha256, current_generation.telemetry_layer_sha256,
               current_generation.function_prefix) ==
              (PARENT_FREEZE, PARENT_BUILD, PARENT_PACKAGE, PARENT_LAYER, PARENT_PREFIX),
              "BRIDGE_LIVE_GENERATION_MISMATCH")
    if current_index is not None:
        _need(current_index == index, "BRIDGE_LIVE_INDEX_MISMATCH")
    if deployment is not None:
        _matching_generation_row(index, deployment, "BRIDGE_LIVE")
    refs = [candidate_ref, review_ref, _ref(ACTIVATION_REL, activation_raw), owner_ref,
            continuity["contract_ref"], continuity["verifier_ref"], continuity["result_ref"],
            source_transition_candidate_ref, source_transition_ref, successor_freeze, successor_build,
            old_freeze_ref, old_build_ref, old_index_ref, *native_parent_proof_refs]
    proof_stats = {}
    for ref in refs:
        _read_ref(root, ref, 32 * 1024 * 1024)
        proof_stats[ref["path"]] = _stat_identity(root / ref["path"])
    return {"generation": generation, "index": index,
            "bridge_provenance": {"status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED",
              "runtime_source_freeze_sha256": PARENT_FREEZE,
              "runtime_build_manifest_sha256": PARENT_BUILD,
              "runtime_deployment_index_sha256": PARENT_INDEX,
              "controller_source_freeze_sha256": successor_freeze["sha256"],
              "controller_build_manifest_sha256": successor_build["sha256"],
              "continuity_result_sha256": CONTINUITY_RESULT_SHA,
              "current_runtime_dispatches_preserved": 37,
              "predecessor_551_rows_eligible": False,
              "scientific_qualification_reuse": False,
              "campaign_admission": False,
              "candidate_ref": candidate_ref,
              "root_review_ref": review_ref,
              "activation_ref": _ref(ACTIVATION_REL, activation_raw),
              "locked_proof_stats": proof_stats},
            "locked_proof_stats": proof_stats}

def _verify_source_transition(root: Path) -> dict:
    allocation = _json(_read(root, "config/telemetry-allocation-contract-v2.json", 1024 * 1024),
                       "BRIDGE_ALLOCATION")
    gate_path = root / "python/current_native_qualification_transition.py"
    gate_raw = _read(root, "python/current_native_qualification_transition.py", 1024 * 1024)
    spec = importlib.util.spec_from_file_location("_runtime99_source_gate_verified_bytes", gate_path)
    _need(spec is not None and spec.loader is not None, "BRIDGE_SOURCE_GATE_IMPORT")
    gate = importlib.util.module_from_spec(spec)
    exec(compile(gate_raw, str(gate_path), "exec"), gate.__dict__)
    _need(gate.normalized_runtime99_gate_sha256(gate_raw) == gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
          "BRIDGE_SOURCE_GATE_SELF_PIN")
    result = gate.verify(root, allocation)
    binding = result.get("binding", {})
    active = binding.get("active_current", {})
    _need(active.get("source_freeze_sha256") == PARENT_FREEZE
          and active.get("build_manifest_sha256") == PARENT_BUILD
          and active.get("deployment_index_sha256") == PARENT_INDEX,
          "BRIDGE_SOURCE_GATE_PARENT_NOT_RUNTIME99")
    return result

def _allocation_successor_runtime(root, config, worker_package, layer_package):
    manifest = root / "evidence/build/manifest.json"
    if not manifest.exists() and not manifest.is_symlink():
        return None
    build = _json(_read(root, "evidence/build/manifest.json", 2 * 1024 * 1024), "ACTIVE_BUILD")
    transition = build.get("controller_transition") or {}
    if "combined_allocation_review_ref" not in transition:
        return None

    from allocation_runtime_continuity import (
        PARENT_CLOSURE_REF, locked_runtime_provenance, replay_parent_runtime, validated_runtime_baseline,
    )
    from combined_allocation_qualification import qualify_controller_successor

    evidence = qualify_controller_successor(root, transition["combined_allocation_review_ref"])
    predecessor = replay_parent_runtime(root)
    generation = validated_runtime_baseline(root, config, worker_package, layer_package, evidence)
    _need(generation.function_prefix == predecessor["runtime_prefix"]
          and predecessor["runtime_index_sha256"] == PARENT_INDEX,
          "BRIDGE_ALLOCATION_PREDECESSOR_IDENTITY")
    evidence["consumed_refs"].extend([PARENT_CLOSURE_REF, *predecessor["consumed_refs"]])
    return generation, locked_runtime_provenance(root, evidence)


def resolve_runtime99(root, config, worker_package, layer_package=None, *, purpose=None):
    """Use the legacy current resolver unless a bridge authority chain is selected."""
    if config.get("campaign_id") != "lambda-granular-v3-capture-r10":
        raise Runtime99BridgeError("BRIDGE_WRONG_CAMPAIGN")
    root = Path(root).resolve(strict=True)
    if not runtime99_bridge_authority_selected(root):
        from deployment_generation import resolve_generation
        return resolve_generation(root, config, worker_package, layer_package), None
    successor = _allocation_successor_runtime(root, config, worker_package, layer_package)
    if successor is not None:
        generation, provenance = successor
        return generation, {**provenance, "purpose": purpose, "combined_allocation_successor": True}
    _verify_source_transition(root)
    bridge = _load_active_bridge(root, None, None, None)
    from deployment_generation import _file_sha
    _need(_file_sha(worker_package) == PARENT_PACKAGE, "BRIDGE_WORKER_PACKAGE_MISMATCH")
    _need(layer_package is not None and _file_sha(layer_package) == PARENT_LAYER,
          "BRIDGE_LAYER_PACKAGE_MISMATCH")
    result = bridge["generation"]
    return result, {**bridge["bridge_provenance"], "purpose": purpose}

def validate_active_bridge_authority(root):
    """Public ref-only gate for the cap extension; verifies the full bridge chain."""
    bridge = _load_active_bridge(Path(root), None, None, None)
    return bridge["bridge_provenance"]

def current_auditor_runtime_view(root, config):
    """Return runtime99 auditor view while keeping controller successor separate."""
    root = Path(root).resolve(strict=True)
    from controller import build_artifact_path
    worker = build_artifact_path(root, "worker_package_path", "worker.zip")
    layer = build_artifact_path(root, "telemetry_layer_path", "telemetry-layer.zip")
    if not runtime99_bridge_authority_selected(root):
        from deployment_generation import resolve_generation, generation_index_path, validate_generation_index
        generation = resolve_generation(root, config, worker, layer)
        index_path = generation_index_path(generation)
        index_rel = index_path.relative_to(root).as_posix()
        index_raw = _read(root, index_rel, 4 * 1024 * 1024)
        index = _json(index_raw, "LEGACY_CURRENT_INDEX")
        validate_generation_index(index, generation, config)
        by_memory = {row["memory_mb"]: {k: row[k] for k in ("function_name", "version", "package_sha256")}
                     for row in index["functions"]}
        identity = {"source_freeze_sha256": generation.source_freeze_sha256,
                    "build_manifest_sha256": generation.build_manifest_sha256,
                    "worker_package_sha256": generation.worker_package_sha256,
                    "telemetry_layer_sha256": generation.telemetry_layer_sha256,
                    "function_prefix": generation.function_prefix}
        return config, identity, _sha(index_raw), by_memory
    from deployment_generation import load_generation_index
    generation, _ = resolve_runtime99(root, config, worker, layer, purpose="auditor")
    index = load_generation_index(generation, config)
    by_memory = {row["memory_mb"]: {k: row[k] for k in ("function_name", "version", "package_sha256")}
                 for row in index["functions"]}
    identity = {"source_freeze_sha256": generation.source_freeze_sha256,
                "build_manifest_sha256": generation.build_manifest_sha256,
                "worker_package_sha256": generation.worker_package_sha256,
                "telemetry_layer_sha256": generation.telemetry_layer_sha256,
                "function_prefix": generation.function_prefix}
    index_sha = _sha(_read(Path(root),
        "evidence/deployment/generations/" + PARENT_FREEZE + "/" + PARENT_BUILD + "/index.json",
        4 * 1024 * 1024))
    _need(index_sha == PARENT_INDEX, "BRIDGE_AUDITOR_INDEX_SHA")
    return config, identity, index_sha, by_memory

def validate_runtime99_context(root, config, generation, generation_index, deployment):
    """Validate the bridge for readiness setup; parent-source operation is unchanged."""
    root = Path(root).resolve(strict=True)
    if not runtime99_bridge_authority_selected(root):
        return None
    source_raw = _read(root, "evidence/source/freeze.json", 32 * 1024 * 1024)
    build_raw = _read(root, "evidence/build/manifest.json", 2 * 1024 * 1024)
    _verify_source_transition(root)
    bridge = _load_active_bridge(root, generation, generation_index, deployment)
    return bridge["bridge_provenance"]

def assert_runtime99_bridge_locked(root, config, generation, generation_index, deployment,
                                   expected_bridge, purpose=None, *, main_deployment=None,
                                   worker_selection=None, cell=None, block=None):
    """Cheap selector/identity recheck called under the existing dispatch lock."""
    root = Path(root).resolve(strict=True)
    if expected_bridge is None:
        _need(not runtime99_bridge_authority_selected(root),
              "BRIDGE_AUTHORITY_APPEARED_AFTER_CONTEXT")
        return None
    _need(isinstance(expected_bridge, dict)
          and expected_bridge.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED",
          "BRIDGE_LOCKED_PROVENANCE_REQUIRED")
    candidate_raw = _read(root, CANDIDATE_REL, 2 * 1024 * 1024)
    review_raw = _read(root, REVIEW_REL, 1024 * 1024)
    activation_raw = _read(root, ACTIVATION_REL, 1024 * 1024)
    _need(_ref(CANDIDATE_REL, candidate_raw) == expected_bridge.get("candidate_ref")
          and _ref(REVIEW_REL, review_raw) == expected_bridge.get("root_review_ref")
          and _ref(ACTIVATION_REL, activation_raw) == expected_bridge.get("activation_ref"),
          "BRIDGE_LOCKED_AUTHORITY_CHANGED")
    expected_stats = expected_bridge.get("locked_proof_stats")
    _need(isinstance(expected_stats, dict), "BRIDGE_LOCKED_PROOF_STATS")
    for rel, expected_stat in expected_stats.items():
        q = PurePosixPath(rel)
        _need(not q.is_absolute() and q.as_posix() == rel
              and all(x not in ("", ".", "..") for x in q.parts), "BRIDGE_LOCKED_PATH")
        path = root
        for part in q.parts:
            path = path / part
            _need(not path.is_symlink(), "BRIDGE_LOCKED_SYMLINK")
        _need(_stat_identity(path) == expected_stat, "BRIDGE_LOCKED_PROOF_CHANGED:" + rel)
    from deployment_generation import generation_index_path, validate_generation_index
    idx_path = generation_index_path(generation)
    _need(not idx_path.is_symlink() and idx_path.is_file()
          and _sha(idx_path.read_bytes()) == PARENT_INDEX, "BRIDGE_LOCKED_INDEX_CHANGED")
    validate_generation_index(generation_index, generation,
                              json.loads((root / "config/campaign.json").read_bytes()))
    _need(config.get("campaign_id") == "lambda-granular-v3-capture-r10", "BRIDGE_WRONG_CAMPAIGN")
    main_row = main_deployment if main_deployment is not None else deployment
    matched_main = _matching_generation_row(generation_index, main_row, "BRIDGE_LOCKED_MAIN")
    if isinstance(cell, dict) and cell.get("memory_mb") is not None:
        _need(matched_main.get("memory_mb") == cell.get("memory_mb"),
              "BRIDGE_LOCKED_MAIN_MEMORY_CHANGED")
    if worker_selection is None:
        _need(block != "auxiliary" and deployment == main_row, "BRIDGE_MAIN_DISPATCH_IDENTITY")
    else:
        _need(block == "auxiliary" and isinstance(cell, dict)
              and worker_selection.get("deployment") == deployment
              and worker_selection.get("role") in ("output", "auxiliary_t"),
              "BRIDGE_AUXILIARY_ROLE_BINDING")
        main_identity = {"source_freeze_sha256": generation.source_freeze_sha256,
                         "build_manifest_sha256": generation.build_manifest_sha256,
                         "worker_package_sha256": generation.worker_package_sha256,
                         "telemetry_layer_sha256": generation.telemetry_layer_sha256,
                         "telemetry_layer_arn": (generation_index.get("telemetry_layer") or {}).get("arn")}
        workloads = json.loads((root / "config/workloads.json").read_bytes())
        from worker_roles import load_output_role, select_worker_role
        from auxiliary_roles import load_auxiliary_roles, select_auxiliary_role
        main_by_memory = {row["memory_mb"]: row for row in generation_index["functions"]}
        output, t_role = load_auxiliary_roles(root, config, workloads, main_identity,
            main_by_memory, load_output_role, select_worker_role)
        selected = select_auxiliary_role("auxiliary", cell, workloads, main_by_memory,
            output, t_role, select_worker_role)
        _need(selected == worker_selection and deployment == selected.get("deployment"),
              "BRIDGE_AUXILIARY_ROLE_CHANGED_UNDER_LOCK")
    return {**expected_bridge, "purpose": purpose}
