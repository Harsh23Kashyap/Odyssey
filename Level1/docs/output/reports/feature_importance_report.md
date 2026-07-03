# Feature importance report

## Scope

- Source dataset: `docs/output/reports/cost_model_training_dataset.csv`
- Rows analyzed: 888
- Target: `log1p(median_runtime_ms)` for ranking, with report values still shown in milliseconds.
- Method: univariate R2 plus multivariate ridge-model permutation importance. Permutation importance is the main ranking because it accounts for overlap between features.
- Baseline multivariate in-sample R2: 0.7808

## Direct answers

1. Strongest predictor: `row_count` by multivariate permutation importance. Shuffling it drops model R2 by 95.09 pp. In the univariate view, `row_count` also leads with 64.80% R2.
2. Sort does not dominate every cost, but it is a clear tail-cost feature. Rows with `sort_count > 0` have median runtime 16.37 ms versus 15.05 ms without sort, a 1.09x median ratio.
3. Width matters. `column_count` has 0.61 pp permutation R2 drop and 13.68% univariate R2. `parquet_size_bytes` has 63.59% univariate R2. Width should not be collapsed into row count.
4. Compression matters less than size, rows, and shape in this local dataset. `compression_type` has 2.84 pp permutation R2 drop, so it should be kept as a coefficient but not treated as the main driver yet.
5. Planner coefficients to keep: `row_count`, `parquet_size_bytes`, `column_count`, `dataset_shape`, `compression_type`, `row_group_count`, `filter_count`, `aggregation_count`, `sort_count`, `join_count`, `operator_depth`, `plan_node_count`.

## Ranked predictive power

| Rank | Feature | Permutation R2 drop | Univariate R2 | Direction |
| --- | --- | --- | --- | --- |
| 1 | row_count | 95.09 pp | 64.80% | positive |
| 2 | operator_depth | 36.38 pp | 0.99% | negative |
| 3 | filter_count | 20.66 pp | 3.46% | positive |
| 4 | sort_count | 10.44 pp | 0.13% | negative |
| 5 | join_count | 3.69 pp | 0.09% | positive |
| 6 | compression_type | 2.84 pp | 1.99% | group effect |
| 7 | row_group_count | 2.77 pp | 53.92% | positive |
| 8 | dataset_shape | 2.10 pp | 3.91% | group effect |
| 9 | plan_node_count | 0.88 pp | 0.60% | negative |
| 10 | column_count | 0.61 pp | 13.68% | positive |
| 11 | aggregation_count | 0.31 pp | 4.69% | negative |
| 12 | parquet_size_bytes | 0.18 pp | 63.59% | positive |

## Univariate feature ranking

| Rank | Feature | Type | Univariate R2 | Direction |
| --- | --- | --- | --- | --- |
| 1 | row_count | numeric | 64.80% | positive |
| 2 | parquet_size_bytes | numeric | 63.59% | positive |
| 3 | row_group_count | numeric | 53.92% | positive |
| 4 | column_count | numeric | 13.68% | positive |
| 5 | aggregation_count | numeric | 4.69% | negative |
| 6 | dataset_shape | categorical | 3.91% | group effect |
| 7 | filter_count | numeric | 3.46% | positive |
| 8 | compression_type | categorical | 1.99% | group effect |
| 9 | operator_depth | numeric | 0.99% | negative |
| 10 | plan_node_count | numeric | 0.60% | negative |
| 11 | sort_count | numeric | 0.13% | negative |
| 12 | join_count | numeric | 0.09% | positive |

## Sort check

| Group | Rows | Median runtime ms | Mean runtime ms | Max runtime ms |
| --- | --- | --- | --- | --- |
| 1 | 237 | 16.366729 | 94.686726 | 11209.0705 |
| 0 | 651 | 15.052104 | 128.066446 | 3908.425083 |

## Compression check

| Compression | Rows | Median runtime ms | Mean runtime ms | Max runtime ms |
| --- | --- | --- | --- | --- |
| zstd | 68 | 25.948958 | 54.810683 | 317.665021 |
| snappy | 773 | 16.010562 | 131.542241 | 11209.0705 |
| none | 47 | 6.798084 | 8.568765 | 23.334937 |

## Dataset shape check

| Dataset shape | Rows | Median runtime ms | Mean runtime ms | Max runtime ms |
| --- | --- | --- | --- | --- |
| string_heavy | 14 | 35.737969 | 99.444485 | 296.442125 |
| numeric_wide | 77 | 34.923896 | 125.513683 | 1296.451708 |
| mixed | 454 | 16.492864 | 96.03378 | 3504.613834 |
| sort_random | 60 | 16.011646 | 392.880412 | 11209.0705 |
| sort_ordered | 15 | 13.277833 | 85.871147 | 274.858062 |
| join_fact | 146 | 13.040677 | 144.883865 | 3908.425083 |
| groupby_skew | 100 | 8.436396 | 38.623371 | 278.739479 |
| numeric_narrow | 22 | 3.871271 | 58.164767 | 956.189708 |

## Interpretation

- `parquet_size_bytes`, `row_count`, and `dataset_shape` are the core size/shape signals. These should be first-class planner coefficients.
- `sort_count` should be a separate coefficient because sort drives the slowest tail rows even when its global median effect is diluted by many small non-sort benchmarks.
- `column_count` matters, but it overlaps with `parquet_size_bytes`. Keep both only if the fitted planner model can handle correlation; otherwise use bytes as the primary width proxy and columns as a secondary guardrail.
- `compression_type` should stay in the model as a backend/storage feature. In the current local-only dataset it is weaker than row count, bytes, and shape.
- `plan_node_count` and `operator_depth` are useful complexity features, but they should not replace explicit operator counts. The planner needs interpretable coefficients for scan, filter, aggregate, sort, and join.

## Recommended planner coefficients

| Coefficient | Use |
| --- | --- |
| Base local execution intercept | Minimum fixed DataFusion query overhead. |
| Row count | Scale term for row-sensitive operators. |
| Parquet size bytes | Read/decode volume term. |
| Column count | Width guardrail, especially for projection and scan. |
| Dataset shape | Categorical adjustment for mixed, join, sort, skew, string-heavy, and numeric-wide data. |
| Compression type | Categorical adjustment for snappy, zstd, and uncompressed files. |
| Row group count | Parquet layout term. |
| Filter count | Predicate/selectivity term. |
| Aggregation count | Hash/group/aggregate term. |
| Sort count | Tail-cost term for ORDER BY/top-k patterns. |
| Join count | Fact/dimension join term. |
| Operator depth | Chain complexity term. |
| Plan node count | Physical-plan complexity guardrail. |

## Caveats

- This is local DataFusion over generated Parquet, not MinIO or S3.
- Importance is directional, not a final fitted cost model.
- Correlated features share signal. For example, row count, Parquet bytes, and row group count often move together.
- The current benchmark matrix has many non-sort rows, so global feature ranking can understate sort's tail risk.
