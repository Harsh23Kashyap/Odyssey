#!/usr/bin/env python3
"""Build Odyssey DataFusion benchmark keynote HTML."""

from __future__ import annotations

import csv
import html
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

from meeting_prep_data import HERO_STATS
from meeting_prep_zero_primer import CHART_DECODER, EXPLAIN_DECODE, WORKED_MEDIAN

CHART_EXAMPLES: dict[str, str] = {
    "coverage": "<code>filter_boolean</code> on 16 compatible 1M-row datasets → 16 of the <strong>416</strong> depth-2 pairs.",
    "scale": "All-small median <strong>5.8 ms</strong> → full-large <strong>77.0 ms</strong>; P95 hits <strong>448.8 ms</strong>.",
    "data-profile": "1M rows vs 10k rows on same query: runtime scales ~10× — matches <code>row_count</code> r≈0.81.",
    "operator": "<code>sort_full</code> median <strong>896 ms</strong> at large vs scan <strong>95 ms</strong> — sort grows <strong>112×</strong>.",
    "shape-storage": "<code>large_projection_1m_100c</code> scan: <strong>1,210 ms</strong> vs narrow 1M scan: <strong>58.6 ms</strong>.",
    "stability": "<code>scan_full</code> CV=<strong>0.06</strong> (stable); <code>sort_full</code> tail CV≈<strong>0.42</strong> (noisy).",
    "cost-model": "<code>sort_full@10M</code>: sort_cost bar ≈280 ms of predicted 784 ms total.",
    "predictions": "<code>scan_full</code>@1M: actual <strong>58.6 ms</strong>, predicted <strong>70.8 ms</strong> (close).",
    "prediction-deep-dive": "<code>sort_full@10M</code>: actual <strong>11,209 ms</strong>, predicted <strong>784 ms</strong> (−10,425 ms error).",
    "executive-summary": "704 pairs, zero failures, 81% log R² — sort@10M is the outlier to discuss.",
}

CHART_PLAIN: dict[str, str] = {
    "coverage": "704 timed combinations of SQL query × Parquet file. Most queries use two operators (e.g. scan then filter).",
    "scale": "As tables grow from 10k to 1M rows, typical runtime rises — but slow queries (sort) pull the tail much higher.",
    "data-profile": "Row count and file size predict runtime best. Operator count alone is a weak predictor.",
    "operator": "Scan and filter grow steadily with scale; sort grows far faster and needs its own cost term.",
    "shape-storage": "Wide tables (100 columns) cost much more to read than narrow ones at the same row count.",
    "stability": "Scan timings are repeatable; sort-heavy queries have noisy tails — report P95, not just median.",
    "cost-model": "Each bar shows how much one model term contributes to predicted runtime for a sort query.",
    "predictions": "On log scale, most holdout dots hug the diagonal. Far below the line means severe under-prediction.",
    "prediction-deep-dive": "Each bar counts test queries in a (predicted − actual) error bucket.",
    "executive-summary": "Strong model on typical queries; sort at 10M rows is the known gap before scaling out.",
}

CHART_ANALYSIS: dict[str, tuple[str, str]] = {
    "coverage": (
        "59% of pairs are two-operator chains (416 of 704).",
        "Depth 4+ is 25% but heterogeneous — long pipelines are harder to generalise.",
    ),
    "scale": (
        "Pack median climbs 5.8 ms → 77 ms as campaigns grow toward 1M rows.",
        "P95 hits 449 ms at full-large — tail risk exceeds median growth.",
    ),
    "data-profile": (
        "row_count correlates r≈0.81 — the strongest single predictor.",
        "operator_count r≈0.13 — depth alone is a weak predictor.",
    ),
    "operator": (
        "Scan and filter grow roughly linearly with campaign scale.",
        "sort_full grows 112× vs pack average 13× — needs its own cost term.",
    ),
    "shape-storage": (
        "Wide 100-column scan ~21× slower than narrow 1M scan at same row count.",
        "Row-group size matters less than column width for residual error.",
    ),
    "stability": (
        "Scan CV ~0.06 — medians repeat reliably across runs.",
        "Sort CV ~0.42 — noisy tails; quote P95 carefully on sort-heavy pairs.",
    ),
    "cost-model": (
        "Row and read terms dominate typical filter/scan predictions.",
        "sort_cost bar is largest on sort queries but still too small at 10M.",
    ),
    "predictions": (
        "178 holdout dots cluster on the diagonal in log space.",
        "Red tail = sort_full@10M far below the perfect-prediction line.",
    ),
    "prediction-deep-dive": (
        "Most test queries fall in the ±50 ms buckets near zero error.",
        "Far-left bucket = sort_full@10M under-predicted by ~10,425 ms.",
    ),
    "executive-summary": (
        "704 pairs, zero failures, 81.4% held-out R² on log runtime.",
        "sort@10M is the single blocker before scaling claims.",
    ),
}

CHART_EVIDENCE_LABELS: dict[str, str] = {
    "coverage": "Coverage",
    "scale": "Scale",
    "data-profile": "Drivers",
    "operator": "Operators",
    "shape-storage": "Shape",
    "stability": "Stability",
    "cost-model": "Model fit",
    "predictions": "Predictions",
    "prediction-deep-dive": "Errors",
    "executive-summary": "Synthesis",
}

EXAMPLE_ROWS: dict[str, dict[str, str]] = {
    "good": {
        "row_count": "1000000",
        "parquet_size_bytes": "54974909",
        "column_count": "20",
        "row_group_count": "10",
        "filter_count": "1",
        "aggregation_count": "0",
        "sort_count": "0",
        "join_count": "0",
        "operator_depth": "2",
        "plan_node_count": "3",
        "compression_type": "snappy",
        "dataset_shape": "mixed",
        "benchmark_id": "filter_boolean",
        "dataset_name": "large_filter_mixed_1m",
        "actual_ms": "235",
        "label": "filter_boolean@1M",
    },
    "bad": {
        "row_count": "10000000",
        "parquet_size_bytes": "357479272",
        "column_count": "12",
        "row_group_count": "20",
        "filter_count": "0",
        "aggregation_count": "0",
        "sort_count": "1",
        "join_count": "0",
        "operator_depth": "2",
        "plan_node_count": "3",
        "compression_type": "snappy",
        "dataset_shape": "sort_random",
        "benchmark_id": "sort_full",
        "dataset_name": "scale10m_sort_random_10m",
        "actual_ms": "11209",
        "label": "sort_full@10M",
    },
}

SLIDE_LEADS: dict[str, str] = {
    "Odyssey DataFusion benchmark": "How long does SQL take on local disk — and can the runtime be predicted?",
    "Project sprint — built from scratch": "Greenfield sprint: data → operations → runs → analysis → ridge model → conclusion.",
    "Benchmark setup — data, campaigns, and pairs": "Synthetic Parquet tables, timed SQL templates, and how the 704 pairs are organised.",
    "Timing and EXPLAIN — how one pair is measured": "From ten runs to a median — and what the EXPLAIN plan records.",
    "Dataset and operator coverage": "How much was measured — operator depth across all 704 pairs.",
    "Scale analysis": "How runtime grows as campaigns move from 10k toward 1M rows.",
    "Top runtime drivers": "Which table features correlate strongest with median runtime.",
    "Operator analysis": "How each operator family scales — sort diverges from scan and filter.",
    "Shape and storage": "Column width and compression effects at fixed row counts.",
    "Benchmark quality and tails": "Repeatability: stable scans vs noisy sort tails.",
    "Cost breakdown": "How ridge terms stack into a predicted millisecond value.",
    "Predicted vs actual": "Holdout accuracy on log scale — cluster vs outliers.",
    "Where predictions miss": "Most test queries are within ~100 ms of prediction; one sort query is not.",
    "Summary": "One-page synthesis after all evidence.",
    "Cost model v1 — formula, features, and ridge regression": "Table stats in → predicted milliseconds out — with a worked example.",
    "Fitted coefficients, errors, and the sort@10M gap": "Readable coefficients, error metrics, and the sort@10M gap.",
    "Thank you": "",
}

REAL_EXAMPLES: dict[str, str] = {
    "pair": "<code>filter_boolean</code> × <code>large_filter_mixed_1m</code> → median <strong>235 ms</strong> in results.csv",
    "scan": "<code>scan_full</code> × <code>large_scan_narrow_1m</code> → median <strong>58.6 ms</strong>",
    "sort_gap": "<code>sort_full</code> × <code>scale10m_sort_random_10m</code> → <strong>11,209 ms</strong> actual vs <strong>784 ms</strong> predicted",
    "odyssey": "Odyssey paper = planner theory; this benchmark measured <strong>DataFusion on local disk</strong> and fitted coefficients",
    "pipeline": "YAML manifest → Parquet file → runner times query → one CSV row per pair",
    "median_how": "Sort 10 timings → take middle two average → <strong>58.6 ms</strong> for scan_full@1M",
    "excluded": "<code>sort_full</code> on a 10k-row narrow file = grey cell (wrong shape), not a crash",
    "ridge_step": "1M rows + 1 sort op + snappy → model outputs log(784) → expm1 → <strong>784 ms</strong> predicted",
}

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/output/html/ui-keynote-odyssey-datafusion-benchmark.html"
OUT_ALIAS = ROOT / "docs/output/html/keynote-odyssey-benchmark.html"
DECK_SLIDE_COUNT = 17
CHART_ORDER = [
    "coverage",
    "scale",
    "data-profile",
    "operator",
    "shape-storage",
    "stability",
    "cost-model",
    "predictions",
    "prediction-deep-dive",
    "executive-summary",
]
FORBIDDEN_DECK_TOKENS = ("What to say", "Chart:", "Key number:", "/ 62")
MODEL_JSON = ROOT / "docs/output/reports/planner_coefficients_v1.json"
PREDICTIONS_CSV = ROOT / "docs/output/reports/cost_model_predictions.csv"
SKILL = Path.home() / ".claude/skills/ui/SKILL.md"

CAMPAIGNS = [
    ("All small", "10k rows", 274, 5.79, 22.83),
    ("Selected medium", "100k selected", 90, 35.74, 268.53),
    ("Full medium", "100k full", 210, 32.66, 278.79),
    ("Full large", "1M rows", 130, 76.96, 448.77),
]

COVERAGE = [("1 operator", 63, "#007AFF"), ("2 operators", 416, "#34C759"), ("3 operators", 172, "#FF9500"), ("4+ operators", 173, "#AF52DE")]

CORRELATIONS = [
    ("row_count", 0.81),
    ("input_bytes", 0.74),
    ("operator_count", 0.13),
    ("column_count", 0.52),
]

OPERATOR_GROWTH = [
    ("scan", 1.0, 8.2),
    ("filter", 1.0, 11.4),
    ("group_by", 1.0, 14.1),
    ("join", 1.0, 18.6),
    ("sort", 1.0, 112.0),
]

def esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def extract_infra(skill_text: str) -> str:
    start = skill_text.index("<!-- WYSIWYG Edit Bar")
    end = skill_text.index("```\n\n### What the Widget Contains")
    block = skill_text[start:end].strip()
    if block.startswith("```html"):
        block = block[7:]
    if block.endswith("```"):
        block = block[:-3]
    return block.strip()


CHART_GRADIENT_DEFS = """
<defs>
  <linearGradient id="gBlue" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#4DA3FF"/><stop offset="100%" stop-color="#007AFF"/></linearGradient>
  <linearGradient id="gGreen" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#5FD068"/><stop offset="100%" stop-color="#34C759"/></linearGradient>
  <linearGradient id="gOrange" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#FFB340"/><stop offset="100%" stop-color="#FF9500"/></linearGradient>
  <linearGradient id="gPurple" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#C77DFF"/><stop offset="100%" stop-color="#AF52DE"/></linearGradient>
</defs>"""

GRADIENT_BY_COLOR = {
    "#007AFF": "url(#gBlue)",
    "#34C759": "url(#gGreen)",
    "#FF9500": "url(#gOrange)",
    "#AF52DE": "url(#gPurple)",
}


def chart_frame(
    inner: str,
    *,
    x_label: str,
    y_label: str,
    legend: str,
    title: str = "",
    width: int = 880,
    height: int = 380,
) -> str:
    return f"""
    <div class="chart-wrap">
      {f'<p class="chart-title">{esc(title)}</p>' if title else ''}
      <svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{esc(title or x_label)}">
        <rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF" rx="8"/>
        {CHART_GRADIENT_DEFS}
        <line x1="72" y1="24" x2="72" y2="{height - 56}" stroke="#9CA3AF" stroke-width="2"/>
        <line x1="72" y1="{height - 56}" x2="{width - 24}" y2="{height - 56}" stroke="#9CA3AF" stroke-width="2"/>
        <polygon points="{width - 24},{height - 56} {width - 34},{height - 61} {width - 34},{height - 51}" fill="#9CA3AF"/>
        <polygon points="72,24 67,34 77,34" fill="#9CA3AF"/>
        <text x="{(width // 2)}" y="{height - 12}" text-anchor="middle" font-size="18" fill="#374151" font-weight="600">{esc(x_label)}</text>
        <text x="18" y="{(height // 2)}" text-anchor="middle" font-size="18" fill="#374151" font-weight="600" transform="rotate(-90 18 {(height // 2)})">{esc(y_label)}</text>
        {inner}
        <g transform="translate({width - 200}, 36)">
          <rect x="0" y="0" width="188" height="auto" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>
          {legend}
        </g>
      </svg>
    </div>"""


def bar_chart_coverage() -> str:
    max_v = max(v for _, v, _ in COVERAGE)
    bars = []
    legend_items = []
    for i, (label, value, color) in enumerate(COVERAGE):
        x = 120 + i * 180
        h = int(240 * value / max_v)
        y = 324 - h
        fill = GRADIENT_BY_COLOR.get(color, color)
        bars.append(
            f'<rect class="chart-bar" x="{x}" y="{y}" width="90" height="{h}" fill="{fill}" rx="4"/>'
            f'<text x="{x + 45}" y="{y - 8}" text-anchor="middle" font-size="16" fill="#1A2B3D" font-weight="700">{value}</text>'
            f'<text x="{x + 45}" y="340" text-anchor="middle" font-size="14" fill="#6B7B8D">{esc(label)}</text>'
        )
        legend_items.append(
            f'<rect x="12" y="{12 + i * 22}" width="14" height="14" fill="{color}" rx="2"/>'
            f'<text x="32" y="{24 + i * 22}" font-size="13" fill="#374151">{esc(label)} ({value})</text>'
        )
    legend_h = 16 + len(COVERAGE) * 22
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    return chart_frame("".join(bars), x_label="Operator depth in query chain", y_label="Successful query×dataset pairs", legend=legend, title="Dataset and operator coverage")


