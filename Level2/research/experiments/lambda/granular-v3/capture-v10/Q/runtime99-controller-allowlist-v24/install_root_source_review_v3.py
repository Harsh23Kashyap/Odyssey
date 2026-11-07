"""Install the root-reviewed V24 source candidate/review after pinned local checks.

This is a preparation/source-review installation only. Strict qualification is
performed by the ordinary installed gate after these exact files are present.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MANIFEST_PATH = "Q/runtime99-controller-allowlist-v24/postfreeze-inputs-v3.json"
PROPOSAL_PATH = "Q/runtime99-controller-allowlist-v24/source-transition-candidate-v2-proposed-v1.json"
BUILD_PATH = "Q/runtime99-controller-allowlist-v24/postfreeze-build-candidate-v1.json"
PREFLIGHT_DERIVATION_PATH = "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3-derivation.json"
PARENT_BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
PARENT_BUILD_PATH = f"evidence/build/history/manifest.json.{PARENT_BUILD_SHA}.json"
DESTINATION = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2"
MAX_MANIFEST = 2 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
MAX_FREEZE = 32 * 1024 * 1024


class Refusal(RuntimeError):
    pass


def need(condition: bool, code: str) -> None:
    if not condition:
        raise Refusal(code)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_json(raw: bytes, code: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise Refusal(code) from None
    need(isinstance(value, dict), code)
    return value


def _safe_path(root: Path, rel: str) -> Path:
    need(isinstance(rel, str) and rel and not rel.startswith("/"), "REF_PATH")
    p = Path(rel)
    need(".." not in p.parts and "\\" not in rel, "REF_PATH_TRAVERSAL")
    full = root / p
    need(full.resolve(strict=True).is_relative_to(root.resolve(strict=True)), "REF_PATH_ESCAPE")
    return full


def read_ref(root: Path, ref: dict[str, Any], limit: int = MAX_JSON) -> tuple[dict[str, Any], bytes]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    need(type(ref["bytes"]) is int and 0 < ref["bytes"] <= limit, "REF_BYTES")
    need(isinstance(ref["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]), "REF_SHA")
    p = _safe_path(root, ref["path"])
    need(not p.is_symlink() and p.is_file(), "REF_FILE_TYPE")
    raw = p.read_bytes()
    actual = {"path": ref["path"], "bytes": len(raw), "sha256": digest(raw)}
    need(actual == ref, "REF_CONTENT_MISMATCH:" + ref["path"])
    return actual, raw


def make_ref(root: Path, rel: str) -> dict[str, Any]:
    p = _safe_path(root, rel)
    raw = p.read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": digest(raw)}


def _json_ref(root: Path, rel: str, limit: int = MAX_JSON) -> tuple[dict[str, Any], dict[str, Any]]:
    ref = make_ref(root, rel)
    actual, raw = read_ref(root, ref, limit)
    return actual, load_json(raw, "JSON_INVALID:" + rel)


def validate_manifest_envelope(manifest: dict[str, Any]) -> None:
    need(manifest.get("schema") == "runtime99-v24-postfreeze-packet-input-v2"
         and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_V24_POSTFREEZE_PACKET_INPUTS_V2"
         and manifest.get("reviewed_by") == "root", "MANIFEST_REVIEW_STATE")
    need(all(manifest.get(k) is False for k in
             ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked")),
         "MANIFEST_AUTHORITY_FLAGS")
    need(manifest.get("reserve_opened", False) is False, "MANIFEST_RESERVE_FLAG")
    need("campaign_source_ref" in manifest and "public_gate_refs" in manifest
         and "preflight_ref" in manifest and "preflight_derivation_ref" in manifest
         and "staged_manifest_ref" in manifest and "source_contract_ref" in manifest
         and "successor_freeze_ref" in manifest and "runtime_continuity" in manifest
         and "packet_helper_ref" in manifest,
         "MANIFEST_REQUIRED_BINDINGS")
    need(manifest.get("campaign_id") == "lambda-granular-v3-capture-r10", "MANIFEST_CAMPAIGN")


def validate_candidate_build(candidate: dict[str, Any], build: dict[str, Any],
                             freeze_ref: dict[str, Any], build_ref: dict[str, Any],
                             contract: dict[str, Any], parent: dict[str, Any], gate: Any) -> None:
    need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v2"
         and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION",
         "CANDIDATE_SCHEMA_STATUS")
    need(candidate.get("campaign_admission") is False
         and candidate.get("deployment_authorized") is False
         and candidate.get("scientific_qualification_reuse") is False,
         "CANDIDATE_AUTHORITY_FLAGS")
    need(candidate.get("successor_freeze_ref") == freeze_ref
         and candidate.get("successor_build_ref") == build_ref,
         "CANDIDATE_SUCCESSOR_REFS")
    need(candidate.get("source_patch_paths") == contract.get("source_patch_paths")
         and candidate.get("source_patch_map") == contract.get("source_patch_map")
         and candidate.get("source_patch_paths") == sorted(gate.RUNTIME99_PATCH_ALLOWLIST),
         "CANDIDATE_PATCH_SCOPE")
    need(candidate.get("runtime_parent") == contract.get("parent_runtime")
         and candidate.get("controller_source_parent") == contract.get("controller_source_parent"),
         "CANDIDATE_PARENT_BINDING")
    need(build.get("source_freeze_sha256") == freeze_ref["sha256"], "BUILD_FREEZE_BINDING")
    expected = dict(parent)
    expected["source_freeze_sha256"] = freeze_ref["sha256"]
    expected["previous_build_manifest_sha256"] = PARENT_BUILD_SHA
    expected["controller_transition"] = {"authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
                                           "parent_build_sha256": PARENT_BUILD_SHA}
    need(build == expected, "BUILD_NOT_EXACT_PARENT_REKEY")


def validate_inputs(root: Path, manifest_sha: str, proposal_sha: str, build_sha: str,
                    gate: Any, campaign: Any) -> dict[str, Any]:
    """Validate all immutable inputs and return the refs to recheck under lock."""
    need(re.fullmatch(r"[0-9a-f]{64}", manifest_sha) is not None, "MANIFEST_PIN_FORMAT")
    need(re.fullmatch(r"[0-9a-f]{64}", proposal_sha) is not None, "CANDIDATE_PIN_FORMAT")
    need(re.fullmatch(r"[0-9a-f]{64}", build_sha) is not None, "BUILD_PIN_FORMAT")

    mref, manifest = _json_ref(root, MANIFEST_PATH, MAX_MANIFEST)
    need(mref["sha256"] == manifest_sha, "MANIFEST_PIN_MISMATCH")
    validate_manifest_envelope(manifest)

    refs: dict[str, dict[str, Any]] = {"manifest": mref}
    campaign_ref, _ = read_ref(root, manifest.get("campaign_source_ref", {}), MAX_JSON)
    need(campaign_ref["path"] == "python/campaign.py", "CAMPAIGN_SOURCE_PATH")
    refs["campaign_source"] = campaign_ref
    helper_ref, _ = read_ref(root, manifest.get("packet_helper_ref", {}), MAX_JSON)
    need(helper_ref["path"] == "Q/runtime99-controller-allowlist-v24/prepare_v24_packet_v4.py",
         "PACKET_HELPER_PATH")
    refs["packet_helper"] = helper_ref

    contract_ref, contract_raw = read_ref(root, manifest.get("source_contract_ref", {}), MAX_JSON)
    contract = load_json(contract_raw, "SOURCE_CONTRACT_JSON")
    need(contract.get("schema") == "runtime99-v8-controller-source-contract-v1"
         and contract.get("status") == "CUMULATIVE_25_PARENT99_SOURCE_SCOPE_STAGED_NOT_INSTALLED",
         "SOURCE_CONTRACT_STATE")
    need(contract.get("campaign_admission") is False
         and contract.get("deployment_authorized") is False
         and contract.get("native_requalification_claimed") is False,
         "SOURCE_CONTRACT_AUTHORITY_FLAGS")
    refs["source_contract"] = contract_ref
    for field in ("v8_candidate_ref", "v8_root_review_ref", "v23_stage_manifest_ref", "v23_preflight_metadata_ref"):
        c_ref, _ = read_ref(root, contract.get(field, {}), MAX_JSON)
        refs["contract:" + field] = c_ref

    preflight_ref, preflight_raw = read_ref(root, manifest.get("preflight_ref", {}), MAX_JSON)
    bare_preflight = load_json(preflight_raw, "PREFLIGHT_JSON")
    need(bare_preflight.get("status") == "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
         and bare_preflight.get("campaign_admission") is False
         and bare_preflight.get("deployment_authorized") is False
         and bare_preflight.get("query_invoked", False) is False,
         "PREFLIGHT_STATE")
    refs["preflight"] = preflight_ref
    derivation_ref, derivation_raw = read_ref(root, manifest.get("preflight_derivation_ref", {}), MAX_JSON)
    derivation = load_json(derivation_raw, "PREFLIGHT_DERIVATION_JSON")
    need(derivation_ref["path"] == PREFLIGHT_DERIVATION_PATH
         and derivation.get("schema") == "runtime99-prefreeze-result-manifest-ref-rebind-v1"
         and derivation.get("status") == "SAVED_ROOT_PREFLIGHT_REBOUND_TO_MAP_ONLY_REFRESHED_MANIFEST_NOT_REEXECUTED",
         "PREFLIGHT_DERIVATION_STATE")
    need(derivation.get("campaign_admission") is False
         and derivation.get("deployment_authorized") is False
         and derivation.get("dispatch_authorized") is False
         and derivation.get("query_invoked") is False
         and derivation.get("new_native_qualification_claimed") is False,
         "PREFLIGHT_DERIVATION_AUTHORITY_FLAGS")
    refs["preflight_derivation"] = derivation_ref

    staged_ref, staged_raw = read_ref(root, manifest.get("staged_manifest_ref", {}), MAX_JSON)
    staged = load_json(staged_raw, "STAGED_MANIFEST_JSON")
    need(staged.get("schema") == "runtime99-v8-composite-source-staged-manifest-v1"
         and staged.get("status") == "RUNTIME99_V8_COMPOSITE_SOURCE_CANDIDATE_PENDING_REVIEW"
         and staged.get("campaign_admission") is False
         and staged.get("deployment_authorized") is False
         and staged.get("native_requalification_claimed") is False,
         "STAGED_MANIFEST_STATE")
    refs["staged_manifest"] = staged_ref
    need(bare_preflight.get("staged_manifest_ref") == staged_ref
         and bare_preflight.get("source_patch_map") == staged.get("source_patch_map")
         and bare_preflight.get("source_patch_paths") == staged.get("source_patch_paths")
         and derivation.get("refreshed_staged_manifest_ref") == staged_ref
         and derivation.get("preflight_result_ref") == preflight_ref
         and derivation.get("source_contract_ref") == contract_ref,
         "PREFLIGHT_DERIVATION_BINDING")
    need(derivation.get("manifest_v1_v2_changed_fields") == ["source_patch_map"]
         and derivation.get("changed_saved_result_fields") == ["staged_manifest_ref"]
         and derivation.get("source_patch_count") == 25
         and derivation.get("saved_source_patch_map") == staged.get("source_patch_map")
         and derivation.get("saved_source_patch_paths") == staged.get("source_patch_paths")
         and derivation.get("source_rows") == [
             {"path": row.get("path"), "bytes": row.get("staged_bytes"),
              "sha256": row.get("staged_sha256"), "mode": row.get("staged_mode")}
             for row in staged.get("files", [])],
         "PREFLIGHT_DERIVATION_SOURCE_ROWS")
    for field in ("old_staged_manifest_ref", "saved_wrapper_ref", "saved_gate_source_ref"):
        extra_ref, _ = read_ref(root, derivation.get(field, {}), MAX_JSON)
        refs["preflight_derivation:" + field] = extra_ref

    freeze_ref, freeze_raw = read_ref(root, manifest.get("successor_freeze_ref", {}), MAX_FREEZE)
    need(freeze_ref["path"] == "evidence/source/freeze.json", "SUCCESSOR_FREEZE_PATH")
    refs["successor_freeze"] = freeze_ref

    # Reconfirm the two public gates and their terminal receipts using ordinary
    # campaign checks, then pin every byte for the under-lock recheck.
    public = manifest.get("public_gate_refs")
    need(isinstance(public, dict) and set(public) == {"freeze-source", "verify-local"}, "PUBLIC_GATE_KEYS")
    for name in ("freeze-source", "verify-local"):
        gate_info = public[name]
        need(isinstance(gate_info, dict) and set(gate_info) == {"gate_ref", "terminal_ref"}, "PUBLIC_GATE_SHAPE")
        gate_ref, _ = read_ref(root, gate_info["gate_ref"], MAX_JSON)
        terminal_ref, _ = read_ref(root, gate_info["terminal_ref"], MAX_JSON)
        need(gate_ref["path"] == f"evidence/gates/{name}.json"
             and terminal_ref["path"].startswith("evidence/actions/")
             and terminal_ref["path"].endswith("/terminal.json"), "PUBLIC_GATE_REF_PATHS:" + name)
        need(campaign.gate_is_current(root, name), "PUBLIC_GATE_NOT_CURRENT:" + name)
        current = campaign.require_gate(root, name)
        need(current.get("receipt_path") == terminal_ref["path"], "PUBLIC_GATE_TERMINAL_PATH:" + name)
        refs["gate:" + name] = gate_ref
        refs["terminal:" + name] = terminal_ref

    continuity = manifest.get("runtime_continuity")
    need(isinstance(continuity, dict)
         and set(continuity) == {"contract_ref", "verifier_ref", "result_ref"}, "CONTINUITY_KEYS")
    continuity_contract = None
    continuity_result = None
    for key in ("contract_ref", "verifier_ref", "result_ref"):
        c_ref, c_raw = read_ref(root, continuity[key], MAX_JSON)
        if key == "contract_ref":
            c_obj = load_json(c_raw, "CONTINUITY_JSON:" + key)
            need(c_obj.get("schema") == "readiness-runtime99-continuity-contract-v1"
                 and c_obj.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_PRESERVED_NOT_NEW_QUALIFICATION"
                 and c_obj.get("campaign_id") == "lambda-granular-v3-capture-r10"
                 and c_obj.get("parent_generation", {}).get("build_manifest_sha256") == PARENT_BUILD_SHA,
                 "CONTINUITY_CONTRACT_BINDING")
            continuity_contract = c_obj
        if key == "verifier_ref":
            need(c_ref["path"].endswith("runtime99_readiness_continuity.py"), "CONTINUITY_VERIFIER_PATH")
        if key == "result_ref":
            c_obj = load_json(c_raw, "CONTINUITY_JSON:" + key)
            need(c_obj.get("schema") == "readiness-runtime99-continuity-result-v1"
                 and c_obj.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION"
                 and c_obj.get("campaign_admission") is False
                 and c_obj.get("deployment_authorized") is False
                 and c_obj.get("query_invoked") is False
                 and c_obj.get("source_freeze_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
                 and c_obj.get("build_manifest_sha256") == PARENT_BUILD_SHA,
                 "CONTINUITY_RESULT_BINDING")
            continuity_result = c_obj
        refs["continuity:" + key] = c_ref
    need(continuity["contract_ref"]["path"].endswith("runtime99-continuity-v1/contract.json")
         and continuity["verifier_ref"]["path"].endswith("runtime99_readiness_continuity.py")
         and continuity["result_ref"]["path"].endswith("runtime99-continuity-v1/validation-result-v2.json"),
         "CONTINUITY_PATHS")

    proposal_ref, candidate = _json_ref(root, PROPOSAL_PATH, MAX_JSON)
    build_ref, build = _json_ref(root, BUILD_PATH, MAX_JSON)
    need(proposal_ref["sha256"] == proposal_sha, "CANDIDATE_PIN_MISMATCH")
    need(build_ref["sha256"] == build_sha, "BUILD_PIN_MISMATCH")
    proposal_raw = _safe_path(root, PROPOSAL_PATH).read_bytes()
    build_raw = _safe_path(root, BUILD_PATH).read_bytes()
    contract_ref2, _ = read_ref(root, candidate.get("source_contract_ref", {}), MAX_JSON)
    need(contract_ref2 == contract_ref == manifest["source_contract_ref"], "CANDIDATE_CONTRACT_REF")
    need(candidate.get("successor_freeze_ref") == freeze_ref
         and candidate.get("successor_build_ref") == build_ref, "CANDIDATE_SUCCESSOR_REFS")
    need(candidate.get("source_patch_paths") == contract.get("source_patch_paths")
         and candidate.get("source_patch_map") == contract.get("source_patch_map")
         and candidate.get("source_patch_paths") == sorted(gate.RUNTIME99_PATCH_ALLOWLIST),
         "CANDIDATE_PATCH_SCOPE")
    need(build.get("source_freeze_sha256") == freeze_ref["sha256"], "BUILD_FREEZE_BINDING")
    parent_ref, parent = _json_ref(root, PARENT_BUILD_PATH, MAX_JSON)
    need(parent_ref["sha256"] == PARENT_BUILD_SHA, "PARENT_BUILD_SHA")
    validate_candidate_build(candidate, build, freeze_ref, build_ref, contract, parent, gate)
    for field in ("bootstrap_sha256", "worker_package_sha256", "telemetry_layer_sha256", "native_artifacts"):
        if field in parent:
            need(build.get(field) == parent[field], "BUILD_PARENT_NATIVE_FIELD:" + field)
    refs.update({"candidate": proposal_ref, "build_candidate": build_ref, "parent_build": parent_ref})
    need(continuity_contract is not None and continuity_result is not None
         and continuity_contract.get("native_runtime", {}).get("worker_package_sha256") == parent.get("package_sha256")
         and continuity_contract.get("native_runtime", {}).get("telemetry_layer_sha256") == parent.get("telemetry_layer_sha256")
         and continuity_result.get("deployment_index_sha256") == continuity_contract.get("parent_generation", {}).get("deployment_index_sha256"),
         "CONTINUITY_NATIVE_PARENT_BINDING")
    need(candidate.get("runtime_continuity") == continuity
         and candidate.get("parent_refs") == {
             "build": continuity_contract["parent_refs"]["build_manifest"],
             "freeze": continuity_contract["parent_refs"]["source_freeze"],
             "index": continuity_contract["parent_refs"]["deployment_index"],
         }, "CANDIDATE_CONTINUITY_AND_PARENT_REFS")
    for label, ref_value in candidate["parent_refs"].items():
        parent_ref_body, parent_raw = read_ref(root, ref_value, MAX_FREEZE if label == "freeze" else MAX_JSON)
        refs["runtime_parent:" + label] = parent_ref_body
        if label == "index":
            parent_index = load_json(parent_raw, "PARENT_INDEX_JSON")
            expected_deployment = next((row for row in parent_index.get("functions", [])
                                        if row.get("memory_mb") == 10240), None)
            need(expected_deployment is not None
                 and candidate.get("parent_deployment_identity") == expected_deployment,
                 "CANDIDATE_PARENT_DEPLOYMENT")
    proof_refs = candidate.get("native_parent_proof_refs")
    need(isinstance(proof_refs, list) and proof_refs, "CANDIDATE_NATIVE_PROOF_REFS")
    for idx, proof_ref in enumerate(proof_refs):
        proof_actual, _ = read_ref(root, proof_ref, MAX_FREEZE)
        refs[f"native_parent_proof:{idx}"] = proof_actual
    need(contract.get("source_patch_map") == staged.get("source_patch_map")
         and contract.get("source_patch_paths") == staged.get("source_patch_paths"),
         "CONTRACT_STAGED_MAP")
    return {"refs": refs, "candidate": candidate, "build": build, "contract": contract,
            "manifest": manifest, "candidate_raw": proposal_raw, "build_raw": build_raw,
            "freeze_raw": freeze_raw}


def recheck_refs(root: Path, refs: dict[str, dict[str, Any]]) -> None:
    for label, expected in refs.items():
        actual = make_ref(root, expected["path"])
        need(actual == expected, "LOCK_TIME_REF_DRIFT:" + label)


def encoded(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def write_exclusive(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def run_install(root: Path, manifest_sha: str, proposal_sha: str, build_sha: str) -> dict[str, Any]:
    root = root.resolve(strict=True)
    sys.path.insert(0, str(root / "python"))
    import campaign
    import current_native_qualification_transition as gate

    validated = validate_inputs(root, manifest_sha, proposal_sha, build_sha, gate, campaign)
    candidate = validated["candidate"]
    proposal_raw = validated["candidate_raw"]
    build_ref = validated["refs"]["build_candidate"]
    candidate_target = root / DESTINATION / "source-transition-candidate-v2.json"
    review_target = root / DESTINATION / "source-transition-root-review-v2.json"
    candidate_ref = {**validated["refs"]["candidate"], "path": candidate_target.relative_to(root).as_posix()}
    review = {
        "schema": "native-readiness-epoch-source-review-v2",
        "status": "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2",
        "reviewed_by": "root",
        "reviewed_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "candidate_ref": candidate_ref,
        "authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
        "runtime_parent": candidate["runtime_parent"],
        "controller_source_parent": candidate["controller_source_parent"],
        "successor_freeze_ref": candidate["successor_freeze_ref"],
        "successor_build_ref": candidate["successor_build_ref"],
        "source_contract_ref": candidate["source_contract_ref"],
        "immutable_controller_source_parent_snapshots": gate.CONTROLLER_SOURCE_PARENT_HISTORY,
        "source_patch_paths": candidate["source_patch_paths"],
        "source_patch_map": candidate["source_patch_map"],
        "native_parent_proof_refs": candidate["native_parent_proof_refs"],
        "scientific_qualification_reuse": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "review_scope": "Exact cumulative controller/test source delta, preserved C0/38aa source bytes, and exact native2731 three-field build rekey; no native binary change or campaign admission.",
    }
    review_raw = encoded(review)

    out = root / "Q/runtime99-controller-allowlist-v24/root-source-review-install-v3"
    out.mkdir(exist_ok=False)
    write_exclusive(out / "STARTED.json", encoded({
        "utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "manifest_ref": validated["refs"]["manifest"],
        "candidate_proposal_ref": validated["refs"]["candidate"],
        "build_candidate_ref": build_ref,
        "canonical_candidate_path": candidate_ref["path"],
        "canonical_review_path": review_target.relative_to(root).as_posix(),
        "campaign_admission": False,
    }))
    write_exclusive(out / "root-review-v3.json", review_raw)
    with campaign.campaign_lock(root):
        recheck_refs(root, validated["refs"])
        campaign.require_verified_sources(root)
        for gate_name in ("freeze-source", "verify-local"):
            need(campaign.gate_is_current(root, gate_name), "LOCK_TIME_GATE_NOT_CURRENT:" + gate_name)
        recheck_refs(root, validated["refs"])
        need(not candidate_target.exists() and not review_target.exists(), "CANONICAL_SELECTOR_ALREADY_EXISTS")
        candidate_target.parent.mkdir(parents=True, exist_ok=True)
        write_exclusive(candidate_target, proposal_raw)
        write_exclusive(review_target, review_raw)
    result = {"status": "EXACT_V24_SOURCE_CANDIDATE_AND_ROOT_REVIEW_INSTALLED_PENDING_STRICT_VERIFICATION",
              "candidate_ref": make_ref(root, candidate_ref["path"]),
              "review_ref": make_ref(root, review_target.relative_to(root).as_posix()),
              "campaign_admission": False, "deployment_authorized": False, "query_invoked": False}
    write_exclusive(out / "result-v3.json", encoded(result))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--candidate-sha256", required=True)
    parser.add_argument("--build-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        result = run_install(CAP, args.input_manifest_sha256, args.candidate_sha256, args.build_sha256)
    except Exception as exc:
        print(json.dumps({"status": "REFUSED", "error": type(exc).__name__ + ":" + str(exc)[:300]}))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
