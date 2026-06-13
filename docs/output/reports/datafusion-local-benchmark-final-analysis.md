# DataFusion Local Benchmark Final Analysis

## Executive Summary

The local benchmark campaign now covers four completed DataFusion runs: all-small, selected-medium, full-medium, and full-large. The combined dataset has measured scan, projection, filter, group-by, sort, join, limit, distinct, pair, triplet, and four-operator query chains over local Parquet files.

Across the full-medium to large transition, counted input grew 3.54x while median pair runtime grew 2.36x and p95 grew 1.61x. From small to large, counted input grew 60.13x, median runtime grew 13.28x, and p95 grew 19.65x.

The main trend is not uniform scaling. Wide scans and filter-over-wide-file cases dominate the byte-heavy tail, while sort-heavy queries jump much more sharply between medium and large. Group-by, join, projection, limit, and distinct remain more bounded in the current synthetic data because their compatible datasets are narrower, more selective, or constrained to one join dimension.

## Team Share Brief

| Use this in the meeting | Message |
| --- | --- |
| One-minute headline | We now have one combined local DataFusion benchmark pack covering 704 successful query/dataset pairs across small, medium, and large Parquet files. |
| Main finding | Runtime scaling is operator-specific: full sort grows 112.01x from small to large, while the overall median grows 13.28x. |
| Planner implication | The Odyssey planner should not use one generic per-row coefficient. It needs separate terms for scan width, filter width, random sort, operator chain, compression, row group size, and dataset shape. |
| Reliability note | All four completed local runs have zero runtime failures and zero runtime skips. Incompatible pairs are documented as coverage exclusions. |
| Decision needed | Use this local-disk pack to fit first coefficients, then repeat the same matrix on MinIO and S3 to add storage-backend costs. |

## Suggested Team Walkthrough

| Step | Section | Purpose |
| --- | --- | --- |
| 1. Start here | Executive Summary and Scale Trends | Gives the headline trend without overwhelming people. |
| 2. Show evidence | Comparable Benchmark Trends and Slowest Query/Dataset Pairs | Shows why sort and wide scan/filter need separate model terms. |
| 3. Explain depth | One-Operator Baselines, Pair And Triplet Totals, and Four-Plus-Operator Chains | Shows the granular matrix coverage requested for cost modeling. |
| 4. Handle questions | Metric Definitions, Matrix Coverage, and Presentation Caveats | Prevents confusion around P95, counted input, exclusions, and synthetic data. |
| 5. End with ask | Cost-Model Readiness and Next Work | Turns the benchmark work into a concrete next-step plan. |

## What Was Measured

| Run | Datasets | Queries | Pairs | Counted Input | Median | P95 | Max | Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All small | 22 | 39 | 274 | 0.136 GiB | 5.79 ms | 22.83 ms | 108.95 ms | 0 |
| Selected medium | 7 | 38 | 90 | 0.684 GiB | 35.74 ms | 268.53 ms | 317.35 ms | 0 |
| Full medium | 17 | 39 | 210 | 2.314 GiB | 32.66 ms | 278.79 ms | 628.63 ms | 0 |
| Full large | 12 | 38 | 130 | 8.199 GiB | 76.96 ms | 448.77 ms | 1296.45 ms | 0 |

Each pair is one benchmark query against one compatible dataset. Candidate pairs that do not match the query selector are excluded before execution and recorded separately. They are not failures. A healthy run has zero runtime failures and zero skipped pairs.

## Metric Definitions

- Median runtime is the middle measured execution time after warmups. It is the most stable point estimate for each query/dataset pair.
- Mean runtime is the arithmetic average of measured iterations. It is more sensitive to spikes than the median.
- P95 runtime is the 95th percentile of measured runtime. It captures tail behavior that the median hides.
- Max runtime is the slowest measured pair-level median in the group being summarized.
- Coefficient of variation is standard deviation divided by mean. Lower values mean repeated iterations were more stable.
- Total measured iteration time in the pair/triplet report is the sum of all measured iteration durations for that benchmark ID across compatible datasets.
- Eligible pairs are query/dataset pairs that match required shape, columns, and dimension needs. Excluded incompatible pairs are intentionally filtered out before execution.

## Scale Trends

