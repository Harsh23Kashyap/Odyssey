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
    return caps

def _generation_dict(generation):
    return {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
    }

def _build_manifest_bytes(root, expected_sha256):
    root=Path(root).resolve()
    path=root/"evidence/build/manifest.json"
    if path.is_symlink() or not path.is_file():
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_MISSING_OR_SYMLINK")
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_IDENTITY_MISMATCH")
    try:
        return raw,json.loads(raw)
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:
        raise ValueError("READINESS_EPOCH_BUILD_MANIFEST_INVALID") from exc

def _artifact_paths(root, expected_build_sha256, manifest=None):
    """Validate frozen manifest bytes before resolving or statting any target."""
    root=Path(root).resolve()
    raw,actual_manifest=_build_manifest_bytes(root,expected_build_sha256)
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

def _active_build_identity(root, generation):
    root=Path(root).resolve()
    _raw,manifest=_build_manifest_bytes(root,generation.build_manifest_sha256)
    paths=_artifact_paths(root,generation.build_manifest_sha256,manifest)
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

def ensure_prospective_allowance(scope, cell_id, observed_counts, new_dispatches):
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
    if additional_cell >= scope["max_additional_per_cell"]:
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


def prepare_readiness_context(root, config, generation, generation_index, deployment):
    """Validate the complete source/native transition once before the cell loop."""
    contract, _approval, _approval_raw = load_epoch_inputs(root)
    transition=_verified_controller_transition(root,contract,generation,generation_index,deployment)
    ledger_state=_ledger_parts(root,contract)
    review_rel, restart_review_sha, historical_ids, historical_deployments = (
        _reviewed_postbaseline_charges(root, config, generation, ledger_state))
    index_path=Path(generation.directory)/"index.json"
    index_raw=index_path.read_bytes()
    deployment_identity={key:deployment.get(key) for key in ("function_name","version","package_sha256")}
    validated_paths=_artifact_paths(root,generation.build_manifest_sha256)
    stats={name:_stat_identity(path) for name,path in validated_paths.items()}
    relative_paths={name:str(path.relative_to(Path(root).resolve())) for name,path in validated_paths.items()}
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
    _manifest_raw,_manifest=_build_manifest_bytes(root,context.build_manifest_sha256)
    validated_paths=_artifact_paths(root,context.build_manifest_sha256,_manifest)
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
    for rel,expected in ((TRANSITION_REL,context.transition_sha256),
                         (TRANSITION_REVIEW_REL,context.review_sha256),
                         (TRANSITION_ACTIVATION_REL,context.activation_sha256),
                         (context.restart_review_path,context.restart_review_sha256)):
        raw=_read_regular(root,rel)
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
                            _active_build_identity(root, generation), generation_index, deployed_identity,
                            budget_state, compatibility_transition=transition, ledger_state=ledger_state,
                            reviewed_historical_postbaseline={
                                attempt:dict(identity_items)
                                for attempt,identity_items in readiness_context.historical_postbaseline_deployments})
    cell_id = cell.get("cell_id")
    prospective = ensure_prospective_allowance(contract["scope"], cell_id, ledger_state.counts,
                                                result["new_dispatches"])
    return {"status": "READINESS_EPOCH_DISPATCH_ADMITTED", "cell_id": cell_id,
            "new_cell_dispatches_before": prospective["new_cell_dispatches_before"],
            "new_dispatches_before": prospective["new_dispatches_before"],
            "generation_index_schema_version": generation_index.get("schema_version"),
            "scientific_qualification_reuse": False}
