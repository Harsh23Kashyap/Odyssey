# Table 7. Phase 7 statistical evaluation (corrected)

Source: `research/models/validation/tables/03_metrics_overall.csv` (corrected 2026-07-11 from prior 386.8% MAPE bug).

| Metric | Value | Units | Interpretation |
|---|---:|---|---|
| R² (log space) | 0.9976 | variance explained | How much of the log-wall variance the model explains. ≥ 0.95 = excellent; 0.90 = good; < 0.80 = poor. |
| Adjusted R² | 0.9975 | variance explained (penalised) | Honest R² for a 2-parameter model fit on 30 cells. |
| RMSE (log space) | 0.0652 | log₁p(ns) units | Log-space RMSE; ≈ 0.05 = 5% multiplicative error typical. |
| MAE (log space) | 0.0544 | log₁p(ns) units | Robust log-space error; < 0.10 = good. |
| RMSE (raw ns) | 204051453.6360 | nanoseconds | Wall-time-space error; reported for an end-user audience. |
| MAE (raw ns) | 126436271.3678 | nanoseconds | Robust mean wall error. |
| MAPE (%) | 5.5016 | percent | End-user-friendly error. < 10% = good; < 5% = excellent; < 20% = acceptable. |
| Median |err| (%) | 4.5504 | percent | Robust to outliers; < 10% = good. |
| Max |err| (%) | 12.8633 | percent | Worst-case cell. Tells you the cell that drives design improvements. |
| Residual variance (log space) | 0.0044 | log₁p(ns)² | Smaller = more consistent predictions. SD = sqrt(var) is the typical multiplicative spread. |
| 90% PI coverage (empirical) | 0.9000 | fraction | Target ≥ 0.90; smaller means the residual distribution has heavier tails than Gaussian. |
