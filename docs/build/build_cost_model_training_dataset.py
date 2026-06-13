#!/usr/bin/env python3.11
"""Build a model-ready CSV from successful DataFusion benchmark rows."""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
RESULTS_ROOT = ROOT / "datafusion-demo/benchmarks/results"
QUERY_SPEC = ROOT / "datafusion-demo/benchmarks/benchmark_queries.json"
OUT_DIR = ROOT / "docs/output/reports"
OUT_CSV = OUT_DIR / "cost_model_training_dataset.csv"
OUT_REPORT = OUT_DIR / "cost_model_dataset_report.md"

METADATA_COLUMNS = [
    "run_id",
    "benchmark_id",
    "dataset_name",
    "result_file",
]

TARGET_COLUMNS = ["median_runtime_ms"]

FEATURE_COLUMNS = [
    "row_count",
    "parquet_size_bytes",
    "column_count",
    "compression_type",
    "row_group_count",
    "filter_count",
    "aggregation_count",
    "sort_count",
    "join_count",
    "operator_depth",
    "plan_node_count",
    "dataset_shape",
]

CSV_COLUMNS = [*METADATA_COLUMNS, *TARGET_COLUMNS, *FEATURE_COLUMNS]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def as_int(value: Any, default: int = 0) -> int:
    if value in ("", None):
        return default
    return int(float(value))


def as_float(value: Any, default: float = 0.0) -> float:
    if value in ("", None):
        return default
    return float(value)


def result_files() -> list[Path]:
    return sorted(RESULTS_ROOT.glob("**/results.csv"))


def load_query_operator_chains() -> dict[str, list[str]]:
    data = json.loads(QUERY_SPEC.read_text())
    return {query["benchmark_id"]: query.get("operator_chain", []) for query in data["queries"]}


def operator_chain(row: dict[str, str], query_chains: dict[str, list[str]]) -> list[str]:
    raw = row.get("operator_chain", "")
    if raw:
        return [part.strip() for part in raw.split("|") if part.strip()]
    return query_chains.get(row.get("benchmark_id", ""), [])


def count_filters(chain: list[str], sql: str) -> int:
    return chain.count("filter") or sql.upper().count(" WHERE ")


def count_aggregations(chain: list[str], sql: str) -> int:
    chain_count = chain.count("group_by") + chain.count("aggregate")
    if chain_count:
        return chain_count
    upper = sql.upper()
    return int(any(token in upper for token in ("COUNT(", "SUM(", "AVG(", "MIN(", "MAX(", " GROUP BY ")))


def count_sorts(chain: list[str], sql: str) -> int:
    return chain.count("sort") or int(" ORDER BY " in sql.upper())


def count_joins(chain: list[str], sql: str) -> int:
    return chain.count("join") or sql.upper().count(" JOIN ")


def parquet_size(row: dict[str, str]) -> int:
    dataset_path = Path(row.get("dataset_path", ""))
    if dataset_path.exists():
        return dataset_path.stat().st_size
    return as_int(row.get("input_bytes"))


def row_group_count(row_count: int, row_group_size: int) -> int:
    if row_count <= 0 or row_group_size <= 0:
        return 0
    return math.ceil(row_count / row_group_size)


def plan_node_count(row: dict[str, str]) -> int:
    explain_path = resolve_explain_path(row)
    if explain_path is None:
        return 0
    text = explain_path.read_text(errors="replace")
    count = 0
    in_physical = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("| physical_plan"):
            in_physical = True
        elif stripped.startswith("| logical_plan"):
            in_physical = False
        if not in_physical:
            continue
        if "Exec:" in line or "DataSourceExec:" in line:
            count += 1
    if count:
        return count

    # Fallback for older or differently formatted explain output.
    for line in text.splitlines():
        if any(token in line for token in ("TableScan:", "Projection:", "Filter:", "Aggregate:", "Sort:", "Join:", "Limit:", "Union:")):
            count += 1
    return count


def resolve_explain_path(row: dict[str, str]) -> Path | None:
    explain_path = Path(row.get("explain_path", ""))
    if not explain_path.exists():
        result_file = ROOT / row.get("_result_file", "")
        fallback = result_file.parent / "explain" / explain_path.name
        if fallback.exists():
            return fallback
        return None
    return explain_path


def row_key(row: dict[str, str]) -> tuple[str, str, str]:
    return (row.get("run_id", ""), row.get("benchmark_id", ""), row.get("dataset_name", ""))


