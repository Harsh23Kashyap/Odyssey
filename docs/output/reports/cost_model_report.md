# Cost model report

## Output files

- Coefficients: `docs/output/reports/planner_coefficients_v1.json`
- Report: `docs/output/reports/cost_model_report.md`

## Model summary

| Item | Value |
| --- | --- |
| Model type | Ridge regression |
| Target | `log1p(median_runtime_ms)` |
| Inverse | `median_runtime_ms = expm1(predicted_log_runtime)` |
| Source rows | 888 |
| Training rows | 710 |
| Test rows | 178 |
| Ridge alpha | 1.0 |

## Accuracy

| Split | R2 on log target | MAE ms | RMSE ms | MAPE % | P95 abs error ms |
| --- | --- | --- | --- | --- | --- |
| Train | 0.7705 | 73.36 | 278.44 | 126.75 | 215.13 |
| Test | 0.8144 | 118.26 | 824.83 | 75.90 | 202.72 |

## Coefficients

These coefficients operate on the log-runtime model. For count-style operator features, `exp(coefficient)` is the multiplicative runtime effect after controlling for the other features.

| Coefficient | Value | Interpretation |
| --- | --- | --- |
| row_cost | 0.467957413273 | Coefficient on log1p(row_count). Positive means runtime rises as rows rise. |
| parquet_size_cost | -0.037601741106 | Coefficient on log1p(parquet_size_bytes). Read/decode volume term. |
| column_cost | 0.308201995482 | Coefficient on log1p(column_count). Width term. |
| row_group_cost | 0.240863137846 | Coefficient on log1p(row_group_count). Parquet layout term. |
| filter_cost | 1.044325735783 | Added log-runtime effect per filter operator. |
| aggregation_cost | -0.222365558014 | Added log-runtime effect per aggregate/group-by operator. |
| sort_cost | 0.742832790301 | Added log-runtime effect per sort operator. |
| join_cost | 0.849417014698 | Added log-runtime effect per join operator. |
| operator_depth_cost | -0.617483426189 | Added log-runtime effect per operator-chain depth. |
| plan_node_cost | 0.239868003392 | Added log-runtime effect per physical plan node. |

## Runtime multipliers

| Feature movement | Multiplier |
| --- | --- |
| 10x row count | 2.937362 |
| 10x Parquet size | 0.917061 |
| 10x column count | 2.033303 |
| One extra filter operator | 2.841482 |
| One extra aggregation operator | 0.800623 |
| One extra sort operator | 2.101881 |
| One extra join operator | 2.338283 |

## Compression adjustments

| Compression | Log-runtime adjustment |
| --- | --- |
| none | 0.0 |
| snappy | 0.820761313444 |
| zstd | 0.449762735211 |

## Dataset-shape adjustments

| Dataset shape | Log-runtime adjustment |
| --- | --- |
| groupby_skew | 0.0 |
| join_fact | 0.198425852127 |
| mixed | 0.059424913926 |
| numeric_narrow | -0.18842727091 |
| numeric_wide | 0.255228002544 |
| sort_ordered | 0.659267939407 |
| sort_random | 0.556056403418 |
| string_heavy | 0.141432070246 |

## Interpretation

- This is a first planner model, not a final calibrated production model.
- It is intentionally explainable: row scale, bytes, width, Parquet layout, operators, plan nodes, compression, and dataset shape all remain visible.
- Some coefficients can turn negative when correlated features are fitted together. In this dataset, row count, Parquet bytes, column count, and row-group count overlap strongly, so sign should be read with the full model context.
- The model should be used as a local-runtime baseline. Object-store terms still need MinIO/S3 measurements.
- Accuracy is measured on a deterministic holdout split, so reruns of the script produce the same coefficients and report.
