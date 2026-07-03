"""Zero-to-hero primer content for Odyssey DataFusion meeting prep."""

from __future__ import annotations

from meeting_prep_story import FILE_MAP, STORY_CHAPTERS

STUDY_SCHEDULE: list[dict[str, str]] = [
    {"hour": "1", "parts": "0 + 1 (C–D)", "goal": "Understand manifest and Parquet"},
    {"hour": "2", "parts": "1 (E–G)", "goal": "Know every shape and scale"},
    {"hour": "3", "parts": "2 (H–K)", "goal": "Operators and phases 1–2"},
    {"hour": "4", "parts": "2 (L–N) + 3 (O)", "goal": "Triplets, chains, runner"},
    {"hour": "5", "parts": "3 (P–Q)", "goal": "results.csv + worked median/P95"},
    {"hour": "6", "parts": "3 (R–T)", "goal": "EXPLAIN + campaigns"},
    {"hour": "7", "parts": "4 (U–Y)", "goal": "All statistics"},
    {"hour": "8", "parts": "5 (Z–AB)", "goal": "Cost model + dashboards"},
    {"hour": "9", "parts": "5 (AC)", "goal": "Every chart, one by one"},
    {"hour": "10", "parts": "6 + rehearse", "goal": "Script + open dashboard_exec.html side-by-side"},
]

VOCAB_DISAMBIGUATION: list[dict[str, str]] = [
    {
        "term": "Query×dataset pair",
        "meaning": "One timed run: one SQL template on one Parquet file",
        "example": "filter_boolean × large_filter_mixed_1m → one row in results.csv",
    },
    {
        "term": "Phase-2 two-operator query",
        "meaning": "SQL chain with two operator types after scan (phase field = 2 in JSON)",
        "example": "filter_project = scan → filter → projection",
    },
    {
        "term": "Phase-3 triplet",
        "meaning": "Three operators in the chain after scan",
        "example": "filter_groupby_sort",
    },
    {
        "term": "Phase-4 chain",
        "meaning": "Four or more operators in the chain",
        "example": "filter_join_groupby_sort",
    },
    {
        "term": "Parquet row group",
        "meaning": "Chunk of rows stored together inside one .parquet file (I/O unit)",
        "example": "row_group_size: 5000 in manifest",
    },
    {
        "term": "GROUP BY operator",
        "meaning": "SQL aggregation step that collapses rows by key",
        "example": "SELECT group_key, SUM(metric) GROUP BY group_key",
    },
    {
        "term": "group_key column",
        "meaning": "A data column used for grouping (not the SQL operator itself)",
        "example": "category_0042 in mixed-shape datasets",
    },
]

WORKED_MEDIAN: dict = {
    "benchmark_id": "scan_full",
    "dataset_name": "large_scan_narrow_1m",
    "warmup_times_ms": [64.05, 61.98, 56.92],
    "measured_times_ms": [60.84, 67.91, 58.12, 57.21, 57.79, 62.10, 65.70, 58.49, 58.54, 58.66],
    "sorted_measured": [57.21, 57.79, 58.12, 58.49, 58.54, 58.66, 60.84, 62.10, 65.70, 67.91],
    "median_ms": 58.60,
    "p95_ms": 67.91,
    "mean_ms": 60.54,
    "stddev_ms": 3.65,
    "cv": 0.060,
    "source": "datafusion-demo/benchmarks/results/large/20260613T120325Z-large-local/iterations.csv",
}

EXPLAIN_DECODE: dict = {
    "path": "datafusion-demo/benchmarks/results/large/20260613T120325Z-large-local/explain/filter_boolean__large_filter_mixed_1m.explain.txt",
    "query": "SELECT * FROM bench WHERE flag = true",
    "lines": [
        ("logical_plan", "Filter: bench.flag", "What the SQL means — keep rows where flag is true."),
        ("logical_plan", "TableScan: bench projection=[...]", "Read the Parquet table; list which columns are needed."),
        ("physical_plan", "FilterExec: flag@2", "Runtime filter operator applied to column index 2 (flag)."),
        ("physical_plan", "DataSourceExec: file_groups={12 groups: [...]}", "Reads Parquet in 12 byte-range chunks (row groups)."),
    ],
}