def prefer_row(existing: dict[str, str], candidate: dict[str, str]) -> dict[str, str]:
    existing_explain = Path(existing.get("explain_path", "")).exists()
    candidate_explain = Path(candidate.get("explain_path", "")).exists()
    if candidate_explain and not existing_explain:
        return candidate
    existing_tiered = "/benchmarks/results/" in existing.get("_result_file", "") and any(
        marker in existing.get("_result_file", "") for marker in ("/small/", "/medium/", "/large/", "/smoke/", "/scale10m/", "/supplemental/")
    )
    candidate_tiered = "/benchmarks/results/" in candidate.get("_result_file", "") and any(
        marker in candidate.get("_result_file", "") for marker in ("/small/", "/medium/", "/large/", "/smoke/", "/scale10m/", "/supplemental/")
    )
    if candidate_tiered and not existing_tiered:
        return candidate
    return existing


def collect_successful_rows() -> tuple[list[dict[str, str]], dict[str, int]]:
    deduped: dict[tuple[str, str, str], dict[str, str]] = {}
    stats = {
        "result_files_scanned": 0,
        "raw_rows": 0,
        "raw_success_rows": 0,
        "duplicate_success_rows": 0,
    }
    for path in result_files():
        stats["result_files_scanned"] += 1
        for row in read_csv(path):
            stats["raw_rows"] += 1
            if str(row.get("success", "")).lower() != "true":
                continue
            stats["raw_success_rows"] += 1
            row["_result_file"] = str(path.relative_to(ROOT))
            key = row_key(row)
            if key in deduped:
                stats["duplicate_success_rows"] += 1
                deduped[key] = prefer_row(deduped[key], row)
            else:
                deduped[key] = row
    return list(deduped.values()), stats


def build_training_rows() -> tuple[list[dict[str, Any]], dict[str, int]]:
    query_chains = load_query_operator_chains()
    source_rows, collection_stats = collect_successful_rows()
    output = []
    for row in source_rows:
        chain = operator_chain(row, query_chains)
        row_count = as_int(row.get("rows"))
        rg_size = as_int(row.get("row_group_size"))
        sql = row.get("sql_text", "")
        output.append(
            {
                "run_id": row.get("run_id", ""),
                "benchmark_id": row.get("benchmark_id", ""),
                "dataset_name": row.get("dataset_name", ""),
                "result_file": row.get("_result_file", ""),
                "median_runtime_ms": round(as_float(row.get("median_execution_ms")), 6),
                "row_count": row_count,
                "parquet_size_bytes": parquet_size(row),
                "column_count": as_int(row.get("columns")),
                "compression_type": row.get("compression") or "unknown",
                "row_group_count": row_group_count(row_count, rg_size),
                "filter_count": count_filters(chain, sql),
                "aggregation_count": count_aggregations(chain, sql),
                "sort_count": count_sorts(chain, sql),
                "join_count": count_joins(chain, sql),
                "operator_depth": as_int(row.get("operator_count"), len(chain)) or len(chain),
                "plan_node_count": plan_node_count(row),
                "dataset_shape": row.get("dataset_shape") or "unknown",
            }
        )
    return output, collection_stats


