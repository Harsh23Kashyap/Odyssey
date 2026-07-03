#!/usr/bin/env python3
"""Summarize DataFusion benchmark result folders for plotting and model fitting."""

from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def as_float(row: dict[str, str], key: str) -> float:
    value = row.get(key, "")
    return float(value) if value else 0.0


def as_int(row: dict[str, str], key: str) -> int:
    value = row.get(key, "")
    return int(float(value)) if value else 0


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = round((len(ordered) - 1) * pct)
    return ordered[index]


def median(values: list[float]) -> float:
    return statistics.median(values) if values else 0.0


def mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def summarize_group(rows: list[dict[str, str]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)

    summaries = []
    for name, group in grouped.items():
        medians = [as_float(row, "median_execution_ms") for row in group]
        p95s = [as_float(row, "p95_execution_ms") for row in group]
        cvs = [as_float(row, "coefficient_of_variation") for row in group]
        summaries.append(
            {
                key: name,
                "pair_count": len(group),
                "median_of_median_ms": round(median(medians), 6),
                "mean_of_median_ms": round(mean(medians), 6),
                "p95_of_median_ms": round(percentile(medians, 0.95), 6),
                "max_median_ms": round(max(medians) if medians else 0.0, 6),
                "median_p95_ms": round(median(p95s), 6),
                "median_cv": round(median(cvs), 6),
            }
        )

    return sorted(summaries, key=lambda item: item["median_of_median_ms"], reverse=True)


def sql_primitives(row: dict[str, str]) -> set[str]:
    chain = set(row["operator_chain"].split("|"))
    primitives = {"FROM/SCAN"}
    mapping = {
        "projection": "SELECT/PROJECTION",
        "filter": "WHERE/FILTER",
        "group_by": "GROUP BY",
        "sort": "ORDER BY/SORT",
        "join": "JOIN",
        "limit": "LIMIT",
        "distinct": "DISTINCT",
        "aggregate": "AGGREGATE",
        "union": "UNION",
        "union_all": "UNION ALL",
    }
    for operator, label in mapping.items():
        if operator in chain:
            primitives.add(label)
    return primitives


def summarize_primitives(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    benchmarks_by_primitive: dict[str, set[str]] = defaultdict(set)
    datasets_by_primitive: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        for primitive in sql_primitives(row):
            grouped[primitive].append(row)
            benchmarks_by_primitive[primitive].add(row["benchmark_id"])
            datasets_by_primitive[primitive].add(row["dataset_name"])

    summaries = []
    for primitive, group in grouped.items():
        medians = [as_float(row, "median_execution_ms") for row in group]
        slowest = max(group, key=lambda row: as_float(row, "median_execution_ms"))
        summaries.append(
            {
                "primitive": primitive,
                "pair_count": len(group),
                "benchmark_count": len(benchmarks_by_primitive[primitive]),
                "dataset_count": len(datasets_by_primitive[primitive]),
                "median_of_median_ms": round(median(medians), 6),
                "mean_of_median_ms": round(mean(medians), 6),
                "p95_of_median_ms": round(percentile(medians, 0.95), 6),
                "max_median_ms": round(max(medians), 6),
                "slowest_benchmark_id": slowest["benchmark_id"],
                "slowest_dataset_name": slowest["dataset_name"],
                "slowest_dataset_median_ms": round(as_float(slowest, "median_execution_ms"), 6),
            }
        )

    return sorted(summaries, key=lambda item: item["median_of_median_ms"], reverse=True)


def isolated_baseline_group(benchmark_id: str) -> str | None:
    groups = {
        "FROM/SCAN": {"scan_full"},
        "SELECT/PROJECTION": {"projection_narrow", "projection_wide"},
        "WHERE/FILTER": {"filter_numeric", "filter_boolean", "filter_string"},
        "GROUP BY": {"groupby_count", "groupby_sum", "groupby_avg"},
        "AGGREGATE": {"aggregate_count_all", "aggregate_sum", "aggregate_avg"},
        "ORDER BY/SORT": {"sort_full", "sort_ordered"},
        "JOIN": {"join_fact_dim"},
        "LEFT JOIN": {"left_join_fact_dim"},
        "LIMIT": {"limit_only"},
        "ORDER BY + LIMIT/TOP-K": {"topk"},
        "DISTINCT": {"distinct_key"},
        "UNION": {"union_distinct_baseline"},
        "UNION ALL": {"union_all_baseline"},
    }
    for label, benchmark_ids in groups.items():
        if benchmark_id in benchmark_ids:
            return label
    return None


def summarize_isolated_baselines(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        label = isolated_baseline_group(row["benchmark_id"])
        if label:
            grouped[label].append(row)

    summaries = []
    for label, group in grouped.items():
        medians = [as_float(row, "median_execution_ms") for row in group]
        slowest = max(group, key=lambda row: as_float(row, "median_execution_ms"))
        summaries.append(
            {
                "operation": label,
                "pair_count": len(group),
                "benchmark_ids": "|".join(sorted({row["benchmark_id"] for row in group})),
                "median_of_median_ms": round(median(medians), 6),
                "mean_of_median_ms": round(mean(medians), 6),
                "p95_of_median_ms": round(percentile(medians, 0.95), 6),
                "max_median_ms": round(max(medians), 6),
                "slowest_benchmark_id": slowest["benchmark_id"],
                "slowest_dataset_name": slowest["dataset_name"],
                "slowest_dataset_median_ms": round(as_float(slowest, "median_execution_ms"), 6),
            }
        )

    return sorted(summaries, key=lambda item: item["median_of_median_ms"], reverse=True)


def iteration_total_ms(row: dict[str, str]) -> float:
    values = row.get("all_iteration_ms", "")
    if not values:
        return 0.0
    return sum(float(value) for value in values.split("|") if value)


def summarize_pair_triplet_benchmarks(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if row["phase"] in {"2", "3"}:
            grouped[row["benchmark_id"]].append(row)

    summaries = []
    for benchmark_id, group in grouped.items():
        medians = [as_float(row, "median_execution_ms") for row in group]
        means = [as_float(row, "mean_execution_ms") for row in group]
        p95s = [as_float(row, "p95_execution_ms") for row in group]
        slowest = max(group, key=lambda row: as_float(row, "median_execution_ms"))
        phase = int(group[0]["phase"])
        summaries.append(
            {
                "benchmark_id": benchmark_id,
                "phase": phase,
                "combination_type": "pair" if phase == 2 else "triplet",
                "operator_chain": group[0]["operator_chain"],
                "dataset_pair_count": len(group),
                "total_median_time_ms": round(sum(medians), 6),
                "total_mean_time_ms": round(sum(means), 6),
                "total_measured_iteration_time_ms": round(sum(iteration_total_ms(row) for row in group), 6),
                "median_of_median_ms": round(median(medians), 6),
                "p95_of_median_ms": round(percentile(medians, 0.95), 6),
                "max_median_ms": round(max(medians), 6),
                "slowest_dataset_name": slowest["dataset_name"],
                "slowest_dataset_median_ms": round(as_float(slowest, "median_execution_ms"), 6),
            }
        )

    return sorted(summaries, key=lambda item: (item["phase"], -item["total_median_time_ms"]))


def matrix_section_name(line: str) -> str | None:
    match = re.match(r"##\s+\d+\.\s+(One-Operator|Two-Operator|Three-Operator|Four-Operator)", line)
    if not match:
        return None
    return match.group(1).replace("-Operator", "").lower()


def benchmark_matrix_coverage(rows: list[dict[str, str]], run_id: str) -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parents[2]
    matrix_path = repo_root / "docs/tasks/datafusion-operator-benchmark-matrix.md"
    query_spec_path = repo_root / "datafusion-demo/benchmarks/benchmark_queries.json"
    ids_by_section: dict[str, list[str]] = {}
    section: str | None = None

    if matrix_path.exists():
        for line in matrix_path.read_text().splitlines():
            maybe_section = matrix_section_name(line)
            if maybe_section:
                section = maybe_section
                ids_by_section[section] = []
                continue
            if section and line.startswith("| `"):
                ids_by_section[section].append(line.split("`")[1])

    spec_ids: set[str] = set()
    if query_spec_path.exists():
        spec_ids = {query["benchmark_id"] for query in json.loads(query_spec_path.read_text())["queries"]}

    completed_ids = {row["benchmark_id"] for row in rows}
    coverage = [
        {
            "section": section_name,
            "benchmark_id": benchmark_id,
            "in_query_spec": benchmark_id in spec_ids,
            "has_results": benchmark_id in completed_ids,
        }
        for section_name, benchmark_ids in ids_by_section.items()
        for benchmark_id in benchmark_ids
    ]

    benchmark_rows = []
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["benchmark_id"]].append(row)
    for benchmark_id, group in grouped.items():
        medians = [as_float(row, "median_execution_ms") for row in group]
        p95s = [as_float(row, "p95_execution_ms") for row in group]
        slowest = max(group, key=lambda row: as_float(row, "median_execution_ms"))
        benchmark_rows.append(
            {
                "benchmark_id": benchmark_id,
                "phase": int(group[0]["phase"]),
                "operator_chain": group[0]["operator_chain"],
                "pair_count": len(group),
                "median_ms": round(median(medians), 6),
                "p95_ms": round(percentile(p95s, 0.95), 6),
                "max_ms": round(max(medians), 6),
                "slowest_dataset": slowest["dataset_name"],
                "slowest_dataset_median_ms": round(as_float(slowest, "median_execution_ms"), 6),
            }
        )

    return {
        "run_id": run_id,
        "matrix_counts": {section_name: len(benchmark_ids) for section_name, benchmark_ids in ids_by_section.items()},
        "matrix_total": sum(len(benchmark_ids) for benchmark_ids in ids_by_section.values()),
        "query_spec_count": len(spec_ids),
        "completed_benchmark_count": len(completed_ids),
        "coverage": coverage,
        "benchmark_rows": sorted(benchmark_rows, key=lambda item: (item["phase"], -item["median_ms"])),
        "missing_from_query_spec": [item["benchmark_id"] for item in coverage if not item["in_query_spec"]],
        "in_spec_no_results": sorted(spec_ids - completed_ids),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze a DataFusion benchmark result folder.")
    parser.add_argument("run_dir", type=Path, help="Path to a benchmarks/results/<run-id> folder.")
    args = parser.parse_args()

    run_dir = args.run_dir.resolve()
    results_path = run_dir / "results.csv"
    summary_path = run_dir / "run_summary.json"
    if not results_path.exists():
        raise SystemExit(f"Missing results file: {results_path}")
    if not summary_path.exists():
        raise SystemExit(f"Missing run summary: {summary_path}")

    with results_path.open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    run_summary = json.loads(summary_path.read_text())

    phase_summary = summarize_group(rows, "phase")
    operator_summary = summarize_group(rows, "operator_chain")
    benchmark_summary = summarize_group(rows, "benchmark_id")
    dataset_shape_summary = summarize_group(rows, "dataset_shape")

    row_count_summary = summarize_group(rows, "rows")
    compression_summary = summarize_group(rows, "compression")
    primitive_summary = summarize_primitives(rows)
    isolated_baseline_summary = summarize_isolated_baselines(rows)
    pair_triplet_summary = summarize_pair_triplet_benchmarks(rows)
    granular_matrix_analysis = benchmark_matrix_coverage(rows, run_summary["run_id"])

    top_slowest = sorted(rows, key=lambda row: as_float(row, "median_execution_ms"), reverse=True)[:25]
    top_slowest_rows = [
        {
            "benchmark_id": row["benchmark_id"],
            "dataset_name": row["dataset_name"],
            "operator_chain": row["operator_chain"],
            "rows": as_int(row, "rows"),
            "columns": as_int(row, "columns"),
            "input_bytes": as_int(row, "input_bytes"),
            "median_execution_ms": round(as_float(row, "median_execution_ms"), 6),
            "p95_execution_ms": round(as_float(row, "p95_execution_ms"), 6),
            "coefficient_of_variation": round(as_float(row, "coefficient_of_variation"), 6),
        }
        for row in top_slowest
    ]

    total_input_bytes = sum(as_int(row, "input_bytes") for row in rows)
    analysis = {
        "run_id": run_summary["run_id"],
        "source_results": str(results_path),
        "successful_pairs": len(rows),
        "unique_queries": len({row["benchmark_id"] for row in rows}),
        "unique_datasets": len({row["dataset_name"] for row in rows}),
        "total_input_bytes_counted_per_pair": total_input_bytes,
        "median_runtime_ms_over_pairs": round(median([as_float(row, "median_execution_ms") for row in rows]), 6),
        "p95_runtime_ms_over_pairs": round(percentile([as_float(row, "median_execution_ms") for row in rows], 0.95), 6),
        "max_runtime_ms_over_pairs": round(max(as_float(row, "median_execution_ms") for row in rows), 6),
        "phase_summary": phase_summary,
        "operator_summary": operator_summary,
        "benchmark_summary": benchmark_summary,
        "dataset_shape_summary": dataset_shape_summary,
        "row_count_summary": row_count_summary,
        "compression_summary": compression_summary,
        "primitive_summary": primitive_summary,
        "isolated_baseline_summary": isolated_baseline_summary,
        "pair_triplet_summary": pair_triplet_summary,
        "granular_matrix_analysis": granular_matrix_analysis,
        "top_slowest": top_slowest_rows,
    }

    (run_dir / "analysis_summary.json").write_text(json.dumps(analysis, indent=2))
    (run_dir / "granular_matrix_analysis.json").write_text(json.dumps(granular_matrix_analysis, indent=2))
    write_csv(
        run_dir / "phase_summary.csv",
        phase_summary,
        ["phase", "pair_count", "median_of_median_ms", "mean_of_median_ms", "p95_of_median_ms", "max_median_ms", "median_p95_ms", "median_cv"],
    )
    write_csv(
        run_dir / "operator_summary.csv",
        operator_summary,
        ["operator_chain", "pair_count", "median_of_median_ms", "mean_of_median_ms", "p95_of_median_ms", "max_median_ms", "median_p95_ms", "median_cv"],
    )
    write_csv(
        run_dir / "benchmark_summary.csv",
        benchmark_summary,
        ["benchmark_id", "pair_count", "median_of_median_ms", "mean_of_median_ms", "p95_of_median_ms", "max_median_ms", "median_p95_ms", "median_cv"],
    )
    write_csv(
        run_dir / "top_slowest.csv",
        top_slowest_rows,
        ["benchmark_id", "dataset_name", "operator_chain", "rows", "columns", "input_bytes", "median_execution_ms", "p95_execution_ms", "coefficient_of_variation"],
    )
    write_csv(
        run_dir / "primitive_operator_summary.csv",
        primitive_summary,
        [
            "primitive",
            "pair_count",
            "benchmark_count",
            "dataset_count",
            "median_of_median_ms",
            "mean_of_median_ms",
            "p95_of_median_ms",
            "max_median_ms",
            "slowest_benchmark_id",
            "slowest_dataset_name",
            "slowest_dataset_median_ms",
        ],
    )
    write_csv(
        run_dir / "isolated_operator_baselines.csv",
        isolated_baseline_summary,
        [
            "operation",
            "pair_count",
            "benchmark_ids",
            "median_of_median_ms",
            "mean_of_median_ms",
            "p95_of_median_ms",
            "max_median_ms",
            "slowest_benchmark_id",
            "slowest_dataset_name",
            "slowest_dataset_median_ms",
        ],
    )
    write_csv(
        run_dir / "pair_triplet_summary.csv",
        pair_triplet_summary,
        [
            "benchmark_id",
            "phase",
            "combination_type",
            "operator_chain",
            "dataset_pair_count",
            "total_median_time_ms",
            "total_mean_time_ms",
            "total_measured_iteration_time_ms",
            "median_of_median_ms",
            "p95_of_median_ms",
            "max_median_ms",
            "slowest_dataset_name",
            "slowest_dataset_median_ms",
        ],
    )

    print(f"Run: {analysis['run_id']}")
    print(f"Successful pairs: {analysis['successful_pairs']}")
    print(f"Unique queries: {analysis['unique_queries']}")
    print(f"Unique datasets: {analysis['unique_datasets']}")
    print(f"Median pair runtime: {analysis['median_runtime_ms_over_pairs']} ms")
    print(f"P95 pair runtime: {analysis['p95_runtime_ms_over_pairs']} ms")
    print(f"Analysis: {run_dir / 'analysis_summary.json'}")


if __name__ == "__main__":
    main()
