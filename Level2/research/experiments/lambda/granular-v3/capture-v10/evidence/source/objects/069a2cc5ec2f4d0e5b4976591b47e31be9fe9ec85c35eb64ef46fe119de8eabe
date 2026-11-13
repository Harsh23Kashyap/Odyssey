"""Inactive, read-only accounting for planned stress/fault outcomes.

This module deliberately does not mark gates or alter platform completeness.
It separates a fully observed scientific row from a configured expected failure
while retaining the original full-platform flags in the returned receipt.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types


SCHEMA = "EXPECTED_FAILURE_ACCOUNTING_CANDIDATE_V1"
STATUS = "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED"
POLICY_REPO_PATH = "python/current-stress-policy-v2.json"
POLICY_MODULE_FILENAME = "current-stress-policy-v2.json"
POLICY_SHA256 = "fd5613b9136b1c61cbfe906d57666f6ee0cbf6744e12d96fdf601aaa51be9d0e"
POLICY_CANONICAL_SHA256 = "1c90b8246cc637154dc3112da47952a4cad67f94ce55304b491a1cc8f7966158"
CONTROLLER_REF = ("python/controller.py", "a77f28270b5924b503401a9ecb19c255d48b0f9a08acf026eefa541eee717514")
MAX_CONTROLLER_BYTES = 32 * 1024 * 1024
INPUT_PINS = {
    "config/campaign.json": "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
    "config/dataset-manifest.json": "378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b",
    "config/workloads.json": "74fb35a643f77f79411c88e1f2e81087713c872d80f426bc922e1d1da96a64fa",
    "config/sql/Q1.sql": "6452b172b09e4166c199b26c380e170da0060e5d02774f3bc40aa6a4dcc54494",
    "config/sql/Q3.sql": "3fca65939a0d0ed74dee1addf39b74657c017da11cd404eaf8fc147c14e61ecd",
    "config/sql/Q6.sql": "08d412f408760cb22ca7cc22c8af85b5df19380400f1b77944d2c1410fe216cc",
    "config/sql/Q9.sql": "6ec3ab90991f72b44b1aa74440371a2289181cfaddb6be90c3fa34fce7637efe",
    "config/sql/Q18.sql": "15b6f49c73a4902fc22b84514d2c95b672dd6a36b0376bb12ab8f7c550eedb4e",
    "evidence/references/Q1-SF1.json": "464ca379b837526dcf4adabd78031a04a7ae03854a7c595b66b2ef7dba0a5739",
    "evidence/references/Q1-SF10.json": "6526e0d23e7eaa9a495dc54206d67e0780c9afa51bb9bf0b2bdce4ad919816a3",
    "evidence/references/Q3-SF1.json": "288acc21c36b005ea0d113450ccfd67ebd7737cb3b045d4f710daa6f9cca4c00",
    "evidence/references/Q3-SF10.json": "a8a3b10728a3b6527a1b9caa11d612e7a8b767ff7b6666341cca23ff3115d35c",
    "evidence/references/Q6-SF1.json": "763e2183922d5396feca627a8bd81a19a542352dceb6640499150fb0661d7173",
    "evidence/references/Q6-SF10.json": "da03be595dc64911888438b89bd90dd91d353318060a7e12e5206d0b9f103224",
    "evidence/references/Q9-SF1.json": "6771422b69766256d300dccefb0f5854798514e4751060cb9cc58bf49498a21a",
    "evidence/references/Q9-SF10.json": "720dd18635501118bb0a6f44eb6a45aba78f66f9ebf88e17948e3cee6667e646",
    "evidence/references/Q18-SF1.json": "b3f7ec187ed324506d1b02183408814a9a071e1f15d808d046910659225652e4",
    "evidence/references/Q18-SF10.json": "155d92823103f023f62a7ce4be71c744a937322990dddb672ffda026cf3a2a92",
    "evidence/orders/stress.json": "1a3a0379da7e5c36d919a2a1c7d3af64eaa8e30aa144d188e4bf449193923f1c",
    "evidence/raw/stress.jsonl": "272f58c8d6bb678f32f8ec5a04f19796c42361b6f815e63628efedf9b941381e",
    "evidence/platform/stress/84260d74ca124908bd283084dedf573b/index.json": "a953d9f687edb9946d7a2db79adcf738ce31d141ddbbf6d5388993e49e087609",
    "evidence/attempts/stress/Q18-sf10-m1769-n2/293e760b-cb6c-488c-b47c-6ce668e4e133/application-timing-unavailable.json": "9b910989f45be4b0bba3aef207f7d30170a864478669eceb83aaf758f8e18afc",
    "evidence/attempts/stress/Q18-sf10-m1769-n1/454ca257-7203-4b2c-8cc2-387d2dc832c9/application-timing-unavailable.json": "9b910989f45be4b0bba3aef207f7d30170a864478669eceb83aaf758f8e18afc",
}


class AccountingError(ValueError):
    pass


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise AccountingError(code)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(path: Path):
    return json.loads(path.read_bytes())


def _pinned_regular_file(root: Path, relative: str) -> Path:
    rel = Path(relative)
    _need(not rel.is_absolute() and ".." not in rel.parts, "PINNED_PATH_NOT_RELATIVE")
    path = root
    for part in rel.parts:
        path = path / part
        _need(not path.is_symlink(), "PINNED_PATH_SYMLINK:" + relative)
    _need(path.is_file(), "PINNED_PATH_NOT_FILE:" + relative)
    return path


def _id_rows(rows, key="attempt_id"):
    result = {}
    for row in rows:
        identity = row.get(key)
        _need(isinstance(identity, str) and identity not in result, "DUPLICATE_OR_MISSING_" + key.upper())
        result[identity] = row
    return result


def _expected_request_inputs(query: str, scale: int, data_identity: str,
                             dataset_manifest: dict, reference: dict) -> list[dict]:
    table_names = dataset_manifest.get("query_tables", {}).get(query)
    _need(isinstance(table_names, list) and table_names, "DATASET_QUERY_TABLES_MISSING")
    ref_inputs = reference.get("inputs")
    _need(isinstance(ref_inputs, list), "REFERENCE_INPUTS_MISSING")
    ref_by_table = {}
    for row in ref_inputs:
        _need(isinstance(row, dict) and isinstance(row.get("table"), str), "REFERENCE_INPUT_ROW")
        _need(row["table"] not in ref_by_table, "REFERENCE_INPUT_DUPLICATE_TABLE")
        ref_by_table[row["table"]] = row
    _need(set(table_names) <= set(ref_by_table), "REFERENCE_QUERY_TABLES_MISMATCH")
    all_scale_rows = [row for row in dataset_manifest.get("files", [])
                      if row.get("scale_factor") == scale]
    all_scale_by_table = {row.get("table"): row for row in all_scale_rows}
    _need(set(all_scale_by_table) == set(ref_by_table), "REFERENCE_SCALE_TABLE_COVERAGE")
    for table, ref_row in ref_by_table.items():
        manifest_row = all_scale_by_table[table]
        _need(ref_row.get("sha256") == manifest_row.get("sha256") and
              ref_row.get("bytes") == manifest_row.get("size_bytes"), "REFERENCE_DATASET_FILE_IDENTITY")
    manifest_by_table = {table: all_scale_by_table[table] for table in table_names}
    expected = []
    for table in sorted(table_names):
        manifest_row = manifest_by_table[table]
        _need(manifest_row.get("s3_key") == f"sf{scale}/{table}.parquet", "DATASET_OBJECT_KEY")
        expected.append({
            "columns": manifest_row["columns"],
            "key": f"inputs/{data_identity}/sf{scale}/{table}.parquet",
            "rows": manifest_row["rows"],
            "sha256": manifest_row["sha256"],
            "size_bytes": manifest_row["size_bytes"],
            "table": table,
            "version_id": None,
        })
    return expected


def _check_policy(policy: dict) -> None:
    canonical = json.dumps(policy, sort_keys=True, separators=(",", ":")).encode()
    _need(_sha(canonical) == POLICY_CANONICAL_SHA256, "POLICY_CONTENT_PIN")
    _need(policy.get("schema") == "expected-failure-accounting-policy-v2", "POLICY_SCHEMA")
    _need(policy.get("status") == "DRAFT_NOT_ADMITTED", "POLICY_NOT_INACTIVE_DRAFT")
    _need(policy.get("block") == "stress", "POLICY_BLOCK")
    _need(policy.get("campaign_id") == "lambda-granular-v3-capture-r10", "POLICY_CAMPAIGN")
    _need(policy.get("input_pins") == INPUT_PINS, "POLICY_INPUT_PINS")
    _need(policy.get("current_deployment_identity") == {
        "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
        "memory_mb": 1769,
        "version": "1",
        "package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
        "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
        "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
        "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    }, "POLICY_CURRENT_DEPLOYMENT_IDENTITY")
    _need(policy.get("expected_current_attempt_ids") == sorted(set(policy.get("expected_current_attempt_ids", []))), "POLICY_CURRENT_ID_SET")
    _need(policy.get("historical_attempt_ids") == sorted(set(policy.get("historical_attempt_ids", []))), "POLICY_HISTORICAL_ID_SET")
    _need(not (set(policy["expected_current_attempt_ids"]) & set(policy["historical_attempt_ids"])), "POLICY_COHORT_OVERLAP")
    failures = policy.get("expected_current_failures")
    _need(isinstance(failures, list) and failures, "POLICY_EXPECTED_FAILURES")
    ids = [r.get("attempt_id") for r in failures]
    _need(all(isinstance(x, str) for x in ids) and len(ids) == len(set(ids)), "POLICY_FAILURE_IDS")
    _need(set(ids) <= set(policy["expected_current_attempt_ids"]), "POLICY_FAILURE_NOT_CURRENT")
    for row in failures:
        _need(row.get("kind") in ("captured_query_failure", "terminal_platform_failure"), "POLICY_FAILURE_KIND")
        _need(row.get("failure_category") in ("ENGINE_MEMORY_EXHAUSTED", "OOM"), "POLICY_FAILURE_CATEGORY")
        _need(isinstance(row.get("cell_id"), str) and isinstance(row.get("request_id"), str), "POLICY_FAILURE_SUBJECT")
        _need(row.get("flags") == {
            "query_success": False,
            "correctness_success": False,
            "trace_complete": row.get("flags", {}).get("trace_complete"),
            "archive_complete": row.get("flags", {}).get("archive_complete"),
            "benchmark_eligible": False,
        }, "POLICY_FAILURE_FLAGS")
        if row["kind"] == "terminal_platform_failure":
            _need(row["failure_category"] == "OOM", "POLICY_TERMINAL_CATEGORY")
            _need(row["flags"]["trace_complete"] is False and row["flags"]["archive_complete"] is False, "POLICY_TERMINAL_FLAGS")
            _need(row.get("telemetry_complete") is False, "POLICY_TERMINAL_TELEMETRY")
            _need(row.get("telemetry_report_status") == "PENDING_LATE_DELIVERY", "POLICY_TERMINAL_REPORT_STATUS")
        else:
            _need(row["failure_category"] == "ENGINE_MEMORY_EXHAUSTED", "POLICY_CAPTURED_FAILURE_CATEGORY")
            _need(row["flags"]["trace_complete"] is True and row["flags"]["archive_complete"] is True, "POLICY_CAPTURED_FAILURE_FLAGS")
            _need(row.get("telemetry_complete") is True, "POLICY_CAPTURED_FAILURE_TELEMETRY")


def validate_fault_case(case: str, observation: dict, root: Path | None = None) -> dict:
    """Validate an expected fault only against the frozen production case validator."""
    if root is None:
        root = Path(__file__).resolve().parents[2]
    controller, _ = _load_controller(root)
    FAULT_CASES = controller.FAULT_CASES
    validate_fault_outcome = controller.validate_fault_outcome

    _need(case in FAULT_CASES, "FAULT_CASE_NOT_CONFIGURED")
    result = validate_fault_outcome(case, observation)
    _need(result.get("case") == case and result.get("passed") is True, "EXPECTED_FAULT_OUTCOME_MISMATCH")
    _need(result.get("benchmark_sample") is False, "FAULT_MUST_NOT_BE_SCIENTIFIC_SAMPLE")
    return result


def audit_fault_accounting(config: dict, order: list, outcomes: list, report_joins: list,
                           root: Path | None = None) -> dict:
    """Account only the configured injected fault cases; never treat them as samples.

    This pure path is for a future faults capture once that block exists. It
    deliberately requires every configured case/cell, its exact terminal, and
    a request-ID-bound REPORT before returning an accounting result.
    """
    if root is None:
        root = Path(__file__).resolve().parents[2]
    controller, _ = _load_controller(root)
    expected = controller.cells(config, "faults")
    _need(order == expected, "CONFIGURED_FAULT_ORDER_MISMATCH")
    expected_by_cell = {row["cell_id"]: row for row in expected}
    _need(len(expected_by_cell) == len(expected), "CONFIGURED_FAULT_CELL_DUPLICATE")
    terminal_by_cell = {}
    for row in outcomes:
        cell_id = row.get("cell_id")
        _need(cell_id in expected_by_cell and cell_id not in terminal_by_cell, "UNEXPECTED_OR_DUPLICATE_FAULT_TERMINAL")
        _need(row.get("record_type") == "OUTCOME" and row.get("block") == "faults", "FAULT_TERMINAL_TYPE")
        terminal_by_cell[cell_id] = row
    _need(set(terminal_by_cell) == set(expected_by_cell), "CONFIGURED_FAULT_TERMINALS_INCOMPLETE")
    joins_by_attempt = _id_rows(report_joins)
    _need(len(joins_by_attempt) == len(expected), "CONFIGURED_FAULT_REPORT_COUNT")
    result = []
    for cell_id, cell in expected_by_cell.items():
        row = terminal_by_cell[cell_id]
        observation = row.get("observation") or {}
        _need(observation.get("benchmark_eligible") is False,
              "FAULT_OBSERVATION_BENCHMARK_ELIGIBLE_OR_MISSING")
        attempt_id = row.get("attempt_id")
        request_id = observation.get("request_id")
        _need(isinstance(attempt_id, str) and isinstance(request_id, str) and request_id, "FAULT_SUBJECT_IDENTITY")
        _need(row.get("fault_case") == cell["fault_case"], "FAULT_CASE_PLAN_MISMATCH")
        _need(row.get("benchmark_eligible") is False, "FAULT_CANNOT_BE_BENCHMARK_SAMPLE")
        check = validate_fault_case(cell["fault_case"], observation, root)
        _need(row.get("fault_validation") == check, "FAULT_VALIDATION_RECEIPT_MISMATCH")
        join = joins_by_attempt.get(attempt_id)
        _need(join is not None and join.get("cell_id") == cell_id, "FAULT_REPORT_SUBJECT_MISMATCH")
        _need(join.get("request_id") == request_id, "FAULT_REPORT_REQUEST_MISMATCH")
        _need(join.get("status") == "JOINED" and join.get("platform", {}).get("join_complete") is True, "FAULT_REPORT_NOT_JOINED")
        _need(join["platform"].get("request_id") == request_id, "FAULT_REPORT_PLATFORM_ID_MISMATCH")
        result.append({"attempt_id": attempt_id, "cell_id": cell_id, "fault_case": cell["fault_case"], "request_id": request_id})
    return {
        "schema": "EXPECTED_FAULT_ACCOUNTING_CANDIDATE_V1",
        "status": "CONFIGURED_FAULTS_ACCOUNTED_NOT_PLATFORM_COMPLETE_OR_ADMITTED",
        "accounting_complete": True,
        "attempts": result,
        "scientific_sample_ids": [],
        "scope": "CALLER_SUPPLIED_DIAGNOSTIC_ONLY",
        "file_backed_binding_required_before_use": True,
        "platform_gate_written": False,
    }


def audit_documents(config: dict, order: list, records: list, index: dict, policy: dict, binding: dict,
                    dispatch_requests: dict, application_timing_docs: dict,
                    identity_source_hashes: dict, identity_documents: dict) -> dict:
    """Pure semantic audit used by the read-only file loader and isolated tests."""
    _check_policy(policy)
    _need(identity_source_hashes == INPUT_PINS, "SCIENTIFIC_IDENTITY_SOURCE_PINS")
    dataset_manifest = identity_documents.get("dataset_manifest")
    reference_documents = identity_documents.get("references")
    _need(isinstance(dataset_manifest, dict) and isinstance(reference_documents, dict),
          "SCIENTIFIC_IDENTITY_DOCUMENTS_REQUIRED")
    _need(policy.get("block") == "stress" and index.get("block") == "stress", "STRESS_BLOCK_REQUIRED")
    _need(index.get("schema_version") == 3, "PLATFORM_CAPTURE_SCHEMA")
    _need(index.get("collection_complete") is True, "PLATFORM_PAGE_COLLECTION_INCOMPLETE")
    _need(index.get("ledger_stable") is True, "LEDGER_UNSTABLE")
    _need(index.get("ledger_binding") == binding, "CAPTURE_LEDGER_BINDING_MISMATCH")
    _need(binding.get("terminal_full_block") is True, "STRESS_LEDGER_NOT_TERMINAL")
    _need(binding.get("ledger_path") == "evidence/raw/stress.jsonl", "STRESS_LEDGER_PATH")
    _need(binding.get("order_path") == "evidence/orders/stress.json", "STRESS_ORDER_PATH")
    _need(binding.get("ledger_sha256") == INPUT_PINS["evidence/raw/stress.jsonl"], "STRESS_LEDGER_PIN")
    _need(binding.get("order_sha256") == INPUT_PINS["evidence/orders/stress.json"], "STRESS_ORDER_PIN")
    deployed = policy["current_deployment_identity"]
    cohort = binding.get("deployment_cohort") or {}
    cohort_projection = {
        "function_prefix": cohort.get("function_prefix"),
        "worker_package_sha256": cohort.get("worker_package_sha256"),
        "telemetry_layer_sha256": cohort.get("telemetry_layer_sha256"),
        "source_freeze_sha256": cohort.get("source_freeze_sha256"),
        "build_manifest_sha256": cohort.get("build_manifest_sha256"),
    }
    expected_cohort = {
        "function_prefix": deployed["function_prefix"],
        "worker_package_sha256": deployed["package_sha256"],
        "telemetry_layer_sha256": deployed["telemetry_layer_sha256"],
        "source_freeze_sha256": deployed["source_freeze_sha256"],
        "build_manifest_sha256": deployed["build_manifest_sha256"],
    }
    _need(cohort_projection == expected_cohort, "CURRENT_DEPLOYMENT_COHORT_MISMATCH")

    expected_order = __import__("controller").cells(config, "stress")
    _need(order == expected_order, "CONFIGURED_STRESS_ORDER_MISMATCH")
    cell_specs = {row["cell_id"]: row for row in order}
    dispatches = [row for row in records if row.get("record_type") == "DISPATCH"]
    terminals = [row for row in records if row.get("record_type") in ("OUTCOME", "RESOLUTION")]
    dispatch_by_id = _id_rows(dispatches)
    terminal_by_id = _id_rows(terminals)
    _need(set(dispatch_by_id) == set(terminal_by_id), "DISPATCH_TERMINAL_COVERAGE_MISMATCH")
    _need(set(dispatch_requests) == set(dispatch_by_id), "DISPATCH_REQUEST_COVERAGE_MISMATCH")
    _need(len(dispatch_by_id) == 36, "PINNED_STRESS_ATTEMPT_COUNT")
    _need(all(row.get("cell_id") in cell_specs for row in records), "UNCONFIGURED_STRESS_CELL")
    _need(set(policy["expected_current_attempt_ids"]) == set(index.get("current_cohort_attempt_ids", [])), "CURRENT_COHORT_POLICY_MISMATCH")
    _need(set(policy["historical_attempt_ids"]) == set(index.get("historical_reviewed_attempt_ids", [])), "HISTORICAL_COHORT_POLICY_MISMATCH")
    _need(set(dispatch_by_id) == set(policy["expected_current_attempt_ids"]) | set(policy["historical_attempt_ids"]), "ALL_ATTEMPT_IDS_NOT_PINNED")
    current_counts = {}
    for attempt_id in policy["expected_current_attempt_ids"]:
        cell_id = dispatch_by_id[attempt_id].get("cell_id")
        current_counts[cell_id] = current_counts.get(cell_id, 0) + 1
    _need(current_counts == policy.get("expected_current_cell_attempt_counts"), "CURRENT_CELL_ATTEMPT_COUNTS_CHANGED")
    caps = config["blocks"]["stress"]["cap"]
    _need(all(count <= caps for count in current_counts.values()), "CURRENT_CELL_CAP_EXCEEDED")

    joins = _id_rows(index.get("joins", []))
    telemetry = _id_rows(index.get("telemetry_integrity", []))
    _need(set(joins) == set(dispatch_by_id) == set(telemetry), "CAPTURE_ATTEMPT_COVERAGE_MISMATCH")
    statuses = index.get("environment_integrity", [])
    _need(bool(statuses) and all(row.get("integrity_complete") is True for row in statuses), "ENVIRONMENT_INTEGRITY_FAILURE")
    expected_failure_by_id = {row["attempt_id"]: row for row in policy["expected_current_failures"]}
    current = set(policy["expected_current_attempt_ids"])
    historical = set(policy["historical_attempt_ids"])
    accepted = []
    accounted_failures = []
    excluded_historical = []

    for attempt_id in sorted(dispatch_by_id):
        dispatch = dispatch_by_id[attempt_id]
        terminal = terminal_by_id[attempt_id]
        spec = cell_specs.get(dispatch.get("cell_id"))
        _need(dispatch.get("block") == "stress" and terminal.get("block") == "stress", "ATTEMPT_BLOCK_MISMATCH")
        _need(dispatch.get("cell_id") == terminal.get("cell_id") and dispatch.get("cell_id") in cell_specs, "ATTEMPT_CELL_MISMATCH")
        request = dispatch_requests[attempt_id]
        expected_spec = {key: value for key, value in spec.items() if key != "cell_id"}
        _need(request.get("campaign_id") == config.get("campaign_id") and request.get("block") == "stress", "ORIGINAL_REQUEST_BLOCK_OR_CAMPAIGN")
        _need(request.get("attempt_id") == attempt_id and request.get("cell_id") == dispatch.get("cell_id"), "ORIGINAL_REQUEST_SUBJECT_MISMATCH")
        _need(request.get("spec") == expected_spec, "ORIGINAL_REQUEST_SPEC_MISMATCH")
        identities = request.get("expected_identities") or {}
        if attempt_id in set(policy["expected_current_attempt_ids"]):
            query = spec.get("query")
            scale = spec.get("scale_factor")
            reference_key = f"evidence/references/{query}-SF{scale}.json"
            sql_key = f"config/sql/{query}.sql"
            expected_sql = INPUT_PINS.get(sql_key)
            expected_ids = {
                "build": deployed["package_sha256"],
                "telemetry": deployed["telemetry_layer_sha256"],
                "config": INPUT_PINS["config/campaign.json"],
                "data": INPUT_PINS["config/dataset-manifest.json"],
                "reference": INPUT_PINS.get(reference_key),
                "sql": expected_sql,
            }
            _need(None not in expected_ids.values(), "CURRENT_SCIENTIFIC_IDENTITY_PIN_MISSING")
            _need(identities == expected_ids, "CURRENT_REQUEST_SCIENTIFIC_IDENTITY_MISMATCH")
            reference = reference_documents.get((query, scale))
            _need(isinstance(reference, dict) and reference.get("query") == query and
                  reference.get("scale_factor") == scale and
                  reference.get("sql_sha256") == expected_sql,
                  "CURRENT_REFERENCE_DOCUMENT_IDENTITY")
            _need(request.get("inputs") == _expected_request_inputs(
                query, scale, expected_ids["data"], dataset_manifest, reference),
                "CURRENT_REQUEST_INPUT_OBJECTS_MISMATCH")
            expected_dispatch_identity = {
                "function_name": f"{deployed['function_prefix']}-m{spec['memory_mb']}",
                "version": deployed["version"],
                "package_sha256": deployed["package_sha256"],
            }
            _need(dispatch.get("deployment_identity") == expected_dispatch_identity,
                  "CURRENT_DISPATCH_DEPLOYMENT_IDENTITY_MISMATCH")
        if attempt_id in historical:
            _need(joins[attempt_id].get("status") == "JOINED" and joins[attempt_id].get("request_id"), "HISTORICAL_REPORT_NOT_JOINED")
            _need(telemetry[attempt_id].get("complete") is True, "HISTORICAL_TELEMETRY_INCOMPLETE")
            excluded_historical.append(attempt_id)
            continue
        _need(attempt_id in current, "ATTEMPT_OUTSIDE_PINNED_COHORTS")
        _need(terminal.get("record_type") == "OUTCOME", "CURRENT_STRESS_TERMINAL_NOT_OUTCOME")
        obs = terminal.get("observation") or {}
        request_id = obs.get("request_id")
        join = joins[attempt_id]
        telem = telemetry[attempt_id]
        _need(isinstance(request_id, str) and request_id, "CURRENT_REQUEST_ID_MISSING")
        _need(join.get("attempt_id") == attempt_id and join.get("cell_id") == terminal.get("cell_id"), "REPORT_SUBJECT_MISMATCH")
        _need(join.get("request_id") == request_id and telem.get("request_id") == request_id, "REPORT_REQUEST_ID_MISMATCH")
        _need(join.get("status") == "JOINED" and join.get("platform", {}).get("join_complete") is True, "EXACT_REPORT_REQUIRED")
        flags = {key: obs.get(key) for key in ("query_success", "correctness_success", "trace_complete", "archive_complete", "benchmark_eligible")}
        if attempt_id in expected_failure_by_id:
            rule = expected_failure_by_id[attempt_id]
            _need(terminal.get("cell_id") == rule["cell_id"] == spec["cell_id"], "EXPECTED_FAILURE_CELL_MISMATCH")
            _need(request_id == rule["request_id"], "EXPECTED_FAILURE_REQUEST_MISMATCH")
            failure = obs.get("failure") or {}
            _need(failure.get("category") == rule["failure_category"], "UNPLANNED_FAILURE_CATEGORY")
            _need(flags == rule["flags"], "EXPECTED_FAILURE_FLAGS_CHANGED")
            _need(telem.get("complete") is rule["telemetry_complete"], "EXPECTED_FAILURE_TELEMETRY_CHANGED")
            _need(telem.get("telemetry_report_status") == rule["telemetry_report_status"], "EXPECTED_FAILURE_TELEMETRY_REPORT_CHANGED")
            report = join["platform"]
            _need(report.get("request_id") == request_id, "REPORT_OBJECT_REQUEST_MISMATCH")
            if rule["kind"] == "terminal_platform_failure":
                raw = failure.get("raw_lambda_payload") or {}
                timing = application_timing_docs.get(attempt_id) or {}
                _need(failure.get("stage") == "PLATFORM_TERMINAL_NO_WORKER_RECORD", "TERMINAL_FAILURE_STAGE")
                _need(raw.get("errorType") == "Runtime.OutOfMemory", "OOM_REQUIRES_EXPLICIT_ERROR_TYPE")
                _need(request_id in raw.get("errorMessage", "") and "signal: killed" in raw.get("errorMessage", ""), "OOM_REQUEST_PAYLOAD_MISMATCH")
                _need(report.get("status") == "error" and report.get("error_type") == "Runtime.OutOfMemory", "OOM_REPORT_MISMATCH")
                _need("platform.runtimeDone" in telem.get("joined_event_types", []), "OOM_RUNTIME_EVENT_NOT_PRESENT")
                _need(telem.get("remote_status_covers_runtime_done") is False and "platform.report" not in telem.get("joined_event_types", []), "OOM_ARCHIVE_STATUS_MUST_REMAIN_INCOMPLETE")
                _need(telem.get("logs_dropped_observed") is False, "OOM_LOGS_DROPPED")
                _need(obs.get("application_timing") is None and obs.get("application_completion_status") is None, "OOM_MUST_NOT_HAVE_SYNTHETIC_APPLICATION_TIMING")
                _need(timing.get("availability") == "LOST_ON_TERMINATION", "OOM_TIMING_CLASSIFICATION")
                _need(timing.get("contract") == "application-future-wall-v1" and timing.get("measurement_complete") is False, "OOM_TIMING_COMPLETENESS")
                _need(timing.get("remote_archive_complete") is False and timing.get("model_partition_complete") is False, "OOM_TIMING_ARCHIVE_OR_PARTITION")
                _need(timing.get("duration_ns") is None and timing.get("timing_values") is None, "OOM_NO_SYNTHETIC_DURATION")
            else:
                _need(failure.get("category") == "ENGINE_MEMORY_EXHAUSTED", "CAPTURED_STRESS_FAILURE_CATEGORY")
                _need(bool(failure.get("message")), "CAPTURED_STRESS_FAILURE_MESSAGE")
                _need(report.get("error_type") is None and report.get("status") is None, "ENGINE_FAILURE_REPORT_SHAPE")
            accounted_failures.append({"attempt_id": attempt_id, "cell_id": rule["cell_id"], "kind": rule["kind"], "failure_category": rule["failure_category"], "request_id": request_id})
            continue

        _need(flags == {"query_success": True, "correctness_success": True, "trace_complete": True, "archive_complete": True, "benchmark_eligible": True}, "UNPLANNED_OR_INCOMPLETE_CURRENT_OUTCOME")
        _need(not (obs.get("failure") or terminal.get("failure")), "UNPLANNED_CURRENT_FAILURE")
        _need(telem.get("complete") is True and telem.get("remote_status_covers_runtime_done") is True, "ACCEPTED_TRACE_PLATFORM_STATUS_INCOMPLETE")
        accepted.append(attempt_id)

    _need(set(expected_failure_by_id) == {row["attempt_id"] for row in accounted_failures}, "EXPECTED_FAILURE_CASE_COVERAGE_MISMATCH")
    _need(len(accepted) == 14 and len(accounted_failures) == 4 and len(excluded_historical) == 18, "PINNED_ACCOUNTING_CARDINALITY")
    # Preserve the collector's completeness answers verbatim. Accounting must
    # not promote either incomplete platform field into a success claim.
    for key in ("current_cohort_runtime_done_complete", "all_recorded_runtime_done_complete", "current_cohort_platform_complete", "all_recorded_platform_complete"):
        _need(index.get(key) is False, "PLATFORM_COMPLETENESS_MUST_REMAIN_FALSE:" + key)
    _need(index.get("current_missing_runtime_done_attempts") == sorted(row["attempt_id"] for row in policy["expected_current_failures"] if row["kind"] == "terminal_platform_failure"), "MISSING_RUNTIME_SET_NOT_EXACT_EXPECTED_TERMINALS")
    return {
        "schema": SCHEMA,
        "status": STATUS,
        "block": "stress",
        "accounting_complete": True,
        "scientific_accepted_attempt_ids": accepted,
        "expected_failure_attempts": accounted_failures,
        "historical_excluded_attempt_ids": excluded_historical,
        "platform_completeness_preserved": {key: index[key] for key in ("current_cohort_runtime_done_complete", "all_recorded_runtime_done_complete", "current_cohort_platform_complete", "all_recorded_platform_complete", "current_missing_runtime_done_attempts", "historical_missing_runtime_done_attempts")},
        "platform_gate_eligible": False,
        "gate_written": False,
        "scientific_failure_rows_included": False,
        "source_dispatches_invoked": False,
    }


def _load_controller(root: Path):
    relative = Path(CONTROLLER_REF[0])
    _need(not relative.is_absolute() and ".." not in relative.parts,
          "CONTROLLER_PATH_NOT_RELATIVE")
    root = Path(root).resolve()
    path = root
    for part in relative.parts:
        path = path / part
        _need(not path.is_symlink(), "CONTROLLER_SOURCE_SYMLINK")
    expected_path = path.resolve(strict=True)
    source = path.read_bytes()
    _need(len(source) <= MAX_CONTROLLER_BYTES, "CONTROLLER_SOURCE_SIZE_CAP")
    actual_sha = _sha(source)
    _need(actual_sha == CONTROLLER_REF[1], "CONTROLLER_SOURCE_PIN_MISMATCH")
    cached = sys.modules.get("controller")
    if cached is not None:
        cached_file = getattr(cached, "__file__", None)
        try:
            cached_path = Path(cached_file).resolve(strict=True) if isinstance(cached_file, str) else None
        except (OSError, RuntimeError):
            cached_path = None
        _need(cached_path == expected_path, "CONTROLLER_CACHED_MODULE_ORIGIN_MISMATCH")
    module_name = "_stress_accounting_controller_" + actual_sha[:16]
    existing = sys.modules.get(module_name)
    if existing is not None:
        _need(getattr(existing, "__file__", None) == str(expected_path),
              "CONTROLLER_PINNED_MODULE_ORIGIN_MISMATCH")
    python_path = str(root / 'python')
    if python_path not in sys.path:
        sys.path.insert(0, python_path)
    module = types.ModuleType(module_name)
    module.__file__ = str(expected_path)
    module.__package__ = ""
    module.__spec__ = importlib.util.spec_from_file_location(module_name, expected_path)
    sys.modules[module_name] = module
    try:
        exec(compile(source, str(expected_path), "exec"), module.__dict__)
    except Exception as exc:
        raise AccountingError("CONTROLLER_IMPORT_FAILED:" + type(exc).__name__) from None
    for name in ("read_records",):
        function = getattr(module, name, None)
        code = getattr(function, "__code__", None)
        _need(callable(function) and code is not None, "CONTROLLER_CALLABLE_MISSING:" + name)
        _need(getattr(function, "__module__", None) == module_name and
              Path(code.co_filename).resolve() == expected_path,
              "CONTROLLER_CALLABLE_ORIGIN_MISMATCH:" + name)
    return module, {"path": CONTROLLER_REF[0], "bytes": len(source), "sha256": actual_sha}


def read_pinned_stress_inputs(root: Path, policy_path: Path | None = None) -> dict:
    """Load exact pinned input bytes for use by the read-only audit and tests."""
    root = Path(root).resolve()
    controller_module, controller_ref = _load_controller(root)
    read_records = controller_module.read_records

    # The reviewed policy ships beside this source module, so installed code has no Q-path dependency.
    expected_policy_path = Path(__file__).resolve().with_name(POLICY_MODULE_FILENAME)
    if expected_policy_path.is_symlink() or not expected_policy_path.is_file():
        raise AccountingError("POLICY_FILE_MISSING")
    candidate_policy_path = Path(policy_path).resolve() if policy_path is not None else expected_policy_path
    _need(candidate_policy_path == expected_policy_path, "POLICY_PATH_MISMATCH")
    policy_path = expected_policy_path
    policy_raw = policy_path.read_bytes()
    _need(_sha(policy_raw) == POLICY_SHA256, "POLICY_FILE_PIN_MISMATCH")
    policy = json.loads(policy_raw)
    _check_policy(policy)
    verified_input_hashes = {}
    for relative, expected_sha in INPUT_PINS.items():
        path = _pinned_regular_file(root, relative)
        actual_sha = _sha(path.read_bytes())
        _need(actual_sha == expected_sha, "INPUT_PIN_MISMATCH:" + relative)
        verified_input_hashes[relative] = actual_sha
    config_path = _pinned_regular_file(root, "config/campaign.json")
    config = _json(config_path)
    dataset_manifest = _json(_pinned_regular_file(root, "config/dataset-manifest.json"))
    _json(_pinned_regular_file(root, "config/workloads.json"))
    reference_documents = {}
    for query in ("Q1", "Q3", "Q6", "Q9", "Q18"):
        sql_relative = f"config/sql/{query}.sql"
        sql_sha = verified_input_hashes[sql_relative]
        _need(dataset_manifest.get("query_sql_sha256", {}).get(query) == sql_sha,
              "DATASET_MANIFEST_SQL_IDENTITY:" + query)
        for scale in (1, 10):
            ref_relative = f"evidence/references/{query}-SF{scale}.json"
            reference = _json(_pinned_regular_file(root, ref_relative))
            _need(reference.get("query") == query and reference.get("scale_factor") == scale,
                  "REFERENCE_SUBJECT_IDENTITY:" + ref_relative)
            _need(reference.get("sql_sha256") == sql_sha,
                  "REFERENCE_SQL_IDENTITY:" + ref_relative)
            reference_documents[(query, scale)] = reference
    order_path = _pinned_regular_file(root, "evidence/orders/stress.json")
    ledger_path = _pinned_regular_file(root, "evidence/raw/stress.jsonl")
    capture_path = _pinned_regular_file(
        root, "evidence/platform/stress/84260d74ca124908bd283084dedf573b/index.json")
    order = _json(order_path)
    records = read_records(ledger_path)
    index = _json(capture_path)
    binding = index.get("ledger_binding")
    _need(isinstance(binding, dict), "CAPTURE_LEDGER_BINDING_REQUIRED")
    application_timing_docs = {}
    for relative in INPUT_PINS:
        if "/application-timing-unavailable.json" in relative:
            attempt_id = relative.split("/")[-2]
            application_timing_docs[attempt_id] = _json(_pinned_regular_file(root, relative))
    dispatch_requests = {}
    dispatch_request_refs = {}
    for row in records:
        if row.get("record_type") != "DISPATCH":
            continue
        rel = row.get("request_path")
        _need(isinstance(rel, str) and rel and not Path(rel).is_absolute(), "DISPATCH_REQUEST_PATH")
        request_path = _pinned_regular_file(root, rel)
        _need(request_path.is_file() and not request_path.is_symlink(), "DISPATCH_REQUEST_FILE")
        body = request_path.read_bytes()
        request_sha = _sha(body)
        _need(request_sha == row.get("request_sha256"), "DISPATCH_REQUEST_HASH")
        dispatch_requests[row["attempt_id"]] = json.loads(body)
        dispatch_request_refs[row["attempt_id"]] = {"path": rel, "bytes": len(body), "sha256": request_sha}
    return {"root": root, "policy": policy, "config": config, "order": order,
            "records": records, "index": index, "binding": binding,
            "policy_path": policy_path, "dispatch_requests": dispatch_requests,
            "policy_ref": {"path": POLICY_REPO_PATH, "bytes": len(policy_raw), "sha256": _sha(policy_raw)},
            "application_timing_docs": application_timing_docs,
            "identity_source_hashes": verified_input_hashes,
            "identity_documents": {"dataset_manifest": dataset_manifest,
                                   "references": reference_documents},
            "dispatch_request_refs": dispatch_request_refs,
            "controller_ref": controller_ref}


def evaluate(root: Path, policy_path: Path | None = None) -> dict:
    """Read and verify the pinned current stress ledger/capture; never writes."""
    loaded = read_pinned_stress_inputs(root, policy_path)
    root = loaded["root"]
    policy = loaded["policy"]
    config = loaded["config"]
    order = loaded["order"]
    records = loaded["records"]
    index = loaded["index"]
    binding = loaded["binding"]
    policy_path = loaded["policy_path"]
    result = audit_documents(config, order, records, index, policy, binding,
                             loaded["dispatch_requests"], loaded["application_timing_docs"],
                             loaded["identity_source_hashes"], loaded["identity_documents"])
    result.update({
        "policy_ref": {"path": POLICY_REPO_PATH, "bytes": policy_path.stat().st_size, "sha256": _sha(policy_path.read_bytes())},
        "input_refs": [{"path": p, "bytes": (root / p).stat().st_size, "sha256": INPUT_PINS[p]} for p in INPUT_PINS],
        "ledger_binding": binding,
        "capture_id": index["capture_id"],
        "module_ref": {"path": "python/expected_failure_accounting.py",
                       "bytes": Path(__file__).stat().st_size,
                       "sha256": _sha(Path(__file__).read_bytes())},
        "controller_ref": loaded["controller_ref"],
        "dispatch_request_refs": loaded["dispatch_request_refs"],
        "consumed_refs": ([{"path": p, "bytes": (root / p).stat().st_size, "sha256": sha}
                           for p, sha in sorted(INPUT_PINS.items())] +
                          [loaded["policy_ref"], loaded["controller_ref"]] +
                          list(loaded["dispatch_request_refs"].values())),
    })
    return result
