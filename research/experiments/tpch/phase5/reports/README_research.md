# Phase 5 — Deliverables

**Status:** Complete (2026-07-06)
**Phase goal:** comprehensive exploratory analysis of the benchmark dataset.

> **Read this first** if you only have time for one chunk of the deliverable folder.
> This README is the index; the substantive material is in the 14 other files.

## Headline (one paragraph)

Phase 5 confirms three things from Phase 4's hypotheses and adds one new finding:

1. **Repartition is the dominant non-Read feature for join-heavy queries** — Pearson r=0.80 with wall, +267% drift on Q9 SF20 outliers, b=1.17 in the power-law fit. **The mentor 3-term model under-fits Q3/Q9/Q18; Phase 6 needs ≥ 4 coefficients.**
2. **Phase 4 had a hidden bug** (`sed` regex in `run_benchmark_matrix.sh` silently failed warmup-renaming); Phase 5.1b fixed it via `retag_warmups.py`.
3. **The dataset is reliable**: 0 data-corruption issues; max CV 0.22; 23 outliers all explained by Repartition/aggregate/Decode drift on join-heavy cells.
4. **Q6 scales perfectly linearly** (b=1.001) — a useful sanity check for Phase 6 (if it doesn't fit Q6 ±5%, the regression itself is broken).

## Files in this folder

- `correlation-analysis.md`
- `data-quality.md`
- `exploration_guide.md`
- `feature-engineering.md`
- `figures.md`
- `lessons-learned.md`
- `operator-contribution.md`
- `phase5-completion-report.md`
- `phase6-recommendations.md`
- `q9-sf20-deepdive.md`
- `remaining-risks.md`
- `research-observations.md`
- `scaling-analysis.md`
- `statistical-summary.md`
- `variability-analysis.md`

## Reading order

1. `phase5-completion-report.md` — 1-page summary, this is what the mentor reads first.
2. `data-quality.md` — what the dataset *is* (and *isn't*).
3. `statistical-summary.md` — per-cell CV / skew / kurtosis / outliers.
4. `scaling-analysis.md` — wall time vs SF per query.
5. `operator-contribution.md` — which phases dominate which queries.
6. `variability-analysis.md` + `q9-sf20-deepdive.md` — why Q9 SF20 has CV=0.22.
7. `correlation-analysis.md` — Pearson r between wall and phases; multicollinearity flags.
8. `feature-engineering.md` — what to keep / drop / collapse.
9. `research-observations.md` — 10 observations with [what/why/evidence/confidence/follow-up] template.
10. `phase6-recommendations.md` — concrete recipe for Phase 6.
11. `lessons-learned.md` and `remaining-risks.md` — quality assurance, what was surprising, what to watch.
12. `exploration_guide.md` — one-page "if you have 5 minutes" reading order.

## Where the data lives

| Tier | Path |
|---|---|
| Phase 4 raw run dirs | `Level2/research/experiments/tpch/results/Q*_sf*_run_*/` |
| Phase 4 clean/validated | `Level2/research/experiments/tpch/results/clean + validated/` |
| Phase 5 working files | `Level2/research/analysis/edna/figures + tables + reports/` |
| Phase 5 scripts | `Level2/research/analysis/edna/code/01_*.py` through `10_*.py` |
| Phase 5 deliverable mirror | `Level2/research/experiments/tpch/phase5/figures + tables + reports/` |

## No benchmark regeneration

Phase 4's data was *not* regenerated during Phase 5. The Phase 4.1b retag of 61 warmup directories is a *file rename*, not a re-execution; it moves pre-existing data without re-running `tpch-run`. This satisfies the user's explicit directive ("Do not regenerate benchmarks unless validation determines the dataset is incomplete or unreliable").
