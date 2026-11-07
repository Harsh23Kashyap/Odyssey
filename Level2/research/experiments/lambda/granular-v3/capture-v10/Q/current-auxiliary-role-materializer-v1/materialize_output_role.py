"""Prepare and finalize a bounded current W output-role packet.

This candidate performs local evidence validation and filesystem materialization
only. It never creates AWS clients, deploys a function, invokes a worker, or
changes campaign metadata. Finalization requires independently retained live
index and GetFunction readbacks plus a root review binding those exact bytes.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = "Q/current-auxiliary-role-materializer-v1"
PLAN_REL = "Q/output-role-current-generation-v1/output-role-plan-v2.json"
PLAN_SHA = "17d4347453f6500e1c543d33703db7142dfd5d2620dca9d112929b8d547b3f7f"
COMBINED_REL = "Q/output-role-current-generation-v1/combined-local-functional-v1/proof-v1.json"
COMBINED_SHA = "0299da2bbf1797ca74defd1329259acb0024d501385f2d182d1624acb1e6737c"
T7_AUDIT_REL = "Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json"
T7_AUDIT_SHA = "5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69"
W_LOW_AUDIT_REL = "evidence/qualification/current-output-w-registered-qualification-v19/successful-run-42354318799/root-audit-v1/proof-v1.json"
W_LOW_AUDIT_SHA = "2965f8acb0bff9d2210dd4d49c53a9f00e86a8511cc68a3df7235ba8d6fdfee0"
W_HIGH_AUDIT_REL = "evidence/qualification/current-output-w-registered-qualification-v18/successful-run-42352439918/root-audit-v1/proof-v1.json"
W_HIGH_AUDIT_SHA = "8f619dc90381fa233ad007531af4f16a5f854cb119a58c44c85da9f8e474c4f9"
W_BUILD_REL = "evidence/qualification/current-output-w-functional-42305368965/download-v1/build-manifest.json"
W_BUILD_SHA = "09a3d7a8cf11f3ad3ddbd7d6385cd6d00688ab8039320f9ab85eb5044d5d418a"
W_PACKAGE_REL = "evidence/qualification/current-output-w-functional-42305368965/download-v1/worker.zip"
W_PACKAGE_SHA = "3a752e0890675c609568b258d1b99e7b52bfd7aacfec9fde7c5d28b4c9f57f3b"
W_LAYER_REL = "evidence/qualification/current-output-w-functional-42305368965/download-v1/telemetry-layer.zip"
W_LAYER_SHA = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
W_SOURCE_MANIFEST_REL = "Q/output-role-current-generation-v1/source-closure-v1/retained-build-cache-index-v1/W-source-manifest-13285.json"
W_SOURCE_MANIFEST_SHA = "13285c62e000909415cdc6b2c71ef1ff10d011a6cb0b2e73da9cdf1716b704b9"
W_SOURCE_DESCRIPTOR_REL = "Q/output-role-current-generation-v1/source-closure-v1/package-v1-candidate/package-descriptor.json"
W_SOURCE_ARCHIVE_REL = "Q/output-role-current-generation-v1/source-closure-v1/package-v1-candidate/w-source-closure-v1.tar.gz"
W_SOURCE_ARCHIVE_SHA = "07d275b6b42f55d6ccb5b9a9e5b29e371f8c7409ab3bc79beefe9c8dec9d1c25"
W_SOURCE_ARCHIVE_CACHE_REL = W_SOURCE_ARCHIVE_REL + ".remote-cache.json"
W_SOURCE_ARCHIVE_PROOF_REL = "Q/output-role-current-generation-v1/source-closure-v1/package-s3-ranged-v1/progress-v5/source-archive.json"
W_SOURCE_BUILD_DRIVER_REL = "Q/output-role-current-generation-v1/source-closure-v1/control/build-head/hosted_w_driver_v5.py"
FIXTURE_CATALOG_REL = "evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json"
FIXTURE_CATALOG_SHA = "a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62"
FIXTURE_MANIFEST_REL = "evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json"
FIXTURE_PUBLISHER_REL = "evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py"
WORKER_ROLES_REL = "python/worker_roles.py"
OUTPUT_FIXTURE_CONTRACT_REL = "python/output_fixture_contract.py"
LAYER_BOUNDARY_REL = "python/layer_boundary.py"
PINNED_RUNTIME_REFS = {
    WORKER_ROLES_REL: "b0637306574b442bee352dfb2eb3931a744e1b36dc74ec118bdb2c2919dc8ec5",
    OUTPUT_FIXTURE_CONTRACT_REL: "ff93ea83aaa49213357dd81c76988f101a0b4f5f9301b288965c30285485542d",
    LAYER_BOUNDARY_REL: "3cf50a3d1e822f626a74ba83729dfe61daf9a317a1d5840b7a8aa3ade2e14472",
    FIXTURE_PUBLISHER_REL: "d1eb7f7d717d34be33d84b010004e9fea4d99035bb61922aedbc444cfe4f9069",
}
MAIN_FREEZE_REL = "evidence/source/freeze.json"
MAIN_BUILD_REL = "evidence/build/manifest.json"
MAIN_INDEX_REL = "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
RUNTIME_ADAPTER_REL = "Q/output-role-loader-adapter-v3/adapter-input-draft-v3.json"
RUNTIME_ADAPTER_SHA = "e63b8a5710d9dca1ea67533f35ce6e9c508ef93ce5ea5324bbdd386316406352"
WORKLOADS_REL = "config/workloads.json"
CONFIG_REL = "config/campaign.json"
DATASET_REL = "config/dataset-manifest.json"
MEMORIES = [1769, 10240]
SHA_LEN = 64


def fail(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_path(root: Path, rel: str) -> Path:
    value = Path(rel)
    fail(not value.is_absolute() and ".." not in value.parts and bool(value.parts), "PATH_SCOPE")
    current = root
    for part in value.parts:
        current = current / part
        fail(not current.is_symlink(), "PATH_SYMLINK")
    fail(current.is_file(), "INPUT_FILE_REQUIRED:" + rel)
    fail(current.resolve().is_relative_to(root.resolve()), "PATH_ESCAPE")
    return current


def ref_for(root: Path, rel: str, expected_sha: str | None = None) -> dict:
    path = safe_path(root, rel)
    digest = sha_file(path)
    fail(expected_sha is None or digest == expected_sha, "INPUT_SHA_MISMATCH:" + rel)
    return {"path": rel, "bytes": path.stat().st_size, "sha256": digest}


def read_json(root: Path, rel: str, expected_sha: str | None = None):
    path = safe_path(root, rel)
    raw = path.read_bytes()
    fail(expected_sha is None or sha_bytes(raw) == expected_sha, "INPUT_SHA_MISMATCH:" + rel)
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("INPUT_JSON_INVALID:" + rel) from exc
    return value, {"path": rel, "bytes": len(raw), "sha256": sha_bytes(raw)}


def _current_main_identity(root: Path, plan: dict) -> dict:
    index, index_ref = read_json(root, MAIN_INDEX_REL)
    runtime_adapter, runtime_adapter_ref = read_json(root, RUNTIME_ADAPTER_REL, RUNTIME_ADAPTER_SHA)
    expected_runtime = runtime_adapter.get("current_runtime_identity", {})
    generation = index.get("generation", {})
    fail(index.get("schema_version") == 1
         and generation.get("source_freeze_sha256") == expected_runtime.get("source_freeze_sha256")
         and generation.get("build_manifest_sha256") == expected_runtime.get("build_manifest_sha256")
         and generation.get("worker_package_sha256") == expected_runtime.get("worker_package_sha256")
         and generation.get("telemetry_layer_sha256") == expected_runtime.get("telemetry_layer_sha256"),
         "DEPLOYED_MAIN_INDEX_RUNTIME_IDENTITY")
    fail(plan.get("output_worker_build_parent", {}).get("source_freeze_sha256") == generation.get("source_freeze_sha256")
         and plan.get("output_worker_build_parent", {}).get("build_manifest_sha256") == generation.get("build_manifest_sha256"),
         "W_BUILD_PARENT_RUNTIME_IDENTITY")
    layer = index.get("telemetry_layer") or {}
    fail(layer.get("package_sha256") == generation["telemetry_layer_sha256"]
         and isinstance(layer.get("arn"), str), "MAIN_LAYER_IDENTITY")
    fail(index.get("functions") and all(row.get("package_sha256") == generation["worker_package_sha256"]
         and row.get("source_freeze_sha256") == generation["source_freeze_sha256"]
         and row.get("build_manifest_sha256") == generation["build_manifest_sha256"] for row in index["functions"]),
         "MAIN_WORKER_IDENTITY")
    return {
        "source_freeze_sha256": generation["source_freeze_sha256"],
        "build_manifest_sha256": generation["build_manifest_sha256"],
        "worker_package_sha256": generation["worker_package_sha256"],
        "telemetry_layer_sha256": generation["telemetry_layer_sha256"],
        "telemetry_layer_arn": layer["arn"],
        "function_prefix": generation.get("function_prefix"),
        "evidence_refs": [index_ref, runtime_adapter_ref],
    }


def _current_controller_source_identity(root: Path, plan: dict) -> list[dict]:
    freeze, freeze_ref = read_json(root, MAIN_FREEZE_REL)
    build, build_ref = read_json(root, MAIN_BUILD_REL)
    expected = plan["current_controller_generation"]
    fail(freeze.get("status") == "FROZEN" and freeze_ref["sha256"] == expected["source_freeze_sha256"],
         "CURRENT_CONTROLLER_SOURCE_IDENTITY")
    fail(build.get("source_freeze_sha256") == freeze_ref["sha256"]
         and build_ref["sha256"] == expected["build_manifest_sha256"], "CURRENT_CONTROLLER_BUILD_IDENTITY")
    fail(build.get("package_sha256") == expected["worker_package_sha256"]
         and build.get("telemetry_layer_sha256") == expected["telemetry_layer_sha256"],
         "CURRENT_CONTROLLER_BUILD_ARTIFACTS")
    return [freeze_ref, build_ref]


def _verify_current_w_inputs(root: Path) -> tuple[dict, dict]:
    plan, plan_ref = read_json(root, PLAN_REL, PLAN_SHA)
    fail(plan.get("schema") == "current-generation-output-role-plan-v2" and plan.get("schema_version") == 2,
         "OUTPUT_ROLE_PLAN_SCHEMA")
    fail(plan.get("execution") == {"aws_called": False, "campaign_admission": False,
         "deployment_authorized": False, "function_created": False, "function_invoked": False,
         "layer_published": False, "reserve_access": False}, "PLAN_EXECUTION_SCOPE")

    combined, combined_ref = read_json(root, COMBINED_REL, COMBINED_SHA)
    fail(combined.get("status") == "ROOT_AUDITED_EXACT_TWELVE_OUTPUT_CELLS_LOCAL_FUNCTIONAL_ONLY"
         and combined.get("campaign_admission") is False
         and combined.get("deployment_readback_verified") is False
         and combined.get("lambda_memory_qualification") is False
         and combined.get("performance_claim") is False,
         "W12_COMBINED_PROOF_SCOPE")
    cells = combined.get("cells")
    fail(isinstance(cells, list) and len(cells) == 12, "W12_CELL_COUNT")
    cell_ids = [row.get("cell", {}).get("cell_id") for row in cells if isinstance(row, dict)]
    fail(len(cell_ids) == 12 and len(set(cell_ids)) == 12, "W12_CELL_SET")
    fail(all(row.get("output_receipt", {}).get("outcome") == "VERIFIED"
             and row.get("output_receipt", {}).get("verification") == "FULL_DOWNLOAD_SHA256_MATCH"
             for row in cells), "W12_OUTPUT_BYTES_NOT_VERIFIED")
    fail({row["cell"]["memory_mb"] for row in cells} == set(MEMORIES), "W12_MEMORY_SET")

    expected_audits = {
        W_HIGH_AUDIT_REL: W_HIGH_AUDIT_SHA,
        W_LOW_AUDIT_REL: W_LOW_AUDIT_SHA,
    }
    audit_refs = {}
    for cell in cells:
        audit = cell.get("root_audit_ref")
        fail(isinstance(audit, dict) and audit.get("path") in expected_audits, "W12_ROOT_AUDIT_REF")
        fail(audit.get("sha256") == expected_audits[audit["path"]], "W12_ROOT_AUDIT_SHA")
        audit_refs[audit["path"]] = audit["sha256"]
    fail(audit_refs == expected_audits, "W12_AUDIT_COVERAGE")
    for rel, expected in expected_audits.items():
        proof, proof_ref = read_json(root, rel, expected)
        observations = proof.get("observations")
        fail(isinstance(observations, list) and len(observations) == 6
             and all(row.get("output_success") is True for row in observations), "W_LOCAL_AUDIT_NOT_SIX_POSITIVES")
        fail(proof.get("lambda_invoked") is False and proof.get("campaign_admission") is False,
             "W_LOCAL_AUDIT_SCOPE")
        audit_refs[rel] = proof_ref["sha256"]

    t7, t7_ref = read_json(root, T7_AUDIT_REL, T7_AUDIT_SHA)
    fail(t7.get("status") == "OFFLINE_RAW_ARTIFACT_AUDIT_PASSED_LOCAL_FUNCTIONAL_ONLY"
         and t7.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY"
         and t7.get("lambda_invoked") is False and t7.get("campaign_admission") is False
         and t7.get("deployment_authorized") is False, "T7_AUDIT_SCOPE")
    t7_proof = t7.get("proof", {})
    fail(t7_proof.get("trace_integrity", {}).get("complete") is True
         and t7_proof.get("trace_integrity", {}).get("events") == 51276
         and t7_proof.get("put_closure", {}).get("all_local_bodies_hash_verified") is True
         and t7_proof.get("put_closure", {}).get("successful_puts") == 28
         and t7_proof.get("put_closure", {}).get("attempt_artifact_refs") == 23
         and t7_proof.get("put_closure", {}).get("environment_keys") == 5,
         "T7_RAW_AUDIT_REQUIRED")

    build, build_ref = read_json(root, W_BUILD_REL, W_BUILD_SHA)
    fail(build.get("status") == "BUILT_TESTED_NOT_QUALIFIED" and build.get("main_source_mutated") is False,
         "W_BUILD_SCOPE")
    fail(build.get("worker_zip_sha256") == W_PACKAGE_SHA and build.get("worker_sha256") == plan["output_worker"]["elf_sha256"],
         "W_BUILD_PACKAGE_BINDING")
    fail(build.get("output_source_manifest_sha256") == W_SOURCE_MANIFEST_SHA
         and build.get("layer_sha256") == W_LAYER_SHA
         and build.get("parent_main_source_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
         and build.get("parent_main_build_sha256") == "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
         "W_BUILD_LINEAGE")
    package_ref = ref_for(root, W_PACKAGE_REL, W_PACKAGE_SHA)
    layer_ref = ref_for(root, W_LAYER_REL, W_LAYER_SHA)
    with zipfile.ZipFile(safe_path(root, W_PACKAGE_REL)) as worker_zip:
        infos = worker_zip.infolist()
        fail(len(infos) == 1 and infos[0].filename == "bootstrap", "W_PACKAGE_LAYOUT")
        fail(sha_bytes(worker_zip.read("bootstrap")) == build.get("worker_elf", {}).get("sha256"), "W_PACKAGE_ELF_SHA")

    source, source_ref = read_json(root, W_SOURCE_MANIFEST_REL, W_SOURCE_MANIFEST_SHA)
    fail(source.get("schema") == "current-output-w-materialized-source-v1"
         and len(source.get("files", [])) == 24464, "W_SOURCE_MANIFEST")
    source_rows = {row.get("path"): row for row in source["files"]}
    fail(source_rows.get("config/output-fixture-catalog.json", {}).get("sha256") == FIXTURE_CATALOG_SHA,
         "W_SOURCE_FIXTURE_CATALOG_PIN")
    fail(source_rows.get("config/campaign.json", {}).get("sha256") == "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
         "W_SOURCE_CAMPAIGN_CONFIG_PIN")
    fixture_catalog_ref = ref_for(root, FIXTURE_CATALOG_REL, FIXTURE_CATALOG_SHA)
    fixture_data, fixture_ref = read_json(root, FIXTURE_CATALOG_REL, FIXTURE_CATALOG_SHA)
    fail(fixture_data.get("status") == "ARCHIVED_FULL_OBJECT_GET_VERIFIED"
         and len(fixture_data.get("fixtures", [])) == 3, "W_FIXTURE_CATALOG_STATUS")
    fixture_manifest, fixture_manifest_ref = read_json(root, FIXTURE_MANIFEST_REL)
    fail(fixture_manifest.get("status") == "OFFLINE_FIXTURES_CREATED_AND_VERIFIED", "W_FIXTURE_MANIFEST_STATUS")
    fixture_receipt_refs = []
    for fixture in fixture_data["fixtures"]:
        receipt_path = fixture.get("archive_receipt_path")
        receipt_sha = fixture.get("archive_receipt_sha256")
        fail(isinstance(receipt_path, str) and isinstance(receipt_sha, str), "W_FIXTURE_RECEIPT_REF")
        receipt, receipt_ref = read_json(root, receipt_path, receipt_sha)
        fixture_receipt_refs.append(receipt_ref)
        fail(receipt.get("status") == "FULL_OBJECT_GET_SHA256_MATCH" and receipt.get("complete_get") is True,
             "W_FIXTURE_FULL_GET_RECEIPT")

    source_descriptor, descriptor_ref = read_json(root, W_SOURCE_DESCRIPTOR_REL)
    archive_cache, archive_cache_ref = read_json(root, W_SOURCE_ARCHIVE_CACHE_REL)
    archive_proof, archive_proof_ref = read_json(root, W_SOURCE_ARCHIVE_PROOF_REL,
                                                  archive_cache.get("proof_ref", {}).get("sha256"))
    archive = source_descriptor.get("archive")
    remote_archive_ref = {"path": archive_cache_ref["path"], "bytes": archive_cache["bytes"],
        "sha256": archive_cache["sha256"], "key": archive_cache["key"],
        "etag": archive_cache["etag"], "version_id": archive_cache.get("version_id"),
        "remote_full_get_proof_ref": archive_cache["proof_ref"]}
    fail(source_descriptor.get("source_manifest_sha256") == W_SOURCE_MANIFEST_SHA
         and archive == {"bytes": archive_cache["bytes"], "path": "w-source-closure-v1.tar.gz", "sha256": W_SOURCE_ARCHIVE_SHA}
         and source_descriptor.get("status") == "LOCAL_CANDIDATE_NOT_PUBLISHED"
         and archive_cache.get("status") == "ROOT_REVIEWED_REMOTE_AUTHORITY_CACHE_RELEASE"
         and archive_cache.get("historical_source_files_deleted") is False
         and archive_cache.get("sha256") == W_SOURCE_ARCHIVE_SHA
         and archive_proof.get("status") == "FULL_SHA256_VERIFIED_BY_CONTIGUOUS_ETAG_PINNED_RANGES"
         and archive_proof.get("object_plan", {}).get("sha256") == W_SOURCE_ARCHIVE_SHA
         and archive_proof.get("object_plan", {}).get("bytes") == archive_cache["bytes"],
         "W_SOURCE_ARCHIVE_BINDING")

    current_main = _current_main_identity(root, plan)
    main_identity = {key: current_main[key] for key in ("source_freeze_sha256", "build_manifest_sha256",
                    "worker_package_sha256", "telemetry_layer_sha256", "telemetry_layer_arn")}
    current_controller_refs = _current_controller_source_identity(root, plan)
    fail(plan.get("output_worker", {}).get("zip_sha256") == W_PACKAGE_SHA
         and plan.get("output_worker", {}).get("helper_layer_sha256") == W_LAYER_SHA
         and plan.get("output_worker", {}).get("output_source_manifest_sha256") == W_SOURCE_MANIFEST_SHA,
         "PLAN_CURRENT_W_IDENTITY")

    config, config_ref = read_json(root, CONFIG_REL)
    workloads, workloads_ref = read_json(root, WORKLOADS_REL)
    dataset_ref = ref_for(root, DATASET_REL)
    fail(config.get("aws", {}).get("account") == plan.get("account")
         and config.get("aws", {}).get("region") == plan.get("region"), "CAMPAIGN_AWS_IDENTITY")
    cells_workload = workloads.get("output_cells")
    fail(isinstance(cells_workload, list) and len(cells_workload) == 12, "OUTPUT_WORKLOAD_SCOPE")
    fail({row.get("cell_id") for row in cells_workload} == set(cell_ids), "OUTPUT_WORKLOAD_CELL_SET")
    fail(fixture_manifest.get("source_pins", {}).get("dataset_manifest_sha256") == dataset_ref["sha256"]
         and fixture_manifest.get("source_pins", {}).get("workload_catalog_sha256") == workloads_ref["sha256"],
         "W_FIXTURE_INPUT_CONFIG_BINDING")

    build_driver_ref = ref_for(root, W_SOURCE_BUILD_DRIVER_REL)
    evidence_refs = [plan_ref, combined_ref, t7_ref, build_ref, package_ref, layer_ref, source_ref,
                     fixture_catalog_ref, fixture_manifest_ref, descriptor_ref, archive_cache_ref,
                     archive_proof_ref, build_driver_ref,
                     config_ref, workloads_ref, dataset_ref, *fixture_receipt_refs,
                     *current_main["evidence_refs"], *current_controller_refs]
    evidence_refs.extend({"path": path, "bytes": next(x["bytes"] for x in [ref_for(root, path, digest)]), "sha256": digest}
                         for path, digest in expected_audits.items())
    evidence_refs.extend(ref_for(root, path, digest) for path, digest in PINNED_RUNTIME_REFS.items())
    catalog_doc = {"schema_version": 1, "status": "ARCHIVED_VERIFIED", "role": "output",
        "cells": [{k: row[k] for k in ("cell_id", "format", "row_count", "scale_factor", "memory_mb", "target_partitions")}
                  | {"fixture_id": f"W{row['row_count']}"} for row in workloads["output_cells"]]}
    role_build_binding = {
        "schema": "current-output-role-build-binding-v1",
        "status": "DERIVED_BINDING_TO_VERIFIED_CURRENT_W_BUILD_NOT_BUILDER_ORIGINAL",
        "source_freeze_sha256": source_ref["sha256"],
        "package_sha256": package_ref["sha256"],
        "telemetry_layer_sha256": layer_ref["sha256"],
        "origin_build_manifest_ref": build_ref,
        "source_manifest_ref": source_ref,
        "source_closure_archive_ref": remote_archive_ref,
        "worker_elf_sha256": build["worker_elf"]["sha256"],
        "parent_native_generation": {"source_freeze_sha256": build["parent_main_source_sha256"],
                                     "build_manifest_sha256": build["parent_main_build_sha256"]},
        "controller_main_identity": main_identity,
        "worker_build_claim": "References the exact hosted W build manifest and package; wrapper adds the schema fields required by unchanged worker_roles loader.",
    }
    role_build_binding_raw = (json.dumps(role_build_binding, sort_keys=True, indent=2) + "\n").encode()
    role_build_binding_ref = {"path": "evidence/build/current-output-role/build-binding.json",
                              "bytes": len(role_build_binding_raw), "sha256": sha_bytes(role_build_binding_raw)}
    return {
        "schema": "current-output-role-deployment-candidate-v1",
        "status": "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW",
        "campaign_id": plan["campaign_id"], "account": plan["account"], "region": plan["region"],
        "profile": plan["profile"], "role_arn": plan["role_arn"],
        "scope": {"kind": "output_fixture_cells_only", "cells": sorted(cell_ids)},
        "main_identity": main_identity,
        "current_controller_source_identity": {
            "source_freeze_sha256": plan["current_controller_generation"]["source_freeze_sha256"],
            "build_manifest_sha256": plan["current_controller_generation"]["build_manifest_sha256"],
            "deployment_index_ref": current_main["evidence_refs"][0],
            "meaning": "Current controller source/build candidate identity; deployed output-role main_identity remains the unchanged 99/2731 runtime index.",
        },
        "output_worker_identity": {
            "source_manifest_ref": source_ref, "build_manifest_ref": build_ref,
            "source_closure_archive_ref": remote_archive_ref, "package_ref": package_ref,
            "role_build_binding_ref": role_build_binding_ref,
            "role_build_binding": role_build_binding,
            "build_recipe_ref": build_driver_ref,
            "elf_sha256": build["worker_elf"]["sha256"], "layer_ref": layer_ref,
            "fixture_catalog_ref": fixture_catalog_ref, "fixture_manifest_ref": fixture_manifest_ref,
            "fixture_receipt_refs": fixture_receipt_refs,
            "output_cell_catalog_sha256": sha_bytes((json.dumps(catalog_doc, sort_keys=True, indent=2) + "\n").encode()),
            "parent_native_generation": {"source_freeze_sha256": build["parent_main_source_sha256"],
                                         "build_manifest_sha256": build["parent_main_build_sha256"]},
        },
        "qualification_inputs": {
            "combined_w12_ref": combined_ref,
            "w_high_local_audit_ref": ref_for(root, W_HIGH_AUDIT_REL, W_HIGH_AUDIT_SHA),
            "w_low_local_audit_ref": ref_for(root, W_LOW_AUDIT_REL, W_LOW_AUDIT_SHA),
            "t7_local_t01_audit_ref": t7_ref,
            "scope": "W12_LOCAL_FUNCTIONAL_ONLY_PLUS_SEPARATE_T7_LOCAL_T01_SF1_FUNCTIONAL_ONLY",
            "lambda_invoked": False, "campaign_admission": False, "performance_claim": False,
        },
        "deployment_index_ref": None,
        "published_function_configuration_readbacks_ref": None,
        "function_candidates": _function_candidates(plan, role_build_binding_ref["sha256"], source_ref["sha256"]),
        "evidence_refs": _dedupe_refs(evidence_refs),
        "claims": {"aws_called": False, "function_created": False, "function_invoked": False,
                   "campaign_admission": False, "deployment_authorized": False,
                   "lambda_memory_qualification": False, "performance_claim": False,
                   "reserve_access": False},
    }


def _dedupe_refs(refs: list[dict]) -> list[dict]:
    found = {}
    for ref in refs:
        key = ref["path"]
        if key in found:
            fail(found[key] == ref, "EVIDENCE_REF_CONFLICT:" + key)
        found[key] = ref
    return [found[key] for key in sorted(found)]


def _function_candidates(plan: dict, role_build_sha: str, source_sha: str) -> list[dict]:
    functions = plan.get("functions")
    fail(isinstance(functions, list) and [row.get("memory_mb") for row in functions] == MEMORIES,
         "PLAN_FUNCTION_SET")
    result = []
    for row in functions:
        conf = row.get("create_function_configuration_template")
        fail(isinstance(conf, dict) and conf.get("FunctionName") == row.get("function_name")
             and conf.get("MemorySize") == row.get("memory_mb"), "PLAN_FUNCTION_TEMPLATE")
        result.append({"memory_mb": row["memory_mb"], "function_name": row["function_name"],
                       "configuration_template": conf,
                       "ownership_tags": {"campaign": plan["campaign_id"], "source_freeze": source_sha,
                                          "build_manifest": role_build_sha, "worker_role": "output"},
                       "qualifying_evidence": "LOCAL_FUNCTIONAL_ONLY; deployment readback pending",
                       "published_version": None, "configuration_readback_ref": None})
    return result


def prepare(root: Path, destination: Path) -> dict:
    root = root.resolve(strict=True)
    destination = destination.resolve()
    allowed = (root / OUT).resolve()
    fail(destination.parent == allowed and not destination.exists() and not destination.is_symlink(),
         "PREPARE_DESTINATION_MUST_BE_NEW_Q_CHILD")
    candidate = _verify_current_w_inputs(root)
    destination.mkdir(parents=True, exist_ok=False)
    raw = (json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()
    candidate_path = destination / "deployment-candidate-v1.json"
    with candidate_path.open("xb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    receipt = {"schema": "current-output-role-materializer-prepare-receipt-v1",
               "status": "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW",
               "candidate_ref": {"path": candidate_path.relative_to(root).as_posix(),
                                 "bytes": len(raw), "sha256": sha_bytes(raw)},
               "function_candidate_count": len(candidate["function_candidates"]),
               "function_memories": MEMORIES,
               "deployment_index_ref": None, "published_function_configuration_readbacks_ref": None,
               "claims": candidate["claims"]}
    receipt_raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    with (destination / "prepare-receipt-v1.json").open("xb") as stream:
        stream.write(receipt_raw); stream.flush(); os.fsync(stream.fileno())
    return receipt


def _read_ref(root: Path, ref: dict, code: str) -> tuple[dict, dict]:
    fail(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, code + "_REF_FIELDS")
    path = safe_path(root, ref["path"])
    raw = path.read_bytes()
    fail(len(raw) == ref["bytes"] and sha_bytes(raw) == ref["sha256"], code + "_REF_CHANGED")
    try:
        doc = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(code + "_JSON_INVALID") from exc
    fail(isinstance(doc, dict), code + "_OBJECT_REQUIRED")
    return doc, ref


def validate_live_readbacks(root: Path, candidate: dict, *, index_ref: dict | None,
                            readbacks_ref: dict | None, root_review_ref: dict | None) -> tuple[dict, dict, dict]:
    fail(index_ref is not None and readbacks_ref is not None and root_review_ref is not None,
         "OUTPUT_LIVE_READBACKS_REQUIRED")
    index, _ = _read_ref(root, index_ref, "OUTPUT_INDEX")
    readbacks, _ = _read_ref(root, readbacks_ref, "OUTPUT_READBACKS")
    review, _ = _read_ref(root, root_review_ref, "OUTPUT_READBACK_REVIEW")
    fail(review.get("schema") == "current-output-role-live-readback-review-v1"
         and review.get("status") == "ROOT_REVIEWED_CURRENT_OUTPUT_ROLE_READBACKS",
         "OUTPUT_READBACK_ROOT_REVIEW_REQUIRED")
    fail(review.get("candidate_sha256") == sha_bytes((json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode())
         and review.get("index_ref") == index_ref and review.get("readbacks_ref") == readbacks_ref,
         "OUTPUT_READBACK_REVIEW_BINDING")
    fail(readbacks.get("schema") == "current-output-role-getfunction-readbacks-v1"
         and readbacks.get("status") == "CAPTURED_GET_FUNCTION_CONFIGURATION_AND_TAGS"
         and readbacks.get("account") == candidate["account"]
         and readbacks.get("region") == candidate["region"]
         and readbacks.get("function_invocation_count") == 0,
         "OUTPUT_READBACK_ENVELOPE")
    fail(readbacks.get("index_ref") == index_ref, "OUTPUT_READBACK_INDEX_BINDING")
    expected_identity = candidate["output_worker_identity"]
    source_sha = expected_identity["source_manifest_ref"]["sha256"]
    package_sha = expected_identity["package_ref"]["sha256"]
    layer_sha = expected_identity["layer_ref"]["sha256"]
    build_ref = expected_identity["role_build_binding_ref"]
    expected_prefix = candidate["function_candidates"][0]["function_name"].rsplit("-m", 1)[0]
    fail(index.get("status") == "OUTPUT_ROLE_LIVE_METADATA_CAPTURED"
         and index.get("role") == "output"
         and index.get("function_prefix") == expected_prefix
         and index.get("source_freeze_sha256") == source_sha
         and index.get("build_manifest_sha256") == build_ref["sha256"]
         and index.get("package_sha256") == package_sha
         and index.get("telemetry_layer_sha256") == layer_sha
         and index.get("catalog_sha256") == expected_identity["output_cell_catalog_sha256"]
         and index.get("main_identity") == candidate["main_identity"], "OUTPUT_INDEX_IDENTITY")
    rows = index.get("functions")
    captures = readbacks.get("functions")
    fail(isinstance(rows, list) and len(rows) == 2 and isinstance(captures, list) and len(captures) == 2,
         "OUTPUT_FUNCTION_READBACK_COUNT")
    by_memory = {row.get("memory_mb"): row for row in rows}
    got = {row.get("memory_mb"): row for row in captures}
    fail(set(by_memory) == set(MEMORIES) and set(got) == set(MEMORIES), "OUTPUT_FUNCTION_MEMORY_SET")
    candidate_by_memory = {row["memory_mb"]: row for row in candidate["function_candidates"]}
    code_sha = base64.b64encode(bytes.fromhex(package_sha)).decode()
    for memory in MEMORIES:
        idx, capture = by_memory[memory], got[memory]
        function = candidate_by_memory[memory]
        fail(idx.get("role") == "output" and idx.get("function_name") == function["function_name"]
             and capture.get("function_name") == function["function_name"]
             and idx.get("version") == capture.get("version")
             and isinstance(idx.get("version"), str) and idx["version"].isdigit()
             and int(idx["version"]) > 0
             and capture.get("version") not in (None, "", "$LATEST"), "OUTPUT_FUNCTION_VERSION_OR_NAME")
        configuration = capture.get("configuration")
        fail(isinstance(configuration, dict) and idx.get("configuration") == configuration
             and idx.get("tags") == capture.get("tags"), "OUTPUT_INDEX_READBACK_BYTES_MISMATCH")
        expected = dict(function["configuration_template"])
        expected["CodeSha256"] = code_sha
        required = ("FunctionName", "Runtime", "Role", "Handler", "Timeout", "MemorySize",
                    "Architectures", "EphemeralStorage", "Environment", "Layers", "CodeSha256")
        # Lambda GetFunction returns Layers as objects with Arn fields; the
        # CreateFunction request template contains ARN strings. Preserve the
        # captured configuration verbatim in index/readbacks, and normalize
        # only this comparison.
        actual_layers = configuration.get("Layers")
        fail(isinstance(actual_layers, list)
             and all(isinstance(layer, dict) and isinstance(layer.get("Arn"), str) for layer in actual_layers),
             "OUTPUT_FUNCTION_LAYER_READBACK_SHAPE")
        normalized_configuration = dict(configuration)
        normalized_configuration["Layers"] = [layer["Arn"] for layer in actual_layers]
        fail(all(normalized_configuration.get(key) == expected.get(key) for key in required)
             and configuration.get("Version") == capture["version"], "OUTPUT_FUNCTION_CONFIGURATION_DRIFT")
        tags = capture.get("tags")
        fail(isinstance(tags, dict) and tags.get("worker_role") == "output"
             and tags.get("campaign") == candidate["campaign_id"]
             and tags.get("source_freeze") == source_sha
             and tags.get("build_manifest") == build_ref["sha256"], "OUTPUT_FUNCTION_TAG_BINDING")
        for field, expected_value in (("package_sha256", package_sha),
                                      ("source_freeze_sha256", source_sha),
                                      ("build_manifest_sha256", build_ref["sha256"]),
                                      ("telemetry_layer_sha256", layer_sha)):
            fail(idx.get(field) == expected_value, "OUTPUT_INDEX_FUNCTION_IDENTITY:" + field)
    fail(index.get("catalog_sha256") is None or isinstance(index.get("catalog_sha256"), str),
         "OUTPUT_INDEX_CATALOG_FIELD")
    return index, readbacks, review


def _validate_pinned_loader_dependencies(root: Path, candidate: dict) -> None:
    refs = {ref.get("path"): ref for ref in candidate.get("evidence_refs", []) if isinstance(ref, dict)}
    for rel, expected_sha in PINNED_RUNTIME_REFS.items():
        expected = ref_for(root, rel, expected_sha)
        fail(refs.get(rel) == expected, "OUTPUT_LOADER_DEPENDENCY_NOT_PINNED:" + rel)


def finalize(root: Path, candidate_ref: dict, *, index_ref: dict | None = None,
             readbacks_ref: dict | None = None, root_review_ref: dict | None = None,
             destination: Path | None = None) -> dict:
    root = root.resolve(strict=True)
    candidate, _ = _read_ref(root, candidate_ref, "OUTPUT_CANDIDATE")
    fail(candidate.get("schema") == "current-output-role-deployment-candidate-v1"
         and candidate.get("status") == "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW",
         "OUTPUT_CANDIDATE_STATUS")
    index, readbacks, _review = validate_live_readbacks(root, candidate, index_ref=index_ref,
        readbacks_ref=readbacks_ref, root_review_ref=root_review_ref)
    _validate_pinned_loader_dependencies(root, candidate)
    if destination is None:
        raise ValueError("OUTPUT_FINAL_DESTINATION_REQUIRED")
    destination = destination.resolve()
    fail(destination.parent == (root / OUT / "finalized").resolve() and not destination.exists()
         and not destination.is_symlink(), "OUTPUT_FINAL_DESTINATION_SCOPE")
    # Writes begin only after all three immutable readback/review documents pass.
    destination.mkdir(parents=True, exist_ok=False)
    role_root = destination / "isolated-root"
    role_root.mkdir()
    _materialize_and_validate_role(root, role_root, destination, candidate, index, readbacks, index_ref)
    final_receipt = {"schema": "current-output-role-materializer-final-receipt-v1",
        "status": "STRICT_WORKER_ROLE_LOADER_PASSED_NOT_INVOKED",
        "role_manifest_ref": _local_ref(root, destination / "isolated-root" / "qualified-output-role.json"),
        "qualification_receipt_ref": _local_ref(root, destination / "isolated-root" / "output-role-qualification.json"),
        "index_ref": index_ref, "readbacks_ref": readbacks_ref,
        "output_cells": 12, "function_memories": MEMORIES,
        "function_invocation_count": 0, "campaign_admission": False, "deployment_authorized": False}
    _write_json(destination / "final-receipt-v1.json", final_receipt)
    return final_receipt


def _write_json(path: Path, doc: dict) -> None:
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())


def _local_ref(root: Path, path: Path) -> dict:
    return {"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": sha_file(path)}


def _copy_ref(root: Path, role_root: Path, ref: dict, destination_rel: str) -> Path:
    source = safe_path(root, ref["path"])
    fail(source.stat().st_size == ref["bytes"] and sha_file(source) == ref["sha256"], "MATERIALIZE_REF_CHANGED")
    dest = role_root / destination_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    fail(dest.stat().st_size == ref["bytes"] and sha_file(dest) == ref["sha256"], "MATERIALIZE_COPY_MISMATCH")
    return dest


def _materialize_and_validate_role(root: Path, role_root: Path, destination: Path,
                                   candidate: dict, index: dict, readbacks: dict,
                                   index_ref: dict) -> None:
    refs = candidate["evidence_refs"]
    ref_by_path = {ref["path"]: ref for ref in refs}
    needed = [CONFIG_REL, WORKLOADS_REL, DATASET_REL, WORKER_ROLES_REL,
              OUTPUT_FIXTURE_CONTRACT_REL, LAYER_BOUNDARY_REL, FIXTURE_PUBLISHER_REL,
              FIXTURE_CATALOG_REL, FIXTURE_MANIFEST_REL]
    for rel in needed:
        fail(rel in ref_by_path, "OUTPUT_ROLE_DEPENDENCY_NOT_PINNED:" + rel)
        if rel in PINNED_RUNTIME_REFS:
            fail(ref_by_path[rel] == ref_for(root, rel, PINNED_RUNTIME_REFS[rel]),
                 "OUTPUT_LOADER_DEPENDENCY_NOT_PINNED:" + rel)
    for rel in (CONFIG_REL, WORKLOADS_REL, DATASET_REL, WORKER_ROLES_REL,
                OUTPUT_FIXTURE_CONTRACT_REL, LAYER_BOUNDARY_REL, FIXTURE_PUBLISHER_REL,
                FIXTURE_CATALOG_REL, FIXTURE_MANIFEST_REL):
        _copy_ref(root, role_root, ref_by_path[rel], rel)
    fixture_catalog = json.loads((role_root / FIXTURE_CATALOG_REL).read_bytes())
    receipt_refs = {ref["path"]: ref for ref in candidate["output_worker_identity"]["fixture_receipt_refs"]}
    for fixture in fixture_catalog.get("fixtures", []):
        receipt_rel = fixture.get("archive_receipt_path")
        receipt_ref = receipt_refs.get(receipt_rel)
        fail(isinstance(receipt_ref, dict) and receipt_ref.get("sha256") == fixture.get("archive_receipt_sha256"),
             "OUTPUT_ROLE_FIXTURE_RECEIPT_NOT_PINNED")
        _copy_ref(root, role_root, receipt_ref, receipt_rel)
    output_id = candidate["output_worker_identity"]
    source_rel = "evidence/qualification/current-output-role/source-manifest.json"
    source_path = _copy_ref(root, role_root, output_id["source_manifest_ref"], source_rel)
    package_rel = "evidence/build/current-output-role/worker.zip"
    _copy_ref(root, role_root, output_id["package_ref"], package_rel)
    layer_rel = "evidence/build/current-output-role/telemetry-layer.zip"
    _copy_ref(root, role_root, output_id["layer_ref"], layer_rel)
    build_doc = output_id["role_build_binding"]
    build_path = role_root / "evidence/build/current-output-role/build-binding.json"
    build_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(build_path, build_doc)
    build_ref = _local_ref(role_root, build_path)
    fail(build_ref["sha256"] == output_id["role_build_binding_ref"]["sha256"], "OUTPUT_ROLE_BUILD_BINDING_CHANGED")
    build_recipe_rel = "evidence/qualification/current-output-role/hosted-w-build-driver.py"
    _copy_ref(root, role_root, output_id["build_recipe_ref"], build_recipe_rel)
    workloads = json.loads((role_root / WORKLOADS_REL).read_bytes())
    catalog_doc = {"schema_version": 1, "status": "ARCHIVED_VERIFIED", "role": "output",
                   "cells": [{k: row[k] for k in ("cell_id", "format", "row_count", "scale_factor", "memory_mb", "target_partitions")}
                             | {"fixture_id": f"W{row['row_count']}"} for row in workloads["output_cells"]]}
    catalog_path = role_root / "output-cell-catalog.json"
    _write_json(catalog_path, catalog_doc)
    catalog_ref = {
        "path": Path("output-cell-catalog.json").as_posix(), "bytes": catalog_path.stat().st_size,
        "sha256": sha_file(catalog_path)}
    fail(catalog_ref["sha256"] == output_id["output_cell_catalog_sha256"], "OUTPUT_ROLE_CATALOG_HASH")
    # This index is a verbatim copy of the immutable accepted readback index.
    index_rel = "evidence/qualification/current-output-role/output-deployment-index.json"
    index_path = role_root / index_rel
    index_path.parent.mkdir(parents=True, exist_ok=True)
    index_source = safe_path(root, index_ref["path"])
    shutil.copyfile(index_source, index_path)
    fail(sha_file(index_path) == index_ref["sha256"], "OUTPUT_INDEX_COPY_MISMATCH")
    qualification_doc = {
        "status": "OUTPUT_ROLE_QUALIFICATION_PASSED",
        "qualification_scope": "ROOT_REVIEWED_LOCAL_FUNCTIONAL_EVIDENCE_AND_LIVE_CONFIGURATION_READBACKS",
        "deployed_execution": "NOT_EXERCISED", "output_worker_invocation_count": 0,
        "local_w12_combined_proof_sha256": candidate["qualification_inputs"]["combined_w12_ref"]["sha256"],
        "local_t7_t01_audit_sha256": candidate["qualification_inputs"]["t7_local_t01_audit_ref"]["sha256"],
        "index_sha256": index_ref["sha256"], "package_sha256": output_id["package_ref"]["sha256"],
        "catalog_sha256": catalog_ref["sha256"], "fixture_catalog_sha256": output_id["fixture_catalog_ref"]["sha256"],
        "build_manifest_sha256": build_ref["sha256"], "source_freeze_sha256": output_id["source_manifest_ref"]["sha256"],
        "main_identity": candidate["main_identity"],
        "function_prefix": index["function_prefix"],
        "telemetry_layer_sha256": output_id["layer_ref"]["sha256"],
        "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"],
        "account": candidate["account"], "region": candidate["region"], "profile": candidate["profile"],
        "functions": [{"memory_mb": r["memory_mb"], "function_name": r["function_name"],
                       "version": r["version"], "CodeSha256": r["configuration"]["CodeSha256"]}
                      for r in index["functions"]],
        "claims": {"lambda_invoked": False, "campaign_admission": False,
                   "performance_claim": False, "lambda_memory_qualification": False},
    }
    qual_path = role_root / "output-role-qualification.json"
    _write_json(qual_path, qualification_doc)
    qual_ref = {"path": "output-role-qualification.json", "bytes": qual_path.stat().st_size,
                "sha256": sha_file(qual_path)}
    role_doc = {
        "schema_version": 1, "status": "QUALIFIED_OUTPUT_ONLY", "role": "output",
        "scope": {"kind": "output_fixture_cells_only", "cells": sorted(row["cell_id"] for row in workloads["output_cells"])},
        "main_identity": candidate["main_identity"], "function_prefix": index["function_prefix"],
        "source_freeze_path": source_rel, "source_freeze_sha256": output_id["source_manifest_ref"]["sha256"],
        "build_manifest_path": "evidence/build/current-output-role/build-binding.json", "build_manifest_sha256": build_ref["sha256"],
        "build_recipe_path": build_recipe_rel,
        "build_recipe_sha256": sha_file(role_root / build_recipe_rel),
        "package_path": package_rel, "package_sha256": output_id["package_ref"]["sha256"],
        "catalog_path": "output-cell-catalog.json", "catalog_sha256": catalog_ref["sha256"],
        "fixture_catalog_path": FIXTURE_CATALOG_REL, "fixture_catalog_sha256": output_id["fixture_catalog_ref"]["sha256"],
        "telemetry_layer_sha256": output_id["layer_ref"]["sha256"],
        "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"],
        "index_path": index_rel, "index_sha256": index_ref["sha256"],
        "qualification_receipt_path": "output-role-qualification.json", "qualification_receipt_sha256": qual_ref["sha256"],
        "account": candidate["account"], "region": candidate["region"],
    }
    role_path = role_root / "qualified-output-role.json"
    _write_json(role_path, role_doc)
    role_ref = {"path": "qualified-output-role.json", "bytes": role_path.stat().st_size,
                "sha256": sha_file(role_path)}
    # Import and call the existing strict validator from the isolated tree.
    python_root = role_root / "python"
    sys.path.insert(0, str(python_root))
    for module_name in ("worker_roles", "output_fixture_contract"):
        sys.modules.pop(module_name, None)
    spec = importlib.util.spec_from_file_location("worker_roles", python_root / "worker_roles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    role = module.load_output_role(role_root, json.loads((role_root / CONFIG_REL).read_bytes()),
                                   Path(role_ref["path"]), main_identity=candidate["main_identity"])
    fail(role.get("role") == "output" and len(role.get("catalog", {})) == 12
         and sorted(role.get("functions", {})) == MEMORIES, "STRICT_OUTPUT_ROLE_LOADER_RESULT")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare-deployment", action="store_true")
    mode.add_argument("--finalize", action="store_true")
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--candidate-ref", type=Path)
    parser.add_argument("--index-ref", type=Path)
    parser.add_argument("--readbacks-ref", type=Path)
    parser.add_argument("--root-review-ref", type=Path)
    args = parser.parse_args(argv)
    if args.prepare_deployment:
        result = prepare(CAP, args.destination)
    else:
        if not (args.candidate_ref and args.index_ref and args.readbacks_ref and args.root_review_ref):
            raise ValueError("OUTPUT_LIVE_READBACKS_REQUIRED")
        candidate_ref, _ = read_json(CAP, args.candidate_ref.relative_to(CAP).as_posix())
        # Path flags name ref documents; their contents are the byte-bound refs.
        index_ref = read_json(CAP, args.index_ref.relative_to(CAP).as_posix())[0]
        readbacks_ref = read_json(CAP, args.readbacks_ref.relative_to(CAP).as_posix())[0]
        root_review_ref = read_json(CAP, args.root_review_ref.relative_to(CAP).as_posix())[0]
        result = finalize(CAP, candidate_ref, index_ref=index_ref, readbacks_ref=readbacks_ref,
                          root_review_ref=root_review_ref, destination=args.destination)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
