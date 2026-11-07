#!/usr/bin/env python3
"""Offline semantic audit for the retained T7 local T01 SF1 artifact.

This audits extracted GitHub artifact members already present on disk. It does
not contact GitHub, S3, AWS, Lambda, or the worker. The GitHub artifact ZIP
bodies were not retained, so this verifies the extracted member set and its
internal identities; it does not claim to recompute GitHub's ZIP digest.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import zipfile


HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
sys.path.insert(0, str(CAP / "python"))
CANDIDATE = CAP / "Q/current-t01-bootstrap-witness-v7"
RUN_ROOT = CANDIDATE / "successful-run-42355289677"
MAIN_ARTIFACT = RUN_ROOT / "artifacts/current-t01-bootstrap-witness-v7-42355289677"
FETCH_ARTIFACT = RUN_ROOT / "artifacts/current-t01-fetch-receipts-v7-42355289677"
EXPECTED = {
    "run_id": "42355289677",
    "run_attempt": "1",
    "head_sha": "1d536ceea9e9ee15bc36b86034cb3eaa6201d447",
    "repository": "Harsh23Kashyap/Odyssey",
    "branch": "codex/lambda-granular-v3-r10",
    "event": "workflow_dispatch",
    "main_artifact_id": 13566924947,
    "main_artifact_name": "current-t01-bootstrap-witness-v7-42355289677",
    "main_artifact_bytes": 10021482,
    "main_artifact_digest": "17ec203b01ace89cf6eb3ffe6fc55d5fb4ef53be16cf8978cf994735f7b90f26",
    "fetch_artifact_id": 13567480917,
    "fetch_artifact_name": "current-t01-fetch-receipts-v7-42355289677",
    "fetch_artifact_bytes": 1921,
    "fetch_artifact_digest": "e31d644ff98949d6750a10488918e73e9b2402e1d297f387fbc1bd6a46463283",
}
ROOT_REVIEW_SHA256 = "bc368a2b3ab2429041cf63a40deca2dc2382b1632b5da06c2bbc777ee541fb8f"
CONTRACT_SHA256 = "b6a4ffaaed5a3abe1e4442e4c6ae1a8fcc8e8b70bd9702986e4e3d2379b64812"
PLAN_SHA256 = "0c2006bdefd7bc32d6834c3ab2b1b3700bbfb42cb63767be62380330cb369123"
BUCKET = "harsh-lambda-full-v1-356764711652"
SCOPE = "LOCAL_T01_SF1_FUNCTIONAL_ONLY"
RESULT_STATUS = "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA"
MEASURED_DIGEST_FIELDS = (
    "algorithm", "rows", "schema", "ordered_sha256", "sorted_row_hashes_sha256",
    "sum_sha256_mod_2_256", "second_sum_sha256_mod_2_256",
)
TOP_RESULT_FILES = {
    "docker.stderr.log", "docker.stdout.log",
    "hosted-run-provenance.json", "image-fetch.json", "input-fetch.json",
    "overlay-fetch.json", "terminal.json", "witness-v1.json",
}
CONTAINER_RESULT_FILES = {
    "extension.stderr.log", "fixture-status.json", "helper-capture-receipt.json",
    "helper-environment-artifacts.json", "observation.json", "runtime-response.json",
    "s3-events.json", "telemetry-envelope.json", "telemetry-events.json",
    "verified-s3-artifacts.json", "worker.stderr.log",
}
RECEIPT_NAMES = ("input-fetch.json", "image-fetch.json", "overlay-fetch.json")
EXPECTED_OBJECT_NAMES = {
    "input-fetch.json": "input",
    "image-fetch.json": "image",
    "overlay-fetch.json": "python_overlay",
}
EXPECTED_FETCH_KEYS = {
    "input": ("inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet",
              231669547, "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"),
    "image": ("campaigns/lambda-granular-v3-capture-r10/qualification/hosted-x86-phase-a-v1/"
              "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091/provided-al2023-linux-amd64-v1.tar",
              120753664, "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"),
    "python_overlay": ("campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-runtime-overlay-v1/"
                       "44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04/"
                       "8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12.tar.gz",
                       22739791, "8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12")
}


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_relpath(value: str) -> PurePosixPath:
    rel = PurePosixPath(value)
    need(not rel.is_absolute() and bool(rel.parts) and all(p not in ("", ".", "..") for p in rel.parts),
         "UNSAFE_RELATIVE_PATH")
    return rel


def checked_file(root: Path, relative: str) -> Path:
    rel = safe_relpath(relative)
    path = root.joinpath(*rel.parts)
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        need(not cursor.is_symlink(), "SYMLINK_PATH:" + relative)
    need(path.is_file(), "REGULAR_FILE_REQUIRED:" + relative)
    return path


def read_json(path: Path, limit: int = 64 * 1024 * 1024) -> tuple[bytes, object]:
    need(not path.is_symlink() and path.is_file(), "REGULAR_JSON_REQUIRED:" + str(path))
    raw = path.read_bytes()
    need(0 < len(raw) <= limit, "JSON_SIZE_LIMIT:" + path.name)
    return raw, json.loads(raw)


def digest_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ref_bytes(root: Path, ref: dict, code: str) -> tuple[Path, bytes]:
    need(isinstance(ref, dict) and set(("path", "bytes", "sha256")) <= set(ref), code + "_REF")
    path = checked_file(root, ref["path"])
    raw = path.read_bytes()
    need(len(raw) == ref["bytes"] and sha_bytes(raw) == ref["sha256"], code + "_IDENTITY")
    return path, raw


def import_from(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    need(spec is not None and spec.loader is not None, "IMPORT_SPEC:" + name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def expected_main_paths() -> set[str]:
    paths = set(TOP_RESULT_FILES)
    paths.update("container-results/" + name for name in CONTAINER_RESULT_FILES)
    paths.update(f"container-results/s3-objects/object-{i:04d}.bin" for i in range(1, 29))
    return paths


def inventory_tree(root: Path, expected_paths: set[str]) -> list[dict]:
    need(not root.is_symlink() and root.is_dir(), "ARTIFACT_DIRECTORY_REQUIRED:" + str(root))
    members = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError("ARTIFACT_SYMLINK:" + rel)
        if path.is_dir():
            continue
        need(path.is_file(), "ARTIFACT_SPECIAL_FILE:" + rel)
        raw_size = path.stat().st_size
        need(raw_size <= 128 * 1024 * 1024, "ARTIFACT_MEMBER_SIZE:" + rel)
        members.append({"path": rel, "bytes": raw_size, "sha256": digest_file(path)})
    actual = {m["path"] for m in members}
    need(actual == expected_paths, "ARTIFACT_MEMBER_SET:" + str({"missing": sorted(expected_paths-actual),
                                                                "extra": sorted(actual-expected_paths)}))
    return members


def reject_sensitive_json_keys(value: object, path: str = "$") -> None:
    forbidden = {"authorization", "credential", "credentials", "secret", "presigned_url", "signed_url"}
    if isinstance(value, dict):
        for key, child in value.items():
            need(str(key).lower() not in forbidden, "SENSITIVE_JSON_FIELD:" + path + "." + str(key))
            reject_sensitive_json_keys(child, path + "." + str(key))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            reject_sensitive_json_keys(child, f"{path}[{i}]")


def check_review_and_sources() -> tuple[dict, dict, dict, list[dict]]:
    review_path = checked_file(CAP, "Q/current-t01-bootstrap-witness-v7/root-review-v7.json")
    review_raw, review = read_json(review_path)
    need(sha_bytes(review_raw) == ROOT_REVIEW_SHA256, "ROOT_REVIEW_PIN")
    need(review.get("schema") == "current-t01-bootstrap-local-root-review-v1" and
         review.get("status") == "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS", "ROOT_REVIEW_STATUS")
    need(review.get("local_execution_authorized") is True and review.get("ci_execution_authorized") is True,
         "ROOT_REVIEW_EXECUTION_SCOPE")
    need(review.get("expected_repository") == EXPECTED["repository"] and
         review.get("expected_ref") == "refs/heads/" + EXPECTED["branch"],
         "ROOT_REVIEW_REPOSITORY_REF")
    for flag in ("lambda_invoked", "campaign_admission", "benchmark_eligible", "performance_claim", "memory_qualification"):
        need(review.get(flag) is False, "ROOT_REVIEW_SCOPE:" + flag)
    contract_path = checked_file(CAP, "Q/current-t01-bootstrap-witness-v7/contract-v7.json")
    contract_raw, contract = read_json(contract_path)
    need(sha_bytes(contract_raw) == CONTRACT_SHA256 and review.get("contract_sha256") == CONTRACT_SHA256,
         "CONTRACT_PIN")
    plan_path = checked_file(CAP, "Q/current-t01-bootstrap-witness-v7/request-plan-v7.json")
    plan_raw, plan = read_json(plan_path)
    need(sha_bytes(plan_raw) == PLAN_SHA256 and plan.get("contract_sha256") == CONTRACT_SHA256,
         "REQUEST_PLAN_PIN")
    pinned = review.get("pinned_files")
    need(isinstance(pinned, dict) and pinned, "ROOT_REVIEW_PINNED_FILES")
    source_rows = []
    for name, ref in sorted(pinned.items()):
        path, raw = ref_bytes(CAP, ref, "ROOT_PINNED_" + name.upper())
        source_rows.append({"name": name, "path": ref["path"], "bytes": len(raw), "sha256": sha_bytes(raw)})
    need(contract.get("scope") == SCOPE and contract.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "CONTRACT_SCOPE")
    need(contract.get("input", {}).get("sha256") == EXPECTED_FETCH_KEYS["input"][2] and
         contract.get("input", {}).get("bytes") == EXPECTED_FETCH_KEYS["input"][1], "CONTRACT_INPUT")
    need(contract.get("current_w_build", {}).get("worker_zip_ref", {}).get("sha256") ==
         "3a752e0890675c609568b258d1b99e7b52bfd7aacfec9fde7c5d28b4c9f57f3b" and
         contract.get("current_w_build", {}).get("worker_elf", {}).get("sha256") ==
         "1124d184e1c5224b0da1b2a6de78536e5c766efe7489c609f7b547b662d1e994" and
         contract.get("current_w_build", {}).get("layer_zip_ref", {}).get("sha256") ==
         "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a", "W_BUILD_IDENTITY")
    return review, contract, plan, source_rows


def fetch_receipts(main_root: Path, fetch_root: Path, contract: dict, review: dict,
                   provenance: dict) -> list[dict]:
    run_refs = provenance.get("fetch_receipts")
    need(isinstance(run_refs, list) and len(run_refs) == 3, "PROVENANCE_FETCH_LIST")
    refs_by_name = {item.get("name"): item for item in run_refs if isinstance(item, dict)}
    need(set(refs_by_name) == set(RECEIPT_NAMES), "PROVENANCE_FETCH_NAMES")
    audited = []
    for filename in RECEIPT_NAMES:
        in_result = checked_file(main_root, filename)
        in_fetch_archive = checked_file(fetch_root, filename)
        a, b = in_result.read_bytes(), in_fetch_archive.read_bytes()
        need(a == b, "FETCH_RECEIPT_COPY_MISMATCH:" + filename)
        ref = refs_by_name[filename]
        need(ref.get("bytes") == len(a) and ref.get("sha256") == sha_bytes(a),
             "PROVENANCE_FETCH_RECEIPT_HASH:" + filename)
        receipt = json.loads(a)
        object_name = EXPECTED_OBJECT_NAMES[filename]
        expected_key, expected_size, expected_sha = EXPECTED_FETCH_KEYS[object_name]
        approved = review.get("presigned_sources", {}).get(object_name, {})
        need(approved.get("bucket") == BUCKET and approved.get("key") == expected_key and
             approved.get("bytes") == expected_size and approved.get("sha256") == expected_sha and
             approved.get("host") == "s3.us-west-1.amazonaws.com" and
             approved.get("max_presigned_lifetime_seconds") == 900,
             "ROOT_REVIEW_FETCH_BINDING:" + filename)
        need(receipt.get("object") == object_name and receipt.get("key") == expected_key and
             receipt.get("bytes") == expected_size and receipt.get("sha256") == expected_sha and
             receipt.get("status") == "FULL_OBJECT_SHA256_VERIFIED" and
             receipt.get("aws_credentials_used") is False and
             receipt.get("lambda_invoked") is False and
             receipt.get("request_url_recorded") is False, "FETCH_RECEIPT_CONTENT:" + filename)
        need(ref.get("object") == object_name and ref.get("key") == expected_key and
             ref.get("object_bytes") == expected_size and ref.get("object_sha256") == expected_sha,
             "PROVENANCE_FETCH_BINDING:" + filename)
        audited.append({"name": filename, "bytes": len(a), "sha256": sha_bytes(a),
                        "object": object_name, "key": expected_key,
                        "object_bytes": expected_size, "object_sha256": expected_sha,
                        "duplicate_artifact_copy_equal": True})
    return audited


def check_official_run_metadata() -> dict:
    _, meta = read_json(RUN_ROOT / "official-metadata-v1.json", 2 * 1024 * 1024)
    need(meta.get("schema") == "t7-official-success-artifact-metadata-v1", "OFFICIAL_METADATA_SCHEMA")
    need(meta.get("transport_zip_bodies_retained") is False, "OFFICIAL_METADATA_ZIP_RETENTION_STATE")
    run = meta.get("run", {})
    need(run.get("id") == int(EXPECTED["run_id"]) and run.get("run_attempt") == 1 and
         run.get("head_sha") == EXPECTED["head_sha"] and run.get("head_branch") == EXPECTED["branch"] and
         run.get("event") == EXPECTED["event"] and run.get("conclusion") == "success" and
         run.get("status") == "completed" and run.get("path") == ".github/workflows/edinburgh-granular-v3-current-bootstrap.yml" and
         run.get("repository", {}).get("full_name") == EXPECTED["repository"], "OFFICIAL_RUN_IDENTITY")
    artifact_rows = meta.get("artifacts")
    need(isinstance(artifact_rows, list) and len(artifact_rows) == 2, "OFFICIAL_ARTIFACTS")
    by_id = {row.get("id"): row for row in artifact_rows}
    expected_rows = ((EXPECTED["main_artifact_id"], EXPECTED["main_artifact_name"],
                      EXPECTED["main_artifact_bytes"], EXPECTED["main_artifact_digest"]),
                     (EXPECTED["fetch_artifact_id"], EXPECTED["fetch_artifact_name"],
                      EXPECTED["fetch_artifact_bytes"], EXPECTED["fetch_artifact_digest"]))
    for artifact_id, name, size, digest in expected_rows:
        row = by_id.get(artifact_id)
        need(isinstance(row, dict) and row.get("name") == name and row.get("size_in_bytes") == size and
             row.get("digest") == "sha256:" + digest and row.get("expired") is False and
             row.get("workflow_run", {}).get("id") == int(EXPECTED["run_id"]) and
             row.get("workflow_run", {}).get("head_sha") == EXPECTED["head_sha"],
             "OFFICIAL_ARTIFACT_IDENTITY:" + name)
    return {"run_id": EXPECTED["run_id"], "run_attempt": EXPECTED["run_attempt"],
            "head_sha": EXPECTED["head_sha"], "event": EXPECTED["event"],
            "conclusion": "success", "metadata_status": run["status"],
            "artifact_ids": [EXPECTED["main_artifact_id"], EXPECTED["fetch_artifact_id"]],
            "api_archive_digest_verified_from_metadata_only": True,
            "raw_download_zip_bodies_retained": False}


def hash_zip_member(archive_path: Path, member: str) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with zipfile.ZipFile(archive_path) as archive:
        with archive.open(member, "r") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                size += len(block)
                h.update(block)
    return size, h.hexdigest()


def check_worker_build(contract: dict) -> dict:
    build = contract["current_w_build"]
    build_path, build_raw = ref_bytes(CAP, build["build_manifest_ref"], "W_BUILD_MANIFEST")
    build_doc = json.loads(build_raw)
    need(build_doc.get("schema") == "isolated-current-output-w-build-v1" and
         build_doc.get("status") == "BUILT_TESTED_NOT_QUALIFIED" and
         build_doc.get("main_source_mutated") is False and
         build_doc.get("helper_recompiled") is False, "W_BUILD_MANIFEST_SCOPE")
    need(build.get("build_status") == build_doc["status"] and
         build.get("worker_elf", {}).get("sha256") == build_doc.get("worker_elf", {}).get("sha256") and
         build.get("worker_elf", {}).get("bytes") == build_doc.get("worker_elf", {}).get("bytes") and
         build.get("worker_elf", {}).get("machine") == build_doc.get("worker_elf", {}).get("machine") and
         build.get("worker_zip_ref", {}).get("sha256") == build_doc.get("worker_zip_sha256") and
         build.get("layer_zip_ref", {}).get("sha256") == build_doc.get("layer_sha256") and
         build.get("helper_sha256") == build_doc.get("helper_sha256") and
         build.get("launcher_sha256") == build_doc.get("launcher_sha256") and
         build.get("source_manifest_sha256") == build_doc.get("output_source_manifest_sha256"),
         "W_BUILD_CONTRACT_MANIFEST_JOIN")
    worker_zip, worker_zip_raw = ref_bytes(CAP, build["worker_zip_ref"], "W_WORKER_ZIP")
    layer_zip, layer_zip_raw = ref_bytes(CAP, build["layer_zip_ref"], "W_LAYER_ZIP")
    with zipfile.ZipFile(worker_zip) as archive:
        worker_names = archive.namelist()
    with zipfile.ZipFile(layer_zip) as archive:
        layer_names = archive.namelist()
    need(worker_names == ["bootstrap"], "W_WORKER_ZIP_MEMBER_SET")
    need(layer_names == ["extensions/granular-telemetry",
                         "granular-telemetry/telemetry-extension",
                         "granular-telemetry/musl-COPYRIGHT.txt"], "W_LAYER_ZIP_MEMBER_SET")
    elf_bytes, elf_sha = hash_zip_member(worker_zip, "bootstrap")
    helper_bytes, helper_sha = hash_zip_member(layer_zip, "granular-telemetry/telemetry-extension")
    launcher_bytes, launcher_sha = hash_zip_member(layer_zip, "extensions/granular-telemetry")
    need(elf_bytes == build["worker_elf"]["bytes"] and elf_sha == build["worker_elf"]["sha256"] and
         helper_sha == build["helper_sha256"] and launcher_sha == build["launcher_sha256"],
         "W_BUILD_INNER_BINARY_HASHES")
    with zipfile.ZipFile(worker_zip) as archive, archive.open("bootstrap") as stream:
        header = stream.read(20)
    need(len(header) == 20 and header[:4] == b"\x7fELF" and header[4] == 2 and
         header[5] == 1 and int.from_bytes(header[18:20], "little") == 62,
         "W_WORKER_ELF_HEADER_X86_64")
    return {"build_manifest": {"path": build["build_manifest_ref"]["path"],
                               "bytes": len(build_raw), "sha256": sha_bytes(build_raw),
                               "status": build_doc["status"]},
            "worker_zip": {"path": build["worker_zip_ref"]["path"], "bytes": len(worker_zip_raw),
                           "sha256": sha_bytes(worker_zip_raw), "members": worker_names},
            "worker_elf_member": {"member": "bootstrap", "bytes": elf_bytes,
                                  "sha256": elf_sha, "machine": "EM_X86_64"},
            "telemetry_layer_zip": {"path": build["layer_zip_ref"]["path"],
                                    "bytes": len(layer_zip_raw), "sha256": sha_bytes(layer_zip_raw),
                                    "members": layer_names},
            "telemetry_helper_member": {"member": "granular-telemetry/telemetry-extension",
                                        "bytes": helper_bytes, "sha256": helper_sha},
            "telemetry_launcher_member": {"member": "extensions/granular-telemetry",
                                          "bytes": launcher_bytes, "sha256": launcher_sha}}


def check_result(main_root: Path, fetch_root: Path, contract: dict, plan: dict,
                 review: dict, source_rows: list[dict], provenance: dict) -> dict:
    witness_raw, witness = read_json(checked_file(main_root, "witness-v1.json"))
    terminal_raw, terminal = read_json(checked_file(main_root, "terminal.json"))
    provenance_raw, prov = read_json(checked_file(main_root, "hosted-run-provenance.json"))
    need(prov == provenance, "PROVENANCE_CHANGED_DURING_AUDIT")
    need(witness.get("schema") == "current-t01-sf1-bootstrap-witness-result-v1" and
         witness.get("status") == RESULT_STATUS and witness.get("scope") == SCOPE, "WITNESS_SCOPE")
    need(terminal.get("status") == "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA" and terminal.get("scope") == SCOPE and
         terminal.get("witness_sha256") == sha_bytes(witness_raw), "TERMINAL_WITNESS_JOIN")
    for obj, flags, code in ((witness.get("claims", {}),
                              ("lambda_invoked", "campaign_admission", "benchmark_eligible", "performance_claim",
                               "lambda_memory_qualified", "tpch_scale_factor_qualification"), "WITNESS"),
                             (witness.get("runtime", {}), ("lambda_invoked", "campaign_ledger_written"), "RUNTIME"),
                             (terminal, ("lambda_invoked", "campaign_admission", "benchmark_eligible"), "TERMINAL"),
                             (prov.get("claims", {}), ("lambda_invoked", "campaign_admission",
                                                       "performance_qualification", "memory_qualification"), "PROVENANCE")):
        for flag in flags:
            need(obj.get(flag) is False, code + "_SCOPE:" + flag)
    need(witness.get("claims", {}).get("local_bootstrap_t01_functional") is True and
         witness.get("runtime", {}).get("invocation_count") == 1 and
         witness.get("runtime", {}).get("transport") == "LOCAL_LOOPBACK_RUNTIME_API" and
         witness.get("runtime", {}).get("simulated_memory_env_mb") == 1769 and
         witness.get("runtime", {}).get("local_container_memory_limit_bytes") ==
         contract["local_fixture"]["container_memory_limit_bytes"], "LOCAL_ONLY_RESULT")
    need(all(value is False for value in plan.get("external_effects", {}).values()),
         "REQUEST_PLAN_EXTERNAL_EFFECT_FLAGS")

    case = contract["case"]
    request = plan["request"]
    identity = {"campaign_id": contract["campaign_id"], "cell_id": case["cell_id"],
                "attempt_id": case["attempt_id"], "request_id": case["request_id"],
                "block": case["block"]}
    need(request.get("campaign_id") == identity["campaign_id"] and
         request.get("cell_id") == identity["cell_id"] and
         request.get("auxiliary_cell_id") == identity["cell_id"] and
         request.get("attempt_id") == identity["attempt_id"] and
         request.get("artifact_prefix", "").endswith("/" + identity["attempt_id"]) and
         request.get("block") == identity["block"] and request.get("mode") == "auxiliary" and
         isinstance(request.get("spec"), dict) and
         request["spec"].get("memory_mb") == case["memory_mb_env"] and
         request["spec"].get("scale_factor") == case["scale_factor"] and
         request["spec"].get("target_partitions") == case["target_partitions"],
         "REQUEST_PLAN_IDENTITY")
    expected_cell = {"cell_id": identity["cell_id"], "scale_factor": 1, "memory_mb": 1769,
                     "target_partitions": 1, "rows": 6001215}
    need(witness.get("cell") == expected_cell and witness.get("input") ==
         {k: v for k, v in contract["input"].items() if k != "source_path"} and
         witness.get("reference") == contract.get("reference"), "WITNESS_INPUT_CELL")
    result = witness.get("result", {})
    need(result.get("query_success") is True and result.get("correctness_success") is True and
         result.get("reference_match") is True and result.get("rows") == 6001215, "WITNESS_RESULT")

    container = main_root / "container-results"
    status_raw, status = read_json(checked_file(main_root, "container-results/fixture-status.json"))
    obs_raw, observation = read_json(checked_file(main_root, "container-results/observation.json"))
    response_raw, response = read_json(checked_file(main_root, "container-results/runtime-response.json"))
    need(status.get("status") == "SUCCEEDED" and status.get("network_mode") == "none" and
         status.get("actual_aws_credentials") is False and status.get("extension_exit_code") == 0 and
         status.get("worker_exit_code_after_response") == -15, "FIXTURE_STATUS")
    need(status.get("container_memory_limit_bytes") == 805306368 and
         contract["local_fixture"]["container_memory_limit_bytes"] == 2 * 1024 ** 3,
         "LOCAL_MEMORY_SCOPE_VALUES")
    need(status.get("request_id") == identity["request_id"] and
         status.get("attempt_id") == identity["attempt_id"], "FIXTURE_REQUEST_ATTEMPT")
    need(status.get("verified_artifact_count") == 23 and
         status.get("verified_successful_put_count") == 28, "FIXTURE_VERIFIED_PUT_COUNTS")
    for name in ("request_id", "attempt_id", "cell_id", "campaign_id", "block"):
        expected = identity.get(name)
        if name == "cell_id" and expected is None:
            expected = identity["cell_id"]
        need(response.get(name) == expected, "RESPONSE_IDENTITY:" + name)
        need(observation.get(name) == expected, "OBSERVATION_IDENTITY:" + name)
    need(response.get("query_success") is True and response.get("correctness_success") is True and
         observation.get("query_success") is True and observation.get("correctness_success") is True,
         "RUNTIME_RESPONSE_OBSERVATION_OUTCOME")
    need(response.get("function_error_type") is None and
         witness.get("s3", {}).get("remote_aws_worker_calls") == 0 and
         witness.get("s3", {}).get("input_get_count") == 1 and
         witness.get("s3", {}).get("all_puts_local_and_hash_verified") is True,
         "LOCAL_TRANSPORT_CLAIMS")
    need(status.get("runtime_response", {}).get("bytes") == len(response_raw) and
         status.get("runtime_response", {}).get("sha256") == sha_bytes(response_raw) and
         status.get("runtime_response", {}).get("query_success") is True and
         status.get("runtime_response", {}).get("correctness_success") is True, "STATUS_RESPONSE_JOIN")
    need(observation.get("scope") == "auxiliary_only_not_main_confirmation" and
         observation.get("platform_join_complete") is False and
         observation.get("actual_memory_mb") == 1769 and observation.get("archive_complete") is True and
         observation.get("trace_complete") is True, "OBSERVATION_SCOPE_COMPLETENESS")
    expected_ids = request.get("expected_identities", {})
    need(expected_ids == {
        "build": contract["current_w_build"]["worker_zip_ref"]["sha256"],
        "config": contract["config_sha256"],
        "data": contract["reference"]["input_manifest_sha256"],
        "reference": contract["reference"]["sha256"],
        "sql": contract["reference"]["sql_sha256"],
        "telemetry": contract["current_w_build"]["layer_zip_ref"]["sha256"],
    }, "REQUEST_EXPECTED_IDENTITIES")
    need(witness.get("identities") == {
        "worker_zip_sha256": contract["current_w_build"]["worker_zip_ref"]["sha256"],
        "worker_elf_sha256": contract["current_w_build"]["worker_elf"]["sha256"],
        "telemetry_layer_sha256": contract["current_w_build"]["layer_zip_ref"]["sha256"],
        "helper_sha256": contract["current_w_build"]["helper_sha256"],
        "launcher_sha256": contract["current_w_build"]["launcher_sha256"],
        "source_manifest_sha256": contract["current_w_build"]["source_manifest_sha256"],
    }, "WITNESS_BUILD_IDENTITIES")
    need(observation.get("identities") == expected_ids and observation.get("original_identities") == expected_ids,
         "OBSERVATION_IDENTITIES")
    need(len(observation.get("original_inputs", [])) == 1 and
         observation["original_inputs"][0].get("key") == contract["input"]["key"] and
         observation["original_inputs"][0].get("rows") == 6001215 and
         observation["original_inputs"][0].get("size_bytes") == contract["input"]["bytes"] and
         observation["original_inputs"][0].get("sha256") == contract["input"]["sha256"],
         "OBSERVATION_INPUT_IDENTITY")

    reference_json = json.loads(request["reference_json"])
    reference_digest = reference_json.get("digest")
    actual_digest = observation.get("digest")
    need(isinstance(reference_digest, dict) and isinstance(actual_digest, dict), "DIGEST_OBJECTS")
    need(all(actual_digest.get(field) == reference_digest.get(field) for field in MEASURED_DIGEST_FIELDS),
         "MEASURED_DIGEST_FIELDS")
    need(result.get("digest") == actual_digest, "WITNESS_OBSERVATION_DIGEST")
    reference_file = checked_file(CAP, contract["reference"]["path"])
    reference_file_raw = reference_file.read_bytes()
    need(len(reference_file_raw) == contract["reference"]["bytes"] and
         sha_bytes(reference_file_raw) == contract["reference"]["sha256"] and
         json.loads(reference_file_raw) == reference_json, "FROZEN_REFERENCE_IDENTITY")
    runner = import_from(checked_file(CAP, "Q/current-t01-bootstrap-witness-v7/run_local_t01_v7.py"),
                         "t7_runner_for_raw_audit")
    runner.validate_reference_digest(actual_digest, reference_digest)

    helper_raw, helper = read_json(checked_file(main_root, "container-results/helper-capture-receipt.json"))
    env_raw, env_artifacts = read_json(checked_file(main_root, "container-results/helper-environment-artifacts.json"))
    verified_raw, verified = read_json(checked_file(main_root, "container-results/verified-s3-artifacts.json"))
    events_raw, events = read_json(checked_file(main_root, "container-results/s3-events.json"))
    need(helper.get("status") == "COMPLETE" and helper.get("trace_complete") is True and
         helper.get("archive_complete") is True and helper.get("resources_complete") is True and
         helper.get("retained_chunks_complete") is True and helper.get("final_workspace_cleanup") is True and
         helper.get("errors") == [] and helper.get("attempt_id") == identity["attempt_id"] and
         helper.get("artifact_prefix") == request["artifact_prefix"], "HELPER_COMPLETENESS")
    need(env_artifacts.get("status") == "HELPER_ENVIRONMENT_UPLOADS_FULLY_JOINED_AND_SHA256_VERIFIED" and
         env_artifacts.get("global_capture_complete") is False and
         env_artifacts.get("request_id") == identity["request_id"], "HELPER_ENV_SCOPE")
    need(verified.get("status") == "ALL_SUCCESSFUL_PUTS_EXACTLY_MATCH_VERIFIED_ARTIFACTS" and
         verified.get("attempt_prefix") == request["artifact_prefix"] and
         verified.get("successful_put_count") == 28 and len(verified.get("attempt_artifacts", [])) == 23,
         "VERIFIED_PUT_MANIFEST")
    need(len(verified.get("helper_environment_keys", [])) == 5, "VERIFIED_ENV_KEY_COUNT")
    helper_module = import_from(CAP / "python/helper_capture.py", "t7_helper_capture_for_raw_audit")
    helper_module.validate_receipt({"attempt_id": identity["attempt_id"],
                                     "artifact_prefix": request["artifact_prefix"],
                                     "artifact_bucket": BUCKET},
                                    {"request_id": identity["request_id"]}, helper)
    helper_status_ref = status.get("helper_receipt", {})
    need(helper_status_ref.get("status") == helper["status"] and
         helper_status_ref.get("bytes") == len(helper_raw) and
         helper_status_ref.get("sha256") == sha_bytes(helper_raw), "FIXTURE_HELPER_RECEIPT_JOIN")

    env_rows = []
    env_rows.extend(env_artifacts.get("status_artifacts", []))
    for name in ("raw_batch",):
        if isinstance(env_artifacts.get(name), dict):
            env_rows.append(env_artifacts[name])
    env_keys = set(verified["helper_environment_keys"])
    need({row.get("key") for row in env_rows} == env_keys, "ENVIRONMENT_KEY_BINDING")
    attempt_rows = verified["attempt_artifacts"]
    expected_rows: dict[str, dict] = {}
    for row in attempt_rows:
        key = row.get("key")
        need(isinstance(key, str) and key.startswith(request["artifact_prefix"] + "/"),
             "ATTEMPT_PUT_PREFIX")
        need(key not in expected_rows, "DUPLICATE_VERIFIED_ATTEMPT_KEY")
        expected_rows[key] = row
    for row in env_rows:
        key = row.get("key")
        need(isinstance(key, str) and key not in expected_rows, "DUPLICATE_ENVIRONMENT_KEY")
        expected_rows[key] = row
    platform_record = env_artifacts.get("platform_record")
    need(isinstance(platform_record, dict), "PLATFORM_RECORD_REF")
    platform_key = platform_record.get("key")
    need(platform_key in expected_rows and expected_rows[platform_key].get("bytes") == platform_record.get("bytes") and
         expected_rows[platform_key].get("sha256") == platform_record.get("sha256") and
         expected_rows[platform_key].get("local_object_path") == platform_record.get("local_object_path"),
         "PLATFORM_RECORD_PUT_JOIN")
    need(set(expected_rows) == env_keys | {r.get("key") for r in attempt_rows}, "VERIFIED_KEY_UNION")

    object_dir = checked_file(main_root, "container-results/s3-objects/object-0001.bin").parent
    object_paths = sorted(p for p in object_dir.iterdir() if p.is_file())
    need(len(object_paths) == 28 and all(not p.is_symlink() for p in object_paths), "MOCK_OBJECT_MEMBER_COUNT")
    put_events = [event for event in events if event.get("method") == "PUT"]
    get_events = [event for event in events if event.get("method") == "GET"]
    need(len(put_events) == 28 and len(get_events) == 1 and
         len(events) == len(put_events) + len(get_events), "MOCK_S3_EVENT_COUNTS")
    need(status.get("s3_events") == events, "FIXTURE_STATUS_S3_EVENT_COPY")
    need(get_events[0].get("status") == 200 and get_events[0].get("bucket") == BUCKET and
         get_events[0].get("key") == contract["input"]["key"] and
         get_events[0].get("bytes") == contract["input"]["bytes"] and
         get_events[0].get("sha256") == contract["input"]["sha256"], "MOCK_INPUT_GET")
    event_by_key: dict[str, dict] = {}
    object_event_paths = set()
    for event in put_events:
        key = event.get("key")
        need(event.get("status") == 200 and event.get("bucket") == BUCKET and
             isinstance(key, str) and key not in event_by_key, "MOCK_PUT_EVENT")
        row = expected_rows.get(key)
        need(row is not None and row.get("bytes") == event.get("bytes") and
             row.get("sha256") == event.get("sha256"), "MOCK_PUT_EXPECTED_IDENTITY")
        path_value = event.get("path")
        match = re.fullmatch(r"/results/s3-objects/(object-[0-9]{4}\.bin)", path_value or "")
        need(match is not None, "MOCK_PUT_LOCAL_PATH")
        object_name = match.group(1)
        need(object_name not in object_event_paths, "MOCK_OBJECT_PATH_REUSED")
        object_event_paths.add(object_name)
        body_path = checked_file(main_root, "container-results/s3-objects/" + object_name)
        body_size = body_path.stat().st_size
        body_sha = digest_file(body_path)
        need(body_size == event.get("bytes") == row.get("bytes") and
             body_sha == event.get("sha256") == row.get("sha256"), "MOCK_PUT_BODY_HASH")
        need(row.get("local_object_path") == "/results/s3-objects/" + object_name,
             "VERIFIED_OBJECT_PATH")
        event_by_key[key] = event
    need(set(event_by_key) == set(expected_rows) and object_event_paths == {p.name for p in object_paths},
         "COMPLETE_PUT_CLOSURE")
    need(verified.get("successful_put_count") == len(event_by_key), "PUT_COUNT_EQUALS_CLOSURE")
    for ref in helper.get("artifacts", []):
        key = ref.get("key", ref.get("s3_key"))
        row = expected_rows.get(key)
        need(row is not None and row.get("bytes") == ref.get("bytes") and
             row.get("sha256") == ref.get("sha256"), "HELPER_ARTIFACT_PUT_JOIN")
        encoded_ack = ref.get("artifact_reference")
        ack = json.loads(encoded_ack) if isinstance(encoded_ack, str) else encoded_ack
        need(isinstance(ack, dict) and ack.get("outcome") == "ACKNOWLEDGED" and
             ack.get("bucket") == BUCKET and ack.get("key") == key and
             ack.get("bytes") == row.get("bytes") and ack.get("sha256") == row.get("sha256"),
             "HELPER_ARTIFACT_ACK_JOIN")
    for name in ("trace_index", "retained_chunks"):
        ref = helper.get(name, {})
        row = expected_rows.get(ref.get("key"))
        need(row is not None and row.get("bytes") == ref.get("bytes") and
             row.get("sha256") == ref.get("sha256"), "HELPER_" + name.upper() + "_PUT_JOIN")
    telemetry_envelope = json.loads(checked_file(main_root, "container-results/telemetry-envelope.json").read_bytes())
    telemetry_events = json.loads(checked_file(main_root, "container-results/telemetry-events.json").read_bytes())
    for label, rows in (("ENVELOPE", telemetry_envelope), ("EVENTS", telemetry_events)):
        need(isinstance(rows, list) and [r.get("type") for r in rows] ==
             ["platform.runtimeDone", "platform.report"] and
             all(r.get("record", {}).get("requestId") == identity["request_id"] for r in rows),
             "TELEMETRY_REQUEST_JOIN:" + label)

    # Reconstruct only the trace directory from the verified mock PUT bodies;
    # then invoke the repository's frozen binary trace reader and helper audits.
    with tempfile.TemporaryDirectory(prefix="t7-raw-audit-trace-") as tmp:
        trace_dir = Path(tmp)
        for key, row in expected_rows.items():
            suffix = key[len(request["artifact_prefix"]) + 1:] if key.startswith(request["artifact_prefix"] + "/") else ""
            if not suffix.startswith("trace/"):
                continue
            rel = safe_relpath(suffix)
            need(rel.parts[0] == "trace" and len(rel.parts) > 1, "TRACE_PREFIX_PATH")
            target = trace_dir.joinpath(*rel.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            local_path = row.get("local_object_path")
            match = re.fullmatch(r"/results/s3-objects/(object-[0-9]{4}\.bin)", local_path or "")
            need(match is not None, "TRACE_LOCAL_OBJECT_PATH")
            body = checked_file(main_root, "container-results/s3-objects/" + match.group(1))
            shutil.copyfile(body, target)
        trace_reader = import_from(CAP / "python/trace_reader.py", "t7_trace_reader_for_raw_audit")
        trace_audit = trace_reader.inspect(trace_dir, integrity_only=True)
        need(trace_audit.get("complete") is True and trace_audit.get("errors") == [] and
             trace_audit.get("events") is not None and
             trace_audit.get("identity_coverage", {}).get("complete") is True,
             "TRACE_READER_FULL_INTEGRITY")
        index_raw, index = read_json(trace_dir / "trace-index.json")
        need(index.get("invocation_id") == identity["attempt_id"] and
             index.get("complete") is True and index.get("attempted_events") == index.get("written_events") == trace_audit["events"],
             "TRACE_INDEX_INVOCATION_AND_COUNTS")
        journal_path = trace_dir / "retained-chunks.jsonl"
        retention_audit, retained_refs = helper_module.audit_retained_chunks(
            journal_path, index, {"artifact_prefix": request["artifact_prefix"], "artifact_bucket": BUCKET})
        need(retention_audit.get("complete") is True and retention_audit.get("chunk_count") ==
             helper.get("retained_chunk_count") == len(index.get("chunks", [])), "RAW_CHUNK_RETENTION_AUDIT")
        target_audit = helper_module.audit_target_samples(trace_dir / "target-process.jsonl", helper)
        need(target_audit.get("complete") is True and target_audit.get("errors") == [], "HELPER_TARGET_SAMPLE_AUDIT")
        artifacts_by_key = {row.get("key"): row for row in attempt_rows}
        receipt_key = request["artifact_prefix"] + "/trace/helper-capture-receipt.json"
        need(artifacts_by_key.get(receipt_key, {}).get("sha256") == sha_bytes(helper_raw) and
             artifacts_by_key.get(receipt_key, {}).get("bytes") == len(helper_raw), "HELPER_RECEIPT_PUT_JOIN")
        for ref in retained_refs:
            key = ref.get("key")
            row = expected_rows.get(key)
            need(row is not None and row.get("bytes") == ref.get("bytes") and
                 row.get("sha256") == ref.get("sha256"), "RETAINED_CHUNK_PUT_JOIN")

    return {
        "identity": identity,
        "worker_result": {"query_success": True, "correctness_success": True,
                          "rows": 6001215, "measured_digest_fields": list(MEASURED_DIGEST_FIELDS),
                          "measured_digest_match": True,
                          "digest_assurance": actual_digest.get("assurance"),
                          "reference_validation_strength": reference_digest.get("validation_strength")},
        "worker_identities": expected_ids,
        "helper": {"status": helper["status"], "trace_complete": helper["trace_complete"],
                   "archive_complete": helper["archive_complete"], "resources_complete": helper["resources_complete"],
                   "retained_chunk_count": helper["retained_chunk_count"],
                   "sample_rows_checked": target_audit["sample_count"],
                   "global_environment_capture_complete": env_artifacts["global_capture_complete"]},
        "trace_integrity": {"complete": trace_audit["complete"], "events": trace_audit["events"],
                            "unfinished_spans": trace_audit["unfinished_spans"],
                            "identity_coverage": trace_audit["identity_coverage"]},
        "put_closure": {"successful_puts": len(put_events), "attempt_artifact_refs": len(attempt_rows),
                        "environment_keys": len(env_keys), "all_local_bodies_hash_verified": True,
                        "one_input_get_hash_verified": True},
        "output_scope": {"platform_join_complete": observation["platform_join_complete"],
                         "fixture_status_declared_memory_limit_bytes": status["container_memory_limit_bytes"],
                         "worker_exit_code_after_response": status["worker_exit_code_after_response"],
                         "cleanup_note": "Pinned harness terminates the parked worker only after response and complete helper receipt; -15 records that post-response SIGTERM. Extension exits zero. There are 23 attempt artifact refs plus five environment keys, giving 28 successful PUTs.",
                         "outer_docker_memory_cap_bytes": contract["local_fixture"]["container_memory_limit_bytes"],
                         "memory_field_note": "fixture-status declares 768 MiB inside the harness; the runner pins the outer Docker cap at 2 GiB. Neither is Lambda memory qualification.",
                         "lambda_invoked": False, "campaign_admission": False,
                         "benchmark_eligible": False, "performance_claim": False,
                         "memory_qualification": False, "tpch_scale_factor_qualification": False},
        "raw_artifact_member_hashes": inventory_tree(main_root, expected_main_paths()),
        "fetch_receipts": fetch_receipts(main_root, FETCH_ARTIFACT, contract, review, provenance),
        "root_review_sha256": ROOT_REVIEW_SHA256,
        "contract_sha256": CONTRACT_SHA256,
        "request_plan_sha256": PLAN_SHA256,
        "source_pins_verified": source_rows,
        "download_limitations": {"github_zip_bodies_retained": False,
                                  "outer_artifact_digests_from_official_api_metadata_only": True,
                                  "worker_rows_projected": ["l_orderkey"],
                                  "all_16_input_columns_not_claimed_as_checked": True},
    }


def audit(output: Path) -> dict:
    need(output.resolve() not in (MAIN_ARTIFACT.resolve(), FETCH_ARTIFACT.resolve()), "OUTPUT_MUST_BE_SEPARATE")
    review, contract, plan, source_rows = check_review_and_sources()
    worker_build = check_worker_build(contract)
    official = check_official_run_metadata()
    need(MAIN_ARTIFACT.is_dir() and FETCH_ARTIFACT.is_dir(), "DOWNLOADED_ARTIFACTS_REQUIRED")
    main_members = inventory_tree(MAIN_ARTIFACT, expected_main_paths())
    fetch_expected = set(RECEIPT_NAMES)
    fetch_members = inventory_tree(FETCH_ARTIFACT, fetch_expected)
    provenance_raw, provenance = read_json(checked_file(MAIN_ARTIFACT, "hosted-run-provenance.json"))
    need(provenance.get("status") == "HOSTED_T01_RESULT_CLOSED_NOT_CAMPAIGN_ADMISSION" and
         provenance.get("scope") == SCOPE, "HOSTED_PROVENANCE_SCOPE")
    review_ref = provenance.get("root_review", {})
    need(review_ref == {"path": "Q/current-t01-bootstrap-witness-v7/root-review-v7.json",
                        "bytes": 7806, "sha256": ROOT_REVIEW_SHA256}, "PROVENANCE_ROOT_REVIEW_REF")
    witness_ref = provenance.get("result", {}).get("witness", {})
    terminal_ref = provenance.get("result", {}).get("terminal", {})
    need(witness_ref.get("path") == "witness-v1.json" and
         witness_ref.get("bytes") == (MAIN_ARTIFACT / "witness-v1.json").stat().st_size and
         witness_ref.get("sha256") == digest_file(MAIN_ARTIFACT / "witness-v1.json") and
         terminal_ref.get("path") == "terminal.json" and
         terminal_ref.get("bytes") == (MAIN_ARTIFACT / "terminal.json").stat().st_size and
         terminal_ref.get("sha256") == digest_file(MAIN_ARTIFACT / "terminal.json"),
         "PROVENANCE_RESULT_REFS")
    hosted_run = provenance.get("hosted_run", {})
    need(hosted_run == {"repository": EXPECTED["repository"], "ref": "refs/heads/" + EXPECTED["branch"],
                        "sha": EXPECTED["head_sha"], "run_id": EXPECTED["run_id"],
                        "run_attempt": EXPECTED["run_attempt"],
                        "workflow": "Current W bootstrap T01 local SF1 functional witness (candidate v7)",
                        "event_name": EXPECTED["event"]}, "HOSTED_PROVENANCE_RUN_JOIN")
    result = check_result(MAIN_ARTIFACT, FETCH_ARTIFACT, contract, plan, review, source_rows, provenance)
    reject_sensitive_json_keys(provenance)
    result["official_run_metadata"] = official
    result["worker_build_artifacts"] = worker_build
    result["provenance_sha256"] = sha_bytes(provenance_raw)
    result["member_inventory"] = {"main_artifact_members": main_members,
                                  "main_artifact_member_count": len(main_members),
                                  "main_artifact_raw_member_bytes": sum(m["bytes"] for m in main_members),
                                  "fetch_artifact_members": fetch_members,
                                  "fetch_artifact_member_count": len(fetch_members),
                                  "fetch_artifact_raw_member_bytes": sum(m["bytes"] for m in fetch_members)}
    return {"schema": "t7-raw-semantic-audit-v1", "status": "OFFLINE_RAW_ARTIFACT_AUDIT_PASSED_LOCAL_FUNCTIONAL_ONLY",
            "scope": SCOPE, "run": EXPECTED["run_id"], "head_sha": EXPECTED["head_sha"],
            "campaign_admission": False, "deployment_authorized": False,
            "lambda_invoked": False, "proof": result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="new Q-only output directory; must not overlap downloaded inputs")
    args = parser.parse_args()
    output = args.output.resolve()
    q_root = (CAP / "Q").resolve()
    need(output != q_root and output.is_relative_to(q_root), "OUTPUT_MUST_BE_UNDER_Q")
    cursor = output
    while cursor != q_root:
        need(not cursor.is_symlink(), "OUTPUT_PATH_SYMLINK")
        cursor = cursor.parent
    need(not output.exists(), "OUTPUT_ALREADY_EXISTS")
    result = audit(output)
    args.output = output
    args.output.mkdir(parents=True, exist_ok=False)
    proof_raw = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    members = result["proof"]["member_inventory"]
    members_raw = (json.dumps({"schema": "t7-raw-artifact-member-inventory-v1",
                               "run_id": EXPECTED["run_id"], "head_sha": EXPECTED["head_sha"],
                               **members}, sort_keys=True, indent=2) + "\n").encode()
    (args.output / "proof-v1.json").write_bytes(proof_raw)
    (args.output / "members-v1.json").write_bytes(members_raw)
    print(json.dumps({"status": result["status"], "proof_bytes": len(proof_raw),
                      "proof_sha256": sha_bytes(proof_raw), "members_bytes": len(members_raw),
                      "members_sha256": sha_bytes(members_raw)}, sort_keys=True))


if __name__ == "__main__":
    main()
