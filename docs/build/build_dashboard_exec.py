#!/usr/bin/env python3
"""Build a dashboard-style benchmark brief from dashboard_v2.html."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs/output/html/dashboard_v2.html"
EXEC_OUT = ROOT / "docs/output/html/dashboard_exec.html"

SECTION_IDS = [
    "coverage",
    "scale",
    "data-profile",
    "operator",
    "shape-storage",
    "stability",
    "cost-model",
    "predictions",
    "execution-diagnostics",
    "prediction-deep-dive",
    "evidence-appendix",
]

STRIP_BLOCK_PATTERNS = [
    r'<div class="study-note"[^>]*>.*?</div>',
    r'<div class="field-note"[^>]*>.*?</div>',
    r'<div class="insight-grid"[^>]*>.*?</div>',
    r'<div class="research-notes-grid"[^>]*>.*?</div>',
    r'<div class="driver-notes"[^>]*>.*?</div>',
    r'<div class="journey-timeline"[^>]*>.*?</div>',
    r'<div class="trend-grid merge-grid"[^>]*>.*?</div>',
    r'<div class="heatmap-block"[^>]*>.*?</div>',
]

KEEP_SOURCE_LABELS = {
    "cost-model": {"Coefficient and feature-importance tables"},
    "predictions": {"Best and worst prediction rows"},
}

REMOVE_TABLE_HEADERS = {
    "Cost-model choice",
}

DOCUMENT_INTRO = ""

REPORT_CONCLUSION = """
<div class="report-conclusion">
  <p>112× sort growth · 14.3× under-predicted → split operator coefs, sort guardrail, shape flags, local codec recal.</p>
