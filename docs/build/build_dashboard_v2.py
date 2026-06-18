#!/usr/bin/env python3.11
"""Build the focused Odyssey planner dashboard v2."""

from __future__ import annotations

import csv
import html
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "datafusion-demo/benchmarks/results/combined/local-scale-analysis"
TRAINING_CSV = ROOT / "docs/output/reports/cost_model_training_dataset.csv"
PREDICTIONS_CSV = ROOT / "docs/output/reports/cost_model_predictions.csv"
FEATURE_REPORT = ROOT / "docs/output/reports/feature_importance_report.md"
LEARNER_HTML = ROOT / "docs/output/html/ui-docs-odyssey-learner.html"
OUT = ROOT / "docs/output/html/dashboard_v2.html"

ANALYSIS_SUMMARY = DATA_DIR / "combined_analysis_summary.json"
DASHBOARD_SUMMARY = DATA_DIR / "dashboard_analysis_summary.json"
DASHBOARD_RESULTS = DATA_DIR / "dashboard_results_with_supplemental.csv"
DASHBOARD_TRENDS = DATA_DIR / "dashboard_trend_analysis.csv"
DASHBOARD_SCALABILITY = DATA_DIR / "dashboard_scalability.csv"
DASHBOARD_DISTRIBUTION = DATA_DIR / "dashboard_distribution.csv"
DASHBOARD_OPERATION_GROWTH = DATA_DIR / "dashboard_operation_growth.csv"
DASHBOARD_COST_BREAKDOWN = DATA_DIR / "dashboard_cost_breakdown.csv"
RUN_SCALE_SUMMARY = DATA_DIR / "run_scale_summary.csv"
COMBINED_TOP_SLOWEST = DATA_DIR / "combined_top_slowest.csv"
COMPARABLE_BENCHMARKS = DATA_DIR / "combined_comparable_benchmarks.csv"
PHASE_SUMMARY = DATA_DIR / "combined_phase_summary.csv"
ISOLATED_BASELINES = DATA_DIR / "combined_isolated_baselines.csv"
MATRIX_COVERAGE = DATA_DIR / "combined_matrix_coverage.csv"
FINAL_REPORT = ROOT / "docs/output/reports/datafusion-local-benchmark-final-analysis.md"
COST_MODEL_REPORT = ROOT / "docs/output/reports/cost_model_report.md"
PREDICTION_REPORT = ROOT / "docs/output/reports/prediction_accuracy_report.md"
COEFFICIENTS_JSON = ROOT / "docs/output/reports/planner_coefficients_v1.json"

BLUE = "#60A5FA"
GREEN = "#34D399"
AMBER = "#FBBF24"
RED = "#F87171"
PURPLE = "#A78BFA"
CYAN = "#22D3EE"
GRID = "#263244"
TEXT = "#E8ECF1"
MUTED = "#94A3B8"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def esc(value: Any) -> str:
    return html.escape(str(value))


def f(value: Any) -> float:
    return float(value)


def median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def fmt_ms(value: float) -> str:
    if value >= 1000:
        return f"{value / 1000:.2f}s"
    return f"{value:.1f}ms"


