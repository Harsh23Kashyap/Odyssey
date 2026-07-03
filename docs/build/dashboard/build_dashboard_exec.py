#!/usr/bin/env python3
"""Build a dashboard-style benchmark brief from dashboard_v2.html."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "docs/output/html/dashboards/dashboard_v2.html"
EXEC_OUT = ROOT / "docs/output/html/dashboards/dashboard_exec.html"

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

REPORT_CONCLUSION = ""

EXECUTIVE_SUMMARY_PAGE = """
<section id="executive-summary" class="paper-section exec-summary-page">
  <div class="exec-summary">
    <header class="exec-summary-header">
      <p class="exec-summary-eyebrow">Odyssey DataFusion · local benchmark review</p>
      <h2>Executive summary</h2>
      <p class="exec-summary-deck">Synthesizing the preceding sections for <strong>local, single-node DataFusion</strong> on the 704-pair synthetic Parquet pack: planner fit, runtime drivers, and coefficient changes to test before trusting 10M-row templates—not claims about production clusters or unseen SQL.</p>
    </header>
    <div class="exec-summary-grid">
      <article class="exec-summary-block">
        <h3>What was evaluated</h3>
        <p><strong>Odyssey</strong> is the Edinburgh serverless-SQL research planner; execution uses <strong>local Apache DataFusion</strong> on <strong>synthetic Parquet</strong> from the <code>datafusion-demo</code> benchmark matrix. We timed <strong>704 query×dataset executions</strong> in four campaigns (all-small 274, selected-medium 90, full-medium 210, full-large 130). The cost model CSV has <strong>888 rows</strong>—those 704 plus 184 smoke/supplemental runs—one per run_id×benchmark_id×dataset_name in <code>cost_model_training_dataset.csv</code>. Ridge regression on log1p(runtime) with an <strong>80/20 deterministic hash split</strong> (710 train / 178 test) produces coefficients in <code>planner_coefficients_v1.json</code>; charts audit test-split error, not a separate benchmark campaign.</p>
      </article>
      <article class="exec-summary-block">
        <h3>What was learned</h3>
        <p>On the <strong>178-row held-out</strong> test split, medians repeat and most predictions land within <strong>10&nbsp;ms</strong>. The ridge model's <strong>variance explained</strong> is <strong>81.4% (R²)</strong> on held-out rows with <strong>118.3&nbsp;ms MAE</strong>—for this template mix only. Queries are execution-bound here (planning &lt;1&nbsp;ms), but <strong>tail latency</strong> widens at <strong>full-large (10M-row)</strong>: <strong>P95 448.8&nbsp;ms</strong> vs <strong>19.6&nbsp;ms</strong> pack median; <strong>sort_full</strong> small→large growth is <strong>112×</strong> vs <strong>13.28×</strong> pack median step.</p>
      </article>
      <article class="exec-summary-block">
        <h3>Biggest planner weaknesses</h3>
        <p>In-pack failures concentrate on sort-heavy templates above <strong>1M rows</strong>: a shared scan/sort <strong>coefficient</strong> underestimates sort as it rises <strong>314&nbsp;ms → 11.21&nbsp;s</strong> at <strong>10M</strong>; <strong>sort_full@10M</strong> under-predicts by <strong>14.3×</strong> on its held-out row. The ridge model also shows a wrong-signed aggregation coefficient (−0.22), a global 0.52 log-log slope vs ~0.91 per-template sort slopes, and ~5× under-prediction on <strong>projection_wide</strong>—not demonstrated beyond this matrix or above 10M rows.</p>
      </article>
      <article class="exec-summary-block">
        <h3>Biggest runtime predictors</h3>
        <p>Among pairs in this pack, <strong>row count and Parquet bytes</strong> correlate strongest (Pearson r&nbsp;0.74–0.81); operator type (sort, scan, filter) beats chain depth (r&nbsp;0.13). Layout effects appear on templates that vary width and row groups: <strong>column width</strong> explains more residual error than row-group count; codec rates (<strong>1.99&nbsp;ms/MiB uncompressed</strong> vs <strong>8.97&nbsp;ms/MiB Snappy</strong>) apply only to codecs represented in the benchmark tables.</p>
      </article>
      <article class="exec-summary-block exec-summary-block--wide">
        <h3>Recommended engineering improvements</h3>
        <p>Prototype in the planner, then re-benchmark on this pack: split scan/sort coefficients above <strong>1M rows</strong>; raise sort/filter weights and fix aggregation sign on <strong>10M-row</strong> templates; export row count, column width, and codec <strong>catalog statistics</strong> for in-pack Parquet shapes; replace the global growth slope with per-template sort slopes; add a tail multiplier when <strong>P95÷median &gt;2×</strong> on sort/join pairs; gate <strong>sort_full@10M</strong> when under-prediction factor <strong>(predicted÷actual) &gt;14.3×</strong>. Re-validate before distributed or production rollout.</p>
      </article>
      <article class="exec-summary-block exec-summary-block--wide">
        <h3>Expected impact</h3>
        <p>Should tighten costing for sub-second in-pack templates and reduce the multi-second misses that inflate <strong>RMSE to 7× MAE</strong> on held-out rows—primarily <strong>sort_full</strong> and <strong>filter_numeric@10M</strong> tail latency. Catalog-statistics-aware shape and codec terms should help <strong>projection_wide</strong>-class layouts seen here. No claim that these changes generalize beyond single-node local runs, this Parquet matrix, or scales above <strong>10M rows</strong> without a fresh benchmark pass.</p>
      </article>
      <article class="exec-summary-block exec-summary-block--wide">
        <h3>Continuing this work</h3>
        <p>Re-run benchmarks in <code>datafusion-demo/</code>, then <code>docs/build/cost_model/build_cost_model_training_dataset.py</code> → <code>fit_cost_model_v1.py</code> → <code>evaluate_cost_model_predictions.py</code> → <code>build_dashboard_exec.py</code>. Coefficients: <code>docs/output/reports/planner_coefficients_v1.json</code>. Definitions and campaign table: <code>docs/output/reports/datafusion-local-benchmark-final-analysis.md</code>. Templates: <code>datafusion-demo/benchmarks/benchmark_queries.json</code>.</p>
      </article>
    </div>
  </div>
