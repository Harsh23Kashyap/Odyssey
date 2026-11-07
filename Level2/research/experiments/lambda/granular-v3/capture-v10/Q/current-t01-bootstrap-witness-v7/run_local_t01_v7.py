#!/usr/bin/env python3
"""Bounded local T01 runner; never invokes a Lambda or campaign controller."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import time
import zipfile

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[1]
IMAGE_ID = "sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
TLS_HELPER = CAP / "evidence/qualification/current-output-w-registered-qualification-v13/tls_fixture_v1.py"
TLS_HELPER_SHA = "2a529ad99d69d98aa75a5cd8a964e86a056c02f18ac0e5464375005d0b69b69b"
MAX_RESULT_BYTES = 512 * 1024 * 1024
MAX_OBJECTS = {"input": (231669547, "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"),
               "image": (120753664, "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"),
               "python_overlay": (22739791, "8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12")}
MEASURED_DIGEST_FIELDS = (
    "algorithm", "rows", "schema", "ordered_sha256", "sorted_row_hashes_sha256",
    "sum_sha256_mod_2_256", "second_sum_sha256_mod_2_256",
)
REFERENCE_DIGEST_POLICY = {
    "float_policy": "UNSUPPORTED_TOLERANT_VALIDATION",
    "sorted_hash_protocol": {
        "algorithm": "external_merge_fixed32_bytes",
        "chunk_rows": 262144,
        "duplicates": "preserved",
        "temporary_spools": "removed_after_successful_digest",
    },
    "validation_strength": "PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING",
}


def need(value: bool, code: str) -> None:
    if not value:
        raise ValueError(code)


def validate_reference_digest(actual: dict, reference: dict) -> None:
    if not isinstance(actual, dict) or not isinstance(reference, dict):
        raise ValueError("T01_DIGEST_OBJECT_REQUIRED")
    if any(key not in actual or key not in reference for key in MEASURED_DIGEST_FIELDS):
        raise ValueError("T01_MEASURED_DIGEST_FIELD_MISSING")
    if any(actual[key] != reference[key] for key in MEASURED_DIGEST_FIELDS):
        raise ValueError("T01_FULL_SF1_MEASURED_DIGEST_MISMATCH")
    if any(reference.get(key) != expected for key, expected in REFERENCE_DIGEST_POLICY.items()):
        raise ValueError("T01_REFERENCE_DIGEST_POLICY_MISMATCH")
    if actual.get("assurance") != "PROBABILISTIC_DIGEST_SCREENING_ONLY" or \
            actual.get("exact_types_supported") is not True:
        raise ValueError("T01_ACTUAL_DIGEST_ASSURANCE_MISMATCH")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def regular(path: Path) -> Path:
    need(not path.is_symlink() and path.is_file(), "REGULAR_FILE_REQUIRED:" + str(path))
    return path


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    need(spec is not None and spec.loader is not None, "MODULE_LOAD:" + name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def parse_request_fields(source_raw: bytes) -> tuple[list[str], list[str], list[str], dict[str, str]]:
    source_text = source_raw.decode("utf-8")
    match = re.search(r"#\[derive\(Deserialize\)\]\s*#\[serde\(deny_unknown_fields\)\]\s*struct Request\s*\{([^}]*)\}", source_text, re.S)
    if not match:
        raise ValueError("WORKER_REQUEST_STRUCT_NOT_FOUND")
    fields, required, defaulted, types = [], [], [], {}
    default_next = False
    for line in match.group(1).splitlines():
        if "#[serde(default" in line:
            default_next = True
            continue
        field = re.match(r"\s*(\w+)\s*:\s*(.+?),\s*$", line)
        if field:
            name, rust_type = field.group(1), field.group(2).strip()
            fields.append(name)
            types[name] = rust_type
            (defaulted if default_next else required).append(name)
            default_next = False
    if not fields:
        raise ValueError("WORKER_REQUEST_FIELDS_EMPTY")
    return fields, required, defaulted, types


def verify_worker_request_schema(root: Path, contract: dict, review_files: dict) -> None:
    """Re-derive the request allowlist from the hash-pinned frozen Rust source."""
    schema = contract.get("worker_request_schema")
    need(isinstance(schema, dict) and schema.get("schema") ==
         "frozen-worker-request-serde-allowlist-v1" and
         schema.get("status") == "DERIVED_FROM_CURRENT_FROZEN_DENY_UNKNOWN_FIELDS_REQUEST" and
         schema.get("deny_unknown_fields") is True and
         schema.get("nested_request_id_supported") is False,
         "WORKER_REQUEST_SCHEMA_CONTRACT")
    freeze_ref = schema.get("source_freeze_ref")
    freeze_path = root / "evidence/source/freeze.json"
    freeze_raw = regular(freeze_path).read_bytes()
    need(freeze_ref == {"path": "evidence/source/freeze.json", "bytes": len(freeze_raw),
                        "sha256": hashlib.sha256(freeze_raw).hexdigest()},
         "WORKER_FREEZE_IDENTITY")
    need(review_files.get("worker_source_freeze") == freeze_ref,
         "ROOT_REVIEW_FILE_PIN:worker_source_freeze")
    freeze = json.loads(freeze_raw)
    row = next((item for item in freeze.get("artifacts", [])
                if item.get("path") == "src/bin/bootstrap.rs"), None)
    need(isinstance(row, dict) and row == schema.get("source_freeze_artifact"),
         "WORKER_SOURCE_FREEZE_ROW")
    source_path = root / row["path"]
    cas_path = root / row["archived_path"]
    source_raw = regular(source_path).read_bytes()
    cas_raw = regular(cas_path).read_bytes()
    source_ref = {"path": row["path"], "bytes": len(source_raw), "sha256": hashlib.sha256(source_raw).hexdigest()}
    cas_ref = {"path": row["archived_path"], "bytes": len(cas_raw), "sha256": hashlib.sha256(cas_raw).hexdigest()}
    need(len(source_raw) == row["bytes"] and source_ref["sha256"] == row["sha256"] and
         cas_raw == source_raw and len(cas_raw) == row["bytes"], "WORKER_SOURCE_CAS_IDENTITY")
    need(review_files.get("worker_source") == source_ref and
         review_files.get("worker_source_cas") == cas_ref,
         "ROOT_REVIEW_FILE_PIN:worker_source")
    fields, required, defaulted, types = parse_request_fields(source_raw)
    need(schema.get("fields") == fields and schema.get("required_fields") == required and
         schema.get("defaulted_fields") == defaulted and schema.get("field_types") == types and
         schema.get("allowlist_semantics") == "CONSERVATIVE_PARENT_FREEZE_SUBSET" and "request_id" not in fields,
         "WORKER_REQUEST_SCHEMA_SOURCE_DRIFT")

    compiled = contract.get("compiled_worker_request_schema")
    need(isinstance(compiled, dict) and compiled.get("schema") ==
         "compiled-w-worker-request-serde-allowlist-v1" and
         compiled.get("status") == "DERIVED_FROM_PINNED_BUILT_SOURCE_MANIFEST_AND_OVERLAY" and
         compiled.get("deny_unknown_fields") is True,
         "COMPILED_WORKER_REQUEST_SCHEMA_CONTRACT")
    manifest_ref = compiled.get("source_manifest_ref")
    manifest_path = root / "evidence/qualification/current-output-w-hosted-v5/run-42274009589-functional-diagnosis-v2/reconstructed-source-manifest-candidate-v2.json"
    manifest_raw = regular(manifest_path).read_bytes()
    manifest_actual_ref = {"path": str(manifest_path.relative_to(root)), "bytes": len(manifest_raw),
                           "sha256": hashlib.sha256(manifest_raw).hexdigest()}
    need(manifest_ref == manifest_actual_ref and review_files.get("compiled_w_source_manifest") == manifest_actual_ref and
         contract.get("current_w_build", {}).get("source_manifest_sha256") == manifest_actual_ref["sha256"],
         "COMPILED_WORKER_MANIFEST_IDENTITY")
    manifest = json.loads(manifest_raw)
    wrow = next((item for item in manifest.get("files", [])
                 if item.get("path") == "src/bin/bootstrap.rs"), None)
    need(isinstance(wrow, dict) and wrow == compiled.get("source_manifest_artifact_row"),
         "COMPILED_WORKER_MANIFEST_ROW")
    wsource_path = root / "evidence/qualification/current-output-w-rebuild-v1/source-overlay-v3/src/bin/bootstrap.rs"
    wsource_raw = regular(wsource_path).read_bytes()
    wsource_ref = {"path": str(wsource_path.relative_to(root)), "bytes": len(wsource_raw),
                   "sha256": hashlib.sha256(wsource_raw).hexdigest()}
    need(wsource_ref == compiled.get("source_file_ref") and
         review_files.get("compiled_w_worker_source") == wsource_ref and
         wrow.get("bytes") == len(wsource_raw) and wrow.get("sha256") == wsource_ref["sha256"] and
         stat.S_IMODE(wsource_path.stat().st_mode) == wrow.get("mode"),
         "COMPILED_WORKER_SOURCE_IDENTITY")
    wfields, wrequired, wdefaulted, wtypes = parse_request_fields(wsource_raw)
    need(compiled.get("fields") == wfields and compiled.get("required_fields") == wrequired and
         compiled.get("defaulted_fields") == wdefaulted and compiled.get("field_types") == wtypes and
         "request_id" not in wfields,
         "COMPILED_WORKER_REQUEST_SCHEMA_SOURCE_DRIFT")
    added = [name for name in wfields if name not in fields]
    removed = [name for name in fields if name not in wfields]
    type_changes = {name: {"parent": types[name], "compiled": wtypes[name]}
                    for name in fields if name in wtypes and types[name] != wtypes[name]}
    default_changes = {name: {"parent_defaulted": name in defaulted,
                              "compiled_defaulted": name in wdefaulted}
                       for name in fields if (name in defaulted) != (name in wdefaulted)}
    expected_delta = {"added_fields": ["output_fixture"], "removed_fields": [],
                      "type_changes": {}, "default_changes": {}}
    need(compiled.get("parent_freeze_delta") == expected_delta and
         {"added_fields": added, "removed_fields": removed,
          "type_changes": type_changes, "default_changes": default_changes} == expected_delta and
         wtypes.get("output_fixture") == "Option<OutputFixtureDescriptor>" and
         "output_fixture" in wdefaulted,
         "COMPILED_WORKER_SCHEMA_DELTA_UNEXPECTED")


def verified_inputs(root: Path, review_path: Path, review_sha: str,
                    object_dir: Path) -> tuple[dict, dict, list[dict]]:
    contract_path = HERE / "contract-v7.json"
    contract_raw = regular(contract_path).read_bytes()
    contract = json.loads(contract_raw)
    need(contract.get("schema") == "current-t01-bootstrap-local-functional-contract-v3"
         and contract.get("status") == "CANDIDATE_V7_NOT_ROOT_REVIEWED_NOT_EXECUTED",
         "T01_CONTRACT_SCHEMA_OR_STATUS")
    need(contract.get("local_fixture", {}).get("lambda_function_version") == "$LATEST",
         "T01_LAMBDA_FUNCTION_VERSION_CONTRACT")
    review_raw = regular(review_path).read_bytes()
    need(hashlib.sha256(review_raw).hexdigest() == review_sha, "ROOT_REVIEW_SHA")
    review = json.loads(review_raw)
    need(review.get("schema") == "current-t01-bootstrap-local-root-review-v1" and
         review.get("status") == "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS",
         "ROOT_REVIEW_STATUS")
    refs = review.get("pinned_files", {})
    exact = {
        "contract": (contract_path, hashlib.sha256(contract_raw).hexdigest()),
        "plan": (HERE / "request-plan-v7.json", None),
        "container_harness": (HERE / "bootstrap_t01_container_v10.py", None),
        "fixture_helper": (HERE / "exporter_memory_fixture.py", "689de44199893d8db64e46786e2f3588878eeadc930dfa995c08aaad30762e6e"),
        "fixture_decoder": (HERE / "telemetry_memory_fixture.py", None),
        "fetcher": (HERE / "fetch_sf1_input_v7.py", None),
        "derivation": (HERE / "derive_container_t01.py", None),
        "tls_helper": (TLS_HELPER, TLS_HELPER_SHA),
        "runner": (HERE / "run_local_t01_v7.py", None),
        "result_finalizer": (HERE / "finalize_hosted_result_v7.py", None),
        "workflow": (HERE / "workflow-candidate-v7.yml", None),
        "worker_source_freeze": (CAP / "evidence/source/freeze.json", None),
        "worker_source": (CAP / "src/bin/bootstrap.rs", None),
        "compiled_w_source_manifest": (CAP / "evidence/qualification/current-output-w-hosted-v5/run-42274009589-functional-diagnosis-v2/reconstructed-source-manifest-candidate-v2.json", None),
        "compiled_w_worker_source": (CAP / "evidence/qualification/current-output-w-rebuild-v1/source-overlay-v3/src/bin/bootstrap.rs", None),
    }
    schema_row = contract.get("worker_request_schema", {}).get("source_freeze_artifact", {})
    need(isinstance(schema_row, dict) and isinstance(schema_row.get("archived_path"), str),
         "WORKER_SOURCE_CAS_CONTRACT")
    exact["worker_source_cas"] = (CAP / schema_row["archived_path"], None)
    for key in ("retained_observation_fixture", "retained_observation_provenance"):
        fixture_ref = contract.get(key)
        need(isinstance(fixture_ref, dict) and isinstance(fixture_ref.get("path"), str),
             "CONTRACT_REGRESSION_FIXTURE_REF:" + key)
        fixture_path = CAP / fixture_ref["path"]
        try:
            fixture_path.resolve(strict=True).relative_to(HERE.resolve(strict=True))
        except (OSError, ValueError):
            raise ValueError("REGRESSION_FIXTURE_OUTSIDE_CANDIDATE:" + key)
        exact[key] = (regular(fixture_path), fixture_ref.get("sha256"))
    for key, (path, digest) in exact.items():
        row = refs.get(key)
        need(isinstance(row, dict) and row.get("path") == str(path.relative_to(CAP)) and
             row.get("bytes") == path.stat().st_size and row.get("sha256") == sha(path),
             "ROOT_REVIEW_FILE_PIN:" + key)
        if digest is not None:
            need(row["sha256"] == digest, "CANDIDATE_PIN_CHANGED:" + key)
    verify_worker_request_schema(CAP, contract, refs)
    for key in ("retained_observation_fixture", "retained_observation_provenance"):
        ref = contract[key]
        path = exact[key][0]
        need(ref == {"path": str(path.relative_to(CAP)), "bytes": path.stat().st_size,
                     "sha256": sha(path)}, "CONTRACT_REGRESSION_FIXTURE_BINDING:" + key)
    decoder_path = HERE / "telemetry_memory_fixture.py"
    decoder_raw = regular(decoder_path).read_bytes()
    decoder_ref = {"path": str(decoder_path.relative_to(CAP)), "bytes": len(decoder_raw),
                   "sha256": hashlib.sha256(decoder_raw).hexdigest()}
    need(contract.get("fixture_decoder") == decoder_ref, "CONTRACT_DECODER_BINDING")
    helper_path = HERE / "exporter_memory_fixture.py"
    helper_raw = regular(helper_path).read_bytes()
    helper_ref = {"path": str(helper_path.relative_to(CAP)), "bytes": len(helper_raw),
                  "sha256": hashlib.sha256(helper_raw).hexdigest()}
    need(contract.get("fixture_helper") == helper_ref, "CONTRACT_HELPER_BINDING")
    need(review.get("contract_sha256") == hashlib.sha256(contract_raw).hexdigest(),
         "ROOT_REVIEW_CONTRACT_BINDING")
    need(review.get("lambda_invoked") is False and review.get("campaign_admission") is False and
         review.get("benchmark_eligible") is False and review.get("performance_claim") is False,
         "ROOT_REVIEW_SCOPE_FLAGS")
    need(review.get("local_execution_authorized") is True and
         review.get("ci_execution_authorized") is True,
         "ROOT_REVIEW_EXECUTION_AUTHORIZATION")
    plan_path = exact["plan"][0]
    plan_raw = regular(plan_path).read_bytes()
    plan = json.loads(plan_raw)
    need(plan.get("contract_sha256") == hashlib.sha256(contract_raw).hexdigest(),
         "REQUEST_PLAN_CONTRACT_BINDING")
    request = plan.get("request")
    case = contract["case"]
    expected_request_id = case.get("request_id")
    need(plan.get("status") == "PLAN_DERIVED_NOT_INVOKED" and
         plan.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY" and
         isinstance(expected_request_id, str) and re.fullmatch(r"t01-local-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", expected_request_id) and
         plan.get("request_id") == expected_request_id and isinstance(request, dict) and
         request.get("mode") == "auxiliary" and request.get("auxiliary_cell_id") == case.get("cell_id"),
         "T01_REQUEST_PLAN_BINDING")
    need("request_id" not in request, "T01_NESTED_REQUEST_ID_UNSUPPORTED")
    allowed_fields = set(contract["worker_request_schema"]["fields"])
    required_fields = set(contract["worker_request_schema"]["required_fields"])
    need(set(request) <= allowed_fields, "T01_REQUEST_UNKNOWN_WORKER_FIELD")
    need(set(request) <= set(contract["compiled_worker_request_schema"]["fields"]),
         "T01_REQUEST_NOT_ALLOWED_BY_COMPILED_W_SCHEMA")
    need(required_fields <= set(request), "T01_REQUEST_REQUIRED_WORKER_FIELD_MISSING")
    expected_cell = case["cell_id"]
    expected_attempt = case["attempt_id"]
    expected_campaign = contract.get("campaign_id")
    expected_prefix = f"campaigns/{expected_campaign}/auxiliary/{expected_cell}/{expected_attempt}"
    need(request.get("campaign_id") == expected_campaign and
         request.get("cell_id") == expected_cell and request.get("attempt_id") == expected_attempt,
         "T01_REQUEST_ATTEMPT_CELL_BINDING")
    need(request.get("artifact_prefix") == expected_prefix, "T01_REQUEST_ARTIFACT_PREFIX_BINDING")
    identities = request.get("expected_identities", {})
    need(request.get("block") == "auxiliary" and request.get("cell_id") == "T01-sf1-m1769-n1" and
         request.get("attempt_id") == contract["case"]["attempt_id"] and
         request.get("spec") == {"query": "T01", "scale_factor": 1, "memory_mb": 1769,
                                  "target_partitions": 1}, "T01_REQUEST_CELL_FIELDS")
    need(request.get("input_bucket") == contract["input"]["bucket"] and
         request.get("artifact_bucket") == contract["input"]["bucket"] and
         request.get("inputs") == [{"table": "lineitem", "size_bytes": contract["input"]["bytes"],
             "sha256": contract["input"]["sha256"], "rows": contract["input"]["rows"],
             "columns": contract["input"]["columns"], "key": contract["input"]["key"],
             "version_id": None}], "T01_REQUEST_INPUT_FIELDS")
    expected_identities = {"build": contract["current_w_build"]["worker_zip_ref"]["sha256"],
                           "telemetry": contract["current_w_build"]["layer_zip_ref"]["sha256"],
                           "config": contract["config_sha256"],
                           "data": contract["reference"]["input_manifest_sha256"],
                           "reference": contract["reference"]["sha256"],
                           "sql": contract["reference"]["sql_sha256"]}
    need(identities == expected_identities, "T01_REQUEST_EXPECTED_IDENTITIES")
    inline_reference = request.get("reference_json")
    need(isinstance(inline_reference, str) and
         hashlib.sha256(inline_reference.encode("utf-8")).hexdigest() == contract["reference"]["sha256"],
         "T01_INLINE_REFERENCE_SHA")
    reference_doc = json.loads(inline_reference)
    need(reference_doc.get("identity") == "T01-SF1" and
         reference_doc.get("sql_sha256") == contract["reference"]["sql_sha256"] and
         reference_doc.get("input_manifest_sha256") == contract["reference"]["input_manifest_sha256"] and
         reference_doc.get("digest", {}).get("rows") == contract["input"]["rows"] and
         reference_doc.get("digest", {}).get("algorithm") == "v3-typed-row-v1",
         "T01_INLINE_REFERENCE_FIELDS")
    receipts = []
    for name, (size, digest) in MAX_OBJECTS.items():
        filename = "lineitem.parquet" if name == "input" else "image.tar" if name == "image" else "overlay.tar.gz"
        path = regular(object_dir / filename)
        need(path.stat().st_size == size and sha(path) == digest, "STAGED_OBJECT_IDENTITY:" + name)
        receipt_path = regular(object_dir / ("input-fetch.json" if name == "input" else
                                              "image-fetch.json" if name == "image" else "overlay-fetch.json"))
        receipt = json.loads(receipt_path.read_bytes())
        expected_key = contract["input"]["key"] if name == "input" else contract["runtime"][name]["key"]
        need(receipt.get("status") == "FULL_OBJECT_SHA256_VERIFIED" and
             receipt.get("object") == name and receipt.get("key") == expected_key and
             receipt.get("bytes") == size and receipt.get("sha256") == digest and
             receipt.get("aws_credentials_used") is False and receipt.get("request_url_recorded") is False,
             "STAGED_OBJECT_RECEIPT:" + name)
        receipts.append({"object": name, "receipt_path": receipt_path.name,
                         "receipt_bytes": receipt_path.stat().st_size,
                         "receipt_sha256": sha(receipt_path), "object_sha256": digest})
    return contract, plan, receipts


def stage_guest_entrypoints(stage: Path, contract: dict) -> None:
    """Copy the verified extracted worker/launcher to paths consumed under /input."""
    binaries = stage / "bin-input"
    sources = ((binaries / "bootstrap", stage / "bootstrap",
                contract["current_w_build"]["worker_elf"]),
               (binaries / "telemetry-limit-launcher", stage / "telemetry-limit-launcher",
                {"sha256": contract["current_w_build"]["launcher_sha256"]}))
    for source, destination, expected in sources:
        regular(source)
        need(sha(source) == expected["sha256"], "GUEST_SOURCE_IDENTITY:" + source.name)
        if "bytes" in expected:
            need(source.stat().st_size == expected["bytes"], "GUEST_SOURCE_SIZE:" + source.name)
        need(not destination.exists() and not destination.is_symlink(),
             "GUEST_ENTRYPOINT_ALREADY_EXISTS:" + destination.name)
        shutil.copyfile(source, destination)
        os.chmod(destination, 0o755)
        need(destination.stat().st_size == source.stat().st_size and sha(destination) == expected["sha256"],
             "GUEST_ENTRYPOINT_IDENTITY:" + destination.name)


def fixture_mounts(stage: Path, runtime: Path, source_root: Path, fixture_root: Path,
                   binaries: Path, tls_dir: Path, results: Path) -> list[tuple[Path, str, bool]]:
    need((stage / "bootstrap").is_file() and (stage / "telemetry-limit-launcher").is_file(),
         "GUEST_INPUT_ENTRYPOINTS_MISSING")
    need((binaries / "telemetry-extension").is_file(), "GUEST_EXTENSION_HELPER_MISSING")
    mounts = [(stage, "/input", True), (runtime, "/var/lang", True),
              (source_root, "/sources", True), (fixture_root, "/fixture", True),
              (binaries, "/opt/granular-telemetry", True),
              (tls_dir, "/tls", True), (results, "/results", False)]
    need((stage, "/input", True) in mounts and
         (binaries, "/opt/granular-telemetry", True) in mounts,
         "GUEST_MOUNT_CONTRACT")
    return mounts


def extract_worker(artifact_dir: Path, stage: Path, contract: dict) -> tuple[Path, Path]:
    build = regular(artifact_dir / "build-manifest.json")
    build_ref = contract["current_w_build"]["build_manifest_ref"]
    need(build.stat().st_size == build_ref["bytes"] and sha(build) == build_ref["sha256"],
         "W_BUILD_MANIFEST_IDENTITY")
    build_doc = json.loads(build.read_bytes())
    need(build_doc.get("status") == "BUILT_TESTED_NOT_QUALIFIED" and
         build_doc.get("main_source_mutated") is False and build_doc.get("helper_recompiled") is False,
         "W_BUILD_STATUS_SCOPE")
    worker_zip = regular(artifact_dir / "worker.zip")
    layer_zip = regular(artifact_dir / "telemetry-layer.zip")
    for path, key in ((worker_zip, "worker_zip_ref"), (layer_zip, "layer_zip_ref")):
        ref = contract["current_w_build"][key]
        need(path.stat().st_size == ref["bytes"] and sha(path) == ref["sha256"],
             "W_ARTIFACT_IDENTITY:" + key)
    worker = stage / "bin-input" / "bootstrap"
    helper = stage / "bin-input" / "telemetry-extension"
    worker.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(worker_zip) as archive:
        names = [item.filename for item in archive.infolist()]
        need(names == ["bootstrap"], "WORKER_ZIP_MEMBER_SET")
        worker.write_bytes(archive.read("bootstrap"))
    with zipfile.ZipFile(layer_zip) as archive:
        names = [item.filename for item in archive.infolist()]
        need(names == ["extensions/granular-telemetry", "granular-telemetry/telemetry-extension",
                       "granular-telemetry/musl-COPYRIGHT.txt"], "LAYER_ZIP_MEMBER_SET")
        helper.write_bytes(archive.read("granular-telemetry/telemetry-extension"))
    launcher = stage / "bin-input" / "telemetry-limit-launcher"
    with zipfile.ZipFile(layer_zip) as archive:
        launcher.write_bytes(archive.read("extensions/granular-telemetry"))
    os.chmod(worker, 0o755)
    os.chmod(helper, 0o755)
    os.chmod(launcher, 0o755)
    # /input is the stage root, and the harness opens these exact paths.
    stage_guest_entrypoints(stage, contract)
    need(sha(worker) == contract["current_w_build"]["worker_elf"]["sha256"] and
         worker.stat().st_size == contract["current_w_build"]["worker_elf"]["bytes"],
         "EMBEDDED_WORKER_IDENTITY")
    need(sha(helper) == contract["current_w_build"]["helper_sha256"], "HELPER_IDENTITY")
    need(sha(launcher) == contract["current_w_build"]["launcher_sha256"], "LAYER_LAUNCHER_IDENTITY")
    return worker, helper


def run_docker(contract: dict, plan: dict, objects: Path, artifact_dir: Path,
               stage: Path, output: Path, root: Path, fetch_receipts: list[dict]) -> dict:
    tls_module = load_module(TLS_HELPER, "t01_tls_fixture")
    image_tar = regular(objects / "image.tar")
    overlay_tar = regular(objects / "overlay.tar.gz")
    stager_ref = contract["runtime"]["runtime_stager_ref"]
    stager_path = regular(root / stager_ref["path"])
    need(stager_path.stat().st_size == stager_ref["bytes"] and sha(stager_path) == stager_ref["sha256"],
         "RUNTIME_STAGER_IDENTITY")
    manifest_ref = contract["runtime"]["overlay_manifest_ref"]
    manifest = regular(root / manifest_ref["path"])
    need(manifest.stat().st_size == manifest_ref["bytes"] and sha(manifest) == manifest_ref["sha256"],
         "OVERLAY_MANIFEST_IDENTITY")
    stager = load_module(stager_path, "t01_overlay_stager")
    runtime = stage / "python-runtime"
    stager.extract_overlay_tar(overlay_tar, runtime, manifest)
    image = contract["runtime"]["image_id"]
    memory_bytes = contract["local_fixture"]["container_memory_limit_bytes"]
    need(memory_bytes == 2 * 1024 ** 3, "LOCAL_CONTAINER_MEMORY_SCOPE")
    subprocess.run(["docker", "load", "--input", str(image_tar)], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    inspected = subprocess.run(["docker", "image", "inspect", image], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    image_rows = json.loads(inspected.stdout)
    need(isinstance(image_rows, list) and len(image_rows) == 1 and image_rows[0].get("Id") == image,
         "AL2023_IMAGE_ID_NOT_AVAILABLE")
    worker, helper = extract_worker(artifact_dir, stage, contract)
    binaries = stage / "bin-input"
    tls_dir = stage / "private-tls"
    tls_receipt = tls_module.generate(tls_dir)
    results = output / "container-results"
    results.mkdir(parents=True, exist_ok=False)
    input_path = regular(objects / "lineitem.parquet")
    plan_path = HERE / "request-plan-v7.json"
    staged_input = stage / "lineitem.parquet"
    staged_plan = stage / "request-plan-v7.json"
    shutil.copyfile(input_path, staged_input)
    shutil.copyfile(plan_path, staged_plan)
    helper_ref = contract["fixture_helper"]
    helper_path = regular(HERE / "exporter_memory_fixture.py")
    need(helper_path.stat().st_size == helper_ref["bytes"] and sha(helper_path) == helper_ref["sha256"],
         "FIXTURE_HELPER_PIN")
    source_root = stage / "sources"
    (source_root / "python").mkdir(parents=True, exist_ok=False)
    name = "current-t01-local-" + str(os.getpid())
    cmd = ["docker", "run", "--name", name, "--rm", "--platform", "linux/amd64",
           "--network", "none", "--read-only", f"--memory={memory_bytes}",
           f"--memory-swap={memory_bytes}",
           "--cpus=2", "--pids-limit=96", "--cap-drop=ALL", "--security-opt=no-new-privileges",
           "--user", f"{os.getuid()}:{os.getgid()}", "--tmpfs", "/tmp:rw,nosuid,nodev,size=2g",
           "--tmpfs", "/var/tmp:rw,nosuid,nodev,size=32m"]
    mounts = fixture_mounts(stage, runtime, source_root, HERE, binaries, tls_dir, results)
    # The worker and one-line plan are explicitly bind-mounted at fixed paths.
    for host, dest, readonly in mounts:
        cmd += ["--mount", f"type=bind,src={host},dst={dest}" + (",readonly" if readonly else "")]
    cmd += ["--env", "PYTHONDONTWRITEBYTECODE=1", "--env", "AWS_REGION=us-west-1",
            "--env", "AWS_EC2_METADATA_DISABLED=true", "--env", "AWS_CONFIG_FILE=/dev/null",
            "--env", "AWS_SHARED_CREDENTIALS_FILE=/dev/null", "--env", "SSL_CERT_FILE=/tls/test-ca.crt",
            "--entrypoint", "/var/lang/bin/python3.12", image, "-B",
            "/fixture/bootstrap_t01_container_v10.py", "--plan", "/input/request-plan-v7.json",
            "--input", "/input/lineitem.parquet", "--output", "/results",
            "--tls-cert", "/tls/server-leaf.crt", "--tls-key", "/tls/server-leaf.key",
            "--tls-ca", "/tls/test-ca.crt"]
    # Keep a bounded command record that omits all presigned URLs and credential material.
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=600, check=False)
        (output / "docker.stdout.log").write_bytes(proc.stdout[:1024 * 1024])
        (output / "docker.stderr.log").write_bytes(proc.stderr[:1024 * 1024])
        need(proc.returncode == 0, "T01_CONTAINER_EXIT:" + str(proc.returncode))
    finally:
        subprocess.run(["docker", "rm", "--force", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=20, check=False)
    status_path = results / "fixture-status.json"
    status = json.loads(regular(status_path).read_bytes())
    need(status.get("status") == "SUCCEEDED" and status.get("network_mode") == "none" and
         status.get("actual_aws_credentials") is False, "T01_FIXTURE_STATUS")
    events = json.loads(regular(results / "s3-events.json").read_bytes())
    gets = [item for item in events if item.get("method") == "GET"]
    need(len(gets) == 1 and gets[0].get("status") == 200 and
         gets[0].get("key") == contract["input"]["key"] and
         gets[0].get("sha256") == contract["input"]["sha256"] and
         gets[0].get("bytes") == contract["input"]["bytes"], "T01_INPUT_GET_TRACE")
    response = json.loads(regular(results / "runtime-response.json").read_bytes())
    observation = json.loads(regular(results / "observation.json").read_bytes())
    reference = json.loads(plan["request"]["reference_json"])
    actual_digest = observation.get("digest")
    expected_digest = reference.get("digest", {})
    need(response.get("query_success") is True and response.get("correctness_success") is True,
         "T01_REFERENCE_RESULT")
    validate_reference_digest(actual_digest, expected_digest)
    need(observation.get("cell_id") == "T01-sf1-m1769-n1" and observation.get("block") == "auxiliary" and
         observation.get("attempt_id") == plan["request"]["attempt_id"], "T01_OBSERVATION_JOIN")
    helper_capture = json.loads(regular(results / "helper-capture-receipt.json").read_bytes())
    need(helper_capture.get("status") == "COMPLETE" and helper_capture.get("trace_complete") is True and
         helper_capture.get("archive_complete") is True and helper_capture.get("resources_complete") is True,
         "T01_HELPER_CAPTURE_COMPLETENESS")
    for path in output.rglob("*"):
        if path.is_file():
            need(path.stat().st_size <= 128 * 1024 * 1024, "RESULT_MEMBER_CAP")
    total = sum(path.stat().st_size for path in output.rglob("*") if path.is_file())
    need(total <= MAX_RESULT_BYTES, "RESULT_TOTAL_CAP")
    witness = {
        "schema": "current-t01-sf1-bootstrap-witness-result-v1",
        "status": "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA",
        "scope": "LOCAL_T01_SF1_FUNCTIONAL_ONLY",
        "cell": {"cell_id": "T01-sf1-m1769-n1", "scale_factor": 1,
                 "memory_mb": 1769, "target_partitions": 1, "rows": 6001215},
        "identities": {"worker_zip_sha256": contract["current_w_build"]["worker_zip_ref"]["sha256"],
                       "worker_elf_sha256": contract["current_w_build"]["worker_elf"]["sha256"],
                       "telemetry_layer_sha256": contract["current_w_build"]["layer_zip_ref"]["sha256"],
                       "helper_sha256": contract["current_w_build"]["helper_sha256"],
                       "launcher_sha256": contract["current_w_build"]["launcher_sha256"],
                       "source_manifest_sha256": contract["current_w_build"]["source_manifest_sha256"]},
        "input": {k: v for k, v in contract["input"].items() if k != "source_path"},
        "reference": contract["reference"],
        "result": {"query_success": response["query_success"],
                   "correctness_success": response["correctness_success"],
                   "rows": 6001215, "reference_match": True,
                   "digest": observation["digest"]},
        "runtime": {"invocation_count": 1, "transport": "LOCAL_LOOPBACK_RUNTIME_API",
                    "simulated_memory_env_mb": 1769,
                    "local_container_memory_limit_bytes": contract["local_fixture"]["container_memory_limit_bytes"],
                    "lambda_invoked": False, "campaign_ledger_written": False},
        "s3": {"remote_aws_worker_calls": 0, "input_get_count": 1,
               "input_get_sha256": gets[0]["sha256"], "all_puts_local_and_hash_verified": True,
               "host_presigned_source_get": True,
               "host_presigned_get_receipts": fetch_receipts},
        "helper": {k: helper_capture.get(k) for k in
                   ("status", "trace_complete", "archive_complete", "resources_complete")},
        "tls_fixture": tls_receipt,
        "claims": {"local_bootstrap_t01_functional": True, "lambda_invoked": False,
                   "lambda_memory_qualified": False, "campaign_admission": False,
                   "benchmark_eligible": False, "performance_claim": False,
                   "tpch_scale_factor_qualification": False},
        "artifact_subdirectory": "container-results",
    }
    (output / "witness-v1.json").write_text(json.dumps(witness, indent=2, sort_keys=True) + "\n")
    (output / "terminal.json").write_text(json.dumps({"status": "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA",
                                                        "scope": witness["scope"],
                                                        "witness_sha256": sha(output / "witness-v1.json"),
                                                        "lambda_invoked": False,
                                                        "campaign_admission": False,
                                                        "benchmark_eligible": False},
                                                       indent=2, sort_keys=True) + "\n")
    return witness


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--review-sha256", required=True)
    parser.add_argument("--object-dir", type=Path, required=True)
    parser.add_argument("--w-artifact", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    need(args.preflight != args.execute, "SELECT_EXACTLY_ONE_MODE")
    object_dir = args.object_dir.resolve()
    contract, plan, fetch_receipts = verified_inputs(CAP, args.review, args.review_sha256, object_dir)
    if args.preflight:
        print(json.dumps({"status": "PREFLIGHT_PASSED_NOT_EXECUTED", "scope": contract["scope"],
                          "worker_zip_sha256": contract["current_w_build"]["worker_zip_ref"]["sha256"],
                          "input_sha256": contract["input"]["sha256"], "lambda_invoked": False}, sort_keys=True))
        return
    output = args.output.resolve()
    need(output != CAP and CAP not in output.parents and not output.exists() and not output.is_symlink(),
         "OUTPUT_MUST_BE_NEW_EXTERNAL_DIRECTORY")
    output.mkdir(parents=True, exist_ok=False)
    stage = output.parent / (".current-t01-stage-" + str(os.getpid()))
    need(not stage.exists() and not stage.is_symlink(), "STAGE_ALREADY_EXISTS")
    stage.mkdir(mode=0o700)
    try:
        result = run_docker(contract, plan, object_dir, args.w_artifact.resolve(), stage, output, CAP,
                            fetch_receipts)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    print(json.dumps({"status": "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA",
                      "scope": contract["scope"], "witness": str(output / "witness-v1.json"),
                      "lambda_invoked": False, "campaign_admission": False,
                      "witness_sha256": sha(output / "witness-v1.json")}, sort_keys=True))


if __name__ == "__main__":
    main()
