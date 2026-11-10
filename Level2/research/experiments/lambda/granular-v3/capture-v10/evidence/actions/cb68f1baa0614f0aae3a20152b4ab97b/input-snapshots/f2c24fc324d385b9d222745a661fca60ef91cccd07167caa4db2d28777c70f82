"""Readiness budget epoch controller boundary. Missing reviewed generation bridge is fail-closed."""
from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

CONTRACT_REL = "python/readiness_budget_epoch_contract.json"
APPROVAL_REL = "python/readiness_budget_epoch_approval.json"
POLICY_REL = "python/readiness_budget_epoch_policy.py"
CONTRACT_SHA256 = "66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d"
APPROVAL_SHA256 = "ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5"
TRANSITION_REL = "evidence/qualification/readiness-budget-epoch-v1/controller-only-transition.json"
TRANSITION_REVIEW_REL = "evidence/qualification/readiness-budget-epoch-v1/controller-only-transition-review.json"
TRANSITION_ACTIVATION_REL = "evidence/qualification/readiness-budget-epoch-v1/controller-only-transition-activation.json"
NATIVE_EPOCH_DIR = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1"
NATIVE_EPOCH_CANDIDATE_REL = NATIVE_EPOCH_DIR + "/candidate.json"
NATIVE_EPOCH_REVIEW_REL = NATIVE_EPOCH_DIR + "/root-review-v1.json"
NATIVE_EPOCH_ACTIVATION_REL = NATIVE_EPOCH_DIR + "/activation-v1.json"
NATIVE_EPOCH_RESTART_REVIEW_REL = NATIVE_EPOCH_DIR + "/readiness-restart-review-v1.json"
NATIVE_EPOCH_GATE_REL = "python/current_native_qualification_transition.py"

_VERIFIED_CONTEXT_SEAL = object()

@dataclass(frozen=True)
class VerifiedReadinessContext:
    transition: dict
    generation_identity: dict
    deployment_identity: dict
    generation_index_sha256: str
    source_freeze_sha256: str
    build_manifest_sha256: str
    transition_sha256: str
    review_sha256: str
    activation_sha256: str
    artifact_stats: dict
    artifact_paths: dict
    ledger_state: object
    restart_review_path: str
    restart_review_sha256: str | None
    historical_postbaseline_attempts: tuple
    historical_postbaseline_deployments: tuple
    native_epoch_binding: object | None
    runtime99_bridge_binding: object | None
    runtime_build_manifest_ref: dict | None
    _seal: object

def _read_regular(root, rel, maximum=256 * 1024):
    root = Path(root).resolve()
    path = root / rel
    current = root
    for part in Path(rel).parts:
        if part in ("", ".", ".."):
            raise ValueError("READINESS_EPOCH_PATH_INVALID")
        current = current / part
        if current.is_symlink():
            raise ValueError("READINESS_EPOCH_PATH_SYMLINK")
    if not path.is_file():
        raise ValueError("READINESS_EPOCH_INPUT_MISSING:" + rel)
    raw = path.read_bytes()
    if len(raw) > maximum:
        raise ValueError("READINESS_EPOCH_INPUT_SIZE_LIMIT:" + rel)
    return raw

def load_epoch_inputs(root):
    from readiness_budget_epoch_policy import PolicyError, validate_approval
    contract_raw = _read_regular(root, CONTRACT_REL)
    if hashlib.sha256(contract_raw).hexdigest() != CONTRACT_SHA256:
        raise ValueError("READINESS_EPOCH_CONTRACT_BYTES_CHANGED")
    contract = json.loads(contract_raw)
    approval_raw = _read_regular(root, APPROVAL_REL)
    approval_ref = contract.get("approval_record_ref", {})
    if (type(approval_ref.get("bytes")) is not int or len(approval_raw) != approval_ref["bytes"]
            or hashlib.sha256(approval_raw).hexdigest() != approval_ref.get("sha256")):
        raise ValueError("READINESS_EPOCH_APPROVAL_RAW_BYTES_MISMATCH")
    approval = json.loads(approval_raw)
    try:
        validate_approval(contract, approval)
    except PolicyError as exc:
        raise ValueError("READINESS_EPOCH_APPROVAL_OR_CONTRACT_INVALID:" + str(exc)) from exc
    return contract, approval, approval_raw

def _ledger_parts(root, contract):
    from readiness_budget_epoch_policy import create_validated_ledger_state
    return create_validated_ledger_state(Path(root) / contract["baseline_ledger"]["path"], contract)

def overlay_readiness_allocation(root, config, allocations, allocation_policy):
    """Apply the approved +50 overlay after R10's 181/reallocation checks."""
    contract, _approval, _approval_raw = load_epoch_inputs(root)
    scope = contract["scope"]
    expected_other = scope["other_allocations_after"]
    if (config.get("campaign_id") != "lambda-granular-v3-capture-r10"
            or type(config.get("attempt_ceiling")) is not int or config["attempt_ceiling"] != 15584
            or type(allocations.get("readiness")) is not int or allocations["readiness"] != 181
            or {k:v for k,v in allocations.items() if k != "readiness"} != expected_other
            or any(type(v) is not int for v in allocations.values())):
        raise ValueError("READINESS_EPOCH_ALLOCATION_BASELINE_MISMATCH")
    allocations = dict(allocations)
    allocations["readiness"] = 231
    result = dict(allocation_policy)
    result["readiness_epoch_overlay"] = {
        "status": "USER_APPROVED_OVERLAY_NOT_DISPATCH_AUTHORITY",
        "contract_sha256": CONTRACT_SHA256,
        "approval_raw_sha256": APPROVAL_SHA256,
        "shared_readiness_ceiling_before": 181,
        "shared_readiness_ceiling_after": 231,
        "global_attempt_ceiling_unchanged": 15584,
        "other_allocations_unchanged": True,
        "historical_charges_refunded": False,
        "source_epoch_requalification_required": True,
    }
    return allocations, result

def approved_absolute_cell_caps(root, config, prior_caps=None):
    contract, _approval, _raw = load_epoch_inputs(root)
    if (config.get("campaign_id") != contract["scope"]["campaign_id"]
            or type(config.get("attempt_ceiling")) is not int or config["attempt_ceiling"] != 15584
            or config.get("blocks", {}).get("readiness", {}).get("cells") != 40
            or config.get("blocks", {}).get("readiness", {}).get("cap") != 2):
        raise ValueError("READINESS_EPOCH_CELL_SCOPE_CONFIGURATION_MISMATCH")
    caps = {cell: count + 2 for cell, count in contract["scope"]["baseline_current_campaign_dispatches"].items()}
    prior_caps = prior_caps or {}
    if any(type(v) is not int for v in prior_caps.values()):
        raise ValueError("READINESS_EPOCH_PRIOR_CELL_CAP_TYPE")
    if any(prior_caps.get(cell, 0) > cap for cell, cap in caps.items()):
        raise ValueError("READINESS_EPOCH_PRIOR_APPROVAL_EXCEEDS_NEW_DELTA")
    from readiness_cell_cap_extension import apply_readiness_cell_cap_extension
    return apply_readiness_cell_cap_extension(root, config, caps, prior_caps)

def _generation_dict(generation):
    return {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
    }

def _build_manifest_bytes(root, expected_sha256, manifest_ref=None):
    root=Path(root).resolve()
    if manifest_ref is None:
        path=root/"evidence/build/manifest.json"
    else:
        if (not isinstance(manifest_ref, dict)
                or set(manifest_ref) != {"path", "bytes", "sha256"}
                or manifest_ref.get("sha256") != expected_sha256
                or type(manifest_ref.get("bytes")) is not int
                or not isinstance(manifest_ref.get("path"), str)):
            raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_REF_INVALID")
        rel=Path(manifest_ref["path"])
        protected={"reserve", "sealed-reserve", "confirmation", "sealed-confirmation"}
        if (rel.is_absolute() or not rel.parts or ".." in rel.parts
                or any(part.casefold() in protected for part in rel.parts)):
            raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_REF_PATH_INVALID")
        path=root/rel
        current=root
        for part in rel.parts[:-1]:
            current=current/part
            if current.is_symlink() or not current.is_dir():
                raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_REF_ANCESTOR_INVALID")
    if path.is_symlink() or not path.is_file():
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_MISSING_OR_SYMLINK")
    raw=path.read_bytes()
    if (hashlib.sha256(raw).hexdigest()!=expected_sha256
            or (manifest_ref is not None and len(raw)!=manifest_ref["bytes"])):
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_IDENTITY_MISMATCH")
    try:
        return raw,json.loads(raw)
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_INVALID") from exc

