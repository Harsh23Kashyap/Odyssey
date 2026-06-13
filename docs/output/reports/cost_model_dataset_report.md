# Cost model training dataset report

## Output files

- CSV: `docs/output/reports/cost_model_training_dataset.csv`
- Report: `docs/output/reports/cost_model_dataset_report.md`

## Build summary

| Metric | Value |
| --- | --- |
| Result files scanned | 7 |
| Raw result rows read | 888 |
| Raw successful rows read | 888 |
| Duplicate successful rows removed | 0 |
| Final training rows | 888 |
| Final columns | 17 |

## Dataset schema

| Column | Role |
| --- | --- |
| run_id | metadata |
| benchmark_id | metadata |
| dataset_name | metadata |
| result_file | metadata |
| median_runtime_ms | target |
| row_count | feature |
| parquet_size_bytes | feature |
| column_count | feature |
| compression_type | feature |
| row_group_count | feature |
| filter_count | feature |
| aggregation_count | feature |
| sort_count | feature |
| join_count | feature |
| operator_depth | feature |
| plan_node_count | feature |
| dataset_shape | feature |

## Numeric summary

| Column | Count | Min | Median | Mean | P95 | Max |
| --- | --- | --- | --- | --- | --- | --- |
| median_runtime_ms | 888 | 0.681667 | 15.071781 | 119.15767 | 317.665021 | 11209.0705 |
| row_count | 888 | 1000.0 | 100000.0 | 611358.108108 | 1000000.0 | 10000000.0 |
| parquet_size_bytes | 888 | 22626.0 | 4596685.0 | 27743460.936937 | 147877625.0 | 431973472.0 |
| column_count | 888 | 5.0 | 20.0 | 21.126126 | 25.0 | 250.0 |
| row_group_count | 888 | 1.0 | 10.0 | 6.731982 | 20.0 | 20.0 |
| filter_count | 888 | 0.0 | 0.0 | 0.38964 | 1.0 | 1.0 |
| aggregation_count | 888 | 0.0 | 0.0 | 0.451577 | 1.0 | 1.0 |
| sort_count | 888 | 0.0 | 0.0 | 0.266892 | 1.0 | 1.0 |
| join_count | 888 | 0.0 | 0.0 | 0.072072 | 1.0 | 1.0 |
| operator_depth | 888 | 1.0 | 2.0 | 2.644144 | 5.0 | 5.0 |
| plan_node_count | 888 | 1.0 | 6.0 | 5.721847 | 11.0 | 19.0 |

## Categorical coverage

### Compression type

| Compression | Rows |
| --- | --- |
| snappy | 773 |
| zstd | 68 |
| none | 47 |

### Dataset shape

| Dataset shape | Rows |
| --- | --- |
| mixed | 454 |
| join_fact | 146 |
| groupby_skew | 100 |
| numeric_wide | 77 |
| sort_random | 60 |
| numeric_narrow | 22 |
| sort_ordered | 15 |
| string_heavy | 14 |

### Row-count scale

| Row count | Rows |
| --- | --- |
| 1000 | 146 |
| 10000 | 274 |
| 100000 | 300 |
| 1000000 | 130 |
| 10000000 | 38 |

### Top benchmark IDs

| Benchmark | Rows |
| --- | --- |
| scan_full | 68 |
| limit_only | 63 |
| filter_numeric | 61 |
| filter_string | 36 |
| groupby_count | 36 |
| groupby_sum | 36 |
| groupby_avg | 33 |
| distinct_key | 33 |
| groupby_sort | 33 |
| distinct_sort | 33 |
| groupby_sort_limit | 33 |
| aggregate_count_all | 27 |
| aggregate_sum | 24 |
| aggregate_avg | 23 |
| filter_boolean | 21 |
| projection_narrow | 19 |
| filter_project | 19 |
| project_filter | 19 |
| filter_groupby | 19 |
| filter_project_groupby | 19 |

## Data quality checks

| Check | Status | Details |
| --- | --- | --- |
| Successful rows only | pass | 888 rows written |
| Duplicate copied result rows removed | pass | 0 duplicate successful rows skipped |
| Unique training keys | pass | run_id + benchmark_id + dataset_name |
| No missing target | pass | 0 |
| No missing feature values | pass | 0 |
| Positive runtime | pass | median_runtime_ms > 0 |
| Positive row count | pass | row_count > 0 |
| Positive parquet size | pass | parquet_size_bytes > 0 |
| Plan nodes extracted | pass | 0 rows with 0 plan nodes |

## Notes

- `median_runtime_ms` is copied from each successful benchmark row's `median_execution_ms`.
- `parquet_size_bytes` is the on-disk Parquet file size when the file exists, otherwise the benchmark row's recorded input bytes.
- `row_group_count` is derived as `ceil(row_count / row_group_size)` from the benchmark manifest fields recorded in each result row.
- `plan_node_count` is counted from saved physical `EXPLAIN` plan operators, primarily lines ending in `Exec:` plus `DataSourceExec:`.
- Result folders contain some copied runs in both old and tiered locations. The builder removes duplicates by `run_id`, `benchmark_id`, and `dataset_name`.
