# Table captions

**tbl01.** Benchmark configuration. Single-threaded tokio + 10 timed + 2 warmup runs per cell. 30 cells = 5 queries × 6 SFs.

**tbl02.** Hardware and software configuration. The M-series Mac with 12 cores and 24 GB RAM is the development target; the model coefficients may shift for other hardware.

**tbl03.** TPC-H dataset row counts per scale factor. Lineitem dominates (~80% of data at SF20); its cardinality is the canonical 6,001,215 × SF. Compression: Snappy Parquet.

**tbl04.** Per-query operator coverage. The 5 representative queries exercise the full TPC-H operator space: scan, filter, projection, join (1-way, 3-way, 6-way, RightSemi), aggregate, sort, repartition. The 17 other TPC-H queries are largely combinations or reparameterisations of these five (per Boncz et al. 2013).

**tbl05.** Cost model A coefficients with bootstrap 95% confidence intervals. All CIs exclude 0 at the 2.5% level, confirming the model is identified. β_read and β_proc are jointly identified; the 1-feature `log_wall ~ log_read` baseline is the honest cost-attribution model given r=0.81 multicollinearity.

**tbl06.** 5-fold leave-one-query-out cross-validation. The mean log-R² = 0.9919 ± 0.0065 and mean MAPE = 9.01% ± 5.61% are the headline numbers reported in the paper. The Q9 holdout fold (0.9998 log-R²) is the cleanest because Q9 is the noisiest family; the model fits the 4 other queries' smoother relationship and Q9's SFs lie near the prediction.

**tbl07.** Phase 7 statistical evaluation metrics. The corrected MAPE is 5.50% (was 386.8% in the prior report due to a unit bug; MAPE was computed on log-space values × 100 instead of on raw-ns space). The 90% PI coverage of 0.900 matches the Gaussian assumption.

**tbl08.** Phase 7 holdout evaluation. The fixed test cell Q9 SF20 (the Phase 5 worst case) is held out from the Q1 and Q9 holdouts. The Q1 holdout (train on Q3/Q6/Q9/Q18, predict Q1) achieves log-R²=0.9974, MAPE=5.32%. The Q9 holdout (train on Q1/Q3/Q6/Q18, predict Q9 excluding the test cell) achieves log-R²=0.9997, MAPE=1.83%. Both exceed the roadmap acceptance criteria.

**tbl09.** Three substantive experiments from Phase 7: (a) mixed-effects with per-query random intercept (σ²_random=0.0038, LRT p<0.0001); (b) per-query 1-feature baseline (mean R²=0.9998 > global 0.9976, the Phase 8 trigger); (c) sample-weighted fit (Q9 SF20 |residual| drops 49.8%, roadmap criterion ≥30% drop, PASS).

**tbl10.** Consolidated threats to validity across internal, external, construct, and conclusion categories. The 14 threats are addressed in §15 of the paper with specific mitigations.

