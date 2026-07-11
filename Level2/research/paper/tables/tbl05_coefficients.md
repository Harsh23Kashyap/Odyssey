# Table 5. Cost model A coefficients with bootstrap 95% confidence intervals

Source: `01_baseline_3term_coefficients.json` and `11_bootstrap_coefficients.csv` (n=1000 resamples, seed=42).

| Coefficient | Value | 95% CI low | 95% CI high | P(>0) | Interpretation |
|---|---:|---:|---:|---:|---|
| β₀ (intercept) | -1.5085 | -1.9120 | -1.0714 | 0.000 | Baseline (Write) + log scale offset |
| β_read (log_read) | 0.6393 | 0.6116 | 0.6698 | 1.000 | Multiplicative effect of read time on wall |
| β_proc (log_processing_sum) | 0.3632 | 0.3431 | 0.3865 | 1.000 | Multiplicative effect of processing time on wall (joint with β_read due to r=0.81 multicollinearity) |

All CIs exclude 0 at the 2.5% level. In-sample log-R² = 0.9976, 5-fold LOOQ log-R² = 0.9919 ± 0.0065.