| Transition | Median Growth | P95 Growth | Max Growth | Counted Input Growth |
| --- | --- | --- | --- | --- |
| Small to full-medium | 5.64x | 12.21x | 5.77x | 16.97x |
| Full-medium to large | 2.36x | 1.61x | 2.06x | 3.54x |
| Small to large | 13.28x | 19.65x | 11.90x | 60.13x |

The jump from small to full-medium is larger in p95 than in median, which means the tail starts separating early. The jump from full-medium to large is smaller than the counted-input growth for the median, but sort-heavy and wide-filter rows still grow sharply.

## Phase Complexity Trends

| Run | Complexity Group | Pairs | Median | P95 | Max |
| --- | --- | --- | --- | --- | --- |
| All small | Four-plus operators | 27 | 7.37 ms | 13.09 ms | 14.33 ms |
| All small | Three operators | 41 | 6.41 ms | 13.20 ms | 14.85 ms |
| All small | One operator | 150 | 5.39 ms | 27.39 ms | 108.95 ms |
| All small | Two operators | 56 | 4.65 ms | 10.74 ms | 19.00 ms |
| Full medium | Four-plus operators | 21 | 36.99 ms | 55.11 ms | 56.14 ms |
| Full medium | One operator | 116 | 31.85 ms | 281.69 ms | 628.63 ms |
| Full medium | Three operators | 31 | 31.13 ms | 55.12 ms | 232.54 ms |
| Full medium | Two operators | 42 | 29.87 ms | 232.01 ms | 321.72 ms |
| Full large | One operator | 76 | 103.98 ms | 628.61 ms | 1296.45 ms |
| Full large | Three operators | 18 | 68.76 ms | 135.78 ms | 240.79 ms |
| Full large | Four-plus operators | 12 | 65.87 ms | 134.81 ms | 138.31 ms |
| Full large | Two operators | 24 | 60.79 ms | 228.95 ms | 1110.00 ms |

The phase view shows that operator count alone is not enough. Large one-operator rows have the highest p95 because wide scans and full sorts sit in that group, while some richer chains stay bounded by narrower datasets and selective operations.

## Comparable Benchmark Trends

| Benchmark | Small | Full Medium | Large | Large vs Small |
| --- | --- | --- | --- | --- |
| Full table scan | 11.27 ms | 220.59 ms | 217.32 ms | 19.28x |
| Numeric filter | 13.31 ms | 224.73 ms | 294.72 ms | 22.14x |
| Full sort | 9.87 ms | 317.75 ms | 1105.73 ms | 112.01x |
| Filter then sort | 11.40 ms | 321.72 ms | 1110.00 ms | 97.36x |
| Group by then sort | 5.60 ms | 27.33 ms | 75.57 ms | 13.48x |
| Limit only | 4.13 ms | 15.98 ms | 91.82 ms | 22.23x |
| Fact-to-dimension join | 5.24 ms | 36.18 ms | 93.90 ms | 17.90x |
| Wide projection | 9.08 ms | 16.87 ms | 98.13 ms | 10.80x |

The strongest single signal is sort. Full sort moves from 9.87 ms on small to 317.75 ms on full-medium and 1105.73 ms on large. Filter-then-sort follows the same shape. Wide scan and filter also become dominant once the 50-column and 100-column files enter the workload.

## Primitive Operation Analysis