RESULTS_CSV_KEY_COLUMNS: list[dict[str, str]] = [
    {"col": "run_id", "meaning": "Campaign folder name, e.g. 20260613T120325Z-large-local"},
    {"col": "benchmark_id", "meaning": "Query template id from benchmark_queries.json, e.g. scan_full"},
    {"col": "dataset_name", "meaning": "Parquet dataset id from manifest, e.g. large_scan_narrow_1m"},
    {"col": "phase", "meaning": "Query complexity phase 1–4"},
    {"col": "operator_chain", "meaning": "Operators in order, e.g. scan|filter"},
    {"col": "operator_count", "meaning": "Length of operator_chain"},
    {"col": "sql_text", "meaning": "Actual SQL executed"},
    {"col": "rows", "meaning": "Row count in the Parquet file"},
    {"col": "columns", "meaning": "Column count in the Parquet file"},
    {"col": "input_bytes", "meaning": "Parquet file size read"},
    {"col": "warmup_count", "meaning": "Discarded practice runs (default 3)"},
    {"col": "iteration_count", "meaning": "Timed runs used for stats (default 10)"},
    {"col": "planning_ms", "meaning": "Time to build the query plan (usually &lt;1 ms locally)"},
    {"col": "median_execution_ms", "meaning": "Middle value of timed iterations — headline runtime"},
    {"col": "mean_execution_ms", "meaning": "Average of timed iterations"},
    {"col": "stddev_execution_ms", "meaning": "Spread of timed iterations"},
    {"col": "p95_execution_ms", "meaning": "95th percentile of timed iterations (tail)"},
    {"col": "coefficient_of_variation", "meaning": "stddev ÷ mean — lower = more repeatable"},
    {"col": "success", "meaning": "true if query completed without error"},
    {"col": "skip_reason", "meaning": "Empty if ran; otherwise why incompatible"},
    {"col": "explain_path", "meaning": "Path to EXPLAIN text file for this pair"},
]

CHART_DECODER: list[dict[str, str]] = [
    {
        "id": "coverage",
        "title": "Dataset and operator coverage",
        "x_axis": "Operator depth (1, 2, 3, 4+ operators in chain)",
        "y_axis": "Count of successful query×dataset pairs",
        "one_point": "Bar height = how many timed pairs used that operator depth",
        "quote": "416 two-operator pairs — 59% of 704",
        "meeting_line": "704 timed pairs; grey matrix cells are shape mismatches that were never run.",
    },
    {
        "id": "scale",
        "title": "Scale analysis",
        "x_axis": "Campaign (all-small → full-large)",
        "y_axis": "Median runtime (ms) or P95 (ms)",
        "one_point": "Each dot = median across all pairs in that campaign",
        "quote": "Pack median 5.8 ms → 77.0 ms small to large",
        "meeting_line": "Runtime climbs non-linearly; sort peels away at full-large.",
    },
    {
        "id": "data-profile",
        "title": "Top runtime drivers",
        "x_axis": "Dataset feature (row_count, bytes, …)",
        "y_axis": "Pearson correlation r with runtime",
        "one_point": "Bar length = how strongly feature predicts runtime",
        "quote": "row_count r ≈ 0.74–0.81",
        "meeting_line": "Rows and bytes dominate; operator depth alone is weak.",
    },
    {
        "id": "operator",
        "title": "Operator analysis",
        "x_axis": "Scale campaign",
        "y_axis": "Median runtime (ms) per operator type",
        "one_point": "Each line = one operator family (scan, sort, filter, …)",
        "quote": "sort_full 112× growth vs pack 13.28×",
        "meeting_line": "Sort scales differently — one global coefficient fails.",
    },
    {
        "id": "shape-storage",
        "title": "Shape and storage",
        "x_axis": "Column width or row-group size",
        "y_axis": "Runtime (ms) or residual error",
        "one_point": "Each dot = one query×dataset pair",
        "quote": "Column width explains more residual error than row groups",
        "meeting_line": "Parquet layout matters after row count is accounted for.",
    },
    {
        "id": "stability",
        "title": "Benchmark quality and tails",
        "x_axis": "Median runtime or pair category",
        "y_axis": "P95 runtime or coefficient of variation",
        "one_point": "Shows whether medians repeat and tails widen",
        "quote": "P95 448.8 ms at full-large vs pack median 19.6 ms",
        "meeting_line": "Medians are stable; quote P95 carefully at large scale.",
    },
    {
        "id": "cost-model",
        "title": "Cost breakdown",
        "x_axis": "Cost term (row_cost, sort_cost, …)",
        "y_axis": "Contribution in milliseconds",
        "one_point": "Waterfall bars sum to predicted runtime for one template",
        "quote": "Held-out R² log 81.4%",
        "meeting_line": "Coefficients are readable; compare bar sum to measured actual.",
    },
    {
        "id": "predictions",
        "title": "Predicted vs actual",
        "x_axis": "Actual median runtime (log or linear scale)",
        "y_axis": "Predicted runtime",
        "one_point": "Log scale — each dot is one held-out row (n=178)",
        "quote": "MAE 118.3 ms on holdout",
        "meeting_line": "Tight cluster except red tail — sort at 10M.",
    },
    {
        "id": "execution-diagnostics",
        "title": "Planning vs execution",
        "x_axis": "Planning time (ms)",
        "y_axis": "Execution time (ms)",
        "one_point": "Each dot = one pair; shows where wall clock goes",
        "quote": "Planning &lt;1 ms locally",
        "meeting_line": "Almost all time is execution — coefficients belong on operators.",
    },
    {
        "id": "prediction-deep-dive",
        "title": "Where predictions miss",
        "x_axis": "Signed error bucket (predicted − actual)",
        "y_axis": "Count of pairs",
        "one_point": "Each bar counts test queries by how far off the model was",
        "quote": "sort_full@10M factor ≈ 0.07 (severe under)",
        "meeting_line": "Under-prediction clusters on sort-heavy wide scans at 10M.",
    },
    {
        "id": "evidence-appendix",
        "title": "Benchmark evidence",
        "x_axis": "Query template or operator chain",
        "y_axis": "Log-log growth slope",
        "one_point": "Compare per-template slope to global 0.52",
        "quote": "Sort template slope ~0.91",
        "meeting_line": "Global slope understates sort — motivates per-template coefficients.",
    },
    {
        "id": "executive-summary",
        "title": "Summary",
        "x_axis": "N/A — synthesis page",
        "y_axis": "N/A — KPI cards",
        "one_point": "One-page bullets after all evidence",
        "quote": "704 pairs, 0 failures, 81.4% R², sort@10M is the gap",
        "meeting_line": "Open this page if you only have two minutes.",
    },
]

