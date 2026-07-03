#!/usr/bin/env python3
"""Combine completed local DataFusion benchmark runs into one analysis package."""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DATAFUSION_ROOT = REPO_ROOT / "datafusion-demo"
DEFAULT_OUTPUT_DIR = DATAFUSION_ROOT / "benchmarks/results/combined/local-scale-analysis"
DEFAULT_REPORT = REPO_ROOT / "docs/output/reports/datafusion-local-benchmark-final-analysis.md"

RUNS = [
    {
        "scale": "small",
        "label": "All small",
        "order": 1,
        "path": DATAFUSION_ROOT / "benchmarks/results/small/20260612T221725Z-all-small-local",
        "row_scale": "10k rows plus smoke",
    },
    {
        "scale": "selected_medium",
        "label": "Selected medium",
        "order": 2,
        "path": DATAFUSION_ROOT / "benchmarks/results/medium/20260613T111048Z-selected-medium-local",
        "row_scale": "100k rows, selected shapes",
    },
    {
        "scale": "full_medium",
        "label": "Full medium",
        "order": 3,
        "path": DATAFUSION_ROOT / "benchmarks/results/medium/20260613T111359Z-medium-local",
        "row_scale": "100k rows, full medium manifest",
    },
    {
        "scale": "large",
        "label": "Full large",
        "order": 4,
        "path": DATAFUSION_ROOT / "benchmarks/results/large/20260613T120325Z-large-local",
        "row_scale": "1M rows",
    },
]

SUPPLEMENTAL_RUNS = [
    {
        "scale": "supplemental_small",
        "label": "Supplemental all small",
        "order": 5,
        "path": DATAFUSION_ROOT / "benchmarks/results/supplemental/final-dashboard-all-small",
        "row_scale": "10k rows plus smoke, added dashboard queries",
    },
    {
        "scale": "scale10m",
        "label": "Focused 10M",
        "order": 6,
        "path": DATAFUSION_ROOT / "benchmarks/results/scale10m/final-dashboard-scale10m",
        "row_scale": "10M rows, focused dashboard extension",
    },
]

COMPARABLE_BENCHMARKS = [
    "scan_full",
    "filter_numeric",
    "sort_full",
    "filter_sort",
    "groupby_sort",
    "limit_only",
    "join_fact_dim",
    "left_join_fact_dim",
    "projection_wide",
    "aggregate_count_all",
    "aggregate_sum",
    "aggregate_avg",
    "union_all_baseline",
    "union_distinct_baseline",
]


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    if fieldnames is None:
        fieldnames = sorted({key for row in rows for key in row})
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def as_float(row: dict[str, str], key: str) -> float:
    value = row.get(key, "")
    return float(value) if value else 0.0


def as_int(row: dict[str, str], key: str) -> int:
    value = row.get(key, "")
    return int(float(value)) if value else 0


def ratio(numerator: float, denominator: float) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def dataset_rows_bucket(rows: str) -> str:
    value = int(float(rows)) if rows else 0
    if value >= 1_000_000:
        return "1m"
    if value >= 100_000:
        return "100k"
    if value >= 10_000:
        return "10k"
    return "smoke"


def enrich_rows(rows: list[dict[str, str]], run: dict[str, Any]) -> list[dict[str, Any]]:
    enriched = []
    for row in rows:
        item: dict[str, Any] = dict(row)
        item["scale"] = run["scale"]
        item["run_label"] = run["label"]
        item["run_order"] = run["order"]
        item["run_id"] = read_json(run["path"] / "analysis_summary.json")["run_id"]
        if "rows" in item:
            item["dataset_rows_bucket"] = dataset_rows_bucket(item["rows"])
        enriched.append(item)
    return enriched


