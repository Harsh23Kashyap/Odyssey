# Level 2 — Week 2+

Week 1 meeting complete. Level 1 holds the frozen local benchmark pack, cost model v1, and shareable decks.

## Planning docs

| File | Purpose |
|------|---------|
| [`meeting-notes/2026-07-datafusion-cost-model-experiment-review.md`](meeting-notes/2026-07-datafusion-cost-model-experiment-review.md) | Week 2 mentor meeting minutes |
| [`roadmap/datafusion-cost-model-research-roadmap.md`](roadmap/datafusion-cost-model-research-roadmap.md) | 10-week research roadmap |
| [`tracker/progress-tracker.md`](tracker/progress-tracker.md) | **Main tracker** — check off every step/sub-step |
| [`deliverables/README.md`](deliverables/README.md) | Where phase outputs will be saved |

**No Phase 0 work started yet** — tracker is ready; pick tasks when you are.

- Regenerate full Parquet scale after `cargo clean` / data wipe
- Object-store / MinIO benchmark campaigns (see `Level1/datafusion-demo/benchmarks/RUNBOOK.md`)
- Close sort@10M tail miss in the cost model
- Odyssey planner integration path for `planner_coefficients_v1.json`

## Layout

Add new code, docs, and experiments here. Do not modify Level 1 deliverables unless backporting a fix.

```
Level2/
├── README.md          (this file)
├── HANDOFF.md         (optional — agent continuation notes)
├── docs/              (new briefs and reports)
└── datafusion-demo/   (only if Level 2 needs a forked runner)
```

## Level 1 reference

| Artifact | Path |
|----------|------|
| Exec brief PDF | `Level1/docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf` |
| Full analysis PDF | `Level1/docs/output/pdf/Odyssey DataFusion Benchmark Analysis.pdf` |
| Keynote PDF | `Level1/docs/output/pdf/Odyssey DataFusion Keynote.pdf` |
| Training CSV | `Level1/docs/output/reports/cost_model_training_dataset.csv` |
| Coefficients | `Level1/docs/output/reports/planner_coefficients_v1.json` |
