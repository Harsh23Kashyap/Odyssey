"""Narrative content for the story-driven meeting prep learner."""

from __future__ import annotations

# Story chapters: read top to bottom like a book.
STORY_CHAPTERS: list[dict] = [
    {
        "id": "start",
        "title": "Start here",
        "subtitle": "What you actually built — in one sitting",
        "lead": (
            "You did not build a random pile of scripts. You built a <strong>measurement factory</strong> "
            "for Odyssey: generate synthetic tables, time thousands of query×dataset pairs on local DataFusion, "
            "merge the evidence, fit a first cost formula, and publish dashboards Professor Grot can open in a browser."
        ),
        "paragraphs": [
            (
                "Odyssey (the Edinburgh serverless SQL planner) needs to guess how long queries will take before it "
                "spawns workers and reads from S3. Your job was to <em>measure</em> Apache DataFusion on realistic "
                "Parquet shapes so those guesses have real numbers behind them — starting on your laptop, not in Lambda yet."
            ),
            (
                "The headline result: <strong>704 timed pairs</strong> across four scale campaigns, "
                "<strong>zero runtime failures</strong>, an <strong>888-row training table</strong> for a ridge cost model, "
                "and <strong>81% variance explained on log-runtime</strong> for typical queries — with one known villain: "
                "full sort at 10 million rows, where the model under-predicts by <strong>14×</strong>."
            ),
        ],
        "eli5": (
            "Imagine Odyssey is a delivery dispatcher choosing how many vans and which route. "
            "You drove one van (DataFusion) on a test track (local disk) with weighted packages (synthetic Parquet) "
            "and wrote down how long each trip took. Now the dispatcher has a cheat sheet — but not yet for the "
            "biggest warehouse sort."
        ),
        "read_order": [
            "The big picture — who is Odyssey vs DataFusion",
            "How the measurement machine works — files and pipeline",
            "The benchmark journey — smoke to 10M rows",
            "Reading the executive dashboard — page by page",
            "The cost model story — how prediction works",
            "Every file we coded — map of the repo",
            "Meeting script — what to say",
        ],
    },
    {
        "id": "big-picture",
        "title": "The big picture",
        "subtitle": "Three characters in this story",
        "lead": (
            "Every chart, script, and HTML page hangs off one triangle: "
            "<strong>Odyssey plans</strong> → <strong>DataFusion executes</strong> → "
            "<strong>your benchmarks measure execution</strong>."
        ),
        "characters": [
            {
                "name": "Odyssey",
                "role": "The planner (paper + future product)",
                "story": (
                    "Chooses worker counts, where temp files live, and how much a plan costs. "
                    "It breaks time into T0 spawn, T1 fetch, T2 process, T3 write. "
                    "You have <em>not</em> fitted T1/T3 yet — that needs MinIO/S3."
                ),
            },
            {
                "name": "DataFusion",
                "role": "The execution engine (what you benchmarked)",
                "story": (
                    "Runs SQL on Parquet locally. Every benchmark row is: run this query template on this dataset, "
                    "record median milliseconds, save EXPLAIN plan."
                ),
            },
            {
                "name": "Your benchmark pack",
                "role": "The evidence factory",
                "story": (
                    "45 query templates × many dataset shapes × 4 row scales (10K → 1M) plus a 10M tail. "
                    "Incompatible query×dataset pairs are skipped before run — that is coverage design, not failure."
                ),
            },
        ],
        "paragraphs": [
            (
                "The research meeting agreed: <strong>local first</strong>. Get T2 (processing) coefficients on disk "
                "before repeating the matrix against object storage."
            ),
        ],
    },
    {
        "id": "measurement-machine",
        "title": "How the measurement machine works",
        "subtitle": "One query's journey from YAML to dashboard",
        "lead": (
            "Follow a single pair — say <code>sort_full</code> on <code>small_sort_random_10k</code> — "
            "through every file that touches it."
        ),
        "acts": [
            {
                "title": "Act 1 — Describe the world",
                "file": "datafusion-demo/benchmarks/datasets_manifest.yaml",
                "story": (
                    "The manifest lists dataset shapes: row counts, column widths, codecs, skew. "
                    "Think of it as casting call for tables."
                ),
                "command": "python3 datafusion-demo/scripts/generate_benchmark_data.py --preset all-small",
                "output": "datafusion-demo/data/generated/*.parquet",
            },
            {
                "title": "Act 2 — Describe the questions",
                "file": "datafusion-demo/benchmarks/benchmark_queries.json",
                "story": (
                    "39 executable query templates in four phases: one operator, then pairs, then triples, then chains. "
                    "Each has an id like <code>sort_full</code> (scan + sort)."
                ),
            },
            {
                "title": "Act 3 — Run and time everything",
                "file": "datafusion-demo/src/bin/benchmark_runner.rs",
                "story": (
                    "For every compatible query×dataset: warm up, repeat timed iterations, write "
                    "<code>results.csv</code>, per-iteration CSV, and EXPLAIN text under <code>explain/</code>. "
                    "Skip incompatible shapes with a reason — not a failure."
                ),
                "command": "cargo run --bin benchmark_runner -- --dataset-preset all-small --phase 1,2,3,4",
                "output": "benchmarks/results/small/<timestamp>/results.csv",
            },
            {
                "title": "Act 4 — Summarize one run",
                "file": "datafusion-demo/scripts/analyze_benchmark_results.py",
                "story": "Phase summaries, slowest pairs, matrix coverage for that run folder.",
            },
            {
                "title": "Act 5 — Merge all campaigns",
                "file": "datafusion-demo/scripts/combine_benchmark_analysis.py",
                "story": (
                    "Stitches smoke, all-small, medium, large, supplemental, and 10M runs into "
                    "<code>docs/output/reports/datafusion-local-benchmark-final-analysis.md</code> "
                    "and combined CSVs under <code>combined/local-scale-analysis/</code>."
                ),
            },
            {
                "title": "Act 6 — Build planner features",
                "file": "docs/build/cost_model/build_cost_model_training_dataset.py",
                "story": (
                    "Walks every successful <code>results.csv</code>, counts plan nodes from EXPLAIN, "
                    "emits <code>cost_model_training_dataset.csv</code> — 888 rows, 17 feature columns."
                ),
            },
            {
                "title": "Act 7 — Fit and score the model",
                "files": [
                    "docs/build/cost_model/fit_cost_model_v1.py → planner_coefficients_v1.json",
                    "docs/build/cost_model/evaluate_cost_model_predictions.py → cost_model_predictions.csv",
                ],
                "story": (
                    "Ridge regression on log1p(runtime). 710 train / 178 test via deterministic hash. "
                    "Test R² on log = 0.814; sort at 10M is the worst miss."
                ),
            },
            {
                "title": "Act 8 — Publish the story as HTML",
                "files": [
                    "docs/build/dashboard/build_dashboard_v2.py → dashboard_v2.html (full 20 sections)",
                    "docs/build/dashboard/build_dashboard_exec.py → dashboard_exec.html (7-page exec brief)",
                ],
                "story": "Charts and tables you see in the browser are generated — not hand-edited.",
            },
        ],
    },
    {
        "id": "benchmark-journey",
        "title": "The benchmark journey",
        "subtitle": "From 1,000 rows to 10 million — what changed",
        "lead": (
            "You did not run one big benchmark. You ran a <strong>campaign</strong>: "
            "each scale answers a different question."
        ),
        "timeline": [
            {"label": "Smoke", "rows": "1K", "pairs": "64", "median": "~5 ms", "story": "Prove the harness works."},
            {"label": "All-small", "rows": "10K", "pairs": "274", "median": "5.79 ms", "story": "First full matrix at small scale."},
            {"label": "Selected medium", "rows": "100K", "pairs": "90", "median": "35.7 ms", "story": "Fast iteration on representative shapes."},
            {"label": "Full medium", "rows": "100K", "pairs": "210", "median": "32.7 ms", "story": "Complete medium manifest."},
            {"label": "Full large", "rows": "1M", "pairs": "130", "median": "77.0 ms", "story": "Sort crosses 1 second; tails widen."},
            {"label": "Supplemental", "rows": "10K", "pairs": "82", "median": "—", "story": "UNION, global aggregates, left join gaps."},
            {"label": "Scale 10M", "rows": "10M", "pairs": "38", "median": "—", "story": "sort_full median 11.2 s — model breaks here."},
        ],
        "villain": {
            "title": "The sort villain",
            "story": (
                "Pack median runtime grows <strong>13.28×</strong> from small to large. "
                "<code>sort_full</code> grows <strong>112×</strong>. "
                "At 10M rows: measured 11,209 ms, model predicted 784 ms — a <strong>14.3×</strong> under-prediction. "
                "That is the engineering punchline: one global sort coefficient is not enough."
            ),
        },
    },
    {
        "id": "cost-model-story",
        "title": "Teaching the computer to predict runtime",
        "subtitle": "Ridge v1 — what it learned and where it lies",
        "lead": (
            "The model is a weighted sum of log-features: rows, bytes, operators, compression, plan complexity. "
            "It is <em>explainable</em> — each coefficient has a name you can show in a meeting."
        ),
        "paragraphs": [
            (
                "<strong>Target:</strong> log1p(median_runtime_ms) — so 10 ms and 10,000 ms sit on a fair scale."
            ),
            (
                "<strong>Best feature:</strong> row_count — permutation test drops R² by 95 percentage points when shuffled."
            ),
            (
                "<strong>Good news:</strong> 81% of log-variance explained on held-out rows for typical queries."
            ),
            (
                "<strong>Bad news:</strong> RMSE (824 ms) is 7× MAE (118 ms) because a few tail rows dominate squared error."
            ),
            (
                "<strong>Known bug:</strong> aggregation coefficient is negative (−0.22) — correlated features, wrong sign in isolation."
            ),
        ],
        "eli5": (
            "Like estimating delivery time from package weight, distance, and number of stops. "
            "Works for most trips. Fails when you add a warehouse re-sort at the end — the formula never saw that scale."
        ),
    },
    {
        "id": "artifacts",
        "title": "Every HTML and PDF we ship",
        "subtitle": "Which file to open when",
        "artifacts": [
            {
                "name": "dashboard_exec.html",
                "path": "docs/output/html/dashboards/dashboard_exec.html",
                "when": "Professor meeting — 7-page executive brief",
                "built_by": "build_dashboard_exec.py (extracts from v2)",
            },
            {
                "name": "dashboard_v2.html",
                "path": "docs/output/html/dashboards/dashboard_v2.html",
                "when": "Deep dive — full 20-section analysis",
                "built_by": "build_dashboard_v2.py",
            },
            {
                "name": "Odyssey DataFusion Cost Model Brief.pdf",
                "path": "docs/output/pdf/",
                "when": "Email attachment — exec summary",
                "built_by": "Print dashboard_exec.html",
            },
            {
                "name": "datafusion-local-benchmark-final-analysis.md",
                "path": "docs/output/reports/",
                "when": "Single markdown evidence pack",
                "built_by": "combine_benchmark_analysis.py",
            },
            {
                "name": "planner_coefficients_v1.json",
                "path": "docs/output/reports/",
                "when": "Machine-readable coefficients for planner integration",
                "built_by": "fit_cost_model_v1.py",
            },
            {
                "name": "ui-docs-odyssey-learner.html",
                "path": "docs/output/html/",
                "when": "Odyssey paper theory — not your benchmark numbers",
                "built_by": "build_odyssey_learner.py",
            },
        ],
    },
    {
        "id": "meeting",
        "title": "What to say in the meeting",
        "subtitle": "Five minutes, in order",
        "walkthrough": [
            ("30 sec", "Headline", "704 pairs, zero failures, ridge v1 explains 81% log variance — sort at 10M is the known gap."),
            ("90 sec", "Evidence", "Open exec dashboard: scale + operator sections — sort 112× vs median 13×."),
            ("90 sec", "Model", "cost-model + predictions — coefficients are readable; tail miss is sort_full@10M."),
            ("60 sec", "Caveats", "Local disk only, synthetic data, hash holdout not fresh runs, aggregation sign wrong."),
            ("30 sec", "Ask", "Permission for MinIO repeat + split sort coefficient above 1M rows."),
        ],
    },
]

