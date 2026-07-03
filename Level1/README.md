# Odyssey — Level 1 (Week 1 complete)

> **Status:** Meeting week 1 done. This directory is the frozen local-benchmark and cost-model v1 pack. New work lives in [`../Level2/`](../Level2/).

Interactive learner and notes for the Odyssey serverless query processing paper (University of Edinburgh).

## Layout

```
docs/
├── source/     Paper PDF + meeting transcripts
├── build/      Python build pipeline (see docs/build/README.md)
│   ├── cost_model/
│   ├── dashboard/
│   ├── keynote/
│   ├── learner/
│   └── meeting_prep/
├── output/     Generated artifacts
│   ├── html/
│   │   ├── dashboards/  dashboard_v2 + dashboard_exec
│   │   ├── decks/       Keynote + meeting prep
│   │   └── learners/    Odyssey paper learner
│   ├── pdf/    Shareable PDF exports
│   └── reports/ Markdown, CSV, JSON, SVG
└── tasks/      Research checklists and next-step trackers
```

## Open the learner

`docs/output/html/learners/ui-docs-odyssey-learner.html`

Includes a **DataFusion prep** section for meeting prep.

## Shareable benchmark dashboards

- Full analysis: `docs/output/html/dashboards/dashboard_v2.html` (38-page PDF source)
- Executive brief: `docs/output/html/dashboards/dashboard_exec.html` (7-page PDF source)

`dashboard_v2.html` includes local-run scope, row-scale growth curves, log-scale runtime, throughput, heatmaps, union and join comparisons, aggregation cost, R² trend analysis, MLOps model gates, 10M-row focused measurements, caveats, and next experiments.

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
cd docs/build/learner && python3.13 build_odyssey_learner.py

python3 docs/build/dashboard/build_dashboard_v2.py
python3 docs/build/dashboard/build_dashboard_exec.py
```
