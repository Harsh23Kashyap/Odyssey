# Table 10. Threats to validity (consolidated)

| Category | Threat | Mitigation |
|---|---|---|
| Internal | 30-cell sample too small to disentangle Read from Processing (r=0.81 multicollinearity) | Bootstrap CIs confirm identification; 1-feature `log_wall ~ log_read` baseline for cost attribution |
| Internal | Q9 SF20 worst-case cell at CV=0.216 | Sample-weighted fit reduces \|residual\| by 49.8% (Phase 7.8); treated as intrinsic DataFusion RepartitionExec scheduling variance |
| Internal | Phase 6 coefficients were historically β₀=0.39, β_read=0.99, β_proc=−0.006 (aspirational) | Re-fit on the actual modeling dataset gives verified β₀=−1.5085, β_read=0.6393, β_proc=0.3632; the JSON is the source of truth |
| Internal | Phase 6 03_statistical_evaluation.md reported MAPE=386.8% (unit bug) | Fixed in Phase 7.3 (MAPE on raw-ns space, not log space); corrected report says MAPE=5.50% |
| External | Model fit on local-disk DataFusion 50.3.0 on Apple Silicon | Coefficients will shift for S3 / MinIO / Lambda deployments; Phase 9 work |
| External | Snappy-only compression; ZSTD/GZIP would shift Read coefficient | Phase 9 work |
| External | Single-threaded tokio | Multi-threaded wall time is not a linear function of single-threaded time; the model does not transfer to multi-threaded deployments |
| External | 5 representative TPC-H queries are not exhaustive (17 others unverified) | Q1+Q9 holdouts are encouraging but not exhaustive; Phase 7.10 finding motivates per-query coefficients as the right next model |
| Construct | 'Read' = time_elapsed_scanning_total (includes footer + column chunk read + decompress + decode) | The opaque definition is the same as DataFusion's built-in; forking (ADR 003) would enable per-component separation |
| Construct | Built-in CPU metrics over-count by 30-80% on multi-threaded join cells | Single-threaded configuration mitigates this; ADR 003 fork is the long-term fix |
| Construct | Processing = sum(repartition, join, aggregate, light_proc); bundles 4 phases into 1 | Right level of aggregation for 30 cells (4-term Repartition overfits on this sample) |
| Conclusion | Per-query baseline (R²=0.9998) > global Model A (R²=0.9976) suggests the global model is missing query-specific structure | Phase 8 model is per-query (or mixed-effects), not 4-term Repartition |
| Conclusion | Mixed-effects on 5 groups is under-powered (σ²_random has wide CIs) | LRT p-value reported with caveat; qualitative finding (mixed-effects improves AIC by 39) is robust |
| Conclusion | Phase 5 sed-bug self-correction (`retag_warmups.py`) is fragile | Bug is fixed in the bash; the retag script is preserved in `research/automation/benchmarking/` |
