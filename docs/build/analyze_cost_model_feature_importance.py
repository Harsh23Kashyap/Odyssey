#!/usr/bin/env python3.11
"""Analyze feature influence in the cost-model training dataset."""

from __future__ import annotations

import csv
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
INPUT_CSV = ROOT / "docs/output/reports/cost_model_training_dataset.csv"
OUT_REPORT = ROOT / "docs/output/reports/feature_importance_report.md"

TARGET = "median_runtime_ms"
FEATURES = [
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
NUMERIC_FEATURES = [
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
CATEGORICAL_FEATURES = ["compression_type", "dataset_shape"]
LOG_TRANSFORM_FEATURES = {"row_count", "parquet_size_bytes", "column_count", "row_group_count", "plan_node_count"}


def read_rows() -> list[dict[str, str]]:
    with INPUT_CSV.open(newline="") as handle:
        return list(csv.DictReader(handle))


def f(row: dict[str, str], column: str) -> float:
    return float(row[column])


def target_values(rows: list[dict[str, str]]) -> list[float]:
    return [math.log1p(f(row, TARGET)) for row in rows]


def feature_value(row: dict[str, str], column: str) -> float:
    value = f(row, column)
    if column in LOG_TRANSFORM_FEATURES:
        return math.log1p(value)
    return value


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def variance(values: list[float]) -> float:
    if not values:
        return 0.0
    m = mean(values)
    return sum((value - m) ** 2 for value in values)


def r2_score(actual: list[float], predicted: list[float]) -> float:
    ss_total = variance(actual)
    if ss_total == 0:
        return 1.0
    ss_error = sum((a - p) ** 2 for a, p in zip(actual, predicted))
    return 1 - ss_error / ss_total


def simple_linear_r2(xs: list[float], ys: list[float]) -> tuple[float, float]:
    x_mean = mean(xs)
    y_mean = mean(ys)
    ss_xx = sum((x - x_mean) ** 2 for x in xs)
    if ss_xx == 0:
        return 0.0, 0.0
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / ss_xx
    intercept = y_mean - slope * x_mean
    predicted = [intercept + slope * x for x in xs]
    return max(0.0, r2_score(ys, predicted)), slope


def categorical_r2(rows: list[dict[str, str]], column: str, ys: list[float]) -> float:
    groups: dict[str, list[float]] = defaultdict(list)
    for row, target in zip(rows, ys):
        groups[row[column]].append(target)
    overall = mean(ys)
    between = sum(len(values) * (mean(values) - overall) ** 2 for values in groups.values())
    total = variance(ys)
    return between / total if total else 0.0


def rank_univariate(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    ys = target_values(rows)
    ranked = []
    for column in NUMERIC_FEATURES:
        xs = [feature_value(row, column) for row in rows]
        r2, slope = simple_linear_r2(xs, ys)
        ranked.append(
            {
                "feature": column,
                "type": "numeric",
                "univariate_r2": r2,
                "direction": "positive" if slope > 0 else "negative" if slope < 0 else "flat",
                "slope": slope,
            }
        )
    for column in CATEGORICAL_FEATURES:
        ranked.append(
            {
                "feature": column,
                "type": "categorical",
                "univariate_r2": categorical_r2(rows, column, ys),
                "direction": "group effect",
                "slope": "",
            }
        )
    return sorted(ranked, key=lambda row: row["univariate_r2"], reverse=True)


def categories(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    return {column: sorted({row[column] for row in rows}) for column in CATEGORICAL_FEATURES}


def encoding_stats(rows: list[dict[str, str]]) -> dict[str, tuple[float, float]]:
    stats = {}
    for column in NUMERIC_FEATURES:
        values = [feature_value(row, column) for row in rows]
        mu = mean(values)
        sigma = statistics.pstdev(values) or 1.0
        stats[column] = (mu, sigma)
    return stats


def encode_rows(
    rows: list[dict[str, str]],
    cats: dict[str, list[str]],
    stats: dict[str, tuple[float, float]],
) -> list[list[float]]:
    matrix = []
    for row in rows:
        values = [1.0]
        for column in NUMERIC_FEATURES:
            mu, sigma = stats[column]
            values.append((feature_value(row, column) - mu) / sigma)
        for column in CATEGORICAL_FEATURES:
            levels = cats[column]
            for level in levels[1:]:
                values.append(1.0 if row[column] == level else 0.0)
        matrix.append(values)
    return matrix


def transpose(matrix: list[list[float]]) -> list[list[float]]:
    return [list(column) for column in zip(*matrix)]


def mat_vec(matrix: list[list[float]], vector: list[float]) -> list[float]:
    return [sum(a * b for a, b in zip(row, vector)) for row in matrix]


def solve_linear_system(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    aug = [row[:] + [rhs] for row, rhs in zip(a, b)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(aug[row][col]))
        if abs(aug[pivot][col]) < 1e-12:
            continue
        aug[col], aug[pivot] = aug[pivot], aug[col]
        pivot_value = aug[col][col]
        aug[col] = [value / pivot_value for value in aug[col]]
        for row in range(n):
            if row == col:
                continue
            factor = aug[row][col]
            if factor:
                aug[row] = [current - factor * pivot_part for current, pivot_part in zip(aug[row], aug[col])]
    return [row[-1] for row in aug]


def ridge_fit(x: list[list[float]], y: list[float], alpha: float = 1.0) -> list[float]:
    xt = transpose(x)
    xtx = [[sum(a * b for a, b in zip(row_i, row_j)) for row_j in xt] for row_i in xt]
    xty = [sum(a * b for a, b in zip(row, y)) for row in xt]
    for idx in range(len(xtx)):
        if idx != 0:
            xtx[idx][idx] += alpha
    return solve_linear_system(xtx, xty)


def shuffled_rows(rows: list[dict[str, str]], feature: str, seed: int = 17) -> list[dict[str, str]]:
    rng = random.Random(seed)
    values = [row[feature] for row in rows]
    rng.shuffle(values)
    out = []
    for row, value in zip(rows, values):
        item = dict(row)
        item[feature] = value
        out.append(item)
    return out


def permutation_importance(rows: list[dict[str, str]]) -> tuple[list[dict[str, Any]], float]:
    ys = target_values(rows)
    cats = categories(rows)
    stats = encoding_stats(rows)
    x = encode_rows(rows, cats, stats)
    coef = ridge_fit(x, ys, alpha=1.0)
    baseline_pred = mat_vec(x, coef)
    baseline_r2 = r2_score(ys, baseline_pred)
    ranked = []
    for feature in FEATURES:
        permuted = shuffled_rows(rows, feature)
        permuted_x = encode_rows(permuted, cats, stats)
        permuted_r2 = r2_score(ys, mat_vec(permuted_x, coef))
        ranked.append(
            {
                "feature": feature,
                "permutation_r2_drop": max(0.0, baseline_r2 - permuted_r2),
                "permuted_r2": permuted_r2,
            }
        )
    return sorted(ranked, key=lambda row: row["permutation_r2_drop"], reverse=True), baseline_r2


def group_stats(rows: list[dict[str, str]], column: str) -> list[list[Any]]:
    groups: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        groups[row[column]].append(f(row, TARGET))
    output = []
    for key, values in groups.items():
        output.append([key, len(values), round(statistics.median(values), 6), round(mean(values), 6), round(max(values), 6)])
    return sorted(output, key=lambda row: row[2], reverse=True)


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


def pct(value: float) -> str:
    return f"{value * 100:.2f}%"


def pp(value: float) -> str:
    return f"{value * 100:.2f} pp"


def runtime_ratio(rows: list[dict[str, str]], column: str) -> tuple[float, float, float]:
    no_values = [f(row, TARGET) for row in rows if int(float(row[column])) == 0]
    yes_values = [f(row, TARGET) for row in rows if int(float(row[column])) > 0]
    if not no_values or not yes_values:
        return 0.0, 0.0, 0.0
    no_median = statistics.median(no_values)
    yes_median = statistics.median(yes_values)
    return no_median, yes_median, yes_median / no_median if no_median else 0.0


def answer_questions(
    rows: list[dict[str, str]],
    univariate: list[dict[str, Any]],
    permutation: list[dict[str, Any]],
) -> list[str]:
    strongest = permutation[0]
    sort_no, sort_yes, sort_ratio = runtime_ratio(rows, "sort_count")
    width = next(row for row in permutation if row["feature"] == "column_count")
    parquet = next(row for row in permutation if row["feature"] == "parquet_size_bytes")
    compression = next(row for row in permutation if row["feature"] == "compression_type")
    planner_features = [
        "row_count",
        "parquet_size_bytes",
        "column_count",
        "dataset_shape",
        "compression_type",
        "row_group_count",
        "filter_count",
        "aggregation_count",
        "sort_count",
        "join_count",
        "operator_depth",
        "plan_node_count",
    ]
    return [
        f"1. Strongest predictor: `{strongest['feature']}` by multivariate permutation importance. Shuffling it drops model R2 by {pp(strongest['permutation_r2_drop'])}. In the univariate view, `row_count` also leads with {pct(next(row for row in univariate if row['feature'] == 'row_count')['univariate_r2'])} R2.",
        f"2. Sort does not dominate every cost, but it is a clear tail-cost feature. Rows with `sort_count > 0` have median runtime {sort_yes:.2f} ms versus {sort_no:.2f} ms without sort, a {sort_ratio:.2f}x median ratio.",
        f"3. Width matters. `column_count` has {pp(width['permutation_r2_drop'])} permutation R2 drop and {pct(next(row for row in univariate if row['feature'] == 'column_count')['univariate_r2'])} univariate R2. `parquet_size_bytes` has {pct(next(row for row in univariate if row['feature'] == 'parquet_size_bytes')['univariate_r2'])} univariate R2. Width should not be collapsed into row count.",
        f"4. Compression matters less than size, rows, and shape in this local dataset. `compression_type` has {pp(compression['permutation_r2_drop'])} permutation R2 drop, so it should be kept as a coefficient but not treated as the main driver yet.",
        "5. Planner coefficients to keep: " + ", ".join(f"`{feature}`" for feature in planner_features) + ".",
    ]


def write_report() -> None:
    rows = read_rows()
    univariate = rank_univariate(rows)
    permutation, baseline_r2 = permutation_importance(rows)
    uni_lookup = {row["feature"]: row for row in univariate}
    combined = []
    for rank, row in enumerate(permutation, start=1):
        uni = uni_lookup[row["feature"]]
        combined.append(
            [
                rank,
                row["feature"],
                pp(row["permutation_r2_drop"]),
                pct(uni["univariate_r2"]),
                uni["direction"],
            ]
        )

    lines = [
        "# Feature importance report",
        "",
        "## Scope",
        "",
        f"- Source dataset: `{INPUT_CSV.relative_to(ROOT)}`",
        f"- Rows analyzed: {len(rows)}",
        "- Target: `log1p(median_runtime_ms)` for ranking, with report values still shown in milliseconds.",
        "- Method: univariate R2 plus multivariate ridge-model permutation importance. Permutation importance is the main ranking because it accounts for overlap between features.",
        f"- Baseline multivariate in-sample R2: {baseline_r2:.4f}",
        "",
        "## Direct answers",
        "",
        *answer_questions(rows, univariate, permutation),
        "",
        "## Ranked predictive power",
        "",
        markdown_table(["Rank", "Feature", "Permutation R2 drop", "Univariate R2", "Direction"], combined),
        "",
        "## Univariate feature ranking",
        "",
        markdown_table(
            ["Rank", "Feature", "Type", "Univariate R2", "Direction"],
            [
                [idx, row["feature"], row["type"], pct(row["univariate_r2"]), row["direction"]]
                for idx, row in enumerate(univariate, start=1)
            ],
        ),
        "",
        "## Sort check",
        "",
        markdown_table(
            ["Group", "Rows", "Median runtime ms", "Mean runtime ms", "Max runtime ms"],
            group_stats(rows, "sort_count"),
        ),
        "",
        "## Compression check",
        "",
        markdown_table(
            ["Compression", "Rows", "Median runtime ms", "Mean runtime ms", "Max runtime ms"],
            group_stats(rows, "compression_type"),
        ),
        "",
        "## Dataset shape check",
        "",
        markdown_table(
            ["Dataset shape", "Rows", "Median runtime ms", "Mean runtime ms", "Max runtime ms"],
            group_stats(rows, "dataset_shape"),
        ),
        "",
        "## Interpretation",
        "",
        "- `parquet_size_bytes`, `row_count`, and `dataset_shape` are the core size/shape signals. These should be first-class planner coefficients.",
        "- `sort_count` should be a separate coefficient because sort drives the slowest tail rows even when its global median effect is diluted by many small non-sort benchmarks.",
        "- `column_count` matters, but it overlaps with `parquet_size_bytes`. Keep both only if the fitted planner model can handle correlation; otherwise use bytes as the primary width proxy and columns as a secondary guardrail.",
        "- `compression_type` should stay in the model as a backend/storage feature. In the current local-only dataset it is weaker than row count, bytes, and shape.",
        "- `plan_node_count` and `operator_depth` are useful complexity features, but they should not replace explicit operator counts. The planner needs interpretable coefficients for scan, filter, aggregate, sort, and join.",
        "",
        "## Recommended planner coefficients",
        "",
        markdown_table(
            ["Coefficient", "Use"],
            [
                ["Base local execution intercept", "Minimum fixed DataFusion query overhead."],
                ["Row count", "Scale term for row-sensitive operators."],
                ["Parquet size bytes", "Read/decode volume term."],
                ["Column count", "Width guardrail, especially for projection and scan."],
                ["Dataset shape", "Categorical adjustment for mixed, join, sort, skew, string-heavy, and numeric-wide data."],
                ["Compression type", "Categorical adjustment for snappy, zstd, and uncompressed files."],
                ["Row group count", "Parquet layout term."],
                ["Filter count", "Predicate/selectivity term."],
                ["Aggregation count", "Hash/group/aggregate term."],
                ["Sort count", "Tail-cost term for ORDER BY/top-k patterns."],
                ["Join count", "Fact/dimension join term."],
                ["Operator depth", "Chain complexity term."],
                ["Plan node count", "Physical-plan complexity guardrail."],
            ],
        ),
        "",
        "## Caveats",
        "",
        "- This is local DataFusion over generated Parquet, not MinIO or S3.",
        "- Importance is directional, not a final fitted cost model.",
        "- Correlated features share signal. For example, row count, Parquet bytes, and row group count often move together.",
        "- The current benchmark matrix has many non-sort rows, so global feature ranking can understate sort's tail risk.",
        "",
    ]
    OUT_REPORT.write_text("\n".join(lines))


def main() -> None:
    write_report()
    print(f"Wrote {OUT_REPORT}")


if __name__ == "__main__":
    main()