</div>
"""

HERO_SUBTITLE = "Planner cost model · local benchmarks"

HERO_SCOPE = (
    "704 pairs · 11.33&nbsp;GiB · 0 fails — sort@10M is the planner risk. "
    "Coverage → fit → held-out."
)

# One-line purpose under each section h2 (also stored per group).
SECTION_PURPOSES: dict[str, str] = {
    "coverage": "Query-shape mix in the 704-pair pack",
    "scale": "Where runtime and growth cliff",
    "data-profile": "Dataset signals that predict cost",
    "operator": "Per-operator scaling knees",
    "shape-storage": "Physical layout vs runtime",
    "stability": "Repeatability and tail spread",
    "cost-model": "Fitted planner weights",
    "predictions": "Held-out error",
    "execution-diagnostics": "Planning vs execution split",
    "prediction-deep-dive": "Error shape and bias",
    "evidence-appendix": "Slopes and operator mix",
}

# labels, purpose, insight, engineering, recommendation, layout
GroupSpec = tuple[list[str], str, str, str, str, str, str]

HERO_KPI_ROWS: list[tuple[str, list[str]]] = [
    (
        "Benchmark pack",
        [
            "Local runs",
            "Measured pairs",
            "Training rows",
            "Runtime failures / skips",
            "Input processed",
        ],
    ),
    (
        "Runtime spread",
        ["Median runtime", "95th percentile runtime", "Max runtime"],
    ),
    (
        "Scale growth",
        [
            "Median growth",
            "95th percentile growth",
            "Full sort growth",
            "Excluded combinations",
        ],
    ),
]

PREDICTION_KPI_ROWS: list[tuple[str, list[str]]] = [
    (
        "Model error",
        [
            "Training variance explained",
            "Held-out variance explained",
            "Mean absolute error",
            "Root mean squared error",
            "95th-percentile absolute error",
        ],
    ),
]

# Force a new printed page before these section ids (pagination balance).
PRINT_BREAK_BEFORE: tuple[str, ...] = (
    "shape-storage",
)

# Hard breaks before appendix-style sections (keeps tail pages from stacking).
PRINT_BREAK_BEFORE_ALWAYS: frozenset[str] = frozenset()

# Side-by-side section cards on the 12-col page grid (span 6 = half width).
SECTION_GRID_SPAN: dict[str, int] = {
    "shape-storage": 6,
    "stability": 6,
}

# Shared narrative groups per section (labels = aria-label, waterfall h3, or table header key).
SECTION_GROUPS: dict[str, list[GroupSpec]] = {
    "coverage": [
        (
            ["Query complexity coverage by operator count"],
            SECTION_PURPOSES["coverage"],
            "416 depth-2 · 63 depth-1 · 1,558 shapes excluded",
            "Depth-2 chains dominate the pack; depth-1 coverage is thin.",
            "Weight depth-2; treat depth 4+ as OOD",
            "coverage-row",
        ),
    ],
    "scale": [
        (
            [
                "Median runtime by local run",
                "95th percentile runtime by local run",
            ],
            SECTION_PURPOSES["scale"],
            "P95 448.8&nbsp;ms cliff vs 19.6&nbsp;ms pack · sort 112× vs 13.28× median growth",
            "Runtime cliffs at full-large; sort drives tail growth.",
            "Tier baselines · P95 guardrail · super-linear sort coef",
            "pair",
        ),
        (
            [
                "Runtime vs input size",
                "Growth distribution, large vs small",
            ],
            "",
            "",
            "",
            "",
            "pair",
        ),
    ],
    "data-profile": [
        (
            [
                "Top runtime drivers",
                "Dataset shape|Rows|Median|95th percentile|ms / 1M rows|ms / MiB",
                "Compression|Rows|Median|95th percentile|ms / 1M rows|ms / MiB",
            ],
            SECTION_PURPOSES["data-profile"],
            "Cardinality r 0.74–0.81 · depth 0.13 · uncompressed 1.99&nbsp;ms/MiB vs snappy 8.97",
            "Cardinality and bytes dominate; codec choice shifts cost.",
            "Catalog shape + cardinality · store codec metadata",
            "chart-table-aside",
        ),
    ],
    "operator": [
        (
            [
                "Operator scaling comparison",
                "Relative operator cost, full large median",
            ],
            SECTION_PURPOSES["operator"],
            "Sort 314&nbsp;ms → 11.21&nbsp;s · ORDER BY ~5× scan@10M · depth-1 noise / depth-2 mass",
            "Sort and scan scale super-linearly; depth is a weak signal.",
            "Split scan/sort above 1M · cost operators not chain depth",
            "pair",
        ),
        (
            [
                "Rows processed per second by benchmark",
                "Median runtime by operator depth",
            ],
            "",
            "",
            "",
            "",
            "pair",
        ),
    ],
    "shape-storage": [
        (
            ["Column width vs runtime", "Row groups vs runtime"],
            SECTION_PURPOSES["shape-storage"],
            "Wide projection ~5× under-predict · row groups r=0.74 &lt; width/sort",
            "Physical width beats row-group count for prediction error.",
            "Column-width multiplier in catalog stats",
            "pair",
        ),
    ],
    "stability": [
        (
            ["95th percentile vs median runtime", "Run-to-run variation distribution"],
            SECTION_PURPOSES["stability"],
            "Fat tails on sort/join · 302 pairs in tightest-variation bucket",
            "Sort/join tails are wide; medians are repeatable.",
            "Fit medians; tail margin on sort/join only",
            "pair",
        ),
    ],
    "cost-model": [
        (
            [
                "scan_full",
                "projection_wide",
                "filter_numeric",
                "sort_full",
                "groupby_count",
                "join_fact_dim",
                "Feature importance ranking",
                "Coefficient|Value",
            ],
            SECTION_PURPOSES["cost-model"],
            "sort_full 14.3× · filter 3.91&nbsp;s @ coef 1.04 · bytes −0.038 · agg −0.22",
            "Sort and filter coefs dominate; aggregation coef is wrong-signed.",
            "10M floors on sort/filter/scan · raise sort/filter · fix aggregation coef",
            "waterfall-chart-table",
        ),
    ],
    "predictions": [
        (
            [
                "Predicted runtime versus actual runtime",
                "Prediction absolute-error distribution",
                "Benchmark|Dataset|Actual|Predicted|Abs error|Factor",
                "Benchmark|Dataset|Actual|Predicted|Abs error",
            ],
            SECTION_PURPOSES["predictions"],
            "Most rows &lt;10&nbsp;ms error · RMSE 7× MAE · sort_full 14.3× · 4/7 worst filter_numeric@10M",
            "Model is strong sub-second; sort@10M is the failure mode.",
            "Ship sub-second plans · gate sort@10M · denylist template×scale outliers",
            "pair-table-pair",
        ),
    ],
    "execution-diagnostics": [
        (
            [
                "Planning vs execution runtime",
                "Output rows vs runtime",
                "Operator count vs runtime",
                "Benchmark|Dataset|95th percentile / median|Median|95th percentile",
                "Benchmark|Dataset|Planning / execution|Planning|Execution",
            ],
            SECTION_PURPOSES["execution-diagnostics"],
            "Execution-bound · operator type &gt; cardinality · sort_random high P95÷median · planning &lt;1&nbsp;ms",
            "Queries are execution-bound; planning overhead is negligible.",
            "Coef execution ops · P95÷median &gt;2× → tail margin",
            "triple-table-pair",
        ),
    ],
    "prediction-deep-dive": [
        (
            [
                "Signed prediction error distribution",
                "Median absolute error by dataset shape",
                "Split|Rows|Median absolute error|95th-percentile absolute error|Median factor|95th-percentile factor",
                "Actual runtime band|Rows|Median absolute error|95th-percentile absolute error|Max absolute error",
            ],
            SECTION_PURPOSES["prediction-deep-dive"],
            "3:1 under-predict past ±50&nbsp;ms · string_heavy 4× · test≈train · 1–5&nbsp;s band drives RMSE",
            "Under-predict bias on slow shapes; RMSE driven by the 1–5&nbsp;s band.",
            "Bias-up sort/filter shapes · linear &lt;100&nbsp;ms · super-linear &gt;1&nbsp;s",
            "pair-table-pair",
        ),
    ],
    "evidence-appendix": [
        (
            ["Merged growth slopes", "Cost breakdown by operator chain"],
            SECTION_PURPOSES["evidence-appendix"],
            "Sort slope 0.91 vs global 0.52 · mix 32.5% scan-filter / 12.6% scan-sort",
            "Per-operator slopes differ; a global coef hides sort.",
            "Per-template sort slope — not global coef",
            "evidence-stack",
        ),
    ],
}

KPI_EXPLANATIONS: dict[str, str] = {
    "Local runs": "",
    "Measured pairs": "1,558 excluded",
    "Training rows": "Held-out R² &gt; train",
    "Runtime failures / skips": "",
    "Input processed": "",
    "Median runtime": "~625× to worst pair",
    "95th percentile runtime": "Tail at full-large",
    "Max runtime": "sort_random@10M",
    "Median growth": "Sort ~8× above median",
    "95th percentile growth": "vs 112× sort",
    "Full sort growth": "Dedicated coef",
    "Excluded combinations": "&gt;2× pair count",
    "Training variance explained": "RMSE 825&nbsp;ms tail",
    "Held-out variance explained": "Slow templates only",
    "Mean absolute error": "sort_full +10.43&nbsp;s",
    "Root mean squared error": "7× MAE",
    "95th-percentile absolute error": "",
}


def patch_print_css(css: str) -> str:
    """Tighten v2 print rules so density changes actually shrink the PDF."""
    css = re.sub(
        r"@page\s*\{[^}]+\}",
        "@page { size: A4; margin: 8mm 7mm; }",
        css,
        count=1,
    )
    css = css.replace(
        ".two-col, .three-col, .file-grid, .merge-grid {\n"
        "        grid-template-columns: 1fr !important;\n"
        "      }",
        ".two-col { grid-template-columns: repeat(2, 1fr) !important; gap: 2mm !important; }\n"
        "      .three-col { grid-template-columns: repeat(3, 1fr) !important; gap: 2mm !important; }\n"
        "      .file-grid, .merge-grid { grid-template-columns: 1fr !important; }",
    )
    css = css.replace("max-height: 125mm !important;", "max-height: 42mm !important;")
    css = css.replace(
        "tr, img, svg, .field-note, .source-head { break-inside: avoid !important; }",
        "tr, img, .field-note, .source-head { break-inside: avoid !important; }\n"
        "      svg { break-inside: auto !important; page-break-inside: auto !important; }",
    )
    css = css.replace(
        ".review-hero h1 {\n"
        "        max-width: none !important;\n"
        "        color: #111827 !important;\n"
        "        font-size: 28pt !important;",
        ".review-hero h1 {\n"
        "        max-width: none !important;\n"
        "        color: #111827 !important;\n"
        "        font-size: 20pt !important;",
    )
    css = css.replace(
        ".section-title h2 {\n"
        "        margin: 0 0 2mm !important;\n"
        "        color: #111827 !important;\n"
        "        font-size: 20pt !important;",
        ".section-title h2 {\n"
        "        margin: 0 0 1mm !important;\n"
        "        color: #111827 !important;\n"
        "        font-size: 15pt !important;",
    )
    css = css.replace(
        ".insight-grid, .research-notes-grid, .driver-notes, .waterfall-grid {\n"
        "        grid-template-columns: repeat(2, 1fr) !important;\n"
        "        gap: 4mm !important;\n"
        "      }",
        ".insight-grid, .research-notes-grid, .driver-notes, .waterfall-grid {\n"
        "        grid-template-columns: repeat(3, 1fr) !important;\n"
        "        gap: 2mm !important;\n"
        "      }",
    )
    css = css.replace(
        ".paper-section {\n"
        "        margin: 0 0 6mm !important;\n"
        "        padding: 0 0 5mm !important;\n"
        "        border: 0 !important;\n"
        "        border-bottom: 1px solid #E2E8F0 !important;",
        ".paper-section {\n"
        "        margin: 0 0 2mm !important;\n"
        "        padding: 0 !important;\n"
        "        border: 0 !important;\n"
        "        border-bottom: 0 !important;",
    )
    css = css.replace(
        ".section-title {\n"
        "        display: block !important;\n"
        "        margin-bottom: 5mm !important;\n"
        "        break-after: avoid !important;\n"
        "      }",
        ".section-title {\n"
        "        display: block !important;\n"
        "        margin-bottom: 1.5mm !important;\n"
        "        break-after: avoid !important;\n"
        "      }",
    )
    css = css.replace(
        "svg.review-chart, .paper-section svg {\n"
        "        width: 100% !important;\n"
        "        max-height: 42mm !important;\n"
        "        margin: 3mm 0 !important;\n"
        "        border: 1px solid #CBD5E1 !important;\n"
        "        border-radius: 8px !important;\n"
        "        background: #FFFFFF !important;\n"
        "        break-inside: avoid !important;\n"
        "      }",
        "svg.review-chart, .paper-section svg {\n"
        "        width: 100% !important;\n"
        "        max-height: 34mm !important;\n"
        "        margin: 0.5mm 0 !important;\n"
        "        border: 1px solid #E2E8F0 !important;\n"
        "        border-radius: 4px !important;\n"
        "        background: #FFFFFF !important;\n"
        "        break-inside: auto !important;\n"
        "      }",
    )
    css = css.replace(
        "table {\n"
        "        width: 100% !important;\n"
        "        table-layout: fixed !important;\n"
        "        border-collapse: collapse !important;\n"
        "        font-size: 8pt !important;\n"
        "      }",
        "table {\n"
        "        width: 100% !important;\n"
        "        table-layout: fixed !important;\n"
        "        border-collapse: collapse !important;\n"
        "        font-size: 7pt !important;\n"
        "      }",
    )
    css = css.replace(
        "th, td {\n"
        "        padding: 4px 5px !important;\n"
        "        border: 1px solid #E2E8F0 !important;\n"
        "        color: #111827 !important;\n"
        "        word-break: break-word !important;\n"
        "      }",
        "th, td {\n"
        "        padding: 4px 5px !important;\n"
        "        border: 0 !important;\n"
        "        color: #111827 !important;\n"
        "        word-break: break-word !important;\n"
        "      }",
    )
    css = css.replace(
        ".review-hero {\n"
        "        display: block !important;\n"
        "        min-height: auto !important;\n"
        "        padding: 0 0 6mm !important;",
        ".review-hero {\n"
        "        display: block !important;\n"
        "        min-height: auto !important;\n"
        "        padding: 0 0 2mm !important;",
    )
    css = re.sub(
        r"@media \(max-width:",
        "@media screen and (max-width:",
        css,
    )
    return css


def print_section_break_css() -> str:
    rules: list[str] = []
    for section_id in PRINT_BREAK_BEFORE:
        rules.append(
            f"      #{section_id} {{\n"
            f"        break-before: page !important;\n"
            f"        page-break-before: always !important;\n"
            f"      }}"
        )
    for section_id in sorted(PRINT_BREAK_BEFORE_ALWAYS):
        rules.append(
            f"      #{section_id} {{\n"
            f"        break-before: page !important;\n"
            f"        page-break-before: always !important;\n"
            f"      }}"
        )
    rules.append(
        "      #stability {\n"
        "        break-before: avoid-page !important;\n"
        "        page-break-before: avoid !important;\n"
        "      }"
    )
    return "\n".join(rules)


def add_col_span(html: str, span: int) -> str:
    """Attach a 12-column grid span class to a visualization block."""
    if not html.strip():
        return html
    col = f"col-{span}"
    if col in html:
        return html
    class_match = re.search(r'\bclass="([^"]*)"', html)
    if class_match:
        classes = class_match.group(1)
        return html.replace(f'class="{classes}"', f'class="{col} {classes}"', 1)
    tag_match = re.match(r"(<\w+)", html.strip())
    if tag_match:
        tag = tag_match.group(1)
        return html.replace(tag, f'{tag} class="{col}"', 1)
    return f'<div class="{col}">{html}</div>'


def dash_grid_row(
    items: list[str],
    spans: list[int],
    *,
    extra_classes: str = "",
) -> str:
    if len(items) != len(spans):
        raise ValueError("dash_grid_row items and spans must match")
    cells = "".join(add_col_span(item, span) for item, span in zip(items, spans))
    classes = "dash-grid"
    if extra_classes:
        classes = f"{classes} {extra_classes}"
    return f'<div class="{classes}">{cells}</div>'


def kpi_cols_class(count: int) -> str:
    if count <= 0:
        return "mini-cards"
    if 12 % count == 0:
        return f"mini-cards cols-{count}"
    return f"mini-cards cols-fit cols-fit-{count}"


def extract_style(html: str) -> str:
    match = re.search(r"<style>(.*?)</style>", html, re.S)
    if not match:
        raise ValueError("No <style> block in dashboard_v2.html")
    css = patch_print_css(match.group(1))
    page_breaks = print_section_break_css()
    extra = """
    :root {
      --grid-cols: 12;
      --grid-gutter: 8px;
      --dash-gap: var(--grid-gutter);
      --viz-cluster-gap: 4px;
      --section-inner-gap: var(--grid-gutter);
      --section-outer-gap: calc(var(--grid-gutter) * 2.25);
      --section-gap: var(--section-inner-gap);
      --chart-h-1: 220px;
      --chart-h-2: 200px;
      --chart-h-3: 172px;
      --chart-h-4: 158px;
      --chart-h-pair: 200px;
      --type-hero: clamp(30px, 3.6vw, 42px);
      --type-section: calc(22px * var(--font-scale));
      --type-kpi-value: clamp(24px, 3vw, 34px);
      --type-chart-title: calc(12.5px * var(--font-scale));
      --type-purpose: calc(10px * var(--font-scale));
      --type-narrative: calc(10px * var(--font-scale));
      --type-narrative-label: calc(8px * var(--font-scale));
      --type-kpi-label: calc(9px * var(--font-scale));
      --type-kpi-footnote: calc(8.5px * var(--font-scale));
      --kpi-card-h: 74px;
    }
    .dash-grid {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      align-items: stretch;
      width: 100%;
      min-width: 0;
    }
    .col-1 { grid-column: span 1; min-width: 0; }
    .col-2 { grid-column: span 2; min-width: 0; }
    .col-3 { grid-column: span 3; min-width: 0; }
    .col-4 { grid-column: span 4; min-width: 0; }
    .col-5 { grid-column: span 5; min-width: 0; }
    .col-6 { grid-column: span 6; min-width: 0; }
    .col-7 { grid-column: span 7; min-width: 0; }
    .col-8 { grid-column: span 8; min-width: 0; }
    .col-9 { grid-column: span 9; min-width: 0; }
    .col-10 { grid-column: span 10; min-width: 0; }
    .col-11 { grid-column: span 11; min-width: 0; }
    .col-12 { grid-column: span 12; min-width: 0; }
    #ui-content { min-height: 0; }
    .review-hero {
      padding: 18px 20px 10px !important;
      gap: 10px !important;
      border-bottom-width: 1px !important;
    }
    .review-hero h1 {
      font-size: var(--type-hero) !important;
      line-height: 1.06 !important;
      letter-spacing: -0.04em !important;
      font-weight: 700 !important;
    }
    .review-hero p:last-child {
      margin: 4px 0 0 !important;
      font-size: calc(13px * var(--font-scale)) !important;
      color: var(--muted) !important;
    }
    .hero-band {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      padding: 0 20px 14px;
      margin-bottom: var(--section-outer-gap);
      border-bottom: 1px solid #E2E8F0;
      background: linear-gradient(180deg, #FFFFFF 0%, #F8FAFC 100%);
    }
    .hero-band .kpi-deck,
    .hero-band .exec-scope {
      grid-column: 1 / -1;
    }
    .hero-band .kpi-deck {
      padding: 0 !important;
      gap: var(--grid-gutter) !important;
    }
    .exec-scope {
      margin-top: 8px;
      padding: 8px 10px;
      border: 1px solid #E2E8F0;
      border-radius: 6px;
      background: #F8FAFC;
    }
    .exec-scope p {
      margin: 0;
      color: #475569;
      font-size: calc(11.5px * var(--font-scale));
      line-height: 1.4;
    }
    .eyebrow {
      margin: 0 0 4px !important;
      font-size: calc(11px * var(--font-scale)) !important;
    }
    .dashboard-scope {
      grid-column: 1 / -1;
      margin: 0;
      padding: 7px 10px;
      border: 1px solid #E5E7EB;
      border-radius: 6px;
      background: #FAFAFA;
    }
    .dashboard-scope.scope-span-6 {
      grid-column: span 6;
    }
    .dashboard-scope p {
      margin: 0;
      color: var(--muted);
      line-height: 1.45;
      font-size: calc(12px * var(--font-scale));
    }
    .evidence-donut-row .donut-wrap {
      display: grid;
      grid-template-columns: minmax(96px, 0.22fr) minmax(0, 1.78fr);
      gap: 12px;
      align-items: center;
      margin: 0;
      padding: 12px 14px;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      background: #FFFFFF;
      min-height: var(--chart-h-2);
      box-sizing: border-box;
      width: 100%;
    }
    .evidence-donut-row .donut {
      width: 100%;
      max-width: 112px;
      height: auto;
      aspect-ratio: 1;
      justify-self: center;
    }
    .report-conclusion {
      grid-column: 1 / -1;
      margin: 0;
      padding: 11px 14px;
      border: 1px solid #BFDBFE;
      border-left: 4px solid #2563EB;
      border-radius: 10px;
      background: #EFF6FF;
      box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
    }
    .report-conclusion p {
      margin: 0;
      color: var(--ink);
      line-height: 1.45;
      font-size: calc(12px * var(--font-scale));
    }
    .paper-body.paper-grid {
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: var(--section-outer-gap);
      align-items: start;
      padding: 12px 20px 20px !important;
    }
    .paper-section {
      margin: 0 !important;
      padding: 0 !important;
      border-radius: 10px !important;
      border: 1px solid #CBD5E1 !important;
      background: #FAFBFC !important;
      box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05) !important;
      grid-column: span 12;
      overflow: hidden;
    }
    .paper-section.section-span-6 {
      grid-column: span 6;
    }
    .kpi-deck {
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding: 0 20px 2px !important;
    }
    .section-header-block .kpi-deck {
      padding: 0 !important;
      margin-top: 4px;
    }
    .kpi-row-label {
      margin: 0 0 4px;
      color: var(--muted);
      font-size: var(--type-kpi-label);
      font-weight: 700;
      letter-spacing: 0.09em;
      text-transform: uppercase;
    }
    .kpi-deck .kpi-row .mini-cards {
      display: grid !important;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr)) !important;
      gap: var(--grid-gutter) !important;
      padding: 0 !important;
      margin: 0 !important;
      align-items: stretch;
      width: 100%;
    }
    .kpi-deck .mini-cards.cols-3 > article { grid-column: span 4; }
    .kpi-deck .mini-cards.cols-4 > article { grid-column: span 3; }
    .kpi-deck .mini-cards.cols-6 > article { grid-column: span 2; }
    .kpi-deck .mini-cards.cols-2 > article { grid-column: span 6; }
    .kpi-deck .mini-cards.cols-1 > article { grid-column: span 12; }
    .kpi-deck .mini-cards.cols-fit-5 > article { grid-column: span 2; }
    .kpi-deck .mini-cards.cols-fit-5 > article:nth-child(1) { grid-column: 2 / span 2; }
    .kpi-deck .mini-cards.cols-fit-5 > article:nth-child(2) { grid-column: 4 / span 2; }
    .kpi-deck .mini-cards.cols-fit-5 > article:nth-child(3) { grid-column: 6 / span 2; }
    .kpi-deck .mini-cards.cols-fit-5 > article:nth-child(4) { grid-column: 8 / span 2; }
    .kpi-deck .mini-cards.cols-fit-5 > article:nth-child(5) { grid-column: 10 / span 2; }
    .kpi-deck .mini-cards article.kpi-card,
    .kpi-deck .mini-cards article {
      display: grid !important;
      grid-template-rows: min-content minmax(0, 1fr) min-content;
      grid-template-areas:
        "label"
        "value"
        "footnote";
      box-sizing: border-box;
      height: var(--kpi-card-h) !important;
      min-height: var(--kpi-card-h) !important;
      max-height: var(--kpi-card-h) !important;
      padding: 8px 10px !important;
      border-radius: 8px !important;
      box-shadow: none !important;
      border: 1px solid rgba(100, 116, 139, 0.14) !important;
      background: #FFFFFF !important;
      overflow: hidden;
    }
    .kpi-deck .mini-cards article .kpi-label {
      grid-area: label;
      margin: 0 0 4px !important;
      font-size: var(--type-kpi-label) !important;
      font-weight: 600 !important;
      letter-spacing: 0.06em !important;
      text-transform: uppercase !important;
      color: var(--muted) !important;
      line-height: 1.2 !important;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .kpi-deck .mini-cards article .kpi-value {
      grid-area: value;
      align-self: end;
      margin: 0 !important;
      font-size: var(--type-kpi-value) !important;
      font-weight: 700 !important;
      letter-spacing: -0.03em !important;
      font-variant-numeric: tabular-nums;
      font-feature-settings: "tnum" 1;
      line-height: 1 !important;
      color: #0F172A !important;
      text-align: left;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .kpi-deck .mini-cards article .kpi-footnote {
      grid-area: footnote;
      margin: 0 !important;
      padding-top: 4px !important;
      border-top: 1px solid rgba(100, 116, 139, 0.1);
      font-size: var(--type-kpi-footnote) !important;
      font-weight: 500;
      line-height: 1.2 !important;
      color: #94A3B8 !important;
      min-height: calc(1.2em + 4px);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .kpi-deck .mini-cards article > span {
      display: none !important;
    }
    .section-title {
      display: block !important;
      margin: 0 !important;
      gap: 0 !important;
    }
    .section-title h2 {
      margin: 0 !important;
      font-size: var(--type-section) !important;
      line-height: 1.1 !important;
      letter-spacing: -0.035em !important;
      font-weight: 700 !important;
      color: #0F172A !important;
    }
    .section-purpose,
    .section-title .section-lead {
      margin: 4px 0 0;
      color: #64748B;
      font-size: var(--type-purpose);
      font-weight: 500;
      line-height: 1.35;
    }
    .section-header-block {
      display: flex;
      flex-direction: column;
      gap: 3px;
      padding: 11px 14px 10px 16px;
      background: linear-gradient(90deg, #EFF6FF 0%, #F8FAFC 55%, #FAFBFC 100%);
      border-bottom: 1px solid #E2E8F0;
      border-left: 4px solid #2563EB;
    }
    .section-flow {
      display: flex;
      flex-direction: column;
      gap: var(--section-inner-gap);
    }
    .section-grid {
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: var(--section-inner-gap);
      align-items: start;
      padding: 0 12px 12px;
    }
    .section-grid > .section-header-block,
    .section-grid > .section-title,
    .section-grid > .kpi-deck,
    .section-flow > .kpi-deck {
      grid-column: 1 / -1;
    }
    .section-grid > .section-header-block {
      margin-left: -12px;
      margin-right: -12px;
      width: calc(100% + 24px);
    }
    .viz-group.viz-panel.section-panel {
      gap: var(--section-inner-gap);
    }
    .viz-group {
      margin: 0;
      min-width: 0;
      grid-column: span 12;
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
    }
    .viz-group.viz-panel {
      gap: var(--viz-cluster-gap);
    }
    .viz-group.viz-aside,
    .viz-stack-aside > .viz-aside,
    .viz-group.viz-below,
    .viz-stack-aside > .viz-below {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      align-items: stretch;
      min-width: 0;
    }
    .viz-aside > .panel-body,
    .viz-aside > .col-8.panel-body {
      grid-column: span 8;
      min-width: 0;
    }
    .viz-aside > .panel-lead,
    .viz-aside > .col-4.panel-lead {
      grid-column: span 4;
      min-width: 0;
    }
    .viz-below > .panel-body,
    .viz-below > .col-12.panel-body,
    .viz-below > .panel-lead,
    .viz-below > .col-12.panel-lead {
      grid-column: span 12;
      min-width: 0;
    }
    .paper-section.section-span-6 .viz-group.viz-aside,
    .paper-section.section-span-6 .viz-stack-aside > .viz-aside,
    .paper-section.section-span-6 .viz-group.viz-below,
    .paper-section.section-span-6 .viz-stack-aside > .viz-below {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
    }
    .paper-section.section-span-6 .viz-aside > .panel-body,
    .paper-section.section-span-6 .viz-aside > .col-8.panel-body,
    .paper-section.section-span-6 .viz-below > .panel-body,
    .paper-section.section-span-6 .viz-below > .col-12.panel-body {
      grid-column: span 12;
    }
    .paper-section.section-span-6 .viz-aside > .panel-lead,
    .paper-section.section-span-6 .viz-aside > .col-4.panel-lead,
    .paper-section.section-span-6 .viz-below > .panel-lead,
    .paper-section.section-span-6 .viz-below > .col-12.panel-lead {
      grid-column: span 12;
    }
    .viz-aside > .panel-body {
      min-width: 0;
    }
    .viz-aside > .panel-lead {
      display: flex;
      flex-direction: column;
      justify-content: flex-start;
      min-width: 0;
    }
    .viz-stack-aside {
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
      min-width: 0;
    }
    .viz-stack-below {
      display: flex;
      flex-direction: column;
      gap: var(--section-inner-gap);
      min-width: 0;
    }
    .viz-narrative-row {
      width: 100%;
      min-width: 0;
    }
    .viz-narrative-row .section-narrative {
      margin: 0;
    }
    .viz-narrative-row .section-narrative--strip {
      margin: 0;
    }
    .viz-narrative-row .narrative-block {
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .viz-bundle {
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
      min-width: 0;
    }
    .section-flow > .section-title {
      margin-bottom: 0;
    }
    .section-narrative {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin: 0;
      padding: 8px 9px;
      background: #F8FAFC;
      border: 1px solid #E2E8F0;
      border-radius: 6px;
    }
    .section-narrative--strip {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      align-items: start;
    }
    .section-narrative--strip .narrative-block {
      grid-column: span 4;
      min-width: 0;
    }
    .section-narrative--strip .narrative-block + .narrative-block {
      padding-top: 0;
      border-top: 0;
      padding-left: 0;
      border-left: 0;
    }
    .section-narrative--strip .narrative-block:first-child {
      padding-left: 0;
      border-left: 0;
    }
    .table-panel {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      min-width: 0;
    }
    .viz-group-charts.data-profile-layout {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      align-items: start;
    }
    .data-profile-layout .profile-chart {
      grid-column: span 12;
      min-width: 0;
    }
    .data-profile-layout .profile-narrative {
      grid-column: span 12;
      margin: 0;
    }
    .data-profile-layout .profile-narrative .section-narrative {
      margin: 0;
    }
    .data-profile-layout .table-panel {
      grid-column: span 12;
      margin-top: 0;
    }
    .viz-group-charts.evidence-layout {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      align-items: stretch;
    }
    .viz-group-charts.evidence-layout > .col-6,
    .viz-group-charts.evidence-layout > figure.col-6,
    .viz-group-charts.evidence-layout > .col-8,
    .viz-group-charts.evidence-layout > figure.col-8,
    .viz-group-charts.evidence-layout > .col-4,
    .viz-group-charts.evidence-layout > figure.col-4 {
      grid-column: span 6;
    }
    .viz-group-charts.evidence-layout > figure.col-6,
    .viz-group-charts.evidence-layout > figure.col-6.chart-block {
      width: 100%;
    }
    .cost-model-layout {
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
    }
    .cost-model-layout .viz-narrative-row {
      margin-top: 2px;
    }
    .cost-model-layout .cost-model-tail > figure.col-8,
    .cost-model-layout .cost-model-tail > .col-8.chart-block {
      height: var(--chart-h-1);
      min-height: var(--chart-h-1);
    }
    .cost-model-layout .cost-model-tail > .table-block.col-4,
    .cost-model-layout .cost-model-tail > figure.col-4 {
      align-self: stretch;
    }
    .evidence-layout .donut-wrap {
      display: grid;
      grid-template-columns: minmax(88px, 0.85fr) minmax(0, 1.15fr);
      gap: 10px;
      align-items: center;
      margin: 0;
      padding: 10px 12px;
      border: 1px solid #E2E8F0;
      border-radius: 8px;
      background: #FFFFFF;
      height: 100%;
      min-height: var(--chart-h-2);
      box-sizing: border-box;
    }
    .evidence-layout .donut {
      width: 100%;
      max-width: 108px;
      height: auto;
      aspect-ratio: 1;
      justify-self: center;
    }
    .evidence-layout .donut-value {
      font-size: calc(22px * var(--font-scale)) !important;
    }
    .evidence-layout .donut-label {
      font-size: calc(10px * var(--font-scale)) !important;
    }
    .evidence-layout .donut-legend {
      gap: 4px;
    }
    .evidence-layout .donut-legend li {
      grid-template-columns: 8px minmax(0, 1fr) auto;
      gap: 6px;
      font-size: calc(10px * var(--font-scale));
    }
    .evidence-layout .donut-legend li span {
      width: 8px;
      height: 8px;
    }
    .evidence-layout .donut-legend strong {
      font-weight: 600;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .narrative-block {
      display: flex;
      flex-direction: column;
      gap: 2px;
    }
    .narrative-block + .narrative-block {
      padding-top: 6px;
      border-top: 1px solid #E2E8F0;
    }
    .narrative-label {
      margin: 0;
      font-size: var(--type-narrative-label);
      font-weight: 700;
      letter-spacing: 0.09em;
      text-transform: uppercase;
      color: #94A3B8;
      line-height: 1.2;
    }
    .narrative-text {
      margin: 0;
      font-size: var(--type-narrative);
      line-height: 1.4;
      color: #475569;
      font-weight: 400;
    }
    .narrative-block--insights .narrative-text {
      font-size: calc(10.5px * var(--font-scale));
      font-weight: 500;
      color: #334155;
    }
    .narrative-block--engineering .narrative-text {
      font-size: var(--type-narrative);
      color: #64748B;
    }
    .narrative-block--recommendation {
      padding: 6px 8px 6px 10px;
      margin-top: 2px;
      background: #EFF6FF;
      border: 1px solid #BFDBFE;
      border-left: 3px solid #3B82F6;
      border-radius: 4px;
    }
    .narrative-block--recommendation + .narrative-block,
    .narrative-block + .narrative-block--recommendation {
      border-top: 0;
      padding-top: 0;
    }
    .narrative-block--recommendation .narrative-label {
      color: #2563EB;
    }
    .narrative-block--recommendation .narrative-text {
      color: #1E3A5F;
      font-weight: 500;
      font-size: calc(10px * var(--font-scale));
    }
    .slide-callout,
    .slide-headline,
    .slide-action,
    .slide-purpose { display: none; }
    .viz-aside > .panel-lead .table-block {
      margin-top: 4px;
    }
    .viz-aside > .panel-lead .table-wrap {
      max-height: none;
    }
    .viz-group-charts {
      margin: 0;
      min-width: 0;
    }
    figure.chart-block,
    .viz-group .chart-block {
      display: flex;
      flex-direction: column;
      margin: 0;
      padding: 0;
      min-width: 0;
      border: 1px solid rgba(100, 116, 139, 0.14);
      border-radius: 8px;
      background: #FFFFFF;
      overflow: hidden;
    }
    figure.chart-block svg,
    .viz-group .chart-block svg,
    .viz-group-charts svg.review-chart,
    .viz-group-charts svg.scatter-chart {
      display: block;
      width: 100%;
      height: 100%;
      flex: 1 1 auto;
      margin: 0 !important;
      border: 0 !important;
      border-radius: 0 !important;
      box-shadow: none !important;
      max-height: none !important;
      object-fit: contain;
    }
    .viz-group-charts.chart-row > figure.chart-block,
    .viz-group-charts.chart-row > .chart-block,
    .dash-grid.chart-row > .col-6.chart-block,
    .dash-grid.chart-row > figure.col-6,
    .viz-group-charts.paired-rows .dash-grid.chart-row > figure.col-6,
    .viz-group-charts.paired-rows .chart-row > figure.chart-block,
    .viz-group-charts.paired-rows .chart-row > .chart-block,
    .viz-stack-aside .dash-grid.chart-row > figure.col-6,
    .viz-stack-aside .viz-group-charts.chart-row > figure.chart-block,
    .viz-stack-aside .viz-group-charts.chart-row > .chart-block,
    .viz-group-charts.evidence-layout > figure.chart-block,
    .viz-group-charts.evidence-layout > .chart-block,
    .viz-group-charts.evidence-layout > figure.col-6 {
      height: var(--chart-h-2);
      min-height: var(--chart-h-2);
    }
    .viz-group-charts.chart-row-3 > figure.chart-block,
    .viz-group-charts.chart-row-3 > .chart-block,
    .dash-grid.chart-row-3 > .col-4.chart-block,
    .dash-grid.chart-row-3 > figure.col-4,
    .viz-group-charts.panel-stack .dash-grid.chart-row-3 > figure.col-4,
    .viz-group-charts.panel-stack .chart-row-3 > figure.chart-block,
    .viz-group-charts.panel-stack .chart-row-3 > .chart-block {
      height: var(--chart-h-3);
      min-height: var(--chart-h-3);
    }
    .viz-group-charts.chart-grid-4 > figure.chart-block,
    .viz-group-charts.chart-grid-4 > .chart-block,
    .dash-grid.chart-grid-4 > figure.col-6,
    .viz-group-charts.paired-rows .dash-grid.chart-grid-4 > figure.col-6 {
      height: var(--chart-h-4);
      min-height: var(--chart-h-4);
    }
    .viz-group-charts.chart-table-pair > figure.chart-block,
    .viz-group-charts.chart-table-pair > .chart-block,
    .dash-grid.chart-table-pair > figure.col-8,
    .viz-group-charts.waterfall-chart-table .chart-table-pair > figure.chart-block,
    .viz-group-charts.waterfall-chart-table .chart-table-pair > .chart-block {
      height: var(--chart-h-pair);
      min-height: var(--chart-h-pair);
    }
    .dash-grid.chart-single > figure.col-12,
    .viz-group-charts .dash-grid.chart-single > figure.col-12,
    .dash-grid.evidence-slopes > figure.col-12 {
      height: var(--chart-h-1);
      min-height: var(--chart-h-1);
    }
    .evidence-donut-row > figure.col-12 {
      height: auto;
      min-height: var(--chart-h-2);
    }
    .data-profile-layout .profile-chart > figure.chart-block,
    .viz-group-charts.coverage-layout .dash-grid.chart-single > figure.col-12,
    .viz-group-charts.coverage-layout > figure.chart-block {
      height: var(--chart-h-1);
      min-height: var(--chart-h-1);
    }
    .viz-group-charts.evidence-layout > figure.chart-block .donut-wrap {
      flex: 1 1 auto;
      height: auto;
      min-height: 0;
      margin: 0;
    }
    .viz-group-charts.evidence-layout > figure.chart-block:has(.donut-wrap) svg {
      width: auto;
      height: auto;
      flex: 0 0 auto;
    }
    .waterfall-card {
      padding: 8px !important;
    }
    .waterfall-card h3 {
      margin: 0 0 3px !important;
      font-size: var(--type-chart-title) !important;
      font-weight: 600 !important;
      letter-spacing: -0.02em !important;
      line-height: 1.2 !important;
      color: #0F172A !important;
    }
    .waterfall-card p {
      margin: 0 0 5px !important;
      font-size: calc(9.5px * var(--font-scale)) !important;
      color: #64748B !important;
      line-height: 1.3 !important;
    }
    .viz-group-charts.panel-stack {
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
    }
    .viz-group-charts.paired-rows {
      display: flex;
      flex-direction: column;
      gap: var(--viz-cluster-gap);
    }
    .dash-grid.chart-row > .col-6,
    .dash-grid.chart-row-3 > .col-4,
    .dash-grid.chart-grid-4 > .col-6,
    .dash-grid.chart-table-pair > .col-8,
    .dash-grid.chart-table-pair > .col-4,
    .dash-grid.waterfall-grid > .col-6 {
      min-width: 0;
    }
    .dash-grid.waterfall-grid {
      align-items: stretch;
    }
    .waterfall-grid .waterfall-card {
      height: 100%;
      min-height: var(--chart-h-4);
      display: flex;
      flex-direction: column;
    }
    .viz-group-charts.panel-stack .two-col.viz-group-pair,
    .viz-group-charts.two-col.viz-group-pair,
    .table-panel.two-col.viz-group-pair,
    .table-sheet.two-col.viz-group-pair {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
    }
    .table-panel.two-col.viz-group-pair > .col-6,
    .table-panel.two-col.viz-group-pair > .table-block.col-6 {
      grid-column: span 6;
    }
    .viz-aside > .panel-body > .aside-primary {
      display: flex;
      flex-direction: column;
      gap: var(--dash-gap);
      min-width: 0;
    }
    .panel-lead .aside-secondary {
      margin-top: var(--dash-gap);
    }
    .panel-lead .section-narrative + .table-block,
    .panel-lead .section-narrative + .aside-secondary {
      margin-top: 8px;
    }
    .viz-group .chart-block,
    .viz-group .table-block,
    .viz-group .waterfall-card {
      margin: 0;
      min-width: 0;
    }
    .viz-group-charts svg,
    .viz-group-charts .table-wrap {
      width: 100%;
    }
    .paper-section svg:not(.chart-block svg):not(.viz-group-charts svg) {
      max-height: var(--chart-h-1);
    }
    .viz-caption { display: none; }
    .chart-block, .table-block { margin: 0; }
    .paper-section .table-wrap + .review-chart,
    .paper-section .review-chart + .table-wrap,
    .paper-section .heatmap-block + .donut-wrap {
      margin-top: 0 !important;
    }
    .paper-section h3 { margin: 8px 0 4px !important; }
    .table-intro { display: none; }
    .table-block {
      margin: 0;
      min-width: 0;
    }
    .table-block .dash-table-wrap {
      overflow: hidden;
      border: 1px solid rgba(100, 116, 139, 0.14);
      border-radius: 8px;
      background: #FFFFFF;
      box-shadow: none;
    }
    .table-block .dash-table-wrap .table-wrap {
      border: 0;
      border-radius: 0;
      background: transparent;
      overflow: visible;
    }
    table.dash-table {
      width: 100%;
      border-collapse: separate;
      border-spacing: 0;
      background: #FFFFFF;
      font-size: calc(11px * var(--font-scale));
    }
    table.dash-table thead th {
      padding: 7px 10px;
      border-bottom: 1px solid #E2E8F0;
      background: #F8FAFC;
      color: #64748B;
      font-size: calc(9px * var(--font-scale));
      font-weight: 700;
      letter-spacing: 0.07em;
      text-transform: uppercase;
      line-height: 1.25;
      vertical-align: bottom;
    }
    table.dash-table tbody td {
      padding: 6px 10px;
      border-bottom: 1px solid #F1F5F9;
      color: #334155;
      font-size: calc(11px * var(--font-scale));
      line-height: 1.35;
      vertical-align: top;
    }
    table.dash-table tbody tr:last-child td {
      border-bottom: 0;
    }
    table.dash-table tbody tr:nth-child(even) td {
      background: #F1F5F9;
    }
    table.dash-table tbody tr:nth-child(odd) td {
      background: #FFFFFF;
    }
    table.dash-table th.col-text,
    table.dash-table td.col-text {
      text-align: left;
      font-weight: 500;
    }
    table.dash-table th.col-num,
    table.dash-table td.col-num {
      text-align: right;
      font-variant-numeric: tabular-nums;
      font-feature-settings: "tnum" 1;
      font-family: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: calc(10.5px * var(--font-scale));
      white-space: nowrap;
    }
    table.dash-table td.col-text {
      font-family: inherit;
      white-space: normal;
      word-break: normal;
    }
    .paper-section table.dash-table td.col-text {
      font-family: 'IBM Plex Sans', sans-serif !important;
    }
    table.dash-table .val-emphasis {
      font-weight: 700;
      color: #0F172A;
    }
    table.dash-table td.col-num .val-emphasis {
      color: #B45309;
    }
    .panel-lead table.dash-table {
      font-size: calc(10px * var(--font-scale));
    }
    .panel-lead table.dash-table thead th {
      font-size: calc(8px * var(--font-scale));
      padding: 5px 7px;
    }
    .panel-lead table.dash-table tbody td {
      padding: 4px 7px;
      font-size: calc(9.5px * var(--font-scale));
    }
    @media screen and (max-width: 1100px) {
      .dashboard-scope.scope-span-6,
      .paper-section.section-span-6 {
        grid-column: span 12;
      }
      .viz-group.coverage-layout,
      .viz-group.viz-aside,
      .viz-group.viz-below,
      .viz-stack-aside > .viz-aside,
      .viz-stack-aside > .viz-below,
      .dash-grid.viz-aside,
      .dash-grid.viz-below {
        grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr)) !important;
      }
      .viz-aside > .panel-body,
      .viz-aside > .col-8.panel-body,
      .viz-aside > .panel-lead,
      .viz-aside > .col-4.panel-lead,
      .viz-below > .panel-body,
      .viz-below > .panel-lead,
      .dash-grid > .col-4,
      .dash-grid > .col-6,
      .dash-grid > .col-8 {
        grid-column: span 12 !important;
      }
      .viz-aside > .panel-lead {
        order: 2;
      }
    }
    @media screen and (max-width: 720px) {
      .kpi-deck { padding: 0 16px 8px; }
      .dash-grid > [class*="col-"] {
        grid-column: span 12 !important;
      }
      .kpi-deck .mini-cards > article {
        grid-column: span 12 !important;
      }
    }
    #ui-toolbar {
      position: fixed; bottom: 16px; right: 16px; z-index: 9999;
      display: flex; align-items: center; gap: 2px;
      background: rgba(255,255,255,0.92); border: 1px solid #E5E7EB;
      padding: 4px 6px; border-radius: 100px;
      box-shadow: 0 8px 24px rgba(16,24,40,.12);
    }
    #ui-toolbar button {
      width: 30px; height: 30px; border: none; border-radius: 50%;
      background: transparent; cursor: pointer; color: #374151;
    }
    #ui-toolbar span {
      font-size: 11px; font-weight: 600; min-width: 36px;
      text-align: center; color: #6B7280;
    }
    @media print {
      :root {
        --grid-gutter: 1.5mm;
        --dash-gap: var(--grid-gutter);
        --viz-cluster-gap: 1mm;
        --section-inner-gap: 1.75mm;
        --section-outer-gap: 2.75mm;
        --section-gap: var(--section-inner-gap);
        --chart-h-1: 28mm;
        --chart-h-2: 25mm;
        --chart-h-3: 25mm;
        --chart-h-4: 21mm;
        --chart-h-pair: 25mm;
      }
      #paper-content, #ui-content { min-height: 0 !important; }
      #ui-toolbar { display: none !important; }
      .paper-section .table-wrap + .review-chart,
      .paper-section .review-chart + .table-wrap,
      .paper-section .heatmap-block + .donut-wrap,
      .chart-block, figure { margin: 0 !important; }
      .review-hero {
        padding: 0 0 1.5mm !important;
        break-after: avoid !important;
        border-bottom: 0 !important;
      }
      .review-hero h1 { font-size: 17pt !important; line-height: 1.06 !important; margin-bottom: 0.5mm !important; }
      .review-hero p { font-size: 7.5pt !important; margin: 0 !important; color: #64748B !important; }
      .eyebrow { margin-bottom: 0.5mm !important; font-size: 7pt !important; }
      .hero-band {
        padding: 0 0 1.5mm !important;
        margin-bottom: var(--section-outer-gap) !important;
        border-bottom: 1px solid #E2E8F0 !important;
        background: #fff !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
      }
      .hero-band .kpi-deck { padding: 0 !important; }
      .kpi-deck { padding: 0 0 1mm !important; gap: 1.25mm !important; }
      .kpi-deck .kpi-row .mini-cards {
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: 1.25mm !important;
        margin-bottom: 0 !important;
        padding: 0 !important;
      }
      .kpi-deck .mini-cards article.kpi-card,
      .kpi-deck .mini-cards article {
        display: grid !important;
        grid-template-rows: auto auto auto !important;
        height: auto !important;
        min-height: 15mm !important;
        max-height: none !important;
        padding: 1.25mm 1.75mm !important;
        border-radius: 2px !important;
        border: 1px solid #E2E8F0 !important;
        box-shadow: none !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        overflow: visible !important;
      }
      .kpi-deck .mini-cards article .kpi-label {
        font-size: 5.5pt !important;
        margin: 0 0 0.5mm !important;
        letter-spacing: 0.06em !important;
        text-transform: uppercase !important;
        line-height: 1.15 !important;
      }
      .kpi-deck .mini-cards article .kpi-value {
        font-size: 11pt !important;
        margin: 0 !important;
        color: #0F172A !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em !important;
        line-height: 1.05 !important;
        text-align: left !important;
        font-variant-numeric: tabular-nums !important;
        align-self: end !important;
        overflow: visible !important;
        text-overflow: clip !important;
      }
      .kpi-deck .mini-cards article .kpi-footnote {
        font-size: 5pt !important;
        line-height: 1.15 !important;
        margin: 0 !important;
        padding-top: 0.4mm !important;
        min-height: 0 !important;
        color: #94A3B8 !important;
        border-top: 1px solid rgba(100, 116, 139, 0.1) !important;
        overflow: visible !important;
        text-overflow: clip !important;
      }
      .kpi-row-label { font-size: 5.5pt !important; margin-bottom: 0.5mm !important; }
      .exec-scope {
        margin-top: 1mm !important;
        padding: 1mm 1.5mm !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 2px !important;
        background: #F8FAFC !important;
      }
      .exec-scope p {
        font-size: 7pt !important;
        line-height: 1.3 !important;
        color: #475569 !important;
      }
      .dashboard-scope,       .evidence-slopes > figure.col-12 {
        height: 24mm !important;
        min-height: 24mm !important;
      }
      .evidence-donut-row > figure.col-12,
      .evidence-donut-row .donut-wrap {
        min-height: 22mm !important;
      }
      .report-conclusion {
        margin-top: var(--section-inner-gap) !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .dashboard-scope p, .report-conclusion p {
        font-size: 7.5pt !important;
        line-height: 1.3 !important;
      }
      .section-lead {
        font-size: 7pt !important;
        margin: 0.25mm 0 0 !important;
        line-height: 1.15 !important;
        color: #64748B !important;
      }
      .section-purpose {
        font-size: 6.5pt !important;
        margin: 0.35mm 0 0 !important;
        line-height: 1.25 !important;
        color: #64748B !important;
      }
      .section-header-block {
        padding: 1.5mm 2mm 1.25mm 2.5mm !important;
        margin-left: -1.5mm !important;
        margin-right: -1.5mm !important;
        width: calc(100% + 3mm) !important;
        background: linear-gradient(90deg, #EFF6FF 0%, #F8FAFC 55%, #FAFBFC 100%) !important;
        border-bottom: 1px solid #E2E8F0 !important;
        border-left: 1.25mm solid #2563EB !important;
        gap: 0.35mm !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid-page !important;
        page-break-after: avoid !important;
      }
      .section-narrative {
        padding: 1.25mm 1.5mm !important;
        gap: 1mm !important;
        background: #F8FAFC !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 2px !important;
      }
      .section-narrative--strip {
        display: grid !important;
        grid-template-columns: repeat(3, minmax(0, 1fr)) !important;
        gap: 1.5mm !important;
        align-items: start !important;
      }
      .section-narrative--strip .narrative-block + .narrative-block {
        padding-top: 0 !important;
        border-top: 0 !important;
        padding-left: 1.5mm !important;
        border-left: 1px solid #E2E8F0 !important;
      }
      .section-narrative--strip .narrative-block:first-child {
        padding-left: 0 !important;
        border-left: 0 !important;
      }
      .paper-section.section-span-6 .section-narrative--strip {
        grid-template-columns: 1fr !important;
        gap: 0.75mm !important;
      }
      .paper-section.section-span-6 .section-narrative--strip .narrative-block + .narrative-block {
        padding-left: 0 !important;
        border-left: 0 !important;
        padding-top: 0.5mm !important;
        border-top: 1px solid #E2E8F0 !important;
      }
      .narrative-block + .narrative-block {
        padding-top: 0.75mm !important;
        border-top: 1px solid #E2E8F0 !important;
      }
      .narrative-block--recommendation {
        padding: 1mm 1.25mm 1mm 1.5mm !important;
        background: #EFF6FF !important;
        border: 1px solid #BFDBFE !important;
        border-left: 2px solid #3B82F6 !important;
        border-radius: 2px !important;
      }
      .narrative-block--recommendation + .narrative-block,
      .narrative-block + .narrative-block--recommendation {
        border-top: 0 !important;
        padding-top: 0 !important;
      }
      .narrative-label {
        font-size: 5pt !important;
        letter-spacing: 0.07em !important;
        margin: 0 !important;
        color: #94A3B8 !important;
      }
      .narrative-text {
        font-size: 6.5pt !important;
        line-height: 1.3 !important;
        color: #475569 !important;
        font-weight: 400 !important;
      }
      .narrative-block--insights .narrative-text {
        font-size: 7pt !important;
        font-weight: 500 !important;
        color: #334155 !important;
      }
      .narrative-block--engineering .narrative-text {
        font-size: 6.5pt !important;
        color: #64748B !important;
      }
      .narrative-block--recommendation .narrative-label {
        color: #2563EB !important;
      }
      .narrative-block--recommendation .narrative-text {
        color: #1E3A5F !important;
        font-weight: 500 !important;
        font-size: 6.5pt !important;
      }
      .paper-body.paper-grid {
        display: grid !important;
        grid-template-columns: repeat(12, 1fr) !important;
        gap: var(--section-outer-gap) !important;
        padding: 0 !important;
      }
      .paper-section {
        margin: 0 !important;
        padding: 0 !important;
        break-inside: auto !important;
        page-break-inside: auto !important;
        border: 1px solid #CBD5E1 !important;
        border-radius: 2px !important;
        box-shadow: none !important;
        background: #FAFBFC !important;
        overflow: hidden !important;
      }
      __PRINT_SECTION_BREAKS__
      #scale .viz-group-charts.chart-row > figure.chart-block,
      #scale .dash-grid.chart-row > figure.col-6,
      #operator .viz-group-charts.chart-row > figure.chart-block,
      #operator .dash-grid.chart-row > figure.col-6 {
        height: 24mm !important;
        min-height: 24mm !important;
      }
      #coverage .dash-grid.chart-single > figure.col-12 {
        height: 24mm !important;
        min-height: 24mm !important;
      }
      #data-profile .viz-group-charts.data-profile-layout {
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      #data-profile .data-profile-layout .profile-chart,
      #data-profile .data-profile-layout .table-panel {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .hero-band .kpi-deck .kpi-row .mini-cards article.kpi-card,
      .hero-band .kpi-deck .kpi-row .mini-cards article {
        height: auto !important;
        min-height: 13.5mm !important;
        max-height: none !important;
        overflow: visible !important;
      }
      .hero-band .kpi-deck .mini-cards article .kpi-value {
        font-size: 10pt !important;
      }
      .hero-band .kpi-deck { gap: 1mm !important; }
      .hero-band .exec-scope {
        margin-top: 1mm !important;
        padding: 0.75mm 1.25mm !important;
      }
      .paper-section.section-span-6 { grid-column: span 6 !important; }
      .paper-section.section-span-6 {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .dashboard-scope.scope-span-6 { grid-column: span 6 !important; }
      .section-grid,
      .section-flow {
        gap: var(--section-inner-gap) !important;
      }
      .section-grid {
        padding: 0 1.5mm 1.5mm !important;
      }
      .section-grid > .section-header-block {
        margin-left: -1.5mm !important;
        margin-right: -1.5mm !important;
        width: calc(100% + 3mm) !important;
      }
      .section-header-block + .viz-panel.viz-aside,
      .section-header-block + .viz-panel > .viz-aside {
        break-before: avoid-page !important;
        page-break-before: avoid !important;
      }
      .section-title {
        margin-bottom: 0.5mm !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .section-title .section-lead {
        break-before: avoid !important;
        page-break-before: avoid !important;
      }
      .viz-group {
        gap: var(--viz-cluster-gap) !important;
      }
      .viz-panel {
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      .viz-group.viz-aside,
      .viz-stack-aside > .viz-aside,
      .dash-grid.viz-aside {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        align-items: stretch !important;
      }
      .viz-group.viz-below,
      .viz-stack-aside > .viz-below,
      .dash-grid.viz-below {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
      }
      .viz-aside > .panel-body,
      .viz-aside > .col-8.panel-body {
        grid-column: span 8 !important;
      }
      .viz-aside > .panel-lead,
      .viz-aside > .col-4.panel-lead {
        grid-column: span 4 !important;
      }
      .viz-below > .panel-body,
      .viz-below > .panel-lead,
      .viz-below > .col-12.panel-body,
      .viz-below > .col-12.panel-lead {
        grid-column: span 12 !important;
      }
      .viz-aside > .panel-lead {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .viz-aside > .panel-body {
        break-before: avoid !important;
        page-break-before: avoid !important;
        min-width: 0 !important;
      }
      .viz-stack-aside {
        display: flex !important;
        flex-direction: column !important;
        gap: var(--dash-gap) !important;
      }
      .viz-stack-below {
        display: flex !important;
        flex-direction: column !important;
        gap: var(--section-inner-gap) !important;
      }
      .viz-narrative-row .section-narrative--strip {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
      }
      .viz-narrative-row .section-narrative--strip .narrative-block {
        grid-column: span 4 !important;
      }
      .cost-model-layout .cost-model-tail > figure.col-8,
      .cost-model-layout .cost-model-tail > .col-8.chart-block {
        height: 32mm !important;
        min-height: 32mm !important;
      }
      .cost-model-layout .cost-model-tail > .table-block.col-4 .dash-table-wrap {
        height: 100% !important;
      }
      #execution-diagnostics .viz-stack-below {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      #execution-diagnostics .viz-narrative-row,
      #execution-diagnostics .viz-narrative-row .section-narrative,
      #execution-diagnostics .narrative-block {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      #execution-diagnostics table.dash-table {
        font-size: 4.75pt !important;
        table-layout: fixed !important;
        width: 100% !important;
      }
      #execution-diagnostics table.dash-table thead th,
      #execution-diagnostics table.dash-table tbody td {
        padding: 0.45mm 0.75mm !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
      }
      #execution-diagnostics table.dash-table th.col-text,
      #execution-diagnostics table.dash-table td.col-text {
        white-space: nowrap !important;
      }
      .viz-narrative-row .section-narrative,
      .viz-narrative-row .section-narrative--strip,
      .viz-narrative-row .narrative-block {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .evidence-layout .donut-wrap {
        min-height: var(--chart-h-2) !important;
        height: 100% !important;
      }
      .chart-table-aside .aside-primary,
      .chart-table-aside .aside-secondary {
        display: flex !important;
        flex-direction: column !important;
        gap: var(--dash-gap) !important;
      }
      .table-panel,
      .table-panel.two-col.viz-group-pair {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        break-before: avoid !important;
        page-break-before: avoid !important;
        break-inside: auto !important;
        page-break-inside: auto !important;
        margin-top: 1mm !important;
      }
      .table-panel.two-col.viz-group-pair > .col-6,
      .table-panel.two-col.viz-group-pair > .table-block.col-6 {
        grid-column: span 6 !important;
      }
      .table-panel > .table-block {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .table-sheet {
        break-before: avoid !important;
        page-break-before: avoid !important;
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      .table-sheet.two-col.viz-group-pair {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
      }
      .table-sheet.two-col.viz-group-pair > .col-6,
      .table-sheet.two-col.viz-group-pair > .table-block.col-6 {
        grid-column: span 6 !important;
      }
      .table-sheet > .table-block {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .section-grid > .kpi-deck,
      .section-header-block .kpi-deck {
        break-before: avoid !important;
        page-break-before: avoid !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .viz-aside > .panel-lead .table-wrap {
        max-height: none !important;
        overflow: visible !important;
      }
      .slide-callout { display: none !important; }
      .chart-row,
      .chart-row-3,
      .chart-grid-4,
      .chart-table-pair,
      .paired-rows > .chart-row,
      .panel-stack > .waterfall-grid,
      .panel-stack > .chart-table-pair,
      .viz-group-charts.chart-table-aside,
      .chart-table-aside .aside-primary,
      .chart-table-aside .aside-secondary,
      .viz-aside > .panel-body > .aside-primary,
      .panel-lead .aside-secondary {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .paired-rows,
      .viz-stack-aside {
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      .viz-stack-aside > .viz-aside {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .chart-block,
      .table-block,
      figure.chart-block,
      figure.table-block {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .viz-group-charts.panel-stack,
      .viz-group-charts.paired-rows {
        display: flex !important;
        flex-direction: column !important;
        gap: var(--viz-cluster-gap) !important;
      }
      .dash-grid.chart-row,
      .dash-grid.chart-grid-4,
      .viz-group-charts.paired-rows .dash-grid.chart-row,
      .viz-group-charts.panel-stack .dash-grid.chart-row,
      .viz-group-charts.chart-row {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        align-items: stretch !important;
      }
      .dash-grid.chart-row-3,
      .viz-group-charts.panel-stack .dash-grid.chart-row-3,
      .viz-group-charts.chart-row-3 {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        align-items: stretch !important;
      }
      .dash-grid.waterfall-grid,
      .viz-group-charts.panel-stack .dash-grid.waterfall-grid,
      .viz-group-charts.waterfall-grid {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        align-items: stretch !important;
      }
      .dash-grid.chart-table-pair,
      .viz-group-charts.panel-stack .dash-grid.chart-table-pair,
      .viz-group-charts.chart-table-pair,
      .viz-group-charts.waterfall-chart-table .dash-grid.chart-table-pair {
        display: grid !important;
        grid-template-columns: repeat(12, minmax(0, 1fr)) !important;
        gap: var(--grid-gutter) !important;
        align-items: stretch !important;
      }
      .dash-grid.chart-row > .col-6,
      .dash-grid.chart-grid-4 > .col-6,
      .dash-grid.waterfall-grid > .col-6 {
        grid-column: span 6 !important;
      }
      .dash-grid.chart-row-3 > .col-4 {
        grid-column: span 4 !important;
      }
      .dash-grid.chart-table-pair > .col-8 {
        grid-column: span 8 !important;
      }
      .dash-grid.chart-table-pair > .col-4 {
        grid-column: span 4 !important;
      }
      .dash-grid.chart-single > .col-12 {
        grid-column: span 12 !important;
      }
      figure.chart-block,
      .viz-group .chart-block {
        display: flex !important;
        flex-direction: column !important;
        margin: 0 !important;
        padding: 0 !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 2px !important;
        background: #FFFFFF !important;
        overflow: hidden !important;
      }
      figure.chart-block svg,
      .viz-group .chart-block svg,
      .viz-group-charts svg.review-chart,
      .viz-group-charts svg.scatter-chart {
        width: 100% !important;
        height: 100% !important;
        flex: 1 1 auto !important;
        margin: 0 !important;
        border: 0 !important;
        border-radius: 0 !important;
        max-height: none !important;
      }
      .viz-group-charts.chart-row > figure.chart-block,
      .viz-group-charts.chart-row > .chart-block,
      .dash-grid.chart-row > figure.col-6,
      .dash-grid.chart-row > .col-6.chart-block,
      .viz-group-charts.paired-rows .dash-grid.chart-row > figure.col-6,
      .viz-group-charts.paired-rows .chart-row > figure.chart-block,
      .viz-group-charts.paired-rows .chart-row > .chart-block,
      .viz-stack-aside .dash-grid.chart-row > figure.col-6,
      .viz-stack-aside .viz-group-charts.chart-row > figure.chart-block,
      .viz-stack-aside .viz-group-charts.chart-row > .chart-block,
      .viz-group-charts.evidence-layout > figure.chart-block,
      .viz-group-charts.evidence-layout > .chart-block {
        height: var(--chart-h-2) !important;
        min-height: var(--chart-h-2) !important;
      }
      .viz-group-charts.chart-row-3 > figure.chart-block,
      .viz-group-charts.chart-row-3 > .chart-block,
      .dash-grid.chart-row-3 > figure.col-4,
      .viz-group-charts.panel-stack .dash-grid.chart-row-3 > figure.col-4,
      .viz-group-charts.panel-stack .chart-row-3 > figure.chart-block,
      .viz-group-charts.panel-stack .chart-row-3 > .chart-block {
        height: var(--chart-h-3) !important;
        min-height: var(--chart-h-3) !important;
      }
      .viz-group-charts.chart-grid-4 > figure.chart-block,
      .viz-group-charts.chart-grid-4 > .chart-block,
      .dash-grid.chart-grid-4 > figure.col-6,
      .viz-group-charts.paired-rows .dash-grid.chart-grid-4 > figure.col-6 {
        height: var(--chart-h-4) !important;
        min-height: var(--chart-h-4) !important;
      }
      .viz-group-charts.chart-table-pair > figure.chart-block,
      .viz-group-charts.chart-table-pair > .chart-block,
      .dash-grid.chart-table-pair > figure.col-8,
      .viz-group-charts.waterfall-chart-table .chart-table-pair > figure.chart-block,
      .viz-group-charts.waterfall-chart-table .chart-table-pair > .chart-block {
        height: var(--chart-h-pair) !important;
        min-height: var(--chart-h-pair) !important;
      }
      .dash-grid.chart-single > figure.col-12,
      .viz-group-charts .dash-grid.chart-single > figure.col-12,
      .data-profile-layout .profile-chart figure.chart-block,
      .data-profile-layout .profile-chart > figure.chart-block,
      .viz-group-charts.coverage-layout .dash-grid.chart-single > figure.col-12 {
        height: var(--chart-h-1) !important;
        min-height: var(--chart-h-1) !important;
      }
      .viz-group-charts.evidence-layout > figure.chart-block .donut-wrap {
        flex: 1 1 auto !important;
        height: auto !important;
        min-height: 0 !important;
      }
      .viz-group-charts.evidence-layout .donut-wrap {
        height: 100% !important;
        min-height: var(--chart-h-2) !important;
      }
      .waterfall-grid .waterfall-card {
        min-height: var(--chart-h-4) !important;
        height: 100% !important;
      }
      .slide-headline { display: none !important; }
      .slide-action { display: none !important; }
      .section-title h2 { font-size: 15pt !important; margin-bottom: 0 !important; line-height: 1.08 !important; color: #0F172A !important; }
      .waterfall-card {
        padding: 1.25mm !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .waterfall-card h3 { font-size: 8.5pt !important; margin: 0 0 0.35mm !important; font-weight: 600 !important; color: #0F172A !important; }
      .waterfall-card p { font-size: 6pt !important; margin: 0 0 0.75mm !important; color: #64748B !important; line-height: 1.2 !important; }
      .waterfall-row { margin-bottom: 0.5mm !important; }
      .waterfall-track { height: 7px !important; }
      .waterfall-row span, .waterfall-row code { font-size: 6pt !important; }
      .paper-section svg.donut {
        max-height: none !important;
        margin: 0 !important;
      }
      .mini-cards article {
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      .kpi-deck .mini-cards { margin: 0 !important; }
      .table-wrap {
        break-inside: auto !important;
        page-break-inside: auto !important;
      }
      .chart-table-pair .table-wrap,
      .chart-table-aside .table-wrap {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      table { break-inside: auto !important; page-break-inside: auto !important; }
      thead { display: table-header-group !important; }
      tbody { display: table-row-group !important; }
      tr { break-inside: avoid !important; page-break-inside: avoid !important; }
      .viz-group-charts.data-profile-layout {
        display: flex !important;
        flex-direction: column !important;
        gap: var(--dash-gap) !important;
      }
      .data-profile-layout .profile-narrative {
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .data-profile-layout .table-panel.two-col.viz-group-pair {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: var(--dash-gap) !important;
      }
      .data-profile-layout .table-wrap {
        max-height: none !important;
        overflow: visible !important;
      }
      .viz-group-charts.evidence-layout {
        display: grid !important;
        grid-template-columns: minmax(0, 1.05fr) minmax(0, 0.95fr) !important;
        gap: var(--dash-gap) !important;
        align-items: stretch !important;
      }
      .evidence-layout .donut-wrap {
        display: grid !important;
        grid-template-columns: 24mm minmax(0, 1fr) !important;
        gap: 2mm !important;
        margin: 0 !important;
        padding: 1.5mm 2mm !important;
        border: 1px solid #E2E8F0 !important;
        border-radius: 2px !important;
        height: 100% !important;
      }
      .evidence-layout .donut {
        width: 22mm !important;
        height: 22mm !important;
      }
      .evidence-layout .donut-legend {
        gap: 0.5mm !important;
      }
      .evidence-layout .donut-legend li {
        grid-template-columns: 2mm minmax(0, 1fr) auto !important;
        gap: 1mm !important;
        font-size: 5.5pt !important;
        line-height: 1.2 !important;
      }
      .evidence-layout .donut-legend li span {
        width: 2mm !important;
        height: 2mm !important;
      }
      .evidence-layout .donut-legend strong {
        white-space: normal !important;
        overflow: visible !important;
        text-overflow: clip !important;
      }
      .evidence-layout svg.review-chart {
        max-height: none !important;
        height: 100% !important;
      }
      .table-panel table {
        table-layout: auto !important;
        font-size: 5.5pt !important;
      }
      .table-panel th {
        font-size: 5pt !important;
        white-space: nowrap !important;
        letter-spacing: -0.01em !important;
        padding: 0.5px 2px !important;
      }
      .table-panel td {
        padding: 0.5px 2px !important;
        line-height: 1.2 !important;
        word-break: normal !important;
        overflow-wrap: normal !important;
        hyphens: none !important;
      }
      .table-panel .table-wrap {
        max-height: none !important;
        overflow: visible !important;
      }
      .viz-stack-aside .viz-group-charts.chart-row-3 > figure.chart-block,
      .viz-stack-aside .viz-group-charts.chart-row-3 > .chart-block,
      .viz-stack-below .dash-grid.chart-row-3 > figure.col-4,
      .viz-stack-below .viz-group-charts.chart-row-3 > figure.chart-block {
        height: var(--chart-h-3) !important;
        min-height: var(--chart-h-3) !important;
      }
      .viz-stack-below .dash-grid.chart-row > figure.col-6,
      .viz-stack-below .viz-group-charts.chart-row > figure.chart-block {
        height: var(--chart-h-2) !important;
        min-height: var(--chart-h-2) !important;
      }
      .viz-stack-below .table-panel {
        margin-top: 0 !important;
      }
      table { font-size: 6pt !important; table-layout: auto !important; }
      table.dash-table {
        border-collapse: separate !important;
        border-spacing: 0 !important;
        font-size: 6pt !important;
      }
      table.dash-table thead th {
        padding: 1mm 1.5mm !important;
        border: 0 !important;
        border-bottom: 1px solid #E2E8F0 !important;
        background: #F8FAFC !important;
        color: #64748B !important;
        font-size: 5pt !important;
        font-weight: 700 !important;
        letter-spacing: 0.05em !important;
        text-transform: uppercase !important;
        white-space: nowrap !important;
        line-height: 1.15 !important;
      }
      table.dash-table tbody td {
        padding: 0.75mm 1.5mm !important;
        border: 0 !important;
        border-bottom: 1px solid #F1F5F9 !important;
        color: #334155 !important;
        font-size: 5.5pt !important;
        line-height: 1.2 !important;
        word-break: normal !important;
        overflow-wrap: normal !important;
        hyphens: none !important;
        vertical-align: top !important;
      }
      table.dash-table tbody tr:last-child td {
        border-bottom: 0 !important;
      }
      table.dash-table tbody tr:nth-child(even) td {
        background: #F1F5F9 !important;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }
      table.dash-table tbody tr:nth-child(odd) td {
        background: #FFFFFF !important;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }
      table.dash-table thead th {
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }
      table.dash-table td.col-text {
        font-family: 'IBM Plex Sans', sans-serif !important;
      }
      table.dash-table td.col-num {
        font-family: 'IBM Plex Mono', monospace !important;
      }
      table.dash-table th.col-text,
      table.dash-table td.col-text {
        text-align: left !important;
      }
      table.dash-table th.col-num,
      table.dash-table td.col-num {
        text-align: right !important;
        font-variant-numeric: tabular-nums !important;
        white-space: nowrap !important;
      }
      table.dash-table td.col-text {
        white-space: normal !important;
      }
      table.dash-table .val-emphasis {
        font-weight: 700 !important;
        color: #0F172A !important;
      }
      table.dash-table td.col-num .val-emphasis {
        color: #B45309 !important;
      }
      .table-block .dash-table-wrap {
        border: 1px solid #E2E8F0 !important;
        border-radius: 2px !important;
        background: #FFFFFF !important;
        overflow: hidden !important;
      }
      th {
        font-size: 5pt !important;
        white-space: nowrap !important;
        letter-spacing: -0.01em !important;
        padding: 0.5px 2px !important;
        line-height: 1.15 !important;
      }
      td {
        padding: 0.5px 2px !important;
        line-height: 1.2 !important;
        word-break: normal !important;
        overflow-wrap: normal !important;
        hyphens: none !important;
      }
      .viz-aside > .panel-lead table {
        font-size: 5.5pt !important;
      }
      .viz-aside > .panel-lead th {
        white-space: normal !important;
      }
      figure, .chart-block { margin: 0 !important; padding: 0 !important; }
      svg {
        display: block !important;
        height: auto !important;
      }
      .report-conclusion {
        padding: 1.5mm 2mm 1.5mm 2.5mm !important;
        border: 1px solid #BFDBFE !important;
        border-left: 1.25mm solid #2563EB !important;
        border-radius: 2px !important;
        background: #EFF6FF !important;
        margin-top: var(--section-inner-gap) !important;
      }
      .dashboard-scope, .report-conclusion { background: #EFF6FF !important; }
    }
    """
    extra = extra.replace("__PRINT_SECTION_BREAKS__", page_breaks)
    return css + extra


def extract_section(html: str, section_id: str) -> str:
    marker = f'<section id="{section_id}"'
    start = html.find(marker)
    if start < 0:
        return ""

    depth = 0
    i = start
    while i < len(html):
        if html.startswith("<section", i):
            depth += 1
            i += 8
            continue
        if html.startswith("</section>", i):
            depth -= 1
            end = i + len("</section>")
            if depth == 0:
                return html[start:end]
            i = end
            continue
        i += 1
    return ""


def extract_balanced_div(html: str, class_name: str) -> str:
    marker = f'<div class="{class_name}"'
    start = html.find(marker)
    if start < 0:
        return ""

    depth = 0
    i = start
    while i < len(html):
        if html.startswith("<div", i):
            depth += 1
            i += 4
            continue
        if html.startswith("</div>", i):
            depth -= 1
            i += 6
            if depth == 0:
                return html[start:i]
            continue
        i += 1
    return ""


def extract_source_block(section_html: str, label: str) -> str:
    marker = f"<span>{label}</span>"
    pos = section_html.find(marker)
    if pos < 0:
        return ""
    block_start = section_html.rfind('<section class="source-block">', 0, pos)
    if block_start < 0:
        return ""
    block_end = section_html.find("</section>", pos) + len("</section>")
    return section_html[block_start:block_end]


def extract_tables_only(block_html: str) -> str:
    if not block_html:
        return ""
    figures = re.findall(
        r'<figure class="table-block">.*?</figure>',
        block_html,
        flags=re.S,
    )
    if figures:
        return "".join(figures)
    wraps = re.findall(
        r'<div class="table-wrap[^"]*">(?:<div class="table-wrap">)?<table>.*?</table>(?:</div>)?</div>',
        block_html,
        flags=re.S,
    )
    return "".join(f'<figure class="table-block">{wrap}</figure>' for wrap in wraps)


def strip_source_blocks(section_html: str, keep_labels: set[str]) -> str:
    extracted_fragments: list[str] = []

    def replacer(match: re.Match[str]) -> str:
        block = match.group(0)
        if any(f"<span>{label}</span>" in block for label in keep_labels):
            return block
        donut_blocks = re.findall(
            r'<div class="donut-wrap[^>]*>.*?</div>', block, flags=re.S
        )
        extracted_fragments.extend(donut_blocks)
        remainder = block
        for donut in donut_blocks:
            remainder = remainder.replace(donut, "")
        extracted_fragments.extend(
            re.findall(r"<svg[^>]*>.*?</svg>", remainder, flags=re.S)
        )
        return ""

    out = re.sub(
        r'<section class="source-block">.*?</section>',
        replacer,
        section_html,
        flags=re.S,
    )
    if extracted_fragments:
        insert = "\n" + "\n".join(extracted_fragments)
        close = out.rfind("</section>")
        if close >= 0:
            out = out[:close] + insert + "\n" + out[close:]
        else:
            out += insert
    return out


def strip_non_prediction_cards(section_html: str, section_id: str) -> str:
    if section_id == "predictions":
        return section_html
    return re.sub(r'<div class="mini-cards">.*?</div>', "", section_html, flags=re.S)


def simplify_section_title(section_html: str) -> str:
    def repl(match: re.Match[str]) -> str:
        h2 = re.search(r"<h2>.*?</h2>", match.group(0), re.S)
        if not h2:
            return match.group(0)
        return f'<div class="section-title">{h2.group(0)}</div>'

    return re.sub(r'<div class="section-title">.*?</div>', repl, section_html, count=1, flags=re.S)


def strip_prose_blocks(html_chunk: str) -> str:
    out = html_chunk
    for pattern in STRIP_BLOCK_PATTERNS:
        out = re.sub(pattern, "", out, flags=re.S)
    return out


def strip_prescriptive_tables(block_html: str) -> str:
    out = block_html
    for header in REMOVE_TABLE_HEADERS:
        out = re.sub(
            rf'<div class="table-wrap review-table"><div class="table-wrap"><table><thead><tr><th>{re.escape(header)}</th>.*?</table></div></div>',
            "",
            out,
            flags=re.S,
        )
    return out


def strip_viz_caption(block: str) -> str:
    return re.sub(r'<figcaption class="viz-caption">.*?</figcaption>', "", block, flags=re.S)


def table_key_from_html(block: str) -> str:
    header_match = re.search(r"<thead><tr>(.*?)</tr></thead>", block, re.S)
    if not header_match:
        return ""
    return "|".join(re.findall(r"<th>([^<]+)</th>", header_match.group(1)))


def viz_id_from_block(block: str) -> str:
    if "table-wrap" in block:
        key = table_key_from_html(block)
        if key:
            return key
    label = viz_label_from_block(block)
    return label


def wrap_bare_visual(block_html: str) -> str:
    if 'class="chart-block"' in block_html or 'class="table-block"' in block_html:
        return strip_viz_caption(block_html)
    if "table-wrap" in block_html:
        return f'<figure class="table-block">{block_html}</figure>'
    return f'<figure class="chart-block">{block_html}</figure>'


def extract_viz_blocks(section_html: str) -> dict[str, str]:
    blocks: dict[str, str] = {}

    def store(block: str) -> None:
        block = strip_viz_caption(block)
        viz_id = viz_id_from_block(block)
        if viz_id:
            blocks[viz_id] = block

    for match in re.finditer(
        r'<figure class="(?:chart|table)-block">.*?</figure>',
        section_html,
        re.S,
    ):
        store(match.group(0))

    for match in re.finditer(
        r'<article class="waterfall-card">.*?</article>',
        section_html,
        re.S,
    ):
        store(match.group(0))

    for match in re.finditer(
        r'<div class="donut-wrap[^>]*>.*?</div>',
        section_html,
        re.S,
    ):
        store(wrap_bare_visual(match.group(0)))

    return blocks


def remove_viz_blocks(section_html: str) -> str:
    out = section_html
    patterns = [
        r'<figure class="(?:chart|table)-block">.*?</figure>',
        r'<article class="waterfall-card">.*?</article>',
        r'<div class="waterfall-grid">.*?</div>',
        r'<div class="donut-wrap[^>]*>.*?</div>',
        r"<svg[^>]*>.*?</svg>",
    ]
    for pattern in patterns:
        out = re.sub(pattern, "", out, flags=re.S)
    out = re.sub(r'<div class="(?:chart-row|two-col|three-col)">\s*</div>', "", out, flags=re.S)
    out = re.sub(
        r'<section class="source-block">\s*<div class="source-head">.*?</section>',
        "",
        out,
        flags=re.S,
    )
    return out


def parse_kpi_article(article: str) -> tuple[str, str, str]:
    label_match = re.search(
        r'<p class="kpi-label">([^<]+)</p>|<p>([^<]+)</p>',
        article,
    )
    value_match = re.search(
        r'<strong class="kpi-value">([^<]+)</strong>|<strong>([^<]+)</strong>',
        article,
    )
    foot_match = re.search(
        r'<p class="kpi-(?:footnote|explanation)">([^<]*)</p>',
        article,
    )
    label = ""
    if label_match:
        label = (label_match.group(1) or label_match.group(2) or "").strip()
    value = ""
    if value_match:
        value = (value_match.group(1) or value_match.group(2) or "").strip()
    footnote = foot_match.group(1).strip() if foot_match else ""
    return label, value, footnote


def render_kpi_article(label: str, value: str, footnote: str = "") -> str:
    foot = footnote if footnote else "\u00a0"
    return (
        f'<article class="kpi-card">'
        f'<p class="kpi-label">{label}</p>'
        f'<strong class="kpi-value">{value}</strong>'
        f'<p class="kpi-footnote">{foot}</p>'
        f"</article>"
    )


def parse_kpi_articles(mini_cards_html: str) -> dict[str, str]:
    articles: dict[str, str] = {}
    for match in re.finditer(r"<article[^>]*>.*?</article>", mini_cards_html, re.S):
        article = match.group(0)
        label_match = re.search(
            r'<p class="kpi-label">([^<]+)</p>|<p>([^<]+)</p>',
            article,
        )
        if label_match:
            label = (label_match.group(1) or label_match.group(2) or "").strip()
            articles[label] = article
    return articles


def build_kpi_deck(rows: list[tuple[str, list[str]]], articles: dict[str, str]) -> str:
    parts: list[str] = ['<div class="kpi-deck">']
    used: set[str] = set()
    for row_label, labels in rows:
        cards = "".join(articles[label] for label in labels if label in articles)
        for label in labels:
            used.add(label)
        if not cards:
            continue
        card_count = sum(1 for label in labels if label in articles)
        cols_class = kpi_cols_class(card_count)
        parts.append(
            f'<div class="kpi-row"><p class="kpi-row-label">{row_label}</p>'
            f'<div class="{cols_class}">{cards}</div></div>'
        )
    orphans = "".join(
        article for label, article in articles.items() if label not in used
    )
    if orphans:
        orphan_count = orphans.count('class="kpi-card"')
        cols_class = kpi_cols_class(orphan_count or 1)
        parts.append(
            f'<div class="kpi-row"><div class="{cols_class}">{orphans}</div></div>'
        )
    parts.append("</div>")
    return "".join(parts)


def restructure_mini_cards(html_chunk: str, rows: list[tuple[str, list[str]]]) -> str:
    match = re.search(r'<div class="mini-cards">.*?</div>', html_chunk, re.S)
    if not match:
        return html_chunk
    articles = parse_kpi_articles(match.group(0))
    deck = build_kpi_deck(rows, articles)
    return html_chunk.replace(match.group(0), deck, 1)


def apply_section_grid_span(section_html: str, section_id: str) -> str:
    span = SECTION_GRID_SPAN.get(section_id)
    if not span:
        return section_html
    return re.sub(
        rf'(<section id="{re.escape(section_id)}" class="[^"]*)"',
        rf'\1 section-span-{span}"',
        section_html,
        count=1,
    )


STACK_NARRATIVE_LAYOUTS = frozenset({"coverage-row"})
STACK_NARRATIVE_SECTIONS = frozenset(SECTION_GRID_SPAN.keys())


def narrative_uses_strip(section_id: str, layout: str) -> bool:
    if layout in STACK_NARRATIVE_LAYOUTS:
        return True
    if section_id == "evidence-appendix":
        return True
    if section_id == "data-profile":
        return True
    return section_id in STACK_NARRATIVE_SECTIONS and layout in {"pair", "coverage-row"}


def viz_shell_class(section_id: str, layout: str) -> str:
    if layout == "evidence-stack":
        return "viz-below"
    if section_id == "data-profile" and layout == "chart-table-aside":
        return "viz-below"
    if narrative_uses_strip(section_id, layout):
        return "viz-below"
    return "viz-aside"


PANEL_LAYOUTS = frozenset({
    "paired-rows",
    "pair-table-pair",
    "triple-table-pair",
    "waterfall-chart-table",
    "chart-table-aside",
    "grid4",
    "coverage-row",
    "pair",
    "triple",
    "evidence-stack",
})


def charts_container_class(parts: list[str], layout: str) -> str:
    if layout == "waterfall-6" or (
        layout == "auto"
        and parts
        and all('class="waterfall-card"' in part for part in parts)
    ):
        return "waterfall-grid"
    if layout == "chart-table-aside":
        return "chart-table-aside"
    if layout == "chart-table":
        return "chart-table-pair"
    if layout == "table-pair":
        return "two-col viz-group-pair"
    if layout == "grid4":
        return "chart-grid-4"
    if layout == "triple":
        return "chart-row-3"
    if layout == "pair":
        return "chart-row"
    if layout == "half":
        return ""
    if layout == "auto":
        if len(parts) == 2 and all('class="table-block"' in part for part in parts):
            return "two-col viz-group-pair"
        if len(parts) == 4 and all('class="table-block"' not in p for p in parts):
            return "chart-grid-4"
        if len(parts) == 3:
            return "chart-row-3"
        if len(parts) == 2:
            return "chart-row"
    return ""


def build_charts_markup(parts: list[str], layout: str) -> str:
    if not parts:
        return ""
    if layout == "paired-rows" and len(parts) == 4:
        return (
            '<div class="viz-group-charts paired-rows">'
            f'{dash_grid_row(parts[:2], [6, 6], extra_classes="chart-row")}'
            f'{dash_grid_row(parts[2:], [6, 6], extra_classes="chart-row")}'
            "</div>"
        )
    if layout == "pair-table-pair" and len(parts) == 4:
        return ""  # assembled in render_viz_group
    if layout == "triple-table-pair" and len(parts) == 5:
        return ""  # assembled in render_viz_group
    if layout == "waterfall-chart-table" and len(parts) == 8:
        return ""  # assembled in render_viz_group
    if layout == "chart-table-aside" and len(parts) == 3:
        return ""  # assembled in render_viz_group
    if layout == "waterfall-6" or (
        layout in {"auto", "waterfall-6"}
        and all('class="waterfall-card"' in part for part in parts)
    ):
        if all('class="waterfall-card"' in part for part in parts):
            rows = []
            for index in range(0, len(parts), 2):
                row_parts = parts[index : index + 2]
                spans = [6] * len(row_parts)
                rows.append(
                    dash_grid_row(row_parts, spans, extra_classes="waterfall-grid")
                )
            return (
                '<div class="viz-group-charts panel-stack">'
                + "".join(rows)
                + "</div>"
            )
    if layout == "pair" and len(parts) == 2:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [6, 6], extra_classes="chart-row")}'
            "</div>"
        )
    if layout == "triple" and len(parts) == 3:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [4, 4, 4], extra_classes="chart-row-3")}'
            "</div>"
        )
    if layout == "grid4" and len(parts) == 4:
        return (
            '<div class="viz-group-charts paired-rows">'
            f'{dash_grid_row(parts[:2], [6, 6], extra_classes="chart-grid-4")}'
            f'{dash_grid_row(parts[2:], [6, 6], extra_classes="chart-grid-4")}'
            "</div>"
        )
    if layout == "chart-table" and len(parts) == 2:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [8, 4], extra_classes="chart-table-pair")}'
            "</div>"
        )
    row_class = charts_container_class(parts, layout)
    if row_class == "chart-row" and len(parts) == 2:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [6, 6], extra_classes="chart-row")}'
            "</div>"
        )
    if row_class == "chart-row-3" and len(parts) == 3:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [4, 4, 4], extra_classes="chart-row-3")}'
            "</div>"
        )
    if row_class == "chart-grid-4" and len(parts) == 4:
        return (
            '<div class="viz-group-charts paired-rows">'
            f'{dash_grid_row(parts[:2], [6, 6], extra_classes="chart-grid-4")}'
            f'{dash_grid_row(parts[2:], [6, 6], extra_classes="chart-grid-4")}'
            "</div>"
        )
    if row_class == "chart-table-pair" and len(parts) == 2:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [8, 4], extra_classes="chart-table-pair")}'
            "</div>"
        )
    if row_class == "two-col viz-group-pair" and len(parts) == 2:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [6, 6], extra_classes="two-col viz-group-pair")}'
            "</div>"
        )
    if len(parts) == 1:
        return (
            '<div class="viz-group-charts">'
            f'{dash_grid_row(parts, [12], extra_classes="chart-single")}'
            "</div>"
        )
    return f'<div class="viz-group-charts">{parts[0]}</div>'


def render_narrative_block(label: str, text: str, modifier: str = "") -> str:
    if not text.strip():
        return ""
    mod_class = f" narrative-block--{modifier}" if modifier else ""
    return (
        f'<div class="narrative-block{mod_class}">'
        f'<p class="narrative-label">{label}</p>'
        f'<p class="narrative-text">{text.strip()}</p>'
        "</div>"
    )


def render_section_narrative(
    insight: str,
    engineering: str,
    recommendation: str,
    *,
    strip: bool = False,
) -> str:
    blocks = [
        render_narrative_block("Key insights", insight, "insights"),
        render_narrative_block("Engineering takeaway", engineering, "engineering"),
        render_narrative_block("Recommendation", recommendation, "recommendation"),
    ]
    blocks = [block for block in blocks if block]
    if not blocks:
        return ""
    strip_class = " section-narrative--strip" if strip else ""
    return '<div class="section-narrative' + strip_class + '">' + "".join(blocks) + "</div>"


def inject_section_purpose(title_html: str, purpose: str) -> str:
    if not purpose or "section-purpose" in title_html or "section-lead" in title_html:
        return title_html
    return title_html.replace(
        "</div>",
        f'<p class="section-purpose">{purpose}</p></div>',
        1,
    )


def render_viz_group(
    labels: list[str],
    blocks: dict[str, str],
    purpose: str,
    insight: str,
    engineering: str,
    recommendation: str,
    layout: str = "auto",
    section_id: str = "",
) -> str:
    parts: list[str] = []
    for label in labels:
        block = blocks.pop(label, "")
        if block:
            parts.append(block)

    if not parts:
        return ""

    strip = narrative_uses_strip(section_id, layout)
    narrative_html = render_section_narrative(
        insight, engineering, recommendation, strip=strip
    )
    shell = viz_shell_class(section_id, layout)
    lead = f'<div class="panel-lead">{narrative_html}</div>' if narrative_html else ""
    classes = ["viz-group", "section-panel"]
    if layout in PANEL_LAYOUTS:
        classes.append("viz-panel")
    if layout == "coverage-row":
        classes.append("coverage-layout")

    def chart_shell(body_html: str) -> str:
        if not lead:
            return body_html
        if shell == "viz-aside":
            return (
                f'<div class="dash-grid viz-aside">'
                f'<div class="col-8 panel-body">{body_html}</div>'
                f'<div class="col-4 panel-lead">{narrative_html}</div>'
                f"</div>"
            )
        return (
            f'<div class="dash-grid viz-below">'
            f'<div class="col-12 panel-body">{body_html}</div>'
            f'<div class="col-12 panel-lead">{narrative_html}</div>'
            f"</div>"
        )

    if layout == "pair-table-pair" and len(parts) == 4:
        charts = dash_grid_row(
            [parts[0], parts[1]], [6, 6], extra_classes="viz-group-charts chart-row"
        )
        narrative_row = (
            f'<div class="viz-narrative-row">{narrative_html}</div>'
            if narrative_html
            else ""
        )
        tables = dash_grid_row(
            [parts[2], parts[3]], [6, 6], extra_classes="table-panel two-col viz-group-pair"
        )
        inner = f'<div class="viz-stack-below">{charts}{narrative_row}{tables}</div>'
        return f'<div class="{" ".join(classes)}">{inner}</div>'

    if layout == "triple-table-pair" and len(parts) == 5:
        charts = dash_grid_row(
            [parts[0], parts[1], parts[2]],
            [4, 4, 4],
            extra_classes="viz-group-charts chart-row-3",
        )
        narrative_row = (
            f'<div class="viz-narrative-row">{narrative_html}</div>'
            if narrative_html
            else ""
        )
        tables = dash_grid_row(
            [parts[3], parts[4]], [6, 6], extra_classes="table-panel two-col viz-group-pair"
        )
        inner = f'<div class="viz-stack-below">{charts}{narrative_row}{tables}</div>'
        return f'<div class="{" ".join(classes)}">{inner}</div>'

    if layout == "chart-table-aside" and len(parts) == 3:
        if section_id == "data-profile" and narrative_html:
            body = (
                '<div class="viz-group-charts data-profile-layout">'
                f'<div class="profile-chart col-12">{parts[0]}</div>'
                f'{dash_grid_row([parts[1], parts[2]], [6, 6], extra_classes="table-panel two-col viz-group-pair")}'
                f'<div class="profile-narrative col-12">{narrative_html}</div>'
                "</div>"
            )
            return (
                f'<div class="{" ".join(classes)}">'
                f'<div class="panel-body">{body}</div>'
                f"</div>"
            )
        body = (
            '<div class="viz-group-charts data-profile-layout">'
            f'<div class="profile-chart col-12">{parts[0]}</div>'
            f'{dash_grid_row([parts[1], parts[2]], [6, 6], extra_classes="table-panel two-col viz-group-pair")}'
            "</div>"
        )
        if narrative_html:
            return (
                f'<div class="{" ".join(classes)}">'
                f'<div class="dash-grid viz-aside">'
                f'<div class="col-8 panel-body">{body}</div>'
                f'<div class="col-4 panel-lead">{narrative_html}</div>'
                f"</div>"
                f"</div>"
            )
        return (
            f'<div class="{" ".join(classes)}">'
            f'<div class="panel-body">{body}</div>'
            f"</div>"
        )

    if layout == "evidence-stack" and len(parts) == 2:
        charts = (
            dash_grid_row(
                [parts[0]],
                [12],
                extra_classes="chart-single evidence-slopes",
            )
            + dash_grid_row(
                [parts[1]],
                [12],
                extra_classes="evidence-donut-row",
            )
        )
        narrative_row = (
            f'<div class="viz-narrative-row">{narrative_html}</div>'
            if narrative_html
            else ""
        )
        inner = f'<div class="viz-stack-below">{charts}{narrative_row}</div>'
        return f'<div class="{" ".join(classes)}">{inner}</div>'

    if layout == "waterfall-chart-table" and len(parts) == 8:
        waterfall_rows = []
        for index in range(0, 6, 2):
            waterfall_rows.append(
                dash_grid_row(
                    parts[index : index + 2],
                    [6, 6],
                    extra_classes="waterfall-grid",
                )
            )
        narrative_row = (
            f'<div class="viz-narrative-row">{narrative_html}</div>'
            if narrative_html
            else ""
        )
        tail = dash_grid_row(
            [parts[6], parts[7]],
            [8, 4],
            extra_classes="cost-model-tail chart-table-pair",
        )
        body_inner = (
            '<div class="viz-group-charts panel-stack cost-model-layout">'
            + "".join(waterfall_rows)
            + narrative_row
            + tail
            + "</div>"
        )
        return (
            f'<div class="{" ".join(classes)}">'
            f'<div class="panel-body">{body_inner}</div>'
            f"</div>"
        )

    charts = build_charts_markup(parts, layout)
    if narrative_html:
        return f'<div class="{" ".join(classes)}">{chart_shell(charts)}</div>'
    return f'<div class="{" ".join(classes)}"><div class="panel-body">{charts}</div></div>'


def apply_viz_groups(section_html: str, section_id: str) -> str:
    groups = SECTION_GROUPS.get(section_id)
    if not groups:
        return section_html

    section_html = re.sub(
        r'<section class="source-block">.*?</section>',
        "",
        section_html,
        flags=re.S,
    )

    title_match = re.search(r'<div class="section-title">.*?</div>', section_html, re.S)
    title = title_match.group(0) if title_match else ""
    section_purpose = ""
    if groups:
        section_purpose = groups[0][1] or SECTION_PURPOSES.get(section_id, "")
    title = inject_section_purpose(title, section_purpose)

    mini_cards = ""
    if section_id == "predictions":
        mini_html = extract_balanced_div(section_html, "kpi-deck") or extract_balanced_div(
            section_html, "mini-cards"
        )
        if mini_html:
            mini_cards = restructure_mini_cards(mini_html, PREDICTION_KPI_ROWS) + "\n"

    open_tag_match = re.match(
        r'(<section id="[^"]+"[^>]*>)',
        section_html,
    )
    open_tag = open_tag_match.group(1) if open_tag_match else "<section>"

    blocks = extract_viz_blocks(section_html)
    rendered: list[str] = []
    for labels, purpose, insight, engineering, recommendation, layout in groups:
        group_html = render_viz_group(
            labels, blocks, purpose, insight, engineering, recommendation, layout, section_id
        )
        if group_html:
            rendered.append(group_html)

    for _label, block in blocks.items():
        charts = dash_grid_row([block], [12], extra_classes="chart-single")
        rendered.append(
            f'<div class="viz-group viz-panel section-panel">'
            f'<div class="panel-body"><div class="viz-group-charts">{charts}</div></div>'
            f"</div>"
        )

    grid_parts = ['<div class="section-grid">']
    header_bits: list[str] = []
    if title:
        header_bits.append(title)
    if section_id == "predictions" and mini_cards:
        header_bits.append(mini_cards)
    if header_bits:
        grid_parts.append(
            f'<div class="section-header-block">{"".join(header_bits)}</div>'
        )
    grid_parts.append("".join(rendered))
    grid_parts.append("</div>")

    return (
        f"{open_tag}\n<div class=\"section-flow\">\n"
        f"{''.join(grid_parts)}\n</div>\n</section>"
    )


def wrap_visual_block(block_html: str) -> str:
    return wrap_bare_visual(block_html)


def inject_waterfall_captions(section_html: str) -> str:
    return section_html


def inject_chart_captions(section_html: str) -> str:
    placeholders: dict[str, str] = {}

    def stash_donut(match: re.Match[str]) -> str:
        key = f"__DONUT_{len(placeholders)}__"
        placeholders[key] = wrap_bare_visual(match.group(0))
        return key

    out = re.sub(
        r'<div class="donut-wrap[^>]*>.*?</div>',
        stash_donut,
        section_html,
        flags=re.S,
    )
    out = re.sub(
        r"<svg[^>]*>.*?</svg>",
        lambda m: wrap_bare_visual(m.group(0)),
        out,
        flags=re.S,
    )
    for key, value in placeholders.items():
        out = out.replace(key, value)
    return out


def inject_table_captions(html_chunk: str) -> str:
    pattern = (
        r'(<div class="table-wrap(?: review-table)?">'
        r"(?:<div class=\"table-wrap\">)?<table>.*?</table>"
        r"(?:</div>)*</div>)"
    )

    def replacer(match: re.Match[str]) -> str:
        table_html = match.group(1)
        if "table-block" in table_html:
            return table_html
        start = match.start()
        prefix = html_chunk[max(0, start - 120) : start]
        if "table-block" in prefix:
            return table_html
        return f'<figure class="table-block">{table_html}</figure>'

    return re.sub(pattern, replacer, html_chunk, flags=re.S)


TEXT_HEADER = re.compile(
    r"benchmark|dataset|coefficient|split|shape|compression|band",
    re.I,
)
NUMERIC_HEADER = re.compile(
    r"rows|median|percentile|actual|predicted|error|factor|value|variance|"
    r"ms\s*/|planning|execution|training|held|rmse|mae|absolute",
    re.I,
)


def strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def column_kind(header: str) -> str:
    h = header.strip().lower()
    if TEXT_HEADER.search(h):
        return "text"
    if NUMERIC_HEADER.search(h):
        return "num"
    if "/" in h:
        return "num"
    if h == "value":
        return "num"
    return "text"


def should_emphasize(header: str, cell: str) -> bool:
    h = header.strip().lower()
    t = strip_tags(cell)
    if not t:
        return False
    if "factor" in h:
        return "x" in t.lower()
    if "error" in h or h in {"actual", "predicted", "max absolute error"}:
        return bool(re.search(r"(?<![0-9.])(?:\d+\.\d+|\d+)s\b", t))
    if "/" in h:
        match = re.search(r"([\d.]+)x", t, re.I)
        if match:
            try:
                return float(match.group(1)) >= 5.0
            except ValueError:
                return False
    return False


def enhance_one_table(table_html: str) -> str:
    thead_match = re.search(r"<thead>\s*<tr>(.*?)</tr>\s*</thead>", table_html, re.S)
    if not thead_match:
        return table_html.replace("<table>", '<table class="dash-table">', 1)

    header_row = thead_match.group(1)
    headers = [strip_tags(h) for h in re.findall(r"<th[^>]*>(.*?)</th>", header_row, re.S)]
    kinds = [column_kind(h) for h in headers]

    new_headers = [f'<th class="col-{kind}">{header}</th>' for header, kind in zip(headers, kinds)]
    new_thead = "<thead><tr>" + "".join(new_headers) + "</tr></thead>"
    table_html = table_html[: thead_match.start()] + new_thead + table_html[thead_match.end() :]

    tbody_match = re.search(r"<tbody>(.*?)</tbody>", table_html, re.S)
    if not tbody_match:
        return table_html.replace("<table>", '<table class="dash-table">', 1)

    body = tbody_match.group(1)
    rows = re.findall(r"<tr>(.*?)</tr>", body, re.S)
    new_rows: list[str] = []
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        new_cells: list[str] = []
        for i, cell in enumerate(cells):
            kind = kinds[i] if i < len(kinds) else "text"
            header = headers[i] if i < len(headers) else ""
            inner = cell.strip()
            if should_emphasize(header, inner) and "<strong" not in inner:
                inner = f'<strong class="val-emphasis">{inner}</strong>'
            new_cells.append(f'<td class="col-{kind}">{inner}</td>')
        new_rows.append("<tr>" + "".join(new_cells) + "</tr>")

    new_tbody = "<tbody>" + "".join(new_rows) + "</tbody>"
    table_html = table_html[: tbody_match.start()] + new_tbody + table_html[tbody_match.end() :]
    if 'class="dash-table"' not in table_html:
        table_html = table_html.replace("<table>", '<table class="dash-table">', 1)
    return table_html


def normalize_table_wraps(html: str) -> str:
    html = re.sub(
        r'<figure class="table-block">\s*<div class="table-wrap review-table">\s*<div class="table-wrap">',
        '<figure class="table-block"><div class="table-wrap dash-table-wrap">',
        html,
    )
    html = re.sub(
        r'class="table-wrap review-table"',
        'class="table-wrap dash-table-wrap review-table"',
        html,
    )
    return html


def enhance_dashboard_tables(html: str) -> str:
    html = normalize_table_wraps(html)
    return re.sub(
        r"<table[^>]*>.*?</table>",
        lambda match: enhance_one_table(match.group(0)),
        html,
        flags=re.S,
    )


def viz_label_from_block(block_html: str) -> str:
    label_match = re.search(r'aria-label="([^"]+)"', block_html)
    if label_match:
        return label_match.group(1)
    h3 = re.search(r"<h3>([^<]+)</h3>", block_html)
    return h3.group(1).strip() if h3 else ""


def inject_section_intro(section_html: str, section_id: str) -> str:
    return section_html


def inject_kpi_explanations(html_chunk: str) -> str:
    def process_article(match: re.Match[str]) -> str:
        article = match.group(0)
        label, value, footnote = parse_kpi_article(article)
        if not label or not value:
            return article
        if not footnote:
            footnote = KPI_EXPLANATIONS.get(label, "")
        return render_kpi_article(label, value, footnote)

    def process_mini_cards(match: re.Match[str]) -> str:
        inner = match.group(1)
        processed = re.sub(
            r"<article[^>]*>.*?</article>",
            process_article,
            inner,
            flags=re.S,
        )
        return f'<div class="mini-cards">{processed}</div>'

    return re.sub(
        r'<div class="mini-cards">(.*?)</div>',
        process_mini_cards,
        html_chunk,
        flags=re.S,
    )


def inject_waterfall_grid_lead(section_html: str, section_id: str) -> str:
    return section_html


def finalize_section(section_html: str, section_id: str) -> str:
    chunk = inject_section_intro(section_html, section_id)
    chunk = inject_waterfall_grid_lead(chunk, section_id)
    chunk = inject_chart_captions(chunk)
    chunk = inject_table_captions(chunk)
    chunk = apply_viz_groups(chunk, section_id)
    return apply_section_grid_span(chunk, section_id)


def process_section(html: str, section_id: str) -> str:
    chunk = extract_section(html, section_id)
    if not chunk:
        return ""

    keep_labels = KEEP_SOURCE_LABELS.get(section_id, set())

    if section_id == "evidence-appendix":
        chunk = strip_source_blocks(chunk, set())
        chunk = strip_prose_blocks(chunk)
        chunk = strip_non_prediction_cards(chunk, section_id)
        chunk = simplify_section_title(chunk)
        return finalize_section(chunk, section_id)

    if section_id in KEEP_SOURCE_LABELS:
        kept_tables = "".join(
            strip_prescriptive_tables(
                extract_tables_only(extract_source_block(chunk, label))
            )
            for label in sorted(keep_labels)
        )
        chunk = strip_source_blocks(chunk, set())
        chunk = strip_prose_blocks(chunk)
        chunk = strip_non_prediction_cards(chunk, section_id)
        chunk = simplify_section_title(chunk)
        if kept_tables:
            chunk = chunk.replace("</section>", f"\n{kept_tables}\n</section>", 1)
        return finalize_section(chunk, section_id)

    chunk = strip_source_blocks(chunk, set())
    chunk = strip_prose_blocks(chunk)
    chunk = strip_non_prediction_cards(chunk, section_id)
    chunk = simplify_section_title(chunk)
    return finalize_section(chunk, section_id)


def patch_hero_subtitle(header: str) -> str:
    return re.sub(
        r"(<h1>.*?</h1>\s*)<p>.*?</p>",
        rf"\1<p>{HERO_SUBTITLE}</p>",
        header,
        count=1,
        flags=re.S,
    )


def extract_header(html: str) -> str:
    hero = re.search(r'<header class="hero review-hero">.*?</header>', html, re.S)
    mini = re.search(
        r'<div class="mini-cards">.*?</div>\s*(?=<div class="paper-body)',
        html,
        re.S,
    )
    if not hero or not mini:
        raise ValueError("Could not extract hero or mini-cards from dashboard_v2.html")
    kpi_deck = restructure_mini_cards(mini.group(0), HERO_KPI_ROWS)
    scope = f'<div class="exec-scope"><p>{HERO_SCOPE}</p></div>'
    return (
        patch_hero_subtitle(hero.group(0))
        + '\n<div class="hero-band">'
        + kpi_deck
        + scope
        + "</div>"
    )


TOOLBAR_JS = """
<script>
let fs = parseFloat(localStorage.getItem('ui-font-scale') || '1');
document.documentElement.style.setProperty('--font-scale', fs);
document.getElementById('size-label').textContent = Math.round(fs * 100) + '%';
function adjSize(d) {
  fs = Math.max(0.7, Math.min(1.4, +(fs + d).toFixed(1)));
  document.documentElement.style.setProperty('--font-scale', fs);
  document.getElementById('size-label').textContent = Math.round(fs * 100) + '%';
  localStorage.setItem('ui-font-scale', fs);
}
</script>
"""


def build_brief(html: str) -> str:
    sections = []
    for section_id in SECTION_IDS:
        processed = process_section(html, section_id)
        if processed.strip():
            sections.append(processed)
    header = inject_kpi_explanations(extract_header(html))
    body = enhance_dashboard_tables(
        inject_kpi_explanations("\n".join(sections) + REPORT_CONCLUSION)
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Odyssey DataFusion Benchmark Analysis</title>
  <style>{extract_style(html)}</style>
</head>
<body>
<main id="ui-content">
{header}
<div class="paper-body paper-grid">
{body}
</div>
</main>
<div id="ui-toolbar" aria-label="Font size">
  <button type="button" onclick="adjSize(-0.1)" title="Smaller text">−</button>
  <span id="size-label">100%</span>
  <button type="button" onclick="adjSize(0.1)" title="Larger text">+</button>
</div>
{TOOLBAR_JS}
</body>
</html>
"""


def main() -> None:
    html = SRC.read_text(encoding="utf-8")
    EXEC_OUT.write_text(build_brief(html), encoding="utf-8")
    print(f"Wrote {EXEC_OUT}")


if __name__ == "__main__":
    main()
