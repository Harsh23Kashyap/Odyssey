# Phase 5 — Completion Report

**Phase:** 5 — Exploratory Data Analysis & Performance Characterization
**Started:** 2026-07-06
**Completed:** 2026-07-06
**Owner:** Lead Research Engineer
**Dataset consumed:** Phase 4 output (300 timed + 60 warmup runs across 30 cells)

---

## Exit-criteria checklist (mapped to Phase 5 deliverables)

- [x] **Dataset quality verified** — `data_quality.md` PASS verdict; 0 data-corruption issues.
- [x] **Statistical summaries complete** — `statistical_summary.md`; per-cell p5/p95/p99/skew/kurtosis; per-phase across-SF aggregations.
- [x] **Scaling behavior understood** — `scaling_analysis.md`; power-law fit per query; Q9 b=1.173 super-linear confirmed.
- [x] **Operator contributions analyzed** — `operator_contribution.md`; repartition dominant on Q3/Q9/Q18.
- [x] **Correlations computed** — `correlation_analysis.md`; 9×9 feature matrix; |r| ≥ 0.85 multicollinearity flags.
- [x] **Feature recommendations documented** — `feature_engineering.md`; final 13-feature set with rationale per feature.
- [x] **Publication-quality figures generated** — `figures.md` + 6 PNGs at 150 dpi (scaling, contribution, correlation, CV, Q9 SF20 drift, dominant phase).
- [x] **Research observations documented** — `research_observations.md`; 10 observations with [what/why/evidence/confidence/follow-up] template.
- [x] **Phase 6 has sufficient information to begin modeling** — `phase6_recommendations.md`; final feature set; 3 model recipes; quality gate.

---

## Sub-phase status

| Sub-phase | Status | Output |
|---|---|---|
| 5.0 Validation gate | DONE | no re-runs needed |
| 5.1 Data quality | DONE | `data_quality.md` + `data_quality_summary.csv` + `quality_issues.csv` |
| 5.2 Statistical summary | DONE | 4 tables + `statistical_summary.md` |
| 5.3 Scaling analysis | DONE | `scaling_fits.csv` + `scaling_marginal_ratios.csv` + `scaling_analysis.md` |
| 5.4 Operator contribution | DONE | `phase_pct_by_cell.csv` + `dominant_phases.csv` + `operator_contribution.md` |
| 5.5 Variability + Q9 SF20 | DONE | `run_timing_offsets.csv` + `q9_sf20_outlier_diff.csv` + 2 reports |
| 5.6 Correlation analysis | DONE | `correlation_wall_vs_phase.csv` + `correlation_matrix_features.csv` + `multicollinearity_flags.csv` + `correlation_analysis.md` |
| 5.7 Feature engineering | DONE | `feature_recommendations.csv` + `feature_engineering.md` |
| 5.8 Visualization | DONE | 6 PNGs + `figures.md` |
| 5.9 Research observations | DONE | 10-observation markdown |
| 5.10 Phase 6 recommendations | DONE | `phase6_recommendations.md` |

---

## Three tiered deliverables layout (deliverables/phase5/)

1. README.md                                      — this phase's index
2. data-quality.md                                — Objective 1
3. statistical-summary.md                         — Objective 2
4. scaling-analysis.md                            — Objective 3
5. operator-contribution.md                      — Objective 4
6. variability-analysis.md                        — Objective 6
7. q9-sf20-deepdive.md                            — Phase 4-self-discovery artifact
8. correlation-analysis.md                        — Objective 7
9. feature-engineering.md                         — Objective 8
10. research-observations.md                      — Objective 10
11. phase6-recommendations.md                     — Phase 6 hand-off (Objective 14)
12. lessons-learned.md                            — quality assurance
13. remaining-risks.md                            — quality assurance
14. phase5-completion-report.md                   — quality assurance
15. exploration_guide.md                          — single annotated exploration script

Total: 15 files (≥ 12 required).

---

## Headline findings (carry into Phase 6)

1. **Repartition dominates join-heavy queries.** Pearson r=0.80 vs wall globally; +267% drift on Q9 SF20 outliers.
2. **Q9 scales super-linearly.** Power-law b=1.173 — the 3-term mentor model under-fits Q9 at large SF.
3. **Phase 4 had a hidden bug** (sed regex in `run_benchmark_matrix.sh`) — fixed in 5.1b. Recorded as a Phase-4 self-correction.
4. **Filter / Project collapse to `light_proc`** — Pearson r ≈ 0 globally; minor contribution.
5. **`scale_factor` and `lineitem_rows` are perfectly collinear** (r=1.0). Keep one.
6. **Dataset is reliable for regression.** All CVs < 0.30; max 0.22.

---

## Self-review

- ✓ Data quality verified (PASS).
- ✓ Statistical summaries complete.
- ✓ Scaling behavior understood.
- ✓ Operator contributions analyzed.
- ✓ Correlations computed.
- ✓ Feature recommendations documented.
- ✓ Publication-quality figures generated.
- ✓ Research observations documented.
- ✓ Phase 6 has sufficient information to begin modeling.

**Phase 5 is complete.**
