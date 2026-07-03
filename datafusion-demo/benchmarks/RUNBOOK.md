# DataFusion Benchmark Runbook

This folder now contains the local-first benchmark harness for measuring DataFusion operator timings over the generated Parquet datasets.

## Files

- `datasets_manifest.yaml`: dataset combinations and generation metadata.
- `benchmark_queries.json`: machine-readable query/operator matrix used by the Rust runner.
- `storage_backends.example.json`: local, MinIO, and S3 backend shape. The first implemented backend is `local`.
- `results/`: generated run folders grouped by tier (`smoke/`, `small/`, `medium/`, `large/`). Contents are ignored by git.

## Generate Data

Run commands from `datafusion-demo/`.

```bash
# Fastest validation set
python3.11 scripts/generate_benchmark_data.py --preset smoke --max-bytes 200MB

# Preview all local small files without writing
python3.11 scripts/generate_benchmark_data.py --preset all-small --dry-run

# Generate smoke + small datasets when ready for a fuller local pass
python3.11 scripts/generate_benchmark_data.py --preset all-small --max-bytes 10GB

# Generate the selected medium datasets only when the runner is stable
python3.11 scripts/generate_benchmark_data.py --only medium_scan_narrow_100k --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_scan_100k_25c --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_filter_mixed_100k --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_groupby_skew_100k --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_groupby_uniform_100k --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_sort_random_100k --max-bytes 10GB
python3.11 scripts/generate_benchmark_data.py --only medium_join_fact_100k --max-bytes 10GB

# Generate all large datasets after medium is stable
python3.11 scripts/generate_benchmark_data.py --preset large --max-bytes 50GB

# Preview the focused 10M-row extension before writing anything
python3.11 scripts/generate_benchmark_data.py --preset scale10m --max-bytes 20GB --dry-run

# Generate the focused 10M-row extension only if the dry-run size is acceptable
python3.11 scripts/generate_benchmark_data.py --preset scale10m --max-bytes 20GB
```

## Run Benchmarks

```bash
# Compile the runner
cargo check --bin benchmark_runner

# Smoke validation: all query phases, tiny datasets
cargo run --bin benchmark_runner -- \
  --dataset-preset smoke \
  --phase 1,2,3,4 \
  --warmups 1 \
  --iterations 3

# All-small local run: still safe, but more useful for plotting
cargo run --bin benchmark_runner -- \
  --dataset-preset all-small \
  --phase 1,2,3,4 \
  --warmups 3 \
  --iterations 10

# Selected-medium local run: use after all-small looks stable
cargo run --bin benchmark_runner -- \
  --dataset-preset selected-medium \
  --phase 1,2,3,4 \
  --warmups 3 \
  --iterations 10

# Full-large local run: one-million-row datasets for stronger cost-model signals
cargo run --bin benchmark_runner -- \
  --dataset-preset large \
  --phase 1,2,3,4 \
  --warmups 3 \
  --iterations 10

# Final-dashboard extension: valid missing graph inputs
cargo run --bin benchmark_runner -- \
  --dataset-preset all-small \
  --only-query aggregate_count_all \
  --only-query aggregate_sum \
  --only-query aggregate_avg \
  --only-query left_join_fact_dim \
  --only-query union_all_baseline \
  --only-query union_distinct_baseline \
  --warmups 3 \
  --iterations 10 \
  --output-dir benchmarks/results/supplemental/final-dashboard-all-small

# Focused 10M extension, after generation succeeds
cargo run --bin benchmark_runner -- \
  --dataset-preset scale10m \
  --only-query scan_full \
  --only-query filter_numeric \
  --only-query filter_boolean \
  --only-query groupby_count \
  --only-query groupby_sum \
  --only-query sort_full \
  --only-query join_fact_dim \
  --only-query left_join_fact_dim \
  --only-query aggregate_count_all \
  --only-query aggregate_sum \
  --only-query aggregate_avg \
  --only-query union_all_baseline \
  --only-query union_distinct_baseline \
  --warmups 1 \
  --iterations 3 \
  --output-dir benchmarks/results/scale10m/final-dashboard-scale10m
```

Each run writes a timestamped folder under a tiered `benchmarks/results/` subfolder, for example `benchmarks/results/medium/<run-id>/`, with:

- `results.csv`: one aggregate row per successful query/dataset pair.
- `iterations.csv`: warm-up and measured iteration rows.
- `results.jsonl`: aggregate rows in JSONL form.
- `excluded_incompatible.jsonl`: query/dataset pairs that were intentionally not run because the dataset shape or columns do not match the query.
- `failures.jsonl`: query/dataset pairs that were eligible but failed during execution.
- `skipped.jsonl`: compatibility alias for `failures.jsonl`; should be empty on a healthy run.
- `run_summary.json`: high-level run metadata.
- `explain/`: one `EXPLAIN` plan per successful pair.

