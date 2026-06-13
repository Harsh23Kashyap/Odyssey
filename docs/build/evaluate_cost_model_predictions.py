#!/usr/bin/env python3.11
"""Evaluate planner_coefficients_v1 against every benchmark row."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
INPUT_CSV = ROOT / "docs/output/reports/cost_model_training_dataset.csv"
MODEL_JSON = ROOT / "docs/output/reports/planner_coefficients_v1.json"
OUT_DIR = ROOT / "docs/output/reports"
OUT_REPORT = OUT_DIR / "prediction_accuracy_report.md"
OUT_PREDICTIONS = OUT_DIR / "cost_model_predictions.csv"
OUT_SCATTER_LOG = OUT_DIR / "prediction_scatter_log.svg"
OUT_SCATTER_LINEAR = OUT_DIR / "prediction_scatter_linear.svg"

TARGET = "median_runtime_ms"
TEST_FRACTION = 0.2


def read_rows() -> list[dict[str, str]]:
    with INPUT_CSV.open(newline="") as handle:
        return list(csv.DictReader(handle))


def read_model() -> dict[str, Any]:
    return json.loads(MODEL_JSON.read_text())


def stable_score(row: dict[str, str]) -> float:
    key = f"{row['run_id']}|{row['benchmark_id']}|{row['dataset_name']}"
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:12], 16) / float(16**12)


def split_name(row: dict[str, str]) -> str:
    return "test" if stable_score(row) < TEST_FRACTION else "train"


def as_float(row: dict[str, str], column: str) -> float:
    return float(row[column])


def transformed_numeric(row: dict[str, str], column: str, model: dict[str, Any]) -> float:
    value = as_float(row, column)
    if column in set(model["feature_transforms"]["log1p"]):
        return math.log1p(value)
    return value


def predict_log(row: dict[str, str], model: dict[str, Any]) -> float:
    coefficients = model["standardized_coefficients"]
    total = coefficients["intercept"]
    for column in model["feature_transforms"]["standardized_numeric_features"]:
        stat = model["numeric_standardization"][column]
        value = (transformed_numeric(row, column, model) - stat["mean"]) / stat["stddev"]
        total += coefficients[column] * value
    for column in model["feature_transforms"]["one_hot_categorical_features"]:
        key = f"{column}={row[column]}"
        total += coefficients.get(key, 0.0)
    return total


def predict_ms(row: dict[str, str], model: dict[str, Any]) -> float:
    return max(0.0, math.expm1(predict_log(row, model)))


def prediction_rows(rows: list[dict[str, str]], model: dict[str, Any]) -> list[dict[str, Any]]:
    output = []
    for row in rows:
        actual = as_float(row, TARGET)
        predicted = predict_ms(row, model)
        abs_error = abs(actual - predicted)
        factor_error = max(actual, predicted) / max(min(actual, predicted), 1e-9)
        output.append(
            {
                "split": split_name(row),
                "run_id": row["run_id"],
                "benchmark_id": row["benchmark_id"],
                "dataset_name": row["dataset_name"],
                "dataset_shape": row["dataset_shape"],
                "actual_runtime_ms": actual,
                "predicted_runtime_ms": predicted,
                "abs_error_ms": abs_error,
                "signed_error_ms": predicted - actual,
                "factor_error": factor_error,
                "row_count": int(float(row["row_count"])),
                "parquet_size_bytes": int(float(row["parquet_size_bytes"])),
                "sort_count": int(float(row["sort_count"])),
                "join_count": int(float(row["join_count"])),
                "operator_depth": int(float(row["operator_depth"])),
            }
        )
    return output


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


def mae(actual: list[float], predicted: list[float]) -> float:
    return mean([abs(a - p) for a, p in zip(actual, predicted)])


def rmse(actual: list[float], predicted: list[float]) -> float:
    return math.sqrt(mean([(a - p) ** 2 for a, p in zip(actual, predicted)]))


def mape(actual: list[float], predicted: list[float]) -> float:
    values = [abs(a - p) / a for a, p in zip(actual, predicted) if a > 0]
    return mean(values) * 100 if values else 0.0


def p95_abs_error(actual: list[float], predicted: list[float]) -> float:
    errors = sorted(abs(a - p) for a, p in zip(actual, predicted))
    if not errors:
        return 0.0
    index = min(len(errors) - 1, math.ceil(len(errors) * 0.95) - 1)
    return errors[index]


def metrics(rows: list[dict[str, Any]]) -> dict[str, float]:
    actual = [row["actual_runtime_ms"] for row in rows]
    predicted = [row["predicted_runtime_ms"] for row in rows]
    actual_log = [math.log1p(value) for value in actual]
    predicted_log = [math.log1p(value) for value in predicted]
    return {
        "rows": len(rows),
        "mae_ms": mae(actual, predicted),
        "rmse_ms": rmse(actual, predicted),
        "r2_ms": r2_score(actual, predicted),
        "r2_log": r2_score(actual_log, predicted_log),
        "mape_pct": mape(actual, predicted),
        "p95_abs_error_ms": p95_abs_error(actual, predicted),
    }


def write_predictions(rows: list[dict[str, Any]]) -> None:
    columns = [
        "split",
        "run_id",
        "benchmark_id",
        "dataset_name",
        "dataset_shape",
        "actual_runtime_ms",
        "predicted_runtime_ms",
        "abs_error_ms",
        "signed_error_ms",
        "factor_error",
        "row_count",
        "parquet_size_bytes",
        "sort_count",
        "join_count",
        "operator_depth",
    ]
    with OUT_PREDICTIONS.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def scale(value: float, domain_min: float, domain_max: float, pixel_min: float, pixel_max: float) -> float:
    if domain_max == domain_min:
        return (pixel_min + pixel_max) / 2
    return pixel_min + (value - domain_min) / (domain_max - domain_min) * (pixel_max - pixel_min)


def svg_scatter(rows: list[dict[str, Any]], path: Path, log_scale: bool) -> None:
    width, height = 980, 720
    left, right, top, bottom = 92, 40, 42, 92
    plot_w = width - left - right
    plot_h = height - top - bottom
    top_errors = {id(row) for row in sorted(rows, key=lambda row: row["abs_error_ms"], reverse=True)[:15]}

    def axis_value(value: float) -> float:
        return math.log10(max(value, 0.001)) if log_scale else value

    actual_values = [axis_value(row["actual_runtime_ms"]) for row in rows]
    predicted_values = [axis_value(row["predicted_runtime_ms"]) for row in rows]
    domain_min = min(actual_values + predicted_values)
    domain_max = max(actual_values + predicted_values)
    if not log_scale:
        domain_min = 0.0
    pad = (domain_max - domain_min) * 0.05
    domain_min -= pad
    domain_max += pad

    def x(value: float) -> float:
        return scale(axis_value(value), domain_min, domain_max, left, left + plot_w)

    def y(value: float) -> float:
        return scale(axis_value(value), domain_min, domain_max, top + plot_h, top)

    grid = []
    for i in range(6):
        px = left + plot_w * i / 5
        py = top + plot_h * i / 5
        grid.append(f'<line x1="{px:.1f}" y1="{top}" x2="{px:.1f}" y2="{top + plot_h}" stroke="#E2E8F0" stroke-width="1"/>')
        grid.append(f'<line x1="{left}" y1="{py:.1f}" x2="{left + plot_w}" y2="{py:.1f}" stroke="#E2E8F0" stroke-width="1"/>')

    points = []
    for row in rows:
        is_error = id(row) in top_errors
        color = "#DC2626" if is_error else "#2563EB"
        radius = 5.5 if is_error else 3.1
        opacity = 0.88 if is_error else 0.34
        points.append(
            f'<circle cx="{x(row["actual_runtime_ms"]):.2f}" cy="{y(row["predicted_runtime_ms"]):.2f}" r="{radius}" fill="{color}" opacity="{opacity}"><title>{row["benchmark_id"]} / {row["dataset_name"]}: actual {row["actual_runtime_ms"]:.2f} ms, predicted {row["predicted_runtime_ms"]:.2f} ms, abs error {row["abs_error_ms"]:.2f} ms</title></circle>'
        )

    title = "Predicted vs Actual Runtime (log scale)" if log_scale else "Predicted vs Actual Runtime (linear scale)"
    subtitle = "Red points are the 15 largest absolute prediction errors."
    axis_note = "log10(ms)" if log_scale else "ms"
    line_start_x = scale(domain_min, domain_min, domain_max, left, left + plot_w)
    line_start_y = scale(domain_min, domain_min, domain_max, top + plot_h, top)
    line_end_x = scale(domain_max, domain_min, domain_max, left, left + plot_w)
    line_end_y = scale(domain_max, domain_min, domain_max, top + plot_h, top)
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img" aria-label="{title}">
  <rect width="{width}" height="{height}" fill="#FFFFFF"/>
  <text x="{left}" y="28" font-family="Instrument Sans, Arial, sans-serif" font-size="22" font-weight="700" fill="#111827">{title}</text>
  <text x="{left}" y="52" font-family="Instrument Sans, Arial, sans-serif" font-size="13" fill="#64748B">{subtitle}</text>
  <rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" rx="14" fill="#F8FAFC" stroke="#CBD5E1"/>
  {''.join(grid)}
  <line x1="{line_start_x:.2f}" y1="{line_start_y:.2f}" x2="{line_end_x:.2f}" y2="{line_end_y:.2f}" stroke="#111827" stroke-width="2" stroke-dasharray="8 8"/>
  {''.join(points)}
  <text x="{left + plot_w / 2:.1f}" y="{height - 30}" font-family="Instrument Sans, Arial, sans-serif" font-size="14" font-weight="700" fill="#111827" text-anchor="middle">Actual runtime ({axis_note})</text>
  <text x="26" y="{top + plot_h / 2:.1f}" font-family="Instrument Sans, Arial, sans-serif" font-size="14" font-weight="700" fill="#111827" text-anchor="middle" transform="rotate(-90 26 {top + plot_h / 2:.1f})">Predicted runtime ({axis_note})</text>
  <g font-family="Instrument Sans, Arial, sans-serif" font-size="12" fill="#64748B">
    <circle cx="{left + plot_w - 160}" cy="{top + 24}" r="4" fill="#2563EB" opacity="0.45"/><text x="{left + plot_w - 148}" y="{top + 28}">benchmark row</text>
    <circle cx="{left + plot_w - 160}" cy="{top + 46}" r="5.5" fill="#DC2626" opacity="0.88"/><text x="{left + plot_w - 148}" y="{top + 50}">largest errors</text>
    <line x1="{left + plot_w - 164}" y1="{top + 68}" x2="{left + plot_w - 140}" y2="{top + 68}" stroke="#111827" stroke-width="2" stroke-dasharray="6 6"/><text x="{left + plot_w - 132}" y="{top + 72}">perfect prediction</text>
  </g>
</svg>
"""
    path.write_text(svg)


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


