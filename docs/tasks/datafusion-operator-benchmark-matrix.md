# DataFusion Operator Benchmark Matrix

**Purpose:** List the SQL operations and operator combinations to benchmark before implementing the benchmark runner.

**Goal:** Measure how long Apache DataFusion takes for individual operators and operator chains over the generated Parquet datasets, then use those timings to build an Odyssey-compatible cost model.

## 1. Core SQL/DataFusion Operations

- **Scan**
  - Read a full Parquet file.
  - Baseline cost of loading data into DataFusion.

- **Projection**
  - Select only some columns.
  - Measures column pruning and wide-table behavior.

- **Filter**
  - Numeric filter: `metric_0003 > 500`
  - Boolean filter: `flag = true`
  - String/category filter: `group_key = 'category_0001'`

- **Group By / Aggregate**
  - `GROUP BY group_key`
  - Aggregates: `COUNT(*)`, `SUM(metric_0003)`, `AVG(metric_0004)`
  - Global aggregates: `COUNT(*)`, `SUM(metric_0003)`, `AVG(metric_0004)` without grouping

- **Sort**
  - `ORDER BY sort_key`
  - Test random and already ordered sort keys.

- **Join**
  - Fact table joined with dimension table on `join_key`.
  - Inner join and left join comparisons are supported by the executable matrix.

- **Limit / Top-K**
  - `LIMIT 100`
  - `ORDER BY sort_key LIMIT 100`

- **Distinct**
  - `SELECT DISTINCT group_key`

- **Union**
  - `UNION ALL` keeps all rows from both branches.
  - `UNION` performs duplicate elimination and is measured separately.

- **Partition / Repartition-Like Workload**
  - Useful later because Odyssey cares about distributed workers and data movement.

## 2. One-Operator Benchmarks

These isolate one cost at a time.

| Benchmark ID | Query Shape | Suggested Dataset |
|---|---|---|
| `scan_full` | `SELECT * FROM table` | scan datasets |
| `projection_narrow` | `SELECT id, metric_0001 FROM table` | wide numeric datasets |
| `projection_wide` | select many metric columns | wide numeric datasets |
| `filter_numeric` | `WHERE metric_0003 > 500` | mixed or numeric datasets |
| `filter_boolean` | `WHERE flag = true` | mixed datasets |
| `filter_string` | `WHERE group_key = 'category_0001'` | mixed or string-heavy datasets |
| `groupby_count` | `GROUP BY group_key COUNT(*)` | group-by skew/uniform datasets |
| `groupby_sum` | `GROUP BY group_key SUM(metric_0003)` | group-by datasets |
| `groupby_avg` | `GROUP BY group_key AVG(metric_0004)` | group-by datasets |
| `aggregate_count_all` | `COUNT(*)` without grouping | scan datasets |
| `aggregate_sum` | `SUM(metric_0003)` without grouping | numeric/mixed datasets |
| `aggregate_avg` | `AVG(metric_0004)` without grouping | numeric/mixed datasets |
| `sort_full` | `ORDER BY sort_key` | sort random datasets |
| `sort_ordered` | `ORDER BY sort_key` | sort ordered datasets |
| `join_fact_dim` | fact table join dimension table | join datasets |
| `left_join_fact_dim` | fact table left join dimension table | join datasets |
| `distinct_key` | `SELECT DISTINCT group_key` | mixed/group-by datasets |
| `limit_only` | `LIMIT 100` | scan datasets |
| `topk` | `ORDER BY sort_key LIMIT 100` | sort datasets |
| `union_all_baseline` | `UNION ALL` over two filtered branches | mixed datasets |
| `union_distinct_baseline` | `UNION` with duplicate elimination | mixed/group-by datasets |

## 3. Two-Operator Benchmarks

These show how operators interact.

| Benchmark ID | Query Shape | Why It Matters |
|---|---|---|
| `filter_project` | filter rows, then select columns | Common analytical pattern |
| `project_filter` | select columns, then filter | Projection/filter interaction |
| `filter_groupby` | filter rows, then aggregate | Key cost-model pattern |
| `groupby_sort` | aggregate, then sort groups | Common report query |
| `filter_sort` | filter rows, then sort | Tests reduced sort input |
| `sort_limit` | sort, then limit | Top-K behavior |
| `filter_join` | filter fact table before join | Tests row reduction before join |
| `join_groupby` | join, then aggregate | TPC-H style pattern |
| `projection_join` | select join columns only, then join | Column pruning before join |
| `distinct_sort` | distinct, then sort | Result cleanup pattern |
| `scan_filter` | scan plus filter | Basic scan/filter baseline |
| `scan_projection` | scan plus projection | Basic column pruning baseline |
| `scan_groupby` | scan plus group by | Basic aggregate baseline |
| `scan_sort` | scan plus sort | Basic sort baseline |
| `scan_join` | scan plus join | Basic join baseline |

## 4. Three-Operator Benchmarks

These are closer to real analytical SQL.

