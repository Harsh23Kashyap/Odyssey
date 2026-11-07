#!/usr/bin/env python3
"""Prepare an isolated T112 role candidate; never install it or invoke Lambda.

Draft mode binds all 112 pre-invocation plans and references. Finalize mode is
deliberately unusable until a strict qualified W output role is supplied; it
then validates the pinned legacy/current T evidence and materializes the local
qualification from those source proofs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
STAGED_PYTHON = HERE / "staged" / "python"
WORKLOADS = "config/workloads.json"
PREINVOKE_CATALOG = "config/auxiliary-preinvoke-catalog.json"
LEGACY_CHAIN = {
    "verified_result": {"path": "evidence/qualification/local-t-wrapper-vm-v1/verified-result-r1.json", "sha256": "725785ff43133b8f0f236164f5ee6972f4a4ede8f71ca3104d9bb23921c0fcce"},
    "vm_preparation": {"path": "evidence/qualification/local-t-wrapper-vm-v1/guest-run-r1/preparation.json", "sha256": "08fca0c68dbcae7ec9464db58749ee3b6531deed23a1f2f177fb9d2a5bafcc4a"},
    "wrapper_preparation": {"path": "evidence/qualification/local-t-stream-wrapper-v3/prepared-r1/preparation.json", "sha256": "c5a0fb1f1900cb7f2f4dc2fb30e4fb77cf12ce5139a3d5805fc598718c8f791b"},
    "wrapper_build": {"path": "evidence/qualification/local-t-wrapper-build-v1/build-r1/result.json", "sha256": "09af9e8b035c1f0f88c14fb42ef908195b0fceeb318f46f681001d26c8513856"},
    "worker_source_freeze": {"path": "evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json", "sha256": "bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2"},
}
CURRENT_RAW_AUDIT = {
    "path": "Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json",
    "bytes": 31094,
    "sha256": "5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69",
}
CURRENT_CHAIN_REFS = {
    "contract": {"path": "Q/current-t01-bootstrap-witness-v7/contract-v7.json", "bytes": 13895, "sha256": "b6a4ffaaed5a3abe1e4442e4c6ae1a8fcc8e8b70bd9702986e4e3d2379b64812"},
    "request_plan": {"path": "Q/current-t01-bootstrap-witness-v7/request-plan-v7.json", "bytes": 8473, "sha256": "0c2006bdefd7bc32d6834c3ab2b1b3700bbfb42cb63767be62380330cb369123"},
    "witness": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/witness-v1.json", "bytes": 6431, "sha256": "8b11419a228b9f78e67859770b93badc8b686246560b8105a9a1fab64afbfcfd"},
    "terminal": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/terminal.json", "bytes": 282, "sha256": "15a6a2b68c1c64c622241fd3b85bb90f94412738db9efbfc5b556102cc837569"},
    "root_review": {"path": "Q/current-t01-bootstrap-witness-v7/root-review-v7.json", "bytes": 7806, "sha256": "bc368a2b3ab2429041cf63a40deca2dc2382b1632b5da06c2bbc777ee541fb8f"},
    "input_fetch_receipt": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/input-fetch.json", "bytes": 435, "sha256": "353009384b10074c61edced927af6f53bf0eaeda565a36d554ce25ec06b64591"},
    "image_fetch_receipt": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/image-fetch.json", "bytes": 519, "sha256": "ea1d919cfb9fbfda09da2eed372df78f9d0a0ff01ba46076cdc277cb0e53d822"},
    "overlay_fetch_receipt": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/overlay-fetch.json", "bytes": 569, "sha256": "a435efaa303da3c077e254489773f03b48aef799d30c744f05e11c80e20f2631"},
    "hosted_run_receipt": {"path": "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-bootstrap-witness-v7-42355289677/hosted-run-provenance.json", "bytes": 2676, "sha256": "fe7ca1bb703c35ee9b3de3489d98c1730c96d70bb325a91526a921af858eec5a"},
}
CURRENT_CHAIN_KEYS = {
    "contract", "request_plan", "witness", "terminal", "root_review",
    "input_fetch_receipt", "image_fetch_receipt", "overlay_fetch_receipt",
    "hosted_run_receipt",
}
CLAIMS = {
    "bounded_digest_witness": True,
    "local_t_fixture_witness": True,
    "aws_t_tested": False,
    "aws_w_tested": False,
    "current_w_t01_bootstrap_witness": True,
}
STAGED_MODULE_SHA256 = {
    "auxiliary_roles": "27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d",
    "t_witness": "278946f33cafa41126046a06ac44c13fe1632ba16bf71547440f53298c4e65da",
}


def need(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_file(root: Path, ref: dict, *, exact_fields: set[str] | None = None) -> Path:
    need(isinstance(ref, dict), "REFERENCE_OBJECT_REQUIRED")
    if exact_fields is not None:
        need(set(ref) == exact_fields, "REFERENCE_FIELDS_INVALID")
    rel = Path(ref.get("path", ""))
    need(bool(ref.get("path")) and not rel.is_absolute() and ".." not in rel.parts,
         "REFERENCE_PATH_INVALID")
    need(not any("reserve" in part.lower() or "confirmation" in part.lower() for part in rel.parts),
         "REFERENCE_SCOPE_FORBIDDEN")
    current = root
    for part in rel.parts:
        current = current / part
        need(not current.is_symlink(), "REFERENCE_SYMLINK_FORBIDDEN")
    need(current.is_file(), "REFERENCE_FILE_MISSING")
    raw = current.read_bytes()
    if "sha256" in ref:
        need(sha_bytes(raw) == ref["sha256"], "REFERENCE_SHA256_MISMATCH")
    if "bytes" in ref:
        need(len(raw) == ref["bytes"], "REFERENCE_LENGTH_MISMATCH")
    return current


def ref_for(root: Path, path: str) -> dict:
    p = safe_file(root, {"path": path})
    raw = p.read_bytes()
    return {"path": path, "bytes": len(raw), "sha256": sha_bytes(raw)}


def load_pinned_staged_module(name: str):
    """Load only the reviewed Q copy; reject cached canonical or changed modules."""
    need(name in STAGED_MODULE_SHA256, "UNPINNED_STAGED_MODULE")
    target = STAGED_PYTHON / f"{name}.py"
    need(not target.is_symlink() and target.is_file(), "STAGED_MODULE_PATH_INVALID")
    target = target.resolve(strict=True)
    need(target.parent == STAGED_PYTHON.resolve(strict=True), "STAGED_MODULE_ORIGIN_INVALID")
    raw = target.read_bytes()
    need(sha_bytes(raw) == STAGED_MODULE_SHA256[name],
         "STAGED_MODULE_SHA256_MISMATCH")
    cached = sys.modules.get(name)
    if cached is not None:
        origin = getattr(cached, "__file__", None)
        need(isinstance(origin, str) and Path(origin).resolve() == target,
             "STAGED_MODULE_CACHED_ORIGIN_MISMATCH")
        need(sha_bytes(Path(origin).read_bytes()) == STAGED_MODULE_SHA256[name],
             "STAGED_MODULE_CACHED_BYTES_MISMATCH")
    module = types.ModuleType(name)
    module.__file__ = str(target)
    module.__package__ = ""
    module.__cached__ = None
    sys.modules[name] = module
    try:
        exec(compile(raw, str(target), "exec"), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    origin = getattr(module, "__file__", None)
    need(isinstance(origin, str) and Path(origin).resolve() == target,
         "STAGED_MODULE_LOADED_ORIGIN_MISMATCH")
    need(sha_bytes(Path(origin).read_bytes()) == STAGED_MODULE_SHA256[name],
         "STAGED_MODULE_LOADED_BYTES_MISMATCH")
    return module


def build_rows(root: Path) -> tuple[dict, dict, list[dict]]:
    workloads = json.loads(safe_file(root, {"path": WORKLOADS}).read_bytes())
    catalog = json.loads(safe_file(root, {"path": PREINVOKE_CATALOG}).read_bytes())
    cells = workloads.get("operator_cells")
    templates = {row["template_id"]: row for row in workloads.get("operator_templates", [])}
    snapshots = catalog.get("cells", {})
    need(isinstance(cells, list) and len(cells) == 112, "T112_WORKLOAD_SCOPE_REQUIRED")
    need(set(c["memory_mb"] for c in cells) == {1769, 10240}, "T112_MEMORY_SCOPE_REQUIRED")
    need(len(templates) == 14 and len(snapshots) == 124, "T112_CATALOG_SCOPE_CHANGED")
    rows = []
    seen: set[str] = set()
    for cell in sorted(cells, key=lambda item: item["cell_id"]):
        cell_id = cell["cell_id"]
        need(cell_id not in seen, "T112_DUPLICATE_CELL")
        seen.add(cell_id)
        template = templates[cell["template_id"]]
        need(template.get("sink") == "streaming_validate", "T112_TEMPLATE_SINK_CHANGED")
        snapshot = snapshots.get(cell_id, {}).get("snapshot")
        need(isinstance(snapshot, dict) and snapshot.get("cell_id") == cell_id,
             "T112_PREINVOKE_SNAPSHOT_MISSING")
        plan_ref = {k: snapshot[k] for k in ("path", "sha256")}
        safe_file(root, plan_ref)
        reference_path = f"evidence/references/auxiliary/{cell['template_id']}-SF{cell['scale_factor']}.json"
        reference = ref_for(root, reference_path)
        rows.append({
            "cell_id": cell_id,
            "cell": cell,
            "template": template,
            "preinvoke_plan": plan_ref,
            "reference": {"path": reference["path"], "sha256": reference["sha256"]},
        })
    need(len(seen) == 112, "T112_CELL_COVERAGE_INVALID")
    return workloads, catalog, rows


def draft(root: Path) -> dict:
    workloads, catalog, rows = build_rows(root)
    return {
        "schema": "current-t112-role-materializer-draft-v1",
        "status": "AWAITING_STRICT_QUALIFIED_CURRENT_W_ROLE",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "schema_version": 1,
        "workloads_ref": ref_for(root, WORKLOADS),
        "preinvoke_catalog_ref": ref_for(root, PREINVOKE_CATALOG),
        "workloads_sha256": sha_bytes(safe_file(root, {"path": WORKLOADS}).read_bytes()),
        "operator_cells": len(rows),
        "operator_templates": len(workloads["operator_templates"]),
        "preinvoke_catalog_cells": len(catalog["cells"]),
        "cells": rows,
        "legacy_synthetic_witness_refs": LEGACY_CHAIN,
        "current_w_t01_bootstrap_chain": CURRENT_CHAIN_REFS,
        "current_w_t01_raw_audit": CURRENT_RAW_AUDIT,
        "qualified_w_role_ref": None,
        "qualification_ref": None,
        "qualification_not_issued": True,
        "preexecution_plans_only": True,
        "t112_executions": 0,
        "lambda_invoked": False,
        "campaign_admission": False,
        "role_installed": False,
    }


def derive_main_identity(root: Path, config: dict) -> dict:
    sys.path.insert(0, str(root / "python"))
    import controller
    from deployment_generation import load_generation_index
    worker = controller.build_artifact_path(root, "worker_package_path", "worker.zip")
    layer = None if controller.platform_capture_mode(config) in (
        "cloudwatch_only", "telemetry_api_internal") else controller.build_artifact_path(
            root, "telemetry_layer_path", "telemetry-layer.zip")
    generation, _ = controller.resolve_operation_generation(root, config, worker, layer,
                                                             purpose="auxiliary")
    index = load_generation_index(generation, config)
    identity = {
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "telemetry_layer_arn": (index.get("telemetry_layer") or {}).get("arn"),
    }
    need(identity["source_freeze_sha256"] and identity["build_manifest_sha256"] and
         identity["worker_package_sha256"] and identity["telemetry_layer_sha256"] and
         identity["telemetry_layer_arn"], "CURRENT_MAIN_IDENTITY_INCOMPLETE")
    return identity


def finalize(root: Path, w_role_ref: dict, destination_rel: str) -> dict:
    """Validate real current W and pinned T evidence; return uninstalled T manifest/receipt."""
    need(w_role_ref is not None, "STRICT_QUALIFIED_W_ROLE_REQUIRED")
    safe_file(root, w_role_ref, exact_fields={"path", "sha256"})
    config = json.loads(safe_file(root, {"path": "config/campaign.json"}).read_bytes())
    main_identity = derive_main_identity(root, config)
    sys.path.insert(0, str(root / "python"))
    from worker_roles import load_output_role
    output_role = load_output_role(root, config, Path(w_role_ref["path"]), main_identity=main_identity)
    need(set(output_role["functions"]) == {1769, 10240}, "CURRENT_W_BOTH_VERSIONS_REQUIRED")
    for memory, function in output_role["functions"].items():
        need(str(function.get("version", "")).isdigit() and int(function["version"]) >= 1,
             "CURRENT_W_VERSION_READBACK_REQUIRED")
        need(function.get("configuration", {}).get("FunctionName") == function.get("function_name"),
             "CURRENT_W_CONFIGURATION_READBACK_REQUIRED")
    workloads, _, rows = build_rows(root)
    shared = {key: output_role["manifest"][key] for key in (
        "source_freeze_sha256", "build_manifest_sha256", "package_sha256", "telemetry_layer_sha256")}

    # Run the exact staged T witness validator and loader from adjacent Q copies.
    auxiliary_roles = load_pinned_staged_module("auxiliary_roles")
    t_witness = load_pinned_staged_module("t_witness")
    qualification = {
        "status": "PASSED_LOCAL_AUXILIARY_PREQUALIFICATION",
        "scope": "LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY",
        "shared_worker_identity": shared,
        "bootstrap_helper_memory_qualified": False,
        "claims": CLAIMS,
        "local_t_witness_chain": LEGACY_CHAIN,
        "current_w_t01_bootstrap_chain": CURRENT_CHAIN_REFS,
        "current_w_t01_raw_audit": CURRENT_RAW_AUDIT,
    }
    witness_refs = auxiliary_roles.t_witness_artifact_refs(qualification)
    validated_refs = t_witness.validate(root, qualification, shared, auxiliary_roles.bound)
    qualification["evidence"] = [
        {"path": ref["path"], "sha256": ref["sha256"]}
        for ref in validated_refs
    ]
    qualification_raw = json.dumps(qualification, sort_keys=True, indent=2).encode() + b"\n"
    role_manifest = {
        "schema_version": 1,
        "status": "QUALIFIED_AUXILIARY_T_ROLE",
        "role": "auxiliary_t",
        "main_identity": main_identity,
        "output_role_manifest_sha256": output_role["manifest_sha256"],
        "shared_worker_identity": shared,
        "scope": {"kind": "exact_operator_cells", "cells": sorted(r["cell_id"] for r in rows)},
        "workloads_sha256": sha_bytes(safe_file(root, {"path": WORKLOADS}).read_bytes()),
        "qualification": {"path": destination_rel + "/qualification.json",
                           "sha256": sha_bytes(qualification_raw)},
        "cells": rows,
    }
    # Validate the exact canonical schema before any persistent output. The
    # ephemeral validation manifest lives under this Q candidate directory.
    temp_parent = root / "Q/current-t-role-materializer-v1/.validation"
    temp_parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="t-role-", dir=temp_parent) as tmp:
            tmp_path = Path(tmp)
            rel = tmp_path.relative_to(root).as_posix() + "/auxiliary-t-role.json"
            validation_manifest = dict(role_manifest)
            validation_manifest["qualification"] = {
                "path": tmp_path.relative_to(root).as_posix() + "/qualification.json",
                "sha256": sha_bytes(qualification_raw),
            }
            validation_raw = json.dumps(validation_manifest, sort_keys=True, indent=2).encode() + b"\n"
            (tmp_path / "auxiliary-t-role.json").write_bytes(validation_raw)
            (tmp_path / "qualification.json").write_bytes(qualification_raw)
            role_ref = {"path": rel, "sha256": sha_bytes(validation_raw)}
            loaded = auxiliary_roles.load_t_role(root, role_ref, workloads, main_identity, output_role)
            final_manifest_raw = json.dumps(role_manifest, sort_keys=True, indent=2).encode() + b"\n"
            return {
                "schema": "current-t112-role-materializer-result-v1",
                "status": "STAGED_T_ROLE_CANDIDATE_VALIDATED_NOT_INSTALLED",
                "campaign_id": config.get("campaign_id"),
                "main_identity": main_identity,
                "qualified_w_role_ref": w_role_ref,
                "qualified_w_role_sha256": output_role["manifest_sha256"],
                "proposed_t_role_manifest": role_manifest,
                "qualification_receipt": qualification,
                "qualification_receipt_sha256": sha_bytes(qualification_raw),
                "validated_role_manifest_sha256": sha_bytes(final_manifest_raw),
                "validated_witness_refs": loaded["witness_refs"],
                "bound_preexecution_cells": len(loaded["cells"]),
                "t112_executions": 0,
                "lambda_invoked": False,
                "campaign_admission": False,
                "deployment_authorized": False,
                "role_installed": False,
            }
    finally:
        try:
            temp_parent.rmdir()
        except OSError:
            pass


def write_new_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=CAP)
    parser.add_argument("--draft", action="store_true", help="validate and print pre-execution bindings")
    parser.add_argument("--draft-output", type=Path, help="optional fresh file beneath this Q candidate")
    parser.add_argument("--w-role-ref", help="relative path to strict qualified W role manifest")
    parser.add_argument("--w-role-sha256")
    parser.add_argument("--destination", type=Path, help="new isolated directory under this Q candidate")
    args = parser.parse_args()
    root = args.root.resolve()
    need(root == CAP.resolve(), "CAP_ROOT_PIN_MISMATCH")
    if args.draft:
        document = draft(root)
        raw = json.dumps(document, sort_keys=True, indent=2).encode() + b"\n"
        if args.draft_output is not None:
            need(not args.draft_output.is_absolute(), "DRAFT_OUTPUT_MUST_BE_RELATIVE")
            out = root / args.draft_output
            need(out.resolve().is_relative_to(HERE.resolve()) and not out.exists(),
                 "FRESH_Q_ONLY_DRAFT_OUTPUT_REQUIRED")
            write_new_file(out, raw)
        print(raw.decode(), end="")
        return 0
    if not all((args.w_role_ref, args.w_role_sha256)):
        raise ValueError("STRICT_QUALIFIED_W_ROLE_REQUIRED")
    need(args.destination is not None and not args.destination.is_absolute(), "ISOLATED_DESTINATION_REQUIRED")
    destination = (root / args.destination).resolve()
    need(destination.is_relative_to(HERE.resolve()) and not destination.exists(),
         "FRESH_Q_ONLY_DESTINATION_REQUIRED")
    w_ref = {"path": args.w_role_ref, "sha256": args.w_role_sha256}
    destination_rel = destination.relative_to(root).as_posix()
    result = finalize(root, w_ref, destination_rel)
    destination.mkdir(parents=True, exist_ok=False)
    role_raw = json.dumps(result["proposed_t_role_manifest"], sort_keys=True, indent=2).encode() + b"\n"
    qualification_raw = json.dumps(result["qualification_receipt"], sort_keys=True, indent=2).encode() + b"\n"
    write_new_file(destination / "auxiliary-t-role.json", role_raw)
    write_new_file(destination / "qualification.json", qualification_raw)
    # Re-read the persistent output with the same strict loader before reporting.
    auxiliary_roles = load_pinned_staged_module("auxiliary_roles")
    final_role_ref = {"path": destination_rel + "/auxiliary-t-role.json",
                      "sha256": sha_bytes(role_raw)}
    auxiliary_roles.load_t_role(root, final_role_ref,
        json.loads(safe_file(root, {"path": WORKLOADS}).read_bytes()),
        result["main_identity"],
        __import__("worker_roles").load_output_role(root,
            json.loads(safe_file(root, {"path": "config/campaign.json"}).read_bytes()),
            Path(w_ref["path"]), main_identity=result["main_identity"]))
    result["output_directory"] = destination.relative_to(root).as_posix()
    write_new_file(destination / "materialization-result.json", json.dumps(result, sort_keys=True, indent=2).encode() + b"\n")
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
