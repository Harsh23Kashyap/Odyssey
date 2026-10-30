"""Read-only crosscheck of accepted readiness outputs against saved DuckDB references."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

QUERIES = ("Q1", "Q3", "Q6", "Q9", "Q18")
SCALES = (1, 2, 5, 10)
PARTITIONS = (1, 2)
PACKAGE_REL = Path("evidence/qualification/readiness-duckdb-reference-crosscheck-v1")


def need(ok: bool, code: str) -> None:
    if not ok:
        raise ValueError(code)


def sha(path: Path) -> str:
    need(path.is_file() and not path.is_symlink(), "INPUT_MISSING_OR_SYMLINK:" + str(path))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_bytes())


def decimal_value(value):
    if isinstance(value, dict) and set(value) == {"decimal"}:
        return float(value["decimal"])
    return value


def value_matches(actual, expected, atol: float, rtol: float) -> bool:
    if type(expected) is int:
        return type(actual) is int and actual == expected
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        actual_number = decimal_value(actual)
        if not isinstance(actual_number, (int, float)) or isinstance(actual_number, bool):
            return False
        return math.isfinite(float(actual_number)) and abs(float(actual_number) - float(expected)) <= atol + rtol * abs(float(expected))
    return actual == expected


def rows_match(actual_rows, expected_rows, atol, rtol):
    if len(actual_rows) != len(expected_rows):
        return False
    # All current references have a deterministic output ordering. Q6 is a
    # single-row unordered multiset, for which this positional check is equal.
    for actual, expected in zip(actual_rows, expected_rows):
        if not isinstance(actual, dict) or set(actual) != set(expected):
            return False
        if not all(value_matches(actual[key], expected[key], atol, rtol) for key in expected):
            return False
    return True


def safe_local(root: Path, rel: str) -> Path:
    path = Path(rel)
    need(not path.is_absolute() and ".." not in path.parts, "PATH_SCOPE:" + rel)
    need(not any("reserve" in part.lower() or "confirmation" in part.lower() for part in path.parts), "PROTECTED_PATH_REFUSED")
    current = root
    for part in path.parts:
        current = current / part
        need(not current.is_symlink(), "PATH_SYMLINK:" + rel)
    need(current.is_file(), "FILE_MISSING:" + rel)
    return current


def build(root: Path):
    root = root.resolve()
    config_path = safe_local(root, "config/campaign.json")
    dataset_path = safe_local(root, "config/dataset-manifest.json")
    readiness_raw_path = safe_local(root, "evidence/raw/readiness.jsonl")
    readiness_order_path = safe_local(root, "evidence/orders/readiness.json")
    readiness_cells_path = safe_local(root, "evidence/derived/readiness.cells.json")
    readiness_prov_path = safe_local(root, "evidence/derived/readiness.provenance.json")
    readiness_gate_path = safe_local(root, "evidence/gates/readiness.json")
    oracle_audit_path = safe_local(root, "evidence/validation/current-oracle-input-manifest-audit.json")
    reference_coverage_path = safe_local(root, "evidence/references/coverage.json")
    build_manifest_path = safe_local(root, "evidence/build/manifest.json")

    config = read_json(config_path)
    dataset = read_json(dataset_path)
    order = read_json(readiness_order_path)
    cells_doc = read_json(readiness_cells_path)
    provenance = read_json(readiness_prov_path)
    gate = read_json(readiness_gate_path)
    oracle_audit = read_json(oracle_audit_path)
    coverage = read_json(reference_coverage_path)
    build_manifest = read_json(build_manifest_path)

    readiness_raw_sha = sha(readiness_raw_path)
    need(provenance.get("inputs") and any(x.get("path") == "evidence/raw/readiness.jsonl" and x.get("sha256") == readiness_raw_sha for x in provenance["inputs"]), "READINESS_RAW_PROVENANCE_MISMATCH")
    need(any(x.get("path") == "evidence/orders/readiness.json" and x.get("sha256") == sha(readiness_order_path) for x in provenance["inputs"]), "READINESS_ORDER_PROVENANCE_MISMATCH")
    need(any(x.get("path") == "evidence/derived/readiness.cells.json" and x.get("sha256") == sha(readiness_cells_path) for x in provenance.get("outputs", [])), "READINESS_CELLS_PROVENANCE_MISMATCH")
    need(gate.get("name") == "readiness", "READINESS_GATE_IDENTITY")
    gate_receipt = read_json(safe_local(root, gate["receipt_path"]))
    need(sha(root / gate["receipt_path"]) == gate["receipt_sha256"] and gate_receipt.get("status") == "SUCCEEDED", "READINESS_GATE_RECEIPT_INVALID")
    need(gate_receipt.get("result", {}).get("completed_cells") == 40 and gate_receipt.get("result", {}).get("state") == "CAPTURE_COMPLETE", "READINESS_GATE_NOT_COMPLETE")
    cells = cells_doc.get("cells", {})
    need(cells_doc.get("block") == "readiness" and len(cells) == 40, "READINESS_CELL_MATRIX_INVALID")
    expected_cell_ids = {f"{q}-sf{sf}-m10240-n{n}" for q in QUERIES for sf in SCALES for n in PARTITIONS}
    need(set(cells) == expected_cell_ids and all(v.get("terminal_status") == "COMPLETE" for v in cells.values()), "READINESS_ACCEPTED_MATRIX_NOT_40_COMPLETE")

    worker_rel = build_manifest.get("worker_package_path")
    need(isinstance(worker_rel, str), "BUILD_WORKER_PATH_MISSING")
    worker_path = safe_local(root, worker_rel)
    worker_sha = sha(worker_path)

    need(oracle_audit.get("status") == "PASS" and oracle_audit.get("kind") == "CURRENT_ORACLE_INPUT_IDENTITY_AUDIT_NO_ENGINE_RERUN", "ORACLE_INPUT_AUDIT_NOT_PASS")
    matrix = oracle_audit.get("matrix", {})
    need(matrix.get("audited_pairs") == matrix.get("expected_pairs") == 20 and not oracle_audit.get("failures"), "ORACLE_INPUT_MATRIX_INVALID")
    need(coverage.get("generated") == coverage.get("expected_main_combinations") == 20, "REFERENCE_COVERAGE_MATRIX_INVALID")
    need(coverage.get("datafusion_crosscheck_status") == "PENDING", "HISTORICAL_PENDING_FLAG_CHANGED")

    refs = {}
    reference_records = {}
    for q in QUERIES:
        for sf in SCALES:
            rel = f"evidence/references/{q}-SF{sf}.json"
            path = safe_local(root, rel)
            digest = sha(path)
            record = next((r for r in coverage.get("records", []) if r.get("query") == q and r.get("scale_factor") == sf), None)
            need(record and record.get("status") == "DUCKDB_REFERENCE_GENERATED" and record.get("sha256") == digest, "REFERENCE_COVERAGE_BINDING_MISMATCH:" + q + ":" + str(sf))
            ref = read_json(path)
            need(ref.get("query") == q and ref.get("scale_factor") == sf and ref.get("oracle", {}).get("engine") == "DuckDB" and ref.get("oracle", {}).get("source") == "actual_local_execution", "REFERENCE_IDENTITY_INVALID:" + q + ":" + str(sf))
            need(ref.get("row_count") == len(ref.get("rows", [])), "REFERENCE_ROW_COUNT_INVALID")
            refs[q, sf] = (ref, digest)
            reference_records[f"{q}-SF{sf}"] = {"path": rel, "sha256": digest, "input_identity": ref["input_identity"], "sql_sha256": ref["sql_sha256"], "row_count": ref["row_count"]}

    manifest_inputs = {(x["table"], x["scale_factor"]): x for x in dataset.get("files", [])}
    comparisons = {(x.get("query"), x.get("scale_factor")): x for x in oracle_audit.get("comparisons", [])}
    need(len(comparisons) == 20, "ORACLE_INPUT_COMPARISON_COUNT")
    for (q, sf), (ref, _) in refs.items():
        comp = comparisons.get((q, sf))
        need(comp and comp.get("oracle_engine") == "DuckDB" and not comp.get("mismatches"), "ORACLE_INPUT_PAIR_AUDIT_MISSING")
        # Every table in the saved DuckDB declaration must bind to the current manifest.
        for item in ref.get("inputs", []):
            declared = manifest_inputs.get((item["table"], sf))
            need(declared and item.get("sha256") == declared.get("sha256") and item.get("bytes") == declared.get("size_bytes"), "REFERENCE_DATASET_INPUT_MISMATCH:" + q + ":" + str(sf) + ":" + item["table"])

    ledger_rows = [json.loads(line) for line in readiness_raw_path.read_bytes().splitlines()]
    dispatches = {r["attempt_id"]: r for r in ledger_rows if r.get("record_type") == "DISPATCH"}
    outcome_rows = [r for r in ledger_rows if r.get("record_type") == "OUTCOME"]
    results_by_cell = {cell_id: [] for cell_id in expected_cell_ids}
    numeric_summary = {}
    for row in outcome_rows:
        aid = row.get("attempt_id")
        dispatch = dispatches.get(aid)
        if not dispatch:
            continue
        obs = row.get("observation", {})
        identities = obs.get("identities", {})
        if (identities.get("build") != worker_sha
                or dispatch.get("deployment_identity", {}).get("package_sha256") != worker_sha
                or obs.get("query_success") is not True
                or obs.get("correctness_success") is not True):
            continue
        cell_id = row.get("cell_id")
        need(cell_id in expected_cell_ids and dispatch.get("cell_id") == cell_id, "READINESS_RESULT_CELL_INVALID")
        request_rel = dispatch.get("request_path")
        request_path = safe_local(root, request_rel)
        request_sha = sha(request_path)
        need(request_sha == dispatch.get("request_sha256"), "READINESS_REQUEST_HASH_MISMATCH")
        request = read_json(request_path)
        spec = obs.get("spec", {})
        q, sf, n = spec.get("query"), spec.get("scale_factor"), spec.get("target_partitions")
        need(cell_id == f"{q}-sf{sf}-m10240-n{n}" and (q, sf) in refs, "READINESS_REQUEST_SPEC_MISMATCH")
        need(all(request.get(k) == row.get(k) == dispatch.get(k) for k in ("attempt_id", "cell_id", "block")) and request.get("block") == "readiness", "READINESS_ATTEMPT_IDENTITY_MISMATCH")
        ref, ref_sha = refs[q, sf]
        need(identities.get("data") == sha(dataset_path) and identities.get("sql") == ref["sql_sha256"] and identities.get("reference") == ref_sha, "READINESS_REFERENCE_IDENTITY_MISMATCH")
        input_map = {(x.get("table"), sf): x for x in ref.get("inputs", [])}
        effective_inputs = obs.get("effective_inputs", [])
        need(effective_inputs, "READINESS_EFFECTIVE_INPUTS_MISSING")
        for actual_input in effective_inputs:
            expected_input = input_map.get((actual_input.get("table"), sf))
            need(expected_input is not None and actual_input.get("sha256") == expected_input.get("sha256") and actual_input.get("size_bytes") == expected_input.get("bytes"), "READINESS_INPUT_REFERENCE_MISMATCH")
        relevant_tables = set(dataset.get("query_tables", {}).get(q, []))
        need({x.get("table") for x in effective_inputs} == relevant_tables, "READINESS_QUERY_INPUT_SET_MISMATCH")

        index_rel = row.get("artifact_index_path")
        index_path = safe_local(root, index_rel)
        index = read_json(index_path)
        candidates = [x for x in index.get("artifacts", []) if x.get("source", {}).get("key", "").endswith("/observation.json")]
        need(len(candidates) == 1, "OBSERVATION_ARTIFACT_INDEX_INVALID")
        artifact = candidates[0]
        object_path = safe_local(root, artifact["path"])
        object_sha = sha(object_path)
        need(object_sha == artifact.get("sha256") == artifact.get("source", {}).get("sha256"), "OBSERVATION_OBJECT_HASH_MISMATCH")
        archived_obs = read_json(object_path)
        need(archived_obs.get("attempt_id") == aid and archived_obs.get("cell_id") == cell_id and archived_obs.get("result_rows") == obs.get("result_rows"), "OBSERVATION_OBJECT_LEDGER_MISMATCH")

        policy = ref["numeric_policy"]
        rows_ok = rows_match(obs.get("result_rows", []), ref.get("rows", []), policy["atol"], policy["rtol"])
        need(rows_ok, "DUCKDB_ROW_VALUE_MISMATCH:" + cell_id)
        results_by_cell[cell_id].append({"attempt_id": aid, "request_path": request_rel, "request_sha256": request_sha,
                                         "artifact_index_path": index_rel, "artifact_index_sha256": sha(index_path),
                                         "observation_object_path": artifact["path"], "observation_object_sha256": object_sha,
                                         "worker_result_digest": obs.get("result_digest"), "comparison": "MATCH"})
        numeric_summary[q, sf] = {"atol": policy["atol"], "rtol": policy["rtol"], "formula": policy["formula"]}

    need(all(results_by_cell.values()), "READINESS_RESULT_MATRIX_MISSING_CELLS")
    need(len(results_by_cell) == 40, "READINESS_RESULT_MATRIX_NOT_40")
    cell_results = []
    for cell_id in sorted(results_by_cell):
        q, sf, _, n = cell_id.split("-")
        sf = int(sf[2:])
        candidates = sorted(results_by_cell[cell_id], key=lambda x: x["attempt_id"])
        need(cells[cell_id]["terminal_status"] == "COMPLETE", "CELL_NOT_ACCEPTED_COMPLETE")
        # Repeated successful captures within a cell must agree byte-for-byte on
        # the worker result digest; report every compared attempt regardless.
        need(len({x["worker_result_digest"] for x in candidates}) == 1, "REPEATED_RESULT_DIGEST_DISAGREEMENT:" + cell_id)
        cell_results.append({"cell_id": cell_id, "query": q, "scale_factor": sf, "target_partitions": int(n[1:]),
                             "readiness_cell_status": cells[cell_id]["terminal_status"],
                             "reference_path": reference_records[f"{q}-SF{sf}"]["path"],
                             "reference_sha256": refs[q, sf][1], "reference_row_count": refs[q, sf][0]["row_count"],
                             "attempt_output_count": len(candidates), "attempt_outputs": candidates,
                             "comparison": "MATCH"})

    return {
        "schema_version": 1,
        "status": "ACCEPTED_READINESS_40_CELLS_MATCH_ALL_20_SAVED_DUCKDB_REFERENCES",
        "scope": "Read-only comparison of saved accepted-readiness output rows to existing DuckDB reference JSON; no query rerun, AWS, current confirmation, reserve, or ledger mutation.",
        "counts": {"accepted_readiness_cells": len(cell_results), "duckdb_reference_pairs": len(reference_records),
                   "current_worker_successful_attempt_outputs_compared": sum(len(x["attempt_outputs"]) for x in cell_results),
                   "distinct_query_scale_pairs_covered": len(numeric_summary)},
        "readiness_provenance": {
            "gate_path": str(readiness_gate_path.relative_to(root)), "gate_sha256": sha(readiness_gate_path),
            "gate_receipt_path": gate["receipt_path"], "gate_receipt_sha256": gate["receipt_sha256"],
            "ledger_path": str(readiness_raw_path.relative_to(root)), "ledger_sha256": readiness_raw_sha,
            "order_path": str(readiness_order_path.relative_to(root)), "order_sha256": sha(readiness_order_path),
            "cells_path": str(readiness_cells_path.relative_to(root)), "cells_sha256": sha(readiness_cells_path),
            "provenance_path": str(readiness_prov_path.relative_to(root)), "provenance_sha256": sha(readiness_prov_path),
            "accepted_cell_matrix_sha256": sha(readiness_cells_path),
            "worker_package_path": worker_rel, "worker_package_sha256": worker_sha,
        },
        "duckdb_reference_input_provenance": {
            "reference_coverage_path": str(reference_coverage_path.relative_to(root)), "reference_coverage_sha256": sha(reference_coverage_path),
            "historical_coverage_status_preserved": coverage["datafusion_crosscheck_status"],
            "current_input_audit_path": str(oracle_audit_path.relative_to(root)), "current_input_audit_sha256": sha(oracle_audit_path),
            "current_input_audit_status": oracle_audit["status"], "dataset_manifest_path": str(dataset_path.relative_to(root)),
            "dataset_manifest_sha256": sha(dataset_path), "reference_pairs": reference_records,
        },
        "comparison_policy": {"categorical_and_integer_values": "exact", "numeric_values": "saved per-reference atol/rtol policy", "row_order": "reference order; Q6 unordered reference has one row", "per_pair_policies": {f"{q}-SF{sf}": pol for (q, sf), pol in numeric_summary.items()}},
        "cells": cell_results,
        "limitations": [
            "This crosscheck establishes value agreement for the saved readiness result rows and saved DuckDB references under the recorded tolerance; it is not a new engine execution.",
            "The original coverage.json DataFusion crosscheck flag remains PENDING and is not rewritten.",
            "Readiness qualification and its existing accepted-cell semantics are inherited from the linked readiness gate and provenance; no current confirmation or reserve material was opened.",
            "No source Parquet bytes were rehashed here; the linked current-oracle-input identity audit compares reference declarations against the dataset manifest without rerunning DuckDB.",
        ],
    }


def write_once(path: Path, data: bytes):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        import os
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    summary = build(root)
    output_dir = root / PACKAGE_REL
    need(not output_dir.is_symlink(), "OUTPUT_PACKAGE_SYMLINK")
    if output_dir.exists():
        need(output_dir.is_dir() and set(output_dir.iterdir()) == {Path(__file__).resolve()}, "OUTPUT_PACKAGE_NOT_FRESH")
    else:
        output_dir.mkdir(parents=True, exist_ok=False)
    summary_path = output_dir / "summary.json"
    write_once(summary_path, (json.dumps(summary, sort_keys=True, indent=2, allow_nan=False) + "\n").encode())
    readme = """# Accepted readiness to DuckDB reference crosscheck\n\nThis is a linked, read-only crosscheck of the accepted 40-cell readiness matrix against the 20 existing DuckDB query/scale reference files. It validates the current readiness ledger/provenance and gate receipt, current worker identity, dispatched request identities, local archived observation object hashes, query-relevant input hashes, reference identities, exact categorical/integer values, and the saved per-reference numeric tolerance for all result rows.\n\nThe script compares saved output only. It does not rerun DuckDB or DataFusion, access AWS, read current confirmation or reserve, or mutate raw/derived ledgers. `summary.json` contains per-cell and per-attempt linkage plus all 20 reference hashes. The historical `evidence/references/coverage.json` DataFusion crosscheck status remains `PENDING`; this package supplies separate evidence and does not rewrite that historical file.\n\nRun with `python3 -B evidence/qualification/readiness-duckdb-reference-crosscheck-v1/crosscheck.py --root .` to create a new package directory. The action receipt for the recorded run binds its inputs and output hash.\n"""
    readme_path = output_dir / "README.md"
    write_once(readme_path, readme.encode())
    print(json.dumps({"status": summary["status"], "summary_path": str(summary_path.relative_to(root)),
                      "cells": summary["counts"]["accepted_readiness_cells"],
                      "reference_pairs": summary["counts"]["duckdb_reference_pairs"],
                      "outputs_compared": summary["counts"]["current_worker_successful_attempt_outputs_compared"]}, sort_keys=True))


if __name__ == "__main__":
    main()