## Analyze A Run

```bash
python3.11 scripts/analyze_benchmark_results.py benchmarks/results/small/20260612T221725Z-all-small-local
```

The analyzer writes:

- `analysis_summary.json`
- `granular_matrix_analysis.json`
- `phase_summary.csv`
- `operator_summary.csv`
- `primitive_operator_summary.csv`
- `isolated_operator_baselines.csv`
- `pair_triplet_summary.csv`
- `benchmark_summary.csv`
- `top_slowest.csv`

## Combine Completed Local Runs

```bash
python3.11 scripts/combine_benchmark_analysis.py
```

The combined analyzer writes reusable CSV/JSON outputs to `benchmarks/results/combined/local-scale-analysis/` and the final narrative report to `../docs/output/reports/datafusion-local-benchmark-final-analysis.md`.

Combined outputs include:

- `run_scale_summary.csv`
- `combined_results.csv`
- `combined_phase_summary.csv`
- `combined_operator_summary.csv`
- `combined_primitive_summary.csv`
- `combined_isolated_baselines.csv`
- `combined_pair_triplet_summary.csv`
- `combined_top_slowest.csv`
- `combined_analysis_summary.json`

Dashboard: `combined-local-benchmark-analysis.canvas.tsx`.

Final shareable HTML dashboards: `../docs/output/html/dashboards/dashboard_v2.html` (full analysis) and `../docs/output/html/dashboards/dashboard_exec.html` (7-page exec brief).

## Current Backend Scope

The runner currently executes local Parquet files. `storage_backends.example.json` keeps the MinIO and S3 fields explicit so the later object-store implementation can reuse the same result schema and query matrix.

## Completed Local Runs

- `smoke/20260613T112320Z-smoke-local`: smoke validation after skip-reporting fix, 64 successful pairs, 131 incompatible pairs excluded by query/dataset selectors, 0 failed/skipped pairs.
- `small/20260612T221725Z-all-small-local`: all-small local disk run, 274 successful pairs, 584 incompatible pairs excluded by query/dataset selectors.
  - Analysis summary: median runtime 5.79 ms over pairs, p95 runtime 22.83 ms over pairs.
  - Granular matrix coverage: 39 executable benchmark IDs out of 52 documented matrix IDs.
- `medium/20260613T111048Z-selected-medium-local`: selected-medium local disk run, 90 successful pairs, 183 incompatible pairs excluded by query/dataset selectors.
  - Analysis summary: median runtime 35.74 ms over pairs, p95 runtime 268.53 ms over pairs.
  - Dashboard: `selected-medium-benchmark-analysis.canvas.tsx`.
- `medium/20260613T111359Z-medium-local`: full medium local disk run, 210 successful pairs, 453 incompatible pairs excluded by query/dataset selectors.
  - Analysis summary: median runtime 32.66 ms over pairs, p95 runtime 278.79 ms over pairs.
  - Dashboard: `full-medium-benchmark-analysis.canvas.tsx`.
- `large/20260613T120325Z-large-local`: full large local disk run, 130 successful pairs, 338 incompatible pairs excluded by query/dataset selectors, 0 failed/skipped pairs.
  - Analysis summary: median runtime 76.96 ms over pairs, p95 runtime 448.77 ms over pairs, max runtime 1296.45 ms.
  - Granular matrix coverage: 38 benchmark IDs produced large results out of 39 executable IDs; the already-ordered sort benchmark has no compatible large ordered-sort dataset.
  - Dashboard: `large-benchmark-analysis.canvas.tsx`.

## Final Dashboard Extensions

The final shareable HTML dashboard adds DataFusion-valid measurements for graph requests that were not covered by the original local campaign:

- global aggregate baselines: `aggregate_count_all`, `aggregate_sum`, `aggregate_avg`
- left join comparison: `left_join_fact_dim`
- `UNION ALL` vs `UNION`: `union_all_baseline`, `union_distinct_baseline`
- focused 10M-row scale: `scale10m_*` datasets, generated only after a dry-run storage check.

The pasted generic benchmark request mentions indexed row-store queries, CPU utilization, memory utilization, explicit nested-loop/hash/merge join algorithm comparison, and 10M rows for every operator. In this repository, those are either not DataFusion/Parquet concepts or not collected by the current runner. The final HTML states this clearly instead of showing invented data.
