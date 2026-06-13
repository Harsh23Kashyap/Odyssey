#!/usr/bin/env python3.11
"""Build the final shareable Odyssey/DataFusion benchmark dashboard."""

from __future__ import annotations

import csv
import html
import json
import math
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "datafusion-demo/benchmarks/results/combined/local-scale-analysis"
SCALE10M_DIR = ROOT / "datafusion-demo/benchmarks/results/scale10m/final-dashboard-scale10m"
SUPPLEMENTAL_DIR = ROOT / "datafusion-demo/benchmarks/results/supplemental/final-dashboard-all-small"
LEARNER_HTML = ROOT / "docs/output/html/ui-docs-odyssey-learner.html"
OUT = ROOT / "docs/output/html/odyssey-datafusion-final-benchmark-dashboard.html"

ROW_LABELS = ["1K", "10K", "100K", "1M", "10M"]

CORE_BENCHMARKS = [
    "scan_full",
    "projection_wide",
    "filter_numeric",
    "filter_boolean",
    "join_fact_dim",
    "left_join_fact_dim",
    "groupby_count",
    "groupby_sum",
    "sort_full",
    "distinct_key",
    "union_all_baseline",
    "union_distinct_baseline",
    "aggregate_count_all",
    "aggregate_sum",
    "aggregate_avg",
]

BENCHMARK_LABELS = {
    "scan_full": "SELECT / full scan",
    "projection_wide": "SELECT projection",
    "filter_numeric": "WHERE numeric filter",
    "filter_boolean": "WHERE boolean filter",
    "join_fact_dim": "INNER JOIN",
    "left_join_fact_dim": "LEFT JOIN",
    "groupby_count": "GROUP BY count",
    "groupby_sum": "GROUP BY sum",
    "sort_full": "ORDER BY",
    "distinct_key": "DISTINCT",
    "union_all_baseline": "UNION ALL",
    "union_distinct_baseline": "UNION",
    "aggregate_count_all": "COUNT(*)",
    "aggregate_sum": "SUM()",
    "aggregate_avg": "AVG()",
}

CHART_COLORS = [
    "#2563EB",
    "#059669",
    "#D97706",
    "#7C3AED",
    "#DB2777",
    "#0891B2",
    "#EA580C",
    "#4F46E5",
    "#DC2626",
    "#16A34A",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text())


def esc(value: Any) -> str:
    return html.escape(str(value))


def fnum(value: Any, digits: int = 2) -> str:
    if value in ("", None):
        return ""
    return f"{float(value):.{digits}f}"


def ms(value: Any) -> str:
    return f"{float(value):.2f} ms"


def pct(value: Any) -> str:
    return f"{float(value):.1f}%"


def rows_for_benchmark(growth: list[dict[str, str]], benchmark_id: str) -> list[dict[str, str]]:
    rows = [row for row in growth if row["benchmark_id"] == benchmark_id]
    return sorted(rows, key=lambda row: int(row["row_count_order"]))


def by_benchmark_and_row(growth: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {(row["benchmark_id"], row["row_count_label"]): row for row in growth}


def svg_line_chart(
    title: str,
    subtitle: str,
    growth: list[dict[str, str]],
    benchmarks: list[str],
    value_key: str,
    y_label: str,
    log_scale: bool = False,
) -> str:
    width, height = 980, 430
    left, right, top, bottom = 72, 24, 48, 62
    inner_w = width - left - right
    inner_h = height - top - bottom
    lookup = by_benchmark_and_row(growth)
    values: list[float] = []
    for benchmark_id in benchmarks:
        for label in ROW_LABELS:
            row = lookup.get((benchmark_id, label))
            if not row:
                continue
            value = float(row[value_key])
            values.append(math.log10(max(value, 0.001)) if log_scale else value)
    if not values:
        return ""
    y_min = 0 if not log_scale else min(values)
    y_max = max(values)
    if y_max == y_min:
        y_max += 1

    def x_pos(label: str) -> float:
        return left + ROW_LABELS.index(label) * (inner_w / (len(ROW_LABELS) - 1))

    def y_pos(value: float) -> float:
        scaled = math.log10(max(value, 0.001)) if log_scale else value
        return top + inner_h - ((scaled - y_min) / (y_max - y_min) * inner_h)

    grid = []
    for idx, label in enumerate(ROW_LABELS):
        x = x_pos(label)
        grid.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{top + inner_h}" class="chart-grid"/>')
        grid.append(f'<text x="{x:.1f}" y="{height - 24}" class="axis-label" text-anchor="middle">{label}</text>')
    for i in range(5):
        y = top + inner_h - (inner_h * i / 4)
        grid.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + inner_w}" y2="{y:.1f}" class="chart-grid"/>')
    lines = []
    legend = []
    for idx, benchmark_id in enumerate(benchmarks):
        points = []
        for label in ROW_LABELS:
            row = lookup.get((benchmark_id, label))
            if row:
                points.append(f'{x_pos(label):.1f},{y_pos(float(row[value_key])):.1f}')
        if len(points) < 2:
            continue
        color = CHART_COLORS[idx % len(CHART_COLORS)]
        lines.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
        for point in points:
            x, y = point.split(",")
            lines.append(f'<circle cx="{x}" cy="{y}" r="4" fill="#FFFFFF" stroke="{color}" stroke-width="2"/>')
        legend.append(f'<span class="legend-item"><span style="background:{color}"></span>{esc(BENCHMARK_LABELS.get(benchmark_id, benchmark_id))}</span>')
    return f"""
      <section class="panel chart-panel">
        <div class="panel-head">
          <div>
            <h3>{esc(title)}</h3>
            <p>{esc(subtitle)}</p>
          </div>
        </div>
        <svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
          <text x="{left}" y="22" class="axis-title">{esc(y_label)}</text>
          {''.join(grid)}
          <line x1="{left}" y1="{top + inner_h}" x2="{left + inner_w}" y2="{top + inner_h}" class="axis-line"/>
          <line x1="{left}" y1="{top}" x2="{left}" y2="{top + inner_h}" class="axis-line"/>
          {''.join(lines)}
        </svg>
        <div class="legend">{''.join(legend)}</div>
      </section>
    """