def _artifact_paths(root, expected_build_sha256, manifest=None, manifest_ref=None):
    """Validate frozen manifest bytes before resolving or statting any target."""
    root=Path(root).resolve()
    raw,actual_manifest=_build_manifest_bytes(root,expected_build_sha256,manifest_ref)
    if manifest is not None and actual_manifest!=manifest:
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_IDENTITY_MISMATCH")
    manifest=actual_manifest
    lambda_dir=manifest.get("lambda_dir")
    worker_rel=manifest.get("worker_package_path")
    layer_rel=manifest.get("telemetry_layer_path")
    relatives={
        "source_freeze":Path("evidence/source/freeze.json"),
        "build_manifest":Path("evidence/build/manifest.json"),
        "bootstrap":Path(lambda_dir)/"bootstrap"/"bootstrap" if isinstance(lambda_dir,str) else Path("/invalid"),
        "helper":Path(lambda_dir)/"telemetry-extension"/"bootstrap" if isinstance(lambda_dir,str) else Path("/invalid"),
        "launcher":Path(lambda_dir).parent/"telemetry-limit-launcher" if isinstance(lambda_dir,str) else Path("/invalid"),
        "worker_package":Path(worker_rel) if isinstance(worker_rel,str) else Path("/invalid"),
        "telemetry_layer":Path(layer_rel) if isinstance(layer_rel,str) else Path("/invalid"),
    }
    protected={"reserve","sealed-reserve","confirmation","sealed-confirmation"}
    for name,relative in relatives.items():
        if (not isinstance(relative,Path) or relative.is_absolute() or not relative.parts
                or ".." in relative.parts or protected.intersection(relative.parts)):
            raise ValueError("READINESS_EPOCH_BUILD_ARTIFACT_PATH_INVALID:"+name)
    # Complete lexical checks for every manifest-controlled target before any
    # target component is inspected, statted, or opened.
    for relative in relatives.values():
        if not (root/relative).is_relative_to(root):
            raise ValueError("READINESS_EPOCH_BUILD_ARTIFACT_PATH_INVALID")
    for name,relative in relatives.items():
        candidate=root/relative
        current=root
        for part in relative.parts:
            current=current/part
            if current.is_symlink():
                raise ValueError("READINESS_EPOCH_BUILD_ARTIFACT_SYMLINK:"+name)
        if not candidate.is_file():
            raise ValueError("READINESS_EPOCH_BUILD_ARTIFACT_MISSING:"+name)
    return {name:root/relative for name,relative in relatives.items()}

def _active_build_identity(root, generation, manifest_ref=None):
    root=Path(root).resolve()
    _raw,manifest=_build_manifest_bytes(root,generation.build_manifest_sha256,manifest_ref)
    paths=_artifact_paths(root,generation.build_manifest_sha256,manifest,manifest_ref)
    manifest_fields={"helper_sha256":"extension_sha256","worker_package_sha256":"package_sha256"}
    for field,name in (("bootstrap_sha256","bootstrap"),("helper_sha256","helper"),
                       ("launcher_sha256","launcher"),("worker_package_sha256","worker_package"),
                       ("telemetry_layer_sha256","telemetry_layer")):
        digest=hashlib.sha256()
        with paths[name].open("rb") as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b""):
                digest.update(chunk)
        if digest.hexdigest()!=manifest.get(manifest_fields.get(field,field)):
            raise ValueError("READINESS_EPOCH_BUILD_ARTIFACT_HASH_MISMATCH:"+field)
    return {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "bootstrap_sha256": manifest.get("bootstrap_sha256"),
        "helper_sha256": manifest.get("extension_sha256"),
        "launcher_sha256": manifest.get("launcher_sha256"),
        "worker_package_sha256": manifest.get("package_sha256"),
        "telemetry_layer_sha256": manifest.get("telemetry_layer_sha256"),
        "architecture": manifest.get("architecture"),
        "bootstrap_build_profile": manifest.get("bootstrap_build_profile"),
        "extension_build_profile": manifest.get("extension_build_profile"),
        "extension_profile_override": manifest.get("extension_profile_override"),
        "launcher_rlimit_as_bytes": manifest.get("launcher_rlimit_as_bytes"),
        "extension_payload_install_path": manifest.get("extension_payload_install_path"),
        "remote_trace_memory_identity": manifest.get("remote_trace_memory_identity"),
    }

def _source_map_from_freeze(root, freeze, *, archived_only=False):
    root = Path(root).resolve()
    artifacts = freeze.get("artifacts")
    if not isinstance(artifacts, list):
        raise ValueError("READINESS_EPOCH_SOURCE_FREEZE_ARTIFACTS_INVALID")
    result = {}
    for row in artifacts:
        if not isinstance(row, dict):
            raise ValueError("READINESS_EPOCH_SOURCE_FREEZE_ROW_INVALID")
        rel = row.get("path")
        size = row.get("bytes")
        sha = row.get("sha256")
        if (not isinstance(rel, str) or Path(rel).is_absolute() or ".." in Path(rel).parts
                or type(size) is not int or size < 0 or not isinstance(sha, str)
                or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha)
                or rel in result):
            raise ValueError("READINESS_EPOCH_SOURCE_FREEZE_ROW_INVALID")
        result[rel] = sha
        candidates = []
        if not archived_only:
            candidates.append(root / rel)
        archived = row.get("archived_path")
        if isinstance(archived, str):
            if Path(archived).is_absolute() or ".." in Path(archived).parts:
                raise ValueError("READINESS_EPOCH_SOURCE_OBJECT_PATH_INVALID")
            candidates.append(root / archived)
        check = candidates[0] if not archived_only and candidates else (candidates[-1] if candidates else None)
        if check is None:
            raise ValueError("READINESS_EPOCH_SOURCE_OBJECT_REFERENCE_MISSING")
        current = root
        for part in check.relative_to(root).parts:
            current = current / part
            if current.is_symlink():
                raise ValueError("READINESS_EPOCH_SOURCE_OBJECT_SYMLINK")
        if not check.is_file() or check.stat().st_size != size:
            raise ValueError("READINESS_EPOCH_SOURCE_OBJECT_SIZE_MISMATCH:" + rel)
        digest = hashlib.sha256()
        with check.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != sha:
            raise ValueError("READINESS_EPOCH_SOURCE_OBJECT_HASH_MISMATCH:" + rel)
    return result

def validate_transition_document_graph(transition_raw, review_raw, activation_raw,
                                      source_freeze_sha256, build_manifest_sha256,
                                      generation_index_sha256, deployment_identity):
    """Validate a non-cyclic transition -> review -> activation binding graph."""
    transition = json.loads(transition_raw)
    review = json.loads(review_raw)
    activation = json.loads(activation_raw)
    transition_sha = hashlib.sha256(transition_raw).hexdigest()
    review_sha = hashlib.sha256(review_raw).hexdigest()
    if (transition.get("schema") != "readiness-budget-controller-transition-v1"
            or transition.get("status") != "CONTROLLER_ONLY_TRANSITION_CANDIDATE"
            or "review_sha256" in transition or "activation_sha256" in transition):
        raise ValueError("READINESS_EPOCH_TRANSITION_DOCUMENT_INVALID")
    expected_review = {
        "schema": "readiness-budget-controller-transition-review-v1",
        "status": "ROOT_REVIEWED_CONTROLLER_ONLY_TRANSITION",
        "transition_path": TRANSITION_REL, "transition_sha256": transition_sha,
        "source_freeze_sha256": source_freeze_sha256,
        "build_manifest_sha256": build_manifest_sha256,
        "generation_index_sha256": generation_index_sha256,
        "deployment_identity": deployment_identity,
    }
    if review != expected_review:
        raise ValueError("READINESS_EPOCH_TRANSITION_REVIEW_BINDING_MISMATCH")
    expected_activation = {
        "schema": "readiness-budget-controller-transition-activation-v1",
        "status": "ACTIVE_FOR_CONTROLLER_BUDGET_ONLY",
        "transition_path": TRANSITION_REL, "transition_sha256": transition_sha,
        "review_path": TRANSITION_REVIEW_REL, "review_sha256": review_sha,
        "source_freeze_sha256": source_freeze_sha256,
        "build_manifest_sha256": build_manifest_sha256,
        "generation_index_sha256": generation_index_sha256,
        "deployment_identity": deployment_identity,
        "scientific_qualification_reuse": False,
    }
    if activation != expected_activation:
        raise ValueError("READINESS_EPOCH_TRANSITION_ACTIVATION_BINDING_MISMATCH")
    return transition

