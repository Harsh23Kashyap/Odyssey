# Prediction accuracy report

## Scope

- Model: `docs/output/reports/planner_coefficients_v1.json`
- Dataset: `docs/output/reports/cost_model_training_dataset.csv`
- Predictions CSV: `docs/output/reports/cost_model_predictions.csv`
- Rows predicted: 888
- Model target: `log1p(median_runtime_ms)`

## Accuracy

| Split | Rows | MAE ms | RMSE ms | R2 ms | R2 log | MAPE % | P95 abs error ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| All | 888 | 82.36 | 445.38 | 0.2273 | 0.7796 | 116.56 | 209.95 |
| Train | 710 | 73.36 | 278.44 | 0.3661 | 0.7705 | 126.75 | 215.13 |
| Test | 178 | 118.26 | 824.83 | 0.1403 | 0.8144 | 75.90 | 202.72 |

R2 on milliseconds is harsh because a small number of 1M/10M rows dominate squared error. R2 on log-runtime is the fairer check for this model because the model was fitted on `log1p(median_runtime_ms)`.

## Predicted runtime vs actual runtime

![Predicted vs actual runtime, log scale](prediction_scatter_log.svg)

![Predicted vs actual runtime, linear scale](prediction_scatter_linear.svg)

## Largest prediction errors

| Rank | Split | Benchmark | Dataset | Actual ms | Predicted ms | Abs error ms | Factor error |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | test | sort_full | scale10m_sort_random_10m | 11209.07 | 783.87 | 10425.20 | 14.30 |
| 2 | train | filter_numeric | scale10m_join_fact_10m | 3908.43 | 784.45 | 3123.97 | 4.98 |
| 3 | test | scan_full | scale10m_join_fact_10m | 3399.00 | 433.05 | 2965.95 | 7.85 |
| 4 | train | filter_numeric | scale10m_groupby_uniform_10m | 3504.61 | 650.29 | 2854.33 | 5.39 |
| 5 | train | filter_numeric | scale10m_filter_mixed_10m | 2667.40 | 650.29 | 2017.11 | 4.10 |
| 6 | train | filter_boolean | scale10m_groupby_uniform_10m | 2541.28 | 650.29 | 1890.99 | 3.91 |
| 7 | train | groupby_sum | scale10m_filter_mixed_10m | 2021.62 | 208.87 | 1812.75 | 9.68 |
| 8 | train | scan_full | scale10m_sort_random_10m | 2321.85 | 585.34 | 1736.51 | 3.97 |
| 9 | train | union_distinct_baseline | scale10m_join_fact_10m | 1894.50 | 169.49 | 1725.01 | 11.18 |
| 10 | test | scan_full | scale10m_groupby_uniform_10m | 1917.59 | 358.91 | 1558.68 | 5.34 |
| 11 | train | union_distinct_baseline | scale10m_groupby_uniform_10m | 1685.72 | 140.37 | 1545.35 | 12.01 |
| 12 | train | filter_boolean | scale10m_filter_mixed_10m | 2130.26 | 650.29 | 1479.97 | 3.28 |
| 13 | train | scan_full | scale10m_filter_mixed_10m | 1689.41 | 358.91 | 1330.51 | 4.71 |
| 14 | train | union_distinct_baseline | scale10m_filter_mixed_10m | 1398.51 | 140.37 | 1258.14 | 9.96 |
| 15 | train | filter_numeric | scale10m_sort_random_10m | 2266.38 | 1060.05 | 1206.34 | 2.14 |
| 16 | train | scan_full | large_projection_1m_100c | 1207.38 | 237.61 | 969.77 | 5.08 |
| 17 | train | union_all_baseline | scale10m_filter_mixed_10m | 1321.96 | 400.70 | 921.26 | 3.30 |
| 18 | train | groupby_sum | scale10m_groupby_uniform_10m | 1108.28 | 208.87 | 899.41 | 5.31 |
| 19 | train | groupby_sum | scale10m_join_fact_10m | 1148.51 | 252.10 | 896.41 | 4.56 |
| 20 | train | filter_numeric | large_projection_1m_100c | 1296.45 | 430.79 | 865.66 | 3.01 |

## Largest over-predictions

| Benchmark | Dataset | Actual ms | Predicted ms | Signed error ms |
| --- | --- | --- | --- | --- |
| filter_join | large_join_fact_1m | 129.67 | 473.73 | 344.06 |
| aggregate_count_all | scale10m_sort_random_10m | 2.24 | 252.17 | 249.93 |
| join_fact_dim | large_join_fact_1m | 93.90 | 296.62 | 202.72 |
| aggregate_count_all | scale10m_join_fact_10m | 1.78 | 186.41 | 184.63 |
| aggregate_count_all | scale10m_groupby_uniform_10m | 1.58 | 154.40 | 152.82 |
| aggregate_count_all | scale10m_filter_mixed_10m | 2.72 | 154.40 | 151.68 |
| filter_numeric | large_sort_random_1m | 237.62 | 381.77 | 144.15 |
| filter_distinct_sort | large_filter_mixed_1m | 39.86 | 177.21 | 137.35 |

## Largest under-predictions

| Benchmark | Dataset | Actual ms | Predicted ms | Signed error ms |
| --- | --- | --- | --- | --- |
| sort_full | scale10m_sort_random_10m | 11209.07 | 783.87 | -10425.20 |
| filter_numeric | scale10m_join_fact_10m | 3908.43 | 784.45 | -3123.97 |
| scan_full | scale10m_join_fact_10m | 3399.00 | 433.05 | -2965.95 |
| filter_numeric | scale10m_groupby_uniform_10m | 3504.61 | 650.29 | -2854.33 |
| filter_numeric | scale10m_filter_mixed_10m | 2667.40 | 650.29 | -2017.11 |
| filter_boolean | scale10m_groupby_uniform_10m | 2541.28 | 650.29 | -1890.99 |
| groupby_sum | scale10m_filter_mixed_10m | 2021.62 | 208.87 | -1812.75 |
| scan_full | scale10m_sort_random_10m | 2321.85 | 585.34 | -1736.51 |

## Notes

- Red points in the scatter plots mark the 15 largest absolute prediction errors.
- The current model is useful as an explainable local-runtime baseline, but the largest misses show the need for more sort-tail and very-large-scan terms.
- Object-store terms are still not included. MinIO/S3 measurements should be fitted separately rather than folded into this local model.