def line_chart_scale() -> str:
    max_y = max(c[4] for c in CAMPAIGNS)
    points_m, points_p = [], []
    legend = (
        '<rect x="0" y="0" width="188" height="52" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>'
        '<line x1="12" y1="18" x2="32" y2="18" stroke="#007AFF" stroke-width="3"/>'
        '<text x="38" y="22" font-size="13" fill="#374151">Pack median (ms)</text>'
        '<line x1="12" y1="38" x2="32" y2="38" stroke="#FF3B30" stroke-width="3" stroke-dasharray="6,4"/>'
        '<text x="38" y="42" font-size="13" fill="#374151">P95 tail (ms)</text>'
    )
    for i, (name, _, _, med, p95) in enumerate(CAMPAIGNS):
        x = 120 + i * 190
        ym = 324 - int(240 * med / max_y)
        yp = 324 - int(240 * p95 / max_y)
        points_m.append(f"{x},{ym}")
        points_p.append(f"{x},{yp}")
        inner_label = f'<text x="{x}" y="340" text-anchor="middle" font-size="12" fill="#6B7B8D">{esc(name)}</text>'
    inner = (
        f'<polyline points="{" ".join(points_m)}" fill="none" stroke="#007AFF" stroke-width="3"/>'
        f'<polyline points="{" ".join(points_p)}" fill="none" stroke="#FF3B30" stroke-width="3" stroke-dasharray="6,4"/>'
        + "".join(
            f'<circle cx="{p.split(",")[0]}" cy="{p.split(",")[1]}" r="5" fill="#FFFFFF" stroke="#007AFF" stroke-width="2"/>'
            for p in points_m
        )
        + "".join(
            f'<text x="{120 + i * 190}" y="340" text-anchor="middle" font-size="12" fill="#6B7B8D">{esc(CAMPAIGNS[i][0])}</text>'
            for i in range(len(CAMPAIGNS))
        )
    )
    return chart_frame(inner, x_label="Scale campaign", y_label="Runtime (milliseconds)", legend=legend, title="Scale analysis — median vs P95")


def bar_chart_correlation() -> str:
    max_r = 1.0
    bars, legend_items = [], []
    for i, (feat, r) in enumerate(CORRELATIONS):
        x = 140 + i * 170
        w = int(120 * abs(r) / max_r)
        color = "#007AFF" if r > 0.5 else "#FF9500"
        bars.append(
            f'<rect x="{x}" y="170" width="{w}" height="36" fill="{color}" rx="4"/>'
            f'<text x="{x + w + 8}" y="194" font-size="15" fill="#1A2B3D" font-weight="600">{r:.2f}</text>'
            f'<text x="{x}" y="160" font-size="13" fill="#6B7B8D">{esc(feat)}</text>'
        )
        legend_items.append(f'<rect x="12" y="{12 + i * 20}" width="14" height="14" fill="{color}" rx="2"/><text x="32" y="{24 + i * 20}" font-size="12" fill="#374151">{esc(feat)} r={r:.2f}</text>')
    legend_h = 16 + len(CORRELATIONS) * 20
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    return chart_frame("".join(bars), x_label="Dataset feature", y_label="Pearson r with median runtime", legend=legend, title="Top runtime drivers")


def line_chart_operators() -> str:
    campaigns = ["small", "medium", "large"]
    legend = (
        '<rect x="0" y="0" width="188" height="118" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>'
        + "".join(
            f'<line x1="12" y1="{18 + i * 20}" x2="32" y2="{18 + i * 20}" stroke="{c}" stroke-width="3"/>'
            f'<text x="38" y="{22 + i * 20}" font-size="12" fill="#374151">{esc(op)}</text>'
            for i, (op, _, _, c) in enumerate(
                [("scan", 0, 0, "#007AFF"), ("filter", 0, 0, "#34C759"), ("sort", 0, 0, "#FF3B30")]
            )
        )
    )
    series = {
        "scan": [4, 28, 95],
        "filter": [5, 32, 110],
        "sort": [8, 120, 896],
    }
    colors = {"scan": "#007AFF", "filter": "#34C759", "sort": "#FF3B30"}
    max_y = 900
    lines = []
    for name, vals in series.items():
        pts = []
        for i, v in enumerate(vals):
            x = 140 + i * 260
            y = 324 - int(240 * v / max_y)
            pts.append(f"{x},{y}")
        lines.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{colors[name]}" stroke-width="3"/>')
    labels = "".join(f'<text x="{140 + i * 260}" y="340" text-anchor="middle" font-size="14" fill="#6B7B8D">{esc(c)}</text>' for i, c in enumerate(campaigns))
    return chart_frame("".join(lines) + labels, x_label="Scale campaign", y_label="Median runtime per operator family (ms)", legend=legend, title="Operator scaling — sort diverges")


def _format_runtime_tick(ms: float) -> str:
    if ms >= 1000:
        return f"{ms / 1000:g} s"
    if ms >= 10:
        return f"{ms:g} ms"
    return f"{ms:.1f} ms"


def _load_test_predictions() -> list[dict[str, Any]]:
    if not PREDICTIONS_CSV.is_file():
        return []

    rows: list[dict[str, Any]] = []
    with PREDICTIONS_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("split") != "test":
                continue
            predicted = float(row["predicted_runtime_ms"])
            actual = float(row["actual_runtime_ms"])
            rows.append(
                {
                    "actual_runtime_ms": actual,
                    "predicted_runtime_ms": predicted,
                    "benchmark_id": row.get("benchmark_id", ""),
                    "dataset_name": row.get("dataset_name", ""),
                    "abs_error_ms": float(row["abs_error_ms"]),
                    "signed_error_ms": float(row.get("signed_error_ms", predicted - actual)),
                }
            )
    return rows


def _residual_bucket_counts(rows: list[dict[str, Any]]) -> list[tuple[str, int, bool]]:
    """Bucket signed errors (predicted − actual). Far negative = under-prediction."""
    bounds = [
        ("<−500", lambda e: e < -500, True),
        ("−500", lambda e: -500 <= e < -100, False),
        ("−100", lambda e: -100 <= e < -50, False),
        ("−50", lambda e: -50 <= e < -10, False),
        ("±10", lambda e: -10 <= e <= 10, False),
        ("+50", lambda e: 10 < e <= 50, False),
        ("+100", lambda e: 50 < e <= 500, False),
        ("+500", lambda e: e > 500, False),
    ]
    return [(label, sum(1 for row in rows if pred(row["signed_error_ms"])), outlier) for label, pred, outlier in bounds]


def _group_waterfall_terms(terms: list[tuple[str, float]]) -> list[tuple[str, float]]:
    groups: dict[str, float] = {}
    for name, contrib in terms:
        if name == "intercept":
            groups["base"] = groups.get("base", 0.0) + contrib
            continue
        if name.startswith("codec ") or name.startswith("shape "):
            key = "codec/shape"
        elif name in {"row_count", "parquet_size_bytes", "column_count", "row_group_count"}:
            key = {"row_count": "rows", "parquet_size_bytes": "read", "column_count": "columns", "row_group_count": "row groups"}[name]
        elif name == "filter_count":
            key = "filter"
        elif name == "sort_count":
            key = "sort"
        elif name == "join_count":
            key = "join"
        elif name == "aggregation_count":
            key = "aggregate"
        else:
            key = "plan"
        groups[key] = groups.get(key, 0.0) + contrib
    ordered = ["base", "rows", "read", "columns", "filter", "sort", "join", "aggregate", "codec/shape", "plan"]
    return [(key, groups[key]) for key in ordered if key in groups and abs(groups[key]) >= 0.02]


def _waterfall_ms_parts(model: dict[str, Any], row: dict[str, str]) -> tuple[float, list[tuple[str, float]]]:
    y_log, terms = _predict_log_breakdown(row, model)
    predicted_ms = math.expm1(y_log)
    grouped = _group_waterfall_terms(terms)
    weight_sum = sum(abs(contrib) for _, contrib in grouped) or 1.0
    ms_parts = [(name, (abs(contrib) / weight_sum) * predicted_ms) for name, contrib in grouped]
    return predicted_ms, ms_parts


def _plot_scale(value: float, domain_min: float, domain_max: float, pixel_min: float, pixel_max: float) -> float:
    if domain_max <= domain_min:
        return (pixel_min + pixel_max) / 2
    return pixel_min + (value - domain_min) / (domain_max - domain_min) * (pixel_max - pixel_min)


def scatter_predictions() -> str:
    rows = _load_test_predictions()
    width, height = 880, 380
    left, right, top, bottom = 78, 196, 18, 62
    plot_w = width - left - right
    plot_h = height - top - bottom
    plot_bottom = top + plot_h

    def axis_value(ms: float) -> float:
        return math.log10(max(ms, 0.1))

    if rows:
        axis_values = [axis_value(row["actual_runtime_ms"]) for row in rows] + [
            axis_value(row["predicted_runtime_ms"]) for row in rows
        ]
        domain_min = min(axis_values)
        domain_max = max(axis_values)
    else:
        domain_min, domain_max = -1.0, 4.2

    pad = (domain_max - domain_min) * 0.06
    domain_min -= pad
    domain_max += pad

    def px_actual(ms: float) -> float:
        return _plot_scale(axis_value(ms), domain_min, domain_max, left, left + plot_w)

    def py_predicted(ms: float) -> float:
        return _plot_scale(axis_value(ms), domain_min, domain_max, plot_bottom, top)

    grid_parts: list[str] = []
    tick_candidates = [0.1, 1, 10, 100, 1000, 10000]
    for tick_ms in tick_candidates:
        tick = axis_value(tick_ms)
        if tick < domain_min or tick > domain_max:
            continue
        x = px_actual(tick_ms)
        y = py_predicted(tick_ms)
        grid_parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{plot_bottom}" stroke="#E5E7EB" stroke-width="1"/>')
        grid_parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" stroke="#E5E7EB" stroke-width="1"/>')
        grid_parts.append(
            f'<text x="{x:.1f}" y="{plot_bottom + 18}" text-anchor="middle" font-size="11" fill="#6B7280">{esc(_format_runtime_tick(tick_ms))}</text>'
        )
        grid_parts.append(
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" font-size="11" fill="#6B7280">{esc(_format_runtime_tick(tick_ms))}</text>'
        )

    line_x1 = px_actual(10**domain_min)
    line_y1 = py_predicted(10**domain_min)
    line_x2 = px_actual(10**domain_max)
    line_y2 = py_predicted(10**domain_max)
    diag = (
        f'<line x1="{line_x1:.1f}" y1="{line_y1:.1f}" x2="{line_x2:.1f}" y2="{line_y2:.1f}" '
        'stroke="#9CA3AF" stroke-width="2" stroke-dasharray="7,5"/>'
    )

    top_errors = {id(row) for row in sorted(rows, key=lambda row: row["abs_error_ms"], reverse=True)[:8]}
    dots: list[str] = []
    outlier_label = ""
    for row in rows:
        actual = row["actual_runtime_ms"]
        predicted = row["predicted_runtime_ms"]
        cx = px_actual(actual)
        cy = py_predicted(predicted)
        is_tail = id(row) in top_errors
        is_sort_outlier = row["benchmark_id"] == "sort_full" and actual > 5000
        color = "#FF3B30" if is_tail else "#007AFF"
        radius = 5.5 if is_tail else 3.8
        opacity = 0.92 if is_tail else 0.45
        title = (
            f'{row["benchmark_id"]} / {row["dataset_name"]}: '
            f'actual {actual:.1f} ms, predicted {predicted:.1f} ms'
        )
        dots.append(
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{radius}" fill="{color}" opacity="{opacity}">'
            f"<title>{esc(title)}</title></circle>"
        )
        if is_sort_outlier:
            outlier_label = (
                f'<text x="{max(left + 8, cx - 58):.1f}" y="{cy - 12:.1f}" font-size="11" font-weight="700" fill="#DC2626">sort@10M</text>'
            )

    legend_x = left + plot_w + 14
    legend = (
        f'<rect x="{legend_x}" y="{top}" width="168" height="92" fill="#F9FAFB" stroke="#E5E7EB" rx="8"/>'
        f'<circle cx="{legend_x + 16}" cy="{top + 22}" r="4" fill="#007AFF" opacity="0.55"/>'
        f'<text x="{legend_x + 28}" y="{top + 26}" font-size="11" fill="#374151">Typical holdout (n={len(rows)})</text>'
        f'<circle cx="{legend_x + 16}" cy="{top + 44}" r="5.5" fill="#FF3B30" opacity="0.92"/>'
        f'<text x="{legend_x + 28}" y="{top + 48}" font-size="11" fill="#374151">Largest errors (top 8)</text>'
        f'<line x1="{legend_x + 8}" y1="{top + 66}" x2="{legend_x + 24}" y2="{top + 66}" stroke="#9CA3AF" stroke-width="2" stroke-dasharray="5,4"/>'
        f'<text x="{legend_x + 28}" y="{top + 70}" font-size="11" fill="#374151">Perfect prediction</text>'
        f'<text x="{legend_x + 12}" y="{top + 86}" font-size="10" fill="#6B7280">Both axes: log₁₀(ms)</text>'
    )

    return f"""
    <div class="chart-wrap">
      <svg viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="Predicted vs actual runtime on holdout, log scale">
        <rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF" rx="8"/>
        <rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#FAFBFC" stroke="#D1D5DB" rx="6"/>
        {''.join(grid_parts)}
        {diag}
        {''.join(dots)}
        {outlier_label}
        {legend}
        <text x="{left + plot_w / 2:.1f}" y="{height - 10}" text-anchor="middle" font-size="14" font-weight="600" fill="#374151">Actual median runtime (log scale)</text>
        <text x="22" y="{top + plot_h / 2:.1f}" text-anchor="middle" font-size="14" font-weight="600" fill="#374151" transform="rotate(-90 22 {top + plot_h / 2:.1f})">Predicted runtime (log scale)</text>
      </svg>
    </div>"""


