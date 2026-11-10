# DataFusion Lambda/S3 technical report

## Evidence boundary

The independent confirmation block resolves 160/160 cells: 158 complete, 2 infeasible, and 0 capped incomplete. Every complete cell contains ten retained warm observations after process-aware conditioning. Failed or missing observations are not assigned zero duration.

The worker downloaded fresh S3 objects before every primary query invocation, verified complete-file SHA-256 values, prepared one physical plan, persisted static features and frozen predictions before execution, and collected that same plan once.

## Frozen-model confirmation

| Component | Cell-mean MAPE | Signed bias | Cells |
|---|---:|---:|---:|
| fetch | 5.46% | 0.76% | 158 |
| execution | 28.23% | 6.92% | 158 |
| handler | 7.96% | 0.06% | 158 |
| other | 13.56% | 1.60% | 158 |

The prediction-versus-observation figure is `predicted-vs-observed.svg`. Detailed cell, dimension, feasibility, Pareto, and regret results are in the adjacent CSV and JSON files.

### Handler error by experiment dimension

| Dimension | Value | Cells | MAPE | Signed bias | Cells below 15% APE |
|---|---:|---:|---:|---:|---:|
| Query | Q1 | 32 | 8.44% | -3.78% | 28 |
| Query | Q18 | 30 | 11.26% | 1.05% | 22 |
| Query | Q3 | 32 | 7.66% | 4.52% | 27 |
| Query | Q6 | 32 | 4.56% | -0.58% | 31 |
| Query | Q9 | 32 | 8.08% | -0.84% | 30 |
| Scale factor | 1 | 40 | 9.93% | 2.82% | 32 |
| Scale factor | 10 | 38 | 9.15% | -2.20% | 32 |
| Scale factor | 2 | 40 | 5.26% | 1.74% | 38 |
| Scale factor | 5 | 40 | 7.56% | -2.22% | 36 |
| Memory MB | 10240 | 40 | 7.04% | -1.79% | 37 |
| Memory MB | 1769 | 38 | 10.33% | -6.09% | 29 |
| Memory MB | 3072 | 40 | 7.25% | 3.94% | 36 |
| Memory MB | 6144 | 40 | 7.33% | 3.88% | 36 |
| Target partitions | 1 | 79 | 7.53% | -1.19% | 72 |
| Target partitions | 2 | 79 | 8.39% | 1.32% | 66 |

The selected model was evaluated without retuning on confirmation. The individual research-target outcomes, dimension errors, and frozen control comparison are recorded in the JSON and CSV evidence.

## Measurement limits

Direct Parquet decode timing was not validated. `decode_ns` therefore remains null and `decode_status` remains `NOT_INSTRUMENTED`; operator metrics are overlapping diagnostics and are not substituted for decode wall time.

## Cost interpretation

Observed cost values are gross on-demand estimates from measured billed duration, configured memory, requests, and billable ephemeral storage. Predicted cost uses the frozen predicted handler duration and therefore excludes unpredicted initialization and millisecond billing-rounding effects. The regret table reports both fastest-choice latency regret and cheapest-choice observed-cost regret. Values precede account free tier, credits, Savings Plans, taxes, S3 charges, and CloudWatch Logs charges. Pricing provenance is recorded in the report manifest.