def write_report(rows: list[dict[str, Any]], model: dict[str, Any]) -> None:
    all_metrics = metrics(rows)
    train_metrics = metrics([row for row in rows if row["split"] == "train"])
    test_metrics = metrics([row for row in rows if row["split"] == "test"])
    largest = sorted(rows, key=lambda row: row["abs_error_ms"], reverse=True)[:20]
    over = sorted(rows, key=lambda row: row["signed_error_ms"], reverse=True)[:8]
    under = sorted(rows, key=lambda row: row["signed_error_ms"])[:8]

    metric_rows = []
    for name, row_metrics in [("All", all_metrics), ("Train", train_metrics), ("Test", test_metrics)]:
        metric_rows.append(
            [
                name,
                row_metrics["rows"],
                fmt(row_metrics["mae_ms"], 2),
                fmt(row_metrics["rmse_ms"], 2),
                fmt(row_metrics["r2_ms"], 4),
                fmt(row_metrics["r2_log"], 4),
                fmt(row_metrics["mape_pct"], 2),
                fmt(row_metrics["p95_abs_error_ms"], 2),
            ]
        )

    error_rows = [
        [
            idx,
            row["split"],
            row["benchmark_id"],
            row["dataset_name"],
            fmt(row["actual_runtime_ms"], 2),
            fmt(row["predicted_runtime_ms"], 2),
            fmt(row["abs_error_ms"], 2),
            fmt(row["factor_error"], 2),
        ]
        for idx, row in enumerate(largest, start=1)
    ]

    def short_error_rows(items: list[dict[str, Any]]) -> list[list[Any]]:
        return [
            [
                row["benchmark_id"],
                row["dataset_name"],
                fmt(row["actual_runtime_ms"], 2),
                fmt(row["predicted_runtime_ms"], 2),
                fmt(row["signed_error_ms"], 2),
            ]
            for row in items
        ]

    lines = [
        "# Prediction accuracy report",
        "",
        "## Scope",
        "",
        f"- Model: `{MODEL_JSON.relative_to(ROOT)}`",
        f"- Dataset: `{INPUT_CSV.relative_to(ROOT)}`",
        f"- Predictions CSV: `{OUT_PREDICTIONS.relative_to(ROOT)}`",
        f"- Rows predicted: {len(rows)}",
        f"- Model target: `{model['target']}`",
        "",
        "## Accuracy",
        "",
        markdown_table(
            ["Split", "Rows", "MAE ms", "RMSE ms", "R2 ms", "R2 log", "MAPE %", "P95 abs error ms"],
            metric_rows,
        ),
        "",
        "R2 on milliseconds is harsh because a small number of 1M/10M rows dominate squared error. R2 on log-runtime is the fairer check for this model because the model was fitted on `log1p(median_runtime_ms)`.",
        "",
        "## Predicted runtime vs actual runtime",
        "",
        f"![Predicted vs actual runtime, log scale]({OUT_SCATTER_LOG.name})",
        "",
        f"![Predicted vs actual runtime, linear scale]({OUT_SCATTER_LINEAR.name})",
        "",
        "## Largest prediction errors",
        "",
        markdown_table(
            ["Rank", "Split", "Benchmark", "Dataset", "Actual ms", "Predicted ms", "Abs error ms", "Factor error"],
            error_rows,
        ),
        "",
        "## Largest over-predictions",
        "",
        markdown_table(["Benchmark", "Dataset", "Actual ms", "Predicted ms", "Signed error ms"], short_error_rows(over)),
        "",
        "## Largest under-predictions",
        "",
        markdown_table(["Benchmark", "Dataset", "Actual ms", "Predicted ms", "Signed error ms"], short_error_rows(under)),
        "",
        "## Notes",
        "",
        "- Red points in the scatter plots mark the 15 largest absolute prediction errors.",
        "- The current model is useful as an explainable local-runtime baseline, but the largest misses show the need for more sort-tail and very-large-scan terms.",
        "- Object-store terms are still not included. MinIO/S3 measurements should be fitted separately rather than folded into this local model.",
        "",
    ]
    OUT_REPORT.write_text("\n".join(lines))


def main() -> None:
    rows = prediction_rows(read_rows(), read_model())
    write_predictions(rows)
    svg_scatter(rows, OUT_SCATTER_LOG, log_scale=True)
    svg_scatter(rows, OUT_SCATTER_LINEAR, log_scale=False)
    write_report(rows, read_model())
    print(f"Wrote {OUT_REPORT}")
    print(f"Wrote {OUT_PREDICTIONS}")
    print(f"Wrote {OUT_SCATTER_LOG}")
    print(f"Wrote {OUT_SCATTER_LINEAR}")
    print(f"Rows: {len(rows)}")


if __name__ == "__main__":
    main()