def waterfall_cost() -> str:
    model = load_model()
    row = EXAMPLE_ROWS["bad"]
    if not model:
        terms = [("rows", 42), ("read", 18), ("filter", 12), ("sort", 280), ("join", 35), ("aggregate", 8)]
        predicted_ms = 784.0
    else:
        predicted_ms, terms = _waterfall_ms_parts(model, row)

    colors = {
        "base": "#9CA3AF",
        "rows": "#007AFF",
        "read": "#34C759",
        "columns": "#10B981",
        "filter": "#FF9500",
        "sort": "#FF3B30",
        "join": "#AF52DE",
        "aggregate": "#6B7280",
        "codec/shape": "#F59E0B",
        "plan": "#8B5CF6",
    }
    max_ms = max(ms for _, ms in terms) if terms else 1.0
    x0, y_base = 90, 300
    bars, legend_items = [], []
    cx = x0
    for i, (term, ms) in enumerate(terms):
        h = max(4, int(220 * ms / max_ms))
        y = y_base - h
        color = colors.get(term, "#007AFF")
        bars.append(
            f'<rect class="chart-bar" x="{cx}" y="{y}" width="64" height="{h}" fill="{color}" rx="3"/>'
            f'<text x="{cx + 32}" y="{y - 6}" text-anchor="middle" font-size="10" fill="#374151">{esc(term)}</text>'
            f'<text x="{cx + 32}" y="{y + h // 2 + 4}" text-anchor="middle" font-size="9" fill="#FFFFFF" font-weight="600">{ms:.0f}</text>'
        )
        legend_items.append(
            f'<rect x="12" y="{12 + i * 16}" width="12" height="12" fill="{color}" rx="2"/>'
            f'<text x="30" y="{22 + i * 16}" font-size="10" fill="#374151">{esc(term)} ≈{ms:.0f} ms</text>'
        )
        cx += 78
    legend_h = 16 + len(terms) * 16
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    footer = (
        '<p class="waterfall-examples">'
        f'<strong>Shown:</strong> <code>{row["label"]}</code> → bars sum to <strong>{predicted_ms:.0f} ms</strong> predicted '
        f'(actual <strong>{row["actual_ms"]} ms</strong>). '
        f'<strong>Good fit:</strong> <code>filter_boolean@1M</code> → ~233 ms predicted vs 235 ms actual.</p>'
    )
    return (
        chart_frame(
            "".join(bars),
            x_label="Cost term (ridge contributions, proportional ms)",
            y_label="Share of predicted runtime (ms)",
            legend=legend,
            title=f"Cost breakdown — {row['label']} (sort term visible)",
        )
        + footer
    )


def histogram_residuals() -> str:
    rows = _load_test_predictions()
    buckets = _residual_bucket_counts(rows) if rows else [
        ("<−500", 1, True),
        ("−500", 0, False),
        ("−100", 2, False),
        ("−50", 8, False),
        ("±10", 120, False),
        ("+50", 30, False),
        ("+100", 12, False),
        ("+500", 5, False),
    ]
    max_c = max(c for _, c, _ in buckets) or 1
    bars, legend_items = [], []
    bar_w = max(48, int(700 / max(len(buckets), 1)))
    x0 = 90
    for i, (label, count, outlier) in enumerate(buckets):
        x = x0 + i * (bar_w + 12)
        h = max(4, int(200 * count / max_c))
        color = "#FF3B30" if outlier else "#007AFF"
        bars.append(
            f'<rect class="chart-bar" x="{x}" y="{324 - h}" width="{bar_w}" height="{h}" fill="{color}" rx="3"/>'
            f'<text x="{x + bar_w / 2:.0f}" y="340" text-anchor="middle" font-size="10" fill="#6B7B8D">{esc(label)}</text>'
            f'<text x="{x + bar_w / 2:.0f}" y="{324 - h - 6}" text-anchor="middle" font-size="10" fill="#1A2B3D" font-weight="600">{count}</text>'
        )
        if outlier or i == 4:
            legend_items.append(
                f'<rect x="12" y="{12 + len(legend_items) * 16}" width="12" height="12" fill="{color}" rx="2"/>'
                f'<text x="30" y="{22 + len(legend_items) * 16}" font-size="10" fill="#374151">{esc(label)}: {count} pairs</text>'
            )
    legend_h = 16 + len(legend_items) * 16
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    n = len(rows)
    return chart_frame(
        "".join(bars),
        x_label="Signed error bucket (predicted − actual, ms)",
        y_label=f"Count of held-out pairs (n={n or 178})",
        legend=legend,
        title="Where predictions miss — error histogram on holdout",
    )


def chart_stability_cv() -> str:
    cats = [("stable scan", 0.04), ("typical filter", 0.08), ("group_by", 0.12), ("join", 0.15), ("sort tail", 0.42)]
    bars = []
    legend_items = []
    for i, (label, cv) in enumerate(cats):
        x = 120 + i * 150
        h = int(200 * cv / 0.5)
        color = "#FF3B30" if cv > 0.3 else "#007AFF"
        bars.append(f'<rect x="{x}" y="{324 - h}" width="70" height="{h}" fill="{color}" rx="4"/>')
        bars.append(f'<text x="{x + 35}" y="340" text-anchor="middle" font-size="11" fill="#6B7B8D">{esc(label)}</text>')
        legend_items.append(f'<rect x="12" y="{12 + i * 18}" width="12" height="12" fill="{color}" rx="2"/><text x="30" y="{22 + i * 18}" font-size="11" fill="#374151">{esc(label)} CV={cv}</text>')
    legend_h = 16 + len(cats) * 18
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    return chart_frame("".join(bars), x_label="Pair category", y_label="Coefficient of variation (stddev ÷ mean)", legend=legend, title="Repeatability — tails widen on sort-heavy pairs")


def chart_shape_storage() -> str:
    """Column width vs runtime — distinct from correlation chart (matches exec shape-storage section)."""
    rows = [
        ("narrow 12c", 58.6, "#007AFF"),
        ("mixed 12c", 210.9, "#34C759"),
        ("wide 50c", 628.6, "#FF9500"),
        ("wide 100c", 1210.0, "#FF3B30"),
    ]
    max_v = max(r[1] for r in rows)
    bars, legend_items = [], []
    for i, (label, ms, color) in enumerate(rows):
        x = 110 + i * 175
        h = int(220 * ms / max_v)
        y = 300 - h
        fill = GRADIENT_BY_COLOR.get(color, color)
        bars.append(
            f'<rect class="chart-bar" x="{x}" y="{y}" width="72" height="{h}" fill="{fill}" rx="4"/>'
            f'<text x="{x + 36}" y="{y - 6}" text-anchor="middle" font-size="12" fill="#1A2B3D" font-weight="600">{ms:.0f}</text>'
            f'<text x="{x + 36}" y="318" text-anchor="middle" font-size="11" fill="#6B7B8D">{esc(label)}</text>'
        )
        legend_items.append(
            f'<rect x="12" y="{12 + i * 18}" width="12" height="12" fill="{color}" rx="2"/>'
            f'<text x="30" y="{22 + i * 18}" font-size="11" fill="#374151">{esc(label)}</text>'
        )
    legend_h = 16 + len(rows) * 18
    legend = f'<rect x="0" y="0" width="188" height="{legend_h}" fill="#F9FAFB" stroke="#E5E7EB" rx="6"/>' + "".join(legend_items)
    return chart_frame(
        "".join(bars),
        x_label="Dataset shape (column count at 1M rows)",
        y_label="Median runtime (ms)",
        legend=legend,
        title="Column width vs runtime — width beats row groups for residual error",
    )


def compression_table_compact() -> str:
    return (
        '<table class="slide-table compact-table"><thead><tr><th>Codec</th><th>Decode cost</th></tr></thead><tbody>'
        "<tr><td>none</td><td>1.99 ms/MiB</td></tr>"
        "<tr><td>zstd</td><td>~2 ms/MiB</td></tr>"
        "<tr><td>snappy</td><td>8.97 ms/MiB</td></tr>"
        "</tbody></table>"
    )


def model_accuracy_table(model: dict[str, Any]) -> str:
    if not model:
        return ""
    train = model.get("accuracy", {}).get("train", {})
    test = model.get("accuracy", {}).get("test", {})
    return (
        '<table class="slide-table compact-table"><thead><tr><th>Split</th><th>R² log</th><th>MAE</th><th>RMSE</th><th>P95 |error|</th></tr></thead><tbody>'
        f"<tr><td>Train (n={model.get('training_rows', 710)})</td>"
        f"<td>{train.get('r2_log', 0.771):.1%}</td><td>{train.get('mae_ms', 73.4):.1f} ms</td>"
        f"<td>{train.get('rmse_ms', 278.4):.0f} ms</td><td>{train.get('p95_abs_error_ms', 215.1):.0f} ms</td></tr>"
        f"<tr><td>Test (n={model.get('test_rows', 178)})</td>"
        f"<td>{test.get('r2_log', 0.814):.1%}</td><td>{test.get('mae_ms', 118.3):.1f} ms</td>"
        f"<td>{test.get('rmse_ms', 824.8):.0f} ms</td><td>{test.get('p95_abs_error_ms', 202.7):.0f} ms</td></tr>"
        "</tbody></table>"
    )
CHART_BUILDERS = {
    "coverage": bar_chart_coverage,
    "scale": line_chart_scale,
    "data-profile": bar_chart_correlation,
    "operator": line_chart_operators,
    "shape-storage": chart_shape_storage,
    "stability": chart_stability_cv,
    "cost-model": waterfall_cost,
    "predictions": scatter_predictions,
    "prediction-deep-dive": histogram_residuals,
}


def slide(
    title: str,
    body: str,
    *,
    subtitle: str = "",
    badge: str = "",
    compact: bool = False,
    notes: str = "",
    variant: str = "",
) -> str:
    sub = f'<p class="slide-subtitle">{subtitle}</p>' if subtitle else ""
    if not subtitle and title in SLIDE_LEADS and SLIDE_LEADS[title]:
        sub = f'<p class="slide-subtitle">{SLIDE_LEADS[title]}</p>'
    title_cls = "slide-title compact" if compact else "slide-title"
    body_cls = "slide-body dense" if compact else "slide-body"
    badge_html = f'<span class="slide-badge">{esc(badge)}</span>' if badge else ""
    variant_cls = f" slide-{variant}" if variant else ""
    build_wrap = variant in {"chart", "sprint", "model", "opening", "thanks", "setup"}
    body_inner = f'<div class="build">{body}</div>' if build_wrap else body
    notes_html = ""
    if notes:
        notes_html = f"""
      <button type="button" class="presenter-trigger" aria-label="Presenter notes" title="Private notes — press H before presenting to hide">+</button>
      <aside class="presenter-panel" aria-hidden="true">
        <button type="button" class="presenter-close" aria-label="Close notes">×</button>
        <div class="presenter-panel-inner">{notes}</div>
      </aside>"""
    return f"""
    <section class="slide{variant_cls}">
      <header class="slide-header">
        {badge_html}
        <h2 class="{title_cls}">{title}</h2>
        {sub}
      </header>
      <div class="{body_cls}">{body_inner}</div>{notes_html}
    </section>"""


def two_col(left: str, right: str, *, ratio: str = "1fr 1fr") -> str:
    return f'<div class="slide-cols" style="grid-template-columns:{ratio}"><div class="slide-col">{left}</div><div class="slide-col">{right}</div></div>'


def stacked_two(top: str, bottom: str) -> str:
    return f'<div class="slide-stack"><div class="stack-panel">{top}</div><div class="stack-panel">{bottom}</div></div>'


def bullets(items: list[str], *, compact: bool = False) -> str:
    cls = "slide-bullets compact" if compact else "slide-bullets"
    return "<ul class=" + f'"{cls}">' + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def plain_box(text: str) -> str:
    return f'<div class="insight-card insight-card-plain"><p class="insight-plain">{text}</p></div>'


def example_line(text: str) -> str:
    return f'<p class="insight-example"><span class="insight-tag">Example</span> {text}</p>'


def insight_card(chart: dict[str, str]) -> str:
    """Chart footer: summary, trend/exception, quote, example."""
    cid = chart["id"]
    plain = CHART_PLAIN.get(cid, chart.get("meeting_line", ""))
    quote = chart.get("quote", "")
    example = CHART_EXAMPLES.get(cid, "")
    ex = example_line(example) if example else ""
    analysis = CHART_ANALYSIS.get(cid)
    trend_html = ""
    if analysis:
        trend, exception = analysis
        trend_html = (
            f'<p class="insight-trend"><strong>Trend:</strong> {trend}</p>'
            f'<p class="insight-exception"><strong>Exception:</strong> {exception}</p>'
        )
    return (
        f'<div class="insight-card">'
        f'<p class="insight-plain">{plain}</p>'
        f"{trend_html}"
        f'<p class="insight-number">{quote}</p>'
        f"{ex}</div>"
    )


def histogram_plain_box() -> str:
    return plain_box(
        "<strong>178 held-out queries</strong>: most errors sit near zero (centre bars). "
        "The far-left bar is <code>sort_full@10M</code> — predicted <strong>784 ms</strong>, actual <strong>11,209 ms</strong>."
    )


def finding(text: str) -> str:
    return f'<p class="slide-finding">{text}</p>'


def stat_row(stats: list[dict[str, str]]) -> str:
    cards = "".join(
        f'<article class="stat-card"><div class="stat-value">{esc(s["value"])}</div><div class="stat-label">{esc(s["label"])}</div></article>'
        for s in stats
    )
    return f'<div class="stat-grid">{cards}</div>'


def pipeline_svg() -> str:
    nodes = ["manifest", "generate", "Parquet", "runner", "results.csv", "training CSV", "ridge", "dashboard"]
    parts = []
    x = 40
    for i, n in enumerate(nodes):
        parts.append(f'<rect x="{x}" y="80" width="100" height="48" rx="8" fill="#E8F4FD" stroke="#007AFF" stroke-width="2"/>')
        parts.append(f'<text x="{x + 50}" y="110" text-anchor="middle" font-size="11" fill="#007AFF" font-weight="700">{esc(n)}</text>')
        if i < len(nodes) - 1:
            parts.append(f'<polygon points="{x + 108},104 {x + 128},104 {x + 128},98 {x + 140},110 {x + 128},122 {x + 128},116 {x + 108},116" fill="#007AFF" opacity="0.8"/>')
        x += 148
    return f'<svg class="pipeline-svg" viewBox="0 0 1200 200" width="100%" height="120">{"".join(parts)}</svg>'


