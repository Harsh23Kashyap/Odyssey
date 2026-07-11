# Phase 8 — Research Paper, Thesis & Publication Preparation

> Plan v1 — 2026-07-11
> Authoritative inputs: the verified primary model (β₀=−1.5085, β_read=0.6393, β_proc=0.3632; LOOQ log-R²=0.9919, MAPE=9.01%; Q1 holdout MAPE=5.32%; Q9 holdout log-R²=0.9997; per-query baseline R²=0.9998), the 11 Phase 7 validation scripts, the 6 reports + 21 tables + 7 figures, the regenerated MASTER-STUDY-GUIDE.md (1,681 lines), the progress-tracker audit.
> Subphases: 8.1 → 8.6 (paper → figures → tables → docs → presentations → Q&A/summaries).

## Subphase map

The user's request lists 11 deliverables. I'll execute them in 6 subphases, ordered so each one builds on the last:

| # | Subphase | What | Deliverables | Effort |
|---|---|---|---|---|
| 8.1 | **Research paper** | Write the thesis-ready paper (8,000-12,000 words) | `research/paper/paper.md` (complete paper) | 2-3 hr |
| 8.2 | **Figures** | Generate 10-12 publication-quality figures (300 dpi PNG + PDF) | `research/paper/figures/fig01..fig12.*` | 1-2 hr |
| 8.3 | **Tables** | Generate 8-10 publication tables (CSV + LaTeX + Markdown) | `research/paper/tables/tbl01..tbl10.*` | 1-2 hr |
| 8.4 | **Equations + repo docs** | Final cost equation doc, README.md, PROJECT_STATE.md, CHANGELOG.md, RESEARCH_JOURNAL.md | 5 doc files | 1-2 hr |
| 8.5 | **Presentations** | Advisor talk (15min), thesis defense (30min), conference talk (15min), elevator pitch (2min) | 4 markdown decks with speaker notes | 1-2 hr |
| 8.6 | **Question bank + exec summaries + commit/push** | 30+ Q&As across 5 categories, 3 summary lengths, commit + push | `research/paper/qa_bank.md`, 3 summary docs, final commit | 1-2 hr |

**Total effort:** 7-13 hours. Each subphase is independently shippable.

## Subphase 8.1 — Research paper

**Path:** `Level2/research/paper/paper.md`

**Sections (in this order):**
1. **Title** — "A Lightweight Analytical Cost Model for Apache DataFusion on TPC-H: Phase 6-7 Validation"
2. **Abstract** — 200 words; problem, method, headline results, contribution
3. **Introduction** — 1 page; the gap (DataFusion has no built-in cost model; planners need it)
4. **Motivation** — 1 page; why this matters for Odyssey / serverless query planning
5. **Problem statement** — 0.5 page; "given operator-level timings from an instrumented TPC-H run, predict wall-time for unseen cells"
6. **Related work** — 1.5 pages; OREC stack, Odyssey, Level 1 ridge, Ditto, Staringer, Astra
7. **Background** — 1.5 pages; Arrow, Parquet, DataFusion execution model, TPC-H, regression in log space
8. **Apache DataFusion overview** — 1 page; logical plan → physical plan → RecordBatches, key operators
9. **TPC-H benchmark** — 1 page; schema, the 5 representative queries, scale factors
10. **Methodology** — 1.5 pages; 8-stage pipeline (run → instrument → extract → model → validate)
11. **Instrumentation** — 1.5 pages; harness-side vs fork, 21-column CSV schema, MetricsSet walk
12. **Experimental setup** — 1 page; 5 queries × 6 SFs × 10 reps, hardware, DataFusion 50.3.0
13. **Dataset generation** — 0.5 page; tpchgen-cli 3.0.0, ~19 GB Snappy Parquet
14. **Benchmark matrix** — 0.5 page; the 30-cell grid, 596 per-run CSVs
15. **Cost model** — 2 pages; the 3-term mentor form, OLS, multicollinearity, coefficients
16. **Validation** — 2.5 pages; LOCO/LOOQ/LOSFO, Q1+Q9 holdouts, sample-weighted, mixed-effects, per-query baseline, bootstrap CIs
17. **Results** — 2 pages; the headline numbers, per-query / per-SF, worst cells
18. **Discussion** — 1.5 pages; what the model gets right, where it fails, why 3-term beats 4-term
19. **Threats to validity** — 1 page; internal / external / construct / conclusion
20. **Limitations** — 0.5 page; 30 cells, Snappy-only, single-thread, Apple Silicon
21. **Future work** — 0.5 page; Phase 8 (per-query), Phase 9 (ZSTD/GZIP, fork)
22. **Conclusion** — 0.5 page
23. **References** — 15-25 entries (Odyssey paper, Boncz 2013, TPC-H spec, DataFusion docs, etc.)

**Style:** plain prose, paragraph-heavy, math where needed, embedded figures + tables (referenced by file path; the actual figure/table files are in 8.2 / 8.3). No code blocks except for the cost equation.

