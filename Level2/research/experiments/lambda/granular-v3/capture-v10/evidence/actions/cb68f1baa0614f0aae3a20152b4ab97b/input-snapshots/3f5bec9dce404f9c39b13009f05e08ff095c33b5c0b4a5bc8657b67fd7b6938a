"""Strict offline binding for preserving the current 99 runtime's 37 results.

This candidate is called during controller-only source-transition review. It does
not create a dispatch, refresh a native qualification, or promote prior 551/34dd
rows into the current cohort. It binds the exact current 99 deployment, ledger
prefix and all 37 current dispatch/eligible outcome line hashes.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath

CONTRACT_REL = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/runtime99-continuity-v1/contract.json"
CONTRACT_BYTES = 3642
CONTRACT_SHA = "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
COHORT_SCHEMA = "current-runtime-37-readiness-baseline-v1"
COHORT_STATUS = "CANONICAL_COHORT_AND_37_ELIGIBLE_RECEIPTS_BOUND_NOT_NEW_MEASUREMENTS"
FREEZE_SHA = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
INDEX_SHA = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"
LEDGER_BYTES = 70455249
LEDGER_SHA = "b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8"
COHORT_SHA = "822db6308c242f82dd4c28ae6cfb96bfd1c6afd858c2782e16443222420509e7"
CHECKPOINT_SHA = "f04bbedcee35db0cc573f8026093b905964d2415032442205ee5ac158965422e"
ORDER_BYTES = 5519
ORDER_SHA = "3d047a3504f28fe562931ad181c6e20d2c3faec53360c7d5edccb876a591176c"
WORKER_PACKAGE_SHA = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
LAYER_SHA = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"
BOOTSTRAP_SHA = "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf"
HELPER_SHA = "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"
LAUNCHER_SHA = "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
Q3_CAP_MODULE_SHA = "6657458472b5287f1369ecd292ad2a24e279b8864c6a5c5d53d6308c34c923de"
CURRENT_PREFIX = "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75"
MISSING_CELLS = {
    "Q1-sf5-m10240-n1",
    "Q6-sf2-m10240-n1",
    "Q6-sf5-m10240-n2",
}
MEMORIES = (1769, 3072, 6144, 10240)

class RuntimeContinuityError(ValueError):
    pass

def _need(ok: bool, reason: str) -> None:
    if not ok:
        raise RuntimeContinuityError(reason)

def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def _safe_path(root: Path, rel: str) -> Path:
    q = PurePosixPath(rel) if isinstance(rel, str) else None
    _need(q is not None and not q.is_absolute() and q.as_posix() == rel
          and "\\" not in rel and all(p not in ("", ".", "..") for p in q.parts), "PATH_INVALID")
    path = root
    for part in q.parts:
        path = path / part
        _need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    _need(path.is_file(), "PATH_MISSING:" + rel)
    return path

def _read_ref(root: Path, ref: dict, max_bytes: int) -> bytes:
    _need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    path = _safe_path(root, ref["path"])
    size = path.stat().st_size
    _need(type(ref["bytes"]) is int and size == ref["bytes"] and size <= max_bytes, "REF_SIZE")
    raw = path.read_bytes()
    _need(len(raw) == size and _sha(raw) == ref["sha256"], "REF_SHA")
    return raw

def _load_json(raw: bytes, code: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeContinuityError(code) from exc
    _need(isinstance(value, dict), code + "_OBJECT")
    return value

def _line_sha_map(ledger_prefix: bytes) -> tuple[dict, dict]:
    dispatches, terminals = {}, {}
    for number, line in enumerate(ledger_prefix.splitlines(keepends=True), 1):
        _need(line.endswith(b"\n"), "LEDGER_TORN_LINE")
        try:
            row = json.loads(line)
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise RuntimeContinuityError("LEDGER_JSON") from exc
        if not isinstance(row, dict):
            raise RuntimeContinuityError("LEDGER_ROW")
        kind = row.get("record_type")
        attempt = row.get("attempt_id")
        if kind == "DISPATCH":
            if attempt in dispatches:
                raise RuntimeContinuityError("LEDGER_DUPLICATE_DISPATCH")
            dispatches[attempt] = (row, _sha(line), number)
        elif kind in ("OUTCOME", "RESOLUTION"):
            if attempt in terminals:
                raise RuntimeContinuityError("LEDGER_DUPLICATE_TERMINAL")
            terminals[attempt] = (row, _sha(line), number)
    return dispatches, terminals

def _freeze_sha_map(freeze: dict) -> dict:
    rows = freeze.get("artifacts")
    _need(isinstance(rows, list) and len(rows) == 46001, "FREEZE_SOURCE_ROWS")
    result = {}
    for row in rows:
        _need(isinstance(row, dict) and isinstance(row.get("path"), str)
              and isinstance(row.get("sha256"), str), "FREEZE_SOURCE_ROW")
        _need(row["path"] not in result, "FREEZE_DUPLICATE_PATH")
        result[row["path"]] = row
    return result

def _read_frozen_source(root: Path, rel: str, freeze_rows: dict, max_bytes: int) -> bytes:
    row = freeze_rows.get(rel)
    _need(isinstance(row,dict),"FROZEN_SOURCE_ROW:"+rel)
    return _read_ref(root,{"path":rel,"bytes":row.get("bytes"),"sha256":row.get("sha256")},max_bytes)

def _validate_request(root: Path, dispatch: dict, cell: str, order_row: dict,
                      campaign: dict, config_sha: str, catalog: dict,
                      catalog_sha: str, dataset: dict, dataset_sha: str,
                      freeze_map: dict) -> dict:
    attempt = dispatch["attempt_id"]
    expected_path = f"evidence/attempts/readiness/{cell}/{attempt}/request.json"
    _need(dispatch.get("request_path") == expected_path, "REQUEST_PATH_BINDING")
    request_ref = {"path": expected_path, "bytes": None, "sha256": dispatch.get("request_sha256")}
    request_path = _safe_path(root, expected_path)
    size = request_path.stat().st_size
    _need(0 < size <= 2 * 1024 * 1024, "REQUEST_SIZE")
    request_ref["bytes"] = size
    request_raw = _read_ref(root, request_ref, 2 * 1024 * 1024)
    request = _load_json(request_raw, "REQUEST_JSON")
    _need(all(request.get(key) == value for key, value in {
        "schema_version": 3, "campaign_id": "lambda-granular-v3-capture-r10",
        "block": "readiness", "cell_id": cell, "attempt_id": attempt,
        "mode": "capture_only", "auxiliary_cell_id": None, "fault_case": None,
        "output_capture_contract": None, "application_timing_contract": "application-future-wall-v1",
        "trace_enabled": True, "spill_allowance_bytes": 64 * 1024 * 1024,
    }.items()), "REQUEST_STATIC_MODE")
    _need(request.get("spec") == {key: order_row[key] for key in
          ("query", "scale_factor", "memory_mb", "target_partitions")}, "REQUEST_SPEC")
    match = re.fullmatch(r"Q(1|3|6|9|18)-sf(1|2|5|10)-m(\d+)-n(\d+)", cell)
    _need(match is not None and request["spec"] == {
        "query": "Q" + match.group(1), "scale_factor": int(match.group(2)),
        "memory_mb": int(match.group(3)), "target_partitions": int(match.group(4))}, "REQUEST_CELL_SPEC")
    aws = campaign.get("aws", {})
    prefix = aws.get("artifact_prefix", "") + "/readiness/" + cell + "/" + attempt
    _need(request.get("input_bucket") == aws.get("bucket")
          and request.get("artifact_bucket") == aws.get("bucket")
          and request.get("artifact_prefix") == prefix, "REQUEST_BUCKET_PREFIX")
    expected_ids = request.get("expected_identities")
    catalog_cell = catalog.get("cells", {}).get(cell)
    _need(isinstance(catalog_cell, dict), "REQUEST_CATALOG_CELL")
    identities = catalog_cell.get("identities", {})
    _need(identities.get("data") == dataset_sha, "REQUEST_CATALOG_DATA_IDENTITY")
    expected_ids_exact = {
        "build": WORKER_PACKAGE_SHA, "config": config_sha,
        "data": dataset_sha, "reference": None,
        "sql": identities.get("sql"), "telemetry": LAYER_SHA,
    }
    reference_raw = request.get("reference_json")
    _need(isinstance(reference_raw, str), "REQUEST_REFERENCE_TEXT")
    reference_sha = _sha(reference_raw.encode("utf-8"))
    expected_ids_exact["reference"] = reference_sha
    _need(expected_ids == expected_ids_exact, "REQUEST_EXPECTED_IDENTITIES")
    try:
        reference = json.loads(reference_raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeContinuityError("REQUEST_REFERENCE_JSON") from exc
    _need(isinstance(reference, dict) and reference.get("schema_version") == 3
          and reference.get("query") == order_row["query"]
          and reference.get("scale_factor") == order_row["scale_factor"]
          and reference.get("sql_sha256") == identities.get("sql"), "REQUEST_REFERENCE_IDENTITY")
    manifest_rows = dataset.get("files")
    _need(isinstance(manifest_rows, list), "DATASET_ROWS")
    sf = order_row["scale_factor"]
    manifest_by_table = {row.get("table"): row for row in manifest_rows
                         if isinstance(row, dict) and row.get("scale_factor") == sf}
    query_tables = dataset.get("query_tables", {}).get(order_row["query"])
    _need(isinstance(query_tables,list) and len(query_tables)>0,"DATASET_QUERY_TABLES")
    input_rows = request.get("inputs")
    _need(isinstance(input_rows, list) and len(input_rows)==len(query_tables)
          and {x.get("table") for x in input_rows if isinstance(x,dict)} == set(query_tables),
          "REQUEST_QUERY_INPUT_SET")
    expected_input_rows = []
    for item in input_rows:
        _need(isinstance(item, dict) and item.get("table") in manifest_by_table, "REQUEST_INPUT_ROW")
        source = manifest_by_table[item["table"]]
        expected_key = aws.get("input_prefix", "") + f"/sf{sf}/" + item["table"] + ".parquet"
        expected = {"table": source["table"], "sha256": source["sha256"],
                    "size_bytes": source["size_bytes"], "rows": source["rows"],
                    "columns": source["columns"], "key": expected_key, "version_id": None}
        _need(item == expected, "REQUEST_INPUT_SOURCE_IDENTITY")
        expected_input_rows.append({"table": source["table"], "sha256": source["sha256"],
                                    "bytes": source["size_bytes"]})
    all_reference_inputs = [{"table":row["table"],"sha256":row["sha256"],"bytes":row["size_bytes"]}
                            for row in manifest_rows if row.get("scale_factor")==sf]
    _need(reference.get("inputs") == all_reference_inputs, "REQUEST_REFERENCE_INPUTS")
    _need(reference.get("input_identity") == _sha(json.dumps(all_reference_inputs,sort_keys=True,
          separators=(",",":"),allow_nan=False).encode()),
          "REQUEST_REFERENCE_INPUT_IDENTITY")
    snapshot = request.get("preinvoke_snapshot")
    _need(isinstance(snapshot, dict) and snapshot.get("availability") == "CONTROLLER_PREINVOKE"
          and snapshot.get("available_at") == "PREINVOKE"
          and snapshot.get("catalog_source") == {"cell_id": cell, "path": "config/preinvoke-catalog.json",
                                                 "sha256": catalog_sha}
          and snapshot.get("values") == catalog_cell.get("features")
          and snapshot.get("nodes") == catalog_cell.get("nodes")
          and snapshot.get("plan_sha256") == catalog_cell.get("plan_sha256")
          and snapshot.get("plan_fingerprint") == catalog_cell.get("plan_fingerprint"),
          "REQUEST_PREINVOKE_CATALOG_BINDING")
    snapshot_bytes = (json.dumps(snapshot["values"], indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    _need(snapshot.get("snapshot_sha256") == _sha(snapshot_bytes), "REQUEST_PREINVOKE_SNAPSHOT_HASH")
    _need(freeze_map.get("config/campaign.json",{}).get("sha256")==config_sha
          and freeze_map.get("config/dataset-manifest.json",{}).get("sha256")==dataset_sha
          and freeze_map.get("config/preinvoke-catalog.json",{}).get("sha256")==catalog_sha
          and freeze_map.get("config/sql/"+order_row["query"]+".sql",{}).get("sha256")==identities.get("sql"),
          "REQUEST_FROZEN_SOURCE_IDENTITIES")
    sql_rel="config/sql/"+order_row["query"]+".sql"
    sql_raw=_read_frozen_source(root,sql_rel,freeze_map,256*1024)
    _need(_sha(sql_raw)==identities.get("sql"),"REQUEST_SQL_FILE_IDENTITY")
    return {"attempt_id": attempt, "cell_id": cell, "request_ref": request_ref,
            "request_static_sha256": request_ref["sha256"], "expected_identities": expected_ids}

def validate_cohort_data(root: Path, ledger_prefix: bytes, cohort: dict, index: dict, order: list,
                         campaign: dict, config_sha: str, catalog: dict, catalog_sha: str,
                         dataset: dict, dataset_sha: str, freeze_map: dict) -> dict:
    """Recompute the frozen current-runtime cohort from exact ledger bytes."""
    _need(len(ledger_prefix) == LEDGER_BYTES and _sha(ledger_prefix) == LEDGER_SHA, "LEDGER_PREFIX_PIN")
    _need(cohort.get("schema") == COHORT_SCHEMA and cohort.get("status") == COHORT_STATUS, "COHORT_STATE")
    _need(cohort.get("new_native_qualification_claimed") is False
          and cohort.get("query_invoked") is False and cohort.get("trace_reaudit_performed") is False
          and cohort.get("reserve_opened") is False, "COHORT_CLAIMS")
    _need(cohort.get("source_freeze_sha256") == FREEZE_SHA
          and cohort.get("build_manifest_sha256") == BUILD_SHA
          and cohort.get("deployment_index_sha256") == INDEX_SHA
          and cohort.get("ledger_prefix_bytes") == LEDGER_BYTES
          and cohort.get("ledger_prefix_sha256") == LEDGER_SHA, "COHORT_PARENT_BINDING")
    _need(index.get("schema_version") == 1 and index.get("generation") == {
        "source_freeze_sha256": FREEZE_SHA,
        "build_manifest_sha256": BUILD_SHA,
        "worker_package_sha256": WORKER_PACKAGE_SHA,
        "telemetry_layer_sha256": LAYER_SHA,
        "function_prefix": CURRENT_PREFIX,
    }, "INDEX_GENERATION")
    funcs = index.get("functions")
    _need(isinstance(funcs, list) and len(funcs) == 4
          and sorted(row.get("memory_mb") for row in funcs) == list(MEMORIES), "INDEX_FUNCTION_SET")
    by_memory = {row["memory_mb"]: row for row in funcs}
    for row in funcs:
        _need(row.get("source_freeze_sha256") == FREEZE_SHA
              and row.get("build_manifest_sha256") == BUILD_SHA
              and row.get("package_sha256") == WORKER_PACKAGE_SHA
              and row.get("telemetry_layer_sha256") == LAYER_SHA
              and row.get("version") == "1", "INDEX_RUNTIME_IDENTITY")
    cells = {row["cell_id"]: row["memory_mb"] for row in order if isinstance(row, dict)}
    _need(len(cells) == 40 and set(cells), "READINESS_ORDER")
    dispatches, terminals = _line_sha_map(ledger_prefix)
    cohort_rows = cohort.get("rows")
    _need(isinstance(cohort_rows, list) and len(cohort_rows) == 37, "COHORT_ROW_COUNT")
    _need(len({r.get("attempt_id") for r in cohort_rows if isinstance(r, dict)}) == 37, "COHORT_DUPLICATE_ATTEMPT")
    _need(len({r.get("cell_id") for r in cohort_rows if isinstance(r, dict)}) == 37, "COHORT_DUPLICATE_CELL")
    row_ids = {r["attempt_id"] for r in cohort_rows}
    current_dispatch_ids = set()
    current_term_ids = set()
    for attempt_id, (dispatch, _, _) in dispatches.items():
        if dispatch.get("block") != "readiness":
            continue
        identity = dispatch.get("deployment_identity")
        if not isinstance(identity, dict) or not identity.get("function_name", "").startswith(CURRENT_PREFIX):
            continue
        current_dispatch_ids.add(attempt_id)
        _need(attempt_id in terminals, "CURRENT_DISPATCH_UNSETTLED")
        term = terminals[attempt_id][0]
        if term.get("record_type") == "OUTCOME":
            current_term_ids.add(attempt_id)
    _need(current_dispatch_ids == row_ids and current_term_ids == row_ids, "CURRENT_COHORT_LEDGER_SET")
    checked = []
    for entry in cohort_rows:
        _need(isinstance(entry, dict) and set(entry) == {
            "artifact_index_ref", "attempt_id", "cell_id", "deployment_identity",
            "dispatch_line_sha256", "qualification", "terminal_line_sha256", "terminal_record_type"
        }, "COHORT_ROW_FIELDS")
        aid, cell = entry["attempt_id"], entry["cell_id"]
        _need(cell in cells and cell not in MISSING_CELLS and cells[cell] == 10240, "COHORT_CELL")
        dispatch, dsha, _ = dispatches[aid]
        terminal, tsha, _ = terminals[aid]
        expected = by_memory[10240]
        expected_identity = {k: expected.get(k) for k in ("function_name", "package_sha256", "version")}
        _need(dispatch.get("record_type") == "DISPATCH" and dispatch.get("cell_id") == cell
              and dispatch.get("deployment_identity") == expected_identity
              and dispatch.get("request_path", "").endswith("/" + aid + "/request.json"), "COHORT_DISPATCH_IDENTITY")
        _need(entry.get("deployment_identity") == expected_identity
              and entry.get("dispatch_line_sha256") == dsha, "COHORT_DISPATCH_LINE_BINDING")
        _need(terminal.get("record_type") == "OUTCOME" and terminal.get("block") == "readiness"
              and terminal.get("cell_id") == cell, "COHORT_TERMINAL_KIND")
        qualification = terminal.get("qualification")
        observation = terminal.get("observation")
        _need(isinstance(qualification, dict) and qualification.get("benchmark_eligible") is True
              and qualification.get("query_correct") is True and qualification.get("trace_complete") is True
              and qualification.get("archive_complete") is True and qualification.get("cleanup_success") is True
              and qualification.get("qualification_errors") == [], "COHORT_QUALIFICATION")
        _need(isinstance(observation, dict) and observation.get("query_success") is True
              and observation.get("correctness_success") is True
              and observation.get("benchmark_eligible") is True
              and observation.get("trace_complete") is True
              and observation.get("archive_complete") is True, "COHORT_OBSERVATION")
        _need(entry.get("qualification") == qualification
              and entry.get("terminal_line_sha256") == tsha
              and entry.get("terminal_record_type") == "OUTCOME", "COHORT_TERMINAL_LINE_BINDING")
        artifact_ref = entry.get("artifact_index_ref")
        artifact_path = _safe_path(Path(root).resolve(strict=True), artifact_ref.get("path", ""))
        _need(artifact_path.parent.name == aid and artifact_path.name == "artifact-index.json"
              and artifact_ref.get("path") == terminal.get("artifact_index_path"), "COHORT_ARTIFACT_INDEX_PATH")
        artifact_raw = _read_ref(Path(root).resolve(strict=True), artifact_ref, 2 * 1024 * 1024)
        artifact_index = _load_json(artifact_raw, "ARTIFACT_INDEX_JSON")
        artifacts = artifact_index.get("artifacts")
        _need(isinstance(artifacts, list) and len(artifacts) > 0, "ARTIFACT_INDEX_ROWS")
        request_binding = _validate_request(root, dispatch, cell, next(x for x in order if x.get("cell_id") == cell),
            campaign, config_sha, catalog, catalog_sha, dataset, dataset_sha, freeze_map)
        checked.append({"attempt_id": aid, "cell_id": cell,
                        "dispatch_line_sha256": dsha, "terminal_line_sha256": tsha,
                        "artifact_index_ref": artifact_ref, **request_binding})
    _need({r["cell_id"] for r in checked} == set(cells) - set(MISSING_CELLS), "CURRENT_37_CELL_SET")
    _need(set(cells) - {r["cell_id"] for r in checked} == MISSING_CELLS, "MISSING_CELL_SET")
    return {"status": "SAME_RUNTIME_37_ELIGIBLE_ROWS_BOUND_NOT_NEW_QUALIFICATION",
            "source_freeze_sha256": FREEZE_SHA, "build_manifest_sha256": BUILD_SHA,
            "deployment_index_sha256": INDEX_SHA, "ledger_prefix_sha256": LEDGER_SHA,
            "current_dispatches": len(checked), "current_settled": len(checked),
            "current_eligible": len(checked), "preserved_attempts": checked,
            "missing_current_cells": sorted(MISSING_CELLS),
            "new_native_qualification_claimed": False, "query_invoked": False,
            "trace_reaudit_performed": False, "campaign_admission": False}

def validate_current_runtime99(root: Path) -> dict:
    """Check exact current 99 generation and its 37 immutable eligible outcomes."""
    root = Path(root).resolve(strict=True)
    contract_ref = {"path": CONTRACT_REL, "bytes": CONTRACT_BYTES, "sha256": CONTRACT_SHA}
    contract = _load_json(_read_ref(root, contract_ref, 64 * 1024), "CONTRACT_JSON")
    _need(contract.get("schema") == "readiness-runtime99-continuity-contract-v1"
          and contract.get("status") == "SAME_RUNTIME_37_ELIGIBLE_ROWS_PRESERVED_NOT_NEW_QUALIFICATION", "CONTRACT_STATE")
    _need(contract.get("parent_generation") == {"source_freeze_sha256": FREEZE_SHA,
          "build_manifest_sha256": BUILD_SHA, "deployment_index_sha256": INDEX_SHA}, "CONTRACT_PARENT")
    _need(contract.get("parent_refs")=={
        "source_freeze":{"path":"evidence/source/objects/"+FREEZE_SHA,"bytes":15144781,"sha256":FREEZE_SHA},
        "build_manifest":{"path":"evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v1/runtime99-parent-v1/build-manifest.json","bytes":12278,"sha256":BUILD_SHA},
        "deployment_index":{"path":"evidence/deployment/generations/"+FREEZE_SHA+"/"+BUILD_SHA+"/index.json","bytes":13755,"sha256":INDEX_SHA},
    },"CONTRACT_PARENT_REFS")
    _need(contract.get("native_runtime")=={
        "worker_package_sha256":WORKER_PACKAGE_SHA,"telemetry_layer_sha256":LAYER_SHA,
        "bootstrap_sha256":BOOTSTRAP_SHA,"extension_sha256":HELPER_SHA,
        "launcher_sha256":LAUNCHER_SHA,"function_memories_mb":list(MEMORIES)},"CONTRACT_NATIVE_RUNTIME")
    _need(contract.get("expected_cohort")=={
        "dispatches":37,"settled":37,"eligible":37,"required_cells":40,
        "pending_attempt_ids":[],"noneligible_settled_attempt_ids":[],
        "missing_current_cells":sorted(MISSING_CELLS)},"CONTRACT_EXPECTED_COHORT")
    _need(contract.get("preservation_rules")=={
        "all_37_attempt_line_hashes_must_match":True,
        "artifact_index_refs_must_match_and_remain_present":True,
        "campaign_admission":False,"new_native_qualification_claimed":False,
        "no_row_rewritten_or_relabelled":True,"query_invoked":False,
        "reserve_opened":False,"same_runtime_identity_required":True,
        "trace_reaudit_performed":False},"CONTRACT_PRESERVATION_RULES")
    refs = contract.get("parent_refs")
    _need(isinstance(refs, dict) and set(refs) == {"source_freeze", "build_manifest", "deployment_index"}, "CONTRACT_REFS")
    freeze_ref, build_ref, index_ref = refs["source_freeze"], refs["build_manifest"], refs["deployment_index"]
    _need(freeze_ref.get("sha256") == FREEZE_SHA and build_ref.get("sha256") == BUILD_SHA
          and index_ref.get("sha256") == INDEX_SHA, "CONTRACT_REF_HASHES")
    freeze_raw = _read_ref(root, freeze_ref, 32 * 1024 * 1024)
    build_raw = _read_ref(root, build_ref, 2 * 1024 * 1024)
    index_raw = _read_ref(root, index_ref, 4 * 1024 * 1024)
    freeze = _load_json(freeze_raw, "FREEZE_JSON")
    build = _load_json(build_raw, "BUILD_JSON")
    index = _load_json(index_raw, "INDEX_JSON")
    _need(build.get("source_freeze_sha256") == FREEZE_SHA
          and build.get("package_sha256") == WORKER_PACKAGE_SHA
          and build.get("telemetry_layer_sha256") == LAYER_SHA
          and build.get("bootstrap_sha256") == BOOTSTRAP_SHA
          and build.get("extension_sha256") == HELPER_SHA
          and build.get("launcher_sha256") == LAUNCHER_SHA, "BUILD_NATIVE_IDENTITY")
    _need(freeze.get("source_freeze_sha256", FREEZE_SHA) == FREEZE_SHA, "FREEZE_IDENTITY")
    checkpoint_ref = contract.get("progress_checkpoint_ref")
    cohort_ref = contract.get("eligible_cohort_ref")
    _need(checkpoint_ref=={"path":"evidence/qualification/current-readiness-progress-v1/checkpoint-002.json","bytes":761,"sha256":CHECKPOINT_SHA}
          and cohort_ref=={"path":"evidence/qualification/current-readiness-progress-v1/current-runtime-37-baseline-v1.json","bytes":45754,"sha256":COHORT_SHA}, "COHORT_REF_PINS")
    checkpoint = _load_json(_read_ref(root, checkpoint_ref, 16 * 1024), "CHECKPOINT_JSON")
    cohort = _load_json(_read_ref(root, cohort_ref, 2 * 1024 * 1024), "COHORT_JSON")
    expected_checkpoint = {"source_freeze_sha256": FREEZE_SHA, "build_manifest_sha256": BUILD_SHA,
        "ledger_prefix_bytes": LEDGER_BYTES, "ledger_prefix_sha256": LEDGER_SHA,
        "current_dispatches": 37, "current_settled": 37, "eligible_cells": 37,
        "required_readiness_cells": 40, "pending_attempt_ids": [],
        "noneligible_settled_attempt_ids": []}
    for key, value in expected_checkpoint.items():
        _need(checkpoint.get(key) == value, "CHECKPOINT_BINDING:" + key)
    ledger_ref = contract.get("readiness_prefix")
    _need(ledger_ref == {"path": "evidence/raw/readiness.jsonl", "bytes": LEDGER_BYTES, "sha256": LEDGER_SHA}, "LEDGER_REF")
    ledger_path = _safe_path(root, ledger_ref["path"])
    _need(ledger_path.stat().st_size >= LEDGER_BYTES, "LEDGER_TOO_SHORT")
    with ledger_path.open("rb") as stream:
        ledger_prefix = stream.read(LEDGER_BYTES)
    _need(len(ledger_prefix) == LEDGER_BYTES and _sha(ledger_prefix) == LEDGER_SHA, "LEDGER_PREFIX_SHA")
    order_raw = _read_ref(root, {"path":"evidence/orders/readiness.json",
        "bytes":ORDER_BYTES,"sha256":ORDER_SHA}, 256 * 1024)
    try:
        order = json.loads(order_raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeContinuityError("ORDER_JSON") from exc
    _need(isinstance(order, list) and len(order)==40 and len({x.get("cell_id") for x in order if isinstance(x,dict)})==40, "ORDER_LIST")
    source_rows = _freeze_sha_map(freeze)
    q3_module_row=source_rows.get("python/readiness_cell_cap_extension.py")
    _need(isinstance(q3_module_row,dict) and q3_module_row.get("bytes")==14008
          and q3_module_row.get("sha256")==Q3_CAP_MODULE_SHA,
          "Q3_PARENT_MODULE_FREEZE_ROW")
    q3_module_raw=_read_frozen_source(root,"python/readiness_cell_cap_extension.py",source_rows,64*1024)
    _need(_sha(q3_module_raw)==Q3_CAP_MODULE_SHA,"Q3_PARENT_MODULE_BODY")
    for rel in ("config/campaign.json","config/dataset-manifest.json","config/preinvoke-catalog.json"):
        raw = _read_frozen_source(root,rel,source_rows,12*1024*1024)
        _need(_sha(raw)==source_rows[rel]["sha256"],"FROZEN_CONFIG_BODY:"+rel)
    config_raw = _read_frozen_source(root,"config/campaign.json",source_rows,2*1024*1024)
    dataset_raw = _read_frozen_source(root,"config/dataset-manifest.json",source_rows,8*1024*1024)
    catalog_raw = _read_frozen_source(root,"config/preinvoke-catalog.json",source_rows,12*1024*1024)
    campaign = _load_json(config_raw,"CAMPAIGN_JSON")
    dataset = _load_json(dataset_raw,"DATASET_JSON")
    catalog = _load_json(catalog_raw,"CATALOG_JSON")
    result = validate_cohort_data(root, ledger_prefix, cohort, index, order,
        campaign,_sha(config_raw),catalog,_sha(catalog_raw),dataset,_sha(dataset_raw),source_rows)
    result["proof_refs"] = {name: ref for name, ref in refs.items()}
    result["proof_refs"].update({"contract": contract_ref, "checkpoint": checkpoint_ref,
                                  "cohort": cohort_ref, "readiness_ledger_prefix": ledger_ref})
    result["preserved_controller_source_refs"]={rel:{"path":rel,"bytes":source_rows[rel]["bytes"],"sha256":source_rows[rel]["sha256"]}
        for rel in ("python/readiness_cell_cap_extension.py","config/campaign.json",
                    "config/dataset-manifest.json","config/preinvoke-catalog.json")}
    result.update({"reserve_opened":False,"root_review_status":"NOT_REVIEWED",
                   "activation_issued":False,"deployment_authorized":False})
    result["parent_build_identity"] = {key: build.get(key) for key in (
        "source_freeze_sha256", "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
        "extension_sha256", "launcher_sha256")}
    return result

def validate_controller_only_successor_build(parent_build: dict, successor_build: dict,
                                             parent_build_sha256: str) -> dict:
    """Bind a controller-only rekey while proving every native/runtime field unchanged."""
    _need(isinstance(parent_build, dict) and isinstance(successor_build, dict), "SUCCESSOR_BUILD_OBJECTS")
    _need(re.fullmatch(r"[0-9a-f]{64}", parent_build_sha256 or "") is not None, "PARENT_BUILD_SHA")
    _need(parent_build.get("source_freeze_sha256") == FREEZE_SHA
          and parent_build.get("package_sha256") == WORKER_PACKAGE_SHA
          and parent_build.get("telemetry_layer_sha256") == LAYER_SHA, "PARENT_BUILD_NOT_RUNTIME99")
    next_source = successor_build.get("source_freeze_sha256")
    _need(isinstance(next_source, str) and re.fullmatch(r"[0-9a-f]{64}", next_source)
          and next_source != FREEZE_SHA, "SUCCESSOR_FREEZE")
    _need(successor_build.get("previous_build_manifest_sha256") == parent_build_sha256,
          "SUCCESSOR_PARENT_BUILD")
    transition = successor_build.get("controller_transition")
    _need(isinstance(transition, dict) and transition.get("parent_build_sha256") == parent_build_sha256
          and isinstance(transition.get("authority_sha256"), str)
          and re.fullmatch(r"[0-9a-f]{64}", transition["authority_sha256"]), "SUCCESSOR_TRANSITION_AUTHORITY")
    fields = ("package_sha256", "telemetry_layer_sha256", "bootstrap_sha256", "extension_sha256",
              "launcher_sha256", "remote_trace_memory_identity", "build_toolchain", "architecture",
              "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
              "extension_payload_install_path", "launcher_rlimit_as_bytes")
    _need(all(parent_build.get(k) == successor_build.get(k) for k in fields), "SUCCESSOR_NATIVE_IDENTITY_CHANGED")
    expected_keys = set(parent_build) | {"source_freeze_sha256", "previous_build_manifest_sha256", "controller_transition"}
    _need(set(successor_build) == expected_keys, "SUCCESSOR_BUILD_KEYSET")
    return {"status":"CONTROLLER_ONLY_SUCCESSOR_SAME_RUNTIME99_NOT_NEW_NATIVE_BUILD",
            "parent_source_freeze_sha256":FREEZE_SHA,
            "successor_source_freeze_sha256":next_source,
            "parent_build_manifest_sha256":parent_build_sha256,
            "same_worker_package":True,"same_telemetry_layer":True,
            "native_qualification_reuse":False,"new_native_qualification_claimed":False,
            "campaign_admission":False}