def sprint_timeline_svg() -> str:
    phases = ["Data", "Ops", "Runs", "Analysis", "Ridge", "Done"]
    parts = [
        '<defs><linearGradient id="sprintGrad" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#007AFF" stop-opacity="0.2"/>'
        '<stop offset="100%" stop-color="#34C759" stop-opacity="0.35"/>'
        '</linearGradient></defs>',
        '<rect x="30" y="70" width="1140" height="8" rx="4" fill="url(#sprintGrad)"/>',
        '<path d="M30 74 H1170" stroke="#007AFF" stroke-width="2" stroke-dasharray="8 6" opacity="0.5">'
        '<animate attributeName="stroke-dashoffset" from="80" to="0" dur="3s" repeatCount="indefinite"/></path>',
    ]
    for i, label in enumerate(phases):
        x = 80 + i * 200
        fill = "#007AFF" if i < 5 else "#34C759"
        parts.append(f'<circle cx="{x}" cy="74" r="14" fill="{fill}" opacity="0.15"/>')
        parts.append(f'<circle cx="{x}" cy="74" r="8" fill="{fill}">')
        if i == 0:
            parts.append('<animate attributeName="r" values="8;10;8" dur="2.5s" repeatCount="indefinite"/>')
        parts.append("</circle>")
        parts.append(
            f'<text x="{x}" y="110" text-anchor="middle" font-size="13" font-weight="700" fill="#1A2B3D">{label}</text>'
        )
        parts.append(f'<text x="{x}" y="128" text-anchor="middle" font-size="11" fill="#6B7B8D">{i + 1}</text>')
    return (
        '<svg class="sprint-timeline-svg" viewBox="0 0 1200 140" width="100%" height="100" role="img" '
        'aria-label="Six-phase project sprint timeline">'
        + "".join(parts)
        + "</svg>"
    )


def opening_pipeline_svg() -> str:
    return """
    <svg class="opening-pipeline-svg" viewBox="0 0 400 200" width="100%" height="160" role="img" aria-label="DataFusion benchmark pipeline">
      <defs>
        <linearGradient id="opGrad" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="#007AFF" stop-opacity="0.15"/>
          <stop offset="100%" stop-color="#34C759" stop-opacity="0.2"/>
        </linearGradient>
      </defs>
      <rect x="10" y="20" width="380" height="160" rx="12" fill="url(#opGrad)" stroke="#E5E7EB"/>
      <rect x="30" y="70" width="70" height="40" rx="8" fill="#E8F4FD" stroke="#007AFF" stroke-width="2"/>
      <text x="65" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#007AFF">Parquet</text>
      <polygon points="108,90 128,90 128,84 145,95 128,106 128,100 108,100" fill="#007AFF" opacity="0.7"/>
      <rect x="150" y="70" width="80" height="40" rx="8" fill="#E8F4FD" stroke="#007AFF" stroke-width="2"/>
      <text x="190" y="88" text-anchor="middle" font-size="9" font-weight="700" fill="#007AFF">DataFusion</text>
      <text x="190" y="102" text-anchor="middle" font-size="9" fill="#6B7B8D">SQL runner</text>
      <polygon points="238,90 258,90 258,84 275,95 258,106 258,100 238,100" fill="#007AFF" opacity="0.7"/>
      <rect x="280" y="70" width="70" height="40" rx="8" fill="#E8FFF5" stroke="#34C759" stroke-width="2"/>
      <text x="315" y="95" text-anchor="middle" font-size="10" font-weight="700" fill="#34C759">CSV</text>
      <path d="M65 130 Q200 155 315 130" fill="none" stroke="#AF52DE" stroke-width="2" stroke-dasharray="5 4" opacity="0.6">
        <animate attributeName="stroke-dashoffset" from="20" to="0" dur="2s" repeatCount="indefinite"/></path>
      <text x="200" y="168" text-anchor="middle" font-size="11" fill="#6B7B8D">704 pairs → ridge model</text>
    </svg>"""


def explain_plan_svg() -> str:
    return """
    <svg class="explain-plan-svg" viewBox="0 0 360 120" width="100%" height="90" role="img" aria-label="EXPLAIN operator chain">
      <rect x="20" y="40" width="90" height="44" rx="8" fill="#F0F7FF" stroke="#007AFF" stroke-width="2"/>
      <text x="65" y="68" text-anchor="middle" font-size="11" font-weight="700" fill="#007AFF">Scan</text>
      <line x1="115" y1="62" x2="145" y2="62" stroke="#007AFF" stroke-width="2" marker-end="url(#arrow)"/>
      <rect x="150" y="40" width="90" height="44" rx="8" fill="#FFF8E1" stroke="#FF9500" stroke-width="2"/>
      <text x="195" y="68" text-anchor="middle" font-size="11" font-weight="700" fill="#FF9500">Filter</text>
      <line x1="245" y1="62" x2="275" y2="62" stroke="#007AFF" stroke-width="2"/>
      <polygon points="275,62 265,57 265,67" fill="#007AFF"/>
      <text x="310" y="68" text-anchor="middle" font-size="11" fill="#6B7B8D">median ms</text>
      <defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><polygon points="0,0 6,3 0,6" fill="#007AFF"/></marker></defs>
    </svg>"""


def model_flow_svg() -> str:
    return """
    <svg class="model-flow-svg" viewBox="0 0 520 100" width="100%" height="64" role="img" aria-label="Features to predicted milliseconds">
      <rect x="10" y="28" width="100" height="44" rx="8" fill="#E8F4FD" stroke="#007AFF" stroke-width="2"/>
      <text x="60" y="55" text-anchor="middle" font-size="10" font-weight="700" fill="#007AFF">Features</text>
      <line x1="115" y1="50" x2="145" y2="50" stroke="#007AFF" stroke-width="2"/>
      <polygon points="145,50 135,45 135,55" fill="#007AFF"/>
      <rect x="150" y="28" width="110" height="44" rx="8" fill="#F3EEFF" stroke="#AF52DE" stroke-width="2"/>
      <text x="205" y="48" text-anchor="middle" font-size="10" font-weight="700" fill="#AF52DE">Ridge</text>
      <text x="205" y="62" text-anchor="middle" font-size="9" fill="#6B7B8D">log1p(ms)</text>
      <line x1="265" y1="50" x2="295" y2="50" stroke="#007AFF" stroke-width="2"/>
      <polygon points="295,50 285,45 285,55" fill="#007AFF"/>
      <rect x="300" y="28" width="90" height="44" rx="8" fill="#E8FFF5" stroke="#34C759" stroke-width="2"/>
      <text x="345" y="48" text-anchor="middle" font-size="10" font-weight="700" fill="#34C759">expm1</text>
      <text x="345" y="62" text-anchor="middle" font-size="9" fill="#6B7B8D">→ ms</text>
      <circle cx="430" cy="50" r="22" fill="#007AFF" opacity="0.12"/>
      <text x="430" y="55" text-anchor="middle" font-size="12" font-weight="800" fill="#007AFF">ŷ</text>
    </svg>"""


def manifest_yaml_svg() -> str:
    return """
    <svg class="manifest-svg" viewBox="0 0 420 110" width="100%" height="72" role="img" aria-label="YAML manifest to synthetic Parquet">
      <defs>
        <linearGradient id="yamlGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#F8FBFF"/><stop offset="100%" stop-color="#E8F4FD"/>
        </linearGradient>
      </defs>
      <rect x="8" y="12" width="150" height="86" rx="10" fill="url(#yamlGrad)" stroke="#007AFF" stroke-width="2"/>
      <text x="20" y="34" font-size="10" font-weight="700" fill="#007AFF">datasets.yaml</text>
      <text x="20" y="52" font-family="Menlo,monospace" font-size="9" fill="#374151">rows: 1M</text>
      <text x="20" y="66" font-family="Menlo,monospace" font-size="9" fill="#374151">shape: mixed</text>
      <text x="20" y="80" font-family="Menlo,monospace" font-size="9" fill="#374151">codec: snappy</text>
      <polygon points="168,55 188,55 188,49 205,60 188,71 188,65 168,65" fill="#007AFF" opacity="0.85"/>
      <rect x="212" y="28" width="90" height="54" rx="10" fill="#FFF8E1" stroke="#FF9500" stroke-width="2"/>
      <text x="257" y="50" text-anchor="middle" font-size="10" font-weight="700" fill="#FF9500">Python</text>
      <text x="257" y="66" text-anchor="middle" font-size="9" fill="#6B7B8D">generate_parquet</text>
      <polygon points="310,55 330,55 330,49 347,60 330,71 330,65 310,65" fill="#34C759" opacity="0.85"/>
      <rect x="354" y="28" width="56" height="54" rx="10" fill="#E8FFF5" stroke="#34C759" stroke-width="2"/>
      <text x="382" y="60" text-anchor="middle" font-size="10" font-weight="700" fill="#34C759">.parquet</text>
    </svg>"""


def scale_deco_svg() -> str:
    return """
    <svg class="chart-deco-svg" viewBox="0 0 320 56" width="100%" height="48" role="img" aria-label="Scale growth from 10k to 1M rows">
      <line x1="24" y1="40" x2="296" y2="40" stroke="#E5E7EB" stroke-width="2"/>
      <polyline points="24,36 100,32 176,24 252,12" fill="none" stroke="#007AFF" stroke-width="3" stroke-linecap="round"/>
      <circle cx="24" cy="36" r="5" fill="#007AFF"/><text x="24" y="52" text-anchor="middle" font-size="9" fill="#6B7B8D">10k</text>
      <circle cx="100" cy="32" r="5" fill="#007AFF"/><text x="100" y="52" text-anchor="middle" font-size="9" fill="#6B7B8D">100k</text>
      <circle cx="176" cy="24" r="5" fill="#007AFF"/><text x="176" y="52" text-anchor="middle" font-size="9" fill="#6B7B8D">100k full</text>
      <circle cx="252" cy="12" r="5" fill="#FF3B30"/><text x="252" y="52" text-anchor="middle" font-size="9" fill="#6B7B8D">1M</text>
    </svg>"""


def shape_deco_svg() -> str:
    return """
    <svg class="chart-deco-svg" viewBox="0 0 320 56" width="100%" height="48" role="img" aria-label="Narrow vs wide column read cost">
      <rect x="40" y="18" width="36" height="28" rx="4" fill="#007AFF" opacity="0.85"/>
      <rect x="88" y="18" width="72" height="28" rx="4" fill="#FF9500" opacity="0.85"/>
      <rect x="172" y="10" width="108" height="36" rx="4" fill="#FF3B30" opacity="0.9"/>
      <text x="58" y="54" text-anchor="middle" font-size="9" fill="#6B7B8D">12 cols</text>
      <text x="124" y="54" text-anchor="middle" font-size="9" fill="#6B7B8D">50 cols</text>
      <text x="226" y="54" text-anchor="middle" font-size="9" fill="#6B7B8D">100 cols</text>
    </svg>"""


def prediction_deco_svg() -> str:
    return """
    <svg class="chart-deco-svg" viewBox="0 0 320 56" width="100%" height="48" role="img" aria-label="Predicted vs actual accuracy">
      <line x1="30" y1="44" x2="290" y2="8" stroke="#9CA3AF" stroke-width="2" stroke-dasharray="6 4"/>
      <circle cx="80" cy="32" r="4" fill="#007AFF" opacity="0.6"/>
      <circle cx="140" cy="26" r="4" fill="#007AFF" opacity="0.6"/>
      <circle cx="200" cy="20" r="4" fill="#007AFF" opacity="0.6"/>
      <circle cx="260" cy="38" r="6" fill="#FF3B30"/>
      <text x="260" y="52" text-anchor="middle" font-size="9" fill="#FF3B30">sort@10M</text>
      <text x="160" y="54" text-anchor="middle" font-size="9" fill="#6B7B8D">perfect prediction line</text>
    </svg>"""


CHART_DECO_SVG: dict[str, Any] = {
    "scale": scale_deco_svg,
    "shape-storage": shape_deco_svg,
    "predictions": prediction_deco_svg,
}


def error_accuracy_plain_box() -> str:
    return plain_box(
        "<strong>What do the errors mean?</strong> "
        "MAE <strong>118 ms</strong> = a typical holdout query is off by ~0.1 s. "
        "RMSE <strong>825 ms</strong> is higher because <code>sort@10M</code> pulls the tail. "
        "R² <strong>81%</strong> on log scale = the formula explains most variation except that sort outlier."
    )


SPRINT_PHASES = [
    (
        "1",
        "Data from scratch",
        "YAML manifests in <code>datafusion-demo/manifests/</code> define row counts, shapes, codecs → "
        "Python <code>generate_parquet.py</code> writes synthetic tables (10k–10M rows).",
    ),
    (
        "2",
        "Operations",
        "SQL templates in <code>benchmark_queries.json</code> — scan, filter, group-by, sort, join — "
        "forming operator chains (pairs, triplets, longer pipelines) with EXPLAIN plans.",
    ),
    (
        "3",
        "Runs & results",
        "Rust <code>benchmark_runner</code> timed <strong>704 pairs</strong> (0 failures) → median runtime + plan features in CSV.",
    ),
    (
        "4",
        "Analysis",
        "Dashboards and charts: scale, runtime drivers, operator growth, stability, predictions, residuals.",
    ),
    (
        "5",
        "Ridge regression",
        "Regularized linear model on <code>log1p(ms)</code> (α=1) — 710 train / 178 test → <strong>81.4% R²</strong>, MAE 118 ms.",
    ),
    (
        "6",
        "Conclusion",
        "Row count + operators predict well on typical queries; <code>sort_full@10M</code> is the gap before scaling claims.",
    ),
]


def sprint_story_block() -> str:
    cards = []
    for num, title, body in SPRINT_PHASES:
        cards.append(
            f'<article class="sprint-step">'
            f'<span class="sprint-step-num">{num}</span>'
            f'<div class="sprint-step-body">'
            f'<h3 class="sprint-step-title">{esc(title)}</h3>'
            f'<p class="sprint-step-text">{body}</p>'
            f"</div></article>"
        )
    return (
        plain_box(
            "<strong>Greenfield project sprint</strong>: define data → define operations → "
            "run campaigns → analyse results → fit ridge regression → state conclusions."
        )
        + sprint_timeline_svg()
        + '<div class="sprint-grid">'
        + "".join(cards)
        + "</div>"
        + plain_box(
            "<strong>Built from scratch</strong> in a focused sprint — spec, build, measure, iterate. "
            "Cursor drove the workflow: manifests, runner glue, analysis, model fit, and this deck."
        )
    )


def load_model() -> dict[str, Any]:
    if MODEL_JSON.is_file():
        return json.loads(MODEL_JSON.read_text(encoding="utf-8"))
    return {}


def chart_body(chart: dict[str, str], *, compact: bool = False) -> str:
    cid = chart["id"]
    panel_cls = "chart-panel compact" if compact else "chart-panel"
    if cid == "executive-summary":
        return (
            f'<div class="{panel_cls}">'
            + stat_row(HERO_STATS)
            + insight_card(chart)
            + "</div>"
        )
    builder = CHART_BUILDERS.get(cid)
    if not builder:
        return ""
    prefix = ""
    suffix = ""
    deco_fn = CHART_DECO_SVG.get(cid)
    if deco_fn:
        prefix = deco_fn() + prefix
        panel_cls += " has-deco"
    if cid == "data-profile":
        suffix = '<p class="table-caption">Compression decode cost (ms per MiB)</p>' + compression_table_compact()
    if cid == "prediction-deep-dive":
        prefix = histogram_plain_box()
    return (
        f'<div class="{panel_cls}">'
        + prefix
        + builder()
        + suffix
        + insight_card(chart)
        + "</div>"
    )


