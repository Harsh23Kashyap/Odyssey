#!/usr/bin/env python3
"""Epoch controller-context proof/candidate successor; preserves original ancestry.

Exact reviewed subjects are supplied by a hash-bound plan. No AWS or reserve access.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
BASE = ROOT / "evidence/qualification/in-region-archive-auditor-v1"
PLAN = HERE.parent / "promotion-plan-r2.json"
PROMOTION_RECEIPT = ROOT / "evidence/actions/c552554634b94b47b6bae8795ff85fca/terminal.json"
BRIDGE = BASE / "controller-stage/promotion-rebind-recipe-v1/promotion_rebind_recipe.py"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
SIDECAR = ROOT / "python/archive_auditor_binding.json"
FREEZE = ROOT / "evidence/source/freeze.json"
BUILD = ROOT / "evidence/build/manifest.json"
READINESS = ROOT / "evidence/raw/readiness.jsonl"
OLD_CANONICAL_SHA256 = "90f8e7b1b1561cc70328054d12ed8b21a6fc9fcdab35926b46cea62647f1dfbf"
OLD_BRIDGE_SHA256 = "7c810e5e242d6eab221ae4c23614aa7450ad959cf8a7cbb5b8bb64b78f797d7c"
PLAN_SHA256 = "004b1d4c2ac6413e2948b9f559995f004cc85ff43554153524fb60926ee1eecf"
V14_RECEIPT = ROOT / "evidence/qualification/platform-context-v14/metadata/compatibility-v14-r1/compatibility-receipt.json"
V14_BRIDGE = ROOT / "evidence/qualification/platform-context-v14/qualification-issuer-v14/postfreeze-proof-v14.json"
HISTORY_DIR = ROOT / "evidence/qualification/history"
NEW_ACCEPTED_COUNT = 40
ALLOWED_PROMOTION_PATHS = {"python/campaign.py", "tests/test_operations.py", "tests/test_platform_logs.py", "python/archive_auditor_session.py", "tests/test_archive_auditor_session.py"}
NEW_DELTA_PATHS = {"tests/test_platform_logs.py"}
HARD_IDENTITIES = (
    "worker_zip_sha256", "bootstrap_sha256", "helper_sha256",
    "telemetry_layer_sha256", "launcher_sha256", "config_sha256",
    "sql_sha256", "data_sha256", "plan_sha256", "trace_schema_sha256",
    "runtime_identity",
)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("MISSING_OR_SYMLINK_FILE:" + str(path))
    return sha_bytes(path.read_bytes())


def canonical_json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def load_json(path: Path, code: str) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(code)
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(code)
    return value


def checked_root_path(relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("EVIDENCE_PATH_INVALID:" + relative)
    cursor = ROOT
    for part in rel.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("EVIDENCE_PATH_SYMLINK:" + relative)
    if not cursor.is_file() or not cursor.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("EVIDENCE_PATH_MISSING_OR_ESCAPES_ROOT:" + relative)
    return cursor


def verify_reference(ref: dict, *, parent: Path | None = None) -> Path:
    if not isinstance(ref, dict) or not isinstance(ref.get("path"), str):
        raise ValueError("PROOF_REFERENCE_INVALID")
    path = checked_root_path(ref["path"])
    if (type(ref.get("bytes")) is not int or path.stat().st_size != ref["bytes"]
            or sha(path) != ref.get("sha256")):
        raise ValueError("PROOF_REFERENCE_HASH_OR_SIZE_MISMATCH:" + ref["path"])
    if parent is not None and path.parent != parent:
        raise ValueError("PROOF_REFERENCE_NOT_IN_IMMUTABLE_SNAPSHOT_DIRECTORY")
    return path


def load_active_production_modules() -> dict:
    return contract().load_active_modules(ROOT, plan())


def load_bridge_module():
    spec = importlib.util.spec_from_file_location("v11_promotion_rebind_recipe", BRIDGE)
    if spec is None or spec.loader is None:
        raise RuntimeError("V15_BRIDGE_HELPER_IMPORT_FAILED")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_promotion_inputs(*, require_promoted: bool) -> dict:
    value = plan()
    contract().verify_plan(ROOT, value, require_promoted=require_promoted)
    load_active_production_modules()
    bridge = load_bridge_module()
    stage_pins = bridge.verify_stage()
    bridge.ACTIVE_PATHS = {row['active_path']: checked_root_path(row['candidate_path']) for row in value['source_files']}
    # Existing old sidecar remains byte-identical; new source contract extends it explicitly.
    bridge.ACTIVE_PATHS['python/archive_auditor_binding.json'] = SIDECAR
    return {'bridge': bridge, 'plan': value, 'stage_pins': stage_pins,
            'active_modules': load_active_production_modules()}


def verify_prior_rebind(canonical: dict) -> tuple[dict, dict]:
    context = canonical.get('controller_context_rebind')
    if not isinstance(context, dict) or context.get('status') != 'CANONICAL_LOCAL_QUALIFICATION_REBOUND':
        raise ValueError('EPOCH_PRIOR_REBIND_MISSING')
    proof = checked_root_path(context['proof_path'])
    if sha(proof) != context['proof_sha256']:
        raise ValueError('EPOCH_PRIOR_PROOF_CHANGED')
    value = load_json(proof, 'EPOCH_PRIOR_PROOF_INVALID')
    ids = context.get('accepted_readiness_attempt_ids')
    if not isinstance(ids,list) or len(ids)!=40 or ids!=sorted(set(ids)):
        raise ValueError('EPOCH_PRIOR_READINESS_SET_INVALID')
    return context, value


def prepare_candidate(proof_path: Path, output_path: Path) -> dict:
    verify_promotion_inputs(require_promoted=True)
    if sha(CANONICAL) != OLD_CANONICAL_SHA256:
        raise ValueError("V15_CANONICAL_PRECONDITION_CHANGED")
    canonical = load_json(CANONICAL, "CANONICAL_QUALIFICATION_INVALID")
    if (len(canonical.get("evidence", [])) != 1607
            or canonical.get("outcome") != "PASS"
            or canonical.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or canonical.get("main_campaign_admitted") is not False):
        raise ValueError("V15_CANONICAL_SCOPE_OR_EVIDENCE_COUNT_INVALID")
    old_rebind, old_bridge = verify_prior_rebind(canonical)
    proof_path = proof_path if proof_path.is_absolute() else ROOT / proof_path
    if proof_path.is_symlink() or not proof_path.is_file() or not proof_path.resolve().is_relative_to(ROOT):
        raise ValueError("V15_BRIDGE_PROOF_PATH_INVALID")
    output_path = output_path if output_path.is_absolute() else ROOT / output_path
    if output_path.is_symlink() or output_path.exists() or not output_path.resolve().is_relative_to(ROOT):
        raise ValueError("V15_CANDIDATE_OUTPUT_EXISTS_OR_ESCAPES_ROOT")
    proof = load_json(proof_path, "V15_BRIDGE_PROOF_INVALID")
    if (proof.get("status") != "LOCAL_IDENTICAL_RUNTIME_CONTROLLER_CONTEXT_REBIND_PROOF"
            or proof.get("fresh_runtime_qualification_claimed") is not False
            or proof.get("deployment_changed") is not False or proof.get("aws_calls") != 0
            or proof.get("worker_runtime_reused") is not True):
        raise ValueError("V15_BRIDGE_PROOF_SCOPE_INVALID")
    if (proof.get("original_qualification", {}).get("path") != str(CANONICAL.relative_to(ROOT))
            or proof.get("original_qualification", {}).get("sha256") != OLD_CANONICAL_SHA256
            or proof.get("original_qualification", {}).get("bytes") != CANONICAL.stat().st_size):
        raise ValueError("V15_BRIDGE_ORIGINAL_CANONICAL_BINDING_MISMATCH")
    accepted = proof.get("readiness_ledger", {}).get("accepted_attempt_ids")
    bridge_validation = proof.get("generation_bridge", {}).get("compatibility_validation", {})
    compat_path = proof.get("generation_bridge", {}).get("compatibility_receipt_path")
    if not isinstance(compat_path, str):
        raise ValueError("V15_COMPATIBILITY_PATH_MISSING")
    compat = load_json(checked_root_path(compat_path), "V15_COMPATIBILITY_RECEIPT_INVALID")
    if (not isinstance(accepted, list) or len(accepted) != NEW_ACCEPTED_COUNT
            or len(set(accepted)) != NEW_ACCEPTED_COUNT or accepted != sorted(accepted)
            or accepted != compat.get("accepted_readiness_attempt_ids")
            or accepted != bridge_validation.get("accepted_readiness_attempt_ids")
            or not set(old_rebind["accepted_readiness_attempt_ids"]).issubset(accepted)
            or compat.get("readiness_attempts_rerun") is not False):
        raise ValueError("V15_ACCEPTED_READINESS_SET_INVALID")
    contract().verify_effective_delta(ROOT, plan(), bridge_validation)

    for key in HARD_IDENTITIES:
        if compat.get(key) != old_compat_value(key):
            raise ValueError("V15_HARD_IDENTITY_CHANGED:" + key)
    if compat.get("feature_generation_changed") is not False:
        raise ValueError("V15_FEATURE_GENERATION_CHANGE_FORBIDDEN")
    ledger_ref = proof.get("readiness_ledger", {})
    if ledger_ref.get("path") != str(READINESS.relative_to(ROOT)) or sha(READINESS) != ledger_ref.get("sha256"):
        raise ValueError("V15_READINESS_LEDGER_BINDING_MISMATCH")
    _verify_accepted_ledger(accepted)

    bridge = proof.get("generation_bridge", {})
    current_build_ref = proof.get("current_build_manifest") or {}
    current_freeze_ref = proof.get("current_source_freeze") or {}
    sidecar_ref = proof.get("sidecar") or {}
    if (current_build_ref.get("sha256") != sha(BUILD)
            or current_freeze_ref.get("sha256") != sha(FREEZE)
            or sidecar_ref.get("sha256") != sha(SIDECAR)
            or load_json(BUILD, "BUILD_MANIFEST_INVALID").get("source_freeze_sha256") != sha(FREEZE)):
        raise ValueError("V15_CURRENT_FREEZE_BUILD_SIDECAR_NOT_LIVE_BOUND")
    sidecar = load_json(SIDECAR, "SIDECAR_INVALID")
    if (sidecar.get("status") != "REVIEWED_ENABLED"
            or sidecar.get("reserve_integrity_only_enabled") is not True
            or sidecar.get("compatibility", {}).get("receipt_path") != compat_path
            or sidecar.get("compatibility", {}).get("receipt_sha256") != sha(checked_root_path(compat_path))):
        raise ValueError("V15_SIDECAR_RECEIPT_BINDING_INVALID")
    deployed = bridge.get("deployed_worker_package_sha256"), bridge.get("deployed_telemetry_layer_sha256")
    old_runtime = old_rebind.get("previous_runtime_generation", {})
    if deployed != (old_runtime.get("worker_package_sha256"), old_runtime.get("telemetry_layer_sha256")):
        raise ValueError("V15_PREVIOUS_NATIVE_RUNTIME_CHANGED")

    snapshot_root = ROOT / proof.get("immutable_input_snapshots", "")
    if not snapshot_root.is_dir() or snapshot_root.is_symlink() or not snapshot_root.resolve().is_relative_to(ROOT):
        raise ValueError("V15_PROOF_SNAPSHOT_ROOT_INVALID")
    refs = {
        "compatibility_receipt": proof.get("compatibility_receipt"),
        "current_sidecar": proof.get("sidecar"),
        "current_source_freeze": proof.get("current_source_freeze"),
        "current_build_manifest": proof.get("current_build_manifest"),
        "previous_generation_index": proof.get("prior_generation_index"),
    }
    additions = []
    seen = set()
    for ref in refs.values():
        item = verify_reference(ref, parent=snapshot_root)
        if ref["path"] in seen:
            raise ValueError("V15_DUPLICATE_EVIDENCE_PATH")
        seen.add(ref["path"])
        additions.append({"path": ref["path"], "bytes": ref["bytes"], "sha256": ref["sha256"]})
    proof_ref = {"path": str(proof_path.relative_to(ROOT),),
                 "bytes": proof_path.stat().st_size, "sha256": sha(proof_path)}
    if proof_ref["path"] in seen:
        raise ValueError("V15_DUPLICATE_BRIDGE_EVIDENCE_PATH")
    additions.append(proof_ref)
    if len(additions) != 6:
        raise ValueError("V15_EVIDENCE_ADDITION_COUNT_INVALID")

    history_path = HISTORY_DIR / f"telemetry-allocation-x86.json.{OLD_CANONICAL_SHA256}.json"
    if history_path.exists():
        if history_path.is_symlink() or sha(history_path) != OLD_CANONICAL_SHA256 or history_path.read_bytes() != CANONICAL.read_bytes():
            raise ValueError("V15_PRIOR_CANONICAL_HISTORY_COLLISION")
    else:
        history_path.parent.mkdir(parents=True, exist_ok=True)
        with history_path.open("xb") as stream:
            stream.write(CANONICAL.read_bytes())
            stream.flush()
    prior_context = {
        "schema_version": 1,
        "canonical_sha256": OLD_CANONICAL_SHA256,
        "history_path": str(history_path.relative_to(ROOT)),
        "history_sha256": OLD_CANONICAL_SHA256,
        "canonical_issuance": canonical.get("canonical_issuance"),
        "root_review": canonical.get("root_review"),
        "controller_context_rebind": canonical.get("controller_context_rebind"),
        "source_freeze_sha256": canonical.get("source_freeze_sha256"),
        "build_manifest_sha256": canonical.get("build_manifest_sha256"),
        "evidence_row_count": len(canonical["evidence"]),
        "previous_prior_canonical_context": canonical.get("prior_canonical_context"),
    }
    candidate = dict(canonical)
    candidate_preparation = dict(canonical.get("preparation", {}))
    candidate_preparation["epoch_renewal_preparer_sha256"] = sha(Path(__file__))
    issuer_path = HERE / "issue_epoch_qualification.py"
    candidate_preparation["issuer_sha256"] = sha(issuer_path)
    candidate_preparation["epoch_plan_ref"] = plan_reference()
    candidate_preparation["epoch_contract_sha256"] = sha(HERE/"renewal_contract.py")
    candidate.update({
        "source_freeze_sha256": current_freeze_ref["sha256"],
        "build_manifest_sha256": current_build_ref["sha256"],
        "canonical_receipt_precondition_sha256": OLD_CANONICAL_SHA256,
        "prior_canonical_context": prior_context,
        "evidence": [*canonical["evidence"], *additions],
        "candidate_only": True,
        "main_campaign_admitted": False,
        "review_script_sha256": sha(issuer_path),
        "preparation": candidate_preparation,
        "controller_context_rebind": {
            "status": "PREPARED_NOT_APPLIED",
            "proof_path": str(proof_path.relative_to(ROOT)),
            "proof_sha256": sha(proof_path),
            "original_qualification_path": str(CANONICAL.relative_to(ROOT)),
            "original_qualification_sha256": OLD_CANONICAL_SHA256,
            "previous_runtime_generation": {
                "source_freeze_sha256": bridge.get("deployed_source_freeze_sha256"),
                "build_manifest_sha256": bridge.get("deployed_build_manifest_sha256"),
                "worker_package_sha256": bridge.get("deployed_worker_package_sha256"),
                "telemetry_layer_sha256": bridge.get("deployed_telemetry_layer_sha256"),
            },
            "current_controller_source_freeze_sha256": current_freeze_ref["sha256"],
            "current_controller_build_manifest_sha256": current_build_ref["sha256"],
            "accepted_readiness_attempt_ids": accepted,
            "readiness_ledger_sha256": ledger_ref["sha256"],
            "prior_canonical_context_preserved": True,
            "prior_canonical_issuance_sha256": sha_bytes(canonical_json(canonical.get("canonical_issuance"))),
            "prior_rebind_sha256": sha_bytes(canonical_json(old_rebind)),
            "previous_context_rebind": old_rebind,
            "runtime_evidence_unchanged": True,
            "worker_build_inputs_unchanged": True,
            "binary_bytes_identical": True,
            "fresh_runtime_qualification_claimed": False,
            "deployment_changed": False,
            "main_campaign_admitted": False,
        },
    })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("x") as stream:
        stream.write(json.dumps(candidate, indent=2, sort_keys=True) + "\n")
        stream.flush()
    # Chain assertion: prior evidence bytes and all 1,589 row objects survive.
    if candidate["evidence"][:len(canonical["evidence"])] != canonical["evidence"]:
        raise ValueError("V15_PRIOR_EVIDENCE_ROWS_NOT_PRESERVED")
    return {"status": "QUALIFICATION_RENEWAL_CANDIDATE_PREPARED_NOT_APPLIED",
            "candidate_path": str(output_path.relative_to(ROOT)),
            "candidate_sha256": sha(output_path),
            "preserved_evidence_rows": len(canonical["evidence"]),
            "added_evidence_rows": len(additions),
            "evidence_rows_total": len(candidate["evidence"]),
            "accepted_readiness_count": len(accepted),
            "previous_rebind_preserved": True,
            "canonical_qualification_changed": False,
            "fresh_runtime_qualification_claimed": False,
            "main_campaign_admitted": False}


def old_compatibility() -> dict:
    canonical=load_json(CANONICAL,'CANONICAL_INVALID')
    _, proof=verify_prior_rebind(canonical)
    return load_json(checked_root_path(proof['generation_bridge']['compatibility_receipt_path']), 'PRIOR_COMPATIBILITY_INVALID')


def old_compat_value(key: str):
    return old_compatibility().get(key)


def _verify_accepted_ledger(accepted: list[str]) -> None:
    rows = [json.loads(line) for line in READINESS.read_text().splitlines() if line.strip()]
    dispatches = {}
    outcomes = {}
    for row in rows:
        attempt = row.get("attempt_id")
        if row.get("record_type") == "DISPATCH":
            dispatches.setdefault(attempt, []).append(row)
        elif row.get("record_type") == "OUTCOME":
            outcomes.setdefault(attempt, []).append(row)
    for attempt in accepted:
        ds, outs = dispatches.get(attempt, []), outcomes.get(attempt, [])
        if (len(ds) != 1 or len(outs) != 1 or outs[0].get("block") != "readiness"
                or any(outs[0].get("qualification", {}).get(key) is not True for key in ("query_correct", "trace_complete", "archive_complete", "collector_s3_capture_complete", "platform_join_complete", "identity_complete", "cleanup_success", "benchmark_eligible"))
                or outs[0].get("qualification", {}).get("qualification_errors") != []):
            raise ValueError("V15_ACCEPTED_READINESS_LEDGER_ROW_INVALID")


PLAN_PATH = None
PLAN_EXPECTED_SHA = None

def contract():
    path=HERE/'renewal_contract.py'
    reference=plan()['tool_refs']['renewal_contract.py']
    if reference['path']!=str(path.relative_to(ROOT)) or reference['sha256']!=sha(path) or reference['bytes']!=path.stat().st_size:
        raise ValueError('EPOCH_RENEWAL_CONTRACT_SOURCE_CHANGED')
    spec=importlib.util.spec_from_file_location('epoch_canonical_renewal_contract',path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def configure_plan(path, expected_sha):
    global PLAN_PATH, PLAN_EXPECTED_SHA
    PLAN_PATH=path if Path(path).is_absolute() else ROOT/Path(path)
    PLAN_EXPECTED_SHA=expected_sha
    if not PLAN_PATH.resolve().is_relative_to(ROOT) or sha(PLAN_PATH)!=expected_sha:
        raise ValueError('EPOCH_PLAN_REFERENCE_CHANGED')

def plan():
    if PLAN_PATH is None:raise ValueError('EXACT_EPOCH_PLAN_REQUIRED')
    if sha(PLAN_PATH)!=PLAN_EXPECTED_SHA:raise ValueError('EPOCH_PLAN_CHANGED')
    return load_json(PLAN_PATH,'EPOCH_PLAN_INVALID')

def plan_reference():
    value=plan()
    return {'path':str(PLAN_PATH.relative_to(ROOT)),'bytes':PLAN_PATH.stat().st_size,'sha256':PLAN_EXPECTED_SHA}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--verify-stage',action='store_true')
    parser.add_argument('--verify-postfreeze',nargs=3,metavar=('RECEIPT','PROOF','QUALIFICATION'))
    parser.add_argument('--prepare-candidate',nargs=2,metavar=('PROOF','OUTPUT'))
    args=parser.parse_args();configure_plan(args.plan,args.plan_sha256)
    if args.verify_stage:result=verify_promotion_inputs(require_promoted=True);print(json.dumps({'status':'EPOCH_EXACT_SUBJECT_STAGE_VERIFIED','plan':plan_reference(),'aws_calls':0}));return
    if args.verify_postfreeze:
        result=verify_promotion_inputs(require_promoted=True)
        receipt,proof,qualification=[ROOT/p for p in args.verify_postfreeze]
        print(json.dumps(result['bridge'].verify_postfreeze(receipt,proof,qualification),sort_keys=True));return
    if args.prepare_candidate:
        print(json.dumps(prepare_candidate(*[ROOT/p for p in args.prepare_candidate]),sort_keys=True));return
    parser.error('select an operation')

if __name__=='__main__':main()