def svg_bar_chart(title: str, subtitle: str, rows: list[dict[str, str]], label_key: str, value_key: str, suffix: str = "") -> str:
    if not rows:
        return ""
    width, height = 980, 420
    left, right, top, bottom = 260, 32, 42, 38
    inner_w = width - left - right
    row_h = 28
    max_value = max(float(row[value_key]) for row in rows) or 1
    bars = []
    for idx, row in enumerate(rows):
        y = top + idx * row_h
        value = float(row[value_key])
        bar_w = value / max_value * inner_w
        color = CHART_COLORS[idx % len(CHART_COLORS)]
        bars.append(f'<text x="{left - 10}" y="{y + 18}" class="bar-label" text-anchor="end">{esc(row[label_key])}</text>')
        bars.append(f'<rect x="{left}" y="{y}" width="{bar_w:.1f}" height="18" rx="3" fill="{color}"/>')
        bars.append(f'<text x="{left + bar_w + 8}" y="{y + 15}" class="bar-value">{fnum(value)}{esc(suffix)}</text>')
    svg_height = max(height, top + len(rows) * row_h + bottom)
    return f"""
      <section class="panel chart-panel">
        <div class="panel-head">
          <div>
            <h3>{esc(title)}</h3>
            <p>{esc(subtitle)}</p>
          </div>
        </div>
        <svg viewBox="0 0 {width} {svg_height}" role="img" aria-label="{esc(title)}">
          {''.join(bars)}
        </svg>
      </section>
    """


def heatmap(title: str, subtitle: str, growth: list[dict[str, str]], benchmarks: list[str]) -> str:
    lookup = by_benchmark_and_row(growth)
    values = [float(row["median_ms"]) for row in growth if row["benchmark_id"] in benchmarks]
    max_value = max(values) if values else 1
    rows_html = []
    for benchmark_id in benchmarks:
        cells = [f"<th>{esc(BENCHMARK_LABELS.get(benchmark_id, benchmark_id))}</th>"]
        for label in ROW_LABELS:
            row = lookup.get((benchmark_id, label))
            if not row:
                cells.append('<td class="missing">not run</td>')
                continue
            value = float(row["median_ms"])
            intensity = min(4, int(value / max_value * 5))
            cells.append(f'<td class="heat heat-{intensity}"><strong>{ms(value)}</strong><span>{fnum(row["throughput_qps"])} qps</span></td>')
        rows_html.append(f"<tr>{''.join(cells)}</tr>")
    headers = "".join(f"<th>{label}</th>" for label in ROW_LABELS)
    return f"""
      <section class="panel wide">
        <div class="panel-head">
          <div>
            <h3>{esc(title)}</h3>
            <p>{esc(subtitle)}</p>
          </div>
        </div>
        <div class="table-scroll">
          <table class="heatmap-table">
            <thead><tr><th>Operation</th>{headers}</tr></thead>
            <tbody>{''.join(rows_html)}</tbody>
          </table>
        </div>
      </section>
    """


def distribution_boxplot(rows: list[dict[str, str]], limit: int = 16) -> str:
    selected = rows[:limit]
    if not selected:
        return ""
    max_value = max(float(row["max_median_ms"]) for row in selected) or 1
    lines = []
    for row in selected:
        min_v = float(row["min_median_ms"])
        med_v = float(row["median_ms"])
        p95_v = float(row["p95_ms"])
        max_v = float(row["max_median_ms"])
        left = min_v / max_value * 100
        width = max((max_v - min_v) / max_value * 100, 1)
        median_left = med_v / max_value * 100
        p95_left = p95_v / max_value * 100
        lines.append(
            f"""
            <tr>
              <th>{esc(row["benchmark_label"])}</th>
              <td><div class="range-track"><span class="range-line" style="left:{left:.2f}%;width:{width:.2f}%"></span><span class="range-dot median" style="left:{median_left:.2f}%"></span><span class="range-dot p95" style="left:{p95_left:.2f}%"></span></div></td>
              <td>{ms(med_v)}</td><td>{ms(p95_v)}</td><td>{ms(max_v)}</td><td>{fnum(row["median_cv"], 3)}</td>
            </tr>
            """
        )
    return f"""
      <section class="panel wide">
        <div class="panel-head">
          <div>
            <h3>Execution Time Distribution</h3>
            <p>Range line shows min-to-max median runtime. Blue dot is median; amber dot is P95.</p>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead><tr><th>Operation</th><th>Range</th><th>Median</th><th>P95</th><th>Max</th><th>CV</th></tr></thead>
            <tbody>{''.join(lines)}</tbody>
          </table>
        </div>
      </section>
    """


def donut_chart(rows: list[dict[str, str]], limit: int = 8) -> str:
    selected = rows[:limit]
    total = sum(float(row["share_pct"]) for row in selected) or 1
    radius = 76
    circumference = 2 * math.pi * radius
    offset = 0.0
    circles = []
    legend = []
    for idx, row in enumerate(selected):
        share = float(row["share_pct"]) / total
        dash = share * circumference
        color = CHART_COLORS[idx % len(CHART_COLORS)]
        circles.append(
            f'<circle cx="110" cy="110" r="{radius}" fill="none" stroke="{color}" stroke-width="24" stroke-dasharray="{dash:.2f} {circumference - dash:.2f}" stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 110 110)"/>'
        )
        offset += dash
        legend.append(f'<li><span style="background:{color}"></span><strong>{esc(row["operator_chain"])}</strong><em>{pct(row["share_pct"])}</em></li>')
    return f"""
      <section class="panel">
        <div class="panel-head">
          <div>
            <h3>Cost Breakdown By Operator Chain</h3>
            <p>Share of summed pair-level median runtime across measured local and supplemental rows.</p>
          </div>
        </div>
        <div class="donut-wrap">
          <svg viewBox="0 0 220 220" class="donut" role="img" aria-label="Cost breakdown donut">
            <circle cx="110" cy="110" r="{radius}" fill="none" stroke="#E5E7EB" stroke-width="24"/>
            {''.join(circles)}
            <text x="110" y="106" text-anchor="middle" class="donut-value">{len(selected)}</text>
            <text x="110" y="128" text-anchor="middle" class="donut-label">chains</text>
          </svg>
          <ul class="donut-legend">{''.join(legend)}</ul>
        </div>
      </section>
    """


