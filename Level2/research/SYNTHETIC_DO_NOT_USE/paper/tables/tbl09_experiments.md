# Table 9. Phase 7 substantive experiments (mixed-effects + per-query baseline + sample-weighted)

## 9a. Mixed-effects model (per-query random intercept)

| Model | log-likelihood | AIC | log-R² | β_read | β_proc | σ²_residual | σ²_random | n_groups |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| OLS_fixed_effects_only | 39.3559 | -72.71 | 0.9976 | 0.6393 | 0.3632 | 0.004719 | 0.0 | 1.0 |
| MixedLM_random_intercept | 60.9555 | -111.91 | nan | 0.6284 | 0.3685 | 0.000537 | 0.003783 | 5.0 |
| LRT_OLS_vs_MixedLM | nan | nan | nan | nan | nan | nan | 43.1992 | 0.0 |

LRT statistic 2(ll_mixed - ll_ols) = 84.4, p < 0.0001. σ²_random = 0.0038, LRT significant.

## 9b. Per-query 1-feature log-log model (the Phase 8 trigger)

| Query | n | intercept | slope (β_read) | R² |
|---|---:|---:|---:|---:|
| Q1 | 6 | -1.4267 | 0.9782 | 0.9989 |
| Q3 | 6 | -1.6752 | 1.0029 | 0.9999 |
| Q6 | 6 | -2.1722 | 1.0070 | 0.9999 |
| Q9 | 6 | -1.3388 | 1.0046 | 0.9998 |
| Q18 | 6 | -0.9053 | 0.9917 | 0.9998 |

**Mean per-query R² = 0.9997 > global Model A R² = 0.9976. Phase 8 trigger.**

## 9c. Sample-weighted fit (1 / CV²) — Q9 SF20 reduction

| Metric | Value |
|---|---:|
| Q9 SF20 unweighted |residual| | 0.0074 |
| Q9 SF20 weighted |residual| | 0.0037 |
| Drop | 49.8% |
| Roadmap acceptance | ≥ 30% drop |
| Verdict | **PASS** |

