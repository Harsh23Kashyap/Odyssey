# Table 8. Phase 7 holdout evaluation (Q1 + Q9, test cell Q9 SF20)

Source: `research/models/validation/tables/07_holdout_results.csv`.

## Summary

| Scenario | Hold-out query | n_train | n_test | log-R² | log-RMSE | MAPE % | max abs err % |
|---|---|---:|---:|---:|---:|---:|---:|
| Q1_holdout | Q1 | 24 | 6 | 0.9974 | 0.0560 | 5.32 | 8.79 |
| Q9_holdout | Q9 | 24 | 5 | 0.9997 | 0.0215 | 1.83 | 3.75 |

## Per-cell detail

| Scenario | query_id | scale_factor | actual_ns | pred_ns | abs_err_pct |
|---|---|---:|---:|---:|---:|
| Q1_holdout | Q1 | 1 | 330,372,958 | 301,323,200 | 8.79% |
| Q1_holdout | Q1 | 2 | 658,344,958 | 686,844,249 | 4.33% |
| Q1_holdout | Q1 | 5 | 1,658,385,500 | 1,719,770,346 | 3.70% |
| Q1_holdout | Q1 | 10 | 3,367,159,312 | 3,540,200,966 | 5.14% |
| Q1_holdout | Q1 | 15 | 5,169,752,000 | 5,422,552,035 | 4.89% |
| Q1_holdout | Q1 | 20 | 6,917,081,083 | 7,269,236,081 | 5.09% |
| Q9_holdout | Q9 | 1 | 259,624,000 | 256,037,607 | 1.38% |
| Q9_holdout | Q9 | 2 | 524,318,041 | 517,120,297 | 1.37% |
| Q9_holdout | Q9 | 5 | 1,808,000,000 | 1,797,022,109 | 0.61% |
| Q9_holdout | Q9 | 10 | 3,773,569,562 | 3,632,109,463 | 3.75% |
| Q9_holdout | Q9 | 15 | 6,449,472,020 | 6,316,712,274 | 2.06% |

Roadmap acceptance: Q9 holdout log-R² ≥ 0.85. **PASS** (0.9997).