| Benchmark ID | Query Shape |
|---|---|
| `filter_project_groupby` | filter rows, select needed columns, group |
| `filter_groupby_sort` | filter, aggregate, sort groups |
| `filter_sort_limit` | filter, sort, top-K |
| `join_filter_groupby` | join, filter joined rows, group |
| `filter_join_groupby` | filter fact first, join, group |
| `project_filter_sort` | select columns, filter, sort |
| `project_join_groupby` | project join columns, join, aggregate |
| `groupby_sort_limit` | aggregate, sort groups, top-K |
| `filter_distinct_sort` | filter, distinct, sort |
| `scan_filter_groupby` | scan plus filter plus aggregate |
| `scan_filter_sort` | scan plus filter plus sort |
| `scan_project_filter` | scan plus projection plus filter |

## 5. Four-Operator Benchmarks

These are mini TPC-H-like query patterns.

| Benchmark ID | Query Shape |
|---|---|
| `project_filter_groupby_sort` | project, filter, group by, sort |
| `filter_project_groupby_sort` | filter, project, group by, sort |
| `filter_join_groupby_sort` | filter, join, group by, sort |
| `project_filter_join_groupby` | project, filter, join, group by |
| `filter_join_groupby_limit` | filter, join, group by, limit |
| `join_filter_groupby_sort` | join, filter, group by, sort |
| `filter_join_sort_limit` | filter, join, sort, limit |
| `project_filter_sort_limit` | project, filter, sort, limit |
| `filter_groupby_sort_limit` | filter, group by, sort, limit |
| `scan_filter_groupby_sort` | scan, filter, group by, sort |

## 6. Important Permutations To Compare

Do not benchmark every mathematical permutation immediately. Many are invalid, redundant, or not useful for the cost model. Start with permutations that answer a planning question.

### Filter Before Group By vs Group By Before Filtering

Purpose: measure the benefit of reducing rows before aggregation.

```sql
-- Usually better
SELECT group_key, COUNT(*)
FROM table
WHERE flag = true
GROUP BY group_key;
```

```sql
-- Useful only as a comparison pattern when expressible
-- The engine may rewrite this, so preserve EXPLAIN output.
SELECT group_key, COUNT(*)
FROM table
GROUP BY group_key
HAVING COUNT(*) > 0;
```

### Filter Before Join vs Join Before Filter

Purpose: measure how much join cost drops when the fact table is filtered first.

```sql
-- Usually better
SELECT f.group_key, COUNT(*)
FROM fact f
JOIN dim d ON f.join_key = d.join_key
WHERE f.flag = true
GROUP BY f.group_key;
```

```sql
-- Comparison pattern
SELECT joined.group_key, COUNT(*)
FROM (
  SELECT f.*
  FROM fact f
  JOIN dim d ON f.join_key = d.join_key
) joined
WHERE joined.flag = true
GROUP BY joined.group_key;
```

### Projection Before Join vs Join With All Columns

Purpose: measure column pruning benefit before a join.

```sql
SELECT f.join_key, d.dim_category
FROM fact f
JOIN dim d ON f.join_key = d.join_key;
```

### Sort Before Limit vs Top-K

Purpose: check whether DataFusion optimizes `ORDER BY ... LIMIT`.

```sql
SELECT *
FROM table
ORDER BY sort_key
LIMIT 100;
```

### Group By Before Sort

Purpose: measure common reporting queries where sorted output is smaller than sorted input.

```sql
SELECT group_key, SUM(metric_0003) AS total
FROM table
GROUP BY group_key
ORDER BY total DESC;
```

## 7. Suggested Benchmark Phases

### Phase 1: Individual Operators

- `scan_full`
- `projection_narrow`
- `filter_numeric`
- `groupby_count`
- `sort_full`
- `join_fact_dim`

### Phase 2: Two Operators

- `filter_groupby`
- `filter_sort`
- `sort_limit`
- `filter_join`
- `join_groupby`

### Phase 3: Three Operators

- `filter_groupby_sort`
- `filter_join_groupby`
- `join_filter_groupby`
- `groupby_sort_limit`

### Phase 4: Four Operators

- `filter_join_groupby_sort`
- `project_filter_groupby_sort`
- `filter_groupby_sort_limit`
- `project_filter_join_groupby`

## 8. First High-Value Query To Implement

This is a good first four-operator query because it includes scan, filter, group by, sort/top-K, and simple output.

```sql
SELECT group_key, SUM(metric_0003) AS total
FROM table
WHERE flag = true
GROUP BY group_key
ORDER BY total DESC
LIMIT 100;
```

## 9. Metrics To Capture For Every Benchmark

- Benchmark ID
- SQL text
- Dataset name
- Dataset path
- Operator chain
- Storage backend: local disk, MinIO, or S3
- Row count
- Column count
- Input bytes
- Output rows
- Output bytes if available
- DataFusion version
- Core/thread configuration
- Warm-up count
- Iteration count
- Runtime per iteration in milliseconds
- Median runtime
- Mean runtime
- Standard deviation
- Minimum runtime
- Maximum runtime
- EXPLAIN plan
- EXPLAIN ANALYZE output if available