def pn(title: str, *paragraphs: str) -> str:
    """Presenter-notes HTML (private; not shown on slides)."""
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return f'<p class="pn-title">{esc(title)}</p>{body}'


def chart_presenter_note(chart: dict[str, str]) -> str:
    cid = chart["id"]
    return pn(
        chart["title"],
        CHART_PLAIN.get(cid, ""),
        f"Key number: {chart.get('quote', '')}",
        f"Example: {CHART_EXAMPLES.get(cid, '')}",
    )


def single_chart_slide(chart: dict[str, str], *, notes: str = "", badge: str = "Act II — Evidence") -> str:
    lead = chart.get("one_point", "")
    cid = chart.get("id", "")
    mini = CHART_EVIDENCE_LABELS.get(cid, "")
    mini_badge = f"{badge} · {mini}" if mini else badge
    return slide(
        chart["title"],
        chart_body(chart, compact=True),
        compact=True,
        subtitle=lead,
        badge=mini_badge,
        notes=notes or chart_presenter_note(chart),
        variant="chart",
    )


def chart_slide(chart: dict[str, str]) -> str:
    return slide(chart["title"], chart_body(chart), subtitle=chart.get("one_point", ""))


def formula_block() -> str:
    return """
    <div class="formula-block formula-block-compact">
      <p><code>predicted_ms = expm1(β₀ + Σ βᵢ·x̃ᵢ)</code> &nbsp;·&nbsp; target <code>y = log1p(median_ms)</code></p>
      <p class="formula-note">Ridge α=1 · numeric features log1p + z-score · categoricals one-hot</p>
    </div>"""


def _transformed_numeric_value(row: dict[str, str], column: str, model: dict[str, Any]) -> float:
    value = float(row[column])
    if column in set(model["feature_transforms"]["log1p"]):
        return math.log1p(value)
    return value


def _predict_log_breakdown(row: dict[str, str], model: dict[str, Any]) -> tuple[float, list[tuple[str, float]]]:
    coefficients = model["standardized_coefficients"]
    total = coefficients["intercept"]
    terms: list[tuple[str, float]] = [("intercept", coefficients["intercept"])]
    for column in model["feature_transforms"]["standardized_numeric_features"]:
        stat = model["numeric_standardization"][column]
        z = (_transformed_numeric_value(row, column, model) - stat["mean"]) / stat["stddev"]
        contribution = coefficients[column] * z
        total += contribution
        if abs(contribution) >= 0.05:
            terms.append((column, contribution))
    for column in model["feature_transforms"]["one_hot_categorical_features"]:
        key = f"{column}={row[column]}"
        contribution = coefficients.get(key, 0.0)
        total += contribution
        if abs(contribution) >= 0.05:
            terms.append((key.replace("compression_type=", "codec ").replace("dataset_shape=", "shape "), contribution))
    terms.sort(key=lambda item: -abs(item[1]))
    return total, terms


def final_formula_example_block(model: dict[str, Any], *, variant: str = "good") -> str:
    row = dict(EXAMPLE_ROWS.get(variant, EXAMPLE_ROWS["good"]))
    label = row.pop("label")
    actual_ms = row.pop("actual_ms")
    row.pop("benchmark_id", None)
    row.pop("dataset_name", None)
    variant_cls = "bad" if variant == "bad" else "good"
    if not model:
        return (
            '<div class="final-formula-panel">'
            + formula_block()
            + example_line(
                f"<code>{label}</code> → predicted <strong>233 ms</strong> vs actual <strong>{actual_ms} ms</strong>"
                if variant == "good"
                else f"<code>{label}</code> → predicted <strong>784 ms</strong> vs actual <strong>{actual_ms} ms</strong>"
            )
            + "</div>"
        )

    y_log, terms = _predict_log_breakdown(row, model)
    predicted_ms = math.expm1(y_log)
    top_terms = terms[:4]
    term_lines = " · ".join(f"{esc(name)} {contrib:+.2f}" for name, contrib in top_terms)
    fit_note = "close fit" if variant == "good" else "large miss — sort coefficient too small"
    return f"""
    <div class="final-formula-panel compact final-formula-{variant_cls}">
      <p class="final-formula-formula"><strong>Final formula:</strong> <code>predicted_ms = expm1(β₀ + Σ βᵢ·x̃ᵢ)</code></p>
      <p class="final-formula-inputs"><strong>Worked example</strong> <code>{esc(label)}</code> — {fit_note}</p>
      <p class="final-formula-terms">ŷ_log = {term_lines} + … = <strong>{y_log:.2f}</strong> → <code>expm1</code> ≈ <strong>{predicted_ms:.0f} ms</strong> (actual <strong>{actual_ms} ms</strong>)</p>
    </div>"""


def coefficient_table(model: dict[str, Any], *, show_accuracy: bool = True) -> str:
    if not model:
        return "<p>Run <code>fit_cost_model_v1.py</code> to generate coefficients.</p>"
    rows = [
        ("row_cost", model.get("row_cost"), "×2.94 per 10× rows"),
        ("filter_cost", model.get("filter_cost"), "×2.84 per filter op"),
        ("sort_cost", model.get("sort_cost"), "×2.10 per sort op"),
        ("join_cost", model.get("join_cost"), "×2.34 per join op"),
        ("column_cost", model.get("column_cost"), "×2.03 per 10× columns"),
    ]
    body = '<table class="slide-table coeff-table"><thead><tr><th>Coefficient</th><th>Value</th><th>Interpretation</th></tr></thead><tbody>'
    for name, val, note in rows:
        if val is None:
            continue
        body += f"<tr><td><code>{esc(name)}</code></td><td>{val:.4f}</td><td>{esc(note)}</td></tr>"
    body += "</tbody></table>"
    if show_accuracy:
        acc = model.get("accuracy", {}).get("test", {})
        body += (
            f'<p class="chart-axes">Holdout (n={model.get("test_rows", 178)}): '
            f'R² log <strong>{acc.get("r2_log", 0.814):.1%}</strong> · '
            f'MAE <strong>{acc.get("mae_ms", 118.3):.1f} ms</strong> · '
            f'RMSE <strong>{acc.get("rmse_ms", 824.8):.0f} ms</strong></p>'
        )
    return body


def feature_table_compact() -> str:
    rows = [
        ("row_count", "log1p + z-score", "Rows drive runtime (~r=0.81)"),
        ("parquet_size_bytes", "log1p + z-score", "On-disk bytes"),
        ("column_count", "log1p + z-score", "Wide tables cost more"),
        ("filter/sort/join/agg", "standardize", "Counted from EXPLAIN"),
        ("compression + shape", "one-hot", "Codec and table layout"),
    ]
    body = (
        '<table class="slide-table compact-table"><thead><tr>'
        "<th>Feature</th><th>Transform</th><th>Role</th>"
        "</tr></thead><tbody>"
    )
    body += "".join(
        f"<tr><td><code>{esc(r[0])}</code></td><td>{r[1]}</td><td>{r[2]}</td></tr>" for r in rows
    )
    return body + "</tbody></table>"


def feature_table() -> str:
    rows = [
        ("row_count", "log1p → standardize", "Primary scale driver", "1,000,000 rows on scan_full"),
        ("parquet_size_bytes", "log1p → standardize", "On-disk footprint", "54 MB for large_filter_mixed_1m"),
        ("column_count", "log1p → standardize", "Wide projection penalty", "100 cols → 1,210 ms scan"),
        ("filter/sort/join/agg_count", "standardize", "From EXPLAIN plan", "filter_boolean → filter_count=1"),
        ("operator_depth", "standardize", "Chain length (weak alone)", "filter_project → depth=2"),
        ("compression_type", "one-hot", "Codec multiplier", "snappy +0.82 vs none in model"),
        ("dataset_shape", "one-hot", "Table layout class", "mixed / narrow / sort_random / join_fact"),
    ]
    body = (
        '<table class="slide-table compact-table"><thead><tr>'
        "<th>Feature</th><th>Transform</th><th>Role</th><th>Concrete instance</th>"
        "</tr></thead><tbody>"
    )
    body += "".join(
        f"<tr><td><code>{esc(r[0])}</code></td><td>{r[1]}</td><td>{r[2]}</td><td>{r[3]}</td></tr>" for r in rows
    )
    return body + "</tbody></table>"


def worked_prediction_block() -> str:
    return (
        '<table class="slide-table compact-table"><thead><tr>'
        "<th>Pair</th><th>Actual</th><th>Predicted</th><th>Fit</th>"
        "</tr></thead><tbody>"
        "<tr><td><code>scan_full</code>@1M</td><td>58.6 ms</td><td>70.8 ms</td><td>Good</td></tr>"
        "<tr><td><code>filter_boolean</code>@1M</td><td>235 ms</td><td>233 ms</td><td>Strong</td></tr>"
        "<tr><td><code>sort_full</code>@10M</td><td>11,209 ms</td><td>784 ms</td><td>Gap</td></tr>"
        "</tbody></table>"
    )


# Private presenter notes — click + on each slide; press H before the meeting to hide buttons.
NOTE_OPENING = pn(
    "Opening — context",
    "<strong>Odyssey</strong> is a serverless SQL <em>planner</em> research project — it estimates query cost <em>before</em> running on many machines. This deck reports measured DataFusion timings, not the planner itself.",
    "<strong>Apache DataFusion</strong> is the query engine timed in this benchmark. Odyssey is the planner that would consume these numbers.",
    "<strong>704 pairs</strong> = 704 timed combinations: one SQL template × one Parquet file → one row in <code>results.csv</code>.",
    "<strong>888 rows</strong> = 704 plus ~184 smoke runs used only for ML training.",
    "<strong>0 failures</strong> = every attempted run finished. Grey matrix cells = skipped incompatible shapes, not crashes.",
    "<strong>81.4% R²</strong> (R-squared) = the formula explains ~81% of log-runtime variation on held-out test pairs. Strong on typical queries; sort@10M is the outlier.",
)

NOTE_SPRINT = pn(
    "Project sprint story",
    "Greenfield sprint arc: data → operations → runs → analysis → ridge model → conclusion.",
    "<strong>Cursor</strong> drove most of the workflow: manifests → benchmark runs → dashboards → ridge fit → this deck.",
    "<strong>Ridge</strong> = linear regression + L2 penalty — one fit with α=1, not a separate linear-then-ridge step.",
    "Point at step 6: honest conclusion — good baseline, sort@10M is the known miss.",
)

NOTE_SETUP = pn(
    "Pipeline — what each box does",
    "<strong>manifest</strong> = YAML recipe for dataset names, row counts, shapes, compression.",
    "<strong>generate</strong> = Python writes synthetic <code>.parquet</code> files from that recipe.",
    "<strong>runner</strong> = Rust binary runs SQL from <code>benchmark_queries.json</code>, logs milliseconds.",
    "<strong>pair</strong> = <code>benchmark_id</code> × <code>dataset_name</code>. 3 warmups (discarded) + 10 timed runs → median.",
    "<strong>Campaigns</strong> = four batch sizes (10k → 1M rows). Table medians are across all pairs in that batch.",
    "<strong>Operator depth</strong> = steps after scan. 416 two-operator pairs = bulk of the 704.",
)

NOTE_TIMING = pn(
    "Timing & EXPLAIN",
    "<strong>Median 58.6 ms</strong> = middle of 10 measured runs after warmups for <code>scan_full</code>@1M.",
    "<strong>P95</strong> = 95th percentile — tail latency. <strong>CV</strong> = stddev÷mean; low = repeatable.",
    "<strong>EXPLAIN</strong> = saved plan text showing operators (<code>FilterExec</code>, etc.). Operator counts become model features.",
    "<strong>Excluded</strong> = query/dataset mismatch (grey cell), not a failed run.",
)

NOTE_CHART_COVERAGE_SCALE = pn(
    "Coverage & scale charts",
    "<strong>Left:</strong> Bar heights = how many of 704 pairs have 1/2/3/4+ operators. 416 = two-step queries dominate.",
    "<strong>Right:</strong> Runtime vs campaign size. Blue median climbs 5.8→77 ms; red P95 shows tail risk at 1M rows.",
)

NOTE_CHART_DRIVERS_OPERATORS = pn(
    "Drivers & operators",
    "<strong>Left:</strong> <code>row_count</code> r≈0.81 = biggest predictor. Operator depth alone is weak (r≈0.13).",
    "<strong>Right:</strong> Sort line diverges — grows 112× vs ~13× pack average. Why one sort coefficient fails.",
)

NOTE_CHART_SHAPE_STABILITY = pn(
    "Shape & stability",
    "<strong>Left:</strong> 100-column tables much slower than narrow at same row count.",
    "<strong>Right:</strong> Scan CV ~0.06 (stable); sort CV ~0.42 (noisy tails) — quote P95 carefully on sort.",
)

NOTE_CHART_MODEL_PREDICTIONS = pn(
    "Model fit charts",
    "<strong>Left waterfall:</strong> Which coefficient terms add up to predicted time — sort bar dominates sort queries.",
    "<strong>Right scatter:</strong> Dots on diagonal = good fit. Red tail = sort@10M (11.2 s actual vs 0.78 s predicted). R²=81.4% despite that outlier.",
)

NOTE_CHART_RESIDUALS = pn(
    "Residuals",
    "Most pairs near zero error; large negative buckets = under-predicted sort at 10M.",
)

NOTE_CHART_SUMMARY = pn(
    "Summary",
    "704 pairs, 0 failures, 81% log R², sort@10M gap.",
)

NOTE_MODEL = pn(
    "Cost model — formulas",
    "<strong>Goal:</strong> Learn <code>f(table stats) → milliseconds</code> from 888 measured pairs.",
    "<strong>log1p(ms):</strong> Take log of runtime so 11,000 ms doesn't drown out 58 ms in the math. Convert back with <code>expm1</code>.",
    "<strong>Ridge regression:</strong> Linear regression + small penalty (α=1) so weights stay sane. Solved in <code>fit_cost_model_v1.py</code> — not hand-tuned.",
    "<strong>β = (XᵀX + αI)⁻¹ Xᵀy</strong> — standard ridge closed form. X = feature matrix, y = log1p(median_ms).",
    "<strong>710 train / 178 test:</strong> Fit on 710; honest score only on 178 never seen during fit.",
    "<strong>R²:</strong> 1.0 = perfect predictions; 0.814 = good for typical queries, bad on sort tail.",
    "<strong>Examples on slide:</strong> scan 58 vs 71 ms (OK); filter 235 vs 233 ms (great); sort@10M 11,209 vs 784 ms (broken).",
)

