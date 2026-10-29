#!/usr/bin/env python3
"""Offline plan and fail-closed metadata issuer for the output-only worker role.

This module never creates AWS clients or invokes/deploys a function. Its
finalizer consumes a root-reviewed Linux result and captured Lambda metadata.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode=True
import base64
import hashlib
import importlib
import json
import os
import re
import sys
from pathlib import Path

SOURCE_REL = "evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1"
PACKAGE_REL = "evidence/build/output-role-package-windowed-r1/prepared-r1"
FIXTURE_PLAN_REL = "evidence/qualification/output-linux-renewal-safeids-v1/prepared-r1/fixture-plan-r6.json"
MAIN_INDEX_REL = ("evidence/deployment/generations/"
    "8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f/"
    "223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8/index.json")
FIXTURE_CATALOG_REL = SOURCE_REL + "/config/output-fixture-catalog.json"
FIXTURE_MANIFEST_REL = "evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json"
FIXTURE_PUBLISHER_REL = "evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py"
ROLE_MANIFEST_REL = "evidence/qualification/output-only-deployment-v2/output-role.json"
OUTPUT_PREFIX_BASE = "harsh-lambda-v3-output"
PACKET_PARENT_REL = "evidence/qualification/output-only-deployment-v2"

PIN = {
    "source_freeze": "bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2",
    "build_manifest": "10f7ff0e40943c7f75251f1f7b6346f8276ac8f159cb836049b2d27005da97df",
    "package": "5ac139394f1b9bca82da89759e46d72b2395c49f6a2fc0088ae05e6dacc67e8b",
    "source_manifest": "a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482",
    "fixture_plan": "3105f16745eb6cec489561b31feaf8e836540f84feb4cef04defa86e2113d868",
    "fixture_catalog": "a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62",
    "fixture_publisher": "d1eb7f7d717d34be33d84b010004e9fea4d99035bb61922aedbc444cfe4f9069",
    "worker_elf": "77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564",
    "layer": "613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7",
    "main_source": "8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f",
    "main_build": "223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8",
    "main_package": "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea",
    "main_index": "115868ff5590cc9ac94bcd90aa439bf17c075095fbf3423726ee14a9612b039d",
    "layer_arn": "arn:aws:lambda:us-west-1:356764711652:layer:harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea-telemetry:1",
    "account": "356764711652",
    "region": "us-west-1",
    "profile": "edinburgh-shyam",
}
LINUX_REL = 'evidence/qualification/output-linux-renewal-safeids-v1/guest-output-r1/result'
LINUX_SUMMARY_SHA = 'bc94009f4c7062b6540b236b53092032ac210f3f63c3f0a91b5c4334897afe8c'
LINUX_BINDING_SHA = 'f90a0b89275b6fb86fdd56685b7cbba1a24f4a5b6724c0f3c18b8a3e684debde'
LINUX_HASH_LIST_SHA = '9bf4e5281afc3c66932a3dd43749a53e7b0285a688c28f9204f840f7b73ef400'
LAYER_NORMALIZER_SHA = '3cf50a3d1e822f626a74ba83729dfe61daf9a317a1d5840b7a8aa3ade2e14472'
MEMORIES = (1769, 10240)
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_json(path: Path):
    return json.loads(Path(path).read_text())


def _root_file(root: Path, rel: str) -> Path:
    p = Path(rel)
    if p.is_absolute() or ".." in p.parts:
        raise ValueError("OUTPUT_DEPLOYMENT_PATH_INVALID")
    current = root
    for part in p.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("OUTPUT_DEPLOYMENT_INPUT_SYMLINK")
    if not current.is_file():
        raise ValueError("OUTPUT_DEPLOYMENT_INPUT_MISSING:" + rel)
    return current


def _root_path(root: Path, rel: Path, *, label: str) -> Path:
    """Resolve a relative in-root path without following any symlink component."""
    rel = Path(rel)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError(label + "_PATH_INVALID")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(label + "_SYMLINK")
    if not current.resolve().is_relative_to(root.resolve()):
        raise ValueError(label + "_PATH_ESCAPE")
    return current


def _destination_path(root: Path, rel: Path) -> Path:
    rel = Path(rel)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ValueError("OUTPUT_ISSUER_DESTINATION_INVALID")
    allowed = Path(PACKET_PARENT_REL).parts
    if rel.parts[:len(allowed)] != allowed:
        raise ValueError("OUTPUT_ISSUER_DESTINATION_OUTSIDE_PACKET_AREA")
    return _root_path(root, rel, label="OUTPUT_ISSUER_DESTINATION")


def _controller(root: Path):
    source = _root_file(root, SOURCE_REL + "/python/controller.py")
    manifest_path = _root_file(root, SOURCE_REL + "/SOURCE-CANDIDATE-MANIFEST.json")
    if sha(manifest_path) != PIN["source_manifest"]:
        raise ValueError("OUTPUT_SOURCE_MANIFEST_PIN_MISMATCH")
    manifest = read_json(manifest_path)
    row = next((x for x in manifest.get("files", []) if x.get("path") == "python/controller.py"), None)
    if not row or row.get("sha256") != sha(source):
        raise ValueError("OUTPUT_CONTROLLER_SOURCE_PIN_MISMATCH")
    python_root = str(source.parent)
    if python_root not in sys.path:
        sys.path.insert(0, python_root)
    sys.modules.pop("controller", None)
    module = importlib.import_module("controller")
    if Path(module.__file__).resolve() != source.resolve():
        raise ValueError("OUTPUT_CONTROLLER_MODULE_ORIGIN_MISMATCH")
    return module


def expected_main_identity(root: Path) -> dict:
    index_path = _root_file(root, MAIN_INDEX_REL)
    if sha(index_path) != PIN["main_index"]:
        raise ValueError("MAIN_INDEX_PIN_MISMATCH")
    index = read_json(index_path)
    gen = index.get("generation", {})
    layer = index.get("telemetry_layer", {})
    identity = {
        "source_freeze_sha256": gen.get("source_freeze_sha256"),
        "build_manifest_sha256": gen.get("build_manifest_sha256"),
        "worker_package_sha256": gen.get("worker_package_sha256"),
        "telemetry_layer_sha256": gen.get("telemetry_layer_sha256"),
        "telemetry_layer_arn": layer.get("arn"),
    }
    expected = {
        "source_freeze_sha256": PIN["main_source"],
        "build_manifest_sha256": PIN["main_build"],
        "worker_package_sha256": PIN["main_package"],
        "telemetry_layer_sha256": PIN["layer"],
        "telemetry_layer_arn": PIN["layer_arn"],
    }
    if identity != expected:
        raise ValueError("MAIN_GENERATION_IDENTITY_MISMATCH")
    return identity


def load_output_inputs(root: Path) -> dict:
    root = Path(root).resolve(strict=True)
    package_dir = root / PACKAGE_REL
    source_dir = root / SOURCE_REL
    freeze = _root_file(root, "evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json")
    build = _root_file(root, PACKAGE_REL + "/build-manifest.json")
    package = _root_file(root, PACKAGE_REL + "/worker.zip")
    layer_zip = _root_file(root, PACKAGE_REL + "/telemetry-layer.zip")
    manifest = _root_file(root, SOURCE_REL + "/SOURCE-CANDIDATE-MANIFEST.json")
    plan = _root_file(root, FIXTURE_PLAN_REL)
    if (sha(freeze) != PIN["source_freeze"] or sha(build) != PIN["build_manifest"]
            or sha(package) != PIN["package"] or sha(manifest) != PIN["source_manifest"]
            or sha(plan) != PIN["fixture_plan"] or sha(layer_zip) != PIN["layer"]):
        raise ValueError("OUTPUT_BUILD_OR_SOURCE_PIN_MISMATCH")
    build_doc = read_json(build)
    if (build_doc.get("status") != "OUTPUT_BUILD_AND_PACKAGE_COMPLETE_LOCAL_QUALIFICATION_PENDING"
            or build_doc.get("role") != "output"
            or build_doc.get("source_freeze_sha256") != PIN["source_freeze"]
            or build_doc.get("package_sha256") != PIN["package"]
            or build_doc.get("telemetry_layer_sha256") != PIN["layer"]
            or build_doc.get("local_qualification") != "NOT_ESTABLISHED_FOR_NEW_ELF"
            or build_doc.get("deployed_execution") != "NOT_EXERCISED"):
        raise ValueError("OUTPUT_BUILD_STATUS_MISMATCH")
    main_identity = expected_main_identity(root)
    config = read_json(_root_file(root, SOURCE_REL + "/config/campaign.json"))
    config["_config_sha256"] = sha(_root_file(root, SOURCE_REL + "/config/campaign.json"))
    config["_data_sha256"] = sha(_root_file(root, SOURCE_REL + "/config/dataset-manifest.json"))
    workloads = read_json(_root_file(root, SOURCE_REL + "/config/workloads.json"))
    output_cells = workloads.get("output_cells")
    if not isinstance(output_cells, list) or not output_cells:
        raise ValueError("OUTPUT_WORKLOAD_CATALOG_MISSING")
    memories = sorted({row.get("memory_mb") for row in output_cells})
    if memories != list(MEMORIES) or len(output_cells) != 12:
        raise ValueError("OUTPUT_WORKLOAD_SCOPE_MISMATCH")
    prefix = f"{OUTPUT_PREFIX_BASE}-{PIN['source_freeze'][:8]}-{PIN['build_manifest'][:8]}"
    function_config = _controller(root).function_config
    specs = []
    for memory in MEMORIES:
        expected = function_config(config, memory, PIN["package"], PIN["layer_arn"], PIN["layer"], prefix)
        if expected["FunctionName"] != f"{prefix}-m{memory}" or len(expected["FunctionName"]) > 64:
            raise ValueError("OUTPUT_FUNCTION_NAME_INVALID")
        specs.append({"memory_mb": memory, "function_name": expected["FunctionName"],
                      "create_function_configuration": expected,
                      "publish_version": True,
                      "code_package_path": PACKAGE_REL + "/worker.zip",
                      "code_package_sha256": PIN["package"],
                      "tags": {"campaign": config["campaign_id"], "source_freeze": PIN["source_freeze"],
                               "worker_role": "output", "build_manifest": PIN["build_manifest"]}})
    fixture_catalog = _root_file(root, FIXTURE_CATALOG_REL)
    if sha(fixture_catalog) != PIN["fixture_catalog"]:
        raise ValueError("OUTPUT_FIXTURE_CATALOG_BYTES_MISMATCH")
    publisher = _root_file(root, FIXTURE_PUBLISHER_REL)
    if sha(publisher) != PIN["fixture_publisher"]:
        raise ValueError("OUTPUT_FIXTURE_PUBLISHER_BYTES_MISMATCH")
    fixture_data = read_json(fixture_catalog)
    if fixture_data.get("status") != "ARCHIVED_FULL_OBJECT_GET_VERIFIED" or len(fixture_data.get("fixtures", [])) != 3:
        raise ValueError("OUTPUT_FIXTURE_CATALOG_NOT_ARCHIVED")
    return {"root": root, "config": config, "workloads": workloads, "build": build_doc,
            "build_manifest_path": build, "package_path": package, "layer_package_path": layer_zip,
            "source_freeze_path": freeze, "source_manifest_path": manifest, "fixture_plan_path": plan,
            "fixture_catalog_path": fixture_catalog, "fixture_catalog": fixture_data,
            "main_identity": main_identity, "function_prefix": prefix, "function_specs": specs,
            "main_index_path": _root_file(root, MAIN_INDEX_REL)}


def make_plan(root: Path) -> dict:
    data = load_output_inputs(root)
    config = data["config"]
    return {
        "schema_version": 1,
        "status": "WAITING_FOR_ROOT_REVIEWED_LOCAL_LINUX_RESULT",
        "scope": "OUTPUT_FIXTURE_CELLS_ONLY",
        "account": PIN["account"], "region": PIN["region"], "profile": PIN["profile"],
        "campaign_id": config["campaign_id"],
        "iam_role_arn": f"arn:aws:iam::{PIN['account']}:role/{config['aws']['role_name']}",
        "main_identity": data["main_identity"],
        "main_index_path": MAIN_INDEX_REL, "main_index_sha256": PIN["main_index"],
        "output_source_freeze_sha256": PIN["source_freeze"],
        "output_build_manifest_sha256": PIN["build_manifest"],
        "output_package_sha256": PIN["package"],
        "output_worker_elf_sha256": PIN["worker_elf"],
        "output_layer_zip_sha256": PIN["layer"],
        "shared_telemetry_layer_arn": PIN["layer_arn"],
        "shared_layer_must_be_reused_without_publish": True,
        "output_function_prefix": data["function_prefix"],
        "functions": data["function_specs"],
        "execution": {"create_only_two_functions": True, "invoke_count": 0,
                      "output_deployed_execution": "NOT_EXERCISED",
                      "first_output_invocations": "only normal auxiliary conditioning after complete ordinary qualification"},
        "preconditions": ["root-reviewed exact local AL2023 Linux result and source/package identity",
                          "STS account equals 356764711652 under profile edinburgh-shyam",
                          "live main layer GET matches pinned ARN, version 1, CodeSha256, x86_64, provided.al2023",
                          "both fresh output names are absent before any CreateFunction call",
                          "no main config, source, deployment index, gate, or worker package mutation"],
        "post_create_validation": ["GetFunctionConfiguration for each published version",
                                   "exact function configuration and CodeSha256 match",
                                   "tags bind campaign, output source freeze, output role, output build",
                                   "both rows only; no output-layer publish; no Invoke"],
    }


def _linux_proof(root: Path, evidence_dir: Path, review_path: Path, data: dict) -> dict:
    evidence_dir = Path(evidence_dir).resolve(strict=True)
    try:
        evidence_rel = evidence_dir.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("OUTPUT_LINUX_EVIDENCE_OUTSIDE_CAMPAIGN_ROOT") from exc
    evidence_dir = _root_path(root, evidence_rel, label="OUTPUT_LINUX_EVIDENCE")
    summary_path = _root_file(evidence_dir, "summary.json")
    binding_path = _root_file(evidence_dir, "run-plan-binding.json")
    if evidence_dir != (root / LINUX_REL).resolve() or sha(summary_path) != LINUX_SUMMARY_SHA or sha(binding_path) != LINUX_BINDING_SHA:
        raise ValueError("OUTPUT_EXACT_SAFEIDS_LINUX_EVIDENCE_REQUIRED")
    summary = read_json(summary_path); binding = read_json(binding_path)
    review_sha = None
    review_relative = None
    if review_path is not None:
        review_path = Path(review_path).resolve(strict=True)
        try:
            review_rel = review_path.relative_to(root.resolve())
        except ValueError as exc:
            raise ValueError("OUTPUT_LINUX_REVIEW_OUTSIDE_CAMPAIGN_ROOT") from exc
        review_path = _root_file(root, review_rel.as_posix())
        review = read_json(review_path)
        if (review.get("status") != "OUTPUT_ROLE_LOCAL_LINUX_REVIEW_PASSED"
                or review.get("summary_sha256") != sha(summary_path)
                or review.get("run_plan_binding_sha256") != sha(binding_path)
                or review.get("source_freeze_sha256") != PIN["source_freeze"]
                or review.get("package_sha256") != PIN["package"]
                or review.get("worker_elf_sha256") != PIN["worker_elf"]
                or review.get("deployed_execution") != "NOT_EXERCISED"):
            raise ValueError("OUTPUT_ROOT_REVIEWED_LINUX_ATTESTATION_REQUIRED")
        review_sha = sha(review_path)
        review_relative = str(review_path.relative_to(root))
    expected_cells = {r["cell"]["cell_id"]: r for r in read_json(data["fixture_plan_path"]).get("cases", [])}
    if (summary.get("status") != "SUCCESS"
            or summary.get("scope") != "ACTUAL_X86_64_AL2023_BOOTSTRAP_LOCAL_FUNCTIONAL_ONLY"
            or summary.get("positive_cases") != 6
            or summary.get("negative_cases") != 5
            or summary.get("invocations") != 11
            or summary.get("telemetry_event_count") != 22
            or summary.get("trace_isolation") != "each invocation has distinct request id, attempt id, artifact prefix and verified receipt"
            or summary.get("same_worker_process") is not True
            or summary.get("same_helper_process") is not True
            or summary.get("lambda_memory_qualification") is not False
            or summary.get("performance_claim") is not False
            or summary.get("deployed_execution") != "NOT_EXERCISED"):
        raise ValueError("OUTPUT_LINUX_SUMMARY_NOT_QUALIFIED")
    coverage = summary.get("negative_case_coverage", {})
    if (coverage.get("frozen_catalog_preflight_rejections") != 4
            or coverage.get("pre_decode_full_get_checksum_rejection") != 1
            or coverage.get("ipc_decoder_corruption") != 0
            or coverage.get("ipc_decoder_corruption_status") !=
               "NOT_EXERCISED_EXACT_ELF_EMBEDDED_CATALOG_REQUIRES_FROZEN_SHA"):
        raise ValueError("OUTPUT_LINUX_NEGATIVE_COVERAGE_MISMATCH")
    if (binding.get("scope") != "LOCAL_AL2023_ACTUAL_BOOTSTRAP_FUNCTIONAL_FIXTURE_ONLY"
            or binding.get("worker_sha256") != PIN["worker_elf"]
            or binding.get("helper_binary_sha256") != "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
            or binding.get("helper_launcher_sha256") != "13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb"
            or binding.get("launcher_executed_helper_path") != "/opt/granular-telemetry/telemetry-extension"
            or binding.get("launcher_executed_helper_sha256") != "197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219"
            or binding.get("plan_sha256") != PIN["fixture_plan"]
            or binding.get("lambda_invocation") is not False
            or binding.get("main_campaign_admitted") is not False):
        raise ValueError("OUTPUT_LINUX_RUN_BINDING_MISMATCH")
    bound = binding.get("six_cases")
    if not isinstance(bound, list) or len(bound) != 6 or {r.get("cell_id") for r in bound} != set(expected_cells):
        raise ValueError("OUTPUT_LINUX_CASE_SET_MISMATCH")
    for row in bound:
        expected = expected_cells[row["cell_id"]]["cell"]
        if any(row.get(k) != expected.get(k) for k in ("format", "row_count")):
            raise ValueError("OUTPUT_LINUX_CASE_IDENTITY_MISMATCH")
    outer = evidence_dir.parent
    hashes_path = _root_file(outer, "artifact-hashes.tsv")
    if sha(hashes_path) != LINUX_HASH_LIST_SHA:
        raise ValueError("OUTPUT_EXACT_OUTER_ARTIFACT_LIST_REQUIRED")
    seen = set()
    for line in hashes_path.read_text().splitlines():
        parts = line.split("  ", 1)
        if len(parts) != 2 or not SHA_RE.fullmatch(parts[0]):
            raise ValueError("OUTPUT_LINUX_ARTIFACT_HASH_LIST_INVALID")
        rel = parts[1].removeprefix("./")
        if rel in seen or Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise ValueError("OUTPUT_LINUX_ARTIFACT_PATH_INVALID")
        seen.add(rel)
        member = _root_file(outer, rel)
        if sha(member) != parts[0]:
            raise ValueError("OUTPUT_LINUX_ARTIFACT_HASH_MISMATCH")
    for needed in ("result/summary.json", "result/run-plan-binding.json"):
        if needed not in seen:
            raise ValueError("OUTPUT_LINUX_PROOF_FILE_NOT_HASHED")
    return {"summary_path": str(summary_path.relative_to(root)), "summary_sha256": sha(summary_path),
            "run_plan_binding_path": str(binding_path.relative_to(root)),
            "run_plan_binding_sha256": sha(binding_path),
            "artifact_hash_list_sha256": sha(hashes_path), "review_path": review_relative,
            "review_sha256": review_sha, "scope": summary["scope"],
            "deployed_execution": "NOT_EXERCISED"}


def prepare_linux_review(root, evidence_dir, destination):
    root = Path(root).resolve(strict=True)
    data = load_output_inputs(root)
    proof = _linux_proof(root, evidence_dir, None, data)
    destination = Path(destination)
    destination = destination if destination.is_absolute() else root / destination
    destination = _root_path(root, destination.relative_to(root), label="ROOT_REVIEW_DESTINATION")
    if not destination.is_relative_to(root / "evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v5") or destination.exists() or destination.is_symlink():
        raise ValueError("FRESH_ROOT_REVIEW_DESTINATION_REQUIRED")
    review = {"status":"OUTPUT_ROLE_LOCAL_LINUX_REVIEW_PASSED", "summary_sha256":proof["summary_sha256"], "run_plan_binding_sha256":proof["run_plan_binding_sha256"], "source_freeze_sha256":PIN["source_freeze"], "package_sha256":PIN["package"], "worker_elf_sha256":PIN["worker_elf"], "deployed_execution":"NOT_EXERCISED", "artifact_hash_list_sha256":proof["artifact_hash_list_sha256"], "scope":"LOCAL_FUNCTIONAL_ONLY_NO_LAMBDA_MEMORY_OR_PERFORMANCE_CLAIM", "producer_sha256":sha(Path(__file__))}
    with destination.open('x') as f:
        json.dump(review,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    return review

def _strict_worker_roles(root):
    import importlib.util
    manifest_path = _root_file(root, SOURCE_REL + "/SOURCE-CANDIDATE-MANIFEST.json")
    if sha(manifest_path) != PIN["source_manifest"]:
        raise ValueError("OUTPUT_ROLE_SOURCE_MANIFEST_CHANGED")
    manifest = read_json(manifest_path)
    matches = [r for r in manifest["files"] if r["path"] == "python/worker_roles.py"]
    if len(matches) != 1:
        raise ValueError("OUTPUT_ROLE_VALIDATOR_SOURCE_ABSENT")
    path = _root_file(root, SOURCE_REL + "/python/worker_roles.py")
    if path.stat().st_size != matches[0]["bytes"] or sha(path) != matches[0]["sha256"]:
        raise ValueError("OUTPUT_ROLE_VALIDATOR_SOURCE_CHANGED")
    spec = importlib.util.spec_from_file_location("isolated_pinned_output_role_validator", path)
    module = importlib.util.module_from_spec(spec)
    # Execute exact pinned bytes, independently of sys.modules['worker_roles'].
    exec(compile(path.read_bytes(), str(path), "exec"), module.__dict__)
    if Path(module.__file__).resolve() != path.resolve() or sha(path) != matches[0]["sha256"]:
        raise ValueError("OUTPUT_ROLE_VALIDATOR_ORIGIN_CHANGED")
    return module

def validate_metadata(root: Path, data: dict, metadata: dict) -> dict:
    config = data["config"]
    if (metadata.get("status") != "OUTPUT_ROLE_LIVE_METADATA_CAPTURED"
            or metadata.get("profile") != PIN["profile"]
            or metadata.get("account") != PIN["account"]
            or metadata.get("region") != PIN["region"]
            or metadata.get("function_invocation_count") != 0):
        raise ValueError("OUTPUT_LIVE_METADATA_ENVELOPE_INVALID")
    main_layer = metadata.get("shared_layer")
    if (not isinstance(main_layer, dict) or main_layer.get("arn") != PIN["layer_arn"]
            or main_layer.get("version") != 1
            or main_layer.get("CodeSha256") != base64.b64encode(bytes.fromhex(PIN["layer"])).decode()
            or main_layer.get("CompatibleArchitectures") != ["x86_64"]
            or main_layer.get("CompatibleRuntimes") != ["provided.al2023"]):
        raise ValueError("OUTPUT_SHARED_LAYER_LIVE_IDENTITY_MISMATCH")
    rows = metadata.get("functions")
    if not isinstance(rows, list) or len(rows) != 2 or [r.get("memory_mb") for r in rows] != list(MEMORIES):
        raise ValueError("OUTPUT_FUNCTION_SET_MISMATCH")
    expected = {s["memory_mb"]: s for s in data["function_specs"]}
    index_rows = []
    verify_output_runtime_configuration = _strict_worker_roles(root).verify_output_runtime_configuration
    for row in rows:
        memory = row["memory_mb"]; spec = expected[memory]
        if (row.get("function_name") != spec["function_name"]
                or row.get("role") != "output"
                or row.get("version") in (None, "", "$LATEST")
                or not str(row["version"]).isdigit()):
            raise ValueError("OUTPUT_FUNCTION_METADATA_IDENTITY_MISMATCH")
        tags = row.get("tags", {})
        if (tags.get("campaign") != config["campaign_id"]
                or tags.get("source_freeze") != PIN["source_freeze"]
                or tags.get("worker_role") != "output"
                or tags.get("build_manifest") != PIN["build_manifest"]):
            raise ValueError("OUTPUT_FUNCTION_OWNERSHIP_TAG_MISMATCH")
        expected_configuration = dict(spec["create_function_configuration"])
        expected_configuration["CodeSha256"] = base64.b64encode(bytes.fromhex(PIN["package"])).decode()
        selected = {"role": "output", "deployment": {"function_name": spec["function_name"],
                    "version": str(row["version"]), "memory_mb": memory,
                    "configuration": expected_configuration},
                    "package_sha256": PIN["package"]}
        actual = row.get("configuration")
        actual = dict(actual) if isinstance(actual, dict) else actual
        if (not isinstance(actual, dict) or "Version" not in actual
                or actual.get("Version") != str(row["version"])):
            raise ValueError("OUTPUT_FUNCTION_VERSION_METADATA_MISMATCH")
        # Raw captured metadata remains unchanged in the index and input file.
        layers_path = _root_file(root, "evidence/qualification/aws-layer-normalization-v1/layers.py")
        if sha(layers_path) != LAYER_NORMALIZER_SHA:
            raise ValueError("OUTPUT_LAYER_NORMALIZER_CHANGED")
        import importlib.util
        layer_spec = importlib.util.spec_from_file_location("pinned_output_layer_boundary", layers_path)
        layer_module = importlib.util.module_from_spec(layer_spec)
        exec(compile(layers_path.read_bytes(),str(layers_path),"exec"),layer_module.__dict__)
        canonical_actual = layer_module.canonical(actual, expected_configuration["Layers"])
        verify_output_runtime_configuration(canonical_actual, selected)
        expected_arn = (f"arn:aws:lambda:{PIN['region']}:{PIN['account']}"
                        f":function:{spec['function_name']}:{row['version']}")
        if actual.get("FunctionArn") != expected_arn:
            raise ValueError("OUTPUT_FUNCTION_ARN_MISMATCH")
        if actual.get("CodeSize") != data["package_path"].stat().st_size:
            raise ValueError("OUTPUT_FUNCTION_CODE_SIZE_MISMATCH")
        index_rows.append({"role": "output", "memory_mb": memory,
            "function_name": spec["function_name"], "version": str(row["version"]),
            "configuration": actual, "tags": tags,
            "package_sha256": PIN["package"], "source_freeze_sha256": PIN["source_freeze"],
            "build_manifest_sha256": PIN["build_manifest"],
            "telemetry_layer_arn": PIN["layer_arn"], "telemetry_layer_sha256": PIN["layer"]})
    return {"schema_version": 1, "role": "output", "status": "OUTPUT_ROLE_LIVE_METADATA_CAPTURED",
            "account": PIN["account"], "region": PIN["region"],
            "function_prefix": data["function_prefix"],
            "source_freeze_sha256": PIN["source_freeze"],
            "build_manifest_sha256": PIN["build_manifest"],
            "package_sha256": PIN["package"],
            "catalog_sha256": None, "fixture_catalog_sha256": sha(data["fixture_catalog_path"]),
            "telemetry_layer_sha256": PIN["layer"], "telemetry_layer_arn": PIN["layer_arn"],
            "functions": index_rows, "shared_layer": main_layer,
            "function_invocation_count": 0, "runtime_configuration_comparison": "RAW_AWS_LAYERS_TO_EXACT_ARN_PROJECTION_ONLY"}


def issue_qualification(root: Path, linux_evidence_dir: Path, linux_review_path: Path, metadata_path: Path,
                        destination: Path) -> dict:
    """Create reviewable role artifacts only after real Linux and AWS metadata proofs exist."""
    if linux_review_path is None:
        raise ValueError("OUTPUT_ROOT_REVIEW_REQUIRED_FOR_ISSUANCE")
    root = Path(root).resolve(strict=True); data = load_output_inputs(root)
    linux = _linux_proof(root, linux_evidence_dir, linux_review_path, data)
    metadata_path = Path(metadata_path).resolve(strict=True)
    try:
        metadata_rel = metadata_path.relative_to(root)
    except ValueError as exc:
        raise ValueError("OUTPUT_METADATA_PATH_OUTSIDE_CAMPAIGN_ROOT") from exc
    metadata_path = _root_file(root, metadata_rel.as_posix())
    metadata = validate_metadata(root, data, read_json(metadata_path))
    workloads = data["workloads"]
    catalog = {"schema_version": 1, "status": "ARCHIVED_VERIFIED", "role": "output",
               "cells": [{k: row[k] for k in ("cell_id", "format", "row_count", "scale_factor", "memory_mb", "target_partitions")}
                         | {"fixture_id": f"W{row['row_count']}"} for row in workloads["output_cells"]]}
    catalog_bytes = (json.dumps(catalog, sort_keys=True, indent=2) + "\n").encode()
    catalog_sha = sha_bytes(catalog_bytes)
    index = {k: metadata[k] for k in ("schema_version", "role", "account", "region", "function_prefix",
             "source_freeze_sha256", "build_manifest_sha256", "package_sha256",
             "telemetry_layer_sha256", "telemetry_layer_arn", "functions")}
    index["status"] = "OUTPUT_ROLE_LIVE_METADATA_CAPTURED"
    index["catalog_sha256"] = catalog_sha
    index["fixture_catalog_sha256"] = metadata["fixture_catalog_sha256"]
    index["main_identity"] = data["main_identity"]
    index_bytes = (json.dumps(index, sort_keys=True, indent=2) + "\n").encode()
    index_sha = sha_bytes(index_bytes)
    receipt = {"status": "OUTPUT_ROLE_QUALIFICATION_PASSED",
        "qualification_scope": "LOCAL_LINUX_X86_AND_DEPLOYMENT_METADATA",
        "deployed_execution": "NOT_EXERCISED", "output_worker_invocation_count": 0,
        "local_linux_scope": linux["scope"], "local_linux_summary_sha256": linux["summary_sha256"],
        "local_linux_run_plan_binding_sha256": linux["run_plan_binding_sha256"],
        "local_linux_artifact_hash_list_sha256": linux["artifact_hash_list_sha256"],
        "metadata_capture_sha256": sha(metadata_path), "index_sha256": index_sha,
        "package_sha256": PIN["package"], "catalog_sha256": catalog_sha,
        "fixture_catalog_sha256": metadata["fixture_catalog_sha256"],
        "build_manifest_sha256": PIN["build_manifest"], "source_freeze_sha256": PIN["source_freeze"],
        "main_identity": data["main_identity"], "function_prefix": data["function_prefix"],
        "telemetry_layer_sha256": PIN["layer"], "telemetry_layer_arn": PIN["layer_arn"],
        "account": PIN["account"], "region": PIN["region"], "profile": PIN["profile"],
        "functions": [{"memory_mb": row["memory_mb"], "function_name": row["function_name"],
                        "version": row["version"], "CodeSha256": row["configuration"]["CodeSha256"]}
                       for row in metadata["functions"]]}
    receipt_bytes = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    dest = Path(destination)
    out = _destination_path(root, dest)
    output_role = {"schema_version": 1, "status": "QUALIFIED_OUTPUT_ONLY", "role": "output",
        "scope": {"kind": "output_fixture_cells_only", "cells": sorted(c["cell_id"] for c in catalog["cells"])},
        "main_identity": data["main_identity"], "function_prefix": data["function_prefix"],
        "source_freeze_path": "evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json",
        "source_freeze_sha256": PIN["source_freeze"],
        "build_manifest_path": PACKAGE_REL + "/build-manifest.json", "build_manifest_sha256": PIN["build_manifest"],
        "build_recipe_path": "evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/release-local-build-floor-v1/run_local_release.py",
        "build_recipe_sha256": sha(_root_file(root, "evidence/qualification/output-only-deployment-v2/output-digest-windowing-v1/release-local-build-floor-v1/run_local_release.py")),
        "package_path": PACKAGE_REL + "/worker.zip", "package_sha256": PIN["package"],
        "catalog_path": (dest / "output-cell-catalog.json").as_posix(),
        "catalog_sha256": catalog_sha,
        "fixture_catalog_path": FIXTURE_CATALOG_REL, "fixture_catalog_sha256": metadata["fixture_catalog_sha256"],
        "telemetry_layer_sha256": PIN["layer"], "telemetry_layer_arn": PIN["layer_arn"],
        "index_path": (dest / "output-deployment-index.json").as_posix(),
        "index_sha256": index_sha,
        "qualification_receipt_path": (dest / "output-role-qualification.json").as_posix(),
        "qualification_receipt_sha256": sha_bytes(receipt_bytes),
        "account": PIN["account"], "region": PIN["region"]}
    out.mkdir(parents=True, exist_ok=False)
    # These are a separate review packet. The fixed controller role manifest is
    # deliberately not promoted or overwritten by this offline issuer.
    members = {"output-cell-catalog.json": catalog_bytes,
               "output-deployment-index.json": index_bytes,
               "output-role-qualification.json": receipt_bytes,
               "qualified-output-role-candidate.json": (json.dumps(output_role, sort_keys=True, indent=2)+"\n").encode()}
    for name, raw in members.items():
        with (out / name).open("xb") as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
    return {"status": "OUTPUT_ROLE_QUALIFICATION_PACKET_PREPARED_FOR_REVIEW",
            "deployed_execution": "NOT_EXERCISED", "artifact_paths": [str(out / n) for n in members],
            "qualification_receipt_sha256": sha_bytes(receipt_bytes),
            "role_manifest_sha256": sha_bytes(members["qualified-output-role-candidate.json"])}


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--plan-only", action="store_true")
    ap.add_argument("--linux-evidence-dir", type=Path)
    ap.add_argument("--linux-review", type=Path)
    ap.add_argument("--lambda-metadata", type=Path)
    ap.add_argument("--prepare-linux-review", action="store_true")
    ap.add_argument("--destination", type=Path)
    a = ap.parse_args()
    if a.prepare_linux_review:
        if not a.linux_evidence_dir or not a.destination:
            ap.error("Linux review preparation requires --linux-evidence-dir and --destination")
        print(json.dumps(prepare_linux_review(a.root,a.linux_evidence_dir,a.destination),sort_keys=True,indent=2)); return
    if a.plan_only:
        print(json.dumps(make_plan(a.root), sort_keys=True, indent=2)); return
    if not all((a.linux_evidence_dir, a.linux_review, a.lambda_metadata, a.destination)):
        ap.error("finalization needs --linux-evidence-dir, --linux-review, --lambda-metadata, and --destination")
    print(json.dumps(issue_qualification(a.root, a.linux_evidence_dir, a.linux_review, a.lambda_metadata, a.destination),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