**Total length target:** 8,000-12,000 words (typical for a workshop paper / thesis chapter).

**Sources of truth for every claim:**
- Coefficients: `research/models/regression/tables/01_baseline_3term_coefficients.json`
- LOOQ CV: `research/models/regression/tables/01_baseline_3term_cv.csv`
- Per-cell residuals: `research/models/regression/tables/01_baseline_3term_residuals.csv`
- Phase 7 holdouts: `research/models/validation/tables/07_holdout_results.csv`
- Sample-weighted: `research/models/validation/tables/08_sample_weighted.csv`
- Mixed-effects: `research/models/validation/tables/09_mixed_effects.csv`
- Per-query baseline: `research/models/validation/tables/10_per_query_baseline.csv`
- Bootstrap CIs: `research/models/validation/tables/11_bootstrap_coefficients.csv`
- Master study guide: `Level2/MASTER-STUDY-GUIDE.md` (1,681 lines)
- Phase 7 plan: `research/models/validation/PHASE7_PLAN.md`

## Subphase 8.2 — Publication figures

**Path:** `Level2/research/paper/figures/`

10-12 figures at 300 dpi, both PNG and PDF (vector). All generated from real data, no placeholders:

| # | Figure | Source data | Caption |
|---|---|---|---|
| fig01 | DataFusion execution pipeline | (diagram) | Logical plan → physical plan → operators → RecordBatches |
| fig02 | Instrumentation architecture | (diagram) | Harness-side timer + MetricsSet walk, 21-column CSV schema |
| fig03 | TPC-H schema | (diagram) | 8 tables, FK relationships, representative query → operators |
| fig04 | Benchmark matrix heatmap | `04_query_sf_heatmap.png` (existing) | 5 queries × 6 SFs, color = MAPE |
| fig05 | Wall time vs scale factor (per query) | new (re-render from modeling_dataset.csv) | log-log, all 5 queries, 6 SFs each |
| fig06 | Operator contribution (per query) | new (re-render from per-operator medians) | stacked bar / heatmap of phase % of wall |
| fig07 | Predicted vs actual (log-log) | `02_predicted_vs_actual.png` (existing, re-render at 300dpi) | 30 cells, y=x diagonal, Q9 SF20 highlighted |
| fig08 | Residual distribution | new (re-render) | histogram of log-residuals, normal overlay |
| fig09 | Residuals vs scale factor | new | colored by query, regression line for SF-drift test |
| fig10 | Per-query 1-feature R² (the Phase 8 trigger) | new | bar chart: 5 per-query R² vs global R² |
| fig11 | Bootstrap coefficient distributions | new (1000 resamples) | histogram of β₀ / β_read / β_proc, 95% CI bands |
| fig12 | Mixed-effects random intercepts per query | new | forest plot of per-query random effects ± SE |

**Style:** consistent colour palette, 300 dpi, captions in `figures/CAPTIONS.md`, both PNG (raster for slides) and PDF (vector for paper).

## Subphase 8.3 — Publication tables

**Path:** `Level2/research/paper/tables/`

8-10 tables in CSV (data) + Markdown (formatted) + LaTeX (paper-ready):

| # | Table | Source |
|---|---|---|
| tbl01 | Benchmark configuration | `research/automation/benchmarking/benchmark-config.yaml` |
| tbl02 | Hardware configuration | `research/automation/benchmarking/system-config.md` |
| tbl03 | Dataset summary (per-SF row counts) | compute from per-SF Parquet (already documented) |
| tbl04 | Per-query operator coverage (5 representative queries) | `MASTER-STUDY-GUIDE.md §5.4` |
| tbl05 | Regression coefficients (with bootstrap CIs) | `11_bootstrap_coefficients.csv` |
| tbl06 | LOOQ CV per-fold | `01_baseline_3term_cv.csv` |
| tbl07 | Phase 7 metrics summary (R², MAPE, PI coverage, etc.) | `03_metrics_overall.csv` |
| tbl08 | Phase 7 holdout results (Q1, Q9) | `07_holdout_results.csv` |
| tbl09 | Mixed-effects + per-query baseline + sample-weighted | `09..10..08_*.csv` |
| tbl10 | Threats to validity (publication-style) | synthesized from `13_remaining_risks.md` + Phase 7 |

## Subphase 8.4 — Equations + repo docs

**Equation doc:** `Level2/research/paper/equations.md`
- Final analytical cost equation with full notation
- Variable definitions (every symbol)
- Coefficient interpretations
- Modelling assumptions (log-space OLS, multicollinearity, etc.)

**Repo doc updates (5 files):**
- `Level2/README.md` — rewrite to reflect Phase 0-7 complete, Phase 8 in progress
- `Level2/PROJECT_STATE.md` — NEW, single-screen "where we are" document
- `Level2/CHANGELOG.md` — NEW, what changed when (per session)
- `Level2/RESEARCH_JOURNAL.md` — NEW, narrative log of the research journey
- `Level2/MASTER-STUDY-GUIDE.md` — small update: §25 "Publication artifacts" pointing to `research/paper/`