# Executive dashboard (dashboard_exec.html) — page-by-page story.
EXEC_SECTIONS: list[dict] = [
    {
        "id": "coverage",
        "title": "Coverage",
        "plain": (
            "Shows which query templates ran at which operator depth. "
            "Grey cells are incompatible shapes — we never executed them. "
            "Zero runtime failures means every executed pair returned a time."
        ),
        "see": "Phase depth chart + matrix table of benchmark_id × dataset coverage.",
        "coded": "benchmark_runner.rs compatibility filter + analyze_benchmark_results.py coverage report → build_dashboard_v2.py section coverage.",
        "remember": "39 executable IDs in JSON; 52 documented in human matrix; exclusions are design.",
    },
    {
        "id": "scale",
        "title": "Scale analysis",
        "plain": (
            "How runtime grows as rows go 10K → 100K → 1M → 10M. "
            "The pack median curve is the 'typical' query. Sort peels away upward."
        ),
        "see": "Line charts: median and P95 by campaign; growth ratio table.",
        "coded": "combine_benchmark_analysis.py comparable rows → SVG trend charts in build_dashboard_v2.py.",
        "remember": "Step growth is non-uniform — do not assume linear scaling.",
    },
    {
        "id": "data-profile",
        "title": "Data profile",
        "plain": (
            "Which dataset features correlate with runtime. Row count and bytes dominate; "
            "operator depth alone is weak (r ≈ 0.13)."
        ),
        "see": "Horizontal bar chart of Pearson r per feature.",
        "coded": "build_cost_model_training_dataset.py features + correlation in build_dashboard_v2.py.",
        "remember": "Rows necessary, not sufficient — sort breaks the pattern at scale.",
    },
    {
        "id": "operator",
        "title": "Operator analysis",
        "plain": (
            "Each operator type (scan, filter, sort, join, group-by) has its own scaling curve. "
            "This is why one per-row coefficient fails."
        ),
        "see": "Per-operator lines: small vs medium vs large median.",
        "coded": "Operator scaling slopes from combined CSV → svg_operator_scaling in build_dashboard_v2.py.",
        "remember": "Sort growth 112× — scan ~19× — pack median 13×.",
    },
    {
        "id": "shape-storage",
        "title": "Shape and storage",
        "plain": (
            "Does Parquet layout (column width, row groups, codec) explain leftover error after row count? "
            "Width matters more than row-group count locally."
        ),
        "see": "Scatter panels: width vs residual error, codec comparisons.",
        "coded": "Shape features in training CSV + shape-storage section builder.",
        "remember": "Synthetic data — real customer skew may differ.",
    },
    {
        "id": "stability",
        "title": "Stability",
        "plain": (
            "Can we trust the medians? Coefficient of variation (std÷mean across iterations) "
            "stays low for most pairs; P95÷median widens at full-large."
        ),
        "see": "CV table + tail ratio charts.",
        "coded": "iterations.csv per run → stability aggregates in dashboard builder.",
        "remember": "Medians repeat; plan for tail when quoting P95.",
    },
    {
        "id": "cost-model",
        "title": "Cost model",
        "plain": (
            "The ridge coefficients and waterfall cards: each bar is a term's contribution in ms "
            "for a template at a fixed scale. Compare bar sum to measured actual."
        ),
        "see": "Coefficient table, 6 waterfall cards, feature-importance bars.",
        "coded": "fit_cost_model_v1.py → planner_coefficients_v1.json → build_dashboard_v2.py cost-model section.",
        "remember": "R² log 0.814 test; aggregation sign wrong; row_cost dominates.",
    },
    {
        "id": "predictions",
        "title": "Predictions",
        "plain": (
            "Predicted vs actual on 178 held-out rows (hash split, same campaigns as train). "
            "Tight cluster except red tail points — top errors are sort-heavy 10M rows."
        ),
        "see": "Scatter (log + linear), error histogram, KPI cards for MAE/RMSE/R².",
        "coded": "evaluate_cost_model_predictions.py → scatter SVGs embedded by build_dashboard_v2.py.",
        "remember": "Use R² on log-runtime, not raw ms, for fit quality.",
    },
    {
        "id": "execution-diagnostics",
        "title": "Execution diagnostics",
        "plain": (
            "Planning time vs execution time. Locally, planning is under 1 ms — "
            "almost all wall clock is T2 execution. Coefficients belong on operators."
        ),
        "see": "Planning vs execution split panels.",
        "coded": "Plan timing from EXPLAIN + training dataset → diagnostics section.",
        "remember": "Object store will add T1 fetch — not measured yet.",
    },
    {
        "id": "prediction-deep-dive",
        "title": "Prediction deep dive",
        "plain": (
            "Where signed error (predicted − actual) concentrates. "
            "Under-prediction clusters on sort-heavy wide scans at largest scale."
        ),
        "see": "Signed-error histogram + error bars by dataset shape.",
        "coded": "cost_model_predictions.csv analysis in build_dashboard_v2.py.",
        "remember": "Factor = predicted÷actual; sort_full@10M ≈ 0.07 (severe under).",
    },
    {
        "id": "evidence-appendix",
        "title": "Evidence appendix",
        "plain": (
            "Per-template log-log growth slopes vs one global 0.52 slope. "
            "Sort's template slope is ~0.91 — global coefficient understates it."
        ),
        "see": "Slope table: template vs merged vs global.",
        "coded": "Per-operator growth from combined analysis → appendix tables.",
        "remember": "Motivates per-template coefficients in planner v2.",
    },
    {
        "id": "executive-summary",
        "title": "Executive summary (last page)",
        "plain": (
            "One-page synthesis: local DataFusion on 704 pairs, planner fit, runtime drivers, "
            "coefficient changes to test before trusting 10M templates. Read this last — it assumes you saw the evidence."
        ),
        "see": "KPI deck + bullet synthesis.",
        "coded": "EXECUTIVE_SUMMARY_PAGE in build_dashboard_exec.py — not extracted from v2.",
        "remember": "Open this page if you only have two minutes.",
    },
]

