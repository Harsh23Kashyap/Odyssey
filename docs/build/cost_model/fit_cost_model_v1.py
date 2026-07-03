#!/usr/bin/env python3.11
"""Fit the first explainable Odyssey planner runtime model."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[3]
INPUT_CSV = ROOT / "docs/output/reports/cost_model_training_dataset.csv"
OUT_JSON = ROOT / "docs/output/reports/planner_coefficients_v1.json"
OUT_REPORT = ROOT / "docs/output/reports/cost_model_report.md"

TARGET = "median_runtime_ms"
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
ALPHA = 1.0
TEST_FRACTION = 0.2


def read_rows() -> list[dict[str, str]]:
    with INPUT_CSV.open(newline="") as handle:
        return list(csv.DictReader(handle))


def stable_score(row: dict[str, str]) -> float:
    key = f"{row['run_id']}|{row['benchmark_id']}|{row['dataset_name']}"
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:12], 16) / float(16**12)


def split_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    train, test = [], []
    for row in rows:
        (test if stable_score(row) < TEST_FRACTION else train).append(row)
    return train, test


def as_float(row: dict[str, str], column: str) -> float:
    return float(row[column])


def transformed_numeric(row: dict[str, str], column: str) -> float:
    value = as_float(row, column)
    if column in LOG_TRANSFORM_FEATURES:
        return math.log1p(value)
    return value


def target_log(rows: list[dict[str, str]]) -> list[float]:
    return [math.log1p(as_float(row, TARGET)) for row in rows]


def target_ms(rows: list[dict[str, str]]) -> list[float]:
    return [as_float(row, TARGET) for row in rows]


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def variance(values: list[float]) -> float:
    if not values:
        return 0.0
    mu = mean(values)
    return sum((value - mu) ** 2 for value in values)


def r2_score(actual: list[float], predicted: list[float]) -> float:
    total = variance(actual)
    if total == 0:
        return 1.0
    error = sum((a - p) ** 2 for a, p in zip(actual, predicted))
    return 1 - error / total


def rmse(actual: list[float], predicted: list[float]) -> float:
    return math.sqrt(mean([(a - p) ** 2 for a, p in zip(actual, predicted)]))


def mae(actual: list[float], predicted: list[float]) -> float:
    return mean([abs(a - p) for a, p in zip(actual, predicted)])


def mape(actual: list[float], predicted: list[float]) -> float:
    values = [abs(a - p) / a for a, p in zip(actual, predicted) if a > 0]
    return mean(values) * 100 if values else 0.0


def p95_abs_error(actual: list[float], predicted: list[float]) -> float:
    errors = sorted(abs(a - p) for a, p in zip(actual, predicted))
    if not errors:
        return 0.0
    index = min(len(errors) - 1, math.ceil(len(errors) * 0.95) - 1)
    return errors[index]


def categories(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    return {column: sorted({row[column] for row in rows}) for column in CATEGORICAL_FEATURES}


def numeric_stats(rows: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    stats = {}
    for column in NUMERIC_FEATURES:
        values = [transformed_numeric(row, column) for row in rows]
        mu = mean(values)
        sigma = statistics.pstdev(values) or 1.0
        stats[column] = {"mean": mu, "stddev": sigma}
    return stats


def encode_rows(
    rows: list[dict[str, str]],
    cats: dict[str, list[str]],
    stats: dict[str, dict[str, float]],
) -> tuple[list[list[float]], list[str]]:
    feature_names = ["intercept"]
    feature_names.extend(NUMERIC_FEATURES)
    for column in CATEGORICAL_FEATURES:
        for level in cats[column][1:]:
            feature_names.append(f"{column}={level}")

    matrix = []
    for row in rows:
        values = [1.0]
        for column in NUMERIC_FEATURES:
            stat = stats[column]
            values.append((transformed_numeric(row, column) - stat["mean"]) / stat["stddev"])
        for column in CATEGORICAL_FEATURES:
            for level in cats[column][1:]:
                values.append(1.0 if row[column] == level else 0.0)
        matrix.append(values)
    return matrix, feature_names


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


def ridge_fit(x: list[list[float]], y: list[float], alpha: float) -> list[float]:
    xt = transpose(x)
    xtx = [[sum(a * b for a, b in zip(row_i, row_j)) for row_j in xt] for row_i in xt]
    xty = [sum(a * b for a, b in zip(row, y)) for row in xt]
    for idx in range(len(xtx)):
        if idx != 0:
            xtx[idx][idx] += alpha
    return solve_linear_system(xtx, xty)


def predict_log(
    rows: list[dict[str, str]],
    coefficients: list[float],
    cats: dict[str, list[str]],
    stats: dict[str, dict[str, float]],
) -> list[float]:
    x, _ = encode_rows(rows, cats, stats)
    return mat_vec(x, coefficients)


def predict_ms_from_log(log_values: list[float]) -> list[float]:
    return [max(0.0, math.expm1(value)) for value in log_values]


def metrics(rows: list[dict[str, str]], pred_log: list[float]) -> dict[str, float]:
    actual_log = target_log(rows)
    actual_ms = target_ms(rows)
    pred_ms = predict_ms_from_log(pred_log)
    return {
        "r2_log": r2_score(actual_log, pred_log),
        "mae_ms": mae(actual_ms, pred_ms),
        "rmse_ms": rmse(actual_ms, pred_ms),
        "mape_pct": mape(actual_ms, pred_ms),
        "p95_abs_error_ms": p95_abs_error(actual_ms, pred_ms),
    }


def coefficient_lookup(feature_names: list[str], coefficients: list[float]) -> dict[str, float]:
    return {name: coef for name, coef in zip(feature_names, coefficients)}


def original_scale_numeric_coefficients(
    lookup: dict[str, float],
    stats: dict[str, dict[str, float]],
) -> tuple[float, dict[str, float]]:
    intercept = lookup["intercept"]
    converted = {}
    for column in NUMERIC_FEATURES:
        beta = lookup[column]
        stat = stats[column]
        converted[column] = beta / stat["stddev"]
        intercept -= beta * stat["mean"] / stat["stddev"]
    return intercept, converted


def categorical_coefficients(lookup: dict[str, float], cats: dict[str, list[str]], column: str) -> dict[str, float]:
    levels = cats[column]
    out = {levels[0]: 0.0}
    for level in levels[1:]:
        out[level] = lookup.get(f"{column}={level}", 0.0)
    return out


def runtime_multiplier(coef: float) -> float:
    return math.exp(coef)


def per_10x_multiplier(coef: float) -> float:
    return math.exp(coef * math.log(10))


def coefficient_json(
    rows: list[dict[str, str]],
    train: list[dict[str, str]],
    test: list[dict[str, str]],
    feature_names: list[str],
    coefficients: list[float],
    cats: dict[str, list[str]],
    stats: dict[str, dict[str, float]],
    train_metrics: dict[str, float],
    test_metrics: dict[str, float],
) -> dict[str, Any]:
    lookup = coefficient_lookup(feature_names, coefficients)
    original_intercept, original_numeric = original_scale_numeric_coefficients(lookup, stats)
    compression = categorical_coefficients(lookup, cats, "compression_type")
    shape = categorical_coefficients(lookup, cats, "dataset_shape")
    return {
        "model_version": "planner_coefficients_v1",
        "model_type": "ridge_regression",
        "target": "log1p(median_runtime_ms)",
        "prediction_inverse": "median_runtime_ms = expm1(predicted_log_runtime)",
        "alpha": ALPHA,
        "training_rows": len(train),
        "test_rows": len(test),
        "source_rows": len(rows),
        "feature_transforms": {
            "log1p": sorted(LOG_TRANSFORM_FEATURES),
            "standardized_numeric_features": NUMERIC_FEATURES,
            "one_hot_categorical_features": CATEGORICAL_FEATURES,
        },
        "accuracy": {
            "train": {key: round(value, 6) for key, value in train_metrics.items()},
            "test": {key: round(value, 6) for key, value in test_metrics.items()},
        },
        "intercept": round(original_intercept, 12),
        "row_cost": round(original_numeric["row_count"], 12),
        "parquet_size_cost": round(original_numeric["parquet_size_bytes"], 12),
        "column_cost": round(original_numeric["column_count"], 12),
        "row_group_cost": round(original_numeric["row_group_count"], 12),
        "filter_cost": round(original_numeric["filter_count"], 12),
        "aggregation_cost": round(original_numeric["aggregation_count"], 12),
        "sort_cost": round(original_numeric["sort_count"], 12),
        "join_cost": round(original_numeric["join_count"], 12),
        "operator_depth_cost": round(original_numeric["operator_depth"], 12),
        "plan_node_cost": round(original_numeric["plan_node_count"], 12),
        "compression_costs": {key: round(value, 12) for key, value in compression.items()},
        "dataset_shape_costs": {key: round(value, 12) for key, value in shape.items()},
        "standardized_coefficients": {key: round(value, 12) for key, value in lookup.items()},
        "numeric_standardization": {
            key: {name: round(value, 12) for name, value in stat.items()}
            for key, stat in stats.items()
        },
        "runtime_multipliers": {
            "sort_per_operator": round(runtime_multiplier(original_numeric["sort_count"]), 6),
            "filter_per_operator": round(runtime_multiplier(original_numeric["filter_count"]), 6),
            "aggregation_per_operator": round(runtime_multiplier(original_numeric["aggregation_count"]), 6),
            "join_per_operator": round(runtime_multiplier(original_numeric["join_count"]), 6),
            "row_count_per_10x": round(per_10x_multiplier(original_numeric["row_count"]), 6),
            "parquet_size_per_10x": round(per_10x_multiplier(original_numeric["parquet_size_bytes"]), 6),
            "column_count_per_10x": round(per_10x_multiplier(original_numeric["column_count"]), 6),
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


def fmt(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}"


def write_report(
    model: dict[str, Any],
    train_metrics: dict[str, float],
    test_metrics: dict[str, float],
) -> None:
    coefficient_rows = [
        ["row_cost", model["row_cost"], "Coefficient on log1p(row_count). Positive means runtime rises as rows rise."],
        ["parquet_size_cost", model["parquet_size_cost"], "Coefficient on log1p(parquet_size_bytes). Read/decode volume term."],
        ["column_cost", model["column_cost"], "Coefficient on log1p(column_count). Width term."],
        ["row_group_cost", model["row_group_cost"], "Coefficient on log1p(row_group_count). Parquet layout term."],
        ["filter_cost", model["filter_cost"], "Added log-runtime effect per filter operator."],
        ["aggregation_cost", model["aggregation_cost"], "Added log-runtime effect per aggregate/group-by operator."],
        ["sort_cost", model["sort_cost"], "Added log-runtime effect per sort operator."],
        ["join_cost", model["join_cost"], "Added log-runtime effect per join operator."],
        ["operator_depth_cost", model["operator_depth_cost"], "Added log-runtime effect per operator-chain depth."],
        ["plan_node_cost", model["plan_node_cost"], "Added log-runtime effect per physical plan node."],
    ]
    multiplier = model["runtime_multipliers"]
    lines = [
        "# Cost model report",
        "",
        "## Output files",
        "",
        f"- Coefficients: `{OUT_JSON.relative_to(ROOT)}`",
        f"- Report: `{OUT_REPORT.relative_to(ROOT)}`",
        "",
        "## Model summary",
        "",
        markdown_table(
            ["Item", "Value"],
            [
                ["Model type", "Ridge regression"],
                ["Target", "`log1p(median_runtime_ms)`"],
                ["Inverse", "`median_runtime_ms = expm1(predicted_log_runtime)`"],
                ["Source rows", model["source_rows"]],
                ["Training rows", model["training_rows"]],
                ["Test rows", model["test_rows"]],
                ["Ridge alpha", model["alpha"]],
            ],
        ),
        "",
        "## Accuracy",
        "",
        markdown_table(
            ["Split", "R2 on log target", "MAE ms", "RMSE ms", "MAPE %", "P95 abs error ms"],
            [
                [
                    "Train",
                    fmt(train_metrics["r2_log"]),
                    fmt(train_metrics["mae_ms"], 2),
                    fmt(train_metrics["rmse_ms"], 2),
                    fmt(train_metrics["mape_pct"], 2),
                    fmt(train_metrics["p95_abs_error_ms"], 2),
                ],
                [
                    "Test",
                    fmt(test_metrics["r2_log"]),
                    fmt(test_metrics["mae_ms"], 2),
                    fmt(test_metrics["rmse_ms"], 2),
                    fmt(test_metrics["mape_pct"], 2),
                    fmt(test_metrics["p95_abs_error_ms"], 2),
                ],
            ],
        ),
        "",
        "## Coefficients",
        "",
        "These coefficients operate on the log-runtime model. For count-style operator features, `exp(coefficient)` is the multiplicative runtime effect after controlling for the other features.",
        "",
        markdown_table(["Coefficient", "Value", "Interpretation"], coefficient_rows),
        "",
        "## Runtime multipliers",
        "",
        markdown_table(
            ["Feature movement", "Multiplier"],
            [
                ["10x row count", multiplier["row_count_per_10x"]],
                ["10x Parquet size", multiplier["parquet_size_per_10x"]],
                ["10x column count", multiplier["column_count_per_10x"]],
                ["One extra filter operator", multiplier["filter_per_operator"]],
                ["One extra aggregation operator", multiplier["aggregation_per_operator"]],
                ["One extra sort operator", multiplier["sort_per_operator"]],
                ["One extra join operator", multiplier["join_per_operator"]],
            ],
        ),
        "",
        "## Compression adjustments",
        "",
        markdown_table(
            ["Compression", "Log-runtime adjustment"],
            [[key, value] for key, value in model["compression_costs"].items()],
        ),
        "",
        "## Dataset-shape adjustments",
        "",
        markdown_table(
            ["Dataset shape", "Log-runtime adjustment"],
            [[key, value] for key, value in model["dataset_shape_costs"].items()],
        ),
        "",
        "## Interpretation",
        "",
        "- This is a first planner model, not a final calibrated production model.",
        "- It is intentionally explainable: row scale, bytes, width, Parquet layout, operators, plan nodes, compression, and dataset shape all remain visible.",
        "- Some coefficients can turn negative when correlated features are fitted together. In this dataset, row count, Parquet bytes, column count, and row-group count overlap strongly, so sign should be read with the full model context.",
        "- The model should be used as a local-runtime baseline. Object-store terms still need MinIO/S3 measurements.",
        "- Accuracy is measured on a deterministic holdout split, so reruns of the script produce the same coefficients and report.",
        "",
    ]
    OUT_REPORT.write_text("\n".join(lines))


def main() -> None:
    rows = read_rows()
    train, test = split_rows(rows)
    cats = categories(train)
    stats = numeric_stats(train)
    train_x, feature_names = encode_rows(train, cats, stats)
    train_y = target_log(train)
    coefficients = ridge_fit(train_x, train_y, alpha=ALPHA)

    train_pred_log = predict_log(train, coefficients, cats, stats)
    test_pred_log = predict_log(test, coefficients, cats, stats)
    train_metrics = metrics(train, train_pred_log)
    test_metrics = metrics(test, test_pred_log)

    model = coefficient_json(rows, train, test, feature_names, coefficients, cats, stats, train_metrics, test_metrics)
    OUT_JSON.write_text(json.dumps(model, indent=2, sort_keys=True) + "\n")
    write_report(model, train_metrics, test_metrics)
    print(f"Wrote {OUT_JSON}")
    print(f"Wrote {OUT_REPORT}")
    print(f"Train rows: {len(train)}")
    print(f"Test rows: {len(test)}")
    print(f"Test R2 log: {test_metrics['r2_log']:.4f}")


if __name__ == "__main__":
    main()
