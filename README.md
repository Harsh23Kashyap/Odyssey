# Odyssey

Interactive learner and notes for the Odyssey serverless query processing paper (University of Edinburgh).

## Layout

```
docs/
├── source/     Paper PDF + extracted text
│   └── meeting-notes/  Cleaned research meeting transcripts
├── build/      Python build pipeline
├── output/     Generated artifacts
│   ├── html/   HTML learner and explainers
│   └── reports/ Markdown reports
├── tasks/      Research checklists and next-step trackers
└── archive/    Discarded exports (not used by build)
```

## Open the learner

`docs/output/html/ui-docs-odyssey-learner.html`

Includes a **DataFusion prep** section for meeting prep.

## Shareable benchmark dashboard

`docs/output/html/odyssey-datafusion-final-benchmark-dashboard.html`

This is the final team-facing DataFusion benchmark dashboard. It includes local-run scope, row-scale growth curves, log-scale runtime, throughput, heatmaps, union and join comparisons, aggregation cost, R2 trend analysis, MLOps model gates, 10M-row focused measurements, caveats, and next experiments.

## DataFusion Research Direction

`docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md` captures the current plan: benchmark Apache DataFusion operators over Parquet/Arrow data, build a simple execution cost model, then plug that model into Odyssey's serverless planner.

Use `docs/tasks/odyssey-datafusion-cost-model-tasks.md` as the tickable task list for that work.

## Synthetic Benchmark Data

Dataset combinations live in `datafusion-demo/benchmarks/datasets_manifest.yaml`. Generated Parquet files are written to `datafusion-demo/data/generated/` and ignored by git.

```bash
# Small smoke set, safe default
python3.11 datafusion-demo/scripts/generate_benchmark_data.py --preset smoke --max-bytes 10GB

# Preview all small datasets without writing files
python3.11 datafusion-demo/scripts/generate_benchmark_data.py --preset all-small --dry-run

# Generate one named dataset
python3.11 datafusion-demo/scripts/generate_benchmark_data.py --only medium_filter_mixed_100k --max-bytes 10GB
```

## DataFusion Benchmark Runner

The local benchmark runner lives in `datafusion-demo/src/bin/benchmark_runner.rs`. Its query matrix is `datafusion-demo/benchmarks/benchmark_queries.json`, and usage commands are in `datafusion-demo/benchmarks/RUNBOOK.md`.

```bash
cd datafusion-demo
cargo run --bin benchmark_runner -- --dataset-preset smoke --phase 1,2,3,4 --warmups 1 --iterations 3
```

Results are written to timestamped folders under tiered subfolders like `datafusion-demo/benchmarks/results/medium/` and `datafusion-demo/benchmarks/results/large/` with aggregate CSV/JSONL, per-iteration CSV, exclusion/failure logs, run summaries, and saved `EXPLAIN` plans.

## Rebuild

```bash
cd docs/build && python3.13 build_odyssey_learner.py

python3.11 docs/build/build_datafusion_final_dashboard.py
```