| Run | Primitive | Pairs | Median | P95 | Slowest Pair | Slowest Median |
| --- | --- | --- | --- | --- | --- | --- |
| Full medium | JOIN | 10 | 54.96 ms | 56.14 ms | Filter, join, group by, then sort on Medium join fact table (100K rows) | 56.14 ms |
| Full medium | WHERE/FILTER | 94 | 37.24 ms | 281.69 ms | Numeric filter on Medium wide projection file (100K rows, 250 columns) | 538.78 ms |
| Full medium | SELECT/PROJECTION | 42 | 34.02 ms | 51.34 ms | Wide projection on Medium scan file (100K rows, 25 columns) | 87.70 ms |
| Full medium | FROM/SCAN | 210 | 32.66 ms | 278.79 ms | Full table scan on Medium wide projection file (100K rows, 250 columns) | 628.63 ms |
| Full medium | GROUP BY | 88 | 31.33 ms | 54.81 ms | Filter, join, group by, then sort on Medium join fact table (100K rows) | 56.14 ms |
| Full medium | ORDER BY/SORT | 66 | 31.26 ms | 234.43 ms | Filter then sort on Medium random-sort file (100K rows) | 321.72 ms |
| Full medium | LIMIT | 38 | 28.33 ms | 232.88 ms | Topk on Medium random-sort file (100K rows) | 234.43 ms |
| Full medium | DISTINCT | 24 | 15.43 ms | 21.87 ms | Filter, distinct, then sort on Medium small-row-group file (100K rows) | 22.65 ms |
| Full large | JOIN | 10 | 131.35 ms | 138.31 ms | Filter, join, group by, then sort on Large join fact table (1M rows) | 138.31 ms |
| Full large | WHERE/FILTER | 55 | 118.02 ms | 448.77 ms | Numeric filter on Large wide projection file (1M rows, 100 columns) | 1296.45 ms |
| Full large | LIMIT | 24 | 89.38 ms | 232.11 ms | Filter, sort, then limit on Large random-sort file (1M rows) | 240.79 ms |
| Full large | FROM/SCAN | 130 | 76.96 ms | 448.77 ms | Numeric filter on Large wide projection file (1M rows, 100 columns) | 1296.45 ms |
| Full large | GROUP BY | 50 | 69.66 ms | 134.81 ms | Filter, join, group by, then sort on Large join fact table (1M rows) | 138.31 ms |
| Full large | ORDER BY/SORT | 36 | 67.76 ms | 240.79 ms | Filter then sort on Large random-sort file (1M rows) | 1110.00 ms |
| Full large | SELECT/PROJECTION | 27 | 60.53 ms | 133.02 ms | Project, filter, join, then group by on Large join fact table (1M rows) | 133.44 ms |
| Full large | DISTINCT | 13 | 50.63 ms | 65.39 ms | Distinct then sort on Large mixed file with zstd compression (1M rows) | 65.86 ms |

Primitive presence should not be read as isolated operator cost. It answers a different question: when a full query contains a primitive, how slow are those full query/dataset pairs? This makes it useful for identifying planner risk areas, especially joins, filters, and sorts in combination.

## One-Operator Baselines

| Run | Operation | Pairs | Median | P95 | Slowest Pair |
| --- | --- | --- | --- | --- | --- |
| Full medium | ORDER BY/SORT | 2 | 296.30 ms | 317.75 ms | Full sort on Medium random-sort file (100K rows) |
| Full medium | ORDER BY + LIMIT/TOP-K | 2 | 233.65 ms | 234.43 ms | Topk on Medium random-sort file (100K rows) |
| Full medium | WHERE/FILTER | 32 | 224.28 ms | 283.54 ms | Numeric filter on Medium wide projection file (100K rows, 250 columns) |
| Full medium | FROM/SCAN | 17 | 220.59 ms | 278.79 ms | Full table scan on Medium wide projection file (100K rows, 250 columns) |
| Full medium | JOIN | 1 | 36.18 ms | 36.18 ms | Fact-to-dimension join on Medium join fact table (100K rows) |
| Full medium | GROUP BY | 27 | 25.35 ms | 32.92 ms | Groupby Sum on Medium small-row-group file (100K rows) |
| Full medium | SELECT/PROJECTION | 9 | 16.09 ms | 87.70 ms | Wide projection on Medium scan file (100K rows, 25 columns) |
| Full medium | LIMIT | 17 | 15.98 ms | 82.09 ms | Limit only on Medium wide projection file (100K rows, 250 columns) |
| Full medium | DISTINCT | 9 | 12.16 ms | 17.33 ms | Distinct Key on Medium small-row-group file (100K rows) |
| Full large | ORDER BY/SORT | 1 | 1105.73 ms | 1105.73 ms | Full sort on Large random-sort file (1M rows) |
| Full large | WHERE/FILTER | 20 | 249.74 ms | 643.75 ms | Numeric filter on Large wide projection file (1M rows, 100 columns) |
| Full large | ORDER BY + LIMIT/TOP-K | 1 | 232.11 ms | 232.11 ms | Topk on Large random-sort file (1M rows) |
| Full large | FROM/SCAN | 12 | 217.32 ms | 628.61 ms | Full table scan on Large wide projection file (1M rows, 100 columns) |
| Full large | JOIN | 1 | 93.90 ms | 93.90 ms | Fact-to-dimension join on Large join fact table (1M rows) |
| Full large | LIMIT | 12 | 91.82 ms | 115.86 ms | Limit only on Large wide projection file (1M rows, 100 columns) |
| Full large | GROUP BY | 15 | 63.05 ms | 84.09 ms | Groupby Sum on Large join fact table (1M rows) |
| Full large | DISTINCT | 5 | 50.63 ms | 65.39 ms | Distinct Key on Large mixed file with zstd compression (1M rows) |
| Full large | SELECT/PROJECTION | 9 | 39.90 ms | 112.21 ms | Wide projection on Large scan file (1M rows, 25 columns) |