def numeric_summary(rows: list[dict[str, Any]], column: str) -> dict[str, Any]:
    values = [float(row[column]) for row in rows if row[column] not in ("", None)]
    if not values:
        return {"count": 0, "min": "", "median": "", "mean": "", "p95": "", "max": ""}
    ordered = sorted(values)
    p95_index = min(len(ordered) - 1, math.ceil(len(ordered) * 0.95) - 1)
    return {
        "count": len(values),
        "min": round(min(values), 6),
        "median": round(statistics.median(values), 6),
        "mean": round(statistics.mean(values), 6),
        "p95": round(ordered[p95_index], 6),
        "max": round(max(values), 6),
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


def missing_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    return {column: sum(1 for row in rows if row.get(column) in ("", None)) for column in CSV_COLUMNS}


def quality_checks(rows: list[dict[str, Any]], collection_stats: dict[str, int]) -> list[list[Any]]:
    missing = missing_counts(rows)
    duplicate_keys = len(rows) != len({(row["run_id"], row["benchmark_id"], row["dataset_name"]) for row in rows})
    checks = [
        ["Successful rows only", "pass" if rows else "fail", f"{len(rows)} rows written"],
        ["Duplicate copied result rows removed", "pass", f"{collection_stats['duplicate_success_rows']} duplicate successful rows skipped"],
        ["Unique training keys", "pass" if not duplicate_keys else "fail", "run_id + benchmark_id + dataset_name"],
        ["No missing target", "pass" if missing["median_runtime_ms"] == 0 else "fail", missing["median_runtime_ms"]],
        ["No missing feature values", "pass" if sum(missing[column] for column in FEATURE_COLUMNS) == 0 else "fail", sum(missing[column] for column in FEATURE_COLUMNS)],
        ["Positive runtime", "pass" if all(float(row["median_runtime_ms"]) > 0 for row in rows) else "fail", "median_runtime_ms > 0"],
        ["Positive row count", "pass" if all(int(row["row_count"]) > 0 for row in rows) else "fail", "row_count > 0"],
        ["Positive parquet size", "pass" if all(int(row["parquet_size_bytes"]) > 0 for row in rows) else "fail", "parquet_size_bytes > 0"],
        ["Plan nodes extracted", "pass" if all(int(row["plan_node_count"]) > 0 for row in rows) else "warn", f"{sum(1 for row in rows if int(row['plan_node_count']) == 0)} rows with 0 plan nodes"],
    ]
    return checks


def write_report(rows: list[dict[str, Any]], collection_stats: dict[str, int]) -> None:
    numeric_columns = [
        "median_runtime_ms",
        "row_count",
        "parquet_size_bytes",
        "column_count",
        "row_group_count",
        "filter_count",
        "aggregation_count",
        "sort_count",
        "join_count",
        "operator_depth",
        "plan_node_count",
    ]
    numeric_rows = []
    for column in numeric_columns:
        summary = numeric_summary(rows, column)
        numeric_rows.append([column, summary["count"], summary["min"], summary["median"], summary["mean"], summary["p95"], summary["max"]])

    compression_counts = Counter(row["compression_type"] for row in rows)
    shape_counts = Counter(row["dataset_shape"] for row in rows)
    benchmark_counts = Counter(row["benchmark_id"] for row in rows)
    row_count_counts = Counter(row["row_count"] for row in rows)

    lines = [
        "# Cost model training dataset report",
        "",
        "## Output files",
        "",
        f"- CSV: `{OUT_CSV.relative_to(ROOT)}`",
        f"- Report: `{OUT_REPORT.relative_to(ROOT)}`",
        "",
        "## Build summary",
        "",
        markdown_table(
            ["Metric", "Value"],
            [
                ["Result files scanned", collection_stats["result_files_scanned"]],
                ["Raw result rows read", collection_stats["raw_rows"]],
                ["Raw successful rows read", collection_stats["raw_success_rows"]],
                ["Duplicate successful rows removed", collection_stats["duplicate_success_rows"]],
                ["Final training rows", len(rows)],
                ["Final columns", len(CSV_COLUMNS)],
            ],
        ),
        "",
        "## Dataset schema",
        "",
        markdown_table(
            ["Column", "Role"],
            [[column, "metadata"] for column in METADATA_COLUMNS]
            + [[column, "target"] for column in TARGET_COLUMNS]
            + [[column, "feature"] for column in FEATURE_COLUMNS],
        ),
        "",
        "## Numeric summary",
        "",
        markdown_table(["Column", "Count", "Min", "Median", "Mean", "P95", "Max"], numeric_rows),
        "",
        "## Categorical coverage",
        "",
        "### Compression type",
        "",
        markdown_table(["Compression", "Rows"], compression_counts.most_common()),
        "",
        "### Dataset shape",
        "",
        markdown_table(["Dataset shape", "Rows"], shape_counts.most_common()),
        "",
        "### Row-count scale",
        "",
        markdown_table(["Row count", "Rows"], sorted(row_count_counts.items(), key=lambda item: int(item[0]))),
        "",
        "### Top benchmark IDs",
        "",
        markdown_table(["Benchmark", "Rows"], benchmark_counts.most_common(20)),
        "",
        "## Data quality checks",
        "",
        markdown_table(["Check", "Status", "Details"], quality_checks(rows, collection_stats)),
        "",
        "## Notes",
        "",
        "- `median_runtime_ms` is copied from each successful benchmark row's `median_execution_ms`.",
        "- `parquet_size_bytes` is the on-disk Parquet file size when the file exists, otherwise the benchmark row's recorded input bytes.",
        "- `row_group_count` is derived as `ceil(row_count / row_group_size)` from the benchmark manifest fields recorded in each result row.",
        "- `plan_node_count` is counted from saved physical `EXPLAIN` plan operators, primarily lines ending in `Exec:` plus `DataSourceExec:`.",
        "- Result folders contain some copied runs in both old and tiered locations. The builder removes duplicates by `run_id`, `benchmark_id`, and `dataset_name`.",
        "",
    ]
    OUT_REPORT.write_text("\n".join(lines))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows, collection_stats = build_training_rows()
    write_csv(OUT_CSV, rows)
    write_report(rows, collection_stats)
    print(f"Wrote {OUT_CSV}")
    print(f"Wrote {OUT_REPORT}")
    print(f"Rows: {len(rows)}")


if __name__ == "__main__":
    main()
