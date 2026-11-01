"""Fail-closed selector for a separately qualified output-only Lambda role.

This is a staging candidate module. It is not imported by the active controller.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
from pathlib import Path

_SHA = re.compile(r"^[0-9a-f]{64}$")
_FIXTURE_PUBLISHER_SHA256 = "d1eb7f7d717d34be33d84b010004e9fea4d99035bb61922aedbc444cfe4f9069"
_FIXTURE_PUBLISHER_PATH = "evidence/qualification/fixture-archive-publisher-v2/publish_fixtures.py"


def _put_error_valid(receipt):
    outcome = receipt.get("conditional_put_outcome")
    error = receipt.get("put_error")
    if outcome == "ACKNOWLEDGED":
        return error is None
    if outcome not in ("PREEXISTING_CONDITIONAL_CONFLICT", "PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET"):
        return False
    return (isinstance(error, dict) and set(error) == {"error_class", "error_code", "http_status"}
            and isinstance(error.get("error_class"), str) and bool(error["error_class"])
            and (error.get("error_code") is None or isinstance(error.get("error_code"), str))
            and (error.get("http_status") is None or
                 (type(error.get("http_status")) is int and 100 <= error["http_status"] <= 599)))
_REQUIRED = {
    "schema_version", "status", "role", "scope", "main_identity",
    "function_prefix",
    "source_freeze_path", "source_freeze_sha256", "build_manifest_path",
    "build_manifest_sha256", "build_recipe_path", "build_recipe_sha256", "package_path",
    "package_sha256", "catalog_path", "catalog_sha256", "fixture_catalog_path",
    "fixture_catalog_sha256", "telemetry_layer_sha256", "telemetry_layer_arn", "index_path",
    "index_sha256", "qualification_receipt_path", "qualification_receipt_sha256",
    "account", "region",
}


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _file(root: Path, value: str, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"OUTPUT_ROLE_{label}_PATH_INVALID")
    path = Path(value)
    if path.is_absolute():
        raise ValueError(f"OUTPUT_ROLE_{label}_PATH_INVALID")
    if ".." in path.parts:
        raise ValueError(f"OUTPUT_ROLE_{label}_PATH_INVALID")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"OUTPUT_ROLE_{label}_SYMLINK")
    if not current.is_file():
        raise ValueError(f"OUTPUT_ROLE_{label}_MISSING")
    return current


def load_output_role(root, config, manifest_path, *, main_identity):
    """Load a complete, separately qualified output role or reject it.

    The manifest is independent of config/campaign.json and the canonical main
    deployment index. Its main_identity pins that frozen baseline exactly.
    """
    root = Path(root).resolve()
    manifest_path = Path(manifest_path)
    if manifest_path.is_absolute():
        raise ValueError("OUTPUT_ROLE_MANIFEST_PATH_INVALID")
    if ".." in manifest_path.parts:
        raise ValueError("OUTPUT_ROLE_MANIFEST_PATH_INVALID")
    p = root
    for part in manifest_path.parts:
        p = p / part
        if p.is_symlink():
            raise ValueError("OUTPUT_ROLE_MANIFEST_SYMLINK")
    if not p.is_file():
        raise ValueError("OUTPUT_ROLE_MANIFEST_MISSING")
    try:
        m = json.loads(p.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("OUTPUT_ROLE_MANIFEST_INVALID") from exc
    if not isinstance(m, dict) or set(m) != _REQUIRED:
        raise ValueError("OUTPUT_ROLE_MANIFEST_FIELDS_INVALID")
    if m["schema_version"] != 1 or m["status"] != "QUALIFIED_OUTPUT_ONLY" or m["role"] != "output":
        raise ValueError("OUTPUT_ROLE_NOT_QUALIFIED")
    if m["main_identity"] != main_identity:
        raise ValueError("OUTPUT_ROLE_MAIN_IDENTITY_MISMATCH")
    if m["telemetry_layer_sha256"] != main_identity.get("telemetry_layer_sha256"):
        raise ValueError("OUTPUT_ROLE_TELEMETRY_LAYER_MISMATCH")
    if m["telemetry_layer_arn"] != main_identity.get("telemetry_layer_arn"):
        raise ValueError("OUTPUT_ROLE_TELEMETRY_LAYER_ARN_MISMATCH")
    if m["account"] != config["aws"]["account"] or m["region"] != config["aws"]["region"]:
        raise ValueError("OUTPUT_ROLE_AWS_IDENTITY_MISMATCH")
    prefix = m.get("function_prefix")
    if (not isinstance(prefix, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", prefix)
            or prefix == config["aws"]["function_prefix"]):
        raise ValueError("OUTPUT_ROLE_FUNCTION_PREFIX_INVALID")
    for field in ("source_freeze_sha256", "build_manifest_sha256", "build_recipe_sha256", "package_sha256",
                  "catalog_sha256", "index_sha256", "qualification_receipt_sha256"):
        if not isinstance(m[field], str) or not _SHA.fullmatch(m[field]):
            raise ValueError("OUTPUT_ROLE_HASH_INVALID:" + field)
    package = _file(root, m["package_path"], "PACKAGE")
    catalog = _file(root, m["catalog_path"], "CATALOG")
    fixture_catalog = _file(root, m["fixture_catalog_path"], "FIXTURE_CATALOG")
    index_path = _file(root, m["index_path"], "INDEX")
    qualification = _file(root, m["qualification_receipt_path"], "QUALIFICATION")
    source_freeze = _file(root, m["source_freeze_path"], "SOURCE_FREEZE")
    build_manifest = _file(root, m["build_manifest_path"], "BUILD_MANIFEST")
    build_recipe = _file(root, m["build_recipe_path"], "BUILD_RECIPE")
    for field, path in (("package_sha256", package), ("catalog_sha256", catalog),
                        ("fixture_catalog_sha256", fixture_catalog),
                        ("index_sha256", index_path), ("qualification_receipt_sha256", qualification),
                        ("source_freeze_sha256", source_freeze), ("build_manifest_sha256", build_manifest),
                        ("build_recipe_sha256", build_recipe)):
        if _sha(path) != m[field]:
            raise ValueError("OUTPUT_ROLE_BYTES_MISMATCH:" + field)
    build = json.loads(build_manifest.read_text())
    if (not isinstance(build, dict) or build.get("source_freeze_sha256") != m["source_freeze_sha256"]
            or build.get("package_sha256") != m["package_sha256"]
            or build.get("telemetry_layer_sha256") != m["telemetry_layer_sha256"]):
        raise ValueError("OUTPUT_ROLE_BUILD_MANIFEST_MISMATCH")
    if m["scope"] != {"kind": "output_fixture_cells_only", "cells": sorted(
            row["cell_id"] for row in json.loads((root / "config/workloads.json").read_text())["output_cells"])}:
        raise ValueError("OUTPUT_ROLE_SCOPE_MISMATCH")
    from output_fixture_contract import archived_catalog_path
    if archived_catalog_path(root, m["fixture_catalog_path"], m["fixture_catalog_sha256"]) != fixture_catalog:
        raise ValueError("OUTPUT_ROLE_FIXTURE_CATALOG_PATH_MISMATCH")
    catalog_data = json.loads(catalog.read_text())
    if (not isinstance(catalog_data, dict) or catalog_data.get("status") != "ARCHIVED_VERIFIED"
            or catalog_data.get("role") != "output" or not isinstance(catalog_data.get("cells"), list)):
        raise ValueError("OUTPUT_ROLE_CATALOG_NOT_ARCHIVED")
    cells = catalog_data["cells"]
    ids = [row.get("cell_id") for row in cells if isinstance(row, dict)]
    if len(ids) != len(cells) or len(ids) != len(set(ids)) or not ids:
        raise ValueError("OUTPUT_ROLE_CATALOG_CELL_SET_INVALID")
    expected_cells = {row["cell_id"]: row for row in
                      json.loads((root / "config/workloads.json").read_text())["output_cells"]}
    expected_ids = set(expected_cells)
    if set(ids) != expected_ids:
        raise ValueError("OUTPUT_ROLE_CATALOG_CELL_SET_MISMATCH")
    for row in cells:
        expected = expected_cells[row["cell_id"]]
        if any(row.get(field) != expected.get(field) for field in
               ("format", "row_count", "scale_factor", "memory_mb", "target_partitions")):
            raise ValueError("OUTPUT_ROLE_CATALOG_CELL_IDENTITY_MISMATCH")
        if row.get("fixture_id") != f"W{expected['row_count']}":
            raise ValueError("OUTPUT_ROLE_CELL_FIXTURE_BINDING_MISMATCH")
    fixture_data = json.loads(fixture_catalog.read_text())
    if (not isinstance(fixture_data, dict) or fixture_data.get("schema_version") != 1
            or fixture_data.get("status") != "ARCHIVED_FULL_OBJECT_GET_VERIFIED"
            or fixture_data.get("manifest_path") != 'evidence/qualification/output-fixture-preparation-v1/actual-fixtures-r3/manifest.json'
            or not isinstance(fixture_data.get("fixtures"), list)):
        raise ValueError("OUTPUT_ROLE_FIXTURE_CATALOG_NOT_ARCHIVED")
    fixture_ids = [row.get("identity") for row in fixture_data["fixtures"] if isinstance(row, dict)]
    if (len(fixture_ids) != len(fixture_data["fixtures"]) or len(fixture_ids) != 3
            or len(set(fixture_ids)) != 3 or set(fixture_ids) != {f"W{n}" for n in (1000, 10000, 100000)}):
        raise ValueError("OUTPUT_ROLE_FIXTURE_CATALOG_COVERAGE")
    fixture_manifest_path = _file(root, fixture_data["manifest_path"], "FIXTURE_SOURCE_MANIFEST")
    if _sha(fixture_manifest_path) != fixture_data.get("manifest_sha256"):
        raise ValueError("OUTPUT_ROLE_FIXTURE_SOURCE_MANIFEST_HASH_MISMATCH")
    fixture_manifest = json.loads(fixture_manifest_path.read_text())
    if fixture_manifest.get("status") != "OFFLINE_FIXTURES_CREATED_AND_VERIFIED":
        raise ValueError("OUTPUT_ROLE_FIXTURE_SOURCE_MANIFEST_STATUS")
    data_sha = _sha(_file(root, "config/dataset-manifest.json", "DATA_MANIFEST"))
    workload_sha = _sha(_file(root, "config/workloads.json", "WORKLOADS"))
    if (set(fixture_data.get("source_pins", {})) != {"dataset_manifest_sha256", "workload_catalog_sha256"}
            or fixture_data["source_pins"].get("dataset_manifest_sha256") != fixture_manifest.get("source_pins", {}).get("dataset_manifest_sha256")
            or fixture_data["source_pins"].get("workload_catalog_sha256") != fixture_manifest.get("source_pins", {}).get("workload_catalog_sha256")
            or fixture_data["source_pins"].get("dataset_manifest_sha256") != data_sha
            or fixture_data["source_pins"].get("workload_catalog_sha256") != workload_sha):
        raise ValueError("OUTPUT_ROLE_FIXTURE_SOURCE_PINS_MISMATCH")
    manifest_rows = {row.get("identity"): row for row in fixture_manifest.get("fixtures", [])}
    publisher_path = _file(root, _FIXTURE_PUBLISHER_PATH, "FIXTURE_PUBLISHER")
    if _sha(publisher_path) != _FIXTURE_PUBLISHER_SHA256:
        raise ValueError("OUTPUT_ROLE_FIXTURE_PUBLISHER_IDENTITY_MISMATCH")
    config_path = _file(root, "config/campaign.json", "CAMPAIGN_CONFIG")
    config_sha256 = _sha(config_path)
    expected_key_prefix = config["aws"]["artifact_prefix"].rstrip("/") + "/output-fixtures/sha256/"
    if config["aws"].get("bucket") is None:
        raise ValueError("OUTPUT_ROLE_FIXTURE_BUCKET_MISSING")
    for row in fixture_data["fixtures"]:
        expected_entry_fields = {
            "identity", "row_count", "format", "artifact_bytes", "artifact_sha256", "schema", "native_types",
            "logical_digest", "logical_digest_sha256", "sql_sha256", "reference_sha256",
            "dataset_manifest_sha256", "workload_catalog_sha256", "bucket", "key", "version_id", "etag",
            "version_state", "storage_identity_mode", "archive_receipt_path", "archive_receipt_sha256",
        }
        if set(row) != expected_entry_fields:
            raise ValueError("OUTPUT_ROLE_FIXTURE_CATALOG_ENTRY_FIELDS")
        identity = row["identity"]
        prepared = manifest_rows.get(identity)
        if not isinstance(prepared, dict):
            raise ValueError("OUTPUT_ROLE_FIXTURE_SOURCE_MANIFEST_ENTRY_MISSING")
        for field in ("identity", "row_count", "format", "artifact_bytes", "artifact_sha256", "schema",
                      "native_types", "logical_digest", "logical_digest_sha256", "sql_sha256", "reference_sha256"):
            if row.get(field) != prepared.get(field):
                raise ValueError("OUTPUT_ROLE_FIXTURE_MANIFEST_ENTRY_MISMATCH:" + field)
        if (row.get("dataset_manifest_sha256") != data_sha
                or row.get("workload_catalog_sha256") != workload_sha):
            raise ValueError("OUTPUT_ROLE_FIXTURE_SOURCE_IDENTITY_MISMATCH")
        mode = row.get("storage_identity_mode")
        state = row.get("version_state")
        version = row.get("version_id")
        etag = row.get("etag")
        versioned = (mode == "VERSION_PINNED" and state == "VERSIONED"
                     and isinstance(version, str) and bool(version) and version != "null")
        unversioned = (mode == "UNVERSIONED_CONTENT_ADDRESSED"
                       and ((state == "UNVERSIONED" and version is None)
                            or (state == "NULL_VERSION" and version == "null")))
        if (row.get("bucket") != config["aws"]["bucket"]
                or row.get("key") != expected_key_prefix + row.get("artifact_sha256", "")
                or not isinstance(row.get("artifact_sha256"), str) or not _SHA.fullmatch(row["artifact_sha256"])
                or isinstance(row.get("artifact_bytes"), bool) or not isinstance(row.get("artifact_bytes"), int)
                or row["artifact_bytes"] <= 0 or row["artifact_bytes"] > 64 * 1024 * 1024
                or not (versioned or unversioned) or not isinstance(etag, str) or not etag):
            raise ValueError("OUTPUT_ROLE_FIXTURE_CATALOG_OBJECT_IDENTITY")
        receipt_path = _file(root, row.get("archive_receipt_path"), "FIXTURE_RECEIPT")
        if _sha(receipt_path) != row.get("archive_receipt_sha256"):
            raise ValueError("OUTPUT_ROLE_FIXTURE_RECEIPT_HASH_MISMATCH")
        receipt = json.loads(receipt_path.read_text())
        mutation_limit = (None if mode == "VERSION_PINNED" else
            "Replacement remains technically possible; every fetch requires IfMatch and complete byte SHA256/length validation.")
        if (receipt.get("status") != "FULL_OBJECT_GET_SHA256_MATCH"
                or receipt.get("bucket") != row["bucket"] or receipt.get("key") != row["key"]
                or receipt.get("version_id") != version or receipt.get("storage_identity_mode") != mode
                or receipt.get("version_state") != state or receipt.get("etag") != etag
                or receipt.get("http_status") != 200 or receipt.get("complete_get") is not True
                or receipt.get("publication_precondition") != "IfNoneMatch:*"
                or receipt.get("conditional_put_outcome") not in (
                    "ACKNOWLEDGED", "PREEXISTING_CONDITIONAL_CONFLICT", "PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET")
                or not _put_error_valid(receipt)
                or receipt.get("manifest_sha256") != fixture_data["manifest_sha256"]
                or receipt.get("publisher_sha256") != _FIXTURE_PUBLISHER_SHA256
                or receipt.get("configuration_sha256") != config_sha256
                or receipt.get("mutation_limit") != mutation_limit
                or receipt.get("bytes") != row["artifact_bytes"] or receipt.get("sha256") != row["artifact_sha256"]):
            raise ValueError("OUTPUT_ROLE_FIXTURE_RECEIPT_MISMATCH")
    index = json.loads(index_path.read_text())
    if (not isinstance(index, dict) or index.get("role") != "output"
            or index.get("package_sha256") != m["package_sha256"]
            or index.get("source_freeze_sha256") != m["source_freeze_sha256"]
            or index.get("build_manifest_sha256") != m["build_manifest_sha256"]
            or index.get("catalog_sha256") != m["catalog_sha256"]
            or index.get("fixture_catalog_sha256") != m["fixture_catalog_sha256"]
            or index.get("function_prefix") != prefix
            or index.get("telemetry_layer_sha256") != m["telemetry_layer_sha256"]
            or index.get("telemetry_layer_arn") != m["telemetry_layer_arn"]
            or index.get("account") != m["account"] or index.get("region") != m["region"]):
        raise ValueError("OUTPUT_ROLE_INDEX_IDENTITY_MISMATCH")
    rows = index.get("functions")
    expected_memories = sorted({row["memory_mb"] for row in cells})
    if (not isinstance(rows, list) or [row.get("memory_mb") for row in rows] != expected_memories):
        raise ValueError("OUTPUT_ROLE_FUNCTION_SET_MISMATCH")
    by_memory = {}
    for row in rows:
        if (row.get("role") != "output" or row.get("package_sha256") != m["package_sha256"]
                or row.get("source_freeze_sha256") != m["source_freeze_sha256"]
                or row.get("build_manifest_sha256") != m["build_manifest_sha256"]
                or row.get("telemetry_layer_sha256") != m["telemetry_layer_sha256"]
                or row.get("telemetry_layer_arn") != m["telemetry_layer_arn"]
                or row.get("function_name") != f"{prefix}-m{row.get('memory_mb')}"):
            raise ValueError("OUTPUT_ROLE_FUNCTION_IDENTITY_MISMATCH")
        version = row.get("version")
        if not isinstance(version, str) or not version.isdigit() or int(version) < 1:
            raise ValueError("OUTPUT_ROLE_VERSION_INVALID")
        actual = row.get("configuration")
        if (not isinstance(actual, dict) or actual.get("FunctionName") != row.get("function_name")
                or actual.get("CodeSha256") != base64.b64encode(bytes.fromhex(m["package_sha256"])).decode()):
            raise ValueError("OUTPUT_ROLE_CONFIGURATION_MISMATCH")
        by_memory[row["memory_mb"]] = row
    receipt = json.loads(qualification.read_text())
    if (not isinstance(receipt, dict) or receipt.get("status") != "OUTPUT_ROLE_QUALIFICATION_PASSED"
            or receipt.get("package_sha256") != m["package_sha256"]
            or receipt.get("catalog_sha256") != m["catalog_sha256"]
            or receipt.get("fixture_catalog_sha256") != m["fixture_catalog_sha256"]
            or receipt.get("build_manifest_sha256") != m["build_manifest_sha256"]
            or receipt.get("index_sha256") != m["index_sha256"]
            or receipt.get("source_freeze_sha256") != m["source_freeze_sha256"]
            or receipt.get("main_identity") != m["main_identity"]
            or receipt.get("function_prefix") != prefix
            or receipt.get("telemetry_layer_sha256") != m["telemetry_layer_sha256"]
            or receipt.get("telemetry_layer_arn") != m["telemetry_layer_arn"]
            or receipt.get("account") != m["account"] or receipt.get("region") != m["region"]):
        raise ValueError("OUTPUT_ROLE_QUALIFICATION_RECEIPT_MISMATCH")
    return {"role": "output", "manifest_sha256": _sha(p), "manifest": m,
            "catalog": {row["cell_id"]: row for row in cells},
            "fixture_catalog": {row["identity"]: row for row in fixture_data["fixtures"]},
            "functions": by_memory}


def select_worker_role(cell, workloads, main_by_memory, output_role=None):
    """Choose role only from the frozen output-cell identity, never a role argument."""
    catalog = workloads.get("output_cells")
    if not isinstance(catalog, list):
        raise ValueError("OUTPUT_ROLE_WORKLOAD_CATALOG_INVALID")
    matches = [row for row in catalog if row.get("cell_id") == cell.get("cell_id")]
    if len(matches) > 1:
        raise ValueError("OUTPUT_ROLE_WORKLOAD_CELL_AMBIGUOUS")
    if matches:
        expected = matches[0]
        for field in ("format", "row_count", "scale_factor", "memory_mb", "target_partitions"):
            if cell.get(field) != expected.get(field):
                raise ValueError("OUTPUT_ROLE_CELL_IDENTITY_MISMATCH:" + field)
        if output_role is None or output_role.get("role") != "output":
            raise ValueError("OUTPUT_ROLE_NOT_QUALIFIED")
        cell_binding = output_role["catalog"].get(cell["cell_id"])
        if cell_binding is None or cell_binding.get("cell_id") != cell["cell_id"]:
            raise ValueError("OUTPUT_ROLE_FIXTURE_NOT_ARCHIVED")
        fixture = output_role["fixture_catalog"].get(cell_binding["fixture_id"])
        if fixture is None:
            raise ValueError("OUTPUT_ROLE_FIXTURE_NOT_ARCHIVED")
        binding = output_role["functions"].get(cell["memory_mb"])
        if binding is None:
            raise ValueError("OUTPUT_ROLE_MEMORY_NOT_DEPLOYED")
        return {"role": "output", "deployment": binding,
                "package_sha256": output_role["manifest"]["package_sha256"],
                "role_manifest_sha256": output_role["manifest_sha256"],
                "source_freeze_sha256": output_role["manifest"]["source_freeze_sha256"],
                "build_manifest_sha256": output_role["manifest"]["build_manifest_sha256"],
                "cell_binding": cell_binding, "fixture": fixture}
    binding = main_by_memory.get(cell.get("memory_mb"))
    if binding is None:
        raise ValueError("MAIN_ROLE_MEMORY_NOT_DEPLOYED")
    return {"role": "main", "deployment": binding,
            "package_sha256": binding["package_sha256"], "role_manifest_sha256": None,
            "fixture": None}


def _verify_output_runtime_configuration_frozen(actual, selected):
    """Check the fresh SDK configuration against the output binding before invoke."""
    if not isinstance(selected, dict) or selected.get("role") != "output":
        raise ValueError("OUTPUT_ROLE_BINDING_REQUIRED")
    row = selected.get("deployment")
    expected = row.get("configuration") if isinstance(row, dict) else None
    package_sha = selected.get("package_sha256")
    if (not isinstance(actual, dict) or not isinstance(expected, dict)
            or not isinstance(package_sha, str) or not _SHA.fullmatch(package_sha)):
        raise ValueError("OUTPUT_ROLE_CONFIGURATION_INVALID")
    code_sha = base64.b64encode(bytes.fromhex(package_sha)).decode()
    required = ('FunctionName', 'Runtime', 'Role', 'Handler', 'Timeout', 'MemorySize',
                'Architectures', 'EphemeralStorage', 'Environment', 'Layers', 'CodeSha256')
    if (any(key not in expected or key not in actual for key in required)
            or any(actual.get(key) != expected.get(key) for key in required)
            or actual.get("CodeSha256") != code_sha
            or actual.get("Version") != row.get("version")
            or actual.get("MemorySize") != row.get("memory_mb")
            or actual.get("State") not in (None, 'Active')
            or actual.get("LastUpdateStatus") not in (None, 'Successful')):
        raise ValueError("OUTPUT_ROLE_LIVE_CONFIGURATION_MISMATCH")
    return True


def invoke_selected(client, selected, *, payload=b"{}"):
    """Candidate SDK boundary: role-specific live check immediately before invoke."""
    if not isinstance(selected, dict) or selected.get("role") not in ("main", "output"):
        raise ValueError("WORKER_ROLE_SELECTION_INVALID")
    row = selected.get("deployment")
    if not isinstance(row, dict):
        raise ValueError("WORKER_ROLE_DEPLOYMENT_INVALID")
    actual = client.get_function_configuration(FunctionName=row["function_name"], Qualifier=row["version"])
    if selected["role"] == "output":
        verify_output_runtime_configuration(actual, selected)
    elif (actual.get("FunctionName") != row.get("function_name")
          or actual.get("CodeSha256") != row.get("configuration", {}).get("CodeSha256")):
        raise ValueError("MAIN_ROLE_LIVE_CONFIGURATION_MISMATCH")
    return client.invoke(FunctionName=row["function_name"], Qualifier=row["version"],
                         InvocationType="RequestResponse", Payload=payload)


def verify_output_runtime_configuration(actual, selected):
    import layer_boundary
    if Path(layer_boundary.__file__).resolve() != Path(__file__).with_name("layer_boundary.py").resolve():
        raise ValueError("OUTPUT_LAYER_BOUNDARY_MODULE_ORIGIN")
    canonical_actual, canonical_selected = layer_boundary.selected_boundary(actual, selected)
    return _verify_output_runtime_configuration_frozen(canonical_actual, canonical_selected)
