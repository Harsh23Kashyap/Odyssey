#!/usr/bin/env python3.11
"""Build the focused Odyssey planner dashboard v2."""

from __future__ import annotations

import csv
import html
import math
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
TRAINING_CSV = ROOT / "docs/output/reports/cost_model_training_dataset.csv"
PREDICTIONS_CSV = ROOT / "docs/output/reports/cost_model_predictions.csv"
FEATURE_REPORT = ROOT / "docs/output/reports/feature_importance_report.md"
LEARNER_HTML = ROOT / "docs/output/html/ui-docs-odyssey-learner.html"
OUT = ROOT / "docs/output/html/dashboard_v2.html"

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
    width, height = 760, 390
    left, right, top, bottom = 78, 28, 36, 70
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

    diagonal = ""
    if x_key == "actual_runtime_ms" and y_key == "predicted_runtime_ms":
        lo = max(min(x_min, y_min), min(x_min, y_min))
        hi = min(max(x_max, y_max), max(x_max, y_max))
        diagonal = f'<line x1="{x(lo):.1f}" y1="{y(lo):.1f}" x2="{x(hi):.1f}" y2="{y(hi):.1f}" stroke="#CBD5E1" stroke-width="2" stroke-dasharray="8 8"/>'

    return f"""
    <svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
      {chart_grid(width, height, left, right, top, bottom)}
      {diagonal}
      {''.join(circles)}
      <text x="{left}" y="22" class="axis-title">{esc(title)}</text>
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
      <text x="{left}" y="22" class="axis-title">Permutation R2 drop</text>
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

    row_scale_rows = [
        [
            label_rows(point["row_count"]),
            point["count"],
            fmt_ms(point["median_runtime_ms"]),
            fmt_rows_per_second(point["row_count"] / (point["median_runtime_ms"] / 1000)),
        ]
        for point in row_points
    ]

    operator_rows = []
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

    shape_rows = [
        [row["key"], row["count"], fmt_ms(row["median_runtime_ms"]), fmt_ms(row["max_runtime_ms"])]
        for row in sorted(grouped_medians(rows, "dataset_shape"), key=lambda item: item["median_runtime_ms"], reverse=True)[:5]
    ]

    compression_rows = [
        [row["key"], row["count"], fmt_ms(row["median_runtime_ms"]), fmt_ms(row["mean_runtime_ms"])]
        for row in sorted(grouped_medians(rows, "compression_type"), key=lambda item: item["median_runtime_ms"], reverse=True)
    ]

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
        "operator_rows": operator_rows,
        "shape_rows": shape_rows,
        "compression_rows": compression_rows,
        "scale10m_errors": scale10m_errors,
        "sort_errors": sort_errors,
        "join_errors": join_errors,
    }


def trend_cards(trends: dict[str, Any]) -> str:
    cards = [
        (
            "Row scaling",
            f"{trends['row_multiplier']:.2f}x",
            f"Median runtime increases by about {trends['row_multiplier']:.2f}x for every 10x increase in rows. Log-log slope {trends['row_slope']:.2f}, R2 {trends['row_r2']:.2f}.",
        ),
        (
            "Input size",
            f"{trends['input_r2'] * 100:.0f}%",
            f"Input bytes explain {trends['input_r2'] * 100:.0f}% of log-runtime alone. Bytes and row count should stay separate planner signals.",
        ),
        (
            "Error tail",
            f"{trends['scale10m_errors']}/15",
            f"The largest prediction misses cluster on 10M-row cases; {trends['sort_errors']} include sort signals and {trends['join_errors']} include join signals.",
        ),
        (
            "Planner read",
            "v2 target",
            "Keep the current explainable model, then add explicit tail terms for very-large scans, full sort, and join-heavy shapes.",
        ),
    ]
    return '<div class="trend-cards">' + "".join(
        f"""
        <article class="trend-card">
          <p>{esc(label)}</p>
          <strong>{esc(value)}</strong>
          <span>{esc(detail)}</span>
        </article>
        """
        for label, value, detail in cards
    ) + "</div>"


def trend_panel(trends: dict[str, Any]) -> str:
    return f"""
    {trend_cards(trends)}
    <div class="trend-grid">
      <div>
        <h3>Row-Scale Trend</h3>
        {table(["Rows", "Benchmarks", "Median Runtime", "Median Throughput"], trends["row_scale_rows"])}
      </div>
      <div>
        <h3>Operator Trend</h3>
        {table(["Signal", "Rows", "With Signal", "Without Signal", "Median Ratio"], trends["operator_rows"])}
      </div>
      <div>
        <h3>Dataset Shape Trend</h3>
        {table(["Shape", "Rows", "Median Runtime", "Max Runtime"], trends["shape_rows"])}
      </div>
      <div>
        <h3>Compression Trend</h3>
        {table(["Compression", "Rows", "Median Runtime", "Mean Runtime"], trends["compression_rows"])}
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
    return text.split("</main>", 1)[1].rsplit("</body>", 1)[0]