The one-operator baselines show why the cost model needs separate terms for scan width and sort. Large `ORDER BY/SORT` is 1105.73 ms median, while large `SELECT/PROJECTION` is 39.90 ms median. Those operators cannot share a generic per-row coefficient.

## Pair And Triplet Totals

### Two-Operator Pairs

| Run | Pair | Datasets | Total Median | Measured Total | Slowest Dataset |
| --- | --- | --- | --- | --- | --- |
| Full medium | Sort with limit | 2 | 466.06 ms | 4700.20 ms | Medium random-sort file (100K rows) |
| Full medium | Filter then sort | 1 | 321.72 ms | 3222.98 ms | Medium random-sort file (100K rows) |
| Full medium | Group by then sort | 9 | 245.99 ms | 2475.36 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter then group by | 6 | 183.52 ms | 1843.99 ms | Medium small-row-group file (100K rows) |
| Full medium | Project then filter | 6 | 173.47 ms | 1772.85 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter then project | 6 | 171.50 ms | 1724.16 ms | Medium small-row-group file (100K rows) |
| Full medium | Distinct then sort | 9 | 126.08 ms | 1269.45 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter then join | 1 | 55.54 ms | 558.14 ms | Medium join fact table (100K rows) |
| Full medium | Join then group by | 1 | 36.85 ms | 370.55 ms | Medium join fact table (100K rows) |
| Full medium | Projection then join | 1 | 29.56 ms | 295.16 ms | Medium join fact table (100K rows) |
| Full large | Filter then sort | 1 | 1110.00 ms | 11134.43 ms | Large random-sort file (1M rows) |
| Full large | Group by then sort | 5 | 368.53 ms | 3745.23 ms | Large join fact table (1M rows) |
| Full large | Distinct then sort | 5 | 253.98 ms | 2556.48 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Sort with limit | 1 | 228.95 ms | 2307.03 ms | Large random-sort file (1M rows) |
| Full large | Filter then group by | 3 | 191.22 ms | 1922.66 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Filter then project | 3 | 138.54 ms | 1417.43 ms | Large mixed filter file (1M rows) |
| Full large | Project then filter | 3 | 138.27 ms | 1408.63 ms | Large uniform group-by file (1M rows) |
| Full large | Filter then join | 1 | 129.67 ms | 1319.88 ms | Large join fact table (1M rows) |
| Full large | Join then group by | 1 | 101.69 ms | 1038.29 ms | Large join fact table (1M rows) |
| Full large | Projection then join | 1 | 76.59 ms | 780.26 ms | Large join fact table (1M rows) |

### Three-Operator Triplets

| Run | Triplet | Datasets | Total Median | Measured Total | Slowest Dataset |
| --- | --- | --- | --- | --- | --- |
| Full medium | Group by, sort, then limit | 9 | 249.38 ms | 2507.21 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter, sort, then limit | 1 | 232.54 ms | 2333.91 ms | Medium random-sort file (100K rows) |
| Full medium | Filter, group by, then sort | 6 | 187.41 ms | 1883.05 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter, project, then group by | 6 | 184.21 ms | 1851.42 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter, distinct, then sort | 6 | 115.18 ms | 1157.25 ms | Medium small-row-group file (100K rows) |
| Full medium | Join, filter, then group by | 1 | 55.60 ms | 556.03 ms | Medium join fact table (100K rows) |
| Full medium | Filter, join, then group by | 1 | 55.12 ms | 552.75 ms | Medium join fact table (100K rows) |
| Full medium | Project, join, then group by | 1 | 51.34 ms | 514.56 ms | Medium join fact table (100K rows) |
| Full large | Group by, sort, then limit | 5 | 375.14 ms | 3785.59 ms | Large join fact table (1M rows) |
| Full large | Filter, sort, then limit | 1 | 240.79 ms | 2399.96 ms | Large random-sort file (1M rows) |
| Full large | Filter, group by, then sort | 3 | 190.16 ms | 1920.52 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Filter, project, then group by | 3 | 188.72 ms | 1887.32 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Join, filter, then group by | 1 | 135.78 ms | 1420.62 ms | Large join fact table (1M rows) |
| Full large | Filter, distinct, then sort | 3 | 134.26 ms | 1346.67 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Project, join, then group by | 1 | 133.02 ms | 1345.41 ms | Large join fact table (1M rows) |
| Full large | Filter, join, then group by | 1 | 125.56 ms | 1288.56 ms | Large join fact table (1M rows) |

