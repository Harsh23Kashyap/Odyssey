# Table 1. Benchmark configuration

| Parameter | Value |
|---|---|
| Engine | Apache DataFusion 50.3.0 |
| TPC-H generator | tpchgen-cli 3.0.0 |
| Compression codec | Snappy |
| Queries | Q1, Q3, Q6, Q9, Q18 (5 representative) |
| Scale factors | 1, 2, 5, 10, 15, 20 |
| Cells (query × SF) | 30 |
| Reps per cell | 10 timed + 2 warmup (Q1 SF1 has 9 timed) |
| Total timed runs | 300 (Q1 SF1 = 9) |
| Total warmup runs | 60 |
| Execution mode | Single-threaded tokio |
| Outlier detection | IQR-based (N=10) |
| Per-run artefact dir | Q{sf}_sf{N}_run_{uuid8}/ |
| Per-run CSV columns | 21 (operator_timings.csv) |
| Per-run JSON manifest | 16 keys (run_manifest.json) |
| Random seed (model) | 42 |
| Random seed (bootstrap) | 42 (n=1000) |