def _canonical_map_summary(mapping):
    raw = json.dumps(sorted(mapping.items()), separators=(",", ":"), ensure_ascii=True,
                     allow_nan=False).encode()
    return {"count": len(mapping), "canonical_sha256": hashlib.sha256(raw).hexdigest()}

def compact_transition_candidate(old_freeze_ref, new_freeze_ref, old_identity, new_identity,
                                changed_paths):
    """Serialize only frozen refs, map digests/counts, and explicit changed rows."""
    def side(identity, freeze_ref):
        return {
            "source_freeze": freeze_ref,
            "source_map": _canonical_map_summary(identity["source_map"]),
            "worker_input_map": _canonical_map_summary(identity["worker_input_map"]),
            "identity": {key: value for key, value in identity.items()
                         if key not in ("source_map", "worker_input_map")},
        }
    changes = [{"path": path, "old_sha256": old_identity["source_map"].get(path),
                "new_sha256": new_identity["source_map"].get(path)}
               for path in changed_paths]
    return {
        "schema": "readiness-budget-controller-transition-v1",
        "status": "CONTROLLER_ONLY_TRANSITION_CANDIDATE",
        "old": side(old_identity, old_freeze_ref),
        "new": side(new_identity, new_freeze_ref),
        "changed_paths": changes,
        "scientific_qualification_reuse": False,
    }

def _verified_controller_transition(root, contract, generation, generation_index, deployment):
    from readiness_budget_epoch_policy import CONTROLLER_PATHS
    root = Path(root).resolve()
    transition_raw = _read_regular(root, TRANSITION_REL)
    review_raw = _read_regular(root, TRANSITION_REVIEW_REL)
    activation_raw = _read_regular(root, TRANSITION_ACTIVATION_REL)
    index_path = Path(generation.directory) / "index.json"
    if index_path.is_symlink() or not index_path.is_file():
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_MISSING")
    index_raw = index_path.read_bytes()
    if json.loads(index_raw) != generation_index:
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_CHANGED")
    index_sha = hashlib.sha256(index_raw).hexdigest()
    generation_value = _generation_dict(generation)
    build_value = _active_build_identity(root, generation)
    deployment_identity = {key: deployment.get(key) for key in ("function_name", "version", "package_sha256")}
    transition_doc = validate_transition_document_graph(
        transition_raw, review_raw, activation_raw, generation.source_freeze_sha256,
        generation.build_manifest_sha256, index_sha, deployment_identity)
    freeze_raw = _read_regular(root, "evidence/source/freeze.json", 32 * 1024 * 1024)
    if hashlib.sha256(freeze_raw).hexdigest() != generation.source_freeze_sha256:
        raise ValueError("READINESS_EPOCH_ACTIVE_SOURCE_FREEZE_MISMATCH")
    new_freeze = json.loads(freeze_raw)
    old_freeze_sha = contract["generation"]["source_freeze_sha256"]
    old_freeze_raw = _read_regular(root, "evidence/source/objects/" + old_freeze_sha, 32 * 1024 * 1024)
    if hashlib.sha256(old_freeze_raw).hexdigest() != old_freeze_sha:
        raise ValueError("READINESS_EPOCH_BASELINE_FREEZE_CAS_MISMATCH")
    old_freeze = json.loads(old_freeze_raw)
    old_map = _source_map_from_freeze(root, old_freeze, archived_only=True)
    new_map = _source_map_from_freeze(root, new_freeze, archived_only=False)
    changed = sorted(path for path in set(old_map) | set(new_map) if old_map.get(path) != new_map.get(path))
    if not changed or not set(changed).issubset(CONTROLLER_PATHS):
        raise ValueError("READINESS_EPOCH_NONCONTROLLER_SOURCE_DELTA")
    old_identity = dict(contract["build_identity"])
    old_identity.update({
        "function_base": contract["function_base"], "generation": contract["generation"],
        "source_map": old_map,
        "worker_input_map": {path: sha for path, sha in old_map.items() if path not in CONTROLLER_PATHS},
        "scientific_qualification_reuse": False,
    })
    new_identity = dict(build_value)
    new_identity.update({
        "function_base": contract["function_base"], "generation": generation_value,
        "source_map": new_map,
        "worker_input_map": {path: sha for path, sha in new_map.items() if path not in CONTROLLER_PATHS},
        "scientific_qualification_reuse": False, "requalification_required": True,
    })
    old_freeze_ref = {
        "path": "evidence/source/objects/" + old_freeze_sha,
        "bytes": len(old_freeze_raw), "sha256": old_freeze_sha,
    }
    new_freeze_ref = {
        "path": "evidence/source/freeze.json",
        "bytes": len(freeze_raw), "sha256": generation.source_freeze_sha256,
    }
    expected_transition = compact_transition_candidate(
        old_freeze_ref, new_freeze_ref, old_identity, new_identity, changed)
    if transition_doc != expected_transition:
        raise ValueError("READINESS_EPOCH_TRANSITION_SOURCE_MAP_BINDING_MISMATCH")
    reconstructed = {
        "old": old_identity, "new": new_identity, "changed_paths": changed,
        "scientific_qualification_reuse": False,
    }
    return reconstructed

