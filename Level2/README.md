# Level 2 — Weeks 1–7 (Phases 0–6)

Phases 0–6 complete: literature + TPC-H datasets + DataFusion metrics study + instrumented harness + 300-run benchmark matrix + EDA + observations + cost model + end-of-roadmap study kit.

**Current phase:** 6 complete (cost model A_3term_mentor; LOOQ log-R² = 0.989, MAPE 9.9 %; Q1 holdout MAPE 6.6 %; 20 mentor deliverables). **Next:** Phase 7 — validation (Q1 + Q9 holdout, sample-weighted fit, mixed-effects baseline). See [`tracker/progress-tracker.md`](tracker/progress-tracker.md) and [`roadmap/datafusion-cost-model-research-roadmap.md`](roadmap/datafusion-cost-model-research-roadmap.md) for granular status.

**Phase-5 head-line (carry into Phase 6):** the **RepartitionExec** phase dominates join-heavy queries (Q3/Q9/Q18), Pearson r = 0.80 with wall-time; the **mentor 3-term model** `Runtime = Read + Processing + Write` under-fits these cells by 10–17 %. Phase 6 must include a Repartition coefficient (4-term form). Read the full Phase-6 recipe in [`deliverables/phase5/phase6-recommendations.md`](deliverables/phase5/phase6-recommendations.md) **before starting**.

## Planning docs

| File | Purpose |
|------|---------|
| [`meeting-notes/2026-07-datafusion-cost-model-experiment-review.md`](meeting-notes/2026-07-datafusion-cost-model-experiment-review.md) | Week 2 mentor meeting minutes |
| [`roadmap/datafusion-cost-model-research-roadmap.md`](roadmap/datafusion-cost-model-research-roadmap.md) | 10-week research roadmap (per-phase status) |
| [`tracker/progress-tracker.md`](tracker/progress-tracker.md) | **Main tracker** — check off every step/sub-step |
| [`deliverables/README.md`](deliverables/README.md) | Mentor-facing phase outputs |
| [`research/README.md`](research/README.md) | **Research archive** — literature, experiments, logs, deep notes |
| [`research/logs/overall_progress.md`](research/logs/overall_progress.md) | **Session entry** — current phase, blockers, next task |
| **`Level2/deliverables/study-kit/`** | **End-of-roadmap consolidated review** (98 files) — start with `key_knowledge_summary.md` |
| **`Level2/MASTER-STUDY-GUIDE.md`** | **Master canonical study guide** (≈ 1600 lines, 20 §-sections) — stand-alone read for everything Phases 0–5 |
| **`Level2/HANDOFF.md`** | Handoff for the next coding session |

## Layout

Add new code, docs, and experiments here. Do not modify Level 1 deliverables unless backporting a fix.

```
Level2/
├── README.md          (this file)
├── research/          (deep archive — source of truth for findings)
│   ├── literature/    tpch/  datafusion/  experiments/  models/
│   ├── docs/          decisions, assumptions, weekly notes
│   ├── automation/    repro scripts
│   └── logs/          overall_progress.md, research_log.md, …
├── roadmap/           10-week plan
├── tracker/           checkbox progress
├── deliverables/      mentor demo artifacts (phase0/ … phase10/)
├── meeting-notes/
└── datafusion-demo/   (only if Level 2 needs a forked runner)
```

Agent rules: `.cursor/rules/research-*.mdc`

## Level 1 reference

| Artifact | Path |
|----------|------|
| Exec brief PDF | `Level1/docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf` |
| Full analysis PDF | `Level1/docs/output/pdf/Odyssey DataFusion Benchmark Analysis.pdf` |
| Keynote PDF | `Level1/docs/output/pdf/Odyssey DataFusion Keynote.pdf` |
| Training CSV | `Level1/docs/output/reports/cost_model_training_dataset.csv` |
| Coefficients | `Level1/docs/output/reports/planner_coefficients_v1.json` |
