# Level 2 — Odyssey DataFusion Cost Model

Phases 0–7 complete: literature + TPC-H datasets + DataFusion metrics study + instrumented harness + 300-run benchmark matrix + EDA + cost model + 7-experiment validation package. **Phase 8 (publication) in progress**; paper, figures, tables, equations, presentations, and Q&A bank are ready for advisor review.

**Current state:** Phase 7 (validation) is complete (2026-07-11). Phase 8 is the publication / thesis phase. The next coding task after publication is **Phase 8+ (per-query coefficients, triggered by Phase 7.10's finding that per-query R² > global R²)**.

**Verified primary model (Model A_3term_mentor):**
- $\beta_0 = -1.5085$ (95% CI [−1.91, −1.07])
- $\beta_{\text{read}} = 0.6393$ (95% CI [0.61, 0.67])
- $\beta_{\text{proc}} = 0.3632$ (95% CI [0.34, 0.39])
- 5-fold LOOQ log-R² = **0.9919 ± 0.0065**
- MAPE = **9.01% ± 5.61%**
- Q1 holdout MAPE = 5.32%, Q9 holdout log-R² = 0.9997 (PASS roadmap criterion ≥ 0.85)
- All 4 Phase 7 roadmap acceptance criteria pass

**The Phase 7 finding that changes Phase 8:** per-query 1-feature log-log models achieve mean R² = **0.9998** > global 2-feature R² = 0.9976. **The 4-term Repartition model is superseded**; the right next model is per-query coefficients (or mixed-effects, which achieves σ²_random = 0.0038 with LRT p < 0.0001).

## Planning docs

| File | Purpose |
|------|---------|
| [`MASTER-STUDY-GUIDE.md`](MASTER-STUDY-GUIDE.md) | **Master canonical study guide** (1,681 lines, 24 §-sections + new §17 Phase 7 Validation). Start here. |
| [`HANDOFF.md`](HANDOFF.md) | Post-Phase-7 handoff (next session pointer). |
| [`PROJECT_STATE.md`](PROJECT_STATE.md) | **Single-screen "where we are" document.** |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed when (per session). |
| [`RESEARCH_JOURNAL.md`](RESEARCH_JOURNAL.md) | Narrative log of the research journey. |
| [`meeting-notes/2026-07-datafusion-cost-model-experiment-review.md`](meeting-notes/2026-07-datafusion-cost-model-experiment-review.md) | Mentor meeting minutes |
| [`roadmap/datafusion-cost-model-research-roadmap.md`](roadmap/datafusion-cost-model-research-roadmap.md) | 10-week research roadmap (per-phase status) |
| [`tracker/progress-tracker.md`](tracker/progress-tracker.md) | **Main tracker** — check off every step/sub-step |
| [`tracker/progress-tracker-audit.md`](tracker/progress-tracker-audit.md) | 2026-07-11 audit of every `[x]` claim against the actual repo state |
| [`research/paper/paper.md`](research/paper/paper.md) | **Phase 8 research paper** (working draft) |
| [`research/paper/equations.md`](research/paper/equations.md) | Full notation, variable definitions, modelling assumptions |
| [`research/paper/figures/`](research/paper/figures/) | 12 publication figures @ 300 dpi (PNG + PDF) |
| [`research/paper/tables/`](research/paper/tables/) | 10 publication tables (CSV + Markdown + LaTeX where applicable) |
| [`research/paper/qa_bank.md`](research/paper/qa_bank.md) | 30+ Q&As across 5 categories (advisor / reviewer / conference / thesis / interview) |
| [`research/paper/exec-1page.md`](research/paper/exec-1page.md) | 1-page executive summary |
| [`research/paper/exec-2page.md`](research/paper/exec-2page.md) | 2-page technical summary |
| [`research/paper/exec-5page.md`](research/paper/exec-5page.md) | 5-page research summary |
| [`research/presentation/`](research/presentation/) | 4 presentation decks (advisor, thesis, conference, elevator pitch) |
| [`research/models/regression/REPRODUCIBILITY.md`](research/models/regression/REPRODUCIBILITY.md) | How to re-run every Phase 6 script |
| [`research/models/validation/PHASE7_PLAN.md`](research/models/validation/PHASE7_PLAN.md) | The plan-mode output for Phase 7 |
| [`research/models/validation/REPORTS_NOTE.md`](research/models/validation/REPORTS_NOTE.md) | Where to find each Phase 7 report |

## Layout

```
Level2/
├── README.md          (this file)
├── PROJECT_STATE.md   (single-screen status)
├── CHANGELOG.md       (per-session change log)
├── RESEARCH_JOURNAL.md (narrative log)
├── MASTER-STUDY-GUIDE.md (1,681 lines; canonical study aid)
├── HANDOFF.md         (post-Phase-7 handoff)
├── research/
│   ├── literature/    tpch/  datafusion/  experiments/  models/
│   ├── docs/          decisions, assumptions, weekly notes
│   ├── automation/    repro scripts
│   ├── logs/          overall_progress.md, research_log.md, …
│   ├── models/
│   │   ├── regression/  (Phase 6: build_dataset, 01..10_*.py, train, infer)
│   │   └── validation/  (Phase 7: predict.py, 01..11_*.py, 6 reports, 21 tables, 7 figures)
│   └── paper/         (Phase 8: paper.md, equations.md, 12 figures, 10 tables, Q&A, exec summaries)
├── roadmap/           10-week plan
├── tracker/           checkbox progress + audit
├── deliverables/      mentor demo artifacts (phase0/ … phase10/)
├── meeting-notes/
├── presentation/      (Phase 8: 4 deck files)
├── tpch-benchmark/    Rust harness (source: see audit; package empty, instrument logic recovered in research/models/validation/code/)
└── vendor/            Pinned DataFusion 50.3.0 source (gitignored)
```

## Reproducibility

```bash
# Phase 6: cost model
python3.11 research/models/regression/code/build_dataset.py
python3.11 research/models/regression/code/01_baseline_3term.py

# Phase 7: 7-experiment validation
for i in 01 02 03 04 05 06 07 08 09 10 11; do
  python3.11 research/models/validation/code/${i}_*.py
done

# Phase 8: publication artifacts
python3.11 research/paper/code/gen_figures.py   # 12 figures @ 300 dpi
python3.11 research/paper/code/gen_tables.py    # 10 tables (CSV + MD + LaTeX)
```

## Level 1 reference

| Artifact | Path |
|----------|------|
| Exec brief PDF | `Level1/docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf` |
| Full analysis PDF | `Level1/docs/output/pdf/Odyssey DataFusion Benchmark Analysis.pdf` |
| Keynote PDF | `Level1/docs/output/pdf/Odyssey DataFusion Keynote.pdf` |
| Training CSV | `Level1/docs/output/reports/cost_model_training_dataset.csv` |
| Coefficients | `Level1/docs/output/reports/planner_coefficients_v1.json` |
