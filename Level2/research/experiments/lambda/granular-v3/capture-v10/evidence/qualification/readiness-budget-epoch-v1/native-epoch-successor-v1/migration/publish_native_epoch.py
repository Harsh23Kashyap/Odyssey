"""Isolated publisher candidate for a reviewed native readiness epoch.

Default execution is a read-only route description. `--prepare` derives the
schema-5 successor manifest and runs the full predeployment gate in a temporary
hardlink staging root. `--publish` is implemented for a later explicitly
reviewed run; it was not invoked while preparing this candidate.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

GATE_REL = "python/current_native_qualification_transition.py"
BUILD_REL = "evidence/build/manifest.json"
FREEZE_REL = "evidence/source/freeze.json"
ALLOCATION_REL = "config/telemetry-allocation-contract-v2.json"
PUBLISHER_REL = ("evidence/qualification/readiness-budget-epoch-v1/"
                 "native-epoch-successor-v1/migration/publish_native_epoch.py")
REKEY_REL = ("evidence/qualification/bounded-async-chunk-commit-v1/"
             "post-phase-b-admission-audit-v1/controller-native-transition-v1/"
             "integration/controller_rekey.py")
REKEY_SHA256 = "8568f16b1741f5c005dbfc6e9339d3ef3ba963bf03a326404c79179e6c111fed"
REKEY_FIELDS = {"source_freeze_sha256", "previous_build_manifest_sha256", "controller_transition"}
MAX_REF_BYTES = 256 * 1024 * 1024
MAX_STAGE_MEMBERS = 50_100
MAX_STAGE_LOGICAL_BYTES = 4 * 1024 * 1024 * 1024
EXPECTED_SOURCE_STATUS = "QUALIFIED_NATIVE_READINESS_SOURCE_TRANSITION"


class PublishError(ValueError):
    pass


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _safe_relative(value: object) -> str:
    if not isinstance(value, str):
        raise PublishError("PATH_NOT_STRING")
    rel = PurePosixPath(value)
    if (rel.is_absolute() or rel.as_posix() != value
            or any(part in ("", ".", "..") for part in rel.parts)
            or any(part.casefold() in {"reserve", "sealed", "sealed-reserve"} for part in rel.parts)):
        raise PublishError("UNSAFE_RELATIVE_PATH")
    return value


def _regular_path(root: Path, relative: str) -> Path:
    relative = _safe_relative(relative)
    path = root
    for component in PurePosixPath(relative).parts:
        path = path / component
        if path.is_symlink():
            raise PublishError("SYMLINK_PATH:" + relative)
    if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
        raise PublishError("REGULAR_FILE_REQUIRED:" + relative)
    return path


def _stream_identity(path: Path, expected_bytes: int | None = None) -> dict:
    before = path.stat()
    if expected_bytes is not None and before.st_size != expected_bytes:
        raise PublishError("FILE_SIZE_DRIFT:" + str(path))
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            h.update(block)
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
        raise PublishError("FILE_CHANGED_DURING_HASH:" + str(path))
    return {"bytes": size, "sha256": h.hexdigest(), "mode": before.st_mode & 0o777,
            "dev": before.st_dev, "ino": before.st_ino}


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise PublishError("MODULE_LOAD_FAILED:" + str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_rekey(root: Path):
    path = _regular_path(root, REKEY_REL)
    identity = _stream_identity(path, expected_bytes=4672)
    if identity["sha256"] != REKEY_SHA256:
        raise PublishError("REKEY_HELPER_DRIFT")
    return _load_module(path, "native_epoch_rekey_helper")


def _collect_refs(value, refs: dict[str, dict]) -> None:
    if isinstance(value, dict):
        if set(value) == {"path", "bytes", "sha256"}:
            path = _safe_relative(value["path"])
            if type(value["bytes"]) is not int or not isinstance(value["sha256"], str):
                raise PublishError("REF_SHAPE:" + path)
            previous = refs.get(path)
            if previous is not None and previous != value:
                raise PublishError("REF_CONFLICT:" + path)
            refs[path] = value
            return
        for child in value.values():
            _collect_refs(child, refs)
    elif isinstance(value, list):
        for child in value:
            _collect_refs(child, refs)


def _gate_dependency_refs(root: Path, gate, authority: dict, candidate: dict,
                          candidate_ref: dict, review_ref: dict) -> list[dict]:
    """Enumerate only JSON and artifact refs consumed by the two gate phases."""
    collected: dict[str, dict] = {}

    def add(value):
        if not isinstance(value, dict) or set(value) != {"path", "bytes", "sha256"}:
            raise PublishError("GATE_DEPENDENCY_REF_SHAPE")
        _collect_refs(value, collected)

    add(candidate_ref)
    add(review_ref)
    add(gate._ref_for(root, gate.AUTHORITY_PATH))
    for key in ("contract", "approval", "qualified_native_receipt", "native_result",
                "full_archive", "active_freeze", "active_build", "active_index",
                "successor_freeze", "successor_build"):
        add(candidate.get("refs", {}).get(key))
    for key in ("parent_native_authority", "parent_transition_review", "active_freeze",
                "active_build", "active_index", "original_budget_contract",
                "original_budget_approval"):
        add(authority.get(key))

    parent_authority = gate.read_json(root, authority["parent_native_authority"], 2 * 1024 * 1024)
    parent_review = gate.read_json(root, authority["parent_transition_review"], 2 * 1024 * 1024)
    for doc, keys in (
        (parent_authority, ("parent_freeze", "parent_build", "native_v3_qualification",
            "native_v3_verifier_result", "full_archive_closure")),
        (parent_review, ("parent_freeze", "parent_build", "native_v3_qualification",
            "native_v3_verifier_result", "full_archive_closure")),
    ):
        for key in keys:
            add(doc.get(key))
    runtime = parent_authority.get("runtime_artifacts")
    if not isinstance(runtime, dict) or set(runtime) != {
            "worker_package", "telemetry_layer", "worker", "helper", "launcher"}:
        raise PublishError("PARENT_RUNTIME_REFERENCE_SET")
    for ref in runtime.values():
        add(ref)
    return [collected[path] for path in sorted(collected)]


def _source_rows(freeze: dict) -> dict[str, dict]:
    rows = freeze.get("artifacts")
    if not isinstance(rows, list) or len(rows) > MAX_STAGE_MEMBERS:
        raise PublishError("FREEZE_ARTIFACTS_INVALID")
    result = {}
    logical = 0
    for row in rows:
        if not isinstance(row, dict):
            raise PublishError("FREEZE_ROW_INVALID")
        relative = _safe_relative(row.get("path"))
        if (relative in result or type(row.get("bytes")) is not int or row["bytes"] < 0
                or not isinstance(row.get("sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"])):
            raise PublishError("FREEZE_ROW_IDENTITY:" + relative)
        result[relative] = {"path": relative, "bytes": row["bytes"], "sha256": row["sha256"]}
        logical += row["bytes"]
    if logical > MAX_STAGE_LOGICAL_BYTES:
        raise PublishError("FREEZE_LOGICAL_CAP")
    return result


def _stage_link(root: Path, stage: Path, relative: str, expected: dict | None = None) -> None:
    source = _regular_path(root, relative)
    identity = _stream_identity(source, expected_bytes=expected["bytes"] if expected else None)
    if expected is not None and identity["sha256"] != expected["sha256"]:
        raise PublishError("STAGING_SOURCE_HASH_DRIFT:" + relative)
    target = stage / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        raise PublishError("STAGING_TARGET_EXISTS:" + relative)
    try:
        os.link(source, target)
    except OSError as exc:
        raise PublishError("SAME_FILESYSTEM_HARDLINK_REQUIRED:" + relative) from exc


def verify_in_isolated_root(root: Path, gate, proposed_build_raw: bytes,
                            extra_refs: list[dict], allocation: dict) -> dict:
    """Stage exact freeze members and refs by hardlink, substitute proposed build, run gate."""
    root = Path(root).resolve()
    freeze_path = _regular_path(root, FREEZE_REL)
    freeze_raw = freeze_path.read_bytes()
    if len(freeze_raw) > 32 * 1024 * 1024:
        raise PublishError("FREEZE_READ_CAP")
    freeze = json.loads(freeze_raw)
    rows = _source_rows(freeze)
    refs: dict[str, dict] = {}
    for ref in extra_refs:
        _collect_refs(ref, refs)
    refs[FREEZE_REL] = {"path": FREEZE_REL, "bytes": len(freeze_raw), "sha256": _sha(freeze_raw)}
    refs[ALLOCATION_REL] = {"path": ALLOCATION_REL,
        "bytes": (root / ALLOCATION_REL).stat().st_size,
        "sha256": _sha((root / ALLOCATION_REL).read_bytes())}
    rekey_path = _regular_path(root, REKEY_REL)
    rekey_identity = _stream_identity(rekey_path)
    refs[REKEY_REL] = {"path": REKEY_REL, "bytes": rekey_identity["bytes"],
                       "sha256": rekey_identity["sha256"]}
    for relative, ref in refs.items():
        if relative in rows and rows[relative] != {"path": relative, "bytes": ref["bytes"], "sha256": ref["sha256"]}:
            raise PublishError("FREEZE_REF_CONFLICT:" + relative)
    paths = set(rows) | set(refs) | {GATE_REL, REKEY_REL, ALLOCATION_REL, FREEZE_REL}
    for attribute in ("AUTHORITY_PATH", "CANDIDATE_PATH", "REVIEW_PATH", "OLD_GATE_PATH"):
        value = getattr(gate, attribute, None)
        if isinstance(value, str):
            paths.add(_safe_relative(value))
    with tempfile.TemporaryDirectory(prefix="native-readiness-epoch-verify-", dir=root.parent) as temp:
        stage = Path(temp).resolve()
        if stage.stat().st_dev != root.stat().st_dev:
            raise PublishError("STAGING_DEVICE_MISMATCH")
        for relative in sorted(paths):
            if relative == BUILD_REL:
                continue
            expected = rows.get(relative) or refs.get(relative)
            if relative == ALLOCATION_REL:
                expected = refs[relative]
            _stage_link(root, stage, relative, expected)
        build_path = stage / BUILD_REL
        build_path.parent.mkdir(parents=True, exist_ok=True)
        build_path.write_bytes(proposed_build_raw)
        staged_gate_path = stage / GATE_REL
        staged_gate = _load_module(staged_gate_path, "staged_native_readiness_epoch_gate")
        result = staged_gate.verify(stage, allocation)
        if (not isinstance(result, dict) or result.get("status") != EXPECTED_SOURCE_STATUS
                or result.get("campaign_admission") is not False
                or result.get("deployment_authorized") is not False):
            raise PublishError("ISOLATED_GATE_RESULT_NOT_QUALIFIED_SOURCE_TRANSITION")
        return {"status": "ISOLATED_FULL_NATIVE_SOURCE_GATE_PASSED_NOT_PUBLISHED",
                "gate_result": result, "staged_freeze_sha256": _sha(freeze_raw),
                "proposed_build_sha256": _sha(proposed_build_raw),
                "source_member_count": len(rows), "staged_path_count": len(paths)}


def _derive_candidate_material(root: Path):
    """Derive source-candidate bytes and exact rekey before root review issuance."""
    root = Path(root).resolve()
    gate_path = _regular_path(root, GATE_REL)
    gate = _load_module(gate_path, "native_readiness_epoch_gate")
    if not isinstance(getattr(gate, "AUTHORITY_SHA256", None), str):
        raise PublishError("NATIVE_EPOCH_AUTHORITY_NOT_PINNED")
    if not re.fullmatch(r"[0-9a-f]{64}", gate.AUTHORITY_SHA256):
        raise PublishError("NATIVE_EPOCH_AUTHORITY_NOT_PINNED")
    authority = gate.load_authority(root)
    old_authority = gate.read_json(root, authority["parent_native_authority"], 2 * 1024 * 1024)
    refs = {
        "contract": authority["original_budget_contract"],
        "approval": authority["original_budget_approval"],
        "qualified_native_receipt": old_authority["native_v3_qualification"],
        "native_result": old_authority["native_v3_verifier_result"],
        "full_archive": old_authority["full_archive_closure"],
        "active_freeze": authority["active_freeze"],
        "active_build": authority["active_build"],
        "active_index": authority["active_index"],
        "successor_freeze": gate._ref_for(root, FREEZE_REL),
    }
    active_freeze_ref = refs.get("active_freeze")
    active_build_ref = refs.get("active_build")
    successor_freeze_ref = refs.get("successor_freeze")
    if not all(isinstance(x, dict) for x in (active_freeze_ref, active_build_ref, successor_freeze_ref)):
        raise PublishError("SOURCE_CANDIDATE_REKEY_REFS_REQUIRED")
    active_freeze = gate.read_json(root, active_freeze_ref, 32 * 1024 * 1024)
    active_build_raw = gate.read_ref(root, active_build_ref, 2 * 1024 * 1024)
    active_build = json.loads(active_build_raw)
    successor_freeze_raw = gate.read_ref(root, successor_freeze_ref, 32 * 1024 * 1024)
    if successor_freeze_ref.get("path") != FREEZE_REL:
        raise PublishError("SUCCESSOR_FREEZE_NOT_CANONICAL")
    rekey = _load_rekey(root)
    proposed_build_raw, provenance = rekey.derive_build(
        active_build, active_build_raw,
        active_freeze_ref["sha256"], successor_freeze_ref["sha256"], gate.AUTHORITY_SHA256)
    expected_build_ref = {"path": BUILD_REL, "bytes": len(proposed_build_raw),
                          "sha256": _sha(proposed_build_raw)}
    refs["successor_build"] = expected_build_ref
    candidate = {"schema": "native-readiness-epoch-source-transition-candidate-v1",
        "status": "READY_FOR_ROOT_SOURCE_TRANSITION_REVIEW", "refs": refs,
        "active_generation": authority["active_generation"],
        "deployment_identity": authority["deployment_identity"],
        "scientific_qualification_reuse": False, "campaign_admission": False,
        "deployment_authorized": False}
    candidate_raw = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    candidate_ref = {"path": gate.CANDIDATE_PATH, "bytes": len(candidate_raw),
                     "sha256": _sha(candidate_raw)}
    if (root / gate.CANDIDATE_PATH).exists():
        present = gate.read_json(root, gate._ref_for(root, gate.CANDIDATE_PATH), 2 * 1024 * 1024)
        if present != candidate:
            raise PublishError("SOURCE_CANDIDATE_DIFFERS_FROM_DERIVED_DRAFT")
    if (root / gate.REVIEW_PATH).exists():
        review_ref = gate._ref_for(root, gate.REVIEW_PATH)
        review = gate.read_json(root, review_ref, 2 * 1024 * 1024)
    else:
        review_ref = None
        review = None
    if review is not None and (
            review.get("candidate_ref") != candidate_ref
            or review.get("successor_freeze_ref") != successor_freeze_ref
            or review.get("successor_build_ref") != expected_build_ref
            or review.get("authority_sha256") != gate.AUTHORITY_SHA256):
        raise PublishError("SOURCE_ROOT_REVIEW_DOES_NOT_BIND_REKEY")
    if _sha(successor_freeze_raw) != successor_freeze_ref["sha256"]:
        raise PublishError("SUCCESSOR_FREEZE_BYTES_CHANGED")
    provenance = dict(provenance)
    provenance.update({"status": "NATIVE_READINESS_EPOCH_BUILD_REKEY_PLANNED_NOT_PUBLISHED",
        "transition_kind": "NATIVE_QUALIFICATION_EPOCH_SUCCESSOR",
        "active_freeze_sha256": active_freeze_ref["sha256"],
        "active_build_sha256": active_build_ref["sha256"],
        "successor_freeze_sha256": successor_freeze_ref["sha256"],
        "successor_build_sha256": expected_build_ref["sha256"],
        "canonical_files_written": False, "build_gate_written": False,
        "deployment_authorized": False, "campaign_admission": False})
    return {"gate": gate, "authority": authority, "candidate": candidate,
            "candidate_raw": candidate_raw, "candidate_ref": candidate_ref,
            "review": review, "review_ref": review_ref, "refs": refs,
            "proposed_build_raw": proposed_build_raw, "proposed_build_ref": expected_build_ref,
            "provenance": provenance}


def candidate_draft(root: Path) -> dict:
    """Return deterministic candidate bytes; root review must be separately issued."""
    material = _derive_candidate_material(root)
    candidate = material["candidate"]
    expected_review = {"schema": "native-readiness-epoch-source-review-v1",
        "status": "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION",
        "candidate_ref": material["candidate_ref"],
        "authority_sha256": material["gate"].AUTHORITY_SHA256,
        "successor_freeze_ref": material["refs"]["successor_freeze"],
        "successor_build_ref": material["proposed_build_ref"],
        "scientific_qualification_reuse": False, "campaign_admission": False,
        "deployment_authorized": False}
    return {"status": "SOURCE_CANDIDATE_DRAFT_NOT_WRITTEN_OR_REVIEWED",
        "candidate_path": material["gate"].CANDIDATE_PATH,
        "candidate": candidate,
        "candidate_bytes": len(material["candidate_raw"]),
        "candidate_sha256": material["candidate_ref"]["sha256"],
        "proposed_build_ref": material["proposed_build_ref"],
        "root_review_path": material["gate"].REVIEW_PATH,
        "root_review_fields_for_independent_issuance": expected_review,
        "provenance": material["provenance"],
        "review_issued": False, "canonical_files_written": False}


def prepare(root: Path) -> dict:
    """Run the full source gate in an isolated root after root review exists."""
    root = Path(root).resolve()
    material = _derive_candidate_material(root)
    gate = material["gate"]
    candidate = material["candidate"]
    candidate_ref = material["candidate_ref"]
    review_ref = material["review_ref"]
    review = material["review"]
    refs = material["refs"]
    successor_freeze_ref = refs["successor_freeze"]
    expected_build_ref = material["proposed_build_ref"]
    proposed_build_raw = material["proposed_build_raw"]
    if review is None:
        raise PublishError("ROOT_SOURCE_TRANSITION_REVIEW_REQUIRED")
    if (root / gate.CANDIDATE_PATH).exists():
        present = gate.read_json(root, gate._ref_for(root, gate.CANDIDATE_PATH), 2 * 1024 * 1024)
        if present != candidate:
            raise PublishError("SOURCE_CANDIDATE_DIFFERS_FROM_DERIVED_DRAFT")
    if (review.get("candidate_ref") != candidate_ref
            or review.get("successor_freeze_ref") != successor_freeze_ref
            or review.get("successor_build_ref") != expected_build_ref
            or review.get("authority_sha256") != gate.AUTHORITY_SHA256):
        raise PublishError("SOURCE_ROOT_REVIEW_DOES_NOT_BIND_REKEY")
    allocation = json.loads(_regular_path(root, ALLOCATION_REL).read_bytes())
    extra_refs = _gate_dependency_refs(root, gate, material["authority"], candidate,
                                       candidate_ref, review_ref)
    verification = verify_in_isolated_root(root, gate, proposed_build_raw, extra_refs, allocation)
    provenance = dict(material["provenance"])
    provenance["prepublication_gate"] = verification["status"]
    return {"status": "NATIVE_READINESS_EPOCH_REKEY_PLAN_VERIFIED_NOT_PUBLISHED",
            "candidate_ref": candidate_ref, "review_ref": review_ref,
            "successor_build_ref": expected_build_ref,
            "provenance": provenance, "isolated_verification": verification,
            "proposed_manifest": json.loads(proposed_build_raw)}


def publish(root: Path) -> dict:
    """Publish the already reviewed source-transition rekey through campaign actions."""
    root = Path(root).resolve()
    sys.path.insert(0, str(root / "python"))
    import campaign
    from actions import run_action

    return _under_campaign_lock(campaign, root,
                                lambda: _publish_locked(root, campaign, run_action))


def _under_campaign_lock(campaign, root: Path, operation):
    with campaign.campaign_lock(root):
        return operation()


def _publish_action_inputs(root: Path, initial: dict) -> list[Path]:
    gate_result = initial["isolated_verification"]["gate_result"]
    binding = gate_result.get("binding", {})
    proof_refs = binding.get("proof_refs", [])
    input_relpaths = {FREEZE_REL, ALLOCATION_REL, GATE_REL, REKEY_REL,
                      PUBLISHER_REL, initial["candidate_ref"]["path"],
                      initial["review_ref"]["path"]}
    input_relpaths.update(ref["path"] for ref in proof_refs
                          if isinstance(ref, dict) and isinstance(ref.get("path"), str))
    # The manifest is deliberately written by this action, so it cannot also be
    # treated as an immutable action input.
    input_relpaths.discard(BUILD_REL)
    return [root / relative for relative in sorted(input_relpaths)]


def _publish_locked(root: Path, campaign, run_action) -> dict:

    if not campaign.gate_is_current(root, "verify-local"):
        raise PublishError("FRESH_VERIFY_LOCAL_GATE_REQUIRED")
    if not campaign.gate_is_current(root, "freeze-source"):
        raise PublishError("FRESH_FREEZE_SOURCE_GATE_REQUIRED")
    campaign.require_verified_sources(root)
    initial = prepare(root)
    expected_build = initial["successor_build_ref"]

    def action_body(action_dir: Path):
        campaign.require_verified_sources(root)
        current = prepare(root)
        if current["successor_build_ref"] != expected_build:
            raise PublishError("REKEY_PLAN_CHANGED_BEFORE_PUBLISH")
        target = root / BUILD_REL
        campaign.supersede_json(target, current["proposed_manifest"], target.parent / "history")
        gate = _load_module(root / GATE_REL, "published_native_readiness_epoch_gate")
        allocation = json.loads((root / ALLOCATION_REL).read_bytes())
        result = gate.verify(root, allocation)
        receipt = action_dir / "native-readiness-epoch-rekey.json"
        campaign.atomic_create_json(receipt, {"status": "NATIVE_READINESS_EPOCH_REKEY_PUBLISHED_NOT_DEPLOYED",
            "gate_result": result, "provenance": current["provenance"],
            "deployment_authorized": False, "campaign_admission": False})
        return {"status": "NATIVE_READINESS_EPOCH_REKEYED_NOT_DEPLOYED",
                "artifact_paths": [target, root / gate.REVIEW_PATH, receipt],
                "source_transition": result}

    inputs = _publish_action_inputs(root, initial)
    receipt = run_action(root, "native-readiness-epoch-build-rekey",
        [sys.executable, __file__, "--publish", "--root", str(root)], action_body,
        inputs=inputs, why="Publish only the root-reviewed native readiness epoch build rekey after isolated full-gate verification.")
    campaign.mark_gate(root, "build", receipt)
    if not campaign.gate_is_current(root, "build"):
        raise PublishError("NATIVE_READINESS_EPOCH_BUILD_GATE_NOT_CURRENT")
    return {"status": "NATIVE_READINESS_EPOCH_REKEY_PUBLISHED_NOT_DEPLOYED",
            "action_id": receipt["action_id"], "campaign_admission": False,
            "deployment_authorized": False}


def gate_candidate_path(root: Path) -> str:
    gate = _load_module(_regular_path(root, GATE_REL), "native_readiness_epoch_gate_for_inputs")
    return gate.CANDIDATE_PATH


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidate-draft", action="store_true")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    if sum((args.candidate_draft, args.prepare, args.publish)) > 1:
        raise SystemExit("choose only one of --candidate-draft, --prepare or --publish")
    if args.publish:
        print(json.dumps(publish(args.root), sort_keys=True))
    elif args.prepare:
        print(json.dumps(prepare(args.root), sort_keys=True))
    elif args.candidate_draft:
        print(json.dumps(candidate_draft(args.root), sort_keys=True))
    else:
        print(json.dumps({"status": "DRY_RUN_NO_MUTATION", "publisher": "native-readiness-epoch",
            "sequence": ["verify current verify-local and freeze-source gates",
                         "derive exact schema-5 successor build from active 34dd/f834 build",
                         "stage successor freeze and all referenced evidence by hardlink",
                         "run complete native-readiness source gate in isolated root",
                         "publish canonical build manifest through recorded action and mark_gate"],
            "deployment": False, "lambda_invoked": False, "campaign_admission": False}, sort_keys=True))


if __name__ == "__main__":
    main()