</section>
"""

HERO_SUBTITLE = (
    "Odyssey (Edinburgh serverless SQL) planner audit on local Apache DataFusion—a columnar "
    "query engine. Synthetic Parquet templates are timed; ridge regression fits planner weights "
    "to predict log(runtime) from plan features; error is scored on a held-out 20% split of the "
    "same CSV rows."
)

HERO_SCOPE = (
    "<strong>Pack:</strong> 704 timed query×dataset executions in four published scale campaigns "
    "(all-small, selected-medium, full-medium, full-large) over 11.33&nbsp;GiB on one node, zero runtime failures, "
    "≤10M rows per dataset. "
    "<strong>Model:</strong> 888 rows in <code>cost_model_training_dataset.csv</code>—the 704 campaign rows plus "
    "184 smoke and supplemental runs; one row per run_id×benchmark_id×dataset_name; ridge on log1p(median_runtime_ms), "
    "80/20 train–test split via stable hash (<code>fit_cost_model_v1.py</code>). "
    "<strong>Scope:</strong> this matrix only—not distributed execution, remote storage, concurrency, or ad hoc SQL."
)

GLOSSARY_TERMS: list[tuple[str, str]] = [
    ("MAE", "Mean Absolute Error"),
    ("RMSE", "Root Mean Squared Error"),
    ("Held-out", "Data not used during model training"),
    ("P95", "95th percentile runtime"),
    ("Operator depth", "Number of execution operators in a query plan"),
    ("Catalog statistics", "Metadata about datasets used by the planner"),
    ("Coefficient", "Weight assigned by the planner cost model"),
    ("Runtime cliff", "Point where execution time increases disproportionately"),
    ("Tail latency", "Slowest-running queries beyond normal execution time"),
    ("Variance explained", "Percentage of runtime behavior captured by the model"),
]


def render_report_glossary() -> str:
    items = "".join(
        f"<div class=\"glossary-item\"><dt>{term}</dt><dd>{definition}</dd></div>"
        for term, definition in GLOSSARY_TERMS
    )
    return (
        '<div class="report-glossary">'
        '<p class="glossary-heading">Terms</p>'
        f'<dl class="glossary-list">{items}</dl>'
        "</div>"
    )

# One-line purpose under each section h2 (also stored per group).
SECTION_PURPOSES: dict[str, str] = {
    "coverage": "Operator depth (execution operators per query plan) in each timed pair",
    "scale": "Where median runtime hits a runtime cliff toward 10M-row full-large",
    "data-profile": "Which dataset features correlate strongest with runtime",
    "operator": "How each operator type scales with row count",
    "shape-storage": "Whether Parquet layout explains residual error",
    "stability": "Whether medians repeat and tails widen run to run",
    "cost-model": "Ridge coefficients and per-template runtime waterfalls",
    "predictions": "Prediction error on held-out (non-training) rows from the CSV split",
    "execution-diagnostics": "Whether time is spent planning or executing",
    "prediction-deep-dive": "Where signed error concentrates by shape and runtime band",
    "evidence-appendix": "Per-operator growth slopes versus one global coefficient",
}

# One- or two-sentence bridges at section open (section_id → text). No new metrics.
SECTION_BRIDGES: dict[str, str] = {
    "coverage": (
        "Each pair is one benchmark_id (query template, e.g. <code>sort_full</code>) × dataset_name "
        "(synthetic Parquet file) × run_id (scale campaign), timed once. "
        "Suffix <code>@10M</code> means the 10M-row full-large tier. "
        "Excluded combinations are incompatible query×dataset pairs removed before execution—not runtime failures."
    ),
    "scale": (
        "With pack composition known, the next question is how runtime and step-to-step "
        "growth change as row count rises toward the 10M-row full-large tier. "
        "Charts plot one point per scale campaign (all-small through full-large)."
    ),
    "data-profile": (
        "Scale cliffs imply cardinality matters; here we rank shape and compression "
        "features by Pearson r (linear correlation with runtime; 1&nbsp;=&nbsp;perfect, 0&nbsp;=&nbsp;none)."
    ),
    "operator": (
        "Row count and bytes set baseline cost; operator charts show which plan "
        "operators concentrate that cost as scale increases."
    ),
    "shape-storage": (
        "Correlations miss layout effects—column width and row-group structure test "
        "whether physical Parquet shape explains residual prediction error (actual minus predicted)."
    ),
    "stability": (
        "Before trusting coefficients, we check whether medians repeat across "
        "local runs and where P95 tail latency widens. "
        "Run-to-run variation is coefficient of variation (std÷mean) across repeated "
        "iterations within each timed pair—lower is more stable."
    ),
    "cost-model": (
        "Ridge weights come from the 710-row train split. Each waterfall card is one benchmark_id at a "
        "fixed dataset and scale: bars are term contributions in ms that sum to the model's estimated runtime; "
        "compare that total to measured actual—large gaps are under-prediction. Negative bars subtract predicted "
        "cost (e.g. a negative aggregation coefficient discounts group-by). Feature-importance bars show how much "
        "R² drops when a feature is shuffled—larger drop means the model relies more on that input."
    ),
    "predictions": (
        "Held-out (data not used during model training) here means the 178-row test split "
        "(20% hash of the 888 CSV rows)—same campaigns as train, not a fresh benchmark run."
    ),
    "execution-diagnostics": (
        "Headline error can hide whether planning or execution dominates wall time (total elapsed); "
        "these splits show where to allocate coefficient weight."
    ),
    "prediction-deep-dive": (
        "Aggregate MAE and R² can mask shape bias—signed error (predicted − actual) "
        "shows whether the model systematically under- or over-predicts. "
        "Factor = predicted÷actual (&lt;1 under-predicts, &gt;1 over-predicts)."
    ),
    "evidence-appendix": (
        "Log-log slope is the exponent in a power-law fit of runtime vs row count (1.0&nbsp;=&nbsp;linear, "
        "&gt;1&nbsp;=&nbsp;super-linear). Merged slopes pool templates in this pack. Operator-chain labels "
        "(e.g. Scan → Filter) are the physical plan sequence for each timed query."
    ),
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
PRINT_BREAK_BEFORE_ALWAYS: frozenset[str] = frozenset({"executive-summary"})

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
            "416 two-operator templates · 63 single-operator · 1,558 unsupported shape×scale combos dropped before timing",
            "Depth counts operators per predefined template; depth-2 is 59% of the 704 timed pairs—depth-1 (9%) is thin evidence.",
            "For costing validation, prioritize two-operator templates (416 pairs) in this pack; treat 4+-operator templates (173) and depth-1 (63) as out-of-distribution—operator depth counts execution operators in the plan, not SQL clauses.",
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
            "Full-large tier (10M rows in-pack): P95 448.8&nbsp;ms vs 19.6&nbsp;ms pack median · sort_full step growth 112× vs 13.28× median step",
            "On the four local scale tiers, medians stay sub-100&nbsp;ms until full-large; sort_full drives the runtime cliff—not observed beyond 10M rows.",
            "For templates that reach full-large in this pack, add a cost tier at the P95 runtime cliff (448.8&nbsp;ms vs 19.6&nbsp;ms pack median) and refit sort with super-linear growth (112× sort_full step). Re-benchmark before applying to larger scales or clusters.",
            "pair",
        ),
        (
            [
                "Runtime vs input size",
                "Growth distribution, large vs small",
            ],
            "Per-pair growth between consecutive scale tiers in the four campaigns",
            "Input-size scatter uses row count and Parquet bytes per timed pair; growth chart compares each template's step ratio to the pack median (13.28× small→large)",
            "Growth is measured only between tiers present in all-small → selected-medium → full-medium → full-large—not beyond 10M rows.",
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
            "Row count and Parquet bytes lead in-pack (Pearson r 0.74–0.81); operator depth r 0.13 · uncompressed 1.99&nbsp;ms/MiB vs Snappy 8.97&nbsp;ms/MiB on benchmark codecs",
            "Correlations are within this 704-pair matrix; cardinality and bytes dominate planner error for local Parquet scans. ms/MiB rates apply to codecs in the compression table only.",
            "For tables shaped like this pack's Parquet files, export row-count and byte catalog statistics into the planner; persist codec metadata so local scans bill near 1.99&nbsp;ms/MiB (uncompressed) and 8.97&nbsp;ms/MiB (Snappy) as measured here—not for unseen codecs or remote I/O.",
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
            "Sort median 314&nbsp;ms → 11.21&nbsp;s at 10M on in-pack templates · ORDER BY ~5× scan at 10M · depth-1 sparse (63 pairs), depth-2 is pack mass",
            "Super-linear sort/scan growth appears between pack scale tiers; operator-chain depth alone is a weak signal (r 0.13)—conclusions tie to named templates, not arbitrary SQL.",
            "Above 1M rows in this pack, split scan and sort coefficients—the shared coef underestimates sort-heavy templates where sort rises 314&nbsp;ms → 11.21&nbsp;s and ORDER BY ~5× scan at 10M. Validate on new templates before broad planner rollout.",
            "pair",
        ),
        (
            [
                "Rows processed per second by benchmark",
                "Median runtime by operator depth",
            ],
            "Throughput and depth summaries across the 888 timed rows",
            "Rows/sec = row_count ÷ median_runtime_ms per pair; depth chart aggregates by operator_depth from the query matrix",
            "Chart labels are benchmark_id (query template names)—throughput varies by template identity more than depth alone; depth medians echo the weak r≈0.13 signal in data-profile.",
            "",
            "pair",
        ),
    ],
    "shape-storage": [
        (
            ["Column width vs runtime", "Row groups vs runtime"],
            SECTION_PURPOSES["shape-storage"],
            "projection_wide under-predicts by ~5× on held-out rows · row-group r 0.74 but weaker than column width and sort in this pack",
            "Residual error on layout-varying templates favors bytes-per-row (column width) over row-group count—tested on synthetic Parquet shapes in the matrix.",
            "For projection_wide-class templates in this pack, apply a column-width multiplier from catalog stats before runtime estimate; row-group count alone is weaker here. Re-measure if production schemas differ from benchmark shapes.",
            "pair",
        ),
    ],
    "stability": [
        (
            ["95th percentile vs median runtime", "Run-to-run variation distribution"],
            SECTION_PURPOSES["stability"],
            "sort/join templates show fat P95 tail latency · 302 pairs in the tightest run-to-run variation bucket",
            "Medians are repeatable on this single-node pack; tail latency concentrates on sort/join—not proven under cluster load or concurrency.",
            "Calibrate coefficients on median runtimes from local repeats; add a tail-margin multiplier only on sort/join pairs with wide P95 spread—not on the 302 pairs in the tightest bucket.",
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
            "sort_full under-predicts 14.3× on held-out row · filter_numeric 3.91&nbsp;s at coef 1.04 · bytes −0.038 · aggregation −0.22 (wrong sign on in-pack fit)",
            "Ridge coefficients (planner cost-model weights) come from the train split; sort and filter dominate, but negative aggregation discounts groupby_count.",
            "On 10M-row instances of sort_full, filter_numeric, and scan templates in this pack, enforce row floors, raise sort/filter coefs driving multi-second actuals, and flip aggregation from −0.22. Re-fit and re-holdout after changes—coefs are not portable without re-benchmarking.",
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
            "Most test-split rows &lt;10&nbsp;ms |error| · RMSE 7× MAE (sort_full@10M, filter_numeric@10M tails) · sort_full 14.3× factor · 4/7 worst test rows are filter_numeric@10M",
            "Strong on sub-second templates in the 178-row test split; failures cluster on sort_full and filter_numeric at 10M (factor = predicted÷actual).",
            "On test-split rows only: auto-approve when |error|&lt;10&nbsp;ms on sub-second actuals; manual review when sort_full@10M factor&gt;14.3×; flag recurring filter_numeric@10M outliers. Re-split or re-benchmark before trusting new templates.",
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
            "Execution-bound on local node (planning &lt;1&nbsp;ms) · operator type &gt; cardinality in-pack · sort_random high P95÷median",
            "On this single-machine pack, wall time is execution—not planning—so coef weight belongs on execution operators.",
            "Weight execution operators, not planning (&lt;1&nbsp;ms here); multiply predicted cost by a tail factor when P95÷median&gt;2× on pairs like sort_random in this pack. Re-check if planning overhead rises on distributed or federated plans.",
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
            "3:1 under-predict past ±50&nbsp;ms signed error in-pack · string_heavy 4× factor · test-split error matches train-split · 1–5&nbsp;s actual band drives RMSE",
            "Slow shapes (e.g. string_heavy) are under-predicted in this matrix; RMSE inflation comes from the 1–5&nbsp;s band, not sub-100&nbsp;ms rows.",
            "For sort/filter templates with signed error beyond ±50&nbsp;ms in this pack, add upward bias; keep linear costing below 100&nbsp;ms actual; use super-linear terms above 1&nbsp;s where the 1–5&nbsp;s band dominates RMSE. Validate on shapes not in the benchmark table.",
            "pair-table-pair",
        ),
    ],
    "evidence-appendix": [
        (
            ["Merged growth slopes", "Cost breakdown by operator chain"],
            SECTION_PURPOSES["evidence-appendix"],
            "Per-template sort log-log slope 0.91 vs fitted global 0.52 in-pack · mix 32.5% scan-filter / 12.6% scan-sort chains",
            "Merged regressions on this pack show heterogeneous slopes—a single global exponent mis-prices sort-heavy chains in the matrix.",
            "Store per-template sort slopes (~0.91 for sort_full in this pack) instead of global 0.52 for chains like scan-filter (32.5%) and scan-sort (12.6%) represented here. Re-merge slopes after adding templates outside the current mix.",
            "evidence-stack",
        ),
    ],
}

KPI_EXPLANATIONS: dict[str, str] = {
    "Local runs": "Four published campaigns: all-small, selected-medium, full-medium, full-large",
    "Measured pairs": "704 campaign timings (274+90+210+130); CSV also has 184 smoke/supplemental rows",
    "Training rows": "888 CSV rows total; ridge model uses 710 train / 178 test",
    "Runtime failures / skips": "0 failures; 0 skipped in completed runs",
    "Input processed": "Parquet bytes summed across 704 campaign pairs",
    "Median runtime": "Median of the 704 pair-level medians",
    "95th percentile runtime": "P95 of pair medians (19.6 ms)—not the slowest query",
    "Max runtime": "Slowest pair median in the pack (sort_random@10M, 11.21 s)",
    "Median growth": "Median runtime ratio small→full-large across pairs",
    "95th percentile growth": "P95 ratio small→full-large across pairs",
    "Full sort growth": "sort_full template: small→full-large step (112×)",
    "Excluded combinations": "Query×dataset pairs incompatible with template rules (not failures)",
    "Training variance explained": "Variance explained (R²) on train split",
    "Held-out variance explained": "Variance explained on held-out rows",
    "Mean absolute error": "MAE on held-out rows",
    "Root mean squared error": "RMSE on held-out rows",
    "95th-percentile absolute error": "P95 |error| on held-out rows",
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
        "        margin: 0 !important;\n"
        "        color: #111827 !important;\n"
        "        font-size: 15pt !important;\n"
        "        line-height: 1.06 !important;",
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
        "        margin-bottom: 0.25mm !important;\n"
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
        "        max-height: 48mm !important;\n"
        "        margin: 0.5mm 0 !important;\n"
        "        border: 0 !important;\n"
        "        border-radius: 0 !important;\n"
        "        background: transparent !important;\n"
        "        break-inside: auto !important;\n"
        "      }",
    )
    css = css.replace(
        ".table-wrap, .table-scroll {\n"
        "        overflow: visible !important;\n"
        "        border: 1px solid #CBD5E1 !important;\n"
        "        border-radius: 6px !important;\n"
        "        break-inside: auto !important;\n"
        "      }",
        ".table-wrap, .table-scroll {\n"
        "        overflow: visible !important;\n"
        "        border: 0 !important;\n"
        "        border-radius: 0 !important;\n"
        "        break-inside: auto !important;\n"
        "      }",
    )
    css = css.replace(
        ".mini-cards article,\n"
        "      .study-note,\n"
        "      .insight-card,\n"
        "      .research-note,\n"
        "      .driver-note,\n"
        "      .journey-timeline article,\n"
        "      .waterfall-card,\n"
        "      .file-card {\n"
        "        background: #FFFFFF !important;\n"
        "        box-shadow: none !important;\n"
        "        border: 1px solid #CBD5E1 !important;\n"
        "        break-inside: avoid !important;\n"
        "      }",
        ".mini-cards article,\n"
        "      .study-note,\n"
        "      .insight-card,\n"
        "      .research-note,\n"
        "      .driver-note,\n"
        "      .journey-timeline article,\n"
        "      .waterfall-card,\n"
        "      .file-card {\n"
        "        background: transparent !important;\n"
        "        box-shadow: none !important;\n"
        "        border: 0 !important;\n"
        "        break-inside: avoid !important;\n"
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
      --viz-cluster-gap: 3px;
      --section-inner-gap: var(--grid-gutter);
      --section-outer-gap: calc(var(--grid-gutter) * 2);
      --surface-subtle: #F8FAFC;
      --surface-tint: #F1F5F9;
      --divider-soft: #E8EDF3;
      --section-gap: var(--section-inner-gap);
      --chart-h-1: 300px;
      --chart-h-2: 272px;
      --chart-h-3: 236px;
      --chart-h-4: 212px;
      --chart-h-pair: 272px;
      --chart-h-scatter: 300px;
      --chart-h-waterfall: 236px;
      --type-hero: clamp(30px, 3.6vw, 42px);
      --type-section: calc(20px * var(--font-scale));
      --type-subtitle: calc(10.5px * var(--font-scale));
      --type-eyebrow: calc(8.5px * var(--font-scale));
      --type-body: calc(10px * var(--font-scale));
      --type-body-sm: calc(9px * var(--font-scale));
      --type-kpi-value: calc(26px * var(--font-scale));
      --type-chart-title: calc(11px * var(--font-scale));
      --type-chart-axis: calc(9px * var(--font-scale));
      --type-chart-value: calc(9px * var(--font-scale));
      --type-caption: calc(8.5px * var(--font-scale));
      --tracking-tight: -0.03em;
      --tracking-eyebrow: 0.06em;
      --line-tight: 1.25;
      --line-body: 1.4;
      --line-prose: 1.42;
      /* Legacy aliases */
      --type-purpose: var(--type-subtitle);
      --type-narrative: var(--type-body);
      --type-narrative-label: var(--type-eyebrow);
      --type-kpi-label: var(--type-eyebrow);
      --type-kpi-footnote: var(--type-body-sm);
      --kpi-card-h: 74px;
    }
    /* Typography system — single scale for labels, titles, body, charts, tables */
    #ui-content .eyebrow,
    #ui-content .kpi-row-label,
    #ui-content .kpi-deck .kpi-label,
    #ui-content .narrative-label,
    #ui-content table.dash-table thead th,
    #ui-content .exec-summary-eyebrow,
    #ui-content .exec-summary-block h3 {
      font-size: var(--type-eyebrow) !important;
      font-weight: 600 !important;
      letter-spacing: var(--tracking-eyebrow) !important;
      text-transform: uppercase !important;
      line-height: var(--line-tight) !important;
      color: #64748B !important;
    }
    #ui-content .narrative-label {
      color: #94A3B8 !important;
    }
    #ui-content .narrative-block--recommendation .narrative-label,
    #ui-content .exec-summary-block h3 {
      color: #2563EB !important;
    }
    #ui-content .review-hero h1 {
      font-size: var(--type-hero) !important;
      font-weight: 700 !important;
      letter-spacing: -0.04em !important;
      line-height: 1.06 !important;
      color: #0F172A !important;
    }
    #ui-content .section-title h2,
    #ui-content .exec-summary-header h2 {
      font-size: var(--type-section) !important;
      font-weight: 700 !important;
      letter-spacing: var(--tracking-tight) !important;
      line-height: 1.08 !important;
      color: #0F172A !important;
    }
    #ui-content .review-hero p:last-child,
    #ui-content .section-purpose,
    #ui-content .section-title .section-lead,
    #ui-content .section-bridge,
    #ui-content .exec-scope p,
    #ui-content .exec-summary-deck {
      font-size: var(--type-subtitle) !important;
      font-weight: 500 !important;
      line-height: var(--line-body) !important;
      color: #64748B !important;
      text-transform: none !important;
      letter-spacing: normal !important;
    }
    #ui-content .exec-summary-block code,
    #ui-content .exec-scope code {
      font-family: 'IBM Plex Mono', ui-monospace, monospace;
      font-size: 0.92em;
      font-weight: 500;
    }
    #ui-content .glossary-heading {
      font-size: var(--type-eyebrow) !important;
      font-weight: 600 !important;
      letter-spacing: var(--tracking-eyebrow) !important;
      text-transform: uppercase !important;
      color: #64748B !important;
    }
    #ui-content .glossary-item {
      font-size: var(--type-body-sm) !important;
      line-height: var(--line-tight) !important;
    }
    #ui-content .section-bridge {
      color: #64748B !important;
    }
    #ui-content .narrative-text,
    #ui-content .exec-summary-block p,
    #ui-content table.dash-table tbody td {
      font-size: var(--type-body) !important;
      font-weight: 400 !important;
      line-height: var(--line-prose) !important;
      color: #475569 !important;
    }
    #ui-content .narrative-block--insights .narrative-text {
      font-weight: 600 !important;
      color: #334155 !important;
    }
    #ui-content .narrative-block--engineering .narrative-text {
      color: #64748B !important;
    }
    #ui-content .narrative-block--recommendation .narrative-text {
      font-weight: 500 !important;
      color: #1E3A5F !important;
    }
    #ui-content .exec-summary-block p {
      color: #334155 !important;
    }
    #ui-content .exec-summary-block p strong {
      color: #0F172A !important;
      font-weight: 600 !important;
    }
    #ui-content .dashboard-scope p,
    #ui-content .report-conclusion p {
      font-size: var(--type-subtitle) !important;
      font-weight: 500 !important;
      line-height: var(--line-body) !important;
      color: #475569 !important;
    }
    #ui-content .report-conclusion p {
      color: #0F172A !important;
    }
    #ui-content .evidence-layout .donut-value,
    #ui-content .evidence-donut-row .donut-value {
      font-size: var(--type-kpi-value) !important;
      font-weight: 700 !important;
      letter-spacing: var(--tracking-tight) !important;
      color: #0F172A !important;
    }
    #ui-content .evidence-layout .donut-label,
    #ui-content .evidence-donut-row .donut-label {
      font-size: var(--type-eyebrow) !important;
      font-weight: 600 !important;
      letter-spacing: var(--tracking-eyebrow) !important;
      text-transform: uppercase !important;
      color: #64748B !important;
    }
    #ui-content .evidence-layout .donut-legend li,
    #ui-content .evidence-donut-row .donut-legend li {
      font-size: var(--type-body) !important;
      font-weight: 400 !important;
      line-height: var(--line-tight) !important;
      color: #475569 !important;
    }
    #ui-content .evidence-layout .donut-legend strong,
    #ui-content .evidence-donut-row .donut-legend strong {
      font-weight: 600 !important;
      color: #334155 !important;
    }
    #ui-content .waterfall-row span,
    #ui-content .waterfall-row code {
      font-size: var(--type-body-sm) !important;
      font-weight: 500 !important;
      line-height: var(--line-tight) !important;
      color: #64748B !important;
    }
    #ui-content .kpi-deck .mini-cards article .kpi-value {
      font-size: var(--type-kpi-value) !important;
      font-weight: 700 !important;
      letter-spacing: var(--tracking-tight) !important;
      font-variant-numeric: tabular-nums;
      color: #0F172A !important;
    }
    #ui-content .kpi-deck .mini-cards article .kpi-footnote {
      font-size: var(--type-body-sm) !important;
      font-weight: 500 !important;
      color: #94A3B8 !important;
    }
    #ui-content .waterfall-card h3,
    #ui-content .paper-section h3 {
      font-size: var(--type-chart-title) !important;
      font-weight: 600 !important;
      letter-spacing: var(--tracking-tight) !important;
      line-height: var(--line-tight) !important;
      color: #0F172A !important;
      text-transform: none !important;
    }
    #ui-content .waterfall-card p {
      font-size: var(--type-body-sm) !important;
      font-weight: 400 !important;
      line-height: var(--line-body) !important;
      color: #64748B !important;
    }
    #ui-content .viz-caption {
      margin: 2px 0 0;
      font-size: var(--type-caption) !important;
      font-weight: 500 !important;
      line-height: var(--line-tight) !important;
      color: #94A3B8 !important;
      text-align: left;
    }
    #ui-content .viz-group-charts svg text.axis-title {
      font-size: var(--type-chart-title) !important;
      font-weight: 600 !important;
      fill: #0F172A !important;
    }
    #ui-content .viz-group-charts svg text.bar-label,
    #ui-content .viz-group-charts svg text.axis-tick,
    #ui-content .viz-group-charts svg text.axis-note {
      font-size: var(--type-chart-axis) !important;
      font-weight: 500 !important;
      fill: #64748B !important;
    }
    #ui-content .viz-group-charts svg text.bar-value {
      font-size: var(--type-chart-value) !important;
      font-weight: 600 !important;
      fill: #0F172A !important;
      font-family: 'IBM Plex Mono', monospace !important;
    }
    #ui-content table.dash-table th.col-text,
    #ui-content table.dash-table td.col-text {
      text-align: left !important;
      font-weight: 500 !important;
    }
    #ui-content table.dash-table th.col-num,
    #ui-content table.dash-table td.col-num {
      text-align: right !important;
      font-family: 'IBM Plex Mono', monospace !important;
      font-variant-numeric: tabular-nums !important;
      font-weight: 500 !important;
    }
    #ui-content table.dash-table .val-emphasis {
      font-weight: 700 !important;
      color: #0F172A !important;
    }
    #ui-content table.dash-table td.col-num .val-emphasis {
      color: #B45309 !important;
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
    svg.review-chart,
    .paper-section svg,
    .scatter-chart {
      border: 0 !important;
      border-radius: 0 !important;
      background: transparent !important;
      box-shadow: none !important;
    }
    .insight-card,
    .research-note,
    .driver-note,
    .journey-timeline article,
    .waterfall-card,
    .file-card {
      border: 0 !important;
      border-radius: 0 !important;
      box-shadow: none !important;
      background: transparent !important;
    }
    .table-wrap:not(.dash-table-wrap) {
      border: 0 !important;
      border-radius: 0 !important;
      background: transparent !important;
    }
    #ui-content { min-height: 0; }
    .review-hero {
      padding: 14px 16px 8px !important;
      gap: 10px !important;
      border-bottom: 0 !important;
    }
    .review-hero h1 {
      margin: 0 !important;
    }
    .review-hero p:last-child {
      margin: 4px 0 0 !important;
    }
    .hero-band {
      display: grid;
      grid-template-columns: repeat(var(--grid-cols), minmax(0, 1fr));
      gap: var(--grid-gutter);
      padding: 0 16px 12px;
      margin-bottom: var(--section-outer-gap);
      border-bottom: 0;
      background: transparent;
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
      margin-top: 10px;
      padding: 0;
      border: 0;
      border-radius: 0;
      background: transparent;
    }
    .exec-scope p {
      margin: 0;
    }
    .report-glossary {
      grid-column: 1 / -1;
      margin-top: 8px;
      padding-top: 6px;
      border-top: 1px solid var(--divider-soft);
    }
    .glossary-heading {
      margin: 0 0 4px;
    }
    .glossary-list {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 2px 14px;
      margin: 0;
    }
    .glossary-item {
      margin: 0;
      min-width: 0;
      line-height: var(--line-tight);
    }
    .glossary-item dt {
      display: inline;
      margin: 0;
      font-weight: 600;
      color: #475569;
    }
    .glossary-item dt::after {
      content: " — ";
      font-weight: 400;
      color: #94A3B8;
    }
    .glossary-item dd {
      display: inline;
      margin: 0;
      color: #64748B;
    }
    .eyebrow {
      margin: 0 0 4px !important;
    }
    .dashboard-scope {
      grid-column: 1 / -1;
      margin: 0;
      padding: 0;
      border: 0;
      border-radius: 0;
      background: transparent;
    }
    .dashboard-scope.scope-span-6 {
      grid-column: span 6;
    }
    .dashboard-scope p {
      margin: 0;
      line-height: 1.45;
    }
    .evidence-donut-row .donut-wrap {
      display: grid;
      grid-template-columns: minmax(96px, 0.22fr) minmax(0, 1.78fr);
      gap: 12px;
      align-items: center;
      margin: 0;
      padding: 4px 0;
      border: 0;
      border-radius: 0;
      background: transparent;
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
      padding: 10px 0 10px 14px;
      border: 0;
      border-left: 3px solid #2563EB;
      border-radius: 0;
      background: transparent;
      box-shadow: none;
    }
    .report-conclusion p {
      margin: 0;
      line-height: 1.45;
    }
    .exec-summary-page {
      grid-column: span 12;
    }
    .exec-summary {
      display: flex;
      flex-direction: column;
      gap: 14px;
      max-width: 100%;
    }
    .exec-summary-header {
      display: flex;
      flex-direction: column;
      gap: 4px;
      padding-bottom: 6px;
      border-bottom: 1px solid var(--divider-soft);
    }
    .exec-summary-eyebrow {
      margin: 0;
    }
    .exec-summary-header h2 {
      margin: 0;
    }
    .exec-summary-deck {
      margin: 2px 0 0;
      max-width: 72ch;
    }
    .exec-summary-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px 16px;
      align-items: start;
    }
    .exec-summary-block h3 {
      margin: 0 0 4px;
    }
    .exec-summary-block p {
      margin: 0;
    }
    .exec-summary-block--wide {
      grid-column: 1 / -1;
    }
    .paper-body.paper-grid {
      display: grid;
      grid-template-columns: repeat(12, minmax(0, 1fr));
      gap: var(--section-outer-gap);
      align-items: start;
      padding: 8px 16px 14px !important;
    }
    .paper-section {
      margin: 0 !important;
      padding: 0 0 4px !important;
      border-radius: 0 !important;
      border: 0 !important;
      background: transparent !important;
      box-shadow: none !important;
      grid-column: span 12;
      overflow: visible;
    }
    .paper-section.section-span-6 {
      grid-column: span 6;
    }
    .kpi-deck {
      display: flex;
      flex-direction: column;
      gap: 6px;
      padding: 0 16px 2px !important;
    }
    .section-header-block .kpi-deck {
      padding: 0 !important;
      margin-top: 2px;
    }
    .kpi-row-label {
      margin: 0 0 4px;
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
      padding: 8px 2px !important;
      border-radius: 0 !important;
      box-shadow: none !important;
      border: 0 !important;
      background: transparent !important;
      overflow: hidden;
    }
    .kpi-deck .mini-cards article .kpi-label {
      grid-area: label;
      margin: 0 0 4px !important;
      line-height: var(--line-tight) !important;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .kpi-deck .mini-cards article .kpi-value {
      grid-area: value;
      align-self: end;
      margin: 0 !important;
      line-height: 1 !important;
      text-align: left;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .kpi-deck .mini-cards article .kpi-footnote {
      grid-area: footnote;
      margin: 0 !important;
      padding-top: 3px !important;
      border-top: 0;
      line-height: var(--line-tight) !important;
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
    }
    .section-purpose,
    .section-title .section-lead {
      margin: 2px 0 0;
    }
    .section-header-block {
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 0 2px 4px;
      background: transparent;
      border-bottom: 0;
      border-left: 0;
    }
    .section-bridge {
      grid-column: 1 / -1;
      margin: 0 0 2px;
      padding: 0 2px;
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
      padding: 0 0 4px;
    }
    .section-grid > .section-header-block,
    .section-grid > .section-title,
    .section-grid > .kpi-deck,
    .section-flow > .kpi-deck {
      grid-column: 1 / -1;
    }
    .section-grid > .section-header-block {
      margin-left: 0;
      margin-right: 0;
      width: 100%;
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
      gap: 8px;
      margin: 0;
      padding: 0;
      background: transparent;
      border: 0;
      border-radius: 0;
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
      height: var(--chart-h-scatter);
      min-height: var(--chart-h-scatter);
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
      padding: 4px 0;
      border: 0;
      border-radius: 0;
      background: transparent;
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
    .evidence-layout .donut-legend {
      gap: 4px;
    }
    .evidence-layout .donut-legend li {
      grid-template-columns: 8px minmax(0, 1fr) auto;
      gap: 6px;
    }
    .evidence-layout .donut-legend li span {
      width: 8px;
      height: 8px;
    }
    .evidence-layout .donut-legend strong {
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
      padding-top: 0;
      border-top: 0;
    }
    .narrative-label {
      margin: 0;
    }
    .narrative-text {
      margin: 0;
    }
    .narrative-block--recommendation {
      padding: 6px 0 6px 12px;
      margin-top: 2px;
      background: transparent;
      border: 0;
      border-left: 3px solid #3B82F6;
      border-radius: 0;
    }
    .narrative-block--recommendation + .narrative-block,
    .narrative-block + .narrative-block--recommendation {
      border-top: 0;
      padding-top: 0;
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
      border: 0;
      border-radius: 0;
      background: transparent;
      overflow: visible;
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
      height: var(--chart-h-scatter);
      min-height: var(--chart-h-scatter);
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
    figure.chart-block:has(svg.scatter-chart),
    .dash-grid.chart-row > figure.col-6:has(svg.scatter-chart) {
      height: var(--chart-h-scatter);
      min-height: var(--chart-h-scatter);
    }
    figure.chart-block:has(svg[aria-label*="Rows processed"]) {
      height: 340px;
      min-height: 340px;
    }
    .paper-section.section-span-6 .dash-grid.chart-row > figure.chart-block,
    .paper-section.section-span-6 .viz-group-charts.chart-row > figure.chart-block,
    .paper-section.section-span-6 .dash-grid.chart-row > figure.col-6 {
      height: var(--chart-h-scatter);
      min-height: var(--chart-h-scatter);
    }
    .viz-aside > .panel-body .dash-grid.chart-row > figure.chart-block,
    .viz-aside > .col-8.panel-body .dash-grid.chart-row > figure.chart-block,
    .viz-aside > .col-8.panel-body .viz-group-charts .chart-row > figure.chart-block {
      height: var(--chart-h-scatter);
      min-height: var(--chart-h-scatter);
    }
    .data-profile-layout .profile-chart > figure.chart-block {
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
      padding: 4px 0 8px !important;
      border: 0 !important;
      border-radius: 0 !important;
      background: transparent !important;
      box-shadow: none !important;
    }
    .waterfall-card h3 {
      margin: 0 0 3px !important;
    }
    .waterfall-card p {
      margin: 0 0 5px !important;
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
      min-height: var(--chart-h-waterfall);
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
      border: 0;
      border-radius: 0;
      background: transparent;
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
    }
    table.dash-table thead th {
      padding: 7px 10px;
      border-bottom: 1px solid var(--divider-soft);
      background: var(--surface-subtle);
      vertical-align: bottom;
    }
    table.dash-table tbody td {
      padding: 6px 10px;
      border-bottom: 1px solid #F4F6F8;
      vertical-align: top;
    }
    table.dash-table tbody tr:last-child td {
      border-bottom: 0;
    }
    table.dash-table tbody tr:nth-child(even) td {
      background: var(--surface-tint);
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
    .panel-lead table.dash-table thead th {
      padding: 5px 7px;
    }
    .panel-lead table.dash-table tbody td {
      padding: 4px 7px;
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
        --viz-cluster-gap: 0.75mm;
        --section-inner-gap: 1.25mm;
        --section-outer-gap: 2mm;
        --section-gap: var(--section-inner-gap);
        --chart-h-1: 42mm;
        --chart-h-2: 36mm;
        --chart-h-3: 32mm;
        --chart-h-4: 28mm;
        --chart-h-pair: 36mm;
        --chart-h-scatter: 44mm;
        --chart-h-waterfall: 32mm;
        --type-hero: 17pt;
        --type-section: 15pt;
        --type-subtitle: 7pt;
        --type-eyebrow: 5.5pt;
        --type-body: 6.5pt;
        --type-body-sm: 6pt;
        --type-kpi-value: 11pt;
        --type-chart-title: 8.5pt;
        --type-chart-axis: 6pt;
        --type-chart-value: 6pt;
        --type-caption: 5.5pt;
        --tracking-eyebrow: 0.06em;
        --line-body: 1.3;
        --line-prose: 1.32;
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
      .review-hero h1 { line-height: 1.06 !important; margin-bottom: 0.5mm !important; }
      .review-hero p { margin: 0 !important; }
      .eyebrow { margin-bottom: 0.5mm !important; }
      .hero-band {
        padding: 0 0 2mm !important;
        margin-bottom: var(--section-outer-gap) !important;
        border-bottom: 0 !important;
        background: transparent !important;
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
        padding: 1.25mm 0.5mm !important;
        border-radius: 0 !important;
        border: 0 !important;
        box-shadow: none !important;
        background: transparent !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        overflow: visible !important;
      }
      .kpi-deck .mini-cards article .kpi-label {
        margin: 0 0 0.5mm !important;
        line-height: 1.15 !important;
      }
      .kpi-deck .mini-cards article .kpi-value {
        margin: 0 !important;
        line-height: 1.05 !important;
        text-align: left !important;
        align-self: end !important;
        overflow: visible !important;
        text-overflow: clip !important;
      }
      .kpi-deck .mini-cards article .kpi-footnote {
        line-height: 1.15 !important;
        margin: 0 !important;
        padding-top: 0.35mm !important;
        min-height: 0 !important;
        border-top: 0 !important;
        overflow: visible !important;
        text-overflow: clip !important;
      }
      .kpi-row-label { margin-bottom: 0.5mm !important; }
      .exec-scope {
        margin-top: 1mm !important;
        padding: 0 !important;
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
      }
      .exec-scope p {
        line-height: 1.3 !important;
      }
      .dashboard-scope.scope-span-6 { grid-column: span 6 !important; }
      .dash-grid.evidence-slopes > figure.col-12,
      .evidence-slopes > figure.col-12 {
        height: var(--chart-h-1) !important;
        min-height: var(--chart-h-1) !important;
      }
      .evidence-donut-row > figure.col-12,
      .evidence-donut-row .donut-wrap {
        min-height: 30mm !important;
      }
      .report-conclusion {
        margin-top: var(--section-inner-gap) !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .dashboard-scope p, .report-conclusion p {
        line-height: 1.3 !important;
      }
      .section-lead {
        margin: 0.15mm 0 0 !important;
        line-height: 1.12 !important;
      }
      .section-purpose {
        margin: 0.15mm 0 0 !important;
        line-height: 1.15 !important;
      }
      .section-header-block {
        padding: 0 0 0.5mm !important;
        margin-left: 0 !important;
        margin-right: 0 !important;
        width: 100% !important;
        background: transparent !important;
        border-bottom: 0 !important;
        border-left: 0 !important;
        gap: 0.15mm !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid-page !important;
        page-break-after: avoid !important;
      }
      .section-bridge {
        grid-column: 1 / -1 !important;
        margin: 0 0 0.5mm !important;
        padding: 0 !important;
        line-height: 1.28 !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .section-narrative {
        padding: 0 !important;
        gap: 1.25mm !important;
        background: transparent !important;
        border: 0 !important;
        border-radius: 0 !important;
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
        padding-left: 0 !important;
        border-left: 0 !important;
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
        padding-top: 0 !important;
        border-top: 0 !important;
      }
      .narrative-block + .narrative-block {
        padding-top: 0 !important;
        border-top: 0 !important;
      }
      .narrative-block--recommendation {
        padding: 0.5mm 0 0.5mm 1.5mm !important;
        background: transparent !important;
        border: 0 !important;
        border-left: 0.75mm solid #3B82F6 !important;
        border-radius: 0 !important;
      }
      .narrative-block--recommendation + .narrative-block,
      .narrative-block + .narrative-block--recommendation {
        border-top: 0 !important;
        padding-top: 0 !important;
      }
      .narrative-label {
        letter-spacing: 0.07em !important;
        margin: 0 !important;
      }
      .narrative-text {
        line-height: 1.3 !important;
        margin: 0 !important;
      }
      .narrative-block--recommendation .narrative-text {
        line-height: 1.35 !important;
      }
      .paper-body.paper-grid {
        display: grid !important;
        grid-template-columns: repeat(12, 1fr) !important;
        gap: var(--section-outer-gap) !important;
        padding: 0 !important;
      }
      .paper-section {
        margin: 0 !important;
        padding: 0 0 1mm !important;
        break-inside: auto !important;
        page-break-inside: auto !important;
        border: 0 !important;
        border-radius: 0 !important;
        box-shadow: none !important;
        background: transparent !important;
        overflow: visible !important;
      }
      __PRINT_SECTION_BREAKS__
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
      .hero-band .kpi-deck { gap: 1mm !important; }
      .hero-band .exec-scope {
        margin-top: 1mm !important;
        padding: 0.75mm 1.25mm !important;
      }
      .report-glossary {
        margin-top: 0.5mm !important;
        padding-top: 0.5mm !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .glossary-heading {
        margin-bottom: 0.5mm !important;
      }
      .glossary-list {
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 0.35mm 2.5mm !important;
      }
      .glossary-item {
        font-size: 5.85pt !important;
        line-height: 1.18 !important;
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
        padding: 0 0 0.75mm !important;
      }
      .section-grid > .section-header-block {
        margin-left: 0 !important;
        margin-right: 0 !important;
        width: 100% !important;
      }
      .section-header-block + .viz-panel.viz-aside,
      .section-header-block + .viz-panel > .viz-aside {
        break-before: avoid-page !important;
        page-break-before: avoid !important;
      }
      .section-title {
        margin-bottom: 0 !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .section-title h2 {
        margin: 0 !important;
        line-height: 1.06 !important;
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
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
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
        margin-top: 0.5mm !important;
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
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
        overflow: visible !important;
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
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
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
      .viz-aside > .panel-body .dash-grid.chart-row > figure.chart-block,
      .viz-aside > .col-8.panel-body .dash-grid.chart-row > figure.chart-block,
      .viz-aside > .col-8.panel-body .viz-group-charts .chart-row > figure.chart-block {
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
      }
      figure.chart-block:has(svg.scatter-chart),
      .dash-grid.chart-row > figure.col-6:has(svg.scatter-chart) {
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
      }
      .paper-section.section-span-6 .dash-grid.chart-row > figure.chart-block,
      .paper-section.section-span-6 .viz-group-charts.chart-row > figure.chart-block,
      .paper-section.section-span-6 .dash-grid.chart-row > figure.col-6 {
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
      }
      figure.chart-block:has(svg[aria-label*="Rows processed"]) {
        height: 54mm !important;
        min-height: 54mm !important;
      }
      .viz-group-charts.evidence-layout > figure.chart-block .donut-wrap {
        flex: 1 1 auto !important;
        height: auto !important;
        min-height: 0 !important;
      }
      .viz-group-charts.evidence-layout .donut-wrap {
        height: 100% !important;
        min-height: var(--chart-h-1) !important;
      }
      .waterfall-grid .waterfall-card {
        min-height: var(--chart-h-waterfall) !important;
        height: 100% !important;
      }
      .slide-headline { display: none !important; }
      .slide-action { display: none !important; }
      .section-title h2 { margin: 0 !important; line-height: 1.06 !important; }
      .waterfall-card {
        padding: 0.5mm 0 1mm !important;
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
        box-shadow: none !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .waterfall-card h3 { margin: 0 0 0.35mm !important; }
      .waterfall-card p { margin: 0 0 0.75mm !important; line-height: 1.2 !important; }
      .waterfall-row { margin-bottom: 0.5mm !important; }
      .waterfall-track { height: 7px !important; }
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
        padding: 0 !important;
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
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
      }
      .table-panel th {
        white-space: nowrap !important;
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
        height: var(--chart-h-scatter) !important;
        min-height: var(--chart-h-scatter) !important;
      }
      .viz-stack-below .dash-grid.chart-row > figure.col-6,
      .viz-stack-below .viz-group-charts.chart-row > figure.chart-block {
        height: var(--chart-h-2) !important;
        min-height: var(--chart-h-2) !important;
      }
      .viz-stack-below .table-panel {
        margin-top: 0 !important;
      }
      table { table-layout: auto !important; }
      table.dash-table {
        border-collapse: separate !important;
        border-spacing: 0 !important;
      }
      table.dash-table thead th {
        padding: 1mm 1.5mm !important;
        border: 0 !important;
        border-bottom: 1px solid #E2E8F0 !important;
        background: #F8FAFC !important;
        white-space: nowrap !important;
        line-height: 1.15 !important;
      }
      table.dash-table tbody td {
        padding: 0.75mm 1.5mm !important;
        border: 0 !important;
        border-bottom: 1px solid #F1F5F9 !important;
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
        border: 0 !important;
        border-radius: 0 !important;
        background: transparent !important;
        overflow: hidden !important;
      }
      th {
        white-space: nowrap !important;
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
      .viz-aside > .panel-lead th {
        white-space: normal !important;
      }
      figure, .chart-block { margin: 0 !important; padding: 0 !important; }
      svg {
        display: block !important;
        height: auto !important;
      }
      .report-conclusion {
        padding: 1mm 0 1mm 2.5mm !important;
        border: 0 !important;
        border-left: 0.75mm solid #2563EB !important;
        border-radius: 0 !important;
        background: transparent !important;
        margin-top: var(--section-inner-gap) !important;
      }
      #executive-summary {
        break-before: page !important;
        page-break-before: always !important;
        break-inside: avoid !important;
        page-break-inside: avoid !important;
      }
      .exec-summary {
        gap: 2.5mm !important;
      }
      .exec-summary-header {
        gap: 0.5mm !important;
        padding-bottom: 1.25mm !important;
        border-bottom: 1px solid #E2E8F0 !important;
        break-after: avoid !important;
        page-break-after: avoid !important;
      }
      .exec-summary-eyebrow {
        margin: 0 !important;
      }
      .exec-summary-header h2 {
        margin: 0 !important;
        line-height: 1.06 !important;
      }
      .exec-summary-deck {
        line-height: 1.3 !important;
        margin: 0.25mm 0 0 !important;
        max-width: none !important;
      }
      .exec-summary-grid {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 2mm 3mm !important;
      }
      .exec-summary-block h3 {
        margin: 0 0 0.5mm !important;
      }
      .exec-summary-block p {
        line-height: 1.32 !important;
      }
      .exec-summary-block--wide {
        grid-column: 1 / -1 !important;
      }
      .dashboard-scope { background: transparent !important; }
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
    if not footnote:
        span_match = re.search(r"<span>([^<]*)</span>", article)
        footnote = span_match.group(1).strip() if span_match else ""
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


def normalize_kpi_article_html(article: str) -> str:
    if 'class="kpi-card"' in article and 'class="kpi-label"' in article:
        return article
    label, value, footnote = parse_kpi_article(article)
    if not label or not value:
        return article
    if not footnote:
        footnote = KPI_EXPLANATIONS.get(label, "")
    return render_kpi_article(label, value, footnote)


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
        cards = "".join(
            normalize_kpi_article_html(articles[label])
            for label in labels
            if label in articles
        )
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
        normalize_kpi_article_html(article)
        for label, article in articles.items()
        if label not in used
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
    match = re.search(r'<div class="mini-cards[^"]*">.*?</div>', html_chunk, re.S)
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


def render_section_bridge(text: str) -> str:
    if not text.strip():
        return ""
    return f'<p class="section-bridge">{text.strip()}</p>'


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
            mini_cards = inject_kpi_explanations(
                restructure_mini_cards(mini_html, PREDICTION_KPI_ROWS)
            ) + "\n"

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
    bridge_html = render_section_bridge(SECTION_BRIDGES.get(section_id, ""))
    if bridge_html:
        grid_parts.append(bridge_html)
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
        return normalize_kpi_article_html(match.group(0))

    def process_mini_cards(match: re.Match[str]) -> str:
        opening, inner, closing = match.group(1), match.group(2), match.group(3)
        processed = re.sub(
            r"<article[^>]*>.*?</article>",
            process_article,
            inner,
            flags=re.S,
        )
        return f"{opening}{processed}{closing}"

    return re.sub(
        r'(<div class="mini-cards[^"]*">)(.*?)(</div>)',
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
        r'<div class="mini-cards[^"]*">.*?</div>\s*(?=<div class="paper-body)',
        html,
        re.S,
    )
    if not hero or not mini:
        raise ValueError("Could not extract hero or mini-cards from dashboard_v2.html")
    kpi_deck = restructure_mini_cards(mini.group(0), HERO_KPI_ROWS)
    scope = f'<div class="exec-scope"><p>{HERO_SCOPE}</p></div>'
    glossary = render_report_glossary()
    return (
        patch_hero_subtitle(hero.group(0))
        + '\n<div class="hero-band">'
        + kpi_deck
        + scope
        + glossary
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
        inject_kpi_explanations("\n".join(sections) + EXECUTIVE_SUMMARY_PAGE)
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