def fmt_rows_per_second(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M/s"
    if value >= 1_000:
        return f"{value / 1_000:.0f}K/s"
    return f"{value:.0f}/s"


def fmt_int(value: Any) -> str:
    return f"{int(float(value)):,}"


def fmt_gib(value: Any) -> str:
    return f"{float(value):.3f} GiB"


def fmt_bytes(value: float) -> str:
    if value >= 1024**3:
        return f"{value / 1024**3:.2f} GiB"
    if value >= 1024**2:
        return f"{value / 1024**2:.1f} MiB"
    if value >= 1024:
        return f"{value / 1024:.1f} KiB"
    return f"{value:.0f} B"


def fmt_pct(value: Any) -> str:
    return f"{float(value):.1f}%"


def fmt_ratio(value: Any) -> str:
    if value in ("", None):
        return ""
    return f"{float(value):.2f}x"


def scale(value: float, lo: float, hi: float, px_lo: float, px_hi: float) -> float:
    if hi == lo:
        return (px_lo + px_hi) / 2
    return px_lo + (value - lo) / (hi - lo) * (px_hi - px_lo)


def runtime_by_rows(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    grouped: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        grouped[int(float(row["row_count"]))].append(f(row["median_runtime_ms"]))
    return [
        {"row_count": key, "median_runtime_ms": median(values), "count": len(values)}
        for key, values in sorted(grouped.items())
    ]


def svg_line_runtime_rows(points: list[dict[str, Any]]) -> str:
    width, height = 760, 340
    left, right, top, bottom = 70, 30, 34, 58
    plot_w = width - left - right
    plot_h = height - top - bottom
    xs = [math.log10(point["row_count"]) for point in points]
    ys = [math.log10(max(point["median_runtime_ms"], 0.001)) for point in points]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)

    def x(value: float) -> float:
        return scale(math.log10(value), x_min, x_max, left, left + plot_w)

    def y(value: float) -> float:
        return scale(math.log10(max(value, 0.001)), y_min, y_max, top + plot_h, top)

    polyline = " ".join(f"{x(point['row_count']):.1f},{y(point['median_runtime_ms']):.1f}" for point in points)
    labels = "".join(
        f'<text x="{x(point["row_count"]):.1f}" y="{height - 24}" class="axis" text-anchor="middle">{label_rows(point["row_count"])}</text>'
        for point in points
    )
    dots = "".join(
        f'<circle cx="{x(point["row_count"]):.1f}" cy="{y(point["median_runtime_ms"]):.1f}" r="5" fill="{BLUE}"><title>{label_rows(point["row_count"])}: {fmt_ms(point["median_runtime_ms"])}</title></circle>'
        for point in points
    )
    return f"""
    <svg viewBox="0 0 {width} {height}" role="img" aria-label="Runtime vs rows">
      {chart_grid(width, height, left, right, top, bottom)}
      <polyline points="{polyline}" fill="none" stroke="{BLUE}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      {dots}
      {labels}
      <text x="{left}" y="22" class="axis-title">Median runtime by row scale, log scale</text>
    </svg>
    """


def label_rows(value: int) -> str:
    if value >= 10_000_000:
        return "10M"
    if value >= 1_000_000:
        return "1M"
    if value >= 100_000:
        return "100K"
    if value >= 10_000:
        return "10K"
    return "1K"


def label_compact(value: float) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if value >= 1_000:
        return f"{value / 1_000:.0f}K"
    if value >= 10:
        return f"{value:.0f}"
    return f"{value:.1f}"


def axis_label_for(key: str, log_value: float) -> str:
    value = 10**log_value
    if key.endswith("_ms") or "runtime" in key or "planning" in key:
        return fmt_ms(value)
    if "bytes" in key:
        return fmt_bytes(value)
    if "row" in key:
        return label_compact(value)
    if "operator_count" in key:
        return f"{value:.1f}"
    return label_compact(value)


def chart_grid(width: int, height: int, left: int, right: int, top: int, bottom: int) -> str:
    plot_w = width - left - right
    plot_h = height - top - bottom
    lines = []
    for i in range(5):
        x = left + plot_w * i / 4
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + plot_h}" stroke="{GRID}" stroke-width="1"/>')
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" stroke="{GRID}" stroke-width="1"/>')
    lines.append(f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="none" stroke="#334155" rx="10"/>')
    return "".join(lines)


def svg_scatter(
    rows: list[dict[str, str]],
    x_key: str,
    y_key: str,
    title: str,
    x_label: str,
    y_label: str,
    highlight_errors: bool = False,
) -> str:
    width, height = 760, 420
    left, right, top, bottom = 86, 28, 64, 76
    plot_w = width - left - right
    plot_h = height - top - bottom
    values = []
    for row in rows:
        x_val = math.log10(max(f(row[x_key]), 0.001))
        y_val = math.log10(max(f(row[y_key]), 0.001))
        values.append((x_val, y_val, row))
    x_min, x_max = min(v[0] for v in values), max(v[0] for v in values)
    y_min, y_max = min(v[1] for v in values), max(v[1] for v in values)
    top_errors = {id(row) for row in sorted(rows, key=lambda row: f(row.get("abs_error_ms", "0")), reverse=True)[:15]} if highlight_errors else set()

    def x(value: float) -> float:
        return scale(value, x_min, x_max, left, left + plot_w)

    def y(value: float) -> float:
        return scale(value, y_min, y_max, top + plot_h, top)

    circles = []
    for x_val, y_val, row in values:
        is_error = id(row) in top_errors
        color = RED if is_error else CYAN
        opacity = "0.95" if is_error else "0.26"
        radius = "5.2" if is_error else "2.8"
        title_text = f"{row['benchmark_id']} / {row['dataset_name']}"
        circles.append(f'<circle cx="{x(x_val):.1f}" cy="{y(y_val):.1f}" r="{radius}" fill="{color}" opacity="{opacity}"><title>{esc(title_text)}</title></circle>')

    x_tick_values = [x_min, (x_min + x_max) / 2, x_max]
    y_tick_values = [y_min, (y_min + y_max) / 2, y_max]
    x_ticks = "".join(
        f'<text x="{x(value):.1f}" y="{height - 44}" class="axis-tick" text-anchor="middle">{esc(axis_label_for(x_key, value))}</text>'
        for value in x_tick_values
    )
    y_ticks = "".join(
        f'<text x="{left - 10}" y="{y(value) + 4:.1f}" class="axis-tick" text-anchor="end">{esc(axis_label_for(y_key, value))}</text>'
        for value in y_tick_values
    )
    diagonal = ""
    if x_key == "actual_runtime_ms" and y_key == "predicted_runtime_ms":
        lo = max(min(x_min, y_min), min(x_min, y_min))
        hi = min(max(x_max, y_max), max(x_max, y_max))
        diagonal = f'<line x1="{x(lo):.1f}" y1="{y(lo):.1f}" x2="{x(hi):.1f}" y2="{y(hi):.1f}" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="8 8"/>'

    return f"""
    <svg class="review-chart scatter-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
      {chart_grid(width, height, left, right, top, bottom)}
      {diagonal}
      {''.join(circles)}
      {x_ticks}
      {y_ticks}
      <text x="{left}" y="22" class="axis-title">{esc(title)}</text>
      <text x="{left}" y="42" class="axis-note">Dots are benchmark results. Log axes keep small and 10M-row cases readable.</text>
      <text x="{left + plot_w / 2:.1f}" y="{height - 24}" class="axis" text-anchor="middle">{esc(x_label)}</text>
      <text x="24" y="{top + plot_h / 2:.1f}" class="axis" text-anchor="middle" transform="rotate(-90 24 {top + plot_h / 2:.1f})">{esc(y_label)}</text>
    </svg>
    """


def parse_feature_importance() -> list[dict[str, str]]:
    lines = FEATURE_REPORT.read_text().splitlines()
    rows = []
    in_table = False
    for line in lines:
        if line.startswith("| Rank | Feature | Permutation"):
            in_table = True
            continue
        if in_table and line.startswith("| ---"):
            continue
        if in_table and not line.startswith("|"):
            break
        if in_table:
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            rows.append({"rank": cells[0], "feature": cells[1], "permutation_drop": cells[2], "univariate_r2": cells[3], "direction": cells[4]})
    return rows


def svg_feature_bars(features: list[dict[str, str]]) -> str:
    width, height = 760, 410
    left, right, top, bottom = 190, 40, 34, 30
    row_h = 27
    max_value = max(float(row["permutation_drop"].replace(" pp", "")) for row in features) or 1
    bars = []
    for idx, row in enumerate(features):
        y = top + idx * row_h
        value = float(row["permutation_drop"].replace(" pp", ""))
        bar_w = (width - left - right) * value / max_value
        color = [BLUE, GREEN, AMBER, PURPLE, CYAN][idx % 5]
        bars.append(f'<text x="{left - 12}" y="{y + 16}" class="bar-label" text-anchor="end">{esc(row["feature"])}</text>')
        bars.append(f'<rect x="{left}" y="{y}" width="{bar_w:.1f}" height="17" rx="5" fill="{color}"/>')
        bars.append(f'<text x="{left + bar_w + 8}" y="{y + 14}" class="axis">{esc(row["permutation_drop"])}</text>')
    return f"""
    <svg viewBox="0 0 {width} {height}" role="img" aria-label="Feature importance ranking">
      <text x="{left}" y="22" class="axis-title">Loss in variance explained after shuffling feature</text>
      {''.join(bars)}
    </svg>
    """


def top_slowest(rows: list[dict[str, str]], limit: int = 10) -> list[dict[str, str]]:
    return sorted(rows, key=lambda row: f(row["median_runtime_ms"]), reverse=True)[:limit]


def simple_regression(xs: list[float], ys: list[float]) -> tuple[float, float]:
    x_avg = mean(xs)
    y_avg = mean(ys)
    denom = sum((x - x_avg) ** 2 for x in xs)
    if denom == 0:
        return 0.0, 0.0
    slope = sum((x - x_avg) * (y - y_avg) for x, y in zip(xs, ys)) / denom
    intercept = y_avg - slope * x_avg
    total = sum((y - y_avg) ** 2 for y in ys)
    residual = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    r2 = 1 - residual / total if total else 0.0
    return slope, r2


def grouped_medians(rows: list[dict[str, str]], key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(f(row["median_runtime_ms"]))
    return [
        {
            "key": key_value,
            "count": len(values),
            "median_runtime_ms": median(values),
            "mean_runtime_ms": mean(values),
            "max_runtime_ms": max(values),
        }
        for key_value, values in grouped.items()
    ]


def trend_analysis(rows: list[dict[str, str]], predictions: list[dict[str, str]]) -> dict[str, Any]:
    row_points = runtime_by_rows(rows)
    row_x = [math.log10(point["row_count"]) for point in row_points]
    row_y = [math.log10(max(point["median_runtime_ms"], 0.001)) for point in row_points]
    row_slope, row_r2 = simple_regression(row_x, row_y)

    input_x = [math.log10(max(f(row["parquet_size_bytes"]), 1)) for row in rows]
    runtime_y = [math.log10(max(f(row["median_runtime_ms"]), 0.001)) for row in rows]
    input_slope, input_r2 = simple_regression(input_x, runtime_y)

    row_scale_rows = []
    row_scale_points = []
    for point in row_points:
        throughput = point["row_count"] / (point["median_runtime_ms"] / 1000)
        row_scale_rows.append(
            [
                label_rows(point["row_count"]),
                point["count"],
                fmt_ms(point["median_runtime_ms"]),
                fmt_rows_per_second(throughput),
            ]
        )
        row_scale_points.append(
            {
                "label": label_rows(point["row_count"]),
                "row_count": point["row_count"],
                "benchmark_count": point["count"],
                "median_runtime_ms": point["median_runtime_ms"],
                "throughput": throughput,
            }
        )

    operator_rows = []
    operator_cards = []
    for label, key in [
        ("Filter present", "filter_count"),
        ("Aggregation present", "aggregation_count"),
        ("Sort present", "sort_count"),
        ("Join present", "join_count"),
    ]:
        present = [f(row["median_runtime_ms"]) for row in rows if f(row[key]) > 0]
        absent = [f(row["median_runtime_ms"]) for row in rows if f(row[key]) == 0]
        ratio = median(present) / median(absent) if present and absent and median(absent) else 0
        operator_rows.append([label, len(present), fmt_ms(median(present)), fmt_ms(median(absent)), f"{ratio:.2f}x"])
        operator_cards.append(
            {
                "label": label.replace(" present", ""),
                "count": len(present),
                "with_signal": median(present),
                "without_signal": median(absent),
                "ratio": ratio,
            }
        )

    shape_items = sorted(grouped_medians(rows, "dataset_shape"), key=lambda item: item["median_runtime_ms"], reverse=True)[:5]
    shape_rows = [[row["key"], row["count"], fmt_ms(row["median_runtime_ms"]), fmt_ms(row["max_runtime_ms"])] for row in shape_items]

    compression_items = sorted(grouped_medians(rows, "compression_type"), key=lambda item: item["median_runtime_ms"], reverse=True)
    compression_rows = [[row["key"], row["count"], fmt_ms(row["median_runtime_ms"]), fmt_ms(row["mean_runtime_ms"])] for row in compression_items]

    largest_errors = sorted(predictions, key=lambda row: f(row["abs_error_ms"]), reverse=True)[:15]
    scale10m_errors = sum(1 for row in largest_errors if int(float(row["row_count"])) >= 10_000_000)
    sort_errors = sum(1 for row in largest_errors if f(row["sort_count"]) > 0 or "sort" in row["benchmark_id"] or "sort" in row["dataset_name"])
    join_errors = sum(1 for row in largest_errors if f(row["join_count"]) > 0 or "join" in row["benchmark_id"] or "join" in row["dataset_name"])

    return {
        "row_slope": row_slope,
        "row_r2": row_r2,
        "row_multiplier": 10**row_slope,
        "input_slope": input_slope,
        "input_r2": input_r2,
        "row_scale_rows": row_scale_rows,
        "row_scale_points": row_scale_points,
        "operator_rows": operator_rows,
        "operator_cards": operator_cards,
        "shape_rows": shape_rows,
        "shape_items": shape_items,
        "compression_rows": compression_rows,
        "compression_items": compression_items,
        "scale10m_errors": scale10m_errors,
        "sort_errors": sort_errors,
        "join_errors": join_errors,
    }


def trend_cards(trends: dict[str, Any]) -> str:
    cards = [
        (
            "Row scaling",
            f"{trends['row_multiplier']:.2f}x",
            "runtime growth per 10x rows",
            f"growth slope {trends['row_slope']:.2f} | variance explained {trends['row_r2'] * 100:.0f}%",
        ),
        (
            "Input size",
            f"{trends['input_r2'] * 100:.0f}%",
            "log-runtime explained by bytes",
            "keep bytes separate from row count",
        ),
        (
            "Error tail",
            f"{trends['scale10m_errors']}/15",
            "largest misses are 10M cases",
            f"{trends['sort_errors']} sort-linked | {trends['join_errors']} join-linked",
        ),
        (
            "Planner read",
            "tail terms",
            "next model target",
            "very-large scans, full sort, joins",
        ),
    ]
    return '<div class="trend-cards">' + "".join(
        f"""
        <article class="trend-card">
          <p>{esc(label)}</p>
          <strong>{esc(value)}</strong>
          <span>{esc(detail)}</span>
          <em>{esc(note)}</em>
        </article>
        """
        for label, value, detail, note in cards
    ) + "</div>"


def svg_trend_runtime(trends: dict[str, Any]) -> str:
    width, height = 820, 350
    left, right, top, bottom = 72, 38, 44, 66
    plot_w = width - left - right
    plot_h = height - top - bottom
    points = trends["row_scale_points"]
    xs = [math.log10(point["row_count"]) for point in points]
    ys = [math.log10(max(point["median_runtime_ms"], 0.001)) for point in points]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)

    def x(point: dict[str, Any]) -> float:
        return scale(math.log10(point["row_count"]), x_min, x_max, left, left + plot_w)

    def y(point: dict[str, Any]) -> float:
        return scale(math.log10(max(point["median_runtime_ms"], 0.001)), y_min, y_max, top + plot_h, top)

    polyline = " ".join(f"{x(point):.1f},{y(point):.1f}" for point in points)
    area = f"{left},{top + plot_h} {polyline} {left + plot_w},{top + plot_h}"
    labels = "".join(
        f'<text x="{x(point):.1f}" y="{height - 30}" class="axis" text-anchor="middle">{esc(point["label"])}</text>'
        for point in points
    )
    dots = "".join(
        f"""
        <g>
          <circle cx="{x(point):.1f}" cy="{y(point):.1f}" r="6.5" fill="{BLUE}" stroke="#0F172A" stroke-width="3"/>
          <text x="{x(point):.1f}" y="{y(point) - 14:.1f}" class="trend-point" text-anchor="middle">{esc(fmt_ms(point["median_runtime_ms"]))}</text>
          <title>{esc(point["label"])} rows: {esc(fmt_ms(point["median_runtime_ms"]))} median, {esc(fmt_rows_per_second(point["throughput"]))}</title>
        </g>
        """
        for point in points
    )
    return f"""
    <svg class="trend-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Row-scale runtime trend">
      <defs>
        <linearGradient id="trendArea" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stop-color="{BLUE}" stop-opacity="0.32"/>
          <stop offset="100%" stop-color="{BLUE}" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      {chart_grid(width, height, left, right, top, bottom)}
      <polygon points="{area}" fill="url(#trendArea)"/>
      <polyline points="{polyline}" fill="none" stroke="{BLUE}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
      {dots}
      {labels}
      <text x="{left}" y="24" class="axis-title">Median runtime climbs smoothly until 10M, then tail operators dominate</text>
      <text x="{left + plot_w / 2:.1f}" y="{height - 8}" class="axis" text-anchor="middle">Row scale, log axis</text>
      <text x="24" y="{top + plot_h / 2:.1f}" class="axis" text-anchor="middle" transform="rotate(-90 24 {top + plot_h / 2:.1f})">Runtime, log axis</text>
    </svg>
    """


def operator_ratio_bars(trends: dict[str, Any]) -> str:
    cards = trends["operator_cards"]
    max_ratio = max(max(item["ratio"], 1) for item in cards)
    rows = []
    colors = [BLUE, GREEN, AMBER, PURPLE]
    for idx, item in enumerate(cards):
        width = 100 * item["ratio"] / max_ratio if max_ratio else 0
        rows.append(
            f"""
            <article class="operator-row">
              <div>
                <strong>{esc(item["label"])}</strong>
                <span>{item["count"]} measured rows | with {fmt_ms(item["with_signal"])} vs without {fmt_ms(item["without_signal"])}</span>
              </div>
              <div class="ratio-track" aria-label="{esc(item['label'])} median ratio">
                <i style="width:{width:.1f}%; background:{colors[idx % len(colors)]};"></i>
              </div>
              <b>{item["ratio"]:.2f}x</b>
            </article>
            """
        )
    return '<div class="operator-bars">' + "".join(rows) + "</div>"


def trend_chips(items: list[dict[str, Any]], value_key: str = "median_runtime_ms") -> str:
    max_value = max(item[value_key] for item in items) if items else 1
    chips = []
    for item in items:
        width = 100 * item[value_key] / max_value if max_value else 0
        chips.append(
            f"""
            <article class="trend-chip">
              <div>
                <strong>{esc(item["key"])}</strong>
                <span>{item["count"]} rows | max {fmt_ms(item["max_runtime_ms"])}</span>
              </div>
              <p>{fmt_ms(item[value_key])}</p>
              <i style="width:{width:.1f}%"></i>
            </article>
            """
        )
    return '<div class="trend-chip-list">' + "".join(chips) + "</div>"


def compression_chips(items: list[dict[str, Any]]) -> str:
    max_value = max(item["median_runtime_ms"] for item in items) if items else 1
    chips = []
    for item in items:
        width = 100 * item["median_runtime_ms"] / max_value if max_value else 0
        chips.append(
            f"""
            <article class="compression-chip">
              <strong>{esc(item["key"])}</strong>
              <span>{item["count"]} rows</span>
              <p>{fmt_ms(item["median_runtime_ms"])} median</p>
              <i style="width:{width:.1f}%"></i>
            </article>
            """
        )
    return '<div class="compression-chips">' + "".join(chips) + "</div>"


def trend_panel(trends: dict[str, Any]) -> str:
    return f"""
    {trend_cards(trends)}
    <div class="trend-hero-grid">
      <div class="trend-visual">
        <div class="trend-section-head">
          <h3>Row-Scale Growth Curve</h3>
          <p>Runtime is sub-linear through 1M rows, then very-large cases expose the missing tail terms.</p>
        </div>
        {svg_trend_runtime(trends)}
      </div>
      <aside class="trend-callout">
        <p>Data science read</p>
        <strong>Rows are the backbone, but not the whole model.</strong>
        <span>Row count has the cleanest global trend. Input bytes, shape, and operator flags explain where the trend bends: wide numeric scans, string-heavy files, join fact tables, and full sort cases.</span>
        <ul>
          <li><b>{trends["scale10m_errors"]}/15</b> largest errors are 10M rows.</li>
          <li><b>{trends["sort_errors"]}</b> top misses include sort signals.</li>
          <li><b>{trends["join_errors"]}</b> top misses include join signals.</li>
        </ul>
      </aside>
    </div>
    <div class="trend-grid polished">
      <div class="trend-block">
        <div class="trend-section-head">
          <h3>Operator Median Lift</h3>
          <p>Median ratio compared with benchmarks where the signal is absent.</p>
        </div>
        {operator_ratio_bars(trends)}
      </div>
      <div class="trend-block">
        <div class="trend-section-head">
          <h3>Dataset Shape Pressure</h3>
          <p>Top shapes by median runtime. The max column keeps the tail risk visible.</p>
        </div>
        {trend_chips(trends["shape_items"])}
      </div>
      <div class="trend-block span-2">
        <div class="trend-section-head">
          <h3>Compression Signal</h3>
          <p>Compression is weaker than rows and bytes, but it still changes the local runtime profile.</p>
        </div>
        {compression_chips(trends["compression_items"])}
      </div>
    </div>
    """


def table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{esc(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def panel(number: str, title: str, body: str) -> str:
    return f"""
    <section class="panel">
      <div class="panel-head">
        <span>{esc(number)}</span>
        <h2>{esc(title)}</h2>
      </div>
      {body}
    </section>
    """


def extract_infra() -> str:
    if not LEARNER_HTML.exists():
        return ""
    text = LEARNER_HTML.read_text()
    if "</main>" not in text:
        return ""
    infra = text.split("</main>", 1)[1].rsplit("</body>", 1)[0]
    return infra.replace(
        "// Fix for Keynote: ensure active slide accepts pointer events",
        "// Keynote export compatibility: active slides accept pointer events",
    )


def format_runtime(value: Any) -> str:
    return fmt_ms(float(value))


def top_by(rows: list[dict[str, str]], key: str, limit: int = 10, reverse: bool = True) -> list[dict[str, str]]:
    return sorted(rows, key=lambda row: float(row.get(key) or 0), reverse=reverse)[:limit]


def section_block(section_id: str, eyebrow: str, title: str, intro: str, body: str, wide: bool = True) -> str:
    return f"""
    <section id="{esc(section_id)}" class="review-section {'wide-section' if wide else ''}">
      <div class="section-title">
        <p>{esc(eyebrow)}</p>
        <h2>{esc(title)}</h2>
        <span>{esc(intro)}</span>
      </div>
      {body}
    </section>
    """


def mini_cards(cards: list[tuple[str, str, str]]) -> str:
    return '<div class="mini-cards">' + "".join(
        f"""
        <article>
          <p>{esc(label)}</p>
          <strong>{esc(value)}</strong>
          <span>{esc(note)}</span>
        </article>
        """
        for label, value, note in cards
    ) + "</div>"


def narrative_table(headers: list[str], rows: list[list[Any]]) -> str:
    return f'<div class="table-wrap review-table">{table(headers, rows)}</div>'


def raw_details(title: str, body: str, note: str = "") -> str:
    return f"""
    <section class="raw-details">
      <div class="raw-details-head">
        <span>{esc(title)}</span>
        <em>{esc(note or "Supporting rows")}</em>
      </div>
      <div class="raw-details-body">{body}</div>
    </section>
    """


def interpretation_cards(cards: list[tuple[str, str]]) -> str:
    label_map = {
        "What was measured": "Measured",
        "What we learned": "Result",
        "Why it matters": "Planner note",
        "Interpretation": "Interpretation",
        "Use in review": "Review note",
    }
    rows = "".join(
        f"""
        <p><strong>{esc(label_map.get(label, label))}.</strong> {esc(text)}</p>
        """
        for label, text in cards
    )
    return f'<div class="editorial-note">{rows}</div>'


def chart_guides(guides: list[tuple[str, str, str]]) -> str:
    return ""


def research_notes(notes: list[tuple[str, str, str]]) -> str:
    return '<div class="research-notes-grid">' + "".join(
        f"""
        <article class="research-note">
          <p>Observation</p>
          <h3>{esc(observation)}</h3>
          <strong>Likely reason</strong>
          <span>{esc(reason)}</span>
          <strong>Planner implication</strong>
          <span>{esc(implication)}</span>
        </article>
        """
        for observation, reason, implication in notes
    ) + "</div>"


def insight_cards(cards: list[tuple[str, str, str, str]]) -> str:
    return '<div class="insight-grid">' + "".join(
        f"""
        <article class="insight-card">
          <p>{esc(label)}</p>
          <h3>{esc(headline)}</h3>
          <span>{esc(detail)}</span>
          <strong>{esc(impact)}</strong>
        </article>
        """
        for label, headline, detail, impact in cards
    ) + "</div>"


def file_cards() -> str:
    groups = [
        (
            "Shareable HTML dashboards",
            [
                ("dashboard_v2.html", "Full final review canvas with all benchmark, model, prediction, and file-share sections."),
                ("odyssey-datafusion-final-benchmark-dashboard.html", "Detailed benchmark dashboard built from combined local analysis outputs."),
                ("odyssey-datafusion-completed-tasks-explainer.html", "Implementation record and review explainer."),
            ],
        ),
        (
            "Final reports",
            [
                ("datafusion-local-benchmark-final-analysis.md", "Team-share analysis for local runs."),
                ("feature_importance_report.md", "Feature ranking and planner coefficient answers."),
                ("cost_model_report.md", "Ridge model accuracy and coefficient interpretation."),
                ("prediction_accuracy_report.md", "Prediction metrics and largest misses."),
            ],
        ),
        (
            "Combined metric files",
            [
                ("dashboard_results_with_supplemental.csv", "All dashboard-level measured rows, including supplemental and 10M runs."),
                ("dashboard_trend_analysis.csv", "Growth slopes, variance-explained scores, and 10M residual checks."),
                ("dashboard_scalability.csv", "10M vs 1M ratios."),
                ("combined_comparable_benchmarks.csv", "Small, medium, large comparable benchmark growth."),
                ("combined_matrix_coverage.csv", "Matrix coverage by scale."),
            ],
        ),
        (
            "Cost model files",
            [
                ("cost_model_training_dataset.csv", "Model-ready target/features for every successful benchmark row."),
                ("cost_model_predictions.csv", "Actual vs predicted runtime for every benchmark row."),
                ("planner_coefficients_v1.json", "First explainable planner coefficient artifact."),
                ("prediction_scatter_log.svg / linear.svg", "Prediction plots for model review."),
            ],
        ),
    ]
    return '<div class="file-grid">' + "".join(
        f"""
        <article class="file-card">
          <h3>{esc(title)}</h3>
          <ul>{''.join(f'<li><code>{esc(name)}</code><span>{esc(note)}</span></li>' for name, note in files)}</ul>
        </article>
        """
        for title, files in groups
    ) + "</div>"


def svg_review_line(title: str, rows: list[dict[str, str]], value_key: str, label_key: str = "run_label") -> str:
    width, height = 920, 320
    left, right, top, bottom = 72, 30, 34, 58
    plot_w = width - left - right
    plot_h = height - top - bottom
    values = [float(row[value_key]) for row in rows]
    y_min, y_max = min(values), max(values)
    if y_min == y_max:
        y_max += 1

    def x(idx: int) -> float:
        return left + idx * (plot_w / max(len(rows) - 1, 1))

    def y(value: float) -> float:
        return top + plot_h - ((value - y_min) / (y_max - y_min) * plot_h)

    points = " ".join(f"{x(idx):.1f},{y(float(row[value_key])):.1f}" for idx, row in enumerate(rows))
    dots = "".join(
        f'<circle cx="{x(idx):.1f}" cy="{y(float(row[value_key])):.1f}" r="6" fill="#2563EB"><title>{esc(row[label_key])}: {format_runtime(row[value_key])}</title></circle>'
        for idx, row in enumerate(rows)
    )
    labels = "".join(
        f'<text x="{x(idx):.1f}" y="{height - 22}" class="axis" text-anchor="middle">{esc(row[label_key])}</text>'
        for idx, row in enumerate(rows)
    )
    return f"""
    <svg class="review-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
      {chart_grid(width, height, left, right, top, bottom)}
      <polyline points="{points}" fill="none" stroke="#2563EB" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
      {dots}
      {labels}
      <text x="{left}" y="22" class="axis-title">{esc(title)}</text>
    </svg>
    """


def svg_horizontal_bars(title: str, rows: list[dict[str, Any]], label_key: str, value_key: str, suffix: str = "", value_formatter: Any = None) -> str:
    width = 920
    left, right, top, row_h = 250, 42, 42, 32
    height = top + row_h * len(rows) + 36
    plot_w = width - left - right
    max_value = max(float(row[value_key]) for row in rows) if rows else 1
    bars = []
    for idx, row in enumerate(rows):
        value = float(row[value_key])
        y = top + idx * row_h
        bar_w = plot_w * value / max_value if max_value else 0
        color = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2"][idx % 6]
        bars.append(f'<text x="{left - 12}" y="{y + 17}" class="bar-label" text-anchor="end">{esc(row[label_key])}</text>')
        bars.append(f'<rect x="{left}" y="{y}" width="{bar_w:.1f}" height="20" rx="7" fill="{color}"/>')
        value_label = value_formatter(value) if value_formatter else f"{float(value):.2f}{esc(suffix)}"
        bars.append(f'<text x="{left + bar_w + 8}" y="{y + 16}" class="bar-value">{esc(value_label)}</text>')
    return f"""
    <svg class="review-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
      <text x="{left}" y="24" class="axis-title">{esc(title)}</text>
      {''.join(bars)}
    </svg>
    """


def row_label_to_count(label: str) -> int:
    return {"1K": 1_000, "10K": 10_000, "100K": 100_000, "1M": 1_000_000, "10M": 10_000_000}.get(label, 0)


def runtime_driver_rows(rows: list[dict[str, str]], metrics: list[tuple[str, str]], target_key: str) -> list[dict[str, Any]]:
    valid_rows = [row for row in rows if row.get(target_key) not in ("", None)]
    output = []
    for key, label in metrics:
        xs = []
        ys = []
        for row in valid_rows:
            if row.get(key) in ("", None):
                continue
            value = float(row[key])
            xs.append(math.log10(max(value, 0.001)) if value > 0 else 0.0)
            ys.append(math.log10(max(float(row[target_key]), 0.001)))
        corr = pearson(xs, ys)
        output.append({"feature": label, "correlation": corr, "abs_correlation": abs(corr)})
    return sorted(output, key=lambda row: row["abs_correlation"], reverse=True)


def runtime_driver_chart(rows: list[dict[str, Any]], interpretations: dict[str, str]) -> str:
    chart_rows = rows[:8]
    chart = svg_horizontal_bars("Top runtime drivers", chart_rows, "feature", "abs_correlation", "")
    notes = "".join(
        f"""
        <article class="driver-note">
          <strong>{esc(row["feature"])}</strong>
          <span>{esc(interpretations.get(row["feature"], "Changes the runtime estimate and belongs in the planner input set."))}</span>
          <code>r={float(row["correlation"]):.3f}</code>
        </article>
        """
        for row in chart_rows
    )
    return chart + f'<div class="driver-notes">{notes}</div>'


def svg_operator_scaling(rows: list[dict[str, str]]) -> str:
    wanted = [
        ("scan_full", "Scan", "#2563EB"),
        ("filter_numeric", "Filter", "#059669"),
        ("groupby_count", "Group By", "#D97706"),
        ("join_fact_dim", "Join", "#7C3AED"),
        ("sort_full", "Sort", "#DC2626"),
    ]
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["benchmark_id"]].append(row)
    series = []
    for benchmark_id, label, color in wanted:
        points = sorted(
            [row for row in grouped.get(benchmark_id, []) if row_label_to_count(row["row_count_label"])],
            key=lambda row: row_label_to_count(row["row_count_label"]),
        )
        if points:
            series.append((label, color, points))
    width, height = 920, 430
    left, right, top, bottom = 82, 32, 40, 78
    plot_w = width - left - right
    plot_h = height - top - bottom
    all_counts = [row_label_to_count(row["row_count_label"]) for _, _, points in series for row in points]
    all_values = [float(row["median_ms"]) for _, _, points in series for row in points]
    x_min, x_max = min(math.log10(value) for value in all_counts), max(math.log10(value) for value in all_counts)
    y_min, y_max = min(math.log10(max(value, 0.001)) for value in all_values), max(math.log10(max(value, 0.001)) for value in all_values)

    def x(count: int) -> float:
        return scale(math.log10(count), x_min, x_max, left, left + plot_w)

    def y(value: float) -> float:
        return scale(math.log10(max(value, 0.001)), y_min, y_max, top + plot_h, top)

    lines = []
    legend = []
    annotations = []
    for label, color, points in series:
        coords = " ".join(f"{x(row_label_to_count(row['row_count_label'])):.1f},{y(float(row['median_ms'])):.1f}" for row in points)
        dots = "".join(
            f'<circle cx="{x(row_label_to_count(row["row_count_label"])):.1f}" cy="{y(float(row["median_ms"])):.1f}" r="4.5" fill="{color}"><title>{esc(label)} {esc(row["row_count_label"])}: {fmt_ms(float(row["median_ms"]))}</title></circle>'
            for row in points
        )
        lines.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>{dots}')
        legend.append(f'<span><i style="background:{color}"></i>{esc(label)}</span>')
        last = points[-1]
        if label in {"Sort", "Group By", "Join"}:
            annotations.append(f'<text x="{x(row_label_to_count(last["row_count_label"])) + 8:.1f}" y="{y(float(last["median_ms"])) - 6:.1f}" class="axis">{esc(label)} diverges at {esc(last["row_count_label"])}</text>')
    labels = "".join(
        f'<text x="{x(count):.1f}" y="{height - 34}" class="axis" text-anchor="middle">{esc(label_rows(count))}</text>'
        for count in sorted(set(all_counts))
    )
    return f"""
    <div class="scaling-chart-block">
      <svg class="review-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Operator scaling comparison">
        {chart_grid(width, height, left, right, top, bottom)}
        {''.join(lines)}
        {''.join(annotations)}
        {labels}
        <text x="{left}" y="24" class="axis-title">Operator scaling comparison, log scale</text>
        <text x="{left + plot_w / 2:.1f}" y="{height - 12}" class="axis" text-anchor="middle">Rows</text>
        <text x="24" y="{top + plot_h / 2:.1f}" class="axis" text-anchor="middle" transform="rotate(-90 24 {top + plot_h / 2:.1f})">Median runtime, log scale (ms)</text>
      </svg>
      <div class="chart-legend">{''.join(legend)}</div>
    </div>
    """


def benchmark_journey(points: list[dict[str, Any]]) -> str:
    stages = []
    previous = None
    for point in points:
        growth = "baseline" if previous is None else f"{point['median_runtime_ms'] / max(previous, 0.001):.2f}x from previous stage"
        if point["row_count"] >= 10_000_000:
            note = "Very-large rows expose tail behaviour that the first planner model still misses."
        elif point["row_count"] >= 1_000_000:
            note = "Large local files make width, sort, join, and row-group effects measurable."
        elif point["row_count"] >= 100_000:
            note = "Medium scale starts separating operator families from simple scans."
        else:
            note = "Small rows check correctness and coverage."
        stages.append(
            f"""
            <article>
              <p>{esc(label_rows(point["row_count"]))}</p>
              <strong>{fmt_ms(point["median_runtime_ms"])}</strong>
              <span>{esc(growth)}</span>
              <em>{esc(note)}</em>
            </article>
            """
        )
        previous = point["median_runtime_ms"]
    return '<div class="journey-timeline">' + "".join(stages) + "</div>"


def svg_prediction_scatter(predictions: list[dict[str, str]]) -> str:
    width, height = 920, 470
    left, right, top, bottom = 86, 34, 42, 82
    plot_w = width - left - right
    plot_h = height - top - bottom
    values = []
    for row in predictions:
        actual = math.log10(max(float(row["actual_runtime_ms"]), 0.001))
        predicted = math.log10(max(float(row["predicted_runtime_ms"]), 0.001))
        values.append((actual, predicted, row))
    axis_min = min(min(v[0], v[1]) for v in values)
    axis_max = max(max(v[0], v[1]) for v in values)
    top_errors = {id(row) for row in sorted(predictions, key=lambda row: float(row["abs_error_ms"]), reverse=True)[:10]}

    def x(value: float) -> float:
        return scale(value, axis_min, axis_max, left, left + plot_w)

    def y(value: float) -> float:
        return scale(value, axis_min, axis_max, top + plot_h, top)

    circles = []
    for actual, predicted, row in values:
        is_error = id(row) in top_errors
        color = "#DC2626" if is_error else "#0891B2"
        opacity = "0.95" if is_error else "0.24"
        radius = "5.2" if is_error else "2.7"
        title = f"{row['benchmark_id']} / {row['dataset_name']} | actual {fmt_ms(float(row['actual_runtime_ms']))}, predicted {fmt_ms(float(row['predicted_runtime_ms']))}"
        circles.append(f'<circle cx="{x(actual):.1f}" cy="{y(predicted):.1f}" r="{radius}" fill="{color}" opacity="{opacity}"><title>{esc(title)}</title></circle>')
    return f"""
    <svg class="review-chart" viewBox="0 0 {width} {height}" role="img" aria-label="Predicted runtime versus actual runtime">
      {chart_grid(width, height, left, right, top, bottom)}
      <line x1="{x(axis_min):.1f}" y1="{y(axis_min):.1f}" x2="{x(axis_max):.1f}" y2="{y(axis_max):.1f}" stroke="#111827" stroke-width="2.4" stroke-dasharray="9 8"/>
      {''.join(circles)}
      <text x="{left}" y="25" class="axis-title">Predicted vs actual runtime</text>
      <text x="{left + plot_w / 2:.1f}" y="{height - 28}" class="axis" text-anchor="middle">Actual runtime, log scale (ms)</text>
      <text x="24" y="{top + plot_h / 2:.1f}" class="axis" text-anchor="middle" transform="rotate(-90 24 {top + plot_h / 2:.1f})">Predicted runtime, log scale (ms)</text>
      <text x="{left + plot_w - 172:.1f}" y="{top + 22}" class="axis">dashed line = perfect prediction</text>
    </svg>
    """


def representative_rows(rows: list[dict[str, str]], benchmark_ids: list[str]) -> list[dict[str, str]]:
    selected = []
    for benchmark_id in benchmark_ids:
        matches = [row for row in rows if row["benchmark_id"] == benchmark_id]
        if matches:
            selected.append(sorted(matches, key=lambda row: float(row["median_runtime_ms"]), reverse=True)[0])
    return selected


def contribution_value(row: dict[str, str], coeffs: dict[str, Any], key: str) -> float:
    transforms = set(coeffs["feature_transforms"]["log1p"])
    raw = float(row[key])
    value = math.log1p(raw) if key in transforms else raw
    stat = coeffs["numeric_standardization"][key]
    stddev = stat["stddev"] or 1
    return ((value - stat["mean"]) / stddev) * coeffs["standardized_coefficients"].get(key, 0.0)


def planner_cost_waterfalls(rows: list[dict[str, str]], coeffs: dict[str, Any]) -> str:
    cards = []
    for row in rows:
        groups = [
            ("Base", coeffs["standardized_coefficients"].get("intercept", coeffs.get("intercept", 0.0))),
            ("Rows", contribution_value(row, coeffs, "row_count")),
            ("Input", contribution_value(row, coeffs, "parquet_size_bytes")),
            ("Width", contribution_value(row, coeffs, "column_count")),
            ("Filter", contribution_value(row, coeffs, "filter_count")),
            ("Sort", contribution_value(row, coeffs, "sort_count")),
            ("Aggregate", contribution_value(row, coeffs, "aggregation_count")),
            ("Join", contribution_value(row, coeffs, "join_count")),
            ("Plan", contribution_value(row, coeffs, "operator_depth") + contribution_value(row, coeffs, "plan_node_count") + contribution_value(row, coeffs, "row_group_count")),
        ]
        max_abs = max(abs(value) for _, value in groups) or 1
        bars = []
        for label, value in groups:
            width = 100 * abs(value) / max_abs
            klass = "positive" if value >= 0 else "negative"
            bars.append(
                f"""
                <div class="waterfall-row">
                  <span>{esc(label)}</span>
                  <div class="waterfall-track"><i class="{klass}" style="width:{width:.1f}%"></i></div>
                  <code>{value:+.2f}</code>
                </div>
                """
            )
        predicted_log = sum(value for _, value in groups)
        predicted_ms = max(math.expm1(predicted_log), 0)
        cards.append(
            f"""
            <article class="waterfall-card">
              <h3>{esc(row["benchmark_id"])}</h3>
              <p>{esc(row["dataset_name"])} | {label_rows(int(float(row["row_count"])))} | actual {fmt_ms(float(row["median_runtime_ms"]))}</p>
              {''.join(bars)}
              <strong>Estimated runtime from these terms: {fmt_ms(predicted_ms)}</strong>
            </article>
            """
        )
    return '<div class="waterfall-grid">' + "".join(cards) + "</div>"


def svg_histogram(title: str, values: list[float], bins: list[tuple[str, float, float]]) -> str:
    counts = []
    for label, low, high in bins:
        if high == float("inf"):
            count = sum(1 for value in values if value >= low)
        else:
            count = sum(1 for value in values if low <= value < high)
        counts.append({"label": label, "count": count})
    return svg_horizontal_bars(title, counts, "label", "count", "", lambda value: f"{int(value):,}")


def final_trend_cards(rows: list[dict[str, str]], limit: int = 6) -> str:
    cards = []
    for row in rows[:limit]:
        residual = row["residual_10m_pct"] if row["residual_10m_pct"] else "n/a"
        cards.append(
            f"""
            <article class="trend-card final-merge-card">
              <span>{esc(row["benchmark_label"])}</span>
              <strong>{float(row["r_squared"]) * 100:.1f}% explained</strong>
              <em>growth slope {float(row["log_log_slope"]):.2f} | {esc(row["trend_label"])}</em>
              <p>10M residual: {esc(residual)}%</p>
            </article>
            """
        )
    return '<div class="trend-grid final-merge-grid">' + "".join(cards) + "</div>"


def cost_breakdown_donut(rows: list[dict[str, str]], limit: int = 8) -> str:
    selected = rows[:limit]
    total = sum(float(row["share_pct"]) for row in selected) or 1
    radius = 76
    circumference = 2 * math.pi * radius
    offset = 0.0
    circles = []
    legend = []
    colors = ["#2563EB", "#059669", "#D97706", "#7C3AED", "#DB2777", "#0891B2", "#EA580C", "#4F46E5"]
    for idx, row in enumerate(selected):
        share = float(row["share_pct"]) / total
        dash = share * circumference
        color = colors[idx % len(colors)]
        circles.append(
            f'<circle cx="110" cy="110" r="{radius}" fill="none" stroke="{color}" stroke-width="24" stroke-dasharray="{dash:.2f} {circumference - dash:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 110 110)"/>'
        )
        offset += dash
        legend.append(f'<li><span style="background:{color}"></span><strong>{esc(row["operator_chain"])}</strong><em>{float(row["share_pct"]):.1f}%</em></li>')
    return f"""
    <div class="donut-wrap final-donut">
      <svg viewBox="0 0 220 220" class="donut" role="img" aria-label="Cost breakdown by operator chain">
        <circle cx="110" cy="110" r="{radius}" fill="none" stroke="#E5E7EB" stroke-width="24"/>
        {''.join(circles)}
        <text x="110" y="106" text-anchor="middle" class="donut-value">{len(selected)}</text>
        <text x="110" y="128" text-anchor="middle" class="donut-label">chains</text>
      </svg>
      <ul class="donut-legend">{''.join(legend)}</ul>
    </div>
    """


def distribution_range_table(rows: list[dict[str, str]], limit: int = 14) -> str:
    selected = rows[:limit]
    max_value = max(float(row["max_median_ms"]) for row in selected) if selected else 1
    table_rows = []
    for row in selected:
        min_v = float(row["min_median_ms"])
        med_v = float(row["median_ms"])
        p95_v = float(row["p95_ms"])
        max_v = float(row["max_median_ms"])
        left = min_v / max_value * 100
        width = max((max_v - min_v) / max_value * 100, 1)
        median_left = med_v / max_value * 100
        p95_left = p95_v / max_value * 100
        table_rows.append(
            [
                row["benchmark_label"],
                f'<div class="range-track"><span class="range-line" style="left:{left:.2f}%;width:{width:.2f}%"></span><span class="range-dot median" style="left:{median_left:.2f}%"></span><span class="range-dot p95" style="left:{p95_left:.2f}%"></span></div>',
                fmt_ms(med_v),
                fmt_ms(p95_v),
                fmt_ms(max_v),
                f"{float(row['median_cv']):.3f}",
            ]
        )
    head = "".join(f"<th>{esc(header)}</th>" for header in ["Operation", "Min-Max Range", "Median", "95th percentile", "Max", "Variation ratio"])
    body = "".join("<tr>" + "".join(f"<td>{cell if str(cell).startswith('<div') else esc(cell)}</td>" for cell in row) + "</tr>" for row in table_rows)
    return f'<div class="table-wrap review-table"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    pos = (len(ordered) - 1) * pct
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def pearson(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 2 or len(xs) != len(ys):
        return 0.0
    x_mean = mean(xs)
    y_mean = mean(ys)
    num = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    den_x = math.sqrt(sum((x - x_mean) ** 2 for x in xs))
    den_y = math.sqrt(sum((y - y_mean) ** 2 for y in ys))
    if den_x == 0 or den_y == 0:
        return 0.0
    return num / (den_x * den_y)


def metric_summary_table(rows: list[dict[str, str]], metrics: list[tuple[str, str]]) -> str:
    table_rows = []
    for key, label in metrics:
        values = [float(row[key]) for row in rows if row.get(key) not in ("", None)]
        table_rows.append(
            [
                label,
                fmt_int(len(values)),
                f"{min(values):,.2f}" if values else "0",
                f"{percentile(values, 0.25):,.2f}",
                f"{median(values):,.2f}",
                f"{percentile(values, 0.75):,.2f}",
                f"{percentile(values, 0.95):,.2f}",
                f"{max(values):,.2f}" if values else "0",
            ]
        )
    return narrative_table(["Metric", "Rows", "Min", "25th percentile", "Median", "75th percentile", "95th percentile", "Max"], table_rows)


def correlation_heatmap(rows: list[dict[str, str]], metrics: list[tuple[str, str]], target_key: str, target_label: str) -> str:
    correlations = []
    ys = [math.log10(max(float(row[target_key]), 0.001)) for row in rows if row.get(target_key) not in ("", None)]
    valid_rows = [row for row in rows if row.get(target_key) not in ("", None)]
    for key, label in metrics:
        xs = [math.log10(max(float(row[key]), 0.001)) if float(row[key]) > 0 else 0.0 for row in valid_rows if row.get(key) not in ("", None)]
        aligned_ys = [ys[idx] for idx, row in enumerate(valid_rows) if row.get(key) not in ("", None)]
        corr = pearson(xs, aligned_ys)
        correlations.append({"feature": label, "correlation": corr, "abs_correlation": abs(corr)})
    correlations.sort(key=lambda row: row["abs_correlation"], reverse=True)
    rows_html = []
    for row in correlations:
        value = float(row["correlation"])
        strength = abs(value)
        width = strength * 100
        color = "#2563EB" if value >= 0 else "#DC2626"
        rows_html.append(
            f"""
            <tr>
              <td>{esc(row["feature"])}</td>
              <td><div class="corr-track"><span style="width:{width:.1f}%;background:{color}"></span></div></td>
              <td><code>{value:.3f}</code></td>
              <td>{esc(target_label)}</td>
            </tr>
            """
        )
    return f"""
    <div class="table-wrap review-table corr-table">
      <table>
        <thead><tr><th>Feature</th><th>Absolute strength</th><th>Correlation</th><th>Target</th></tr></thead>
        <tbody>{''.join(rows_html)}</tbody>
      </table>
    </div>
    """


def runtime_efficiency_by_group(rows: list[dict[str, str]], group_key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row[group_key]].append(row)
    output = []
    for key, items in grouped.items():
        runtimes = [float(row["median_runtime_ms"]) for row in items]
        row_counts = [float(row["row_count"]) for row in items]
        bytes_values = [float(row["parquet_size_bytes"]) for row in items]
        output.append(
            {
                "key": key,
                "count": len(items),
                "median_runtime_ms": median(runtimes),
                "p95_runtime_ms": percentile(runtimes, 0.95),
                "ms_per_million_rows": median([runtime / max(row_count / 1_000_000, 0.001) for runtime, row_count in zip(runtimes, row_counts)]),
                "ms_per_mib": median([runtime / max(byte_count / 1024**2, 0.001) for runtime, byte_count in zip(runtimes, bytes_values)]),
            }
        )
    return sorted(output, key=lambda row: row["median_runtime_ms"], reverse=True)


def runtime_efficiency_table(rows: list[dict[str, Any]], title_key: str = "Segment") -> str:
    return narrative_table(
        [title_key, "Rows", "Median", "95th percentile", "ms / 1M rows", "ms / MiB"],
        [[row["key"], row["count"], fmt_ms(row["median_runtime_ms"]), fmt_ms(row["p95_runtime_ms"]), f"{row['ms_per_million_rows']:.2f}", f"{row['ms_per_mib']:.2f}"] for row in rows],
    )


def signed_error_histogram(predictions: list[dict[str, str]]) -> str:
    values = [float(row["signed_error_ms"]) for row in predictions]
    bins = [
        {"label": "< -1s", "count": sum(1 for value in values if value < -1000)},
        {"label": "-1s to -200ms", "count": sum(1 for value in values if -1000 <= value < -200)},
        {"label": "-200 to -50ms", "count": sum(1 for value in values if -200 <= value < -50)},
        {"label": "-50 to 50ms", "count": sum(1 for value in values if -50 <= value < 50)},
        {"label": "50 to 200ms", "count": sum(1 for value in values if 50 <= value < 200)},
        {"label": "200ms to 1s", "count": sum(1 for value in values if 200 <= value < 1000)},
        {"label": "> 1s", "count": sum(1 for value in values if value >= 1000)},
    ]
    return svg_horizontal_bars("Signed prediction error distribution", bins, "label", "count", "")


def prediction_error_by_group(predictions: list[dict[str, str]], group_key: str) -> list[dict[str, Any]]:
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in predictions:
        grouped[row[group_key]].append(float(row["abs_error_ms"]))
    return sorted(
        [{"key": key, "count": len(values), "median_abs_error_ms": median(values), "p95_abs_error_ms": percentile(values, 0.95)} for key, values in grouped.items()],
        key=lambda row: row["median_abs_error_ms"],
        reverse=True,
    )


def svg_heatmap_table(title: str, rows: list[dict[str, str]], row_key: str, col_key: str, value_key: str, max_rows: int = 12) -> str:
    row_labels = []
    col_labels = []
    lookup: dict[tuple[str, str], float] = {}
    for row in rows:
        r_label = row[row_key]
        c_label = row[col_key]
        if r_label not in row_labels:
            row_labels.append(r_label)
        if c_label not in col_labels:
            col_labels.append(c_label)
        lookup[(r_label, c_label)] = float(row[value_key])
    row_labels = row_labels[:max_rows]
    max_value = max(lookup.values()) if lookup else 1
    body = []
    for r_label in row_labels:
        cells = [f"<th>{esc(r_label)}</th>"]
        for c_label in col_labels:
            value = lookup.get((r_label, c_label))
            if value is None:
                cells.append('<td class="missing">not run</td>')
            else:
                intensity = min(4, int((value / max_value) * 5))
                cells.append(f'<td class="heat heat-{intensity}"><strong>{format_runtime(value)}</strong></td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    headers = "".join(f"<th>{esc(label)}</th>" for label in col_labels)
    return f"""
    <div class="heatmap-block">
      <h3>{esc(title)}</h3>
      <div class="table-scroll">
        <table class="heatmap-table"><thead><tr><th>Metric</th>{headers}</tr></thead><tbody>{''.join(body)}</tbody></table>
      </div>
    </div>
    """


def all_dashboard_data() -> dict[str, Any]:
    analysis = read_json(ANALYSIS_SUMMARY)
    summary = read_json(DASHBOARD_SUMMARY)
    training = read_csv(TRAINING_CSV)
    predictions = read_csv(PREDICTIONS_CSV)
    features = parse_feature_importance()
    results = read_csv(DASHBOARD_RESULTS)
    trends = read_csv(DASHBOARD_TRENDS)
    scalability = read_csv(DASHBOARD_SCALABILITY)
    distribution = read_csv(DASHBOARD_DISTRIBUTION)
    operation_growth = read_csv(DASHBOARD_OPERATION_GROWTH)
    cost_breakdown = read_csv(DASHBOARD_COST_BREAKDOWN)
    final_scale_summary = read_csv(RUN_SCALE_SUMMARY)
    final_top_slowest = read_csv(COMBINED_TOP_SLOWEST)
    comparable = read_csv(COMPARABLE_BENCHMARKS)
    phase = read_csv(PHASE_SUMMARY)
    isolated = read_csv(ISOLATED_BASELINES)
    coverage = read_csv(MATRIX_COVERAGE)
    coeffs = read_json(COEFFICIENTS_JSON)
    run_summary = analysis["run_scale_summary"]
    local_pairs = sum(int(row["successful_pairs"]) for row in run_summary)
    failures = sum(int(row["failed_pairs"]) for row in run_summary)
    skips = sum(int(row["skipped_pairs"]) for row in run_summary)
    excluded = sum(int(row["excluded_incompatible_pairs"]) for row in run_summary)
    input_gib = sum(float(row["counted_input_gib"]) for row in run_summary)
    small = run_summary[0]
    large = run_summary[-1]
    sort_growth = next(row for row in comparable if row["benchmark_id"] == "sort_full" and row["scale"] == "large")
    p95_values = [float(row["p95_execution_ms"]) for row in results]
    median_values = [float(row["median_execution_ms"]) for row in results]
    return {
        "analysis": analysis,
        "summary": summary,
        "training": training,
        "predictions": predictions,
        "features": features,
        "results": results,
        "trends": trends,
        "scalability": scalability,
        "distribution": distribution,
        "operation_growth": operation_growth,
        "cost_breakdown": cost_breakdown,
        "final_scale_summary": final_scale_summary,
        "final_top_slowest": final_top_slowest,
        "comparable": comparable,
        "phase": phase,
        "isolated": isolated,
        "coverage": coverage,
        "coeffs": coeffs,
        "run_summary": run_summary,
        "kpis": {
            "local_runs": len(run_summary),
            "local_pairs": local_pairs,
            "training_rows": len(training),
            "failures": failures,
            "skips": skips,
            "excluded": excluded,
            "input_gib": input_gib,
            "median_ms": median(median_values),
            "p95_ms": median(p95_values),
            "max_ms": max(median_values),
            "median_growth": float(large["median_ratio_from_small"]),
            "p95_growth": float(large["p95_ratio_from_small"]),
            "sort_growth": float(sort_growth["median_ratio_from_small"]),
        },
    }


def build() -> str:
    data = all_dashboard_data()
    training = data["training"]
    predictions = data["predictions"]
    features = data["features"]
    results = data["results"]
    operation_growth = data["operation_growth"]
    cost_breakdown = data["cost_breakdown"]
    final_scale_summary = data["final_scale_summary"]
    final_top_slowest = data["final_top_slowest"]
    distribution = data["distribution"]
    comparable = data["comparable"]
    phase = data["phase"]
    isolated = data["isolated"]
    coverage = data["coverage"]
    run_summary = data["run_summary"]
    coeffs = data["coeffs"]
    kpis = data["kpis"]
    row_points = runtime_by_rows(training)
    trends = trend_analysis(training, predictions)
    slowest = top_slowest(training)

    scale_table = narrative_table(
        ["Run", "Row scale", "Pairs", "Datasets", "Queries", "Candidate", "Excluded", "Input", "Median", "95th percentile", "Max"],
        [
            [
                row["run_label"],
                row["row_scale"],
                fmt_int(row["successful_pairs"]),
                fmt_int(row["unique_datasets"]),
                fmt_int(row["unique_queries"]),
                fmt_int(row["candidate_pairs"]),
                fmt_int(row["excluded_incompatible_pairs"]),
                fmt_gib(row["counted_input_gib"]),
                fmt_ms(float(row["median_runtime_ms"])),
                fmt_ms(float(row["p95_runtime_ms"])),
                fmt_ms(float(row["max_runtime_ms"])),
            ]
            for row in run_summary
        ],
    )
    slowest_table = narrative_table(
        ["Rank", "Benchmark", "Dataset", "Rows", "Input", "Runtime"],
        [
            [idx, row["benchmark_id"], row["dataset_name"], label_rows(int(float(row["row_count"]))), f"{int(float(row['parquet_size_bytes'])) / 1024**2:.1f} MiB", fmt_ms(f(row["median_runtime_ms"]))]
            for idx, row in enumerate(slowest, 1)
        ],
    )
    story_table = narrative_table(
        ["Signal", "Read"],
        [
            ["Scope", f"The local benchmark pack covers {fmt_int(kpis['local_pairs'])} successful query/dataset pairs across small, medium, and large Parquet files."],
            ["Main result", f"Runtime scaling is operator-specific. Full sort grows {kpis['sort_growth']:.2f}x from small to large while the overall median grows {kpis['median_growth']:.2f}x."],
            ["Planner consequence", "A single per-row coefficient is too blunt. Odyssey uses separate terms for width, sort, filter, chain complexity, compression, row groups, and shape."],
            ["Run quality", f"The completed local runs have {kpis['failures']} runtime failures and {kpis['skips']} runtime skips. Incompatible pairs are tracked as coverage exclusions."],
            ["Next decision", "Fit the first local-disk coefficients from this pack, then repeat the same matrix on MinIO and S3."],
        ],
    )
    walkthrough = ""
    decoder = narrative_table(
        ["Term", "Plain-English meaning", "Planner use"],
        [
            ["Median", "Middle runtime after warmups.", "Best single number for typical performance."],
            ["95th percentile", "Runtime below which 95% of repeated measurements fall.", "Shows tail behavior that the median hides."],
            ["Max", "Slowest pair-level median in a group.", "Finds the largest outlier to explain."],
            ["Variation ratio", "Standard deviation divided by mean.", "Lower values mean repeated iterations were more stable."],
            ["Counted input", "Parquet bytes counted once per successful query/dataset pair.", "Workload-size proxy, not unique disk footprint."],
            ["Excluded", "Pairs filtered before execution because shape or columns did not match.", "Coverage metadata, not a runtime failure."],
            ["Growth ratio", "Large runtime divided by small runtime.", "Shows which operations need separate cost terms."],
        ],
    )
    pipeline = narrative_table(
        ["Step", "Piece", "What it does"],
        [
            [1, "`datasets_manifest.yaml`", "Defines scale, rows, columns, compression, row groups, and shapes."],
            [2, "`generate_benchmark_data.py`", "Writes controlled Parquet files and metadata."],
            [3, "`benchmark_queries.json`", "Maps the operator matrix into executable SQL templates."],
            [4, "`benchmark_runner.rs`", "Executes compatible pairs with warmups, iterations, timing, and explain plans."],
            [5, "`analyze_benchmark_results.py`", "Writes phase, primitive, baseline, pair/triplet, and slowest reports."],
            [6, "`combine_benchmark_analysis.py`", "Merges completed runs into final CSV/JSON and reports."],
        ],
    )
    methodology = narrative_table(
        ["Property", "Values"],
        [
            ["Rows", "1K smoke, 10K small, 100K medium, 1M large, focused 10M extension"],
            ["Columns", "Narrow, medium, wide, and very wide generated shapes"],
            ["Compression", "Snappy, zstd, and uncompressed local Parquet cases"],
            ["Row groups", "Variable row-group layouts captured as planner features"],
            ["Shapes", "numeric_narrow, numeric_wide, mixed, string_heavy, groupby_skew, join_fact, sort_random, sort_ordered"],
            ["Execution", "Warmups plus repeated iterations, median, 95th percentile, variation ratio, and explain plans collected"],
        ],
    )
    coverage_table = narrative_table(
        ["Run", "Completed benchmarks", "Coverage", "Matrix total", "Missing from spec"],
        [[row["run_label"], row["completed_benchmark_count"], f"{row['coverage_pct_of_matrix']}%", row["matrix_total"], row["missing_from_query_spec_count"]] for row in coverage],
    )
    phase_table = narrative_table(
        ["Run", "Phase", "Pairs", "Median", "95th percentile", "Max", "Median variation ratio"],
        [
            [row["run_label"], row["phase"], row["pair_count"], fmt_ms(float(row["median_of_median_ms"])), fmt_ms(float(row["p95_of_median_ms"])), fmt_ms(float(row["max_median_ms"])), f"{float(row['median_cv']):.3f}"]
            for row in phase[:16]
        ],
    )
    large_growth = [row for row in comparable if row["scale"] == "large"]
    growth_leaders = top_by(large_growth, "median_ratio_from_small", 10)
    growth_table = narrative_table(
        ["Benchmark", "Large median", "Growth from small", "95th percentile median", "Pairs"],
        [[row["benchmark_id"], fmt_ms(float(row["median_of_median_ms"])), fmt_ratio(row["median_ratio_from_small"]), fmt_ms(float(row["p95_of_median_ms"])), row["pair_count"]] for row in growth_leaders],
    )
    operator_large = [row for row in isolated if row["scale"] == "large"]
    operator_table = narrative_table(
        ["Operator", "Median", "95th percentile", "Max", "Slowest dataset"],
        [
            [row["operation"], fmt_ms(float(row["median_of_median_ms"])), fmt_ms(float(row["p95_of_median_ms"])), fmt_ms(float(row["max_median_ms"])), row["slowest_dataset_name"]]
            for row in top_by(operator_large, "median_of_median_ms", 10)
        ],
    )
    shape_rows = grouped_medians(training, "dataset_shape")
    shape_table = narrative_table(
        ["Shape", "Rows", "Median", "Mean", "Max"],
        [[row["key"], row["count"], fmt_ms(float(row["median_runtime_ms"])), fmt_ms(float(row["mean_runtime_ms"])), fmt_ms(float(row["max_runtime_ms"]))] for row in sorted(shape_rows, key=lambda row: row["median_runtime_ms"], reverse=True)],
    )
    compression_rows = grouped_medians(training, "compression_type")
    compression_table = narrative_table(
        ["Compression", "Rows", "Median", "Mean", "Max"],
        [[row["key"], row["count"], fmt_ms(float(row["median_runtime_ms"])), fmt_ms(float(row["mean_runtime_ms"])), fmt_ms(float(row["max_runtime_ms"]))] for row in sorted(compression_rows, key=lambda row: row["median_runtime_ms"], reverse=True)],
    )
    width_rows = sorted(training, key=lambda row: float(row["column_count"]), reverse=True)[:12]
    width_table = narrative_table(
        ["Benchmark", "Dataset", "Columns", "Rows", "Input", "Runtime"],
        [[row["benchmark_id"], row["dataset_name"], row["column_count"], label_rows(int(float(row["row_count"]))), f"{float(row['parquet_size_bytes']) / 1024**2:.1f} MiB", fmt_ms(float(row["median_runtime_ms"]))] for row in width_rows],
    )
    stable_rows = top_by(results, "coefficient_of_variation", 8, reverse=False)
    unstable_rows = top_by(results, "coefficient_of_variation", 8, reverse=True)
    stable_table = narrative_table(
        ["Benchmark", "Dataset", "Variation ratio", "Median", "95th percentile"],
        [[row["benchmark_id"], row["dataset_name"], f"{float(row['coefficient_of_variation']):.3f}", fmt_ms(float(row["median_execution_ms"])), fmt_ms(float(row["p95_execution_ms"]))] for row in stable_rows],
    )
    unstable_table = narrative_table(
        ["Benchmark", "Dataset", "Variation ratio", "Median", "95th percentile"],
        [[row["benchmark_id"], row["dataset_name"], f"{float(row['coefficient_of_variation']):.3f}", fmt_ms(float(row["median_execution_ms"])), fmt_ms(float(row["p95_execution_ms"]))] for row in unstable_rows],
    )
    coeff_table = narrative_table(
        ["Coefficient", "Value"],
        [
            ["Intercept", f"{coeffs['intercept']:.4f}"],
            ["Row cost", f"{coeffs['row_cost']:.4f}"],
            ["Input bytes cost", f"{coeffs['parquet_size_cost']:.4f}"],
            ["Column cost", f"{coeffs['column_cost']:.4f}"],
            ["Filter cost", f"{coeffs['filter_cost']:.4f}"],
            ["Aggregation cost", f"{coeffs['aggregation_cost']:.4f}"],
            ["Sort cost", f"{coeffs['sort_cost']:.4f}"],
            ["Join cost", f"{coeffs['join_cost']:.4f}"],
        ],
    )
    planner_features = narrative_table(
        ["Planner recommendation", "Why"],
        [
            ["Use row count and input bytes as base scale terms.", "They capture most runtime growth across 1K to 10M rows."],
            ["Keep width as its own term.", "Wide projection and scan cases are still under-predicted if width is only represented by rows."],
            ["Add a sort-tail guardrail.", "The largest miss is the 10M full sort, so sort needs a conservative multiplier."],
            ["Keep operator coefficients visible.", "Filter, aggregation, sort, join, depth, and plan nodes are interpretable planner knobs."],
            ["Fit storage-backend terms separately.", "The current model covers local DataFusion/Parquet only; MinIO and S3 need their own backend terms."],
        ],
    )
    worst_predictions = top_by(predictions, "abs_error_ms", 10)
    best_predictions = top_by(predictions, "abs_error_ms", 10, reverse=False)
    worst_table = narrative_table(
        ["Benchmark", "Dataset", "Actual", "Predicted", "Abs error", "Factor"],
        [[row["benchmark_id"], row["dataset_name"], fmt_ms(float(row["actual_runtime_ms"])), fmt_ms(float(row["predicted_runtime_ms"])), fmt_ms(float(row["abs_error_ms"])), f"{float(row['factor_error']):.2f}x"] for row in worst_predictions],
    )
    best_table = narrative_table(
        ["Benchmark", "Dataset", "Actual", "Predicted", "Abs error"],
        [[row["benchmark_id"], row["dataset_name"], fmt_ms(float(row["actual_runtime_ms"])), fmt_ms(float(row["predicted_runtime_ms"])), fmt_ms(float(row["abs_error_ms"]))] for row in best_predictions],
    )
    complexity_values = [float(row["operator_count"]) for row in results if row.get("operator_count")]
    growth_values = [float(row["median_ratio_from_small"]) for row in large_growth if row.get("median_ratio_from_small")]
    cv_values = [float(row["coefficient_of_variation"]) for row in results if row.get("coefficient_of_variation")]
    error_values = [float(row["abs_error_ms"]) for row in predictions]
    feature_metrics = [
        ("median_runtime_ms", "Runtime ms"),
        ("row_count", "Row count"),
        ("parquet_size_bytes", "Parquet bytes"),
        ("column_count", "Column count"),
        ("row_group_count", "Row groups"),
        ("filter_count", "Filter count"),
        ("aggregation_count", "Aggregation count"),
        ("sort_count", "Sort count"),
        ("join_count", "Join count"),
        ("operator_depth", "Operator depth"),
        ("plan_node_count", "Plan nodes"),
    ]
    correlation_metrics = [item for item in feature_metrics if item[0] != "median_runtime_ms"]
    driver_rows = runtime_driver_rows(training, correlation_metrics, "median_runtime_ms")
    driver_interpretations = {
        "Row count": "The baseline work grows with rows, but it does not explain sort and join tails on its own.",
        "Parquet bytes": "Input size captures physical read pressure and width better than rows alone.",
        "Row groups": "Row-group layout changes scan overhead enough to remain a planner feature.",
        "Column count": "Width adds decode and projection cost, especially in wide local files.",
        "Operator depth": "Complex chains are not automatically slower, but depth still marks plan shape.",
        "Plan nodes": "Plan size is a small but practical proxy for execution structure.",
        "Sort count": "Sort changes the cost class because it needs global ordering instead of plain scanning.",
        "Join count": "Join count marks the point where simple per-row costing starts to fail.",
    }
    shape_efficiency = runtime_efficiency_by_group(training, "dataset_shape")
    compression_efficiency = runtime_efficiency_by_group(training, "compression_type")
    rowgroup_efficiency = runtime_efficiency_by_group(training, "row_group_count")
    throughput_by_benchmark = []
    throughput_grouped: dict[str, list[float]] = defaultdict(list)
    for row in results:
        runtime_s = max(float(row["median_execution_ms"]) / 1000, 0.001)
        throughput_grouped[row["benchmark_id"]].append(float(row["rows"]) / runtime_s)
    for benchmark_id, values in throughput_grouped.items():
        throughput_by_benchmark.append({"benchmark": benchmark_id, "rows_per_second": median(values)})
    throughput_by_benchmark = sorted(throughput_by_benchmark, key=lambda row: row["rows_per_second"], reverse=True)[:14]
    tail_rows = []
    for row in results:
        median_ms = max(float(row["median_execution_ms"]), 0.001)
        tail_rows.append(
            {
                "benchmark_id": row["benchmark_id"],
                "dataset_name": row["dataset_name"],
                "tail_ratio": float(row["p95_execution_ms"]) / median_ms,
                "median_ms": median_ms,
                "p95_ms": float(row["p95_execution_ms"]),
            }
        )
    tail_rows = sorted(tail_rows, key=lambda row: row["tail_ratio"], reverse=True)[:12]
    planning_rows = []
    for row in results:
        median_ms = max(float(row["median_execution_ms"]), 0.001)
        planning = float(row.get("planning_ms") or 0)
        planning_rows.append(
            {
                "benchmark_id": row["benchmark_id"],
                "dataset_name": row["dataset_name"],
                "planning_ms": planning,
                "execution_ms": median_ms,
                "planning_ratio": planning / median_ms,
            }
        )
    planning_rows = sorted(planning_rows, key=lambda row: row["planning_ratio"], reverse=True)[:12]
    depth_rows = [
        {"operator_depth": row["key"], "median_runtime_ms": row["median_runtime_ms"], "count": row["count"]}
        for row in sorted(grouped_medians(training, "operator_depth"), key=lambda item: float(item["key"]))
    ]
    prediction_shape_errors = prediction_error_by_group(predictions, "dataset_shape")
    prediction_split_rows = []
    for split in sorted({row["split"] for row in predictions}):
        split_rows = [row for row in predictions if row["split"] == split]
        abs_errors = [float(row["abs_error_ms"]) for row in split_rows]
        factor_errors = [float(row["factor_error"]) for row in split_rows]
        prediction_split_rows.append([split, len(split_rows), fmt_ms(median(abs_errors)), fmt_ms(percentile(abs_errors, 0.95)), f"{median(factor_errors):.2f}x", f"{percentile(factor_errors, 0.95):.2f}x"])
    prediction_band_rows = []
    runtime_bands = [("0-10ms", 0, 10), ("10-100ms", 10, 100), ("100ms-1s", 100, 1000), ("1s-5s", 1000, 5000), ("5s+", 5000, float("inf"))]
    for label, low, high in runtime_bands:
        band = [row for row in predictions if low <= float(row["actual_runtime_ms"]) < high]
        if not band:
            continue
        abs_errors = [float(row["abs_error_ms"]) for row in band]
        prediction_band_rows.append([label, len(band), fmt_ms(median(abs_errors)), fmt_ms(percentile(abs_errors, 0.95)), fmt_ms(max(abs_errors))])
    waterfall_rows = representative_rows(training, ["scan_full", "projection_wide", "filter_numeric", "sort_full", "groupby_count", "join_fact_dim"])
    hero_cards = mini_cards(
        [
            ("Local runs", str(kpis["local_runs"]), "small, selected medium, full medium, full large"),
            ("Measured pairs", fmt_int(kpis["local_pairs"]), "successful local query/dataset pairs"),
            ("Training rows", fmt_int(kpis["training_rows"]), "model-ready rows including supplemental data"),
            ("Runtime failures / skips", f"{kpis['failures']} / {kpis['skips']}", "incompatible pairs are exclusions"),
            ("Input processed", f"{kpis['input_gib']:.2f} GiB", "counted input across successful local pairs"),
            ("Median runtime", fmt_ms(kpis["median_ms"]), "overall dashboard-result median"),
            ("95th percentile runtime", fmt_ms(kpis["p95_ms"]), "tail runtime reference"),
            ("Max runtime", fmt_ms(kpis["max_ms"]), "slowest measured median"),
            ("Median growth", f"{kpis['median_growth']:.2f}x", "small to large"),
            ("95th percentile growth", f"{kpis['p95_growth']:.2f}x", "small to large"),
            ("Full sort growth", f"{kpis['sort_growth']:.2f}x", "operator-specific growth signal"),
            ("Excluded combinations", fmt_int(kpis["excluded"]), "coverage metadata, not failures"),
        ]
    )
    story_section = section_block(
        "story",
        "Story",
        "Research summary",
        "The short version of the study before the charts.",
        story_table
        + walkthrough
        + '<div class="bottom-line"><strong>Bottom line</strong><p>The local DataFusion study supports the first planner coefficients. Storage-aware claims still need MinIO and S3 evidence.</p><p>The next step is coefficient fitting and repeatability, followed by the same matrix on MinIO and S3.</p></div>',
    )
    primer_section = section_block(
        "reader-primer",
        "Read first",
        "Context for a fresh reader",
        "This section defines the terms used in the charts, so the rest of the report can be read without prior benchmark context.",
        narrative_table(
            ["Term", "Meaning in this report"],
            [
                ["Odyssey", "The planner work this study informs. The planner requires a cost estimate before it chooses a query plan."],
                ["DataFusion", "The local SQL engine used for the measurements. It executes SQL against generated Parquet files."],
                ["Parquet", "The columnar file format used for the benchmark datasets."],
                ["Benchmark row", "One successful result for one query template on one dataset. A chart count of 416 means 416 successful query/dataset results, not 416 files."],
                ["Operator", "A recorded query-plan operation such as scan, filter, projection, sort, join, aggregation, or union."],
                ["Operator count", "How many operation types appear in the recorded query chain. A 2-operator row might combine scan + filter or scan + projection."],
                ["Runtime", "The measured execution time after warmup runs. The report mostly uses the median, which is the middle repeated measurement."],
                ["Planner coefficient", "A model term Odyssey can use before execution, for example row count, input bytes, sort count, width, compression, or row groups."],
            ],
        )
        + '<div class="editorial-note"><p><strong>Reader context.</strong> The report asks one practical question: which pre-execution features explain runtime well enough to become Odyssey planner costs?</p></div>',
    )
    why_section = section_block(
        "why",
        "Research question",
        "Question we tested",
        "We tested whether Odyssey can estimate runtime from information available before a query runs.",
        mini_cards(
            [
                ("Problem", "one cost term is too weak", "Rows matter, but rows alone cannot explain sort, width, join, and layout effects."),
                ("Evidence", "operators split apart", "The growth curves diverge as data gets larger."),
                ("Question", "which terms belong in Odyssey", "Odyssey coefficients must explain why one plan is cheaper than another."),
            ]
        ),
        wide=False,
    )
    methodology_section = section_block("methodology", "Methodology", "How the measurements were produced", "The benchmark controls the generated Parquet data, query templates, execution loop, and result aggregation so the cost-model discussion has traceable inputs.", methodology + raw_details("Build pipeline", pipeline, "Scripts and runner stages"))
    coverage_section = section_block(
        "coverage",
        "Coverage",
        "Dataset and operator coverage",
        "The harness covered the planned local benchmark matrix and recorded incompatible pairs separately from runtime failures.",
        interpretation_cards(
            [
                ("What was measured", "Local Parquet datasets from 1K to focused 10M rows, across scans, filters, projections, joins, aggregates, sorts, and unions."),
                ("What we learned", "Most gaps are shape mismatches, not failed execution. Train the cost model on valid plan/data combinations only."),
                ("Why it matters", "Odyssey gets cleaner planner features from comparable runs than from a matrix polluted by invalid query-dataset pairs."),
            ]
        )
        + svg_histogram("Query complexity coverage by operator count", complexity_values, [("1 operator", 1, 2), ("2 operators", 2, 3), ("3 operators", 3, 4), ("4+ operators", 4, float("inf"))])
        + '<div class="editorial-note"><p><strong>Complexity count.</strong> The numbers are successful benchmark rows, grouped by recorded operator-chain length. For example, 416 under "2 operators" means 416 successful query/dataset results used two operation types, such as scan + filter or scan + projection. "4+ operators" groups every chain with four or more operation types.</p></div>'
        + raw_details("Coverage and phase tables", coverage_table + phase_table, "Raw matrix coverage and phase summaries")
    )
    decoder_section = section_block("decoder", "Metric Decoder", "Metric definitions", "Terms used throughout the canvas.", decoder, wide=False)
    scale_section = section_block(
        "scale",
        "All scales",
        "Scale analysis",
        "Runtime grows by scale, but the growth rate depends heavily on operator shape.",
        svg_review_line("Median runtime by local run", run_summary, "median_runtime_ms")
        + svg_review_line("95th percentile runtime by local run", run_summary, "p95_runtime_ms")
        + svg_scatter(training, "parquet_size_bytes", "median_runtime_ms", "Runtime vs input size", "Input size, log scale (bytes)", "Runtime, log scale (ms)")
        + chart_guides(
            [
                ("Runtime by run", "The line charts compare local run bundles.", "Higher lines mean slower typical execution. The 95th-percentile line shows whether tail timings drift away from the median."),
                ("Input size vs runtime", "Dots farther right read more Parquet bytes; dots higher up took longer.", "A rising cloud points to input size as a cost driver. Spread at the same input size points to operator shape, width, or row-group layout."),
                ("Why log scale is used", "The benchmark spans tiny files and 10M-row cases.", "A linear chart would bury the small runs. Log scale keeps both ends readable."),
            ]
        )
        + svg_histogram("Growth distribution, large vs small", growth_values, [("1-2x", 1, 2), ("2-5x", 2, 5), ("5-10x", 5, 10), ("10-50x", 10, 50), ("50x+", 50, float("inf"))])
        + interpretation_cards(
            [
                ("What was measured", "Median and 95th percentile runtime across the local scale runs, plus input-size and large-vs-small growth."),
                ("What we learned", f"The overall median grows {kpis['median_growth']:.2f}x, but full sort grows {kpis['sort_growth']:.2f}x. One generic row coefficient would hide that difference."),
                ("Why it matters", "The planner relies on operator-specific terms before it can compare larger-scale plans."),
            ]
        )
        + raw_details("Scale and growth tables", growth_table + scale_table, "Canonical run-scale rows and growth leaders"),
    )
    journey_section = section_block(
        "benchmark-journey",
        "Benchmark journey",
        "From 1K rows to 10M rows",
        "The benchmark starts with coverage checks and ends where the planner model begins to show its limits.",
        benchmark_journey(trends["row_scale_points"])
        + chart_guides(
            [
                ("Rows vs runtime", "The steps show median model-ready runtime at each row scale.", "Rows explain the broad movement, but operator-specific charts explain the split."),
                ("Where the curve changes", "The 10M point brings tail-heavy operators into view.", "At that scale, sort, width, joins, and row-group layout stop looking like small modifiers."),
                ("Reading", "Read it as the benchmark path, not the final model.", "Small correctness runs help with coverage, but they cannot carry the coefficient fit alone."),
            ]
        )
        + interpretation_cards(
            [
                ("What was measured", "The median model-ready runtime at each row scale."),
                ("What we learned", "The 10M extension is where tail behavior starts to dominate the story."),
                ("Why it matters", "Fit local coefficients on the full range, including the larger tail cases."),
            ]
        ),
    )
    data_profile_section = section_block(
        "data-profile",
        "Data profile",
        "Top runtime drivers",
        "The model works best with a short list of features available before execution, rather than a spreadsheet of every column.",
        runtime_driver_chart(driver_rows, driver_interpretations)
        + interpretation_cards(
            [
                ("What was measured", "Correlation between runtime on a log scale and planner features such as rows, bytes, width, row groups, depth, and plan nodes."),
                ("What we learned", "Rows and input bytes are base terms; row groups and width explain why similar row counts still diverge."),
                ("Why it matters", "These are the fields Odyssey can estimate before execution, so they are the right candidates for planner coefficients."),
            ]
        )
        + '<div class="two-col">'
        + runtime_efficiency_table(shape_efficiency, "Dataset shape")
        + runtime_efficiency_table(compression_efficiency, "Compression")
        + "</div>"
        + raw_details("Feature distributions", metric_summary_table(training, feature_metrics) + correlation_heatmap(training, correlation_metrics, "median_runtime_ms", "log runtime") + runtime_efficiency_table(rowgroup_efficiency, "Row groups"), "Feature percentiles, correlations, and row-group efficiency"),
    )
    final_dashboard_trend_focus = [
        row
        for row in data["trends"]
        if row["benchmark_id"]
        in {
            "aggregate_avg",
            "aggregate_sum",
            "left_join_fact_dim",
            "union_distinct_baseline",
            "union_all_baseline",
            "join_fact_dim",
            "groupby_sum",
            "sort_full",
            "filter_numeric",
            "filter_boolean",
        }
    ]
    final_dashboard_growth_focus = [
        row
        for row in operation_growth
        if row["benchmark_id"]
        in {
            "scan_full",
            "filter_numeric",
            "sort_full",
            "join_fact_dim",
            "left_join_fact_dim",
            "union_all_baseline",
            "union_distinct_baseline",
            "aggregate_sum",
            "aggregate_avg",
        }
    ]
    final_dashboard_scale_table = narrative_table(
        ["Run", "Pairs", "Datasets", "Queries", "Input", "Median", "95th percentile"],
        [
            [row["run_label"], row["successful_pairs"], row["unique_datasets"], row["unique_queries"], f'{float(row["counted_input_gib"]):.3f} GiB', fmt_ms(float(row["median_runtime_ms"])), fmt_ms(float(row["p95_runtime_ms"]))]
            for row in final_scale_summary
        ],
    )
    final_dashboard_top_table = narrative_table(
        ["Run", "Benchmark", "Dataset", "Chain", "Columns", "Median", "95th percentile"],
        [
            [row["run_label"], row["benchmark_id"], row["dataset_name"], row["operator_chain"].replace("|", " -> "), row["columns"], fmt_ms(float(row["median_execution_ms"])), fmt_ms(float(row["p95_execution_ms"]))]
            for row in final_top_slowest[:10]
        ],
    )
    final_merge_section = section_block(
        "final-dashboard-merge",
        "Appendix",
        "Raw benchmark evidence",
        "The supporting tables are still available, but the main report now leads with interpretation.",
        raw_details(
            "Measured and future coverage notes",
            narrative_table(
                ["Prompt item", "Status", "How it appears here"],
                [
                    ["Growth curves", "Measured", "Rows from 1K to 10M for valid DataFusion operations where datasets exist."],
                    ["Runtime on a log scale", "Measured transform", "Uses a base-10 log scale of measured median runtime."],
                    ["Index speedup", "Renamed", "No B-tree index in DataFusion/Parquet; the dashboard uses projection, predicate, ordered-sort, and row-group evidence instead."],
                    ["JOIN comparison", "Measured", "INNER JOIN and LEFT JOIN measured. RIGHT/FULL joins remain future unless needed."],
                    ["Join algorithms", "Future work", "Physical plans can show join execs, but the harness does not force nested-loop/hash/merge choices."],
                    ["UNION vs UNION ALL", "Measured", "`union_distinct_baseline` and `union_all_baseline` are included."],
                    ["CPU/memory utilization", "Future work", "Current runner records machine/thread context, not live process telemetry."],
                    ["10M rows", "Measured subset", "Focused 10M scan/filter/group-by/sort/join/aggregate/union subset is included."],
                ],
            )
            + final_dashboard_scale_table,
            "Scope notes and run-level rows",
        )
        + final_trend_cards(final_dashboard_trend_focus)
        + svg_horizontal_bars("Merged growth slopes", final_dashboard_trend_focus[:12], "benchmark_label", "log_log_slope", "")
        + interpretation_cards(
            [
                ("Interpretation", "High variance-explained values mean row scale explains a lot of movement inside some operator families, but slope differences show that the families do not grow the same way."),
                ("Use in review", "Treat these as sanity checks for coefficient fitting, not as the planner model itself."),
            ]
        )
        + raw_details(
            "Appendix plots and tables",
            svg_heatmap_table("Merged final-dashboard operation heatmap", final_dashboard_growth_focus, "benchmark_label", "row_count_label", "median_ms", max_rows=12)
            + cost_breakdown_donut(cost_breakdown)
            + distribution_range_table(distribution)
            + final_dashboard_top_table,
            "Heatmap, cost share, distribution, and slowest rows",
        ),
    )
    operator_bar_rows = [{"operation": row["operation"], "value": float(row["median_of_median_ms"])} for row in top_by(operator_large, "median_of_median_ms", 10)]
    operator_section = section_block(
        "operator",
        "Operator evidence",
        "Operator analysis",
        "Sort, filters, joins, and wide scans have different scaling behavior.",
        svg_operator_scaling(operation_growth)
        + interpretation_cards(
            [
                ("What was measured", "Scan, filter, group-by, join, and sort curves across row scales where comparable data exists."),
                ("What we learned", "The lines split apart as the data grows. Sort and join have different cost classes from scans."),
                ("Why it matters", "Give Odyssey explicit operator coefficients instead of scaling every plan from the same row-count baseline."),
            ]
        )
        + raw_details("Operator heatmaps and rankings", svg_heatmap_table("Operator heatmap by run scale", comparable, "benchmark_id", "run_label", "median_of_median_ms")
        + svg_horizontal_bars("Relative operator cost, full large median", operator_bar_rows, "operation", "value", " ms")
        + svg_horizontal_bars("Rows processed per second by benchmark", throughput_by_benchmark, "benchmark", "rows_per_second", " rows/s")
        + svg_horizontal_bars("Median runtime by operator depth", depth_rows, "operator_depth", "median_runtime_ms", " ms")
        + operator_table, "Detailed operator tables")
        + mini_cards(
            [
                ("Observation", "sort dominates growth", f"Full sort grows {kpis['sort_growth']:.2f}x from small to large."),
                ("Evidence", "wide/filter tail", "The slowest local rows are wide projection/filter and full sort cases."),
                ("Planner impact", "dedicated terms", "Add sort, width, input bytes, and chain-complexity coefficients."),
            ]
        ),
    )
    unexpected_section = section_block(
        "unexpected-findings",
        "Unexpected findings",
        "What surprised us",
        "These results changed the planner story.",
        insight_cards(
            [
                ("Finding 1", f"Sort grew {kpis['sort_growth']:.2f}x while the median grew {kpis['median_growth']:.2f}x.", "The benchmark did not scale as one smooth curve. One operator family pulled away from the pack.", "Planner impact: give sort its own coefficient and a tail guardrail."),
                ("Finding 2", "Wide projections were often more expensive than expected.", "Column count and input bytes kept showing up in slow rows, even when the SQL looked simple.", "Planner impact: width must stay separate from row count."),
                ("Finding 3", "Row groups mattered more than a background storage detail.", "Layout changed local scan behaviour enough to show up in driver ranking and efficiency tables.", "Planner impact: row-group count belongs in the local feature set."),
                ("Finding 4", "Compression moved runtime, but less than rows and operator shape.", "Compression still matters, but it is not the main explanation for the large-runtime tail.", "Planner impact: keep compression as a modifier, not the base cost."),
            ]
        ),
    )
    researcher_notes_section = section_block(
        "researcher-notes",
        "Researcher's notes",
        "Interpretation before raw numbers",
        "The benchmark matters because it explains why the planner needs different terms. The table is only the evidence trail.",
        research_notes(
            [
                ("Sort operations dominate growth.", "Sorting requires global ordering, more memory pressure, and more data movement than a scan or filter.", "Give sort its own coefficient and avoid treating it as a small add-on to scan cost."),
                ("Rows are necessary but not sufficient.", "Row count explains the broad trend, but similarly sized datasets diverge when width, row groups, joins, and sort appear.", "Use row count as the base term, then layer operator and layout terms on top."),
                ("The first model is a starting point.", "The held-out error is low for many rows, but the largest residuals cluster around tail cases.", "Use the current model for Odyssey v1 planning direction, then fit a v2 tail model after repeat runs and object-store runs."),
                ("Local disk is only the first backend.", "These measurements isolate local DataFusion behaviour. MinIO and S3 will add request, transfer, cache, and remote-read effects.", "Do not mix local coefficients with object-store coefficients without a backend feature."),
            ]
        ),
    )
    execution_diagnostics_section = section_block(
        "execution-diagnostics",
        "Execution diagnostics",
        "Planning overhead and tail checks",
        "These plots explain why a benchmark can be slow: planning time, output size, operator count, tail spread, and local execution variation.",
        svg_scatter(results, "planning_ms", "median_execution_ms", "Planning vs execution runtime", "Planning, log scale (ms)", "Median execution, log scale (ms)")
        + svg_scatter(results, "output_rows", "median_execution_ms", "Output rows vs runtime", "Output rows, log scale", "Runtime, log scale (ms)")
        + svg_scatter(results, "operator_count", "median_execution_ms", "Operator count vs runtime", "Operator count, log scale", "Runtime, log scale (ms)")
        + chart_guides(
            [
                ("Planning vs execution", "Dots near the bottom-right spent time in planning but stayed short at execution. Dots near the top were dominated by execution.", "The split keeps planner overhead separate from data-processing cost."),
                ("Output rows vs runtime", "Higher dots took longer; dots farther right returned more rows.", "Large output alone does not explain cost. Filters, joins, sorts, and aggregation still shape the result."),
                ("Operator count vs runtime", "Operator count is the number of recorded operation types in the query chain.", "More operation types can mean more work, but counting them alone misses file size, sort pressure, joins, and width."),
            ]
        )
        + '<div class="two-col">'
        + narrative_table(["Benchmark", "Dataset", "95th percentile / median", "Median", "95th percentile"], [[row["benchmark_id"], row["dataset_name"], f"{row['tail_ratio']:.2f}x", fmt_ms(row["median_ms"]), fmt_ms(row["p95_ms"])] for row in tail_rows])
        + narrative_table(["Benchmark", "Dataset", "Planning / execution", "Planning", "Execution"], [[row["benchmark_id"], row["dataset_name"], f"{row['planning_ratio']:.2f}x", fmt_ms(row["planning_ms"]), fmt_ms(row["execution_ms"])] for row in planning_rows])
        + "</div>",
    )
    shape_section = section_block(
        "shape-storage",
        "Shape and storage",
        "Dataset shape and storage characteristics",
        "Shape, compression, row groups, and width are planner-relevant even in local Parquet runs.",
        svg_scatter(training, "column_count", "median_runtime_ms", "Column width vs runtime", "Columns, log scale", "Runtime, log scale (ms)")
        + svg_scatter(training, "row_group_count", "median_runtime_ms", "Row groups vs runtime", "Row groups, log scale", "Runtime, log scale (ms)")
        + interpretation_cards(
            [
                ("What was measured", "Column count, row groups, compression, shape, input bytes, and their runtime relationship."),
                ("What we learned", "Wide and layout-heavy datasets can bend runtime even when row count is unchanged."),
                ("Why it matters", "The planner gets better local estimates when layout and width are modeled before remote storage is added."),
            ]
        )
        + raw_details("Shape, compression, and width tables", shape_table + compression_table + width_table, "Shape medians, compression rows, and widest datasets"),
    )
    stability_section = section_block(
        "stability",
        "Stability",
        "Benchmark quality and tail behavior",
        "Variation ratio and 95th-percentile spread show whether timings are stable enough to model.",
        svg_scatter(results, "median_execution_ms", "p95_execution_ms", "95th percentile vs median runtime", "Median runtime, log scale (ms)", "95th percentile runtime, log scale (ms)")
        + svg_histogram("Run-to-run variation distribution", cv_values, [("0-0.02", 0, 0.02), ("0.02-0.05", 0.02, 0.05), ("0.05-0.10", 0.05, 0.10), ("0.10-0.20", 0.10, 0.20), ("0.20+", 0.20, float("inf"))])
        + interpretation_cards(
            [
                ("What was measured", "Run-to-run variation and 95th-percentile-to-median spread for successful local benchmark rows."),
                ("What we learned", "Most rows are stable enough to reason about, but tail rows still need attention before production planner use."),
                ("Why it matters", "Fit median and tail guardrails separately; median-only costing is too optimistic."),
            ]
        )
        + raw_details("Most and least stable rows", '<div class="two-col">' + stable_table + unstable_table + "</div>", "Variation-ranked support tables"),
    )
    cost_section = section_block(
        "cost-model",
        "Cost model",
        "Planner cost breakdown",
        "The model is easiest to review when it is shown as base cost plus contributions Odyssey can estimate before execution.",
        planner_cost_waterfalls(waterfall_rows, coeffs)
        + interpretation_cards(
            [
                ("What was measured", "Representative rows are decomposed into base, row, input, width, filter, sort, aggregation, join, and plan-shape terms."),
                ("What we learned", "The coefficient file is explainable enough to inspect. It also shows where large sort and join cases need stronger tail handling."),
                ("Why it matters", "Odyssey would make the same kind of estimate before choosing one execution path over another."),
            ]
        )
        + raw_details("Coefficient and feature-importance tables", svg_feature_bars(features) + coeff_table + planner_features, "Model coefficients and planner recommendation rows"),
    )
    prediction_section = section_block(
        "predictions",
        "Predictions",
        "Predicted vs actual runtime",
        "Predicted versus actual runtime tests whether the benchmark pack can inform Odyssey planner coefficients.",
        mini_cards(
            [
                ("Training variance explained", f"{coeffs['accuracy']['train']['r2_log'] * 100:.1f}%", "fit quality on model-training rows"),
                ("Held-out variance explained", f"{coeffs['accuracy']['test']['r2_log'] * 100:.1f}%", "fit quality on rows not used for training"),
                ("Mean absolute error", fmt_ms(coeffs["accuracy"]["test"]["mae_ms"]), "average miss on held-out rows"),
                ("Root mean squared error", fmt_ms(coeffs["accuracy"]["test"]["rmse_ms"]), "error score that penalizes large misses"),
                ("95th-percentile absolute error", fmt_ms(coeffs["accuracy"]["test"]["p95_abs_error_ms"]), "tail prediction miss"),
            ]
        )
        + svg_prediction_scatter(predictions)
        + interpretation_cards(
            [
                ("What was measured", "Predicted runtime against actual runtime for every benchmark row, with the ten largest residuals highlighted."),
                ("What we learned", "The model explains broad local trends, but the tail risk stays visible for Odyssey v1."),
                ("Why it matters", "Use it as a first planner model with conservative guardrails, then refit after repeatability and object-store runs."),
            ]
        )
        + svg_histogram("Prediction absolute-error distribution", error_values, [("0-10ms", 0, 10), ("10-50ms", 10, 50), ("50-200ms", 50, 200), ("200-1000ms", 200, 1000), ("1s+", 1000, float("inf"))])
        + raw_details("Best and worst prediction rows", '<div class="two-col">' + worst_table + best_table + "</div>", "Largest residuals and closest predictions"),
    )
    prediction_deep_section = section_block(
        "prediction-deep-dive",
        "Model diagnostics",
        "Residuals and calibration bands",
        "Signed residuals separate ordinary noise from systematic misses. Runtime bands show where the model starts to lose accuracy.",
        signed_error_histogram(predictions)
        + svg_horizontal_bars("Median absolute error by dataset shape", prediction_shape_errors, "key", "median_abs_error_ms", " ms")
        + '<div class="two-col">'
        + narrative_table(["Split", "Rows", "Median absolute error", "95th-percentile absolute error", "Median factor", "95th-percentile factor"], prediction_split_rows)
        + narrative_table(["Actual runtime band", "Rows", "Median absolute error", "95th-percentile absolute error", "Max absolute error"], prediction_band_rows)
        + "</div>",
    )
    findings_section = section_block(
        "findings",
        "Findings",
        "Top findings",
        "Only evidence-backed conclusions.",
        mini_cards(
            [
                ("1", "runtime is operator-dependent", "Median growth is 13.28x while full sort grows 112.01x."),
                ("2", "sort is a tail risk", "Full sort is the clearest near-linear growth and prediction-miss case."),
                ("3", "width matters", "Column count and Parquet bytes both remain planner-relevant."),
                ("4", "local model is a baseline", "Ridge model gives an explainable starting point before object-store terms."),
            ]
        ),
        wide=False,
    )
    implications_body = (
        '<div class="three-col">'
        + narrative_table(["Recommended planner features"], [["Rows"], ["Input bytes"], ["Column width"], ["Sort count"], ["Filter count"], ["Aggregation count"], ["Join count"], ["Operator depth"], ["Compression"], ["Row groups"], ["Dataset shape"]])
        + narrative_table(["Features to consider later"], [["MinIO backend"], ["S3 backend"], ["Network effects"], ["Remote reads"], ["Caching"], ["Cold-start effects"]])
        + narrative_table(["Limitations"], [["Local-only measurements"], ["Synthetic datasets"], ["Single engine version"], ["Single hardware profile"], ["No object-store effects yet"]])
        + "</div>"
        + '<div class="editorial-note"><p><strong>Next work.</strong> Fit the local coefficients, rerun the local suite for repeatability, then run the same benchmark matrix on MinIO and S3. After that, compare local and remote cost behavior before wiring the coefficients into the Odyssey planner.</p></div>'
    )
    implications_section = section_block("implications", "Odyssey implications", "Planner implications, limitations, next steps", "The dashboard leads to a concrete planner roadmap.", implications_body)
    html_body = f"""
    <main id="ui-content">
      <header class="hero review-hero">
        <div>
          <p class="eyebrow">Odyssey DataFusion Final Review Canvas</p>
          <h1>Odyssey DataFusion Benchmark Analysis</h1>
          <p>A local DataFusion benchmark study for Odyssey's planner. It measures how query runtime changes with rows, file size, operator mix, dataset shape, compression, and row-group layout.</p>
        </div>
      </header>
      {hero_cards}
      <div class="dashboard canvas-grid">
        {story_section}
        {primer_section}
        {why_section}
        {methodology_section}
        {coverage_section}
        {decoder_section}
        {journey_section}
        {unexpected_section}
        {scale_section}
        {data_profile_section}
        {operator_section}
        {shape_section}
        {stability_section}
        {cost_section}
        {prediction_section}
        {researcher_notes_section}
        {implications_section}
        {execution_diagnostics_section}
        {prediction_deep_section}
        {final_merge_section}
      </div>
      <p class="final-line">Planner coefficient work is ready to move from measurement into integration.</p>
    </main>
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Odyssey DataFusion Benchmark Analysis</title>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;700&display=swap');
    :root {{
      --font-scale: 1;
      --bg: #0F1117;
      --card: #171B24;
      --card-2: #1E2330;
      --border: #2A3040;
      --text: #E8ECF1;
      --muted: #8B95A5;
      --blue: {BLUE};
      --green: {GREEN};
      --amber: {AMBER};
      --red: {RED};
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background:
        radial-gradient(circle at 12% 0%, rgba(96,165,250,0.18), transparent 32%),
        radial-gradient(circle at 85% 12%, rgba(52,211,153,0.10), transparent 28%),
        var(--bg);
      color: var(--text);
      font-family: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, sans-serif;
      font-size: calc(16px * var(--font-scale));
      line-height: 1.55;
    }}
    #ui-content {{ min-height: 100vh; }}
    .hero {{ padding: 40px 32px 18px; border-bottom: 1px solid var(--border); }}
    .eyebrow {{ margin: 0 0 8px; color: var(--blue); font-size: calc(13px * var(--font-scale)); font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase; }}
    h1 {{ margin: 0; font-size: calc(48px * var(--font-scale)); line-height: 1.05; letter-spacing: -0.04em; }}
    .hero p:last-child {{ margin: 10px 0 0; color: var(--muted); font-size: calc(18px * var(--font-scale)); }}
    .dashboard {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 16px; padding: 24px 32px 32px; }}
    .panel {{ grid-column: span 6; background: linear-gradient(180deg, rgba(30,35,48,0.96), rgba(23,27,36,0.96)); border: 1px solid var(--border); border-radius: 14px; padding: 18px; box-shadow: 0 18px 44px rgba(0,0,0,0.22); }}
    .panel:nth-child(5), .panel:nth-child(6), .panel:nth-child(7) {{ grid-column: span 12; }}
    .panel:nth-child(5) {{
      background:
        linear-gradient(135deg, rgba(96,165,250,0.16), transparent 34%),
        linear-gradient(180deg, rgba(30,35,48,0.98), rgba(15,23,42,0.98));
      border-color: rgba(96,165,250,0.24);
    }}
    .panel-head {{ display: flex; align-items: baseline; gap: 12px; margin-bottom: 14px; }}
    .panel-head span {{ font-family: 'IBM Plex Mono', monospace; color: var(--green); font-size: calc(13px * var(--font-scale)); font-weight: 700; }}
    h2 {{ margin: 0; font-size: calc(22px * var(--font-scale)); line-height: 1.2; }}
    svg {{ width: 100%; height: auto; display: block; }}
    .axis, .axis-title, .axis-note, .axis-tick, .bar-label {{ font-family: 'IBM Plex Sans', sans-serif; fill: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .axis-title {{ fill: var(--text); font-weight: 700; }}
    .axis-note {{ font-size: calc(11px * var(--font-scale)); }}
    .axis-tick {{ font-size: calc(11px * var(--font-scale)); font-weight: 700; }}
    .bar-label {{ fill: var(--text); font-weight: 600; }}
    .table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 10px; }}
    table {{ width: 100%; border-collapse: collapse; }}
    th, td {{ padding: 11px 12px; border-bottom: 1px solid var(--border); text-align: left; font-size: calc(14px * var(--font-scale)); }}
    th {{ color: var(--muted); text-transform: uppercase; letter-spacing: 0.08em; font-size: calc(12px * var(--font-scale)); background: rgba(255,255,255,0.03); }}
    td {{ color: var(--text); }}
    tr:last-child td {{ border-bottom: 0; }}
    td:nth-child(1), td:nth-child(4), td:nth-child(5), td:nth-child(6) {{ font-family: 'IBM Plex Mono', monospace; }}
    h3 {{ margin: 0 0 10px; font-size: calc(16px * var(--font-scale)); letter-spacing: -0.01em; }}
    .trend-cards {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 16px; }}
    .trend-card {{
      position: relative;
      overflow: hidden;
      min-height: 146px;
      border: 1px solid rgba(148,163,184,0.20);
      border-radius: 18px;
      padding: 16px;
      background:
        radial-gradient(circle at 100% 0%, rgba(96,165,250,0.24), transparent 38%),
        rgba(15,23,42,0.74);
    }}
    .trend-card::after {{
      content: "";
      position: absolute;
      inset: auto 14px 12px 14px;
      height: 3px;
      border-radius: 999px;
      background: linear-gradient(90deg, var(--blue), var(--green));
      opacity: 0.72;
    }}
    .trend-card p {{ margin: 0 0 10px; color: var(--muted); font-size: calc(11px * var(--font-scale)); font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase; }}
    .trend-card strong {{ display: block; margin-bottom: 8px; color: var(--text); font-family: 'IBM Plex Mono', monospace; font-size: calc(34px * var(--font-scale)); line-height: 1; letter-spacing: -0.04em; }}
    .trend-card span {{ display: block; color: #CBD5E1; font-size: calc(13px * var(--font-scale)); font-weight: 600; }}
    .trend-card em {{ display: block; margin-top: 8px; color: var(--muted); font-size: calc(12px * var(--font-scale)); font-style: normal; }}
    .trend-hero-grid {{ display: grid; grid-template-columns: minmax(0, 2.1fr) minmax(280px, 0.9fr); gap: 14px; margin-bottom: 14px; }}
    .trend-visual, .trend-callout, .trend-block {{
      border: 1px solid rgba(148,163,184,0.18);
      border-radius: 18px;
      background: rgba(2,6,23,0.34);
      box-shadow: inset 0 1px 0 rgba(255,255,255,0.04);
    }}
    .trend-visual {{ padding: 16px 16px 8px; }}
    .trend-section-head {{ display: flex; justify-content: space-between; gap: 18px; align-items: flex-start; margin-bottom: 10px; }}
    .trend-section-head h3 {{ margin: 0; font-size: calc(18px * var(--font-scale)); }}
    .trend-section-head p {{ max-width: 520px; margin: 0; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .trend-chart {{ filter: drop-shadow(0 18px 24px rgba(0,0,0,0.22)); }}
    .trend-point {{ fill: #E2E8F0; font-family: 'IBM Plex Mono', monospace; font-size: calc(12px * var(--font-scale)); font-weight: 700; }}
    .trend-callout {{ padding: 18px; display: flex; flex-direction: column; justify-content: center; }}
    .trend-callout p {{ margin: 0 0 10px; color: var(--green); font-size: calc(12px * var(--font-scale)); font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase; }}
    .trend-callout strong {{ display: block; margin-bottom: 10px; font-size: calc(24px * var(--font-scale)); line-height: 1.12; letter-spacing: -0.04em; }}
    .trend-callout span {{ color: #CBD5E1; font-size: calc(14px * var(--font-scale)); }}
    .trend-callout ul {{ display: grid; gap: 8px; margin: 16px 0 0; padding: 0; list-style: none; }}
    .trend-callout li {{ padding: 10px 12px; border-radius: 12px; background: rgba(255,255,255,0.045); color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .trend-callout b {{ color: var(--text); font-family: 'IBM Plex Mono', monospace; }}
    .trend-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }}
    .trend-grid.polished {{ align-items: stretch; }}
    .trend-block {{ padding: 16px; }}
    .trend-block.span-2 {{ grid-column: span 2; }}
    .operator-bars {{ display: grid; gap: 10px; }}
    .operator-row {{ display: grid; grid-template-columns: minmax(180px, 0.9fr) minmax(180px, 1.4fr) 62px; gap: 12px; align-items: center; padding: 12px; border-radius: 14px; background: rgba(255,255,255,0.04); }}
    .operator-row strong {{ display: block; color: var(--text); font-size: calc(14px * var(--font-scale)); }}
    .operator-row span {{ display: block; color: var(--muted); font-size: calc(12px * var(--font-scale)); }}
    .operator-row b {{ color: var(--text); font-family: 'IBM Plex Mono', monospace; text-align: right; }}
    .ratio-track {{ height: 11px; border-radius: 999px; background: rgba(148,163,184,0.17); overflow: hidden; }}
    .ratio-track i {{ display: block; height: 100%; border-radius: inherit; box-shadow: 0 0 18px rgba(96,165,250,0.28); }}
    .trend-chip-list {{ display: grid; gap: 10px; }}
    .trend-chip, .compression-chip {{ position: relative; overflow: hidden; border-radius: 14px; background: rgba(255,255,255,0.04); border: 1px solid rgba(148,163,184,0.12); }}
    .trend-chip {{ display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; padding: 13px 14px 16px; }}
    .trend-chip strong, .compression-chip strong {{ display: block; color: var(--text); font-size: calc(14px * var(--font-scale)); }}
    .trend-chip span, .compression-chip span {{ display: block; color: var(--muted); font-size: calc(12px * var(--font-scale)); }}
    .trend-chip p, .compression-chip p {{ margin: 0; color: var(--text); font-family: 'IBM Plex Mono', monospace; font-weight: 700; }}
    .trend-chip i, .compression-chip i {{ position: absolute; left: 0; bottom: 0; height: 3px; border-radius: 999px; background: linear-gradient(90deg, var(--amber), var(--red)); }}
    .compression-chips {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }}
    .compression-chip {{ min-height: 112px; padding: 14px 14px 18px; }}
    .final-line {{ margin: 0; padding: 0 32px 40px; color: var(--text); font-size: calc(20px * var(--font-scale)); font-weight: 700; }}
    @media (max-width: 980px) {{
      .dashboard {{ grid-template-columns: 1fr; padding: 20px; }}
      .panel, .panel:nth-child(5), .panel:nth-child(6), .panel:nth-child(7) {{ grid-column: span 1; }}
      .trend-cards, .trend-grid, .trend-hero-grid, .compression-chips {{ grid-template-columns: 1fr; }}
      .trend-block.span-2 {{ grid-column: span 1; }}
      .trend-section-head {{ display: block; }}
      .operator-row {{ grid-template-columns: 1fr; }}
      .hero {{ padding: 32px 20px 16px; }}
      .final-line {{ padding: 0 20px 32px; }}
    }}
    :root {{
      --bg: #F7F3EA;
      --paper: #FFFDF8;
      --paper-2: #F8FAFC;
      --ink: #172033;
      --muted: #64748B;
      --line: #E2E8F0;
      --blue: #2563EB;
      --green: #059669;
      --amber: #D97706;
      --red: #DC2626;
      --shadow: 0 12px 34px rgba(30, 41, 59, 0.08);
    }}
    body {{
      background:
        radial-gradient(circle at 12% -10%, rgba(37,99,235,0.08), transparent 28%),
        linear-gradient(180deg, #FFFDF8 0%, var(--bg) 68%, #F3F4F6 100%);
      color: var(--ink);
    }}
    .review-hero {{
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 28px;
      align-items: end;
      padding: 48px 42px 24px;
      border-bottom: 1px solid rgba(100,116,139,0.18);
    }}
    .review-hero h1 {{
      max-width: 980px;
      color: var(--ink);
      font-size: clamp(40px, 5vw, 68px);
      letter-spacing: -0.055em;
    }}
    .review-hero p:last-child {{
      max-width: 900px;
      color: var(--muted);
      font-size: calc(20px * var(--font-scale));
    }}
    .eyebrow {{ color: var(--blue); }}
    code {{
      padding: 2px 6px;
      border-radius: 7px;
      background: #EEF2FF;
      color: #3730A3;
      font-family: 'IBM Plex Mono', monospace;
      font-size: 0.92em;
    }}
    .mini-cards {{
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 14px;
      padding: 22px 42px 8px;
    }}
    .mini-cards article {{
      min-height: 138px;
      padding: 18px;
      border: 1px solid rgba(100,116,139,0.16);
      border-radius: 18px;
      background: var(--paper);
      box-shadow: var(--shadow);
    }}
    .mini-cards p {{
      margin: 0 0 9px;
      color: var(--muted);
      font-size: calc(11px * var(--font-scale));
      font-weight: 800;
      letter-spacing: 0.12em;
      text-transform: uppercase;
    }}
    .mini-cards strong {{
      display: block;
      margin-bottom: 8px;
      color: var(--ink);
      font-family: 'IBM Plex Mono', monospace;
      font-size: clamp(26px, 3vw, 42px);
      line-height: 1;
      letter-spacing: -0.05em;
    }}
    .mini-cards span {{ color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .dashboard.canvas-grid {{
      display: block;
      padding: 28px 42px 42px;
    }}
    .review-section {{
      margin: 0 0 28px;
      padding: 26px;
      border: 1px solid rgba(100,116,139,0.16);
      border-radius: 22px;
      background: rgba(255,253,248,0.98);
      box-shadow: var(--shadow);
      scroll-margin-top: 90px;
    }}
    .review-section:nth-child(odd) {{
      background: rgba(255,253,248,0.98);
    }}
    .section-title {{
      display: grid;
      grid-template-columns: 190px minmax(0, 1fr);
      gap: 10px 28px;
      margin-bottom: 22px;
      align-items: baseline;
    }}
    .section-title p {{
      grid-row: span 2;
      margin: 0;
      color: var(--blue);
      font-size: calc(12px * var(--font-scale));
      font-weight: 900;
      letter-spacing: 0.16em;
      text-transform: uppercase;
    }}
    .section-title h2 {{
      margin: 0;
      color: var(--ink);
      font-size: clamp(28px, 3vw, 46px);
      letter-spacing: -0.05em;
    }}
    .section-title span {{
      max-width: 900px;
      color: var(--muted);
      font-size: calc(16px * var(--font-scale));
    }}
    .panel, .trend-visual, .trend-callout, .trend-block {{
      background: var(--paper);
      color: var(--ink);
      border-color: var(--line);
      box-shadow: var(--shadow);
    }}
    svg.review-chart, .review-section svg {{
      margin: 12px 0;
      border: 1px solid rgba(100,116,139,0.14);
      border-radius: 16px;
      background: #FFFFFF;
    }}
    .axis, .axis-title, .axis-note, .axis-tick, .bar-label {{ fill: var(--muted); }}
    .axis-title, .bar-label {{ fill: var(--ink); }}
    .bar-value {{ fill: var(--ink); font-family: 'IBM Plex Mono', monospace; font-size: calc(13px * var(--font-scale)); }}
    .review-table {{ margin: 14px 0; }}
    .table-wrap {{ border-color: var(--line); background: #FFFFFF; }}
    table {{ background: #FFFFFF; }}
    th, td {{ border-color: var(--line); color: var(--ink); }}
    th {{ background: #F8FAFC; color: var(--muted); }}
    td {{ color: var(--ink); }}
    .table-scroll {{ overflow-x: auto; }}
    .heatmap-table th:first-child {{ min-width: 210px; }}
    .heatmap-table td, .heatmap-table th {{ padding: 12px; border: 1px solid var(--line); }}
    .heatmap-table td strong {{ display: block; font-family: 'IBM Plex Mono', monospace; }}
    .heat-0 {{ background: #F8FAFC; }}
    .heat-1 {{ background: #DBEAFE; }}
    .heat-2 {{ background: #BFDBFE; }}
    .heat-3 {{ background: #93C5FD; }}
    .heat-4 {{ background: #60A5FA; color: #0F172A; }}
    .missing {{ color: #94A3B8; background: #F8FAFC; }}
    .bottom-line {{
      margin-top: 18px;
      padding: 20px;
      border-left: 5px solid var(--blue);
      border-radius: 16px;
      background: #F8FAFC;
    }}
    .bottom-line strong {{ display: block; margin-bottom: 8px; color: var(--ink); font-size: calc(20px * var(--font-scale)); }}
    .bottom-line p {{ margin: 8px 0 0; color: var(--muted); }}
    .two-col, .three-col {{
      display: grid;
      gap: 16px;
      align-items: start;
    }}
    .two-col {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .three-col {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
    .file-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
    }}
    .file-card {{
      padding: 20px;
      border: 1px solid var(--line);
      border-radius: 18px;
      background: #FFFFFF;
      box-shadow: 0 10px 28px rgba(15,23,42,0.05);
    }}
    .file-card h3 {{ margin: 0 0 14px; color: var(--ink); font-size: calc(19px * var(--font-scale)); }}
    .file-card ul {{ display: grid; gap: 12px; margin: 0; padding: 0; list-style: none; }}
    .file-card li span {{ display: block; margin-top: 5px; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .raw-details {{
      margin: 18px 0;
      border: 1px solid var(--line);
      border-radius: 16px;
      background: #FFFFFF;
      overflow: hidden;
    }}
    .raw-details-head {{
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: center;
      padding: 16px 18px;
      color: var(--ink);
      font-weight: 800;
    }}
    .raw-details-head em {{ color: var(--muted); font-style: normal; font-weight: 500; }}
    .raw-details-body {{ padding: 0 18px 18px; }}
    .editorial-note {{
      margin: 18px 0;
      padding: 18px 20px;
      border: 1px solid rgba(37,99,235,0.14);
      border-left: 4px solid var(--blue);
      border-radius: 18px;
      background: linear-gradient(135deg, rgba(37,99,235,0.06), rgba(255,255,255,0.86));
      box-shadow: 0 12px 36px rgba(15,23,42,0.05);
    }}
    .editorial-note p {{
      margin: 0;
      color: var(--muted);
      font-size: calc(15px * var(--font-scale));
      line-height: 1.62;
    }}
    .editorial-note p + p {{ margin-top: 10px; }}
    .editorial-note strong {{ color: var(--ink); }}
    .insight-grid, .research-notes-grid, .driver-notes, .journey-timeline, .waterfall-grid {{
      display: grid;
      gap: 16px;
      margin: 18px 0;
    }}
    .insight-card, .research-note, .driver-note, .journey-timeline article, .waterfall-card {{
      border: 1px solid var(--line);
      border-radius: 22px;
      background: #FFFFFF;
      box-shadow: 0 14px 42px rgba(15,23,42,0.06);
    }}
    .insight-card p, .research-note p, .journey-timeline p {{
      margin: 0 0 10px;
      color: var(--blue);
      font-size: calc(12px * var(--font-scale));
      font-weight: 900;
      letter-spacing: 0.14em;
      text-transform: uppercase;
    }}
    .insight-card span, .research-note span, .driver-note span, .journey-timeline em {{
      color: var(--muted);
      font-size: calc(14px * var(--font-scale));
      line-height: 1.55;
    }}
    .insight-grid {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
    .insight-card {{ padding: 20px; }}
    .insight-card h3 {{ margin: 0 0 10px; font-size: calc(20px * var(--font-scale)); }}
    .insight-card strong {{ display: block; margin-top: 14px; color: var(--ink); }}
    .research-notes-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .research-note {{ padding: 22px; }}
    .research-note h3 {{ margin: 0 0 16px; font-size: calc(22px * var(--font-scale)); }}
    .research-note strong {{ display: block; margin: 14px 0 6px; color: var(--ink); }}
    .journey-timeline {{
      grid-template-columns: repeat(5, minmax(0, 1fr));
      position: relative;
    }}
    .journey-timeline article {{ position: relative; padding: 20px; }}
    .journey-timeline article::before {{
      content: "";
      position: absolute;
      top: 30px;
      left: -8px;
      width: 16px;
      height: 16px;
      border-radius: 999px;
      background: var(--blue);
      box-shadow: 0 0 0 6px #DBEAFE;
    }}
    .journey-timeline article:first-child::before {{ display: none; }}
    .journey-timeline strong {{ display: block; color: var(--ink); font-family: 'IBM Plex Mono', monospace; font-size: calc(28px * var(--font-scale)); }}
    .journey-timeline span {{ display: block; margin: 8px 0; color: var(--ink); font-weight: 700; }}
    .driver-notes {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .driver-note {{ display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 14px; padding: 16px; }}
    .driver-note strong {{ color: var(--ink); }}
    .driver-note span {{ grid-column: 1 / -1; }}
    .driver-note code {{ color: var(--blue); font-family: 'IBM Plex Mono', monospace; font-weight: 800; }}
    .chart-legend {{ display: flex; flex-wrap: wrap; gap: 10px 16px; margin: -4px 0 16px; }}
    .chart-legend span {{ display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-weight: 700; }}
    .chart-legend i {{ width: 11px; height: 11px; border-radius: 999px; }}
    .waterfall-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .waterfall-card {{ padding: 18px; }}
    .waterfall-card h3 {{ margin: 0 0 4px; }}
    .waterfall-card p {{ margin: 0 0 14px; color: var(--muted); }}
    .waterfall-card strong {{ display: block; margin-top: 12px; color: var(--ink); }}
    .waterfall-row {{
      display: grid;
      grid-template-columns: 92px minmax(0, 1fr) 58px;
      gap: 10px;
      align-items: center;
      margin: 8px 0;
    }}
    .waterfall-row span {{ color: var(--muted); font-size: calc(13px * var(--font-scale)); font-weight: 700; }}
    .waterfall-row code {{ color: var(--ink); font-family: 'IBM Plex Mono', monospace; font-weight: 800; text-align: right; }}
    .waterfall-track {{ height: 12px; border-radius: 999px; background: #E2E8F0; overflow: hidden; }}
    .waterfall-track i {{ display: block; height: 100%; border-radius: inherit; }}
    .waterfall-track i.positive {{ background: #2563EB; }}
    .waterfall-track i.negative {{ background: #DC2626; }}
    .final-merge-grid {{
      grid-template-columns: repeat(3, minmax(0, 1fr));
      margin: 16px 0;
    }}
    .final-merge-card {{
      background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
      border-color: var(--line);
      box-shadow: 0 14px 40px rgba(15,23,42,0.06);
    }}
    .final-merge-card span,
    .final-merge-card p,
    .final-merge-card em {{ color: var(--muted); }}
    .final-merge-card strong {{ color: var(--ink); }}
    .donut-wrap {{
      display: grid;
      grid-template-columns: 240px minmax(0, 1fr);
      gap: 24px;
      align-items: center;
      margin: 16px 0;
      padding: 18px;
      border: 1px solid var(--line);
      border-radius: 22px;
      background: #FFFFFF;
    }}
    .donut {{ width: 220px; height: 220px; }}
    .donut-value {{ fill: var(--ink); font-family: 'IBM Plex Mono', monospace; font-weight: 900; font-size: calc(34px * var(--font-scale)); }}
    .donut-label {{ fill: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .donut-legend {{ display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }}
    .donut-legend li {{ display: grid; grid-template-columns: 12px minmax(0, 1fr) auto; gap: 10px; align-items: center; color: var(--ink); }}
    .donut-legend li span {{ width: 10px; height: 10px; border-radius: 999px; }}
    .donut-legend em {{ color: var(--muted); font-style: normal; }}
    .range-track {{
      position: relative;
      height: 16px;
      min-width: 260px;
      border-radius: 999px;
      background: #E2E8F0;
    }}
    .range-line {{
      position: absolute;
      top: 6px;
      height: 4px;
      border-radius: 999px;
      background: #94A3B8;
    }}
    .range-dot {{
      position: absolute;
      top: 2px;
      width: 12px;
      height: 12px;
      border: 2px solid #FFFFFF;
      border-radius: 999px;
      transform: translateX(-50%);
    }}
    .range-dot.median {{ background: var(--blue); }}
    .range-dot.p95 {{ background: var(--amber); }}
    .corr-table code {{
      color: var(--ink);
      font-family: 'IBM Plex Mono', monospace;
      font-weight: 800;
    }}
    .corr-track {{
      position: relative;
      height: 12px;
      min-width: 180px;
      overflow: hidden;
      border-radius: 999px;
      background: #E2E8F0;
    }}
    .corr-track span {{
      display: block;
      height: 100%;
      border-radius: inherit;
      box-shadow: 0 0 18px rgba(37,99,235,0.20);
    }}
    .review-section h3 {{
      margin: 18px 0 10px;
      color: var(--ink);
      font-size: calc(20px * var(--font-scale));
      letter-spacing: -0.02em;
    }}
    .review-section .table-wrap + .review-chart,
    .review-section .review-chart + .table-wrap,
    .review-section .heatmap-block + .donut-wrap {{
      margin-top: 20px;
    }}
    .code-wrapper {{ margin-top: 14px; }}
    .code-block {{
      margin: 0;
      padding: 16px;
      overflow-x: auto;
      border-radius: 16px;
      background: #101828;
      color: #E5E7EB;
      font-family: 'IBM Plex Mono', monospace;
      font-size: calc(13px * var(--font-scale));
    }}
    .final-line {{
      color: var(--ink);
      padding: 0 42px 48px;
    }}
    @media (max-width: 1100px) {{
      .review-hero, .section-title {{ grid-template-columns: 1fr; }}
      .mini-cards, .file-grid, .two-col, .three-col, .final-merge-grid, .donut-wrap, .insight-grid, .research-notes-grid, .driver-notes, .journey-timeline, .waterfall-grid {{ grid-template-columns: 1fr; }}
      .mini-cards, .dashboard.canvas-grid, .final-line {{ margin-left: 0; margin-right: 0; padding-left: 20px; padding-right: 20px; }}
      .review-hero {{ padding-left: 20px; padding-right: 20px; }}
    }}
    @page {{
      size: A4;
      margin: 14mm 12mm;
    }}
    @media print {{
      * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
      html, body {{
        width: auto !important;
        max-width: none !important;
        margin: 0 !important;
        background: #FFFFFF !important;
        color: #111827 !important;
        font-size: 11pt !important;
        line-height: 1.45 !important;
      }}
      body::before {{ display: none !important; }}
      a {{ color: #111827 !important; text-decoration: none !important; }}
      .review-hero {{
        display: block !important;
        min-height: auto !important;
        padding: 0 0 10mm !important;
        border-bottom: 2px solid #CBD5E1 !important;
        background: #FFFFFF !important;
        break-after: page;
      }}
      .review-hero h1 {{
        max-width: none !important;
        color: #111827 !important;
        font-size: 28pt !important;
        line-height: 1.05 !important;
      }}
      .review-hero p {{ max-width: none !important; color: #475569 !important; font-size: 12pt !important; }}
      .mini-cards {{
        display: grid !important;
        grid-template-columns: repeat(3, 1fr) !important;
        gap: 4mm !important;
        margin: 0 0 8mm !important;
        padding: 0 !important;
        break-after: page;
      }}
      .mini-cards article,
      .editorial-note,
      .insight-card,
      .research-note,
      .driver-note,
      .journey-timeline article,
      .waterfall-card,
      .file-card {{
        background: #FFFFFF !important;
        box-shadow: none !important;
        border: 1px solid #CBD5E1 !important;
        break-inside: avoid !important;
      }}
      .mini-cards strong {{ font-size: 18pt !important; }}
      .dashboard.canvas-grid {{
        display: block !important;
        margin: 0 !important;
        padding: 0 !important;
      }}
      .review-section {{
        margin: 0 0 9mm !important;
        padding: 0 0 7mm !important;
        border: 0 !important;
        border-bottom: 1px solid #E2E8F0 !important;
        border-radius: 0 !important;
        background: #FFFFFF !important;
        box-shadow: none !important;
        page-break-inside: auto !important;
        break-inside: auto !important;
      }}
      .review-section:nth-child(odd) {{ background: #FFFFFF !important; }}
      .review-section:nth-of-type(n+2) {{ break-before: page; }}
      .section-title {{
        display: block !important;
        margin-bottom: 5mm !important;
        break-after: avoid !important;
      }}
      .section-title p {{
        margin: 0 0 2mm !important;
        color: #2563EB !important;
        font-size: 8pt !important;
        letter-spacing: 0.12em !important;
      }}
      .section-title h2 {{
        margin: 0 0 2mm !important;
        color: #111827 !important;
        font-size: 20pt !important;
        line-height: 1.15 !important;
      }}
      .section-title span {{
        display: block !important;
        max-width: none !important;
        color: #475569 !important;
        font-size: 10.5pt !important;
      }}
      .insight-grid, .research-notes-grid, .driver-notes, .waterfall-grid {{
        grid-template-columns: repeat(2, 1fr) !important;
        gap: 4mm !important;
      }}
      .journey-timeline {{
        grid-template-columns: repeat(5, 1fr) !important;
        gap: 3mm !important;
      }}
      .two-col, .three-col, .file-grid, .final-merge-grid {{
        grid-template-columns: 1fr !important;
      }}
      svg.review-chart, .review-section svg {{
        width: 100% !important;
        max-height: 170mm !important;
        margin: 4mm 0 !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 8px !important;
        background: #FFFFFF !important;
        break-inside: avoid !important;
      }}
      .table-wrap, .table-scroll {{
        overflow: visible !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 6px !important;
        break-inside: auto !important;
      }}
      table {{
        width: 100% !important;
        table-layout: fixed !important;
        border-collapse: collapse !important;
        font-size: 8pt !important;
      }}
      th, td {{
        padding: 4px 5px !important;
        border: 1px solid #E2E8F0 !important;
        color: #111827 !important;
        word-break: break-word !important;
      }}
      th {{
        background: #F8FAFC !important;
        color: #334155 !important;
      }}
      tr, img, svg, .bottom-line, .raw-details-head {{ break-inside: avoid !important; }}
      .raw-details {{
        margin: 5mm 0 !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 8px !important;
        box-shadow: none !important;
        break-inside: avoid !important;
      }}
      .raw-details-head {{
        padding: 4mm !important;
        color: #111827 !important;
      }}
      .raw-details-body {{ display: none !important; }}
      .code-wrapper {{ display: none !important; }}
      .final-line {{
        padding: 0 !important;
        color: #111827 !important;
        font-size: 13pt !important;
      }}
    }}
  </style>
</head>
<body>
{html_body}
</body>
</html>
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