def data_table(title: str, subtitle: str, headers: list[str], rows: list[list[Any]], wide: bool = False) -> str:
    head = "".join(f"<th>{esc(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(f"<td>{esc(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"""
      <section class="panel {'wide' if wide else ''}">
        <div class="panel-head">
          <div><h3>{esc(title)}</h3><p>{esc(subtitle)}</p></div>
        </div>
        <div class="table-scroll">
          <table class="data-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>
        </div>
      </section>
    """


def trend_cards(rows: list[dict[str, str]], limit: int = 6) -> str:
    selected = rows[:limit]
    cards = []
    for row in selected:
        residual = row["residual_10m_pct"] if row["residual_10m_pct"] else "n/a"
        cards.append(
            f"""
            <article class="trend-card">
              <span>{esc(row["benchmark_label"])}</span>
              <strong>R2 {fnum(row["r_squared"], 3)}</strong>
              <em>slope {fnum(row["log_log_slope"], 2)} · {esc(row["trend_label"])}</em>
              <p>10M residual: {esc(residual)}%</p>
            </article>
            """
        )
    return f"""
      <section class="panel wide">
        <div class="panel-head">
          <div>
            <h3>R trend analysis</h3>
            <p>Log(row count) is fitted against log(runtime). R2 shows how much of the runtime movement is explained by row scale alone.</p>
          </div>
        </div>
        <div class="trend-grid">{''.join(cards)}</div>
      </section>
    """


def code_block(label: str, command: str) -> str:
    return f"""
      <div class="code-wrapper">
        <pre class="code-block">{esc(command)}</pre>
        <button class="copy-btn" onclick="copyCode(this)">Copy</button>
      </div>
      <p class="code-label">{esc(label)}</p>
    """


def extract_infra() -> str:
    if not LEARNER_HTML.exists():
        return ""
    html_text = LEARNER_HTML.read_text()
    marker = "</main>"
    if marker not in html_text:
        return ""
    infra = html_text.split(marker, 1)[1]
    infra = infra.rsplit("</body>", 1)[0]
    return infra


def build() -> str:
    growth = read_csv(DATA_DIR / "dashboard_operation_growth.csv")
    scalability = read_csv(DATA_DIR / "dashboard_scalability.csv")
    trend = read_csv(DATA_DIR / "dashboard_trend_analysis.csv")
    distribution = read_csv(DATA_DIR / "dashboard_distribution.csv")
    cost_breakdown = read_csv(DATA_DIR / "dashboard_cost_breakdown.csv")
    scale_summary = read_csv(DATA_DIR / "run_scale_summary.csv")
    top_slowest = read_csv(DATA_DIR / "combined_top_slowest.csv")[:12]
    supplemental_summary = read_json(SUPPLEMENTAL_DIR / "analysis_summary.json")
    scale10m_summary = read_json(SCALE10M_DIR / "analysis_summary.json")

    selected_growth = [row for row in growth if row["benchmark_id"] in CORE_BENCHMARKS]
    growth_lookup = by_benchmark_and_row(selected_growth)
    union_rows = [row for row in selected_growth if row["benchmark_id"] in {"union_all_baseline", "union_distinct_baseline"}]
    aggregate_rows = [row for row in selected_growth if row["benchmark_id"] in {"aggregate_count_all", "aggregate_sum", "aggregate_avg", "groupby_count", "groupby_sum"}]
    join_rows = [row for row in selected_growth if row["benchmark_id"] in {"join_fact_dim", "left_join_fact_dim"}]
    trend_focus = [row for row in trend if row["benchmark_id"] in set(CORE_BENCHMARKS)]
    trend_table_rows = [
        [
            row["benchmark_label"],
            row["points"],
            row["row_scales"].replace("|", ", "),
            fnum(row["log_log_slope"], 3),
            fnum(row["r_squared"], 3),
            row["trend_label"],
            ms(row["predicted_10m_ms"]),
            ms(row["measured_10m_ms"]) if row["measured_10m_ms"] else "not measured",
            f'{fnum(row["residual_10m_pct"], 1)}%' if row["residual_10m_pct"] else "not measured",
            row["model_gate"],
        ]
        for row in trend_focus
    ]

    scale_cards = "".join(
        f"""
        <article class="metric-card">
          <span>{esc(row["run_label"])}</span>
          <strong>{esc(row["successful_pairs"])}</strong>
          <em>{ms(row["median_runtime_ms"])} median · {ms(row["p95_runtime_ms"])} P95</em>
        </article>
        """
        for row in scale_summary
    )
    scale_cards += f"""
        <article class="metric-card accent">
          <span>Focused 10M</span>
          <strong>{scale10m_summary["successful_pairs"]}</strong>
          <em>{ms(scale10m_summary["median_runtime_ms_over_pairs"])} median · {ms(scale10m_summary["p95_runtime_ms_over_pairs"])} P95</em>
        </article>
    """

    coverage_rows = [
        ["Growth curves", "Measured", "Rows from 1K to 10M for valid DataFusion operations where datasets exist."],
        ["Log-scale runtime", "Measured transform", "Uses log10 of measured median runtime."],
        ["Index speedup", "Renamed", "No B-tree index in DataFusion/Parquet; dashboard uses projection, predicate, ordered-sort, and row-group evidence instead."],
        ["JOIN comparison", "Measured", "INNER JOIN and LEFT JOIN measured. RIGHT/FULL joins remain future unless needed."],
        ["Join algorithms", "Future work", "DataFusion physical plan can show HashJoinExec, but this harness does not force nested-loop/hash/merge choices."],
        ["UNION vs UNION ALL", "Measured", "Added `union_distinct_baseline` and `union_all_baseline`."],
        ["CPU/memory utilization", "Future work", "Current runner records logical CPUs and thread env, not live process telemetry."],
        ["10M rows", "Measured subset", "Focused 10M scan/filter/group-by/sort/join/aggregate/union subset generated and run."],
    ]

    top_rows = [
        [
            row["run_label"],
            BENCHMARK_LABELS.get(row["benchmark_id"], row["benchmark_id"]),
            row["dataset_name"],
            row["operator_chain"].replace("|", " -> "),
            row["columns"],
            ms(row["median_execution_ms"]),
            ms(row["p95_execution_ms"]),
        ]
        for row in top_slowest
    ]

    html_body = f"""
    <main id="ui-content">
      <header class="hero">
        <div class="hero-copy">
          <p class="eyebrow">Odyssey cost-model groundwork · local DataFusion benchmark study</p>
          <h1>Final DataFusion benchmark dashboard</h1>
          <p class="lead">A shareable, evidence-based HTML dashboard covering local Parquet execution, the new supplemental measurements, 10M-row focused runs, and the next steps toward Odyssey planner cost coefficients.</p>
          <div class="hero-actions">
            <a href="#core-performance">Core performance</a>
            <a href="#advanced-analysis">Advanced analysis</a>
            <a href="#conclusions">Conclusions</a>
          </div>
        </div>
        <div class="hero-figure" aria-label="DataFusion pipeline figure">
          <svg viewBox="0 0 520 360" role="img">
            <defs>
              <linearGradient id="flowBlue" x1="0" x2="1"><stop offset="0" stop-color="#2563EB"/><stop offset="1" stop-color="#0891B2"/></linearGradient>
            </defs>
            <rect x="24" y="28" width="130" height="70" rx="14" fill="#EFF6FF" stroke="#93C5FD"/>
            <text x="89" y="58" text-anchor="middle" class="svg-title">Parquet</text>
            <text x="89" y="80" text-anchor="middle" class="svg-small">1K to 10M rows</text>
            <rect x="196" y="28" width="130" height="70" rx="14" fill="#F0FDF4" stroke="#86EFAC"/>
            <text x="261" y="58" text-anchor="middle" class="svg-title">DataFusion</text>
            <text x="261" y="80" text-anchor="middle" class="svg-small">operators</text>
            <rect x="368" y="28" width="130" height="70" rx="14" fill="#FFF7ED" stroke="#FDBA74"/>
            <text x="433" y="58" text-anchor="middle" class="svg-title">Analysis</text>
            <text x="433" y="80" text-anchor="middle" class="svg-small">cost signals</text>
            <path d="M154 63H196" stroke="url(#flowBlue)" stroke-width="4" stroke-linecap="round"/>
            <path d="M326 63H368" stroke="url(#flowBlue)" stroke-width="4" stroke-linecap="round"/>
            <g opacity="0.92">
              <rect x="56" y="148" width="44" height="142" rx="6" fill="#2563EB"/>
              <rect x="128" y="198" width="44" height="92" rx="6" fill="#059669"/>
              <rect x="200" y="96" width="44" height="194" rx="6" fill="#D97706"/>
              <rect x="272" y="228" width="44" height="62" rx="6" fill="#7C3AED"/>
              <rect x="344" y="116" width="44" height="174" rx="6" fill="#DC2626"/>
              <rect x="416" y="70" width="44" height="220" rx="6" fill="#0891B2"/>
            </g>
            <polyline points="78,258 150,232 222,160 294,246 366,180 438,120" fill="none" stroke="#111827" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="8 7">
              <animate attributeName="stroke-dashoffset" from="80" to="0" dur="4s" repeatCount="indefinite"/>
            </polyline>
          </svg>
        </div>
      </header>

      <nav class="section-tabs" aria-label="Dashboard sections">
        <button data-target="overview" class="active">Overview</button>
        <button data-target="core-performance">Core Performance</button>
        <button data-target="scalability">Scalability</button>
        <button data-target="advanced-analysis">Advanced Analysis</button>
        <button data-target="conclusions">Conclusions</button>
      </nav>

      <section id="overview" class="dashboard-section active">
        <div class="status-strip">
          <div><span>Scope</span><strong>Local DataFusion over Parquet</strong></div>
          <div><span>Storage backend</span><strong>Local disk only</strong></div>
          <div><span>Runtime context</span><strong>One local process · 12 logical CPUs · thread env not pinned</strong></div>
          <div><span>New extension</span><strong>{supplemental_summary["successful_pairs"]} small pairs · {scale10m_summary["successful_pairs"]} focused 10M pairs</strong></div>
        </div>
        <div class="metric-grid">{scale_cards}</div>
        {data_table("What Is Measured And What Is Not", "This keeps the dashboard academically honest: measured data appears as charts; invalid or missing concepts are renamed or listed as future work.", ["Prompt item", "Status", "How it appears here"], coverage_rows, wide=True)}
        {data_table("Dataset And Run Overview", "Local benchmark runs now cover smoke/small, medium, large, supplemental query gaps, and a focused 10M extension.", ["Run", "Rows", "Pairs", "Datasets", "Queries", "Counted input", "Median", "P95", "Failures"], [[row["run_label"], row["row_scale"], row["successful_pairs"], row["unique_datasets"], row["unique_queries"], f'{float(row["counted_input_gib"]):.3f} GiB', ms(row["median_runtime_ms"]), ms(row["p95_runtime_ms"]), row["failed_pairs"]] for row in scale_summary] + [["Focused 10M", "10M rows, focused extension", scale10m_summary["successful_pairs"], scale10m_summary["unique_datasets"], scale10m_summary["unique_queries"], f'{scale10m_summary["total_input_bytes_counted_per_pair"] / 1024**3:.3f} GiB', ms(scale10m_summary["median_runtime_ms_over_pairs"]), ms(scale10m_summary["p95_runtime_ms_over_pairs"]), "0"]], wide=True)}
      </section>

      <section id="core-performance" class="dashboard-section">
        <h2>Core Performance</h2>
        <p class="section-lead">These are the main professor/team graphs: runtime growth, log-scale growth, throughput, union comparison, join comparison, and aggregation overhead.</p>
        {svg_line_chart("Execution Time vs Number of Rows", "One line per measured DataFusion operation. Missing cells mean that operation was not valid for that row-scale dataset shape.", selected_growth, CORE_BENCHMARKS[:10], "median_ms", "Median execution time (ms)")}
        {svg_line_chart("Log-Scale Execution Time vs Number of Rows", "Same measured values with log10 runtime. This reveals complexity patterns hidden by sort and scan tails.", selected_growth, CORE_BENCHMARKS[:10], "median_ms", "log10 median execution time", log_scale=True)}
        {svg_line_chart("Query Throughput vs Number of Rows", "Throughput is computed as 1000 divided by measured mean runtime in milliseconds.", selected_growth, CORE_BENCHMARKS[:10], "throughput_qps", "Queries per second")}
        <div class="two-col">
          {svg_bar_chart("UNION vs UNION ALL", "UNION ALL avoids duplicate elimination. UNION includes duplicate removal and can be slower at scale.", union_rows, "benchmark_label", "median_ms", " ms")}
          {svg_bar_chart("JOIN Comparison", "INNER JOIN and LEFT JOIN over the same fact/dimension shape.", join_rows, "benchmark_label", "median_ms", " ms")}
        </div>
        {data_table("Aggregation Cost", "Global aggregates and group-by aggregates are separated so COUNT/SUM/AVG overhead is visible.", ["Operation", "Rows", "Pairs", "Median", "P95", "Throughput"], [[row["benchmark_label"], row["row_count_label"], row["pair_count"], ms(row["median_ms"]), ms(row["p95_ms"]), f'{float(row["throughput_qps"]):.2f} qps'] for row in aggregate_rows], wide=True)}
      </section>

      <section id="scalability" class="dashboard-section">
        <h2>Scalability And Complexity</h2>
        <p class="section-lead">This section turns raw timings into scale ratios, normalized costs, trend fits, and model checks.</p>
        {svg_bar_chart("Scalability Ratio: Time at 10M Rows / Time at 1M Rows", "Only operations with both 1M and focused 10M measurements are shown.", scalability, "benchmark_label", "ratio_10m_to_1m", "x")}
        {trend_cards(trend_focus)}
        {svg_bar_chart("Log-Log Trend Slope", "Slope is the fitted exponent from log(runtime) against log(rows). Around 1 means near-linear growth; above 1 means runtime grows faster than row count.", trend_focus[:12], "benchmark_label", "log_log_slope", "")}
        {data_table("Regression Trend Detail", "This is a simple data-science check, not a trained planner model. It tells us which operations are ready for first-pass coefficients and which ones need repeat runs.", ["Operation", "Points", "Rows", "Slope", "R2", "Trend", "Fitted 10M", "Measured 10M", "10M residual", "Gate"], trend_table_rows, wide=True)}
        {heatmap("Relative Cost Heatmap", "Cells show measured median runtime and throughput. Darker cells are slower relative to the maximum measured cell.", selected_growth, CORE_BENCHMARKS)}
        {svg_line_chart("Normalized Cost Graph", "Each operation is divided by the scan baseline for the same row bucket where available. Scan is 1x.", selected_growth, CORE_BENCHMARKS[:10], "normalized_to_scan", "Multiple of scan baseline")}
        {data_table("Theory vs Measured Reality", "Complexity expectations are useful, but DataFusion/Parquet behavior also depends on column count, compression, row groups, selectivity, and output size.", ["Operation", "Expected shape", "Measured signal"], [
          ["Scan", "O(N) over selected columns", "10M scan is 8.82x the 1M scan, close to linear but affected by local read/cache behavior."],
          ["ORDER BY", "O(N log N)", "10M full sort is 10.14x the 1M sort and remains the largest measured runtime."],
          ["GROUP BY", "O(N) plus hash/aggregation state", "10M grouped count is 19.68x the 1M grouped count in this synthetic shape."],
          ["JOIN", "Hash join-like equi-join in DataFusion physical plans", "10M inner join is 16.79x the 1M inner join."],
          ["UNION", "UNION ALL is append-like; UNION adds duplicate elimination", "Both are measured; duplicate elimination is shown separately instead of assumed."],
        ], wide=True)}
      </section>

      <section id="advanced-analysis" class="dashboard-section">
        <h2>Advanced Analysis</h2>
        <p class="section-lead">Distribution, tail behavior, cost shares, and slowest rows give the cost model its guardrails.</p>
        <div class="two-col">
          {donut_chart(cost_breakdown)}
          {svg_bar_chart("Top Scalability Risks", "Highest 10M/1M ratios among operations with both row scales.", scalability[:8], "benchmark_label", "ratio_10m_to_1m", "x")}
        </div>
        {distribution_boxplot(distribution)}
        {data_table("Slowest Query/Dataset Pairs", "These are the rows a planner cost model must not underestimate.", ["Run", "Benchmark", "Dataset", "Chain", "Columns", "Median", "P95"], top_rows, wide=True)}
        {data_table("Resource Utilization Status", "CPU and memory telemetry are not shown as fake charts. The current runner records machine/thread context but not live resource usage.", ["Metric", "Current status", "Next step"], [
          ["Logical CPU count", "Recorded in results; current local runs report 12 logical CPUs.", "Keep in all model rows."],
          ["Thread configuration", "Rayon and Tokio env vars are recorded; current values were not pinned.", "Run a repeatability pass with explicit thread settings if needed."],
          ["CPU utilization", "Not collected yet.", "Add a sampler around runner execution before making CPU graphs."],
          ["Memory usage", "Not collected yet.", "Add peak RSS or OS process sampling before making memory graphs."],
        ], wide=True)}
        {data_table("MLOps Gates For The Cost Model", "These checks keep the benchmark work useful when it becomes a planner model.", ["Gate", "Accept", "Block"], [
          ["Trend fit", "R2 >= 0.90 with at least four row-scale points.", "R2 below 0.75 or fewer than three points stays exploratory."],
          ["10M residual", "Measured 10M runtime is within 25% of the fitted trend.", "Residual above 25% needs another run or a separate feature."],
          ["Tail risk", "P95 model is tracked beside median model.", "Median-only estimates cannot drive planner guardrails."],
          ["Repeatability", "CV stays below the chosen threshold for the operator family.", "High CV rows need reruns before fitting."],
          ["Backend scope", "Local, MinIO, and S3 are fitted as separate backend terms.", "Do not mix local disk rows with object-store rows without a backend feature."],
        ], wide=True)}
      </section>

      <section id="conclusions" class="dashboard-section">
        <h2>Conclusions And Next Work</h2>
        <div class="conclusion-grid">
          <article><span>Fastest stable pattern</span><strong>COUNT / narrow projections</strong><p>Global count stays very small because the engine can answer it efficiently from Parquet metadata and minimal decode work.</p></article>
          <article><span>Worst scaling pattern</span><strong>ORDER BY</strong><p>Focused 10M full sort reaches {ms(growth_lookup[("sort_full", "10M")]["median_ms"])} median and remains the clearest tail-risk operation.</p></article>
          <article><span>Planner lesson</span><strong>No single row coefficient</strong><p>Input bytes, columns, sort shape, join shape, group cardinality, compression, row groups, and chain effects need separate features.</p></article>
          <article><span>Storage lesson</span><strong>S3 is next, not assumed</strong><p>This dashboard is local-only. MinIO and S3 runs should add object fetch/write terms after local processing constants are fitted.</p></article>
        </div>
        {data_table("Recommended Next Experiments", "These steps turn this dashboard into planner-ready coefficients.", ["Step", "Action", "Verification"], [
          ["1", "Fit local median and P95 models from `dashboard_results_with_supplemental.csv`.", "Predicted-vs-actual table with median absolute percentage error."],
          ["2", "Repeat local runs with explicit thread settings.", "Same benchmark IDs, recorded thread env, lower run-to-run uncertainty."],
          ["3", "Run MinIO backend once implemented.", "Separate local execution from object-store transfer and request costs."],
          ["4", "Run S3 backend after MinIO.", "Validate real object-store behavior and update Odyssey cost terms."],
          ["5", "Map TPC-H fragments to benchmark features.", "Show which query fragments the fitted model supports."],
        ], wide=True)}
        <section class="panel wide">
          <div class="panel-head"><div><h3>Reproducible Commands</h3><p>Copy-paste commands for regenerating the final dashboard data.</p></div></div>
          {code_block("Regenerate combined dashboard data", 'cd "datafusion-demo" && python3.11 scripts/combine_benchmark_analysis.py')}
          {code_block("Rebuild this HTML dashboard", 'python3.11 "docs/build/build_datafusion_final_dashboard.py"')}
          {code_block("Open dashboard", 'open "docs/output/html/odyssey-datafusion-final-benchmark-dashboard.html"')}
        </section>
      </section>
    </main>
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Odyssey DataFusion Final Benchmark Dashboard</title>
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Instrument+Sans:wght@400;500;600;700;800&family=IBM+Plex+Mono:wght@500;600;700&display=swap');
    :root {{
      --font-scale: 1;
      --bg: #F6F8FB;
      --card: #FFFFFF;
      --card-soft: #FBFCFF;
      --ink: #111827;
      --muted: #647084;
      --line: #E6EAF1;
      --line-strong: #CBD5E1;
      --blue: #1F6FEB;
      --green: #0E9F6E;
      --amber: #C87811;
      --red: #D14343;
      --code: #101828;
      --shadow-sm: 0 1px 2px rgba(15, 23, 42, 0.04), 0 10px 24px rgba(15, 23, 42, 0.04);
      --shadow-md: 0 18px 45px rgba(15, 23, 42, 0.08);
      --radius: 22px;
    }}
    * {{ box-sizing: border-box; }}
    html {{ scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: "Instrument Sans", ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background:
        radial-gradient(circle at 12% -8%, rgba(31, 111, 235, 0.10), transparent 34%),
        radial-gradient(circle at 92% 6%, rgba(14, 159, 110, 0.08), transparent 30%),
        linear-gradient(180deg, #FFFFFF 0%, var(--bg) 360px);
      font-size: calc(16px * var(--font-scale));
      line-height: 1.6;
      text-rendering: optimizeLegibility;
    }}
    body::before {{
      content: '';
      position: fixed;
      inset: 0;
      pointer-events: none;
      opacity: 0.035;
      z-index: 0;
      background-image: linear-gradient(rgba(15, 23, 42, 0.45) 1px, transparent 1px), linear-gradient(90deg, rgba(15, 23, 42, 0.45) 1px, transparent 1px);
      background-size: 34px 34px;
      mask-image: linear-gradient(to bottom, black, transparent 72%);
    }}
    #ui-content {{ position: relative; z-index: 1; }}
    a {{ color: inherit; }}
    .hero {{
      display: grid;
      grid-template-columns: minmax(0, 1.05fr) minmax(360px, 0.95fr);
      gap: 48px;
      align-items: center;
      padding: 72px 56px 40px;
      background:
        linear-gradient(135deg, rgba(255,255,255,0.96), rgba(248,250,252,0.86)),
        radial-gradient(circle at 70% 20%, rgba(31,111,235,0.10), transparent 42%);
      border-bottom: 1px solid rgba(203, 213, 225, 0.68);
    }}
    .eyebrow {{ display: inline-flex; align-items: center; width: fit-content; margin: 0 0 16px; color: #1D4ED8; background: rgba(219, 234, 254, 0.78); border: 1px solid #BFDBFE; border-radius: 999px; padding: 7px 12px; font-size: calc(12px * var(--font-scale)); font-weight: 800; letter-spacing: 0.10em; text-transform: uppercase; }}
    h1 {{ margin: 0; max-width: 780px; font-size: calc(56px * var(--font-scale)); line-height: 1.02; letter-spacing: -0.055em; }}
    h2 {{ margin: 0 0 8px; font-size: calc(32px * var(--font-scale)); line-height: 1.15; }}
    h3 {{ margin: 0; font-size: calc(20px * var(--font-scale)); line-height: 1.2; letter-spacing: -0.015em; }}
    .lead {{ max-width: 760px; color: var(--muted); font-size: calc(19px * var(--font-scale)); line-height: 1.7; }}
    .hero-actions {{ display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }}
    .hero-actions a {{ text-decoration: none; border: 1px solid var(--line); border-radius: 999px; padding: 11px 17px; font-weight: 700; background: rgba(255,255,255,0.86); box-shadow: var(--shadow-sm); transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease; }}
    .hero-actions a:hover {{ transform: translateY(-1px); border-color: var(--line-strong); box-shadow: var(--shadow-md); }}
    .hero-actions a:first-child {{ background: var(--ink); color: #FFFFFF; border-color: var(--ink); }}
    .hero-figure {{ border: 1px solid rgba(203, 213, 225, 0.78); border-radius: 30px; padding: 26px; background: rgba(255,255,255,0.74); box-shadow: var(--shadow-md); }}
    .svg-title {{ fill: var(--ink); font-weight: 800; font-size: calc(18px * var(--font-scale)); }}
    .svg-small {{ fill: var(--muted); font-size: calc(12px * var(--font-scale)); }}
    .section-tabs {{ position: sticky; top: 0; z-index: 20; display: flex; gap: 8px; padding: 14px 56px; background: rgba(255,255,255,0.80); border-bottom: 1px solid rgba(226,232,240,0.88); backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); box-shadow: 0 8px 22px rgba(15, 23, 42, 0.035); }}
    .section-tabs button {{ border: 1px solid transparent; background: transparent; border-radius: 999px; padding: 9px 15px; cursor: pointer; font-weight: 700; color: var(--muted); font-size: calc(14px * var(--font-scale)); transition: all 180ms ease; }}
    .section-tabs button:hover {{ color: var(--ink); background: #F1F5F9; }}
    .section-tabs button.active {{ color: #FFFFFF; background: linear-gradient(135deg, #111827, #334155); border-color: #111827; box-shadow: 0 8px 18px rgba(15, 23, 42, 0.14); }}
    .dashboard-section {{ display: none; padding: 40px 56px 56px; animation: softIn 280ms ease both; }}
    .dashboard-section.active {{ display: block; }}
    @keyframes softIn {{ from {{ opacity: 0; transform: translateY(8px); }} to {{ opacity: 1; transform: translateY(0); }} }}
    .section-lead {{ margin: 0 0 24px; color: var(--muted); max-width: 980px; }}
    .status-strip {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }}
    .status-strip div, .metric-card, .trend-card, .panel, .conclusion-grid article {{ background: rgba(255,255,255,0.92); border: 1px solid rgba(226,232,240,0.92); border-radius: var(--radius); box-shadow: var(--shadow-sm); }}
    .status-strip div {{ padding: 18px; }}
    .status-strip span, .metric-card span, .trend-card span, .conclusion-grid span {{ display: block; color: var(--muted); font-size: calc(12px * var(--font-scale)); font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em; }}
    .status-strip strong {{ display: block; margin-top: 6px; font-size: calc(16px * var(--font-scale)); }}
    .metric-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }}
    .metric-card {{ padding: 20px; transition: transform 180ms ease, box-shadow 180ms ease; }}
    .metric-card:hover, .trend-card:hover, .conclusion-grid article:hover {{ transform: translateY(-2px); box-shadow: var(--shadow-md); }}
    .metric-card strong {{ display: block; font-family: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace; font-size: calc(34px * var(--font-scale)); line-height: 1.1; margin: 10px 0; letter-spacing: -0.04em; }}
    .metric-card em {{ display: block; font-style: normal; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .metric-card.accent {{ border-color: #BFDBFE; background: linear-gradient(180deg, #EFF6FF 0%, #FFFFFF 100%); }}
    .trend-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }}
    .trend-card {{ padding: 18px; background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%); transition: transform 180ms ease, box-shadow 180ms ease; }}
    .trend-card strong {{ display: block; margin: 8px 0 2px; font-family: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace; font-size: calc(24px * var(--font-scale)); }}
    .trend-card em {{ display: block; font-style: normal; color: var(--muted); }}
    .trend-card p {{ margin: 10px 0 0; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .panel {{ padding: 24px; margin-bottom: 18px; }}
    .wide {{ grid-column: 1 / -1; }}
    .two-col {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }}
    .panel-head {{ display: flex; justify-content: space-between; gap: 16px; margin-bottom: 18px; }}
    .panel-head p {{ margin: 6px 0 0; color: var(--muted); }}
    .chart-panel svg {{ width: 100%; height: auto; border-radius: 18px; background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%); }}
    .chart-grid {{ stroke: #E8EDF5; stroke-width: 1; }}
    .axis-line {{ stroke: #94A3B8; stroke-width: 1.5; }}
    .axis-label, .axis-title, .bar-label, .bar-value {{ fill: #64748B; font-size: calc(13px * var(--font-scale)); }}
    .bar-label {{ fill: #0F172A; font-weight: 700; }}
    .legend {{ display: flex; flex-wrap: wrap; gap: 10px 16px; margin-top: 12px; }}
    .legend-item {{ display: inline-flex; align-items: center; gap: 6px; color: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .legend-item span {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
    .table-scroll {{ overflow-x: auto; border: 1px solid var(--line); border-radius: 18px; }}
    table {{ width: 100%; border-collapse: separate; border-spacing: 0; background: #FFFFFF; }}
    th, td {{ border-bottom: 1px solid var(--line); padding: 12px 14px; text-align: left; vertical-align: top; font-size: calc(14px * var(--font-scale)); }}
    tbody tr:last-child td, tbody tr:last-child th {{ border-bottom: 0; }}
    tbody tr:hover td, tbody tr:hover th {{ background: #F8FAFC; }}
    th {{ color: var(--muted); font-size: calc(12px * var(--font-scale)); text-transform: uppercase; letter-spacing: 0.06em; background: #F8FAFC; position: sticky; top: 0; z-index: 1; }}
    .heatmap-table td {{ min-width: 132px; }}
    .heatmap-table td span {{ display: block; color: var(--muted); font-size: calc(12px * var(--font-scale)); }}
    .missing {{ color: var(--muted); background: #F8FAFC; }}
    .heat-0 {{ background: #EFFCF6; }}
    .heat-1 {{ background: #DDF7EA; }}
    .heat-2 {{ background: #FFF4D6; }}
    .heat-3 {{ background: #FFE4C7; }}
    .heat-4 {{ background: #FFD7D7; }}
    .range-track {{ position: relative; height: 16px; background: #E2E8F0; border-radius: 999px; min-width: 260px; }}
    .range-line {{ position: absolute; top: 6px; height: 4px; background: #94A3B8; border-radius: 999px; }}
    .range-dot {{ position: absolute; top: 2px; width: 12px; height: 12px; border-radius: 50%; transform: translateX(-50%); border: 2px solid #FFFFFF; }}
    .range-dot.median {{ background: var(--blue); }}
    .range-dot.p95 {{ background: var(--amber); }}
    .donut-wrap {{ display: grid; grid-template-columns: 240px 1fr; gap: 24px; align-items: center; }}
    .donut {{ width: 220px; height: 220px; }}
    .donut-value {{ font-family: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace; font-weight: 800; font-size: calc(34px * var(--font-scale)); fill: var(--ink); }}
    .donut-label {{ fill: var(--muted); font-size: calc(13px * var(--font-scale)); }}
    .donut-legend {{ list-style: none; padding: 0; margin: 0; display: grid; gap: 8px; }}
    .donut-legend li {{ display: grid; grid-template-columns: 12px 1fr auto; gap: 10px; align-items: center; }}
    .donut-legend span {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
    .donut-legend em {{ font-style: normal; color: var(--muted); }}
    .conclusion-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin-bottom: 16px; }}
    .conclusion-grid article {{ padding: 22px; transition: transform 180ms ease, box-shadow 180ms ease; }}
    .conclusion-grid strong {{ display: block; margin: 8px 0; font-size: calc(20px * var(--font-scale)); }}
    .conclusion-grid p {{ margin: 0; color: var(--muted); }}
    .code-wrapper {{ position: relative; margin-top: 12px; }}
    .code-block {{ margin: 0; padding: 14px 72px 14px 16px; color: #E5E7EB; background: var(--code); border-radius: 10px; overflow-x: auto; white-space: pre; font-size: calc(13px * var(--font-scale)); }}
    .copy-btn {{ position: absolute; top: 8px; right: 8px; border: 1px solid rgba(255,255,255,0.2); background: rgba(255,255,255,0.08); color: #FFFFFF; border-radius: 6px; padding: 4px 10px; cursor: pointer; }}
    .code-label {{ margin: 6px 0 0; color: var(--muted); font-size: calc(12px * var(--font-scale)); }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{ animation-duration: 0.01ms !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }}
    }}
    @media (max-width: 980px) {{
      .hero, .two-col, .status-strip, .metric-grid, .trend-grid, .conclusion-grid {{ grid-template-columns: 1fr; }}
      .dashboard-section, .hero, .section-tabs {{ padding-left: 20px; padding-right: 20px; }}
      .section-tabs {{ overflow-x: auto; }}
      h1 {{ font-size: calc(42px * var(--font-scale)); }}
    }}
    @media print {{
      #ui-toolbar, #ui-editor-modal, #ui-edit-bar, .section-tabs, .copy-btn {{ display: none !important; }}
      body {{ background: #FFFFFF !important; }}
      .dashboard-section {{ display: block !important; padding: 20px 0; }}
      .panel, .metric-card, .trend-card, .status-strip div, .conclusion-grid article {{ page-break-inside: avoid; }}
      * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
    }}
  </style>
</head>
<body>
{html_body}
{extract_infra()}
<script>
document.querySelectorAll('.section-tabs button').forEach(button => {{
  button.addEventListener('click', () => {{
    document.querySelectorAll('.section-tabs button').forEach(item => item.classList.remove('active'));
    document.querySelectorAll('.dashboard-section').forEach(item => item.classList.remove('active'));
    button.classList.add('active');
    document.getElementById(button.dataset.target).classList.add('active');
    window.scrollTo({{ top: 0, behavior: 'smooth' }});
  }});
}});
if (typeof copyCode !== 'function') {{
  function copyCode(btn) {{
    const code = btn.previousElementSibling.textContent;
    navigator.clipboard.writeText(code);
    const original = btn.textContent;
    btn.textContent = 'Copied';
    setTimeout(() => btn.textContent = original, 1600);
  }}
}}
</script>
</body>
</html>
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build())
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