Pair and triplet totals expose interaction effects. Filter-then-sort is the largest large pair at 1110.00 ms because it inherits the full random-sort cost. Group-by, sort, then limit is the largest large triplet total across compatible datasets, but its per-dataset median stays far below the random sort tail.

### Four-Plus-Operator Chains

| Run | Four-Plus Chain | Operations | Datasets | Total Median | Median Per Dataset | Slowest Dataset |
| --- | --- | --- | --- | --- | --- | --- |
| Full large | Filter, group by, sort, then limit | Scan -> Filter -> Group By -> Sort -> Limit | 3 | 193.01 ms | 61.12 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Filter, project, group by, then sort | Scan -> Filter -> Projection -> Group By -> Sort | 3 | 192.75 ms | 61.00 ms | Large mixed file with zstd compression (1M rows) |
| Full large | Project, filter, group by, then sort | Scan -> Projection -> Filter -> Group By -> Sort | 3 | 190.58 ms | 60.53 ms | Large mixed file with zstd compression (1M rows) |
| Full medium | Filter, group by, sort, then limit | Scan -> Filter -> Group By -> Sort -> Limit | 6 | 190.48 ms | 35.79 ms | Medium small-row-group file (100K rows) |
| Full medium | Project, filter, group by, then sort | Scan -> Projection -> Filter -> Group By -> Sort | 6 | 189.56 ms | 35.69 ms | Medium small-row-group file (100K rows) |
| Full medium | Filter, project, group by, then sort | Scan -> Filter -> Projection -> Group By -> Sort | 6 | 188.42 ms | 35.57 ms | Medium small-row-group file (100K rows) |
| Full large | Filter, join, group by, then sort | Scan -> Filter -> Join -> Group By -> Sort | 1 | 138.31 ms | 138.31 ms | Large join fact table (1M rows) |
| Full large | Filter, join, group by, then limit | Scan -> Filter -> Join -> Group By -> Limit | 1 | 134.81 ms | 134.81 ms | Large join fact table (1M rows) |
| Full large | Project, filter, join, then group by | Scan -> Projection -> Filter -> Join -> Group By | 1 | 133.44 ms | 133.44 ms | Large join fact table (1M rows) |
| Full medium | Filter, join, group by, then sort | Scan -> Filter -> Join -> Group By -> Sort | 1 | 56.14 ms | 56.14 ms | Medium join fact table (100K rows) |
| Full medium | Filter, join, group by, then limit | Scan -> Filter -> Join -> Group By -> Limit | 1 | 55.11 ms | 55.11 ms | Medium join fact table (100K rows) |
| Full medium | Project, filter, join, then group by | Scan -> Projection -> Filter -> Join -> Group By | 1 | 54.81 ms | 54.81 ms | Medium join fact table (100K rows) |

The four-plus rows close the matrix gap that pair/triplet-only views missed. They are especially useful for modeling analytical query fragments where filter, projection, join, group-by, sort, and limit interact in one plan.

## Slowest Query And Dataset Pairs