## 10. Executable Matrix And Runner

The machine-readable query matrix is now saved at `datafusion-demo/benchmarks/benchmark_queries.json`. The local runner is `datafusion-demo/src/bin/benchmark_runner.rs`.

Use `datafusion-demo/benchmarks/RUNBOOK.md` for exact commands. The safe first validation command is:

```bash
cd datafusion-demo
cargo run --bin benchmark_runner -- --dataset-preset smoke --phase 1,2,3,4 --warmups 1 --iterations 3
```

The runner writes timestamped folders under tiered result folders such as `datafusion-demo/benchmarks/results/small/`, `datafusion-demo/benchmarks/results/medium/`, and `datafusion-demo/benchmarks/results/large/` with `results.csv`, `results.jsonl`, `iterations.csv`, `excluded_incompatible.jsonl`, `failures.jsonl`, `skipped.jsonl`, `run_summary.json`, and saved `EXPLAIN` plans.

The runner does not force every query onto every dataset. It first filters to eligible query/dataset pairs using the query's required shape and columns. Incompatible pairs are written to `excluded_incompatible.jsonl`; actual runtime failures are written to `failures.jsonl` and mirrored in `skipped.jsonl`.

For the completed all-small local disk run, `granular_matrix_analysis.json` maps the human matrix to measured results:

- 52 benchmark IDs are documented in this matrix.
- 39 benchmark IDs are implemented in `benchmark_queries.json`.
- All 39 executable IDs produced all-small results.
- 13 documented IDs remain as explicit matrix rows to add later if strict one-to-one coverage is required.

The analyzer also writes operation-level reports:

- `primitive_operator_summary.csv`: presence-based report for queries containing `FROM/SCAN`, `WHERE/FILTER`, `JOIN`, `GROUP BY`, `ORDER BY/SORT`, `SELECT/PROJECTION`, `LIMIT`, and `DISTINCT`.
- `isolated_operator_baselines.csv`: phase-1 baseline report for the closest one-operator benchmarks, useful for first-pass cost-model constants.
- `pair_triplet_summary.csv`: phase-2 pair and phase-3 triplet report with total median time, total measured iteration time, median/p95, and slowest compatible dataset.

Completed medium local disk runs:

- `medium/20260613T111048Z-selected-medium-local`: 90 successful pairs over 7 selected medium datasets.
- `medium/20260613T111359Z-medium-local`: 210 successful pairs over all 17 medium datasets.

Completed large local disk run:

- `large/20260613T120325Z-large-local`: 130 successful pairs over all 12 large one-million-row datasets.
- Large granular analysis produced `granular_matrix_analysis.json`, `primitive_operator_summary.csv`, `isolated_operator_baselines.csv`, and `pair_triplet_summary.csv`.
- Large coverage has 38 completed benchmark IDs out of 39 executable IDs; the already-ordered sort benchmark has no compatible large ordered-sort dataset in the current manifest.
- The slowest large pair is `filter_numeric` on `large_projection_1m_100c` at 1296.45 ms median; the slowest pair/triplet combination totals are captured in `pair_triplet_summary.csv`.

Combined local analysis:

- `datafusion-demo/benchmarks/results/combined/local-scale-analysis/`: merged CSV/JSON outputs across all-small, selected-medium, full-medium, and full-large runs.
- `docs/output/reports/datafusion-local-benchmark-final-analysis.md`: final narrative report with scale trends, metric definitions, primitive analysis, isolated baselines, pair/triplet totals, slowest rows, and cost-model implications.
- `combined-local-benchmark-analysis.canvas.tsx`: filterable dashboard for comparing scales, operator families, primitive presence, single-operator baselines, pair/triplet totals, slowest rows, and matrix coverage.
- `odyssey-datafusion-final-review.canvas.tsx`: final live review canvas for the team story, evidence, granular matrix, cost-model readiness, and artifact map.

Final shareable HTML dashboard work adds the remaining DataFusion-valid measurements requested for presentation:

- `aggregate_count_all`, `aggregate_sum`, `aggregate_avg`
- `left_join_fact_dim`
- `union_all_baseline`, `union_distinct_baseline`
- focused 10M-row dataset specs under the `scale10m` preset, subject to dry-run storage checks before generation.

## 11. How This Feeds The Cost Model

- One-operator benchmarks estimate base operator cost.
- Two-operator benchmarks show interaction effects and optimizer rewrites.
- Three-operator benchmarks approximate real analytical queries.
- Four-operator benchmarks approximate small TPC-H-like query fragments.
- Local disk runs estimate processing cost and local read/write effects.
- MinIO runs estimate S3-like object-store fetch/write behavior before AWS.
- AWS/S3 runs later validate which MinIO results carry over to real object storage.