# Repo file map — story order, not alphabetical.
FILE_MAP: list[dict] = [
    {"path": "datafusion-demo/benchmarks/datasets_manifest.yaml", "role": "Cast list of synthetic tables", "when": "Before any generate or run"},
    {"path": "datafusion-demo/benchmarks/benchmark_queries.json", "role": "Cast list of SQL templates", "when": "Before benchmark_runner"},
    {"path": "datafusion-demo/benchmarks/RUNBOOK.md", "role": "Human commands for each campaign", "when": "Re-running or extending matrix"},
    {"path": "datafusion-demo/scripts/generate_benchmark_data.py", "role": "Writes Parquet from manifest", "when": "New scale or new shapes"},
    {"path": "datafusion-demo/src/bin/benchmark_runner.rs", "role": "Times every compatible pair", "when": "Core measurement"},
    {"path": "datafusion-demo/scripts/analyze_benchmark_results.py", "role": "One-run summary", "when": "After each runner folder"},
    {"path": "datafusion-demo/scripts/combine_benchmark_analysis.py", "role": "Merges campaigns → final MD", "when": "After all core runs"},
    {"path": "docs/build/cost_model/build_cost_model_training_dataset.py", "role": "888-row feature CSV", "when": "After results exist"},
    {"path": "docs/build/cost_model/fit_cost_model_v1.py", "role": "Ridge fit → JSON coefficients", "when": "After training CSV"},
    {"path": "docs/build/cost_model/evaluate_cost_model_predictions.py", "role": "Scatter plots + error tables", "when": "After coefficients"},
    {"path": "docs/build/dashboard/build_dashboard_v2.py", "role": "Full analysis HTML", "when": "Regenerate all charts"},
    {"path": "docs/build/dashboard/build_dashboard_exec.py", "role": "7-page exec brief", "when": "After v2 rebuild"},
    {"path": "docs/build/meeting_prep/build_meeting_prep_learner.py", "role": "This story document", "when": "You are reading it now"},
]
