# Table 6. 5-fold leave-one-query-out cross-validation

Source: `research/models/regression/tables/01_baseline_3term_cv.csv`.

| Fold | Held-out | n_train | n_test | log-R² | log-RMSE | log-MAE | ns-RMSE (M) | ns-MAE (M) | MAPE % |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | Q1 | 24 | 6 | 0.9974 | 0.0560 | 0.0530 | 192.9 | 149.5 | 5.32 |
| 1 | Q18 | 24 | 6 | 0.9900 | 0.1199 | 0.1193 | 784.8 | 600.2 | 11.24 |
| 2 | Q3 | 24 | 6 | 0.9841 | 0.1485 | 0.1477 | 256.7 | 207.0 | 15.93 |
| 3 | Q6 | 24 | 6 | 0.9882 | 0.1171 | 0.1167 | 109.3 | 85.1 | 11.01 |
| 4 | Q9 | 24 | 6 | 0.9998 | 0.0197 | 0.0158 | 79.6 | 51.9 | 1.56 |

**Mean:** log-R² = 0.9919 ± 0.0065, MAPE = 9.01% ± 5.61%.