## Subphase 8.5 — Presentations

**Paths:** `Level2/research/presentation/`

4 markdown decks (slides are markdown because Phase 7 already has 0-byte stubs in many of these paths, and markdown is the cheapest format that works in both slide tools and git):

- `advisor-talk.md` — 15 min, 20-25 slides, for Boris Grot. Heavy on the model + validation, light on the operational story.
- `thesis-defense.md` — 30-45 min, 40-50 slides, full arc. Title → motivation → methodology → results → defense Q&A prep.
- `conference-talk.md` — 15 min, 20 slides, for VLDB/SIGMOD-style venue. Heavy on the **new** finding (per-query > global), light on the operational details.
- `elevator-pitch.md` — 2 min, 5 bullets + 1 figure. For hallway conversations.

Each deck has speaker notes (under each slide as a `<aside>` or italic block). Format: YAML front matter (title, audience, duration) + numbered slides + notes.

## Subphase 8.6 — Q&A + exec summaries + commit/push

**Q&A bank:** `Level2/research/paper/qa_bank.md`
- 30+ questions across 5 categories:
  - **Advisor questions** (10): the technical questions Boris would ask
  - **Reviewer questions** (10): the questions a conference reviewer would ask
  - **Conference Q&A** (5): the questions an audience member would ask after a 15-min talk
  - **Thesis defense questions** (5): the questions a thesis committee would ask
  - **Interview questions** (5): the questions a job-interview panel would ask about this work
- Each Q has: the question, a 2-3 sentence model answer, the source-of-truth citation

**Executive summaries (3 docs):**
- `Level2/research/paper/exec-1page.md` — 1 page, the headline + 5 numbers
- `Level2/research/paper/exec-2page.md` — 2 pages, the headline + the new finding + roadmap
- `Level2/research/paper/exec-5page.md` — 5 pages, the headline + the new finding + the methodology + the validation + future work

**Final commit + push:** one commit with all Phase 8 artifacts, push to `main`.

## Out of scope (explicit)

Per the plan-mode intent (plan-then-execute), the following are explicitly NOT in Phase 8:
- **No new TPC-H runs** — Phase 8 uses existing data
- **No new model fitting** — Phase 8 documents what Phase 6/7 already produced
- **No PDF rendering of the paper** — markdown source only; PDF rendering is a future step (the master guide §17 points to it but the actual LaTeX/HTML conversion is a 1-day task best left for the advisor's format preference)
- **No GitHub Pages / website deployment** — the deliverables are repo artifacts
- **No submission to a venue** — that's the student's call after the advisor reviews the draft

## Critical files / sources of truth

- Coefficients: `Level2/research/models/regression/tables/01_baseline_3term_coefficients.json`
- LOOQ: `Level2/research/models/regression/tables/01_baseline_3term_cv.csv`
- Residuals: `Level2/research/models/regression/tables/01_baseline_3term_residuals.csv`
- Phase 7 holdouts: `Level2/research/models/validation/tables/07_holdout_results.csv`
- Sample-weighted: `Level2/research/models/validation/tables/08_sample_weighted.csv`
- Mixed-effects: `Level2/research/models/validation/tables/09_mixed_effects.csv`
- Per-query baseline: `Level2/research/models/validation/tables/10_per_query_baseline.csv`
- Bootstrap: `Level2/research/models/validation/tables/11_bootstrap_coefficients.csv`
- Phase 7 plan: `Level2/research/models/validation/PHASE7_PLAN.md`
- Master guide: `Level2/MASTER-STUDY-GUIDE.md` (1,681 lines, 24 §-sections)
- Tracker: `Level2/tracker/progress-tracker.md` (and `progress-tracker-audit.md`)
- Phase 7 audit: `Level2/tracker/progress-tracker-audit.md`
- Roadmap: `Level2/roadmap/datafusion-cost-model-research-roadmap.md`
- HANDOFF: `Level2/HANDOFF.md` (just written, post-Phase-7)
- Mentor meeting: `Level2/meeting-notes/2026-07-datafusion-cost-model-experiment-review.md`

## Acceptance bar

Before declaring Phase 8 done:
- [ ] `research/paper/paper.md` exists and is 8,000-12,000 words
- [ ] 10-12 figures at 300 dpi exist in `research/paper/figures/`
- [ ] 8-10 tables exist in `research/paper/tables/` (CSV + Markdown + LaTeX)
- [ ] `equations.md` is complete with full notation
- [ ] 4 presentations exist in `research/presentation/`
- [ ] `qa_bank.md` has 30+ Q&As
- [ ] 3 executive summaries exist
- [ ] `README.md`, `PROJECT_STATE.md`, `CHANGELOG.md`, `RESEARCH_JOURNAL.md` all updated
- [ ] All deliverables cross-checked against the verified numbers in the JSON
- [ ] One final commit + push to `main`
- [ ] Updated `HANDOFF.md` for Phase 9

---

*Plan complete. Executing subphases 8.1 → 8.6 sequentially.*
