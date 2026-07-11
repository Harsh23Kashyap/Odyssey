# Phase 5 — Exploration Guide

A single annotated "script" showing the order in which a Phase-5 analyst
should run the 10 scripts. Run from `Level2/`:

```bash
# 1. Validate the dataset is complete and reliable.
python3.11 Level2/research/analysis/edna/code/01_data_quality.py
#   Reads:    Level2/research/experiments/tpch/results/{clean,validated,_logs,Q*_sf*_run_*}
#   Writes:   Level2/research/analysis/edna/{reports,tables}/data_quality.{md,csv}

# 2. Compute descriptive statistics per cell.
python3.11 Level2/research/analysis/edna/code/02_statistical_summary.py
python3.11 Level2/research/analysis/edna/code/02b_statistical_report.py

# 3. Fit linear / power-law / polynomial scaling curves.
python3.11 Level2/research/analysis/edna/code/03_scaling_analysis.py

# 4. Per-(cell, phase) percentage-of-wall.
python3.11 Level2/research/analysis/edna/code/04_operator_contribution.py

# 5. Variability analysis + Q9 SF20 outlier deep-dive.
python3.11 Level2/research/analysis/edna/code/05_variability_and_q9_sf20.py

# 6. Correlation analysis (wall vs phase; feature-feature).
python3.11 Level2/research/analysis/edna/code/06_correlation_analysis.py

# 7. Feature engineering recommendations.
python3.11 Level2/research/analysis/edna/code/07_feature_engineering.py

# 8. Visualisations (6 PNGs).
python3.11 Level2/research/analysis/edna/code/08_visualizations.py

# 9. Research observations document.
python3.11 Level2/research/analysis/edna/code/09_research_observations.py

# 10. Phase 6 modelling hand-off.
python3.11 Level2/research/analysis/edna/code/10_phase6_recommendations.py
```

## What's where

| Output type | Where it lives |
|---|---|
| Markdown reports | `Level2/research/analysis/edna/reports/*.md` |
| CSV/JSON tables | `Level2/research/analysis/edna/tables/*.csv` |
| PNG figures | `Level2/research/analysis/edna/figures/*.png` |
| Deliverable copies | `Level2/deliverables/phase5/*.md` + `Level2/research/experiments/tpch/phase5/{figures,tables,reports}/` |

## Reading order for a single Phase 5 point

If you want to understand a single observation:
1. **"Show me scaling."** → run script 03 → open `scaling_fits.csv` + `scaling_analysis.md` + `fig01_scaling.png`.
2. **"Why does Q9 SF20 have a CV of 0.22?"** → script 05 → open `q9_sf20_outlier_diff.csv` + `q9_sf20_deepdive.md` + `fig05_q9_sf20_outlier_drift.png`.
3. **"What features should Phase 6 use?"** → open `feature_engineering.md` + `feature_recommendations.csv`. Cross-reference `correlation_analysis.md` for the multicollinearity flags.

## Reproduction notes

- All Phase 5 scripts are Python 3.11 + numpy/pandas/matplotlib. (Python 3.14 has a broken pip on this machine; we standardized on 3.11.)
- Phase 5 makes no API calls or LLM requests — purely deterministic from the Phase 4 dataset.
- Re-running all 10 scripts takes ~30 s on the full 30-cell matrix.