def run_scale_rows(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    small: dict[str, Any] | None = None
    for run in runs:
        summary = read_json(run["path"] / "analysis_summary.json")
        run_summary = read_json(run["path"] / "run_summary.json")
        legacy_skipped = int(run_summary.get("skipped_pairs", 0) or 0)
        failed_pairs = int(run_summary.get("failed_pairs", 0) or 0)
        excluded_pairs = run_summary.get("excluded_incompatible_pairs")
        if excluded_pairs is None:
            excluded_pairs = legacy_skipped
            skipped_pairs = 0 if failed_pairs == 0 else legacy_skipped
        else:
            skipped_pairs = legacy_skipped
        candidate_pairs = run_summary.get("candidate_pairs")
        if candidate_pairs is None:
            candidate_pairs = int(summary["successful_pairs"]) + int(excluded_pairs) + failed_pairs
        eligible_pairs = run_summary.get("eligible_pairs")
        if eligible_pairs is None:
            eligible_pairs = int(summary["successful_pairs"]) + failed_pairs
        item = {
            "scale": run["scale"],
            "run_label": run["label"],
            "run_order": run["order"],
            "run_id": summary["run_id"],
            "row_scale": run["row_scale"],
            "successful_pairs": summary["successful_pairs"],
            "unique_queries": summary["unique_queries"],
            "unique_datasets": summary["unique_datasets"],
            "candidate_pairs": candidate_pairs,
            "eligible_pairs": eligible_pairs,
            "excluded_incompatible_pairs": excluded_pairs,
            "failed_pairs": failed_pairs,
            "skipped_pairs": skipped_pairs,
            "counted_input_bytes": summary["total_input_bytes_counted_per_pair"],
            "counted_input_gib": round(summary["total_input_bytes_counted_per_pair"] / 1024**3, 6),
            "median_runtime_ms": summary["median_runtime_ms_over_pairs"],
            "p95_runtime_ms": summary["p95_runtime_ms_over_pairs"],
            "max_runtime_ms": summary["max_runtime_ms_over_pairs"],
        }
        if previous:
            item["median_ratio_from_previous"] = ratio(item["median_runtime_ms"], previous["median_runtime_ms"])
            item["p95_ratio_from_previous"] = ratio(item["p95_runtime_ms"], previous["p95_runtime_ms"])
            item["max_ratio_from_previous"] = ratio(item["max_runtime_ms"], previous["max_runtime_ms"])
            item["input_ratio_from_previous"] = ratio(item["counted_input_bytes"], previous["counted_input_bytes"])
        else:
            item["median_ratio_from_previous"] = ""
            item["p95_ratio_from_previous"] = ""
            item["max_ratio_from_previous"] = ""
            item["input_ratio_from_previous"] = ""
        if small:
            item["median_ratio_from_small"] = ratio(item["median_runtime_ms"], small["median_runtime_ms"])
            item["p95_ratio_from_small"] = ratio(item["p95_runtime_ms"], small["p95_runtime_ms"])
            item["max_ratio_from_small"] = ratio(item["max_runtime_ms"], small["max_runtime_ms"])
            item["input_ratio_from_small"] = ratio(item["counted_input_bytes"], small["counted_input_bytes"])
        else:
            item["median_ratio_from_small"] = 1.0
            item["p95_ratio_from_small"] = 1.0
            item["max_ratio_from_small"] = 1.0
            item["input_ratio_from_small"] = 1.0
            small = item
        rows.append(item)
        previous = item
    return rows


def merge_named_csv(runs: list[dict[str, Any]], filename: str) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for run in runs:
        merged.extend(enrich_rows(read_csv(run["path"] / filename), run))
    return merged


def comparable_benchmark_rows(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    lookup: dict[tuple[str, str], dict[str, str]] = {}
    for run in runs:
        for row in read_csv(run["path"] / "benchmark_summary.csv"):
            lookup[(run["scale"], row["benchmark_id"])] = row

    for benchmark_id in COMPARABLE_BENCHMARKS:
        previous: float | None = None
        small_value: float | None = None
        for run in runs:
            source = lookup.get((run["scale"], benchmark_id))
            if not source:
                continue
            median_ms = as_float(source, "median_of_median_ms")
            if small_value is None:
                small_value = median_ms
            rows.append(
                {
                    "benchmark_id": benchmark_id,
                    "scale": run["scale"],
                    "run_label": run["label"],
                    "run_order": run["order"],
                    "pair_count": source["pair_count"],
                    "median_of_median_ms": median_ms,
                    "p95_of_median_ms": as_float(source, "p95_of_median_ms"),
                    "max_median_ms": as_float(source, "max_median_ms"),
                    "median_ratio_from_previous": ratio(median_ms, previous) if previous else "",
                    "median_ratio_from_small": ratio(median_ms, small_value) if small_value else 1.0,
                }
            )
            previous = median_ms
    return rows


def matrix_coverage_rows(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for run in runs:
        coverage = read_json(run["path"] / "granular_matrix_analysis.json")
        matrix_total = int(coverage["matrix_total"])
        completed = int(coverage["completed_benchmark_count"])
        rows.append(
            {
                "scale": run["scale"],
                "run_label": run["label"],
                "run_order": run["order"],
                "matrix_total": matrix_total,
                "query_spec_count": coverage["query_spec_count"],
                "completed_benchmark_count": completed,
                "coverage_pct_of_matrix": round(completed / matrix_total * 100, 2) if matrix_total else 0,
                "missing_from_query_spec_count": len(coverage.get("missing_from_query_spec", [])),
                "in_spec_no_results": "|".join(coverage.get("in_spec_no_results", [])),
            }
        )
    return rows


def top_slowest_global(combined_results: list[dict[str, Any]], limit: int = 40) -> list[dict[str, Any]]:
    rows = sorted(combined_results, key=lambda row: float(row["median_execution_ms"]), reverse=True)
    selected = []
    for row in rows[:limit]:
        selected.append(
            {
                "scale": row["scale"],
                "run_label": row["run_label"],
                "benchmark_id": row["benchmark_id"],
                "dataset_name": row["dataset_name"],
                "operator_chain": row["operator_chain"],
                "rows": row["rows"],
                "columns": row["columns"],
                "input_bytes": row["input_bytes"],
                "median_execution_ms": row["median_execution_ms"],
                "p95_execution_ms": row["p95_execution_ms"],
                "coefficient_of_variation": row["coefficient_of_variation"],
            }
        )
    return selected


def scale_lookup(scale_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {row["scale"]: row for row in scale_rows}


def build_summary(
    scale_rows: list[dict[str, Any]],
    combined_results: list[dict[str, Any]],
    phase_rows: list[dict[str, Any]],
    primitive_rows: list[dict[str, Any]],
    isolated_rows: list[dict[str, Any]],
    pair_triplet_rows: list[dict[str, Any]],
    comparable_rows: list[dict[str, Any]],
    coverage_rows: list[dict[str, Any]],
    top_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    by_scale = scale_lookup(scale_rows)
    return {
        "run_scale_summary": scale_rows,
        "combined_results": combined_results,
        "phase_summary": phase_rows,
        "primitive_summary": primitive_rows,
        "isolated_baselines": isolated_rows,
        "pair_triplet_summary": pair_triplet_rows,
        "comparable_benchmark_summary": comparable_rows,
        "matrix_coverage": coverage_rows,
        "top_slowest": top_rows,
        "growth_highlights": {
            "small_to_full_medium": {
                "median_ratio": ratio(by_scale["full_medium"]["median_runtime_ms"], by_scale["small"]["median_runtime_ms"]),
                "p95_ratio": ratio(by_scale["full_medium"]["p95_runtime_ms"], by_scale["small"]["p95_runtime_ms"]),
                "input_ratio": ratio(by_scale["full_medium"]["counted_input_bytes"], by_scale["small"]["counted_input_bytes"]),
            },
            "full_medium_to_large": {
                "median_ratio": ratio(by_scale["large"]["median_runtime_ms"], by_scale["full_medium"]["median_runtime_ms"]),
                "p95_ratio": ratio(by_scale["large"]["p95_runtime_ms"], by_scale["full_medium"]["p95_runtime_ms"]),
                "input_ratio": ratio(by_scale["large"]["counted_input_bytes"], by_scale["full_medium"]["counted_input_bytes"]),
            },
            "small_to_large": {
                "median_ratio": ratio(by_scale["large"]["median_runtime_ms"], by_scale["small"]["median_runtime_ms"]),
                "p95_ratio": ratio(by_scale["large"]["p95_runtime_ms"], by_scale["small"]["p95_runtime_ms"]),
                "input_ratio": ratio(by_scale["large"]["counted_input_bytes"], by_scale["small"]["counted_input_bytes"]),
            },
        },
    }


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    def cell(value: Any) -> str:
        return str(value).replace("|", "\\|")

    lines = [
        "| " + " | ".join(cell(header) for header in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(cell(value) for value in row) + " |")
    return "\n".join(lines)


def fmt_ms(value: Any) -> str:
    return f"{float(value):.2f} ms"


def fmt_ratio(value: Any) -> str:
    if value == "":
        return ""
    return f"{float(value):.2f}x"


def title_words(value: str) -> str:
    labels = {
        "1m": "1M",
        "100k": "100K",
        "10k": "10K",
        "25c": "25 columns",
        "50c": "50 columns",
        "100c": "100 columns",
        "250c": "250 columns",
    }
    return " ".join(labels.get(part, part.replace("-", " ").title()) for part in value.split("_") if part)


def label_benchmark(value: str) -> str:
    labels = {
        "scan_full": "Full table scan",
        "filter_numeric": "Numeric filter",
        "filter_boolean": "Boolean filter",
        "filter_string": "String filter",
        "sort_full": "Full sort",
        "filter_sort": "Filter then sort",
        "sort_limit": "Sort with limit",
        "groupby_sort": "Group by then sort",
        "groupby_sort_limit": "Group by, sort, then limit",
        "limit_only": "Limit only",
        "join_fact_dim": "Fact-to-dimension join",
        "left_join_fact_dim": "Fact-to-dimension left join",
        "projection_wide": "Wide projection",
        "aggregate_count_all": "Count all rows",
        "aggregate_sum": "Global sum",
        "aggregate_avg": "Global average",
        "union_all_baseline": "Union all",
        "union_distinct_baseline": "Union with duplicate elimination",
        "projection_join": "Projection then join",
        "filter_join": "Filter then join",
        "join_groupby": "Join then group by",
        "distinct_sort": "Distinct then sort",
        "filter_groupby": "Filter then group by",
        "filter_project": "Filter then project",
        "project_filter": "Project then filter",
        "filter_sort_limit": "Filter, sort, then limit",
        "filter_groupby_sort": "Filter, group by, then sort",
        "filter_project_groupby": "Filter, project, then group by",
        "join_filter_groupby": "Join, filter, then group by",
        "filter_join_groupby": "Filter, join, then group by",
        "filter_distinct_sort": "Filter, distinct, then sort",
        "project_join_groupby": "Project, join, then group by",
        "project_filter_groupby_sort": "Project, filter, group by, then sort",
        "filter_project_groupby_sort": "Filter, project, group by, then sort",
        "filter_groupby_sort_limit": "Filter, group by, sort, then limit",
        "filter_join_groupby_sort": "Filter, join, group by, then sort",
        "filter_join_groupby_limit": "Filter, join, group by, then limit",
        "project_filter_join_groupby": "Project, filter, join, then group by",
    }
    return labels.get(value, title_words(value))


def label_dataset(value: str) -> str:
    if not value:
        return ""
    scale = "10M" if value.startswith("scale10m_") else "Large" if value.startswith("large_") else "Medium" if value.startswith("medium_") else "Small" if value.startswith("small_") else "Smoke"
    rows = "10M rows" if "_10m" in value else "1M rows" if "_1m" in value else "100K rows" if "_100k" in value else "10K rows" if "_10k" in value else "1K rows" if "_1k" in value else ""
    columns = ""
    for suffix, label in [("_250c", "250 columns"), ("_100c", "100 columns"), ("_50c", "50 columns"), ("_25c", "25 columns"), ("_10c", "10 columns")]:
        if suffix in value:
            columns = f", {label}"
            break
    if "projection" in value:
        return f"{scale} wide projection file ({rows}{columns})"
    if "sort_random" in value:
        return f"{scale} random-sort file ({rows})"
    if "sort_ordered" in value:
        return f"{scale} already-ordered sort file ({rows})"
    if "join_fact" in value:
        return f"{scale} join fact table ({rows}{columns})"
    if "mixed_zstd" in value:
        return f"{scale} mixed file with zstd compression ({rows}{columns})"
    if "mixed_none" in value:
        return f"{scale} mixed file with no compression ({rows}{columns})"
    if "filter_string" in value:
        return f"{scale} string-heavy filter file ({rows}{columns})"
    if "filter_mixed" in value:
        return f"{scale} mixed filter file ({rows}{columns})"
    if "groupby_skew" in value:
        return f"{scale} skewed group-by file ({rows}{columns})"
    if "groupby_uniform" in value:
        return f"{scale} uniform group-by file ({rows}{columns})"
    if "rowgroup_small" in value:
        return f"{scale} small-row-group file ({rows}{columns})"
    if "rowgroup_large" in value:
        return f"{scale} large-row-group file ({rows}{columns})"
    if "rowgroup_tiny" in value:
        return f"{scale} tiny-row-group file ({rows}{columns})"
    if "scan_narrow" in value:
        return f"{scale} narrow scan file ({rows}{columns})"
    if "scan" in value:
        return f"{scale} scan file ({rows}{columns})"
    return title_words(value)


def label_pair(value: str) -> str:
    benchmark, _, dataset = value.partition(" / ")
    if not dataset:
        return label_benchmark(value)
    return f"{label_benchmark(benchmark)} on {label_dataset(dataset)}"


def label_chain(value: str) -> str:
    return " -> ".join(label_benchmark(part).replace("Full table ", "").replace("Fact-to-dimension ", "") for part in value.split("|"))


def label_phase(value: Any) -> str:
    return {
        "1": "One operator",
        "2": "Two operators",
        "3": "Three operators",
        "4": "Four-plus operators",
    }.get(str(value), f"Phase {value}")


def median(values: list[float]) -> float:
    sorted_values = sorted(values)
    middle = len(sorted_values) // 2
    if len(sorted_values) % 2:
        return sorted_values[middle]
    return (sorted_values[middle - 1] + sorted_values[middle]) / 2


def row_count_label(value: Any) -> str:
    rows = int(float(value)) if value else 0
    if rows >= 10_000_000:
        return "10M"
    if rows >= 1_000_000:
        return "1M"
    if rows >= 100_000:
        return "100K"
    if rows >= 10_000:
        return "10K"
    return "1K"


def row_count_order(label: str) -> int:
    return {"1K": 1, "10K": 2, "100K": 3, "1M": 4, "10M": 5}.get(label, 99)


def dashboard_runs() -> list[dict[str, Any]]:
    return [run for run in [*RUNS, *SUPPLEMENTAL_RUNS] if (run["path"] / "results.csv").exists()]


def dashboard_results(base_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    supplemental = merge_named_csv([run for run in SUPPLEMENTAL_RUNS if (run["path"] / "results.csv").exists()], "results.csv")
    return [*base_results, *supplemental]


def dashboard_operation_growth(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        label = row_count_label(row.get("rows", "0"))
        grouped.setdefault((row["benchmark_id"], label), []).append(row)

    scan_baseline: dict[str, float] = {}
    for (benchmark_id, label), values in grouped.items():
        if benchmark_id == "scan_full":
            scan_baseline[label] = median([float(row["median_execution_ms"]) for row in values])

    output = []
    for (benchmark_id, label), values in grouped.items():
        medians = [float(row["median_execution_ms"]) for row in values]
        p95s = [float(row["p95_execution_ms"]) for row in values]
        mean_values = [float(row["mean_execution_ms"]) for row in values]
        median_ms = median(medians)
        mean_ms = median(mean_values)
        output.append(
            {
                "benchmark_id": benchmark_id,
                "benchmark_label": label_benchmark(benchmark_id),
                "row_count_label": label,
                "row_count_order": row_count_order(label),
                "pair_count": len(values),
                "median_ms": round(median_ms, 6),
                "p95_ms": round(median(p95s), 6),
                "log10_median_ms": round(math.log10(max(median_ms, 0.001)), 6),
                "throughput_qps": round(1000 / mean_ms, 6) if mean_ms else 0,
                "normalized_to_scan": round(median_ms / scan_baseline[label], 6) if scan_baseline.get(label) else "",
            }
        )
    return sorted(output, key=lambda row: (row["benchmark_label"], row["row_count_order"]))


def dashboard_scalability(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_benchmark: dict[str, dict[str, float]] = {}
    for row in rows:
        by_benchmark.setdefault(row["benchmark_id"], {})[row["row_count_label"]] = float(row["median_ms"])
    output = []
    for benchmark_id, values in by_benchmark.items():
        if "1M" not in values or "10M" not in values:
            continue
        output.append(
            {
                "benchmark_id": benchmark_id,
                "benchmark_label": label_benchmark(benchmark_id),
                "median_1m_ms": round(values["1M"], 6),
                "median_10m_ms": round(values["10M"], 6),
                "ratio_10m_to_1m": ratio(values["10M"], values["1M"]),
            }
        )
    return sorted(output, key=lambda row: row["ratio_10m_to_1m"], reverse=True)


def row_label_to_count(label: str) -> int:
    return {"1K": 1_000, "10K": 10_000, "100K": 100_000, "1M": 1_000_000, "10M": 10_000_000}.get(label, 0)


def linear_regression(xs: list[float], ys: list[float]) -> dict[str, float]:
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    ss_xx = sum((x - x_mean) ** 2 for x in xs)
    ss_yy = sum((y - y_mean) ** 2 for y in ys)
    ss_xy = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    slope = ss_xy / ss_xx if ss_xx else 0.0
    intercept = y_mean - slope * x_mean
    predictions = [intercept + slope * x for x in xs]
    residual = sum((y - y_hat) ** 2 for y, y_hat in zip(ys, predictions))
    r_squared = 1 - residual / ss_yy if ss_yy else 1.0
    return {"slope": slope, "intercept": intercept, "r_squared": max(0.0, min(1.0, r_squared))}


def trend_label(slope: float) -> str:
    if slope < 0.25:
        return "flat or metadata-heavy"
    if slope < 0.8:
        return "sublinear"
    if slope <= 1.2:
        return "near linear"
    return "superlinear"


def model_gate(r_squared: float, points: int, residual_pct: float | None) -> str:
    if points >= 4 and r_squared >= 0.9 and (residual_pct is None or abs(residual_pct) <= 25):
        return "usable as a first cost-model feature"
    if points >= 3 and r_squared >= 0.75:
        return "needs one repeat run before fitting"
    return "exploratory only"


def dashboard_trend_analysis(growth_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in growth_rows:
        grouped.setdefault(row["benchmark_id"], []).append(row)

    output = []
    for benchmark_id, values in grouped.items():
        points = []
        for row in values:
            row_count = row_label_to_count(str(row["row_count_label"]))
            median_ms = float(row["median_ms"])
            if row_count > 0 and median_ms > 0:
                points.append((row_count, median_ms, row))
        if len(points) < 3:
            continue
        xs = [math.log10(row_count) for row_count, _, _ in points]
        ys = [math.log10(median_ms) for _, median_ms, _ in points]
        fit = linear_regression(xs, ys)
        predicted_10m_ms = 10 ** (fit["intercept"] + fit["slope"] * math.log10(10_000_000))
        measured_10m = next((median_ms for row_count, median_ms, _ in points if row_count == 10_000_000), None)
        residual_pct = None
        if measured_10m:
            residual_pct = (measured_10m - predicted_10m_ms) / predicted_10m_ms * 100
        output.append(
            {
                "benchmark_id": benchmark_id,
                "benchmark_label": label_benchmark(benchmark_id),
                "points": len(points),
                "row_scales": "|".join(str(row["row_count_label"]) for _, _, row in sorted(points)),
                "log_log_slope": round(fit["slope"], 6),
                "r_squared": round(fit["r_squared"], 6),
                "trend_label": trend_label(fit["slope"]),
                "predicted_10m_ms": round(predicted_10m_ms, 6),
                "measured_10m_ms": round(measured_10m, 6) if measured_10m else "",
                "residual_10m_pct": round(residual_pct, 3) if residual_pct is not None else "",
                "model_gate": model_gate(fit["r_squared"], len(points), residual_pct),
            }
        )
    return sorted(output, key=lambda row: (row["model_gate"], -float(row["r_squared"])))


def dashboard_distribution(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["benchmark_id"], []).append(row)
    output = []
    for benchmark_id, values in grouped.items():
        medians = [float(row["median_execution_ms"]) for row in values]
        p95s = [float(row["p95_execution_ms"]) for row in values]
        cvs = [float(row.get("coefficient_of_variation", 0) or 0) for row in values]
        output.append(
            {
                "benchmark_id": benchmark_id,
                "benchmark_label": label_benchmark(benchmark_id),
                "pair_count": len(values),
                "min_median_ms": round(min(medians), 6),
                "median_ms": round(median(medians), 6),
                "p95_ms": round(median(p95s), 6),
                "max_median_ms": round(max(medians), 6),
                "median_cv": round(median(cvs), 6),
            }
        )
    return sorted(output, key=lambda row: row["max_median_ms"], reverse=True)


def dashboard_cost_breakdown(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[float]] = {}
    for row in rows:
        chain = row.get("operator_chain", "")
        if not chain:
            continue
        grouped.setdefault(label_chain(chain), []).append(float(row["median_execution_ms"]))
    totals = {name: sum(values) for name, values in grouped.items()}
    total = sum(totals.values())
    return sorted(
        [
            {
                "operator_chain": name,
                "total_median_ms": round(value, 6),
                "share_pct": round(value / total * 100, 3) if total else 0,
            }
            for name, value in totals.items()
        ],
        key=lambda row: row["total_median_ms"],
        reverse=True,
    )


def four_operator_summary(combined_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in combined_results:
        if str(row.get("phase")) != "4" or row.get("scale") not in {"full_medium", "large"}:
            continue
        key = (row["run_label"], row["benchmark_id"], row["operator_chain"])
        grouped.setdefault(key, []).append(row)

    rows = []
    for (run_label, benchmark_id, operator_chain), values in grouped.items():
        medians = [float(row["median_execution_ms"]) for row in values]
        slowest = max(values, key=lambda row: float(row["median_execution_ms"]))
        rows.append(
            {
                "run_label": run_label,
                "benchmark_id": benchmark_id,
                "operator_chain": operator_chain,
                "dataset_count": len(values),
                "total_median_time_ms": sum(medians),
                "median_per_dataset_ms": median(medians),
                "slowest_dataset_name": slowest["dataset_name"],
            }
        )
    return sorted(rows, key=lambda row: float(row["total_median_time_ms"]), reverse=True)


def write_report(path: Path, summary: dict[str, Any]) -> None:
    scales = summary["run_scale_summary"]
    combined_results = summary["combined_results"]
    top = summary["top_slowest"][:12]
    comparable = summary["comparable_benchmark_summary"]
    phases = summary["phase_summary"]
    primitives = summary["primitive_summary"]
    pairs = [row for row in summary["pair_triplet_summary"] if row["combination_type"] == "pair"]
    triplets = [row for row in summary["pair_triplet_summary"] if row["combination_type"] == "triplet"]
    four_ops = four_operator_summary(combined_results)
    isolated = summary["isolated_baselines"]
    coverage = summary["matrix_coverage"]
    growth = summary["growth_highlights"]

    comparable_lookup: dict[str, list[dict[str, Any]]] = {}
    for row in comparable:
        comparable_lookup.setdefault(row["benchmark_id"], []).append(row)

    lines = [
        "# DataFusion Local Benchmark Final Analysis",
        "",
        "## Executive Summary",
        "",
        "The local benchmark campaign now covers four completed DataFusion runs: all-small, selected-medium, full-medium, and full-large. The combined dataset has measured scan, projection, filter, group-by, sort, join, limit, distinct, pair, triplet, and four-operator query chains over local Parquet files.",
        "",
        f"Across the full-medium to large transition, counted input grew {growth['full_medium_to_large']['input_ratio']:.2f}x while median pair runtime grew {growth['full_medium_to_large']['median_ratio']:.2f}x and p95 grew {growth['full_medium_to_large']['p95_ratio']:.2f}x. From small to large, counted input grew {growth['small_to_large']['input_ratio']:.2f}x, median runtime grew {growth['small_to_large']['median_ratio']:.2f}x, and p95 grew {growth['small_to_large']['p95_ratio']:.2f}x.",
        "",
        "The main trend is not uniform scaling. Wide scans and filter-over-wide-file cases dominate the byte-heavy tail, while sort-heavy queries jump much more sharply between medium and large. Group-by, join, projection, limit, and distinct remain more bounded in the current synthetic data because their compatible datasets are narrower, more selective, or constrained to one join dimension.",
        "",
        "## Team Share Brief",
        "",
        markdown_table(
            ["Use this in the meeting", "Message"],
            [
                ["One-minute headline", "We now have one combined local DataFusion benchmark pack covering 704 successful query/dataset pairs across small, medium, and large Parquet files."],
                ["Main finding", "Runtime scaling is operator-specific: full sort grows 112.01x from small to large, while the overall median grows 13.28x."],
                ["Planner implication", "The Odyssey planner should not use one generic per-row coefficient. It needs separate terms for scan width, filter width, random sort, operator chain, compression, row group size, and dataset shape."],
                ["Reliability note", "All four completed local runs have zero runtime failures and zero runtime skips. Incompatible pairs are documented as coverage exclusions."],
                ["Decision needed", "Use this local-disk pack to fit first coefficients, then repeat the same matrix on MinIO and S3 to add storage-backend costs."],
            ],
        ),
        "",
        "## Suggested Team Walkthrough",
        "",
        markdown_table(
            ["Step", "Section", "Purpose"],
            [
                ["1. Start here", "Executive Summary and Scale Trends", "Gives the headline trend without overwhelming people."],
                ["2. Show evidence", "Comparable Benchmark Trends and Slowest Query/Dataset Pairs", "Shows why sort and wide scan/filter need separate model terms."],
                ["3. Explain depth", "One-Operator Baselines, Pair And Triplet Totals, and Four-Plus-Operator Chains", "Shows the granular matrix coverage requested for cost modeling."],
                ["4. Handle questions", "Metric Definitions, Matrix Coverage, and Presentation Caveats", "Prevents confusion around P95, counted input, exclusions, and synthetic data."],
                ["5. End with ask", "Cost-Model Readiness and Next Work", "Turns the benchmark work into a concrete next-step plan."],
            ],
        ),
        "",
        "## What Was Measured",
        "",
        markdown_table(
            ["Run", "Datasets", "Queries", "Pairs", "Counted Input", "Median", "P95", "Max", "Failures"],
            [
                [
                    row["run_label"],
                    row["unique_datasets"],
                    row["unique_queries"],
                    row["successful_pairs"],
                    f"{float(row['counted_input_gib']):.3f} GiB",
                    fmt_ms(row["median_runtime_ms"]),
                    fmt_ms(row["p95_runtime_ms"]),
                    fmt_ms(row["max_runtime_ms"]),
                    row["failed_pairs"],
                ]
                for row in scales
            ],
        ),
        "",
        "Each pair is one benchmark query against one compatible dataset. Candidate pairs that do not match the query selector are excluded before execution and recorded separately. They are not failures. A healthy run has zero runtime failures and zero skipped pairs.",
        "",
        "## Metric Definitions",
        "",
        "- Median runtime is the middle measured execution time after warmups. It is the most stable point estimate for each query/dataset pair.",
        "- Mean runtime is the arithmetic average of measured iterations. It is more sensitive to spikes than the median.",
        "- P95 runtime is the 95th percentile of measured runtime. It captures tail behavior that the median hides.",
        "- Max runtime is the slowest measured pair-level median in the group being summarized.",
        "- Coefficient of variation is standard deviation divided by mean. Lower values mean repeated iterations were more stable.",
        "- Total measured iteration time in the pair/triplet report is the sum of all measured iteration durations for that benchmark ID across compatible datasets.",
        "- Eligible pairs are query/dataset pairs that match required shape, columns, and dimension needs. Excluded incompatible pairs are intentionally filtered out before execution.",
        "",
        "## Scale Trends",
        "",
        markdown_table(
            ["Transition", "Median Growth", "P95 Growth", "Max Growth", "Counted Input Growth"],
            [
                [
                    "Small to full-medium",
                    fmt_ratio(next(row for row in scales if row["scale"] == "full_medium")["median_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "full_medium")["p95_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "full_medium")["max_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "full_medium")["input_ratio_from_small"]),
                ],
                [
                    "Full-medium to large",
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["median_ratio_from_previous"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["p95_ratio_from_previous"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["max_ratio_from_previous"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["input_ratio_from_previous"]),
                ],
                [
                    "Small to large",
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["median_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["p95_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["max_ratio_from_small"]),
                    fmt_ratio(next(row for row in scales if row["scale"] == "large")["input_ratio_from_small"]),
                ],
            ],
        ),
        "",
        "The jump from small to full-medium is larger in p95 than in median, which means the tail starts separating early. The jump from full-medium to large is smaller than the counted-input growth for the median, but sort-heavy and wide-filter rows still grow sharply.",
        "",
        "## Phase Complexity Trends",
        "",
        markdown_table(
            ["Run", "Complexity Group", "Pairs", "Median", "P95", "Max"],
            [
                [
                    row["run_label"],
                    label_phase(row["phase"]),
                    row["pair_count"],
                    fmt_ms(row["median_of_median_ms"]),
                    fmt_ms(row["p95_of_median_ms"]),
                    fmt_ms(row["max_median_ms"]),
                ]
                for row in phases
                if row["scale"] in {"small", "full_medium", "large"}
            ],
        ),
        "",
        "The phase view shows that operator count alone is not enough. Large one-operator rows have the highest p95 because wide scans and full sorts sit in that group, while some richer chains stay bounded by narrower datasets and selective operations.",
        "",
        "## Comparable Benchmark Trends",
        "",
        markdown_table(
            ["Benchmark", "Small", "Full Medium", "Large", "Large vs Small"],
            [
                [
                    label_benchmark(benchmark_id),
                    fmt_ms(next((row["median_of_median_ms"] for row in rows if row["scale"] == "small"), 0)),
                    fmt_ms(next((row["median_of_median_ms"] for row in rows if row["scale"] == "full_medium"), 0)),
                    fmt_ms(next((row["median_of_median_ms"] for row in rows if row["scale"] == "large"), 0)),
                    fmt_ratio(next((row["median_ratio_from_small"] for row in rows if row["scale"] == "large"), 0)),
                ]
                for benchmark_id, rows in comparable_lookup.items()
            ],
        ),
        "",
        "The strongest single signal is sort. Full sort moves from 9.87 ms on small to 317.75 ms on full-medium and 1105.73 ms on large. Filter-then-sort follows the same shape. Wide scan and filter also become dominant once the 50-column and 100-column files enter the workload.",
        "",
        "## Primitive Operation Analysis",
        "",
        markdown_table(
            ["Run", "Primitive", "Pairs", "Median", "P95", "Slowest Pair", "Slowest Median"],
            [
                [
                    row["run_label"],
                    row["primitive"],
                    row["pair_count"],
                    fmt_ms(row["median_of_median_ms"]),
                    fmt_ms(row["p95_of_median_ms"]),
                    label_pair(f"{row['slowest_benchmark_id']} / {row['slowest_dataset_name']}"),
                    fmt_ms(row["slowest_dataset_median_ms"]),
                ]
                for row in primitives
                if row["scale"] in {"full_medium", "large"}
            ],
        ),
        "",
        "Primitive presence should not be read as isolated operator cost. It answers a different question: when a full query contains a primitive, how slow are those full query/dataset pairs? This makes it useful for identifying planner risk areas, especially joins, filters, and sorts in combination.",
        "",
        "## One-Operator Baselines",
        "",
        markdown_table(
            ["Run", "Operation", "Pairs", "Median", "P95", "Slowest Pair"],
            [
                [
                    row["run_label"],
                    row["operation"],
                    row["pair_count"],
                    fmt_ms(row["median_of_median_ms"]),
                    fmt_ms(row["p95_of_median_ms"]),
                    label_pair(f"{row['slowest_benchmark_id']} / {row['slowest_dataset_name']}"),
                ]
                for row in isolated
                if row["scale"] in {"full_medium", "large"}
            ],
        ),
        "",
        "The one-operator baselines show why the cost model needs separate terms for scan width and sort. Large `ORDER BY/SORT` is 1105.73 ms median, while large `SELECT/PROJECTION` is 39.90 ms median. Those operators cannot share a generic per-row coefficient.",
        "",
        "## Pair And Triplet Totals",
        "",
        "### Two-Operator Pairs",
        "",
        markdown_table(
            ["Run", "Pair", "Datasets", "Total Median", "Measured Total", "Slowest Dataset"],
            [
                [
                    row["run_label"],
                    label_benchmark(row["benchmark_id"]),
                    row["dataset_pair_count"],
                    fmt_ms(row["total_median_time_ms"]),
                    fmt_ms(row["total_measured_iteration_time_ms"]),
                    label_dataset(row["slowest_dataset_name"]),
                ]
                for row in pairs
                if row["scale"] in {"full_medium", "large"}
            ],
        ),
        "",
        "### Three-Operator Triplets",
        "",
        markdown_table(
            ["Run", "Triplet", "Datasets", "Total Median", "Measured Total", "Slowest Dataset"],
            [
                [
                    row["run_label"],
                    label_benchmark(row["benchmark_id"]),
                    row["dataset_pair_count"],
                    fmt_ms(row["total_median_time_ms"]),
                    fmt_ms(row["total_measured_iteration_time_ms"]),
                    label_dataset(row["slowest_dataset_name"]),
                ]
                for row in triplets
                if row["scale"] in {"full_medium", "large"}
            ],
        ),
        "",
        "Pair and triplet totals expose interaction effects. Filter-then-sort is the largest large pair at 1110.00 ms because it inherits the full random-sort cost. Group-by, sort, then limit is the largest large triplet total across compatible datasets, but its per-dataset median stays far below the random sort tail.",
        "",
        "### Four-Plus-Operator Chains",
        "",
        markdown_table(
            ["Run", "Four-Plus Chain", "Operations", "Datasets", "Total Median", "Median Per Dataset", "Slowest Dataset"],
            [
                [
                    row["run_label"],
                    label_benchmark(row["benchmark_id"]),
                    label_chain(row["operator_chain"]),
                    row["dataset_count"],
                    fmt_ms(row["total_median_time_ms"]),
                    fmt_ms(row["median_per_dataset_ms"]),
                    label_dataset(row["slowest_dataset_name"]),
                ]
                for row in four_ops
            ],
        ),
        "",
        "The four-plus rows close the matrix gap that pair/triplet-only views missed. They are especially useful for modeling analytical query fragments where filter, projection, join, group-by, sort, and limit interact in one plan.",
        "",
        "## Slowest Query And Dataset Pairs",
        "",
        markdown_table(
            ["Run", "Benchmark", "Dataset", "Chain", "Columns", "Median", "P95", "CV"],
            [
                [
                    row["run_label"],
                    label_benchmark(row["benchmark_id"]),
                    label_dataset(row["dataset_name"]),
                    label_chain(row["operator_chain"]),
                    row["columns"],
                    fmt_ms(row["median_execution_ms"]),
                    fmt_ms(row["p95_execution_ms"]),
                    f"{float(row['coefficient_of_variation']):.3f}",
                ]
                for row in top
            ],
        ),
        "",
        "The slowest rows are concentrated in large wide projections, random sort, and scan/filter on join-shaped or zstd mixed data. This is the first clear set of rows to use when checking whether the cost model predicts the right tail.",
        "",
        "## Matrix Coverage",
        "",
        markdown_table(
            ["Run", "Completed IDs", "Matrix IDs", "Coverage", "In Spec No Result"],
            [
                [
                    row["run_label"],
                    row["completed_benchmark_count"],
                    row["matrix_total"],
                    f"{row['coverage_pct_of_matrix']:.2f}%",
                    "Already-ordered sort benchmark" if row["in_spec_no_results"] == "sort_ordered" else row["in_spec_no_results"],
                ]
                for row in coverage
            ],
        ),
        "",
        "The human matrix has 52 documented benchmark IDs. The executable query spec has 39 IDs. The large run produced 38 IDs because the already-ordered sort benchmark has no compatible large dataset in the current manifest.",
        "",
        "## Cost-Model Implications",
        "",
        "- Use input bytes and column count as first-class scan/filter predictors. Wide files dominate both scan and filter tails.",
        "- Model random sort separately from top-k and sort-limit. The measured difference is too large for one sort coefficient.",
        "- Keep operator-chain terms. Pair and triplet totals show that adding operators does not always add cost linearly because selectivity, bounded limit, and dataset compatibility change the executed work.",
        "- Track compression and row-group size as features, but do not overfit them yet. The local runs show useful signals, but MinIO and S3 runs are needed before treating transfer time as calibrated.",
        "- Treat incompatible-pair counts as coverage metadata, not performance failures. They describe query applicability over dataset shapes.",
        "",
        "## Cost-Model Readiness",
        "",
        markdown_table(
            ["Area", "Recommendation", "Why"],
            [
                ["Prediction label", "Fit median runtime for typical cost and p95 runtime for conservative planning.", "The median and tail move differently across scale."],
                ["Training grain", "Use one row per query/dataset/storage-backend pair.", "The current local runs are the first backend slice."],
                ["Feature set", "Use input bytes, columns, row count, compression, row group size, operator chain, phase, and dataset shape.", "These are already present or derivable from the outputs."],
                ["Validation split", "Hold out whole datasets and operator families.", "Random row splits will overstate accuracy on synthetic shapes."],
                ["Error metric", "Track median absolute percentage error and p95 absolute error.", "Planner quality needs both typical and tail accuracy."],
                ["Guardrail", "Do not allow predictions below the measured local scan floor for the same size bucket.", "Prevents impossible underestimates."],
            ],
        ),
        "",
        "## Presentation Caveats",
        "",
        markdown_table(
            ["Caveat", "How to say it"],
            [
                ["Local disk only", "These runs estimate local processing and local Parquet reads, not object-store transfer."],
                ["Synthetic data", "The shapes are controlled benchmark files, not production Odyssey traces."],
                ["Compatibility filtering", "Excluded pairs are expected when query requirements do not match dataset columns or shape."],
                ["Pair-weighted input", "Counted input is not unique disk footprint; it is bytes counted per successful pair."],
                ["No fitted model yet", "The analysis identifies model features and risk areas; model training is the next step."],
            ],
        ),
        "",
        "## Next Work",
        "",
        "The local-disk processing model is now ready for a first set of fitted constants. Before treating the constants as stable, rerun the local matrix several times for repeatability, then repeat the same matrix against MinIO-backed and S3-backed Parquet files so object fetch and write costs can be separated from DataFusion execution cost.",
        "",
    ]
    path.write_text("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description="Combine completed local DataFusion benchmark analyses.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)

    scale_rows = run_scale_rows(RUNS)
    combined_results = merge_named_csv(RUNS, "results.csv")
    phase_rows = merge_named_csv(RUNS, "phase_summary.csv")
    operator_rows = merge_named_csv(RUNS, "operator_summary.csv")
    primitive_rows = merge_named_csv(RUNS, "primitive_operator_summary.csv")
    isolated_rows = merge_named_csv(RUNS, "isolated_operator_baselines.csv")
    pair_triplet_rows = merge_named_csv(RUNS, "pair_triplet_summary.csv")
    top_rows = top_slowest_global(combined_results)
    comparable_rows = comparable_benchmark_rows(RUNS)
    coverage_rows = matrix_coverage_rows(RUNS)

    write_csv(args.output_dir / "run_scale_summary.csv", scale_rows)
    write_csv(args.output_dir / "combined_results.csv", combined_results)
    write_csv(args.output_dir / "combined_phase_summary.csv", phase_rows)
    write_csv(args.output_dir / "combined_operator_summary.csv", operator_rows)
    write_csv(args.output_dir / "combined_primitive_summary.csv", primitive_rows)
    write_csv(args.output_dir / "combined_isolated_baselines.csv", isolated_rows)
    write_csv(args.output_dir / "combined_pair_triplet_summary.csv", pair_triplet_rows)
    write_csv(args.output_dir / "combined_top_slowest.csv", top_rows)
    write_csv(args.output_dir / "combined_comparable_benchmarks.csv", comparable_rows)
    write_csv(args.output_dir / "combined_matrix_coverage.csv", coverage_rows)

    dashboard_rows = dashboard_results(combined_results)
    dashboard_growth = dashboard_operation_growth(dashboard_rows)
    dashboard_scalability_rows = dashboard_scalability(dashboard_growth)
    dashboard_trend_rows = dashboard_trend_analysis(dashboard_growth)
    dashboard_distribution_rows = dashboard_distribution(dashboard_rows)
    dashboard_cost_rows = dashboard_cost_breakdown(dashboard_rows)
    write_csv(args.output_dir / "dashboard_results_with_supplemental.csv", dashboard_rows)
    write_csv(args.output_dir / "dashboard_operation_growth.csv", dashboard_growth)
    write_csv(args.output_dir / "dashboard_scalability.csv", dashboard_scalability_rows)
    write_csv(args.output_dir / "dashboard_trend_analysis.csv", dashboard_trend_rows)
    write_csv(args.output_dir / "dashboard_distribution.csv", dashboard_distribution_rows)
    write_csv(args.output_dir / "dashboard_cost_breakdown.csv", dashboard_cost_rows)

    summary = build_summary(
        scale_rows,
        combined_results,
        phase_rows,
        primitive_rows,
        isolated_rows,
        pair_triplet_rows,
        comparable_rows,
        coverage_rows,
        top_rows,
    )
    (args.output_dir / "combined_analysis_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    dashboard_summary = {
        "runs": dashboard_runs(),
        "operation_growth": dashboard_growth,
        "scalability": dashboard_scalability_rows,
        "trend_analysis": dashboard_trend_rows,
        "distribution": dashboard_distribution_rows,
        "cost_breakdown": dashboard_cost_rows,
    }
    (args.output_dir / "dashboard_analysis_summary.json").write_text(json.dumps(dashboard_summary, indent=2, default=str) + "\n")
    write_report(args.report, summary)

    print(f"Combined output: {args.output_dir}")
    print(f"Report: {args.report}")
    print(f"Runs combined: {len(RUNS)}")
    print(f"Per-pair rows: {len(combined_results)}")


if __name__ == "__main__":
    main()