MEETING_WALKTHROUGH = STORY_CHAPTERS[6]["walkthrough"]

# Section template keys: id, title, analogy, paragraphs, example, command, table, meeting_line, quiz
PRIMER_PARTS: list[dict] = [
    {
        "id": "part0",
        "title": "Part 0 — Absolute basics (~45 min)",
        "sections": [
            {
                "id": "why-exists",
                "title": "A. Why this project exists",
                "analogy": (
                    "Odyssey is a dispatcher that must guess delivery time before sending vans. "
                    "You drove one van (DataFusion) on a test track (your laptop disk) and wrote down times."
                ),
                "paragraphs": [
                    "<strong>Odyssey</strong> is the Edinburgh serverless SQL planner (research paper). "
                    "Before it spawns AWS Lambda workers and reads from S3, it needs numbers for how long "
                    "SQL operators take.",
                    "Your job: <strong>measure</strong> Apache DataFusion on synthetic Parquet tables locally. "
                    "Not Lambda yet — the meeting agreed <em>local first</em>.",
                    "Headline: <strong>704</strong> timed pairs, <strong>0</strong> failures, ridge model explains "
                    "<strong>81%</strong> log-variance — except <code>sort_full</code> at 10M rows (14.3× under-prediction).",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "We built a local measurement foundation for Odyssey's planner — not the planner itself.",
                "quiz": "What did you measure — Odyssey or DataFusion?",
            },
            {
                "id": "vocab-30",
                "title": "B. 30 words you will hear constantly",
                "analogy": "Like learning kitchen terms before cooking — scan, filter, pair, median.",
                "paragraphs": [
                    "Bookmark this table. The word <strong>pair</strong> is overloaded — see disambiguation below.",
                ],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Word", "Plain meaning"],
                    "rows": [
                        ["benchmark_id", "Query template name, e.g. filter_boolean"],
                        ["dataset_name", "Parquet file name, e.g. large_filter_mixed_1m"],
                        ["query×dataset pair", "One timed run = template + file"],
                        ["run_id / campaign", "One benchmark batch folder, e.g. all-small-local"],
                        ["operator", "Plan step: scan, filter, sort, join, group_by"],
                        ["phase", "Complexity level 1–4 in benchmark_queries.json"],
                        ["compatible", "Query can run on this dataset shape"],
                        ["excluded", "Skipped before run — not a failure"],
                        ["median_execution_ms", "Middle timed run in milliseconds"],
                        ["EXPLAIN", "Text file showing logical + physical query plan"],
                        ["held-out", "178 test rows not used to fit the model"],
                        ["coefficient", "Weight in the cost formula"],
                    ],
                },
                "meeting_line": "A pair is one query on one dataset — not the same as phase-2 operator pairs.",
                "quiz": "What is the difference between excluded and failed?",
            },
            {
                "id": "vocab-disambig",
                "title": "B2. Words that confuse people",
                "analogy": "Same word, different recipes — always check which meaning.",
                "paragraphs": [],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Term", "Means", "Example"],
                    "rows": [[d["term"], d["meaning"], d["example"]] for d in VOCAB_DISAMBIGUATION],
                },
                "meeting_line": "When I say 704 pairs, I mean 704 query×dataset timings.",
                "quiz": "What is a phase-3 triplet?",
            },
        ],
    },
    {
        "id": "part1",
        "title": "Part 1 — How Parquet files are created (~2 h)",
        "sections": [
            {
                "id": "parquet-basics",
                "title": "C. Parquet in one page",
                "analogy": "Parquet is a spreadsheet saved in a compressed columnar format — good for analytics.",
                "paragraphs": [
                    "<strong>Row</strong> = one record. <strong>Column</strong> = one field across all rows.",
                    "<strong>Compression</strong> (snappy, zstd, none) = how bytes are squeezed on disk.",
                    "<strong>Row group</strong> = a chunk of rows stored together; DataFusion reads one group at a time.",
                ],
                "example": {
                    "label": "ASCII layout",
                    "path": "",
                    "snippet": (
                        "file.parquet\n"
                        "├── row group 1 (rows 0–4999)\n"
                        "├── row group 2 (rows 5000–9999)\n"
                        "└── metadata (column types, offsets)"
                    ),
                },
                "command": None,
                "table": None,
                "meeting_line": "We use synthetic Parquet — controlled row counts and shapes.",
                "quiz": "What is a row group?",
            },
            {
                "id": "manifest-yaml",
                "title": "D. datasets_manifest.yaml — field by field",
                "analogy": "A casting call listing every fake table: how many rows, columns, and what shape.",
                "paragraphs": [
                    "File: <code>datafusion-demo/benchmarks/datasets_manifest.yaml</code> (JSON-compatible YAML).",
                    "Each entry in <code>datasets[]</code> becomes one <code>.parquet</code> file.",
                ],
                "example": {
                    "label": "Real manifest entry",
                    "path": "datafusion-demo/benchmarks/datasets_manifest.yaml",
                    "snippet": (
                        '{"name": "small_filter_mixed_10k", "preset": "small", "rows": 10000, '
                        '"columns": 10, "shape": "mixed", "compression": "snappy", '
                        '"row_group_size": 5000, "operator": "filter"}'
                    ),
                },
                "command": None,
                "table": {
                    "headers": ["Field", "What it controls"],
                    "rows": [
                        ["name", "Output filename: {name}.parquet"],
                        ["preset", "Scale bucket: smoke, small, medium, large, scale10m"],
                        ["rows", "How many rows to generate"],
                        ["columns", "How many columns"],
                        ["shape", "Which column generator (mixed, sort_random, …)"],
                        ["compression", "snappy | zstd | none"],
                        ["row_group_size", "Rows per Parquet row group"],
                        ["operator", "Hint for which queries this dataset targets"],
                    ],
                },
                "meeting_line": "The manifest is the menu of synthetic tables — 60 dataset definitions.",
                "quiz": "What does shape: mixed add to the table?",
            },
            {
                "id": "shape-types",
                "title": "E. Shape types — what columns get generated",
                "analogy": "Shape is the recipe for column content — skewed keys vs random sort keys.",
                "paragraphs": [
                    "Implemented in <code>generate_benchmark_data.py</code> function <code>build_batch()</code>.",
                ],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Shape", "Special columns added", "Used for"],
                    "rows": [
                        ["numeric_narrow / numeric_wide", "id + metric_XXXX columns", "Scan, projection"],
                        ["mixed", "group_key (string), flag (bool), metrics", "Filter, group_by"],
                        ["string_heavy", "Many string columns", "String predicates"],
                        ["sort_random", "sort_key random integers", "Sort benchmarks"],
                        ["sort_ordered", "sort_key = row id (pre-sorted)", "Cheap vs expensive sort"],
                        ["groupby_skew", "group_key zipf-skewed", "Heavy-hitter aggregates"],
                        ["join_fact", "join_key + dimension file", "Join queries"],
                    ],
                },
                "meeting_line": "Each shape exists so specific SQL operators have the columns they need.",
                "quiz": "Which shape do you need for sort_full?",
            },
            {
                "id": "generate-parquet",
                "title": "F. Creating Parquet — step by step",
                "analogy": "Run a factory script: manifest in → Parquet files out.",
                "paragraphs": [
                    "1. Read manifest → 2. For each dataset spec, generate Arrow batches → "
                    "3. Write <code>datafusion-demo/data/generated/{name}.parquet</code> → "
                    "4. Write metadata.jsonl summary.",
                    "Join datasets also get a <code>{name}_dimension.parquet</code> side table.",
                ],
                "example": {
                    "label": "Output file",
                    "path": "datafusion-demo/data/generated/small_filter_mixed_10k.parquet",
                    "snippet": "10,000 rows × 10 columns, mixed shape, snappy compression",
                },
                "command": (
                    "cd datafusion-demo\n"
                    "python3 scripts/generate_benchmark_data.py --preset all-small --max-bytes 10GB"
                ),
                "table": None,
                "meeting_line": "We generated Parquet from the manifest — no real customer data.",
                "quiz": "What script writes the Parquet files?",
            },
            {
                "id": "presets-scales",
                "title": "G. Presets and scales",
                "analogy": "Toy cars (1K rows) → city cars (10K) → trucks (1M) → warehouse (10M).",
                "paragraphs": [
                    "Dataset names encode scale: <code>_10k</code>, <code>_100k</code>, <code>_1m</code>, <code>_10m</code>.",
                ],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Preset", "Typical rows", "Purpose"],
                    "rows": [
                        ["smoke", "1,000", "Prove harness works (64 pairs)"],
                        ["all-small / small", "10,000", "First full matrix (274 pairs)"],
                        ["selected-medium / medium", "100,000", "Medium scale campaigns"],
                        ["large", "1,000,000", "Full-large campaign (130 pairs)"],
                        ["scale10m", "10,000,000", "Sort stress test (38 pairs)"],
                    ],
                },
                "meeting_line": "Four published campaigns plus smoke, supplemental, and 10M extension.",
                "quiz": "How many rows in large_sort_random_1m?",
            },
        ],
    },
    {
        "id": "part2",
        "title": "Part 2 — How queries are defined (~2 h)",
        "sections": [
            {
                "id": "operators",
                "title": "H. Operators explained",
                "analogy": "Assembly line steps on data: read → filter → compute → sort.",
                "paragraphs": [
                    "<strong>scan</strong> — read Parquet. <strong>filter</strong> — WHERE clause. "
                    "<strong>projection</strong> — SELECT specific columns. <strong>group_by</strong> — aggregate. "
                    "<strong>sort</strong> — ORDER BY. <strong>join</strong> — combine two tables.",
                ],
                "example": {
                    "label": "filter_boolean SQL",
                    "path": "datafusion-demo/benchmarks/benchmark_queries.json",
                    "snippet": "SELECT * FROM bench WHERE flag = true",
                },
                "command": None,
                "table": None,
                "meeting_line": "We benchmark operator chains, not ad-hoc user SQL.",
                "quiz": "What operator does GROUP BY map to?",
            },
            {
                "id": "queries-json",
                "title": "I. benchmark_queries.json anatomy",
                "analogy": "A cookbook of 45 SQL recipes with rules for which table each recipe can use.",
                "paragraphs": [
                    "45 query templates in <code>datafusion-demo/benchmarks/benchmark_queries.json</code>.",
                ],
                "example": {
                    "label": "filter_boolean entry",
                    "path": "datafusion-demo/benchmarks/benchmark_queries.json",
                    "snippet": (
                        '"benchmark_id": "filter_boolean", "phase": 1,\n'
                        '"operator_chain": ["scan", "filter"],\n'
                        '"dataset_selector": {"shapes_any": ["mixed"]},\n'
                        '"required_columns": ["flag"],\n'
                        '"sql_template": "SELECT * FROM bench WHERE flag = true"'
                    ),
                },
                "command": None,
                "table": {
                    "headers": ["JSON field", "Purpose"],
                    "rows": [
                        ["benchmark_id", "Unique query name"],
                        ["phase", "1=single op, 2=two-op, 3=triplet, 4=chain"],
                        ["operator_chain", "Operators in execution order"],
                        ["dataset_selector", "Which shapes/columns are required"],
                        ["requires_dimension", "true if join needs dim table"],
                        ["sql_template", "SQL with bench/fact/dim aliases"],
                    ],
                },
                "meeting_line": "39 executable IDs; compatibility rules skip bad query×dataset combos.",
                "quiz": "What does dataset_selector do?",
            },
            {
                "id": "phase1",
                "title": "J. Phase 1 — single-operator queries",
                "analogy": "One move after reading the table — just filter, or just sort.",
                "paragraphs": [
                    "Phase 1 tests one operator after scan: scan_full, filter_boolean, sort_full, groupby_count, etc.",
                    "~150 pairs at all-small in phase 1 alone.",
                ],
                "example": {
                    "label": "scan_full",
                    "path": "benchmark_queries.json",
                    "snippet": '"operator_chain": ["scan"], "sql_template": "SELECT * FROM bench"',
                },
                "command": None,
                "table": None,
                "meeting_line": "Phase 1 isolates single operators — 63 pairs at depth 1 in the 704 pack.",
                "quiz": "Name one phase-1 query.",
            },
            {
                "id": "phase2",
                "title": "K. Phase 2 — two-operator chains",
                "analogy": "Two-step recipe: filter then sort, or filter then project.",
                "paragraphs": [
                    "Often called <strong>pairs</strong> in phase terminology — two operators after scan.",
                    "Examples: filter_project, filter_sort, join_groupby, distinct_sort.",
                    "416 of 704 timed pairs are depth-2 — the bulk of evidence.",
                ],
                "example": {
                    "label": "filter_sort",
                    "path": "benchmark_queries.json",
                    "snippet": (
                        '"operator_chain": ["scan", "filter", "sort"],\n'
                        '"sql_template": "SELECT * FROM bench WHERE metric_0003 > 500 ORDER BY sort_key"'
                    ),
                },
                "command": None,
                "table": None,
                "meeting_line": "Depth-2 templates are 59% of our timed pairs.",
                "quiz": "How many operators in filter_sort chain?",
            },
            {
                "id": "phase3",
                "title": "L. Phase 3 — triplets (three operators)",
                "analogy": "Three-step recipe: filter → group → sort.",
                "paragraphs": [
                    "Examples: filter_groupby_sort, filter_project_groupby, scan_filter_join.",
                    "172 timed pairs at depth 3 in the 704 pack.",
                ],
                "example": {
                    "label": "filter_groupby_sort",
                    "path": "benchmark_queries.json",
                    "snippet": (
                        '"operator_chain": ["scan", "filter", "group_by", "sort"],\n'
                        "SQL aggregates then orders results."
                    ),
                },
                "command": None,
                "table": None,
                "meeting_line": "Triplets test realistic multi-step plans.",
                "quiz": "Give an example phase-3 benchmark_id.",
            },
            {
                "id": "phase4",
                "title": "M. Phase 4 — four+ operator chains",
                "analogy": "Full meal prep — filter, join, aggregate, sort in one query.",
                "paragraphs": [
                    "Examples: filter_join_groupby_sort, project_filter_join_groupby.",
                    "173 pairs at depth 4+ — hardest templates, thinnest per-template evidence.",
                ],
                "example": {
                    "label": "filter_join_groupby_sort",
                    "path": "benchmark_queries.json",
                    "snippet": "Four or more operators — join + aggregate + sort patterns.",
                },
                "command": None,
                "table": None,
                "meeting_line": "4+ operator chains are out-of-distribution for sparse training.",
                "quiz": "Why are phase-4 templates harder to cost?",
            },
            {
                "id": "compatibility",
                "title": "N. Compatibility and exclusions",
                "analogy": "You cannot sort by sort_key if the table has no sort_key column — skip, don't crash.",
                "paragraphs": [
                    "<code>sort_full</code> requires <code>sort_random</code> shape datasets.",
                    "<code>filter_boolean</code> requires <code>mixed</code> shape with a <code>flag</code> column.",
                    "<strong>1,558</strong> query×dataset combinations excluded by design. <strong>0</strong> runtime failures.",
                    "Excluded pairs go to <code>excluded_incompatible.jsonl</code> — not failures.jsonl.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Grey matrix cells are shape mismatches we never executed.",
                "quiz": "Excluded vs failed — which did we have?",
            },
        ],
    },
    {
        "id": "part3",
        "title": "Part 3 — How timing works (~2.5 h)",
        "sections": [
            {
                "id": "runner",
                "title": "O. benchmark_runner.rs — warmups and iterations",
                "analogy": "Practice laps don't count; then run 10 timed laps and record each.",
                "paragraphs": [
                    "Rust binary: <code>datafusion-demo/src/bin/benchmark_runner.rs</code>.",
                    "For each compatible query×dataset: warm up N times (discarded), then time M iterations.",
                    "Default: 3 warmups, 10 measured iterations. Records planning_ms separately.",
                ],
                "example": None,
                "command": (
                    "cargo run --bin benchmark_runner -- \\\n"
                    "  --dataset-preset large --phase 1,2,3,4 \\\n"
                    "  --warmups 3 --iterations 10"
                ),
                "table": None,
                "meeting_line": "Every pair is warmed up then repeated — we use the median of timed runs.",
                "quiz": "Are warmups included in median?",
            },
            {
                "id": "results-csv",
                "title": "P. results.csv — column decoder",
                "analogy": "One spreadsheet row per query×dataset pair with all stats filled in.",
                "paragraphs": [
                    "Example row: scan_full on large_scan_narrow_1m — 1M rows, median 58.6 ms.",
                    "File: <code>benchmarks/results/large/20260613T120325Z-large-local/results.csv</code>",
                ],
                "example": {
                    "label": "Key values from real row",
                    "path": "results.csv",
                    "snippet": (
                        "benchmark_id=scan_full, dataset_name=large_scan_narrow_1m,\n"
                        "rows=1000000, median_execution_ms=58.60, p95_execution_ms=67.91,\n"
                        "coefficient_of_variation=0.060, planning_ms=0.34, success=true"
                    ),
                },
                "command": None,
                "table": {
                    "headers": ["Column", "Meaning"],
                    "rows": [[c["col"], c["meaning"]] for c in RESULTS_CSV_KEY_COLUMNS],
                },
                "meeting_line": "results.csv is one row per successful pair — 130 rows in the large campaign.",
                "quiz": "Which column is the headline runtime?",
            },
            {
                "id": "worked-median",
                "title": "Q. Worked example — median, P95, variation",
                "analogy": "Ten race times: line them up, pick the middle — that's median.",
                "paragraphs": [
                    f"Pair: <code>{WORKED_MEDIAN['benchmark_id']}</code> on "
                    f"<code>{WORKED_MEDIAN['dataset_name']}</code>.",
                    f"<strong>Warmups (discarded):</strong> {', '.join(str(t) for t in WORKED_MEDIAN['warmup_times_ms'])} ms",
                    f"<strong>10 measured times (ms):</strong> {', '.join(str(t) for t in WORKED_MEDIAN['measured_times_ms'])}",
                    f"<strong>Sorted:</strong> {', '.join(str(t) for t in WORKED_MEDIAN['sorted_measured'])}",
                    f"<strong>Median</strong> (average of 5th and 6th) = <strong>{WORKED_MEDIAN['median_ms']} ms</strong>",
                    f"<strong>P95</strong> (95th percentile of 10) = <strong>{WORKED_MEDIAN['p95_ms']} ms</strong>",
                    f"<strong>Mean</strong> = {WORKED_MEDIAN['mean_ms']} ms, <strong>stddev</strong> = {WORKED_MEDIAN['stddev_ms']} ms",
                    f"<strong>CV</strong> (coefficient of variation) = stddev ÷ mean = <strong>{WORKED_MEDIAN['cv']}</strong>",
                ],
                "example": {
                    "label": "Source",
                    "path": WORKED_MEDIAN["source"],
                    "snippet": "is_warmup=false rows only for median/P95",
                },
                "command": None,
                "table": None,
                "meeting_line": "We report median because one slow iteration doesn't dominate.",
                "quiz": "How do you compute median from 10 numbers?",
            },
            {
                "id": "explain-walkthrough",
                "title": "R. EXPLAIN — logical vs physical plan",
                "analogy": "Recipe card (logical) vs actual kitchen steps (physical).",
                "paragraphs": [
                    "After each successful pair, runner saves <code>explain/{benchmark_id}__{dataset_name}.explain.txt</code>.",
                    "<strong>logical_plan</strong> — what the SQL means. "
                    "<strong>physical_plan</strong> — what DataFusion runs (FilterExec, DataSourceExec, …).",
                    "Cost model counts nodes in the physical plan for features.",
                ],
                "example": {
                    "label": EXPLAIN_DECODE["query"],
                    "path": EXPLAIN_DECODE["path"],
                    "snippet": "\n".join(f"{kind}: {line} — {note}" for kind, line, note in EXPLAIN_DECODE["lines"]),
                },
                "command": None,
                "table": None,
                "meeting_line": "EXPLAIN shows the plan we count for cost-model features.",
                "quiz": "What is FilterExec?",
            },
            {
                "id": "analyze-outputs",
                "title": "S. analyze_benchmark_results.py outputs",
                "analogy": "Report card for one campaign folder — summaries by phase and operator.",
                "paragraphs": [
                    "Run after each benchmark folder. Produces phase_summary.csv, primitive_operator_summary.csv, top_slowest.csv.",
                    "<code>pair_count</code> in primitive summary = how many query×dataset rows contain that SQL primitive.",
                ],
                "example": {
                    "label": "primitive_operator_summary.csv (large run)",
                    "path": "benchmarks/results/large/.../primitive_operator_summary.csv",
                    "snippet": (
                        "WHERE/FILTER: pair_count=55, median_of_median_ms=118.0\n"
                        "ORDER BY/SORT: pair_count=36, max_median_ms=1110.0 (sort_full)"
                    ),
                },
                "command": "python3 scripts/analyze_benchmark_results.py benchmarks/results/large/20260613T120325Z-large-local",
                "table": None,
                "meeting_line": "Analyze summarizes one run; combine merges all campaigns.",
                "quiz": "What does pair_count mean in primitive summary?",
            },
            {
                "id": "campaigns",
                "title": "T. Campaign timeline — smoke to 10M",
                "analogy": "Level 1 tutorial → final boss fight at 10 million rows.",
                "paragraphs": [
                    "Results live under <code>datafusion-demo/benchmarks/results/{tier}/{run-id}/</code>.",
                ],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Campaign", "Rows", "Pairs", "Median", "Folder tier"],
                    "rows": [
                        ["Smoke", "1K", "64", "~5 ms", "smoke/"],
                        ["All-small", "10K", "274", "5.79 ms", "small/"],
                        ["Selected medium", "100K", "90", "35.7 ms", "medium/"],
                        ["Full medium", "100K", "210", "32.7 ms", "medium/"],
                        ["Full large", "1M", "130", "77.0 ms", "large/"],
                        ["Supplemental", "10K", "82", "—", "supplemental/"],
                        ["Scale 10M", "10M", "38", "—", "scale10m/"],
                    ],
                },
                "meeting_line": "704 pairs = four core published campaigns; 888 training rows adds smoke/supplemental.",
                "quiz": "Where is the large run stored?",
            },
        ],
    },
    {
        "id": "part4",
        "title": "Part 4 — Statistics for the meeting (~1.5 h)",
        "sections": [
            {
                "id": "median-mean",
                "title": "U. Median vs mean",
                "analogy": "Median = middle student score; mean = average — one outlier skews mean more.",
                "paragraphs": [
                    "We use <strong>median_execution_ms</strong> as the headline because one bad iteration shouldn't dominate.",
                    "Mean is still stored for diagnostics.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Medians repeat across iterations; that's why we trust them.",
                "quiz": "Why median over mean for benchmarking?",
            },
            {
                "id": "p95-tails",
                "title": "V. P95 and tail latency",
                "analogy": "P95 = slowest 5% of runs — worst case you might quote to a user.",
                "paragraphs": [
                    "Pack median overall: <strong>17.9 ms</strong>. Pack P95: <strong>19.6 ms</strong> at typical scale.",
                    "At full-large: P95 hits <strong>448.8 ms</strong> while median is much lower — tails widen.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "P95÷median widens at large scale — plan for tails on sort/join.",
                "quiz": "What does P95 mean?",
            },
            {
                "id": "growth-ratio",
                "title": "W. Growth ratio",
                "analogy": "How many times slower when rows 10× or 100× bigger.",
                "paragraphs": [
                    "<strong>Pack median growth</strong> small→large: <strong>13.28×</strong>.",
                    "<strong>sort_full growth</strong>: <strong>112×</strong> — sort explodes faster than typical queries.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Sort grows 112× vs pack median 13× — one coefficient cannot fit both.",
                "quiz": "What is growth ratio?",
            },
            {
                "id": "correlation",
                "title": "X. Pearson correlation (r)",
                "analogy": "How much two things move together — 1 = perfect, 0 = unrelated.",
                "paragraphs": [
                    "row_count and input_bytes: r ≈ 0.74–0.81 with runtime.",
                    "operator_depth alone: r ≈ 0.13 — weak alone.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Rows necessary but not sufficient — sort breaks the pattern at scale.",
                "quiz": "Which feature correlates strongest?",
            },
            {
                "id": "model-metrics",
                "title": "Y. R², MAE, RMSE, variance explained",
                "analogy": "R² = how much of the timing puzzle the formula solves. MAE = typical miss in ms.",
                "paragraphs": [
                    "<strong>R² on log-runtime (holdout):</strong> 81.4% — fit quality for typical queries.",
                    "<strong>MAE:</strong> 118.3 ms average error on held-out rows.",
                    "<strong>RMSE:</strong> 824 ms — inflated by sort tail (7× MAE).",
                    "<strong>Variance explained</strong> = R² as a percentage — same idea.",
                    "<strong>Worst miss:</strong> sort_full@10M — actual 11,209 ms, predicted 784 ms (14.3× under).",
                    "Negative aggregation coefficient (−0.22) is a correlated-feature artifact — don't cite sign alone.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Trust R² on log-runtime; watch RMSE for tail catastrophes.",
                "quiz": "Why is RMSE much larger than MAE?",
            },
        ],
    },
    {
        "id": "part5",
        "title": "Part 5 — Model and dashboards (~1.5 h)",
        "sections": [
            {
                "id": "training-csv",
                "title": "Z. Training CSV — 888 rows",
                "analogy": "Spreadsheet of features (row count, sort nodes, …) → target runtime for the formula to learn.",
                "paragraphs": [
                    "<code>docs/build/cost_model/build_cost_model_training_dataset.py</code> walks every results.csv, "
                    "counts EXPLAIN plan nodes, emits cost_model_training_dataset.csv.",
                    "888 rows = 704 campaign pairs + 184 smoke/supplemental. Split: 710 train / 178 test (hash).",
                ],
                "example": None,
                "command": "python3 docs/build/cost_model/build_cost_model_training_dataset.py",
                "table": None,
                "meeting_line": "888 training rows; 704 is the published campaign count.",
                "quiz": "Why 888 vs 704?",
            },
            {
                "id": "ridge-model",
                "title": "AA. Ridge cost model v1",
                "analogy": "Weighted sum of features predicting log(time) — each weight is a named coefficient.",
                "paragraphs": [
                    "<code>fit_cost_model_v1.py</code> → <code>planner_coefficients_v1.json</code>.",
                    "Target: log1p(median_runtime_ms). row_count is the dominant feature.",
                    "<code>evaluate_cost_model_predictions.py</code> scores held-out rows and builds scatter data.",
                ],
                "example": None,
                "command": (
                    "python3 docs/build/cost_model/fit_cost_model_v1.py\n"
                    "python3 docs/build/cost_model/evaluate_cost_model_predictions.py"
                ),
                "table": None,
                "meeting_line": "Ridge v1 is a baseline — sort at 10M is the known gap.",
                "quiz": "What is the target variable?",
            },
            {
                "id": "v2-vs-exec",
                "title": "AB. dashboard_v2 vs dashboard_exec",
                "analogy": "Textbook (v2) vs executive summary pamphlet (exec).",
                "paragraphs": [
                    "<code>build_dashboard_v2.py</code> → 20 sections with methodology, journey, implications.",
                    "<code>build_dashboard_exec.py</code> → 12 evidence sections + executive summary page for Professor Grot.",
                    "Regenerate v2 first, then exec.",
                ],
                "example": None,
                "command": (
                    "python3 docs/build/dashboard/build_dashboard_v2.py\n"
                    "python3 docs/build/dashboard/build_dashboard_exec.py"
                ),
                "table": None,
                "meeting_line": "Open dashboard_exec.html in the meeting; v2 for deep questions.",
                "quiz": "Which dashboard for a 5-minute meeting?",
            },
            {
                "id": "chart-decoder",
                "title": "AC. Chart decoder — every exec section",
                "analogy": "Legend for every graph — what x is, what y is, what to say.",
                "paragraphs": [
                    "Open <a href=\"dashboard_exec.html\">dashboard_exec.html</a> side-by-side while reading.",
                ],
                "example": None,
                "command": None,
                "table": None,
                "meeting_line": "Each chart answers one question — use the quote numbers below.",
                "quiz": "What does the scale chart x-axis show?",
                "charts": CHART_DECODER,
            },
        ],
    },
    {
        "id": "part6",
        "title": "Part 6 — Meeting (~30 min)",
        "sections": [
            {
                "id": "meeting-script",
                "title": "AD. Five-minute meeting script",
                "analogy": "Timed speech notes — headline, evidence, model, caveats, ask.",
                "paragraphs": [],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Time", "Topic", "Say this"],
                    "rows": [[d, t, s] for d, t, s in MEETING_WALKTHROUGH],
                },
                "meeting_line": "704 pairs, zero failures, 81% log R² — sort@10M is the known gap.",
                "quiz": "What do you ask permission for at the end?",
            },
            {
                "id": "file-map",
                "title": "AF. File map — pipeline order",
                "analogy": "Table of contents for the repo — read top to bottom.",
                "paragraphs": [],
                "example": None,
                "command": None,
                "table": {
                    "headers": ["Path", "Role", "When"],
                    "rows": [[f["path"], f["role"], f["when"]] for f in FILE_MAP],
                },
                "meeting_line": "Everything traceable from manifest to dashboard HTML.",
                "quiz": "What script builds dashboard_exec.html?",
            },
        ],
    },
]