| Run | Benchmark | Dataset | Chain | Columns | Median | P95 | CV |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Full large | Numeric filter | Large wide projection file (1M rows, 100 columns) | Scan -> Filter | 100 | 1296.45 ms | 1358.98 ms | 0.018 |
| Full large | Full table scan | Large wide projection file (1M rows, 100 columns) | Scan | 100 | 1207.38 ms | 1271.79 ms | 0.026 |
| Full large | Filter then sort | Large random-sort file (1M rows) | Scan -> Filter -> Sort | 20 | 1110.00 ms | 1163.95 ms | 0.017 |
| Full large | Full sort | Large random-sort file (1M rows) | Scan -> Sort | 20 | 1105.73 ms | 1153.93 ms | 0.017 |
| Full large | Numeric filter | Large wide projection file (1M rows, 50 columns) | Scan -> Filter | 50 | 643.75 ms | 702.70 ms | 0.031 |
| Full medium | Full table scan | Medium wide projection file (100K rows, 250 columns) | Scan | 250 | 628.63 ms | 710.49 ms | 0.147 |
| Full large | Full table scan | Large wide projection file (1M rows, 50 columns) | Scan | 50 | 628.61 ms | 646.46 ms | 0.024 |
| Full medium | Numeric filter | Medium wide projection file (100K rows, 250 columns) | Scan -> Filter | 250 | 538.78 ms | 542.69 ms | 0.022 |
| Full large | String filter | Large join fact table (1M rows) | Scan -> Filter | 25 | 448.77 ms | 459.06 ms | 0.021 |
| Full large | Numeric filter | Large join fact table (1M rows) | Scan -> Filter | 25 | 422.60 ms | 455.02 ms | 0.037 |
| Full large | Full table scan | Large join fact table (1M rows) | Scan | 25 | 416.15 ms | 500.39 ms | 0.087 |
| Full large | Numeric filter | Large scan file (1M rows, 25 columns) | Scan -> Filter | 25 | 392.57 ms | 423.56 ms | 0.036 |

The slowest rows are concentrated in large wide projections, random sort, and scan/filter on join-shaped or zstd mixed data. This is the first clear set of rows to use when checking whether the cost model predicts the right tail.

## Matrix Coverage

| Run | Completed IDs | Matrix IDs | Coverage | In Spec No Result |
| --- | --- | --- | --- | --- |
| All small | 39 | 52 | 75.00% |  |
| Selected medium | 38 | 52 | 73.08% | Already-ordered sort benchmark |
| Full medium | 39 | 52 | 75.00% |  |
| Full large | 38 | 52 | 73.08% | Already-ordered sort benchmark |

The human matrix has 52 documented benchmark IDs. The executable query spec has 39 IDs. The large run produced 38 IDs because the already-ordered sort benchmark has no compatible large dataset in the current manifest.

## Cost-Model Implications

- Use input bytes and column count as first-class scan/filter predictors. Wide files dominate both scan and filter tails.
- Model random sort separately from top-k and sort-limit. The measured difference is too large for one sort coefficient.
- Keep operator-chain terms. Pair and triplet totals show that adding operators does not always add cost linearly because selectivity, bounded limit, and dataset compatibility change the executed work.
- Track compression and row-group size as features, but do not overfit them yet. The local runs show useful signals, but MinIO and S3 runs are needed before treating transfer time as calibrated.
- Treat incompatible-pair counts as coverage metadata, not performance failures. They describe query applicability over dataset shapes.

## Cost-Model Readiness

| Area | Recommendation | Why |
| --- | --- | --- |
| Prediction label | Fit median runtime for typical cost and p95 runtime for conservative planning. | The median and tail move differently across scale. |
| Training grain | Use one row per query/dataset/storage-backend pair. | The current local runs are the first backend slice. |
| Feature set | Use input bytes, columns, row count, compression, row group size, operator chain, phase, and dataset shape. | These are already present or derivable from the outputs. |
| Validation split | Hold out whole datasets and operator families. | Random row splits will overstate accuracy on synthetic shapes. |
| Error metric | Track median absolute percentage error and p95 absolute error. | Planner quality needs both typical and tail accuracy. |
| Guardrail | Do not allow predictions below the measured local scan floor for the same size bucket. | Prevents impossible underestimates. |

## Presentation Caveats

| Caveat | How to say it |
| --- | --- |
| Local disk only | These runs estimate local processing and local Parquet reads, not object-store transfer. |
| Synthetic data | The shapes are controlled benchmark files, not production Odyssey traces. |
| Compatibility filtering | Excluded pairs are expected when query requirements do not match dataset columns or shape. |
| Pair-weighted input | Counted input is not unique disk footprint; it is bytes counted per successful pair. |
| No fitted model yet | The analysis identifies model features and risk areas; model training is the next step. |

## Next Work

The local-disk processing model is now ready for a first set of fitted constants. Before treating the constants as stable, rerun the local matrix several times for repeatability, then repeat the same matrix against MinIO-backed and S3-backed Parquet files so object fetch and write costs can be separated from DataFusion execution cost.