def _runtime99_parent_source_refs(root, generation, generation_index, deployment,
                                  bridge_binding):
    """Resolve runtime inputs from the bridge's exact archived parent, not live controller files."""
    from runtime99_controller_bridge import CANDIDATE_REL
    index_raw = (Path(generation.directory) / "index.json").read_bytes()
    if (not isinstance(bridge_binding, dict)
            or bridge_binding.get("status") != "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_VERIFIED"
            or bridge_binding.get("runtime_source_freeze_sha256") != generation.source_freeze_sha256
            or bridge_binding.get("runtime_build_manifest_sha256") != generation.build_manifest_sha256
            or bridge_binding.get("runtime_deployment_index_sha256") != hashlib.sha256(index_raw).hexdigest()
            or json.loads(index_raw) != generation_index):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_BRIDGE_IDENTITY_MISMATCH")
    candidate_raw = _read_regular(root, CANDIDATE_REL, 2 * 1024 * 1024)
    candidate_ref = {"path": CANDIDATE_REL, "bytes": len(candidate_raw),
                     "sha256": hashlib.sha256(candidate_raw).hexdigest()}
    if candidate_ref != bridge_binding.get("candidate_ref"):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_BRIDGE_CHANGED")
    try:
        candidate = json.loads(candidate_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_BRIDGE_INVALID") from None
    expected_runtime = {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "deployment_index_sha256": hashlib.sha256(
            (Path(generation.directory) / "index.json").read_bytes()).hexdigest(),
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
    }
    if candidate.get("parent_runtime") != expected_runtime:
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_PARENT_CHANGED")
    freeze_ref = candidate.get("parent_freeze_ref")
    build_ref = candidate.get("parent_build_ref")
    for ref, expected_sha in ((freeze_ref, generation.source_freeze_sha256),
                              (build_ref, generation.build_manifest_sha256)):
        if (not isinstance(ref, dict) or set(ref) != {"path", "bytes", "sha256"}
                or ref.get("sha256") != expected_sha or type(ref.get("bytes")) is not int):
            raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_PARENT_REF_INVALID")
        rel = Path(ref["path"])
        if rel.is_absolute() or not rel.parts or ".." in rel.parts:
            raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_PARENT_REF_PATH_INVALID")
    freeze_raw = _read_regular(root, freeze_ref["path"], 32 * 1024 * 1024)
    if (len(freeze_raw) != freeze_ref["bytes"]
            or hashlib.sha256(freeze_raw).hexdigest() != freeze_ref["sha256"]):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_FREEZE_REF_MISMATCH")
    build_raw = _read_regular(root, build_ref["path"], 2 * 1024 * 1024)
    if (len(build_raw) != build_ref["bytes"]
            or hashlib.sha256(build_raw).hexdigest() != build_ref["sha256"]):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_BUILD_REF_MISMATCH")
    try:
        freeze = json.loads(freeze_raw)
        build = json.loads(build_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_PARENT_DOCUMENT_INVALID") from None
    if (build.get("source_freeze_sha256") != generation.source_freeze_sha256
            or build.get("package_sha256") != generation.worker_package_sha256
            or build.get("telemetry_layer_sha256") != generation.telemetry_layer_sha256):
        raise ValueError("READINESS_NATIVE_EPOCH_RUNTIME99_BUILD_IDENTITY_MISMATCH")
    return freeze_ref, build_ref, freeze, build


def _verified_native_epoch_transition(root, contract, approval_raw, generation,
                                      generation_index, deployment, runtime99_bridge_binding=None):
    """Verify the explicit root-reviewed native-epoch selector and chain. Candidate only."""
    from readiness_budget_epoch_policy import _seal_validated_native_epoch_binding, is_sha
    root = Path(root).resolve()
    selector_path = root / NATIVE_EPOCH_ACTIVATION_REL
    if selector_path.is_symlink() or not selector_path.is_file():
        raise ValueError("READINESS_NATIVE_EPOCH_SELECTOR_MISSING_OR_SYMLINK")
    candidate_raw = _read_regular(root, NATIVE_EPOCH_CANDIDATE_REL, 1024 * 1024)
    review_raw = _read_regular(root, NATIVE_EPOCH_REVIEW_REL, 1024 * 1024)
    activation_raw = _read_regular(root, NATIVE_EPOCH_ACTIVATION_REL, 256 * 1024)
    restart_raw = _read_regular(root, NATIVE_EPOCH_RESTART_REVIEW_REL, 4 * 1024 * 1024)
    candidate_sha = hashlib.sha256(candidate_raw).hexdigest()
    review_sha = hashlib.sha256(review_raw).hexdigest()
    activation_sha = hashlib.sha256(activation_raw).hexdigest()
    restart_sha = hashlib.sha256(restart_raw).hexdigest()
    try:
        candidate = json.loads(candidate_raw)
        review = json.loads(review_raw)
        activation = json.loads(activation_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("READINESS_NATIVE_EPOCH_DOCUMENT_INVALID") from None
    expected_generation = _generation_dict(generation)
    deployment_identity = {key: deployment.get(key) for key in ("function_name", "version", "package_sha256")}
    index_path = Path(generation.directory) / "index.json"
    if index_path.is_symlink() or not index_path.is_file():
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_MISSING")
    index_raw = index_path.read_bytes()
    if json.loads(index_raw) != generation_index:
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_CHANGED")
    index_sha = hashlib.sha256(index_raw).hexdigest()
    contract_sha = hashlib.sha256(_read_regular(root, CONTRACT_REL)).hexdigest()
    approval_sha = hashlib.sha256(approval_raw).hexdigest()
    candidate_ref = {"path": NATIVE_EPOCH_CANDIDATE_REL, "bytes": len(candidate_raw), "sha256": candidate_sha}
    restart_ref = {"path": NATIVE_EPOCH_RESTART_REVIEW_REL, "bytes": len(restart_raw), "sha256": restart_sha}
    if (candidate.get("schema") != "readiness-budget-native-epoch-transition-candidate-v1"
            or candidate.get("status") != "NATIVE_READINESS_EPOCH_TRANSITION_CANDIDATE_NOT_ADMISSION"
            or candidate.get("contract_sha256") != contract_sha
            or candidate.get("approval_sha256") != approval_sha
            or candidate.get("restart_review_ref") != restart_ref):
        raise ValueError("READINESS_NATIVE_EPOCH_CANDIDATE_BINDING_INVALID")
    if (review.get("schema") != "readiness-budget-native-epoch-review-v1"
            or review.get("status") != "ROOT_REVIEWED_READINESS_NATIVE_EPOCH"
            or review.get("candidate_ref") != candidate_ref
            or review.get("contract_sha256") != contract_sha
            or review.get("approval_sha256") != approval_sha
            or review.get("generation") != expected_generation
            or review.get("generation_index_sha256") != index_sha
            or review.get("deployment_identity") != deployment_identity
            or review.get("restart_review_ref") != restart_ref):
        raise ValueError("READINESS_NATIVE_EPOCH_ROOT_REVIEW_BINDING_INVALID")
    if (activation.get("schema") != "readiness-budget-native-epoch-activation-v1"
            or activation.get("status") != "ACTIVE_FOR_READINESS_EPOCH"
            or activation.get("candidate_ref") != candidate_ref
            or activation.get("root_review_sha256") != review_sha
            or activation.get("contract_sha256") != contract_sha
            or activation.get("approval_sha256") != approval_sha
            or activation.get("generation") != expected_generation
            or activation.get("generation_index_sha256") != index_sha
            or activation.get("deployment_identity") != deployment_identity
            or activation.get("restart_review_ref") != restart_ref
            or activation.get("scientific_qualification_reuse") is not False
            or activation.get("campaign_admission") is not False):
        raise ValueError("READINESS_NATIVE_EPOCH_ACTIVATION_BINDING_INVALID")
    allocation_raw = _read_regular(root, "config/telemetry-allocation-contract-v2.json", 64 * 1024)
    allocation = json.loads(allocation_raw)
    gate_ref = candidate.get("native_transition_gate_ref")
    if (not isinstance(gate_ref, dict) or gate_ref.get("path") != NATIVE_EPOCH_GATE_REL
            or type(gate_ref.get("bytes")) is not int or not is_sha(gate_ref.get("sha256"))):
        raise ValueError("READINESS_NATIVE_EPOCH_GATE_REF_INVALID")
    gate_path = root / NATIVE_EPOCH_GATE_REL
    if gate_path.is_symlink() or not gate_path.is_file():
        raise ValueError("READINESS_NATIVE_EPOCH_CHAIN_GATE_MISSING")
    current_gate_raw = gate_path.read_bytes()
    runtime_build_ref = None
    if runtime99_bridge_binding is None:
        # Preserve the original route for campaigns that do not use the R10
        # runtime99 bridge: the candidate gate belongs to the deployed freeze.
        freeze_raw = _read_regular(root, "evidence/source/freeze.json", 32 * 1024 * 1024)
        if hashlib.sha256(freeze_raw).hexdigest() != generation.source_freeze_sha256:
            raise ValueError("READINESS_NATIVE_EPOCH_ACTIVE_SOURCE_FREEZE_MISMATCH")
        active_freeze = json.loads(freeze_raw)
        source_rows = {row.get("path"): row for row in active_freeze.get("artifacts", [])}
        gate_row = source_rows.get(NATIVE_EPOCH_GATE_REL)
        if (not isinstance(gate_row, dict) or gate_row.get("bytes") != gate_ref["bytes"]
                or gate_row.get("sha256") != gate_ref["sha256"]):
            raise ValueError("READINESS_NATIVE_EPOCH_GATE_NOT_IN_ACTIVE_FREEZE")
        if (len(current_gate_raw) != gate_ref["bytes"]
                or hashlib.sha256(current_gate_raw).hexdigest() != gate_ref["sha256"]):
            raise ValueError("READINESS_NATIVE_EPOCH_CHAIN_GATE_DRIFT")
        runtime_build = json.loads(_build_manifest_bytes(root, generation.build_manifest_sha256)[0])
    else:
        _runtime_freeze_ref, runtime_build_ref, _runtime_freeze, runtime_build = (
            _runtime99_parent_source_refs(root, generation, generation_index, deployment,
                                          runtime99_bridge_binding))
        controller_freeze_raw = _read_regular(root, "evidence/source/freeze.json", 32 * 1024 * 1024)
        controller_freeze_sha = hashlib.sha256(controller_freeze_raw).hexdigest()
        if controller_freeze_sha != runtime99_bridge_binding.get("controller_source_freeze_sha256"):
            raise ValueError("READINESS_NATIVE_EPOCH_CONTROLLER_FREEZE_BRIDGE_MISMATCH")
        controller_build_raw = _read_regular(root, "evidence/build/manifest.json", 2 * 1024 * 1024)
        if hashlib.sha256(controller_build_raw).hexdigest() != runtime99_bridge_binding.get(
                "controller_build_manifest_sha256"):
            raise ValueError("READINESS_NATIVE_EPOCH_CONTROLLER_BUILD_BRIDGE_MISMATCH")
        controller_freeze = json.loads(controller_freeze_raw)
        controller_rows = {row.get("path"): row for row in controller_freeze.get("artifacts", [])}
        gate_row = controller_rows.get(NATIVE_EPOCH_GATE_REL)
        if (not isinstance(gate_row, dict)
                or gate_path.stat().st_size != gate_row.get("bytes")
                or hashlib.sha256(current_gate_raw).hexdigest() != gate_row.get("sha256")):
            raise ValueError("READINESS_NATIVE_EPOCH_CONTROLLER_GATE_DRIFT")
        if (gate_ref.get("bytes") != gate_row.get("bytes")
                or gate_ref.get("sha256") != gate_row.get("sha256")):
            raise ValueError("READINESS_NATIVE_EPOCH_REVIEWED_CONTROLLER_GATE_REF_MISMATCH")
    import importlib.util
    spec = importlib.util.spec_from_file_location("readiness_native_epoch_chain_gate", gate_path)
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    verifier = getattr(gate, "verify_native_epoch_transition", None)
    if not callable(verifier):
        raise ValueError("READINESS_NATIVE_EPOCH_CHAIN_GATE_API_MISSING")
    result = verifier(root, allocation, candidate_ref)
    expected_native_parent = {"source_freeze_sha256": "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
                              "build_manifest_sha256": "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"}
    expected_native_current = {"source_freeze_sha256": generation.source_freeze_sha256,
                               "build_manifest_sha256": generation.build_manifest_sha256,
                               "deployment_index_sha256": index_sha}
    manifest_raw, manifest = _build_manifest_bytes(root, generation.build_manifest_sha256,
                                                   runtime_build_ref)
    expected_native_artifacts = {key: runtime_build.get(key) for key in (
        "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256", "extension_sha256",
        "launcher_sha256", "remote_trace_memory_identity", "build_toolchain", "architecture",
        "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
        "extension_payload_install_path", "launcher_rlimit_as_bytes")}
    parent_result = None
    parent_binding = None
    if runtime99_bridge_binding is not None:
        # The bridge gate's current result proves the controller successor but
        # does not carry the original qualified 7b/4dc parent. Re-run the
        # gate's strict immutable-parent verifier only for this bridge route.
        # Legacy native epochs keep their original single-result semantics.
        parent_verifier = getattr(gate, "_verify_immutable_parent_native_to_runtime99", None)
        if not callable(parent_verifier):
            raise ValueError("READINESS_NATIVE_EPOCH_IMMUTABLE_PARENT_API_MISSING")
        parent_result = parent_verifier(root, allocation)
        parent_binding = parent_result.get("binding") if isinstance(parent_result, dict) else None
        if (not isinstance(parent_binding, dict)
                or parent_result.get("status") != "QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION"
                or parent_result.get("scientific_qualification_reuse") is not False
                or parent_result.get("campaign_admission") is not False
                or parent_result.get("deployment_authorized") is not False
                or parent_binding.get("qualified_parent") != expected_native_parent
                or parent_binding.get("successor") != {
                    "source_freeze_sha256": generation.source_freeze_sha256,
                    "build_manifest_sha256": generation.build_manifest_sha256}
                or parent_binding.get("native_artifacts") != expected_native_artifacts
                or parent_binding.get("scientific_qualification_reuse") is not False
                or parent_binding.get("campaign_admission") is not False
                or parent_binding.get("deployment_authorized") is not False
                or not isinstance(parent_binding.get("proof_refs"), list)
                or not parent_binding.get("proof_refs")):
            raise ValueError("READINESS_NATIVE_EPOCH_IMMUTABLE_PARENT_NOT_VERIFIED")
    if (not isinstance(result, dict)
            or result.get("status") != "NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION"
            or result.get("active_current") != expected_native_current
            or result.get("successor") != expected_native_current
            or result.get("native_artifacts") != expected_native_artifacts
            or not isinstance(result.get("changed_paths"), list)
            or result.get("changed_paths") != sorted(set(result.get("changed_paths", [])))
            or not result.get("changed_paths")
            or not isinstance(result.get("proof_refs"), list)
            or not result.get("proof_refs")
            or result.get("scientific_qualification_reuse") is not False
            or result.get("campaign_admission") is not False
            or result.get("deployment_authorized") is not False):
        raise ValueError("READINESS_NATIVE_EPOCH_CHAIN_NOT_VERIFIED")
    result = dict(result)
    if runtime99_bridge_binding is None:
        # Do not change the established non-bridge verifier contract.
        if result.get("qualified_parent") != expected_native_parent:
            raise ValueError("READINESS_NATIVE_EPOCH_CHAIN_NOT_VERIFIED")
    else:
        # Join the controller-successor result with the independently
        # validated 7b/4dc ancestry, rejecting conflicting proof identities.
        proof_map = {}
        for proof_ref in [*(result.get("proof_refs") or []), *parent_binding["proof_refs"]]:
            if not isinstance(proof_ref, dict) or set(proof_ref) != {"path", "bytes", "sha256"}:
                raise ValueError("READINESS_NATIVE_EPOCH_PROOF_REF_INVALID")
            prior = proof_map.get(proof_ref["path"])
            if prior is not None and prior != proof_ref:
                raise ValueError("READINESS_NATIVE_EPOCH_PROOF_REF_CONFLICT")
            proof_map[proof_ref["path"]] = proof_ref
        result["qualified_parent"] = dict(parent_binding["qualified_parent"])
        result["proof_refs"] = [proof_map[path] for path in sorted(proof_map)]
        result["verified_parent_native_chain_status"] = parent_result["status"]
    proof_refs = result.get("proof_refs")
    proof_stats = _verify_native_proof_refs(
        root, proof_refs, maximum_refs=48 if runtime99_bridge_binding is not None else 32)
    build_identity = _active_build_identity(root, generation, runtime_build_ref)
    binding = _seal_validated_native_epoch_binding(
        contract_sha256=contract_sha, approval_sha256=approval_sha,
        generation=expected_generation, build_identity=build_identity,
        generation_index_sha256=index_sha,
        deployment_identity=deployment_identity,
        transition_sha256=candidate_sha, review_sha256=review_sha,
        activation_sha256=activation_sha, verifier_result=result)
    return {"bridge_mode": "NATIVE_REQUALIFICATION", "candidate_sha256": candidate_sha,
            "review_sha256": review_sha, "activation_sha256": activation_sha,
            "restart_review_sha256": restart_sha, "generation_index_sha256": index_sha,
            "document_refs": ((NATIVE_EPOCH_CANDIDATE_REL, candidate_sha),
                              (NATIVE_EPOCH_REVIEW_REL, review_sha),
                              (NATIVE_EPOCH_ACTIVATION_REL, activation_sha),
                              (NATIVE_EPOCH_RESTART_REVIEW_REL, restart_sha)),
            "proof_stats": proof_stats, "runtime_build_manifest_ref": runtime_build_ref,
            "native_binding": binding, "native_chain_result": result}

def _verify_native_proof_refs(root, refs, maximum_refs=32):
    """Hash the gate's complete proof refs once and retain stat identities for locked checks."""
    from readiness_budget_epoch_policy import is_sha
    root = Path(root).resolve()
    if type(maximum_refs) is not int or maximum_refs not in (32, 48):
        raise ValueError("READINESS_NATIVE_EPOCH_PROOF_REF_LIMIT_INVALID")
    if not isinstance(refs, list) or not refs or len(refs) > maximum_refs:
        raise ValueError("READINESS_NATIVE_EPOCH_PROOF_REFS_INVALID")
    seen = set()
    locked = []
    total_bytes = 0
    for row in refs:
        if (not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}
                or not isinstance(row.get("path"), str) or type(row.get("bytes")) is not int
                or row["bytes"] < 0 or row["bytes"] > 32 * 1024 * 1024
                or not is_sha(row.get("sha256"))):
            raise ValueError("READINESS_NATIVE_EPOCH_PROOF_REF_INVALID")
        rel = Path(row["path"])
        if (rel.is_absolute() or not rel.parts or ".." in rel.parts
                or {part.casefold() for part in rel.parts} & {"reserve", "sealed-reserve", "confirmation", "sealed-confirmation"}
                or row["path"] in seen):
            raise ValueError("READINESS_NATIVE_EPOCH_PROOF_PATH_INVALID")
        seen.add(row["path"])
        total_bytes += row["bytes"]
        if total_bytes > 64 * 1024 * 1024:
            raise ValueError("READINESS_NATIVE_EPOCH_PROOF_TOTAL_SIZE_LIMIT")
        raw = _read_regular(root, row["path"], 32 * 1024 * 1024)
        if len(raw) != row["bytes"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
            raise ValueError("READINESS_NATIVE_EPOCH_PROOF_BYTES_MISMATCH")
        path = root / rel
        locked.append({"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"],
                       "stat": _stat_identity(path)})
    return tuple(locked)

def _check_locked_native_proof_refs(root, refs):
    root = Path(root).resolve()
    if not isinstance(refs, tuple) or not refs:
        raise ValueError("READINESS_NATIVE_EPOCH_LOCKED_PROOFS_MISSING")
    for row in refs:
        path = root / row["path"]
        current = _stat_identity(path)
        if current != row["stat"] or current["bytes"] != row["bytes"]:
            raise ValueError("READINESS_NATIVE_EPOCH_LOCKED_PROOF_CHANGED:" + row["path"])

def ensure_prospective_allowance(scope, cell_id, observed_counts, new_dispatches,
                                 cap_extension_root=None, cap_extension_config=None):
    """Check this next dispatch against the approved incremental caps."""
    cells = scope.get("baseline_current_campaign_dispatches", {})
    if cell_id not in cells:
        raise ValueError("READINESS_EPOCH_CELL_NOT_APPROVED")
    if type(new_dispatches) is not int or new_dispatches < 0:
        raise ValueError("READINESS_EPOCH_NEW_DISPATCH_COUNT_INVALID")
    if any(type(value) is not int or value < 0 for value in observed_counts.values()):
        raise ValueError("READINESS_EPOCH_OBSERVED_COUNT_INVALID")
    additional_cell = observed_counts.get(cell_id, 0) - cells[cell_id]
    if additional_cell < 0:
        raise ValueError("READINESS_EPOCH_BASELINE_CHARGE_REFUND")
    from readiness_budget_epoch_policy import recompute_epoch_absolute_caps
    effective_caps = recompute_epoch_absolute_caps(scope, cap_extension_root, cap_extension_config)
    if observed_counts.get(cell_id, 0) >= effective_caps[cell_id]:
        raise RuntimeError("READINESS_EPOCH_PROSPECTIVE_CELL_CAP_REACHED")
    if new_dispatches >= scope["max_new_build_dispatches"] or scope["charged_before"] + new_dispatches >= scope["shared_ceiling_after"]:
        raise RuntimeError("READINESS_EPOCH_PROSPECTIVE_SHARED_CAP_REACHED")
    return {"cell_id": cell_id, "new_cell_dispatches_before": additional_cell,
            "new_dispatches_before": new_dispatches}

def _stat_identity(path):
    path=Path(path)
    st=path.stat()
    return {"dev":st.st_dev,"inode":st.st_ino,"mode":st.st_mode & 0o777,
            "bytes":st.st_size,"mtime_ns":st.st_mtime_ns,"ctime_ns":st.st_ctime_ns}

def _reviewed_postbaseline_charges(root, config, generation, ledger_state):
    """Bind settled post-baseline old-generation charges to the normal restart review."""
    from controller import deployment_generation_cohort, ledger_path, read_records

    root = Path(root).resolve()
    order_path = root / "evidence/orders/readiness.json"
    if order_path.is_symlink() or not order_path.is_file():
        raise ValueError("READINESS_EPOCH_ORDER_MISSING_OR_SYMLINK")
    order = json.loads(order_path.read_bytes())
    records = read_records(ledger_path(root, "readiness"))
    cohort = deployment_generation_cohort(
        root, config, "readiness", order, records,
        require_restart_review=True, generation_override=generation)
    if not isinstance(cohort, dict) or cohort.get("identity") != _generation_dict(generation):
        raise ValueError("READINESS_EPOCH_RESTART_COHORT_MISSING_OR_STALE")

    review_rel = "evidence/reviews/deployment-generation-restarts/readiness.json"
    review_raw = _read_regular(root, review_rel, 4 * 1024 * 1024)
    review_sha = hashlib.sha256(review_raw).hexdigest()
    if cohort.get("restart_review_sha256") != review_sha:
        raise ValueError("READINESS_EPOCH_RESTART_REVIEW_IDENTITY_MISMATCH")

    baseline_ids = set(ledger_state.baseline_dispatches)
    postbaseline_ids = set(ledger_state.dispatches) - baseline_ids
    current_ids = set(cohort.get("current_attempt_ids") or ())
    historical_ids = set(cohort.get("historical_attempt_ids") or ())
    need_rows = set(ledger_state.outcomes)
    if postbaseline_ids - need_rows:
        raise ValueError("READINESS_EPOCH_POSTBASELINE_ATTEMPT_UNSETTLED")
    reviewed_historical = postbaseline_ids & historical_ids
    current_postbaseline = postbaseline_ids & current_ids
    if reviewed_historical | current_postbaseline != postbaseline_ids:
        raise ValueError("READINESS_EPOCH_POSTBASELINE_COHORT_UNREVIEWED")
    if reviewed_historical and not review_sha:
        raise ValueError("READINESS_EPOCH_HISTORICAL_RESTART_REVIEW_REQUIRED")

    deployments = {}
    for attempt_id in sorted(reviewed_historical):
        row = ledger_state.dispatches[attempt_id]
        identity = row.get("deployment_identity")
        if (not isinstance(identity, dict)
                or set(identity) != {"function_name", "version", "package_sha256"}
                or not isinstance(identity.get("function_name"), str)
                or not isinstance(identity.get("version"), str)
                or not identity["version"].isdigit()
                or not isinstance(identity.get("package_sha256"), str)
                or len(identity["package_sha256"]) != 64
                or any(char not in "0123456789abcdef" for char in identity["package_sha256"])):
            raise ValueError("READINESS_EPOCH_HISTORICAL_IDENTITY_INVALID")
        deployments[attempt_id] = json.loads(json.dumps(identity, sort_keys=True))
    return review_rel, review_sha, tuple(sorted(reviewed_historical)), deployments

def _reviewed_native_epoch_postbaseline_charges(root, config, generation,
                                                generation_index, deployment,
                                                ledger_state, review_raw):
    """Validate a versioned successor restart review and preserve all old charges."""
    root = Path(root).resolve()
    review = json.loads(review_raw)
    identity = _generation_dict(generation)
    deployment_identity = {key: deployment.get(key) for key in ("function_name", "version", "package_sha256")}
    if (review.get("schema_version") != 1
            or review.get("status") != "ENGINEERING_REVIEWED_RESTART_APPROVED"
            or review.get("decision") != "CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION"
            or review.get("block") != "readiness"
            or review.get("current_generation") != identity
            or review.get("deployment_index_sha256") != hashlib.sha256(
                (Path(generation.directory) / "index.json").read_bytes()).hexdigest()
            or not isinstance(review.get("reviewed_by"), str) or not review["reviewed_by"].strip()
            or not isinstance(review.get("reviewed_utc"), str) or not review["reviewed_utc"].strip()
            or not isinstance(review.get("rationale"), str) or not review["rationale"].strip()):
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_REVIEW_INVALID")
    prefix_bytes = review.get("baseline_ledger_prefix_bytes")
    prefix_sha = review.get("baseline_ledger_prefix_sha256")
    if (type(prefix_bytes) is not int or prefix_bytes < ledger_state.baseline_bytes
            or prefix_bytes > ledger_state.offset or len(prefix_sha or "") != 64):
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_PREFIX_BOUNDS")
    ledger_path = Path(ledger_state.path)
    before = ledger_path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            ledger_state.dev, ledger_state.inode, ledger_state.total_bytes,
            ledger_state.mtime_ns, ledger_state.ctime_ns):
        raise ValueError("READINESS_NATIVE_EPOCH_LEDGER_IDENTITY_CHANGED")
    with ledger_path.open("rb") as stream:
        prefix = stream.read(prefix_bytes)
    after = ledger_path.stat()
    if (len(prefix) != prefix_bytes or not prefix.endswith(b"\n")
            or hashlib.sha256(prefix).hexdigest() != prefix_sha
            or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
               != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_PREFIX_CHANGED")
    old_review_raw = _read_regular(root, "evidence/reviews/deployment-generation-restarts/readiness.json", 4 * 1024 * 1024)
    old_review = json.loads(old_review_raw)
    old_review_ref = {"path": "evidence/reviews/deployment-generation-restarts/readiness.json",
                      "bytes": len(old_review_raw), "sha256": hashlib.sha256(old_review_raw).hexdigest()}
    if (old_review_ref["sha256"] != "438bbaceaa09c94171fd5680e476ab54e44c6d8b0bedc6b85aae7786871e2445"
            or review.get("predecessor_restart_review_ref") != old_review_ref
            or review.get("predecessor_ledger_prefix_bytes") != old_review.get("baseline_ledger_prefix_bytes")
            or review.get("predecessor_ledger_prefix_sha256") != old_review.get("baseline_ledger_prefix_sha256")):
        raise ValueError("READINESS_NATIVE_EPOCH_PREDECESSOR_REVIEW_NOT_PRESERVED")
    old_prefix_bytes = old_review.get("baseline_ledger_prefix_bytes")
    if (type(old_prefix_bytes) is not int or old_prefix_bytes > prefix_bytes
            or hashlib.sha256(prefix[:old_prefix_bytes]).hexdigest() != old_review.get("baseline_ledger_prefix_sha256")):
        raise ValueError("READINESS_NATIVE_EPOCH_PREDECESSOR_LEDGER_PREFIX_CHANGED")
    rows = []
    hashes = {}
    for line in prefix.splitlines(keepends=True):
        if not line.endswith(b"\n"):
            raise ValueError("READINESS_NATIVE_EPOCH_RESTART_PREFIX_TORN")
        row = json.loads(line)
        rows.append(row)
        if row.get("record_type") in ("DISPATCH", "OUTCOME", "RESOLUTION"):
            hashes[(row["record_type"], row.get("attempt_id"))] = hashlib.sha256(line).hexdigest()
    dispatches = {row["attempt_id"]: row for row in rows if row.get("record_type") == "DISPATCH"}
    outcomes = {row["attempt_id"]: row for row in rows if row.get("record_type") in ("OUTCOME", "RESOLUTION")}
    if set(dispatches) != set(outcomes):
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_PREFIX_UNSETTLED")
    generation_rows = [row for row in generation_index.get("functions", []) if row.get("memory_mb") == 10240]
    if len(generation_rows) != 1:
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_FUNCTION_ROW")
    expected_identity = {key: generation_rows[0].get(key) for key in ("function_name", "version", "package_sha256")}
    if expected_identity != deployment_identity:
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_DEPLOYMENT_INDEX_MISMATCH")
    reviewed = []
    for attempt_id, outcome in outcomes.items():
        dispatch = dispatches[attempt_id]
        if dispatch.get("deployment_identity") != expected_identity:
            reviewed.append({
                "attempt_id": attempt_id,
                "dispatch_line_sha256": hashes[("DISPATCH", attempt_id)],
                "outcome_line_sha256": hashes[(outcome["record_type"], attempt_id)],
                "record_type": outcome["record_type"],
                "prior_deployment_identity": dispatch.get("deployment_identity"),
            })
    prior_rows = old_review.get("reviewed_historical_attempts")
    current_rows = review.get("reviewed_historical_attempts")
    if (not isinstance(prior_rows, list) or not isinstance(current_rows, list)
            or current_rows[:len(prior_rows)] != prior_rows or reviewed != current_rows):
        raise ValueError("READINESS_NATIVE_EPOCH_RESTART_REVIEWED_ATTEMPTS_MISMATCH")
    baseline_ids = set(ledger_state.baseline_dispatches)
    postbaseline_ids = set(ledger_state.dispatches) - baseline_ids
    reviewed_ids = {row["attempt_id"] for row in reviewed}
    historical = postbaseline_ids & reviewed_ids
    current = postbaseline_ids - historical
    if any(ledger_state.dispatches[attempt].get("deployment_identity") != expected_identity for attempt in current):
        raise ValueError("READINESS_NATIVE_EPOCH_UNREVIEWED_POSTBASELINE_ATTEMPT")
    deployments = {attempt: dispatches[attempt]["deployment_identity"] for attempt in historical}
    return NATIVE_EPOCH_RESTART_REVIEW_REL, hashlib.sha256(review_raw).hexdigest(), tuple(sorted(historical)), deployments


def prepare_readiness_context(root, config, generation, generation_index, deployment):
    """Validate the complete source/native transition once before the cell loop."""
    runtime99_bridge_binding = None
    if config.get('campaign_id') == 'lambda-granular-v3-capture-r10':
        from runtime99_controller_bridge import validate_runtime99_context
        runtime99_bridge_binding = validate_runtime99_context(
            root, config, generation, generation_index, deployment)
    contract, _approval, approval_raw = load_epoch_inputs(root)
    selector = Path(root) / NATIVE_EPOCH_ACTIVATION_REL
    if selector.is_symlink():
        raise ValueError("READINESS_NATIVE_EPOCH_SELECTOR_SYMLINK")
    native_selected = selector.exists()
    if native_selected:
        transition = _verified_native_epoch_transition(
            root, contract, approval_raw, generation, generation_index, deployment,
            runtime99_bridge_binding)
    else:
        transition = _verified_controller_transition(root, contract, generation, generation_index, deployment)
    ledger_state=_ledger_parts(root,contract)
    if native_selected:
        restart_raw = _read_regular(root, NATIVE_EPOCH_RESTART_REVIEW_REL, 4 * 1024 * 1024)
        review_rel, restart_review_sha, historical_ids, historical_deployments = (
            _reviewed_native_epoch_postbaseline_charges(
                root, config, generation, generation_index, deployment, ledger_state, restart_raw))
    else:
        review_rel, restart_review_sha, historical_ids, historical_deployments = (
            _reviewed_postbaseline_charges(root, config, generation, ledger_state))
    index_path=Path(generation.directory)/"index.json"
    index_raw=index_path.read_bytes()
    deployment_identity={key:deployment.get(key) for key in ("function_name","version","package_sha256")}
    runtime_build_manifest_ref = transition.get("runtime_build_manifest_ref") if native_selected else None
    validated_paths=_artifact_paths(root,generation.build_manifest_sha256,
                                    manifest_ref=runtime_build_manifest_ref)
    stats={name:_stat_identity(path) for name,path in validated_paths.items()}
    relative_paths={name:str(path.relative_to(Path(root).resolve())) for name,path in validated_paths.items()}
    if native_selected:
        transition_raw=_read_regular(root,NATIVE_EPOCH_CANDIDATE_REL,1024*1024)
        review_raw=_read_regular(root,NATIVE_EPOCH_REVIEW_REL,1024*1024)
        activation_raw=_read_regular(root,NATIVE_EPOCH_ACTIVATION_REL,256*1024)
    else:
        transition_raw=_read_regular(root,TRANSITION_REL)
        review_raw=_read_regular(root,TRANSITION_REVIEW_REL)
        activation_raw=_read_regular(root,TRANSITION_ACTIVATION_REL)
    return VerifiedReadinessContext(
        transition=transition,generation_identity=_generation_dict(generation),
        deployment_identity=deployment_identity,
        generation_index_sha256=hashlib.sha256(index_raw).hexdigest(),
        source_freeze_sha256=generation.source_freeze_sha256,
        build_manifest_sha256=generation.build_manifest_sha256,
        transition_sha256=hashlib.sha256(transition_raw).hexdigest(),
        review_sha256=hashlib.sha256(review_raw).hexdigest(),
        activation_sha256=hashlib.sha256(activation_raw).hexdigest(),
        artifact_stats=stats,artifact_paths=relative_paths,ledger_state=ledger_state,
        restart_review_path=review_rel, restart_review_sha256=restart_review_sha,
        historical_postbaseline_attempts=historical_ids,
        historical_postbaseline_deployments=tuple(
            (attempt, tuple(sorted(identity.items())))
            for attempt, identity in sorted(historical_deployments.items())),
        native_epoch_binding=transition.get("native_binding") if native_selected else None,
        runtime99_bridge_binding=runtime99_bridge_binding,
        runtime_build_manifest_ref=transition.get("runtime_build_manifest_ref") if native_selected else None,
        _seal=_VERIFIED_CONTEXT_SEAL)

def _check_locked_context(root, context, generation, generation_index, deployment):
    if not isinstance(context,VerifiedReadinessContext) or context._seal is not _VERIFIED_CONTEXT_SEAL:
        raise ValueError("READINESS_EPOCH_VERIFIED_CONTEXT_REQUIRED")
    if (_generation_dict(generation)!=context.generation_identity
            or {key:deployment.get(key) for key in ("function_name","version","package_sha256")}!=context.deployment_identity):
        raise ValueError("READINESS_EPOCH_LOCKED_GENERATION_CONTEXT_CHANGED")
    index_path=Path(generation.directory)/"index.json"
    if index_path.is_symlink() or not index_path.is_file():
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_MISSING")
    index_raw=index_path.read_bytes()
    if (hashlib.sha256(index_raw).hexdigest()!=context.generation_index_sha256
            or json.loads(index_raw)!=generation_index):
        raise ValueError("READINESS_EPOCH_DEPLOYMENT_INDEX_CHANGED")
    _manifest_raw,_manifest=_build_manifest_bytes(
        root,context.build_manifest_sha256,context.runtime_build_manifest_ref)
    validated_paths=_artifact_paths(root,context.build_manifest_sha256,_manifest,
                                    context.runtime_build_manifest_ref)
    for name,path in validated_paths.items():
        if str(path.relative_to(Path(root).resolve()))!=context.artifact_paths[name]:
            raise ValueError("READINESS_EPOCH_LOCKED_ARTIFACT_PATH_CHANGED:"+name)
        if _stat_identity(path)!=context.artifact_stats[name]:
            raise ValueError("READINESS_EPOCH_LOCKED_ARTIFACT_STAT_CHANGED:"+name)
    snapshot=context.historical_postbaseline_deployments
    if (not isinstance(snapshot,tuple)
            or tuple(attempt for attempt,_identity in snapshot)!=context.historical_postbaseline_attempts
            or tuple(sorted(context.historical_postbaseline_attempts))!=context.historical_postbaseline_attempts):
        raise ValueError("READINESS_EPOCH_HISTORICAL_RESTART_BINDING_INVALID")
    historical_deployments={attempt:dict(identity_items) for attempt,identity_items in snapshot}
    for attempt_id in context.historical_postbaseline_attempts:
        row=context.ledger_state.dispatches.get(attempt_id)
        if (attempt_id not in context.ledger_state.outcomes or not isinstance(row,dict)
                or row.get("deployment_identity")!=historical_deployments.get(attempt_id)):
            raise ValueError("READINESS_EPOCH_HISTORICAL_RESTART_BINDING_CHANGED")
    native_binding = getattr(context, "native_epoch_binding", None)
    runtime99_bridge_binding = getattr(context, "runtime99_bridge_binding", None)
    if runtime99_bridge_binding is not None:
        from runtime99_controller_bridge import assert_runtime99_bridge_locked
        assert_runtime99_bridge_locked(root, json.loads((Path(root)/"config/campaign.json").read_bytes()),
            generation, generation_index, deployment, runtime99_bridge_binding, "readiness")
    if native_binding is not None:
        from readiness_budget_epoch_policy import ValidatedNativeEpochBinding, _VALIDATED_NATIVE_EPOCH_SEAL
        binding = native_binding
        if (not isinstance(binding, ValidatedNativeEpochBinding)
                or binding._seal is not _VALIDATED_NATIVE_EPOCH_SEAL
                or binding.generation != context.generation_identity
                or binding.deployment_identity != context.deployment_identity
                or binding.generation_index_sha256 != context.generation_index_sha256):
            raise ValueError("READINESS_NATIVE_EPOCH_LOCKED_BINDING_CHANGED")
        locked_docs = context.transition.get("document_refs")
        _check_locked_native_proof_refs(root, context.transition.get("proof_stats"))
    else:
        locked_docs = ((TRANSITION_REL,context.transition_sha256),
                       (TRANSITION_REVIEW_REL,context.review_sha256),
                       (TRANSITION_ACTIVATION_REL,context.activation_sha256),
                       (context.restart_review_path,context.restart_review_sha256))
    for rel,expected in locked_docs:
        raw=_read_regular(root,rel,4*1024*1024)
        if hashlib.sha256(raw).hexdigest()!=expected:
            raise ValueError("READINESS_EPOCH_LOCKED_TRANSITION_DOCUMENT_CHANGED")
    return context.transition

def _readiness_policy_budget_view(root, config, contract, allocations, global_ceiling):
    """Validate the active fresh-budget overlay, then project frozen readiness scope."""
    from fresh_qualification_budget_policy import overlay_allocations as approved_fresh_overlay
    scope = contract["scope"]
    expected = dict(scope["other_allocations_after"])
    expected["readiness"] = 231
    if (type(global_ceiling) is not int or global_ceiling != 15584
            or not isinstance(allocations, dict)
            or any(type(value) is not int for value in allocations.values())):
        raise ValueError("READINESS_EPOCH_SHARED_BUDGET_STATE_INVALID")
    approved, _metadata = approved_fresh_overlay(root, config, expected, {})
    if allocations != approved:
        raise ValueError("READINESS_EPOCH_FRESH_BUDGET_OVERLAY_MISMATCH")
    return {"global_attempt_ceiling": global_ceiling, "effective_allocations": expected}


def admit_readiness_dispatch(root, config, cell, deployment, generation, generation_index,
                             readiness_context=None):
    """Run under shared_budget_lock immediately before durable DISPATCH append."""
    from readiness_budget_epoch_policy import validate_epoch, refresh_validated_ledger_state
    if not isinstance(cell, dict) or not isinstance(deployment, dict) or generation is None or generation_index is None:
        raise ValueError("READINESS_EPOCH_ACTIVE_GENERATION_CONTEXT_MISSING")
    contract, approval, _approval_raw = load_epoch_inputs(root)
    transition = _check_locked_context(root, readiness_context, generation, generation_index, deployment)
    native_binding = getattr(readiness_context, "native_epoch_binding", None)
    ledger_state = refresh_validated_ledger_state(
        Path(root) / contract["baseline_ledger"]["path"], readiness_context.ledger_state)
    allocations = {name: row.get("allocation") for name, row in config.get("_shared_budget", {}).items()} if isinstance(config.get("_shared_budget"), dict) else None
    if allocations is None:
        from controller import shared_budget_summary
        summary = shared_budget_summary(root, config)
        allocations = {name: block.get("allocation") for name, block in summary["blocks"].items()}
        global_ceiling = summary["attempt_ceiling"]
    else:
        global_ceiling = config.get("attempt_ceiling")
    budget_state = _readiness_policy_budget_view(root, config, contract, allocations, global_ceiling)
    deployed_identity = {key: deployment.get(key) for key in ("function_name", "version", "package_sha256")}
    result = validate_epoch(contract, approval, b"", b"", _generation_dict(generation),
                            _active_build_identity(
                                root, generation,
                                getattr(readiness_context, "runtime_build_manifest_ref", None)),
                            generation_index, deployed_identity,
                            budget_state,
                            compatibility_transition=(None if native_binding is not None else transition),
                            ledger_state=ledger_state,
                            reviewed_historical_postbaseline={
                                attempt:dict(identity_items)
                                for attempt,identity_items in readiness_context.historical_postbaseline_deployments},
                            native_epoch_binding=native_binding,
                            generation_index_sha256=(readiness_context.generation_index_sha256
                                                     if native_binding is not None else None),
                            cap_extension_root=root, cap_extension_config=config)
    cell_id = cell.get("cell_id")
    prospective = ensure_prospective_allowance(contract["scope"], cell_id, ledger_state.counts,
                                                result["new_dispatches"],
                                                cap_extension_root=root, cap_extension_config=config)
    return {"status": "READINESS_EPOCH_DISPATCH_ADMITTED", "cell_id": cell_id,
            "new_cell_dispatches_before": prospective["new_cell_dispatches_before"],
            "new_dispatches_before": prospective["new_dispatches_before"],
            "generation_index_schema_version": generation_index.get("schema_version"),
            "scientific_qualification_reuse": False}