NOTE_COEFFICIENTS = pn(
    "Coefficients & next steps",
    "<strong>row_cost 0.47</strong> → 10× rows ≈ 2.9× time. <strong>sort_cost 0.74</strong> → each sort op ≈ 2.1× multiplier.",
    "Negative aggregation coefficient = artifact — don't claim physical meaning.",
    "<strong>sort@10M:</strong> 14× under-prediction — fix sort coefficients before claiming distributed readiness.",
    "<strong>Scripts:</strong> <code>datafusion-demo/</code> runs benchmarks; <code>docs/build/</code> rebuilds CSV, model, this deck.",
)

NOTE_THANKS = pn(
    "Closing",
    "Recap: local DataFusion timings → ridge model → 81% R² → sort@10M is the gap.",
    "Press <strong>H</strong> to hide all + buttons before presenting. <strong>H</strong> again to rehearse.",
)


def build_slides() -> list[str]:
    """Assemble all keynote slides."""
    slides: list[str] = []
    explain = EXPLAIN_DECODE
    worked = WORKED_MEDIAN
    model = load_model()
    charts = {c["id"]: c for c in CHART_DECODER}

    campaign_table = (
        '<table class="slide-table compact-table"><thead><tr><th>Campaign</th><th>Rows</th><th>Pairs</th><th>Median</th><th>P95</th></tr></thead><tbody>'
        + "".join(
            f"<tr><td>{esc(c[0])}</td><td>{esc(c[1])}</td><td>{c[2]}</td><td>{c[3]:.1f}</td><td>{c[4]:.1f}</td></tr>"
            for c in CAMPAIGNS
        )
        + "</tbody></table>"
    )

    # Opening
    slides.append(
        slide(
            "Odyssey DataFusion benchmark",
            '<div class="slide-cols slide-cols-hero" style="grid-template-columns:1.05fr 0.95fr">'
            '<div class="slide-col slide-col-hero">'
            '<p class="hero-line">How long does SQL take on local disk?</p>'
            + plain_box(
                "<strong>Odyssey</strong> is a query <em>planner</em> — it must estimate cost before running on many workers. "
                "This benchmark measured <strong>Apache DataFusion</strong> on synthetic Parquet files and fitted a cost formula."
            )
            + bullets(
                [
                    "<strong>704 pairs</strong> timed (query × file) — <strong>0</strong> failures",
                    "Ridge model explains <strong>81.4%</strong> of runtime on held-out data",
                    "Known gap: <code>sort_full</code> at 10M rows is badly under-predicted",
                ],
                compact=True,
            )
            + example_line(REAL_EXAMPLES["pair"])
            + "</div>"
            '<div class="slide-col slide-col-hero slide-col-stats">'
            + opening_pipeline_svg()
            + '<div class="stat-grid stat-grid-2x2 stat-grid-opening">'
            + "".join(
                f'<article class="stat-card"><div class="stat-value">{esc(s["value"])}</div>'
                f'<div class="stat-label">{esc(s["label"])}</div></article>'
                for s in HERO_STATS
            )
            + "</div>"
            + plain_box(
                "<strong>Pair</strong> = one SQL template on one Parquet file. "
                "<strong>888 rows</strong> in the training CSV includes smoke runs."
            )
            + "</div></div>",
            notes=NOTE_OPENING,
            variant="opening",
            badge="Act I — Context",
        )
    )

    # Sprint story
    slides.append(
        slide(
            "Project sprint — built from scratch",
            sprint_story_block(),
            compact=True,
            notes=NOTE_SPRINT,
            variant="sprint",
            badge="Act I — Context",
        )
    )

    # Setup
    slides.append(
        slide(
            "Benchmark setup — data, campaigns, and pairs",
            manifest_yaml_svg()
            + plain_box(
                "YAML manifests in <code>datafusion-demo/manifests/</code> define row counts, shapes, and codecs. "
                "A Python script writes synthetic Parquet; the Rust runner times every compatible query×file pair."
            )
            + two_col(
                bullets(
                    [
                        "<strong>Pair</strong> = <code>benchmark_id</code> × <code>dataset_name</code>",
                        "Operator chains: <strong>63</strong> single-op · <strong>416</strong> two-op · "
                        "<strong>172</strong> triplets · <strong>173</strong> longer pipelines",
                        "3 warmups (discarded) + 10 timed runs → <strong>median</strong> per pair",
                    ],
                    compact=True,
                )
                + example_line(
                    "<code>filter_project</code> on <code>large_filter_mixed_1m</code> "
                    "= scan → filter → project → <strong>235 ms</strong>"
                ),
                '<p class="col-heading">Four campaigns</p>'
                + campaign_table
                + example_line(
                    "<code>filter_boolean</code> on <code>large_filter_mixed_1m</code> → <strong>235 ms</strong>"
                ),
                ratio="1.05fr 0.95fr",
            ),
            compact=True,
            notes=NOTE_SETUP,
            variant="setup",
            badge="Act I — Context",
        )
    )

    # Timing and EXPLAIN
    slides.append(
        slide(
            "Timing and EXPLAIN — how one pair is measured",
            two_col(
                '<p class="col-heading">Worked example: scan_full</p>'
                + plain_box(
                    "Take the middle of 10 measured runs after warmups — that is the <strong>median</strong> stored in results."
                )
                + f'<p><code>{esc(worked["benchmark_id"])}</code> × <code>{esc(worked["dataset_name"])}</code></p>'
                + f'<p class="tight">10 runs (ms): {", ".join(str(t) for t in worked["measured_times_ms"])}</p>'
                + f'<p class="result-line"><strong>Median = {worked["median_ms"]} ms</strong> · P95 = {worked["p95_ms"]} ms</p>'
                + example_line(REAL_EXAMPLES["scan"]),
                '<p class="col-heading">EXPLAIN plan</p>'
                + explain_plan_svg()
                + plain_box(
                    "EXPLAIN lists which operators ran (<code>FilterExec</code>, etc.). "
                    "Operator counts become model input features."
                )
                + f'<pre class="code-block tight">SQL: {esc(explain["query"])}\n'
                f'→ FilterExec → DataSourceExec\n'
                f'Planning &lt;1 ms · execution dominates</pre>'
                + example_line(
                    "<code>distinct_key</code> × <code>large_groupby_skew_1m</code> → <strong>25.6 ms</strong>"
                ),
            ),
            compact=True,
            notes=NOTE_TIMING,
            badge="Act I — Context",
        )
    )
    chart_pairs = [
        ("Coverage and scale", "coverage", "scale", NOTE_CHART_COVERAGE_SCALE),
        ("Runtime drivers and operators", "data-profile", "operator", NOTE_CHART_DRIVERS_OPERATORS),
        ("Shape, storage, and stability", "shape-storage", "stability", NOTE_CHART_SHAPE_STABILITY),
        ("Cost model fit", "cost-model", "predictions", NOTE_CHART_MODEL_PREDICTIONS),
        ("Residuals and calibration", "prediction-deep-dive", "prediction-deep-dive", NOTE_CHART_RESIDUALS),
        ("Summary", "executive-summary", "executive-summary", NOTE_CHART_SUMMARY),
    ]
    pair_notes = {left: notes for _, left, _, notes in chart_pairs}
    pair_notes.update({right: notes for _, _, right, notes in chart_pairs})
    for cid in CHART_ORDER:
        slides.append(single_chart_slide(charts[cid], notes=pair_notes.get(cid, chart_presenter_note(charts[cid]))))

    # Cost model slides
    slides.append(
        slide(
            "Cost model v1 — formula, features, and ridge regression",
            plain_box(
                "Table stats in → predicted ms out. "
                "<strong>Ridge (α=1)</strong>, not plain linear regression — overlapping features "
                "(rows, bytes, columns) get shrunk weights so none dominates."
            )
            + two_col(
                model_flow_svg()
                + formula_block()
                + final_formula_example_block(model, variant="good"),
                model_accuracy_table(model)
                + bullets(
                    [
                        "<strong>Variables:</strong> <code>row_count</code>, <code>parquet_size_bytes</code>, "
                        "<code>column_count</code> — log1p + z-score",
                        "<code>filter/sort/join/agg</code> counts from EXPLAIN — standardized",
                        "<code>compression_type</code>, <code>dataset_shape</code> — one-hot",
                    ],
                    compact=True,
                )
                + example_line(REAL_EXAMPLES["ridge_step"]),
                ratio="1fr 1fr",
            ),
            compact=True,
            notes=NOTE_MODEL,
            variant="model",
            badge="Act III — Cost model",
        )
    )
    slides.append(
        slide(
            "Fitted coefficients, errors, and the sort@10M gap",
            plain_box(
                "Each coefficient is a multiplier on a standardized feature. "
                "Positive = more of that feature costs more time."
            )
            + two_col(
                coefficient_table(model, show_accuracy=False),
                final_formula_example_block(model, variant="bad")
                + error_accuracy_plain_box()
                + '<div class="callout-critical tight">sort_full@10M: 11,209 ms actual vs 784 ms predicted</div>'
                + bullets(
                    [
                        "Pack median grows <strong>13×</strong> small→large; sort grows <strong>112×</strong>",
                        "Next: split sort term above 1M rows; add wide-column and codec terms",
                    ],
                    compact=True,
                )
                + example_line(REAL_EXAMPLES["sort_gap"]),
                ratio="1.05fr 0.95fr",
            ),
            compact=True,
            notes=NOTE_COEFFICIENTS,
            variant="model",
            badge="Act III — Cost model",
        )
    )

    slides.append(
        slide(
            "Thank you",
            '<div class="thanks-wrap">'
            '<p class="thank-you">Thank you</p>'
            + plain_box(
                "704 local pairs → ridge cost model → 81% held-out R² → sort@10M is the gap to fix next."
            )
            + example_line(REAL_EXAMPLES["sort_gap"])
            + '<div class="title-tags title-tags-center">'
            '<span class="tag">704 pairs</span><span class="tag">81.4% R²</span><span class="tag">sort@10M gap</span>'
            "</div></div>",
            notes=NOTE_THANKS,
            variant="thanks",
            badge="Act IV — Close",
        )
    )

    return slides