def build() -> str:
    training = read_csv(TRAINING_CSV)
    predictions = read_csv(PREDICTIONS_CSV)
    features = parse_feature_importance()
    row_points = runtime_by_rows(training)
    trends = trend_analysis(training, predictions)
    slowest = top_slowest(training)
    slowest_table = table(
        ["Rank", "Benchmark", "Dataset", "Rows", "Input", "Runtime"],
        [
            [idx, row["benchmark_id"], row["dataset_name"], label_rows(int(float(row["row_count"]))), f"{int(float(row['parquet_size_bytes'])) / 1024**2:.1f} MiB", fmt_ms(f(row["median_runtime_ms"]))]
            for idx, row in enumerate(slowest, 1)
        ],
    )
    recs = table(
        ["Planner recommendation", "Why"],
        [
            ["Use row count and input bytes as base scale terms.", "They capture most runtime growth across 1K to 10M rows."],
            ["Keep width as its own term.", "Wide projection and scan cases are still under-predicted if width is only represented by rows."],
            ["Add a sort-tail guardrail.", "The largest miss is the 10M full sort, so sort needs a conservative multiplier."],
            ["Keep operator coefficients visible.", "Filter, aggregation, sort, join, depth, and plan nodes are interpretable planner knobs."],
            ["Fit storage-backend terms separately.", "This model is local DataFusion/Parquet only; MinIO and S3 should not be blended into it."],
        ],
    )

    html_body = f"""
    <main id="ui-content">
      <header class="hero">
        <p class="eyebrow">Odyssey planner model</p>
        <h1>Dashboard v2</h1>
        <p>Focused runtime and prediction view for the local DataFusion benchmark model.</p>
      </header>
      <div class="dashboard">
        {panel("01", "Runtime vs Rows", svg_line_runtime_rows(row_points))}
        {panel("02", "Runtime vs Input Size", svg_scatter(training, "parquet_size_bytes", "median_runtime_ms", "Runtime vs input size", "Input size, log10(bytes)", "Runtime, log10(ms)"))}
        {panel("03", "Feature Importance Ranking", svg_feature_bars(features))}
        {panel("04", "Predicted vs Actual Runtime", svg_scatter(predictions, "actual_runtime_ms", "predicted_runtime_ms", "Predicted vs actual runtime", "Actual runtime, log10(ms)", "Predicted runtime, log10(ms)", highlight_errors=True))}
        {panel("05", "Data Scientist Trend Read", trend_panel(trends))}
        {panel("06", "Top 10 Slowest Queries", slowest_table)}
        {panel("07", "Odyssey Planner Recommendations", recs)}
      </div>
      <p class="final-line">Recommended planner coefficients and next steps.</p>
    </main>
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Dashboard v2</title>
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
    .panel-head {{ display: flex; align-items: baseline; gap: 12px; margin-bottom: 14px; }}
    .panel-head span {{ font-family: 'IBM Plex Mono', monospace; color: var(--green); font-size: calc(13px * var(--font-scale)); font-weight: 700; }}
    h2 {{ margin: 0; font-size: calc(22px * var(--font-scale)); line-height: 1.2; }}
    svg {{ width: 100%; height: auto; display: block; }}
    .axis, .axis-title, .bar-label {{ font-family: 'IBM Plex Sans', sans-serif; fill: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .axis-title {{ fill: var(--text); font-weight: 700; }}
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
    .trend-card {{ border: 1px solid var(--border); border-radius: 12px; padding: 14px; background: rgba(255,255,255,0.035); }}
    .trend-card p {{ margin: 0 0 8px; color: var(--muted); font-size: calc(12px * var(--font-scale)); font-weight: 700; letter-spacing: 0.10em; text-transform: uppercase; }}
    .trend-card strong {{ display: block; margin-bottom: 8px; color: var(--text); font-family: 'IBM Plex Mono', monospace; font-size: calc(30px * var(--font-scale)); line-height: 1; }}
    .trend-card span {{ display: block; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .trend-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }}
    .final-line {{ margin: 0; padding: 0 32px 40px; color: var(--text); font-size: calc(20px * var(--font-scale)); font-weight: 700; }}
    @media (max-width: 980px) {{
      .dashboard {{ grid-template-columns: 1fr; padding: 20px; }}
      .panel, .panel:nth-child(5), .panel:nth-child(6), .panel:nth-child(7) {{ grid-column: span 1; }}
      .trend-cards, .trend-grid {{ grid-template-columns: 1fr; }}
      .hero {{ padding: 32px 20px 16px; }}
      .final-line {{ padding: 0 20px 32px; }}
    }}
    @media print {{
      #ui-toolbar, #ui-editor-modal, #ui-edit-bar {{ display: none !important; }}
      body {{ background: #FFFFFF !important; color: #111827 !important; }}
      .panel {{ break-inside: avoid; background: #FFFFFF !important; box-shadow: none !important; }}
      * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
    }}
  </style>
</head>
<body>
{html_body}
{extract_infra()}
</body>
</html>
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