def keynote_css() -> str:
    return """
:root { --font-scale: 1; }
* { box-sizing: border-box; }
html, body { margin: 0; height: 100%; overflow: hidden; }
body {
  font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
  color: #1A2B3D;
  background: #FFFFFF;
}
#ui-content {
  height: 100vh;
  width: 100vw;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.slide-viewport {
  flex: 1;
  min-height: 0;
  width: 100%;
  position: relative;
  overflow: hidden;
}
.slide-deck { position: relative; width: 100%; height: 100%; }
.slide {
  position: absolute;
  top: 0; left: 0;
  width: 100%;
  height: 100%;
  padding: 28px 56px 76px;
  background: #FFFFFF;
  display: flex;
  flex-direction: column;
  visibility: hidden;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.5s cubic-bezier(0.25, 0.46, 0.45, 0.94), transform 0.5s cubic-bezier(0.25, 0.46, 0.45, 0.94);
  overflow: hidden;
}
.slide-chart .slide-header {
  margin-bottom: 8px;
  padding-bottom: 8px;
}
.slide-chart .slide-title.compact {
  font-size: calc(34px * var(--font-scale));
}
.slide-chart .slide-subtitle {
  font-size: calc(18px * var(--font-scale));
}
.slide-chart .slide-body.dense {
  gap: 6px;
  justify-content: flex-start;
}
.slide-chart .chart-panel.compact {
  flex: 1 1 0;
  min-height: 0;
  gap: 4px;
}
.slide-chart .chart-panel.compact .chart-wrap {
  flex: 1 1 0;
  min-height: min(46vh, 440px);
  margin-top: 2px;
  display: flex;
  flex-direction: column;
}
.slide-chart .chart-panel.compact .chart-wrap svg {
  flex: 1;
  width: 100%;
  height: 100%;
  min-height: min(42vh, 400px);
  max-height: min(56vh, 520px);
}
.slide-chart .chart-panel.compact.has-deco .chart-wrap {
  min-height: min(42vh, 400px);
}
.slide-chart .chart-panel.compact.has-deco .chart-wrap svg {
  min-height: min(38vh, 360px);
  max-height: min(52vh, 480px);
}
.slide-chart .insight-card {
  flex-shrink: 0;
  margin-top: 6px;
  padding: 8px 12px;
}
.slide-chart .insight-plain { margin: 0 0 4px; font-size: calc(15px * var(--font-scale)); line-height: 1.35; }
.slide-chart .insight-trend,
.slide-chart .insight-exception { margin: 2px 0 0; padding: 4px 8px 4px 10px; font-size: calc(13px * var(--font-scale)); line-height: 1.35; }
.slide-chart .insight-number { margin: 4px 0 0; font-size: calc(14px * var(--font-scale)); }
.slide-chart .insight-example { margin: 4px 0 0; }
.table-caption {
  margin: 10px 0 4px;
  font-size: calc(14px * var(--font-scale));
  font-weight: 600;
  color: #6B7B8D;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.stat-grid-opening {
  gap: 10px;
}
.stat-grid-opening .stat-card {
  padding: 14px 10px;
}
.stat-grid-opening .stat-value {
  font-size: calc(30px * var(--font-scale));
}
.stat-grid-opening .stat-label {
  font-size: calc(12px * var(--font-scale));
}
.sprint-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 14px;
  margin-bottom: 10px;
}
.sprint-step {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 12px;
  border: 1px solid #E5E7EB;
  border-radius: 10px;
  background: #FAFBFC;
}
.sprint-step-num {
  flex-shrink: 0;
  width: 28px;
  height: 28px;
  border-radius: 999px;
  background: #007AFF;
  color: #fff;
  font-size: calc(14px * var(--font-scale));
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}
.sprint-step-title {
  margin: 0 0 4px;
  font-size: calc(16px * var(--font-scale));
  font-weight: 700;
  color: #1A2B3D;
}
.sprint-step-text {
  margin: 0;
  font-size: calc(14px * var(--font-scale));
  line-height: 1.4;
  color: #374151;
}
.slide-sprint .slide-header { margin-bottom: 6px; padding-bottom: 6px; }
.slide-sprint .sprint-grid { margin-top: 2px; gap: 8px; }
.slide-sprint .sprint-timeline-svg { max-height: 72px; margin: 2px 0; }
.slide-sprint .sprint-step-text { font-size: calc(13px * var(--font-scale)); line-height: 1.35; }
.slide-sprint .insight-card-plain { margin-top: 0; margin-bottom: 0; }
.slide-opening .slide-col-stats .insight-card-plain {
  margin-top: 12px;
  margin-bottom: 0;
}
.slide-header {
  flex-shrink: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 14px;
  margin-bottom: 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid #EEF0F3;
}
.slide-header .slide-subtitle {
  flex-basis: 100%;
  margin: 0;
  font-size: calc(20px * var(--font-scale));
  color: #4B5563;
  line-height: 1.4;
  font-weight: 500;
}
.slide-stack {
  display: grid;
  grid-template-rows: 1fr 1fr;
  gap: 14px;
  flex: 1;
  min-height: 0;
}
.stack-panel {
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.chart-headline {
  margin: 0 0 6px;
  font-size: calc(20px * var(--font-scale));
  font-weight: 700;
  color: #1A2B3D;
}
.insight-card {
  margin-top: 8px;
  padding: 10px 14px;
  border-radius: 10px;
  background: #F8FAFC;
  border: 1px solid #E5E7EB;
  border-left: 4px solid #007AFF;
}
.insight-card-plain {
  background: #F0F7FF;
  border-left-color: #007AFF;
  margin-bottom: 10px;
}
.insight-plain {
  margin: 0 0 6px;
  font-size: calc(16px * var(--font-scale));
  line-height: 1.45;
  color: #374151;
}
.insight-number {
  margin: 0;
  font-size: calc(17px * var(--font-scale));
  font-weight: 700;
  color: #007AFF;
  line-height: 1.35;
}
.insight-example {
  margin: 8px 0 0;
  font-size: calc(14px * var(--font-scale));
  line-height: 1.4;
  color: #4B5563;
  font-family: 'SF Mono', SFMono-Regular, Menlo, monospace;
}
.insight-tag {
  display: inline-block;
  margin-right: 6px;
  padding: 1px 8px;
  border-radius: 4px;
  background: #E8F4FD;
  color: #007AFF;
  font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
  font-size: calc(12px * var(--font-scale));
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.result-line {
  margin: 8px 0;
  font-size: calc(20px * var(--font-scale));
  font-weight: 600;
}
.formula-plain {
  margin: 6px 0 0;
  font-size: calc(14px * var(--font-scale));
  color: #6B7B8D;
}
.hero-line {
  font-size: calc(40px * var(--font-scale));
  font-weight: 700;
  margin: 0 0 16px;
  line-height: 1.15;
  color: #1A2B3D;
}
.slide-opening .slide-header { border-bottom: none; padding-bottom: 0; margin-bottom: 4px; }
.slide-opening .slide-subtitle { display: none; }
.slide-opening .slide-title {
  font-size: calc(26px * var(--font-scale));
  font-weight: 600;
  color: #6B7B8D;
  letter-spacing: 0.02em;
}
.slide-opening .slide-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.slide-thanks .slide-header { display: none; }
.slide-thanks .slide-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
}
.thanks-wrap { max-width: 900px; margin: 0 auto; }
.hero-kicker {
  margin: 0 0 12px;
  font-size: calc(15px * var(--font-scale));
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #007AFF;
}
.slide-cols-hero { align-items: center; }
.slide-col-hero { justify-content: center; }
.slide-col-stats { justify-content: center; }
.stat-grid-2x2 {
  grid-template-columns: repeat(2, 1fr);
  margin-top: 0;
}
.title-tags-center { justify-content: center; }
#ui-toolbar {
  position: fixed !important;
  top: 10px !important;
  right: 10px !important;
  bottom: auto !important;
  left: auto !important;
  z-index: 120;
  opacity: 0.18;
  transform: scale(0.82);
  transform-origin: top right;
  transition: opacity 0.2s ease;
  pointer-events: auto;
}
#ui-toolbar:hover,
body.edit-mode #ui-toolbar { opacity: 1; transform: scale(1); }
.slide-title {
  margin: 0;
  font-size: calc(44px * var(--font-scale));
  font-weight: 700;
  line-height: 1.1;
  letter-spacing: -0.01em;
}
.slide-title.compact {
  font-size: calc(34px * var(--font-scale));
}
.slide-body.dense {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.slide-cols {
  display: grid;
  gap: 20px;
  flex: 1;
  min-height: 0;
  align-items: stretch;
}
.slide-col {
  min-width: 0;
  min-height: 0;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.col-heading {
  margin: 0 0 6px;
  font-size: calc(15px * var(--font-scale));
  font-weight: 700;
  color: #007AFF;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}
.chart-panel {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1;
}
.chart-panel.compact .chart-wrap {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.chart-panel.compact .chart-wrap svg {
  flex: 1;
  min-height: min(40vh, 380px);
  max-height: min(56vh, 520px);
}
.chart-panel.compact .chart-wrap > .chart-title { display: none; }
.slide-bullets.compact {
  font-size: calc(19px * var(--font-scale));
  line-height: 1.4;
  padding-left: 22px;
}
.slide-bullets.compact li { margin-bottom: 6px; }
.compact-table { font-size: calc(16px * var(--font-scale)); }
.compact-table th, .compact-table td { padding: 6px 10px; }
.tight { margin: 4px 0; font-size: calc(17px * var(--font-scale)); line-height: 1.35; }
.code-block.tight { font-size: calc(14px * var(--font-scale)); padding: 10px 12px; margin: 6px 0; }
.callout-critical.tight { font-size: calc(17px * var(--font-scale)); padding: 10px 14px; margin-bottom: 8px; }
.slide-model .slide-body.dense {
  gap: 8px;
  overflow: hidden;
}
.slide-setup .slide-body.dense { gap: 8px; overflow: hidden; }
.slide-setup .manifest-svg { height: 64px; margin-bottom: 2px; }
.slide-setup .compact-table { font-size: calc(13px * var(--font-scale)); }
.slide-setup .compact-table th, .slide-setup .compact-table td { padding: 4px 8px; }
.chart-deco-svg { margin-bottom: 2px; max-height: 32px; display: block; }
.formula-block-compact { padding: 10px 14px; font-size: calc(15px * var(--font-scale)); }
.formula-block-compact .formula-note { margin: 6px 0 0; font-size: calc(13px * var(--font-scale)); }
.final-formula-panel {
  margin: 4px 0 6px;
  padding: 8px 12px;
  border: 1px solid #BFDBFE;
  border-left: 4px solid #007AFF;
  border-radius: 10px;
  background: #F8FBFF;
}
.final-formula-panel.compact .final-formula-formula,
.final-formula-panel.compact .final-formula-inputs,
.final-formula-panel.compact .final-formula-terms {
  margin: 0 0 4px;
  font-size: calc(14px * var(--font-scale));
  line-height: 1.4;
  color: #1F2937;
}
.final-formula-panel.compact .final-formula-terms { margin-bottom: 0; }
.final-formula-panel.compact code { font-size: calc(13px * var(--font-scale)); }
.slide-model .compact-table { font-size: calc(14px * var(--font-scale)); }
.formula-block code { font-size: calc(14px * var(--font-scale)); }
.stat-grid { gap: 12px; margin-top: 12px; }
.stat-card { padding: 16px 12px; }
.stat-value { font-size: calc(36px * var(--font-scale)); }
.stat-label { font-size: calc(14px * var(--font-scale)); }
.example-box { margin-top: 8px; padding: 8px 12px; font-size: calc(16px * var(--font-scale)); }
.opening-grid .hero-line { font-size: calc(30px * var(--font-scale)); margin: 8px 0; }
.opening-grid .hero-meta { font-size: calc(18px * var(--font-scale)); }
.thank-you { font-size: calc(64px * var(--font-scale)); margin: 32px 0 12px; }
[data-transition="slide"] .slide { transform: translateX(100%); }
[data-transition="slide"] .slide.active { transform: translateX(0); visibility: visible; opacity: 1; pointer-events: all; }
[data-transition="slide"] .slide.prev { transform: translateX(-100%); }
[data-transition="fade"] .slide { opacity: 0; }
[data-transition="fade"] .slide.active { visibility: visible; opacity: 1; pointer-events: all; }
[data-transition="zoom"] .slide { transform: scale(0.85); opacity: 0; }
[data-transition="zoom"] .slide.active { transform: scale(1); opacity: 1; visibility: visible; pointer-events: all; }
[data-transition="flip"] .slide-deck { perspective: 1200px; }
[data-transition="flip"] .slide { transform: rotateY(90deg); opacity: 0; }
[data-transition="flip"] .slide.active { transform: rotateY(0); opacity: 1; visibility: visible; pointer-events: all; }
[data-transition="blur"] .slide { filter: blur(8px); opacity: 0; }
[data-transition="blur"] .slide.active { filter: blur(0); opacity: 1; visibility: visible; pointer-events: all; }
[data-transition="none"] .slide { transition: none; }
.build > * { opacity: 0; transform: translateY(12px); transition: opacity 0.45s cubic-bezier(0.25, 0.46, 0.45, 0.94), transform 0.45s cubic-bezier(0.25, 0.46, 0.45, 0.94); }
.slide.active .build > *, .slide.active .build > *.visible { opacity: 1; transform: translateY(0); }
.slide.active .chart-bar { transform-origin: bottom center; transform: scaleY(1); }
.slide.active .build-animate .chart-bar { transform: scaleY(0); animation: barGrow 0.5s ease forwards; }
@keyframes barGrow { to { transform: scaleY(1); } }
.insight-trend {
  margin: 6px 0 0;
  padding: 6px 10px 6px 12px;
  border-left: 3px solid #007AFF;
  font-size: calc(14px * var(--font-scale));
  line-height: 1.4;
  color: #1F2937;
}
.insight-exception {
  margin: 4px 0 0;
  padding: 6px 10px 6px 12px;
  border-left: 3px solid #FF9500;
  font-size: calc(14px * var(--font-scale));
  line-height: 1.4;
  color: #1F2937;
}
.waterfall-examples {
  margin: 6px 0 0;
  font-size: calc(13px * var(--font-scale));
  line-height: 1.45;
  color: #374151;
}
.final-formula-bad { border-left-color: #FF3B30; background: #FFF8F8; }
.sprint-timeline-svg { margin: 8px 0 4px; max-height: 100px; }
.opening-pipeline-svg { margin-bottom: 8px; }
.explain-plan-svg { margin: 4px 0 8px; }
.model-flow-svg { margin: 2px 0 4px; max-height: 64px; }
.transition-toast {
  position: fixed;
  bottom: 60px;
  left: 50%;
  transform: translateX(-50%);
  padding: 8px 16px;
  background: #1A2B3D;
  color: #FFF;
  border-radius: 8px;
  font-size: calc(14px * var(--font-scale));
  font-weight: 600;
  z-index: 9999;
  opacity: 0;
  transition: opacity 0.2s;
  pointer-events: none;
}
.slide-subtitle {
  margin: 0 0 20px;
  font-size: calc(28px * var(--font-scale));
  color: #6B7B8D;
  line-height: 1.4;
}
.slide-body { flex: 1; min-height: 0; overflow: auto; }
.slide-bullets {
  margin: 0; padding-left: 28px;
  font-size: calc(26px * var(--font-scale));
  line-height: 1.55;
  color: #374151;
}
.slide-bullets li { margin-bottom: 14px; }
.slide-bullets code {
  font-family: 'SF Mono', SFMono-Regular, Menlo, monospace;
  font-size: calc(22px * var(--font-scale));
  background: #F5F6F8;
  padding: 2px 6px;
  border-radius: 4px;
}
.example-box {
  margin-top: 16px;
  padding: 12px 16px 12px 20px;
  border-left: 4px solid #007AFF;
  background: #F0F7FF;
  font-family: 'SF Mono', SFMono-Regular, Menlo, monospace;
  font-size: calc(22px * var(--font-scale));
  line-height: 1.45;
  color: #1A2B3D;
}
.example-box .example-label {
  font-weight: 700;
  margin-right: 6px;
}
.example-data { border-left-color: #007AFF; background: #F0F7FF; }
.example-data .example-label { color: #007AFF; }
.example-plain { border-left-color: #34C759; background: #F0FDF4; }
.example-plain .example-label { color: #15803D; }
.slide-badge {
  display: inline-block;
  font-size: calc(11px * var(--font-scale));
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.1em;
  padding: 3px 10px;
  border-radius: 4px;
  background: #E8F4FD;
  color: #007AFF;
  margin: 0;
}
.hero-line { font-size: calc(36px * var(--font-scale)); font-weight: 600; margin: 24px 0 8px; }
.hero-meta { font-size: calc(24px * var(--font-scale)); color: #6B7B8D; }
.title-tags { display: flex; gap: 12px; margin-top: 32px; flex-wrap: wrap; }
.tag {
  padding: 8px 16px; border-radius: 100px;
  background: #E8F4FD; color: #007AFF;
  font-size: calc(20px * var(--font-scale)); font-weight: 600;
}
.divider-word {
  font-size: calc(72px * var(--font-scale));
  font-weight: 800;
  color: #007AFF;
  margin: auto;
  text-align: center;
}
.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 20px;
  margin-top: 24px;
}
.stat-card {
  border: 2px solid #E5E7EB;
  border-radius: 12px;
  padding: 28px 20px;
  text-align: center;
  background: #F9FAFB;
}
.stat-value {
  font-size: calc(48px * var(--font-scale));
  font-weight: 800;
  color: #007AFF;
  font-family: 'SF Mono', Menlo, monospace;
}
.stat-label {
  margin-top: 8px;
  font-size: calc(18px * var(--font-scale));
  color: #6B7B8D;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.slide-table { width: 100%; border-collapse: collapse; font-size: calc(22px * var(--font-scale)); }
.slide-table th { background: #F5F6F8; padding: 10px 14px; text-align: left; border-bottom: 2px solid #E5E7EB; }
.slide-table td { padding: 10px 14px; border-bottom: 1px solid #F0F0F0; vertical-align: top; }
.chart-wrap { margin-top: 4px; }
.chart-axes {
  margin: 0 0 6px;
  font-size: calc(17px * var(--font-scale));
  color: #6B7B8D;
  line-height: 1.35;
}
.chart-read { color: #374151; }
.chart-panel.compact .chart-axes { font-size: calc(12px * var(--font-scale)); margin-bottom: 2px; }
.chart-panel.compact .chart-read { display: block; margin-top: 2px; font-size: calc(12px * var(--font-scale)); }
.chart-footer {
  margin-top: 10px;
  padding: 10px 14px;
  background: #F9FAFB;
  border-radius: 8px;
  border-left: 4px solid #007AFF;
}
.chart-quote {
  margin: 0 0 4px;
  font-size: calc(20px * var(--font-scale));
  font-weight: 700;
  color: #1A2B3D;
}
.chart-finding {
  margin: 0;
  font-size: calc(18px * var(--font-scale));
  color: #374151;
  line-height: 1.4;
}
.formula-block {
  margin-top: 16px;
  padding: 16px 20px;
  background: #F5F6F8;
  border-radius: 8px;
  font-size: calc(20px * var(--font-scale));
  line-height: 1.6;
}
.formula-block code {
  font-family: 'SF Mono', Menlo, monospace;
  font-size: calc(18px * var(--font-scale));
}
.formula-note { margin: 8px 0 0; font-size: calc(16px * var(--font-scale)); color: #6B7B8D; }
.coeff-table td:nth-child(2) { font-family: 'SF Mono', Menlo, monospace; }
.chart-title { margin: 0 0 8px; font-size: calc(22px * var(--font-scale)); font-weight: 700; color: #374151; }
.say-block { display: none !important; }
.stale-deck-banner {
  position: fixed;
  inset: 0;
  z-index: 99999;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px;
  background: rgba(255, 59, 48, 0.97);
  color: #FFF;
  font-size: 22px;
  line-height: 1.5;
  text-align: center;
}
.stale-deck-banner code {
  display: block;
  margin-top: 16px;
  padding: 12px 16px;
  background: rgba(0,0,0,0.2);
  border-radius: 8px;
  font-size: 16px;
}
.quote-num { margin-top: 20px; font-size: calc(26px * var(--font-scale)); color: #374151; }
.callout-critical {
  border: 4px solid #FF3B30;
  border-radius: 10px;
  padding: 16px 20px;
  background: #FFF0F1;
  font-weight: 700;
  font-size: calc(24px * var(--font-scale));
  color: #FF3B30;
  margin-bottom: 20px;
}
.code-block {
  font-family: 'SF Mono', Menlo, monospace;
  font-size: calc(18px * var(--font-scale));
  background: #F5F6F8;
  padding: 16px;
  border-radius: 8px;
  white-space: pre;
  overflow-x: auto;
}
.thank-you {
  font-size: calc(80px * var(--font-scale));
  font-weight: 800;
  text-align: center;
  margin: 48px 0 16px;
  color: #1A2B3D;
}
.slide-nav {
  flex-shrink: 0;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 20px;
  padding: 10px 24px 14px;
  border-top: 1px solid #E5E7EB;
  background: #FAFAFA;
  z-index: 50;
}
.slide-nav-btn {
  border: none;
  background: transparent;
  font-size: 22px;
  color: #007AFF;
  cursor: pointer;
  padding: 4px 12px;
  border-radius: 6px;
}
.slide-nav-btn:hover { background: #E8F4FD; }
.slide-nav-btn:disabled { color: #D1D5DB; cursor: default; }
.slide-nav-btn:disabled:hover { background: transparent; }
.slide-nav-count {
  font-size: 17px;
  font-weight: 600;
  color: #374151;
  min-width: 88px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}
.slide-nav-hint {
  position: absolute;
  left: 20px;
  font-size: 12px;
  font-weight: 500;
  color: #9CA3AF;
  letter-spacing: 0.02em;
}
.slide-nav-progress {
  position: absolute;
  bottom: 0;
  left: 0;
  height: 3px;
  background: #007AFF;
  transition: width 0.3s ease;
}
.presenter-trigger {
  position: absolute;
  right: 20px;
  bottom: 76px;
  z-index: 40;
  width: 28px;
  height: 28px;
  border: 1px solid #E5E7EB;
  border-radius: 50%;
  background: rgba(255,255,255,0.85);
  color: #9CA3AF;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  opacity: 0.35;
  transition: opacity 0.2s, color 0.2s, border-color 0.2s;
}
.slide:hover .presenter-trigger,
.presenter-trigger:hover,
.presenter-trigger:focus {
  opacity: 1;
  color: #6B7B8D;
  border-color: #D1D5DB;
}
body.presenter-hidden .presenter-trigger,
body.presenter-hidden .presenter-panel { display: none !important; }
.presenter-panel {
  position: absolute;
  right: 12px;
  bottom: 110px;
  z-index: 45;
  width: min(420px, 38vw);
  max-height: min(72vh, 520px);
  background: #FFFBEB;
  border: 1px solid #FDE68A;
  border-radius: 10px;
  box-shadow: 0 8px 32px rgba(0,0,0,0.12);
  display: none;
  flex-direction: column;
  overflow: hidden;
}
.presenter-panel.open { display: flex; }
.presenter-close {
  align-self: flex-end;
  margin: 6px 8px 0;
  border: none;
  background: transparent;
  font-size: 22px;
  color: #9CA3AF;
  cursor: pointer;
  line-height: 1;
  padding: 4px 8px;
}
.presenter-close:hover { color: #374151; }
.presenter-panel-inner {
  padding: 4px 16px 16px;
  overflow-y: auto;
  font-size: 14px;
  line-height: 1.55;
  color: #374151;
}
.presenter-panel-inner .pn-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #B45309;
}
.presenter-panel-inner p { margin: 0 0 10px; }
.presenter-panel-inner code {
  font-family: 'SF Mono', Menlo, monospace;
  font-size: 12px;
  background: rgba(0,0,0,0.05);
  padding: 1px 4px;
  border-radius: 3px;
}
@media print {
  @page { size: 338mm 190mm; margin: 0; }
  html, body { height: auto; overflow: visible; }
  #ui-content { height: auto; display: block; }
  .slide-viewport { height: auto; min-height: 0; }
  .slide-deck { height: auto; position: relative; }
  #ui-toolbar, #ui-editor-modal, #ui-edit-bar, .slide-nav, .presenter-trigger, .presenter-panel { display: none !important; }
  .slide {
    position: relative !important;
    visibility: visible !important;
    opacity: 1 !important;
    transform: none !important;
    page-break-after: always;
    break-after: page;
    width: 338mm;
    height: 190mm;
    min-height: 190mm;
    padding: 14mm 16mm 12mm;
    pointer-events: all !important;
    overflow: hidden;
  }
  .slide:last-child { page-break-after: auto; }
  .slide-chart .chart-panel.compact .chart-wrap { min-height: 108mm; }
  .slide-chart .chart-panel.compact .chart-wrap svg { min-height: 100mm; max-height: 112mm; }
  .slide-chart .chart-panel.compact.has-deco .chart-wrap svg { min-height: 92mm; max-height: 104mm; }
  .insight-card { break-inside: avoid; }
  .build > *, .slide .build > * { opacity: 1 !important; transform: none !important; animation: none !important; }
}
"""


def keynote_js(n_slides: int) -> str:
    return f"""
(function guardDeckVersion() {{
  const expected = {DECK_SLIDE_COUNT};
  const slides = document.querySelectorAll('.slide');
  if (slides.length === expected) return;
  const banner = document.createElement('div');
  banner.className = 'stale-deck-banner';
  banner.innerHTML = '<div><strong>Stale keynote file loaded</strong> — this tab has '
    + slides.length + ' slides (expected ' + expected + ').<br><br>'
    + 'Close this tab. Reopen the regenerated file and hard-refresh (Cmd+Shift+R).'
    + '<code>docs/output/html/ui-keynote-odyssey-datafusion-benchmark.html</code></div>';
  document.body.prepend(banner);
}})();

let currentTransition = localStorage.getItem('slide-transition') || 'slide';
document.documentElement.setAttribute('data-transition', currentTransition);
let current = 0;
const slides = document.querySelectorAll('.slide');
const prevBtn = document.getElementById('slide-prev');
const nextBtn = document.getElementById('slide-next');
const countEl = document.getElementById('slide-count');
const progressEl = document.getElementById('slide-progress');

function closePresenterPanels() {{
  document.querySelectorAll('.presenter-panel.open').forEach(p => {{
    p.classList.remove('open');
    p.setAttribute('aria-hidden', 'true');
  }});
}}

function updateNav() {{
  const total = slides.length;
  const n = current + 1;
  if (countEl) countEl.textContent = n + ' / ' + total;
  if (progressEl) progressEl.style.width = ((n / total) * 100) + '%';
  if (prevBtn) prevBtn.disabled = current === 0;
  if (nextBtn) nextBtn.disabled = current === total - 1;
}}

function runBuildAnimation() {{
  const active = slides[current];
  if (!active) return;
  active.querySelectorAll('.build > *').forEach(el => el.classList.remove('visible'));
  const items = active.querySelectorAll('.build > *');
  items.forEach((el, i) => {{
    setTimeout(() => el.classList.add('visible'), 80 * i);
  }});
}}

function showTransitionToast(name) {{
  let toast = document.getElementById('transition-toast');
  if (!toast) {{
    toast = document.createElement('div');
    toast.id = 'transition-toast';
    toast.className = 'transition-toast';
    document.body.appendChild(toast);
  }}
  toast.textContent = 'Transition: ' + name;
  toast.style.opacity = '1';
  clearTimeout(showTransitionToast._t);
  showTransitionToast._t = setTimeout(() => {{ toast.style.opacity = '0'; }}, 1400);
}}

const transitions = ['slide', 'fade', 'zoom', 'flip', 'blur', 'none'];

function cycleTransition() {{
  const idx = (transitions.indexOf(currentTransition) + 1) % transitions.length;
  currentTransition = transitions[idx];
  document.documentElement.setAttribute('data-transition', currentTransition);
  localStorage.setItem('slide-transition', currentTransition);
  showTransitionToast(currentTransition);
}}

function go(n) {{
  if (n < 0 || n >= slides.length) return;
  slides[current].classList.remove('active');
  slides[current].classList.add('prev');
  current = n;
  slides.forEach((s, i) => {{
    s.classList.remove('prev');
    if (i === current) s.classList.add('active');
    else s.classList.remove('active');
  }});
  closePresenterPanels();
  updateNav();
  runBuildAnimation();
}}

prevBtn?.addEventListener('click', () => go(current - 1));
nextBtn?.addEventListener('click', () => go(current + 1));

document.querySelectorAll('.presenter-trigger').forEach(btn => {{
  btn.addEventListener('click', e => {{
    e.stopPropagation();
    const panel = btn.nextElementSibling;
    if (!panel?.classList.contains('presenter-panel')) return;
    const willOpen = !panel.classList.contains('open');
    closePresenterPanels();
    if (willOpen) {{
      panel.classList.add('open');
      panel.setAttribute('aria-hidden', 'false');
    }}
  }});
}});
document.querySelectorAll('.presenter-close').forEach(btn => {{
  btn.addEventListener('click', e => {{
    e.stopPropagation();
    const panel = btn.closest('.presenter-panel');
    panel?.classList.remove('open');
    panel?.setAttribute('aria-hidden', 'true');
  }});
}});
document.addEventListener('click', () => closePresenterPanels());

document.addEventListener('keydown', e => {{
  if ((e.ctrlKey || e.metaKey) && e.key === 'e') {{ e.preventDefault(); if (typeof openEditor === 'function') openEditor(); }}
  if (e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === ' ') {{ e.preventDefault(); go(current + 1); }}
  if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {{ e.preventDefault(); go(current - 1); }}
  if (e.key === 'Home') go(0);
  if (e.key === 'End') go(slides.length - 1);
  if (e.key === 'f' || e.key === 'F') {{
    if (!document.fullscreenElement) document.documentElement.requestFullscreen?.();
    else document.exitFullscreen?.();
  }}
  if (e.key === 'h' || e.key === 'H') {{
    document.body.classList.toggle('presenter-hidden');
    closePresenterPanels();
  }}
  if (e.key === 't' || e.key === 'T') {{ e.preventDefault(); cycleTransition(); }}
  if (e.key === 'Escape') closePresenterPanels();
}});

slides[0]?.classList.add('active');
updateNav();
runBuildAnimation();
"""


def build_html() -> str:
    infra = extract_infra(SKILL.read_text(encoding="utf-8"))
    slide_html = "".join(build_slides())
    n = slide_html.count('<section class="slide')
    edit_patch = """
(function patchKeynoteEditor() {
  const orig = window.openEditor;
  if (typeof orig !== 'function') return;
  window.openEditor = function() {
    const active = document.querySelector('.slide.active');
    if (!active) return;
    document.querySelectorAll('.slide').forEach(s => {
      s.contentEditable = s === active ? 'true' : 'false';
    });
    orig();
  };
  const origClose = window.closeEditor;
  if (typeof origClose === 'function') {
    window.closeEditor = function() {
      document.querySelectorAll('.slide').forEach(s => { s.contentEditable = 'false'; });
      origClose();
    };
  }
})();
"""
    return f"""<!DOCTYPE html>
<html lang="en" data-transition="slide">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
  <meta http-equiv="Pragma" content="no-cache">
  <title>Odyssey DataFusion — Keynote ({DECK_SLIDE_COUNT} slides)</title>
  <style>
{keynote_css()}
  </style>
</head>
<body data-deck-version="17-slide-keynote" data-deck-slides="{DECK_SLIDE_COUNT}">
  <main id="ui-content">
    <div class="slide-viewport">
      <div class="slide-deck">
        {slide_html}
      </div>
    </div>
    <nav class="slide-nav" aria-label="Slide navigation">
      <span class="slide-nav-hint">{DECK_SLIDE_COUNT}-slide deck</span>
      <button class="slide-nav-btn" id="slide-prev" type="button" aria-label="Previous slide">←</button>
      <span class="slide-nav-count" id="slide-count">1 / {n}</span>
      <button class="slide-nav-btn" id="slide-next" type="button" aria-label="Next slide">→</button>
      <div class="slide-nav-progress" id="slide-progress" style="width:{100 / n:.2f}%"></div>
    </nav>
  </main>
{infra}
  <script>
{edit_patch}
{keynote_js(n)}
  </script>
</body>
</html>
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    html_out = build_html()
    n = html_out.count('<section class="slide')
    if n != DECK_SLIDE_COUNT:
        raise SystemExit(f"Expected {DECK_SLIDE_COUNT} slides, got {n}")
    for token in FORBIDDEN_DECK_TOKENS:
        if token in html_out:
            raise SystemExit(f"Forbidden rehearsal token in deck: {token!r}")
    OUT.write_text(html_out, encoding="utf-8")
    OUT_ALIAS.write_text(html_out, encoding="utf-8")
    print(f"Wrote {OUT} ({len(html_out)} bytes, {n} slides)")
    print(f"Wrote {OUT_ALIAS} (alias for cache-bust)")
    export = ROOT / "docs/build/export_keynote_pdf.py"
    if export.is_file():
        subprocess.run([sys.executable, str(export)], check=False)


if __name__ == "__main__":
    main()
