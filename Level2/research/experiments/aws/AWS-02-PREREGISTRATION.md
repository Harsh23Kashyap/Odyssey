# AWS-02 Pre-Registration

> **Date:** 2026-08-27 19:30 IST
> **Phase:** AWS-02 (statistical pre-registration, no AWS data collection yet)
> **Status:** DRAFT. STOP — do not begin AWS pilot before explicit user sign-off and `/commit`.
> **Git commit hash of the working tree BEFORE AWS execution:** `6a09a70` (`9A: real local recovery; DataFusion 50.3.0 on real TPC-H SF1`)

---

## 1. Research Question

> **Primary research question:** Does the cost model learned from the local real TPC-H / DataFusion 50.3.0 benchmark generalize to an independent AWS execution environment?

This is a **cross-environment transfer** question. The dependent variable is the predictive accuracy of the **frozen** local model on AWS-collected measurements. AWS-vs-local wall-time differences are secondary observations, not the primary endpoint.

The experiment is designed to test **transfer**, not absolute performance. If the local β's predict AWS wall time within MAPE < 15% on the 6 primary cells, the local model transfers. If they do not, the model is environment-specific.

---

## 2. Hypotheses

### 2.1 Primary hypotheses

- **H₀ (null):** The locally-trained 2-feature log-log model does **not** provide acceptable predictive accuracy on AWS. Concretely: the per-primary-cell MAPE of the frozen local coefficients on the AWS measurements is ≥ 15%.
- **H₁ (alternative):** The locally-trained 2-feature log-log model **does** provide acceptable predictive accuracy on AWS. Concretely: the per-primary-cell MAPE is < 15% on at least 5 of the 6 primary cells, and the primary-cell-mean MAPE is < 10%.

### 2.2 Operational definition of the MAPE < 15% threshold

The 15% threshold is a **pre-specified practical prediction threshold**, not a statistical-equivalence claim. It is the maximum tolerable error for the cost model to be useful in a query-planner inner loop. It is fixed BEFORE AWS execution and will NOT be adjusted based on observed AWS results.

A secondary, post-hoc 95% confidence interval on per-cell MAPE is reported but is NOT used to define pass/fail.

### 2.3 Secondary hypotheses (all exploratory, not pre-registered for confirmatory inference)

- H₂: AWS-collected β's are within the local bootstrap 95% CI for β_read ([0.88, 1.04]).
- H₃: β_proc on AWS is positive (β_proc > 0).
- H₄: The local-vs-AWS environment effect on log_wall is small (|Δ| < 0.1 in log space).
- H₅: The environment-aware (Local vs AWS indicator) model does not improve MAPE over the environment-blind local model by more than 2 percentage points.

These are exploratory and will be reported with explicit "EXPLORATORY — NOT PRE-REGISTERED" labels.

---

## 3. Frozen Local Model

The local model coefficients are **frozen before AWS pilot execution** and used as-is for the primary Local → AWS transfer test. Refitting using AWS data is **secondary analysis** and does NOT modify the primary result.

| Coefficient | Value | Source |
|---|---:|---|
| β₀ (intercept)            | **+0.0272** | `/Users/harshkashyap/data/tpch-real-modeling-dataset.betas.json` (from `refit_model_a.py` on the real 30-cell matrix) |
| β_read                    | **+0.9621** | same |
| β_proc                    | **+0.0385** | same |

### 3.1 Exact model specification

$$
\log\bigl(1 + T_{\text{wall}}\bigr) \;=\; \beta_0 \;+\; \beta_{\text{read}} \cdot \log\bigl(1 + T_{\text{read}}\bigr) \;+\; \beta_{\text{proc}} \cdot \log\bigl(1 + T_{\text{processing}}\bigr)
$$

- $T_{\text{wall}}$, $T_{\text{read}}$, $T_{\text{processing}}$ are in nanoseconds.
- Logarithm base is **e** (natural log via `np.log1p`, i.e. $\log(1+x)$).
- No intercept constraint, no normalization, no weighting, no exclusion, no offset.
- Closed-form OLS: $\beta = (X^\top X + 10^{-12} I)^{-1} X^\top y$ via `numpy.linalg.solve`.
- $T_{\text{read}}$ is summed across all `DataSourceExec` operators using `time_elapsed_scanning_total` (Time-typed metric, summed across partitions via `MetricsSet::sum_by_name`).
- $T_{\text{processing}}$ is summed across all non-`DataSourceExec` operators (HashJoinExec, AggregateExec, FilterExec, ProjectionExec, RepartitionExec, SortExec, CoalesceBatchesExec, output) using `MetricsSet::elapsed_compute()` (ElapsedCompute-typed metric, summed across partitions).

### 3.2 Pre-registered locked values

- $\beta_0 = +0.027179061082743258$ (frozen to 18-digit precision from the JSON)
- $\beta_{\text{read}} = +0.9621338860102350$ (frozen to 18-digit precision)
- $\beta_{\text{proc}} = +0.03851847179528952$ (frozen to 18-digit precision)

These exact values are committed in `/Users/harshkashyap/data/tpch-real-modeling-dataset.betas.json` and reproduced in the AWS-01 doc.

---

## 4. Primary Cells (Confirmatory)

The primary confirmatory experiment contains **exactly 6 cells** (no more, no less):

| # | Query | SF | Confirms |
|--:|---|---:|---|
| 1 | Q1  | 1   | scan-only at small scale |
| 2 | Q1  | 10  | scan-only at medium scale |
| 3 | Q1  | 20  | scan-only at large scale |
| 4 | Q9  | 1   | 6-way join at small scale |
| 5 | Q9  | 10  | 6-way join at medium scale |
| 6 | Q9  | 20  | 6-way join at large scale |

**Rationale (per the v3 plan §AWS-5.5):**
- Q1 (scan + aggregate) and Q9 (6-way join) are the two endpoints of the Boncz "choke-point" matrix that the original 5-query subset was designed to span (scan-only / scan+filter / 3-way join / 6-way join / subquery). Q1 + Q9 are the two extremes; they are sufficient to detect whether the model captures the dominant feature (read) and the dominant complexity (joins).
- SF1 / SF10 / SF20 are the smallest, middle, and largest scale factors. This spans 1.4 decades of row count and 1.2 decades of wall time.
- 2 queries × 3 scale factors = 6 cells. The 5% Holm-Bonferroni-corrected per-comparison threshold is 0.05/6 ≈ 0.0083; the pre-registered cell-level pass criterion is MAPE < 15% with the cohort-level pass criterion being "at least 5 of 6 cells pass and the cohort-mean MAPE < 10%".

**No primary cell may be added or removed based on AWS results.** This is locked.

---

## 5. Exploratory Cells (NOT Pre-Registered for Confirmatory Inference)

The full 30-cell matrix is **2 queries × 3 SFs (primary) + 3 queries × 6 SFs (exploratory) + 2 queries × 3 SFs (exploratory)** = 6 + 18 + 6 = 30 cells. Specifically:

| Cohort | Cells | Count | Status |
|---|---|---:|---|
| **Primary (confirmatory)** | Q1 × {SF1, SF10, SF20}; Q9 × {SF1, SF10, SF20} | 6 | pre-registered for inference |
| Q1 exploratory SFs | Q1 × {SF2, SF5, SF15} | 3 | exploratory |
| Q9 exploratory SFs | Q9 × {SF2, SF5, SF15} | 3 | exploratory |
| Q3 full row | Q3 × {SF1, SF2, SF5, SF10, SF15, SF20} | 6 | exploratory |
| Q6 full row | Q6 × {SF1, SF2, SF5, SF10, SF15, SF20} | 6 | exploratory |
| Q18 full row | Q18 × {SF1, SF2, SF5, SF10, SF15, SF20} | 6 | exploratory |
| **Total** | — | **30** | 6 confirmatory + 24 exploratory |

All exploratory cells are reported with the **EXPLORATORY** label and excluded from confirmatory inference. They may inform future confirmatory experiments but do NOT contribute to the primary pass/fail decision.

---

## 6. Environment Configuration (Pre-Registered for AWS)

These values are **locked before AWS pilot execution**. Any deviation must be logged in §23 (Deviations Policy) and disclosed before any analysis is unblinded.

### 6.1 Compute environment

| Item | Value | Source |
|---|---|---|
| AWS region | `us-west-1` | verified via `aws configure get region` (AWS-01 §12) |
| AWS account | 921135845455 | verified via `aws sts get-caller-identity` |
| IAM user | `harsh-kashyap` (in `Admin` group, `AdministratorAccess` effective) | AWS-01 §12 |
| Instance type (primary) | `m5.4xlarge` (16 vCPU, 64 GiB RAM, 3.1 GHz Intel Xeon, x86_64, EBS, on-demand) | verified via `aws ec2 describe-instance-types` (AWS-01 §12) |
| Instance type (alt) | `m5.8xlarge` (32 vCPU, 128 GiB RAM) | same |
| AMI | Ubuntu 22.04 LTS (`ubuntu/images/hvm-ssd/ubuntu-jammy-22.04-amd64-server-*`), x86_64, HVM, EBS-backed | verified via `aws ec2 describe-images --owners 099720109477` (AWS-01 §12) |
| EBS volume | 100 GB gp3 (≥ 18 GB TPC-H + ≥ 4 GB OS + ≥ 70 GB headroom) | pre-registered |
| CPU governor | `performance` (default) | pre-registered |

### 6.2 Software versions (pre-registered)

| Item | Value | Notes |
|---|---|---|
| DataFusion | **50.3.0** | matches the local harness in `Level2/tpch-benchmark/Cargo.toml` and the vendored `Level2/vendor/datafusion-50.3.0/` |
| Rust toolchain | **stable, 1.80.0 or newer** | matches the version used to compile the local 9A-16 harness |
| Arrow | 53.x (the version paired with DataFusion 50.3.0) | via DataFusion 50.3.0's resolved `arrow` version in `Cargo.lock` |
| TPC-H generator | **`tpchgen-cli v3.0.0`** | per 9A-00 decision D2 |
| `tpch-benchmark` harness | the committed code in commit `6a09a70` | pre-registered; AWS-pilot runs MUST use the same commit |

The pre-registration locks the same DataFusion version, the same Rust harness code, and the same generator. AWS results that are not reproducible from this exact pin are not part of the primary analysis.

### 6.3 DataFusion configuration (pre-registered)

| Item | Value | Source |
|---|---|---|
| `target_partitions` | **1** | hard-enforced in `Level2/tpch-benchmark/src/config.rs::build_session_context()` |
| Batch size | default (8,192) | DataFusion 50.3.0 default; not overridden in `config.rs` |
| Optimizer | default | not overridden |
| Parquet | default reader; Snappy compression from `tpchgen-cli` | not overridden |

### 6.4 Cache / I/O policy (pre-registered)

- The Parquet dataset is generated ONCE per SF and written to the EBS volume before the benchmark run.
- The benchmark reads the Parquet from a **warm OS page cache** after the warmup runs. No `drop_caches` between cells.
- No process restart between cells within a single query run; the same Rust process handles all 5 queries × 6 SFs sequentially.
- The Rust process IS restarted between *scale factors* (because TPC-H tables are registered per-process); this matches the local `tpch_model_input` protocol.

### 6.5 Timing protocol (pre-registered, critical)

- **Timing API: `std::time::Instant` (monotonic)**. The use of `SystemTime` is forbidden.
- Timing boundary: `Instant::now()` immediately before `physical_plan::collect(...)` and `Instant::now().elapsed()` immediately after. Planning time is NOT included in `wall_ns` (matches the local `plan_walk.rs` line 141-143).
- The harness code in `Level2/tpch-benchmark/src/plan_walk.rs:121-161` is the pre-registered timing boundary.
- Per-iteration `wall_ns` is the recorded value; per-cell aggregate is the median of the 10 timed iterations.

### 6.6 Output validation (pre-registered)

The expected `output_rows` per query (from the local 9A-16 run; verified at AWS pilot time):

| Query | output_rows (every SF) |
|---|---:|
| Q1  | 4 |
| Q3  | 10 (post-9A-16 `LIMIT 10` fix) |
| Q6  | 1 |
| Q9  | 175 |
| Q18 | 10 / 21 / 55 / 100 / 100 / 100 at SF1 / SF2 / SF5 / SF10 / SF15 / SF20 |

These are the canonical values from the local 9A-16 run. A cell is flagged if its AWS `output_rows` does NOT match.

### 6.7 Plan hashing (pre-registered)

Plan hash is computed BEFORE the timed iteration via `df.explain(false, false).collect().await?`, formatted via `datafusion::arrow::util::pretty::pretty_format_batches`, and hashed via `std::collections::hash_map::DefaultHasher` (SipHash, 64-bit). See `Level2/tpch-benchmark/src/plan_index.rs::explain_and_hash`.

The expected `plan_hash` for each (query, SF) is the value committed in `/Users/harshkashyap/data/tpch-real-modeling-dataset.csv` column `plan_hash`. Mismatch is flagged but not auto-excluded (see §13).

---

## 7. Benchmark Protocol (Pre-Registered)

The per-cell benchmark is the legacy 2-warmup + 10-timed protocol (matching `Level2/tpch-benchmark/src/run.rs::DEFAULT_WARMUPS=2, DEFAULT_TIMED_ITERATIONS=10`).

| Step | Description | n |
|---|---|---:|
| 0 | **Process startup**, TPC-H table registration from the dataset directory for this SF | 0 (overhead) |
| 1 | **EXPLAIN-and-hash** the query to record `plan_hash` and `explain_text` | 0 (overhead) |
| 2 | **2 warmup runs**: execute the query, discard timing | 2 |
| 3 | **10 timed runs**: execute the query, record `wall_ns` per run | 10 |
| 4 | **Compute per-cell summary**: median, mean, stddev, min, max, p95, CV | 0 (overhead) |
| 5 | **Output validation**: assert `output_rows` matches expected | 0 (overhead) |
| 6 | **Plan-hash check**: assert `plan_hash` matches the local expected value | 0 (overhead) |
| 7 | **Record**: per-run `wall_ns` array, summary, plan_hash, output_rows, success | 0 (overhead) |

The cell-level summary is the **median** of the 10 timed runs (not the mean). The CV is `stddev / mean` of the 10 timed runs.

### 7.1 Run-count reconciliation (v3 plan audit)

The v3 plan implicitly counts 30 cells × (2 warmup + 10 timed) = 30 × 12 = 360 executions total. This is consistent across the audit trail. The 596 per-run CSVs from the pre-9A (synthetic) era implied ~20 per cell, but the legacy CSV count is a separate artifact; the **pre-registered per-cell count is 2 warmup + 10 timed = 12 executions**, with 30 cells × 12 = 360 total. This is unambiguous.

For the **pilot only** (6 primary cells), the count is 6 × 12 = 72 executions.

For the **full 30-cell matrix**, the count is 30 × 12 = 360 executions.

No arithmetic inconsistency. Locked.

### 7.2 Pre-registered run-count table (unambiguous)

| Stage | Cells | Per-cell warmup | Per-cell timed | Total executions | Wall time (estimated) |
|---|---:|---:|---:|---:|---:|
| **Pilot** (6 primary cells) | 6 | 2 | 10 | 72 | ~30-60 min on m5.4xlarge |
| **Full matrix** (30 cells, post-pilot) | 30 | 2 | 10 | 360 | ~3-6 hours on m5.4xlarge |
| **Total project** | 30 | 2 | 10 | 360 | ~3-6 hours |

The pilot is a strict subset of the full matrix. The pilot may be re-run as part of the full matrix (no extra executions; the 6 pilot cells are the first 6 to be measured).

---

## 8. Pilot Experiment

The pilot runs the 6 primary cells (Q1, Q9 × SF1, SF10, SF20) end-to-end before the full 30-cell matrix. The pilot's purpose is **not** to estimate β's; it is to verify the protocol works on AWS before committing to the full ~6-hour run.

### 8.1 Pilot outputs

For each of the 6 pilot cells:
- 2 warmup `wall_ms` values (recorded but not used)
- 10 timed `wall_ms` values
- `output_rows` (must match the expected value in §6.6)
- `plan_hash` (must match the local expected value in `/Users/harshkashyap/data/tpch-real-modeling-dataset.csv`)
- Per-cell summary: median, mean, stddev, min, max, p95, CV
- Per-cell raw `read_ns` and `processing_ns` (from the same per-operator walk used locally)

### 8.2 Pilot acceptance criteria (pre-registered)

The pilot must satisfy ALL of the following to proceed to the full matrix. If ANY fails, the protocol is investigated and re-piloted (no auto-pilot-to-matrix).

| # | Criterion | Threshold | Failure action |
|--:|---|---|---|
| P1 | **Correctness** | All 6 cells have `output_rows` matching §6.6 | STOP, investigate (likely SQL or table registration issue) |
| P2 | **No swap** | Process RSS stays below 80% of system RAM throughout all 6 cells | STOP, increase instance size or reduce dataset size |
| P3 | **Plan stability** | `plan_hash` matches the local expected value for all 6 cells | INVESTIGATE: dump the AWS `explain_text` and diff against the local one. Mismatch is informational but a divergent plan breaks the model. |
| P4 | **Runtime stability** | Per-cell CV < 0.30 for all 6 cells | VARIANCE INVESTIGATION: re-run the cell with 5 more warmups and check. If still > 0.30, this cell is exploratory-only. |
| P5 | **Prediction accuracy** (cohort) | Cohort-mean MAPE on the 6 cells < 15% | STOP, investigate (likely environment effect) |
| P6 | **No process failures** | All 60 timed runs (6 cells × 10 reps) succeed | STOP, investigate (DataFusion error, OOM, segfault) |
| P7 | **Timing sanity** | `wall_ns` is positive, finite, and < 10× the local baseline for all 6 cells | INVESTIGATE: a 10× slowdown vs local is real; an unrealistic one (e.g. 1000×) is a protocol bug. |

All 7 must pass for the pilot to proceed to the full matrix.

### 8.3 Pilot decision tree (pre-registered)

```
Pilot 6 cells complete
   │
   ├─ P1 Correctness:    FAIL → STOP / re-pilot
   ├─ P2 No swap:        FAIL → STOP / re-pilot
   ├─ P3 Plan stable:    FAIL → INVESTIGATE
   ├─ P4 CV < 0.30:      FAIL → re-run with +5 warmups
   ├─ P5 MAPE < 15%:     FAIL → STOP / re-pilot
   ├─ P6 No failures:    FAIL → STOP / re-pilot
   └─ P7 Timing sane:    FAIL → INVESTIGATE
       │
       ▼
   All PASS → proceed to full 30-cell matrix
```

---

## 9. Acceptance Criteria (Pre-Registered, Locked)

### 9.1 Primary cells (confirmatory)

For each of the 6 primary cells:

- **P-MAPE**: per-cell MAPE = mean over the 10 timed runs of |predicted − observed| / observed, where predicted = `expm1(β₀ + β_read · log1p(read_ns) + β_proc · log1p(processing_ns))` using the FROZEN local coefficients and observed = `expm1(wall_ns)` from the timed run.
- **P-CV**: per-cell CV = `stddev(observed) / mean(observed)` over the 10 timed runs.
- **P-plan**: per-cell plan_hash must match the local expected value in `/Users/harshkashyap/data/tpch-real-modeling-dataset.csv`.
- **P-output**: per-cell `output_rows` must match §6.6.
- **P-swap**: per-cell process RSS must stay below 80% of system RAM.

### 9.2 Cohort-level pass criteria (confirmatory)

- **C-MAPE**: cohort-mean MAPE across the 6 primary cells < 10%.
- **C-count**: at least 5 of the 6 cells must have P-MAPE < 15% (i.e. at most 1 cell may "fail" while still being cohort-pass).
- **C-CV**: at least 5 of the 6 cells must have P-CV < 0.30.
- **C-plan**: at least 5 of the 6 cells must have matching plan_hash.
- **C-output**: all 6 cells must have correct `output_rows`.
- **C-swap**: all 6 cells must have no swap.

**Overall pass criterion:** all 6 cohort criteria (C-MAPE, C-count, C-CV, C-plan, C-output, C-swap) must be satisfied.

**Overall fail criterion:** any of C-MAPE, C-plan, C-output, C-swap fails.

### 9.3 What "fail" means

- If the cohort fails C-MAPE (MAPE ≥ 10%): the local model does not transfer cleanly. The next step is to investigate which primary cells fail, whether the failure is systematic (e.g. all SF20 fails → environment scaling issue) or query-specific (e.g. Q9 fails → join cost in AWS differs). The next-phase task is an environment-aware model (Local vs AWS indicator), not a refit of the local β's.
- If the cohort fails C-plan (plan_hash mismatch on >1 cell): the AWS DataFusion 50.3.0 is producing different plans. Likely a config issue (target_partitions not actually 1, different default optimizer, etc.). STOP and re-pilot with explicit config dump.
- If the cohort fails C-output (any cell has wrong output_rows): DataFusion is producing wrong results. STOP and investigate.
- If the cohort fails C-swap: the instance is too small. Re-pilot with `m5.8xlarge`.

---

## 10. Required Primary Table (Pre-Registered, Empty)

This table is the **primary deliverable** of the AWS-02 transfer test. The values will be populated in AWS-03.

| # | Query | SF | n_timed | Observed median wall (s) | Predicted wall (s) | APE (%) | CV | Plan hash match | Output rows match | Swap? | Status |
|--:|---|---:|---:|---:|---:|---:|---:|:-:|:-:|:-:|---|
| 1 | Q1  | 1   | 10 | — | — | — | — | — | — | — | TBD |
| 2 | Q1  | 10  | 10 | — | — | — | — | — | — | — | TBD |
| 3 | Q1  | 20  | 10 | — | — | — | — | — | — | — | TBD |
| 4 | Q9  | 1   | 10 | — | — | — | — | — | — | — | TBD |
| 5 | Q9  | 10  | 10 | — | — | — | — | — | — | — | TBD |
| 6 | Q9  | 20  | 10 | — | — | — | — | — | — | — | TBD |

Primary metric: **MAPE < 15%** per cell. Cohort: **mean MAPE < 10% across the 6 cells**, with **at least 5 of 6 cells** passing the 15% per-cell threshold.

---

## 11. Required Primary Decision Tree (Pre-Registered)

```
AWS pilot (6 primary cells) starts
   │
   ▼
Correctness (output_rows match §6.6)?
   ├── NO → STOP / re-pilot (P1)
   └── YES
        ▼
Swap detected?
   ├── YES → STOP / re-pilot (P2)
   └── NO
        ▼
Plan hash matches local expected?
   ├── NO (any cell) → INVESTIGATE (P3) — explain-text diff
   └── YES
        ▼
CV < 0.30 in all 6 cells?
   ├── NO (any cell) → re-run that cell with +5 warmups (P4)
   └── YES
        ▼
Cohort MAPE < 10% AND ≥5/6 cells < 15% MAPE?
   ├── NO → STOP / re-pilot (P5)
   └── YES
        ▼
All 60 timed runs succeeded?
   ├── NO → STOP / re-pilot (P6)
   └── YES
        ▼
Timing sanity (P7)? → proceed to full 30-cell matrix
```

---

## 12. Statistical Metrics (Pre-Registered Definitions)

| Metric | Definition | Units |
|---|---|---|
| `MAPE` | `mean_over_runs_of(|predicted_run - observed_run| / observed_run) × 100`, where `predicted_run` uses the FROZEN local coefficients applied to the per-run `read_ns` and `processing_ns` from the AWS timed runs | % |
| `RMSE` | `sqrt(mean_over_runs_of((predicted_run - observed_run)²))` | ns |
| `MAE` | `mean_over_runs_of(|predicted_run - observed_run|)` | ns |
| `R²` | `1 - SS_res / SS_tot` where SS_res = sum of squared residuals (predicted − observed) and SS_tot = sum of squared deviations from the mean of observed | unitless [0, 1] |
| `log-R²` | same as R² but on log space (`log1p(observed)`, `log1p(predicted)`) | unitless [0, 1] |
| `log-RMSE` | `sqrt(mean_over_runs_of((log1p(predicted) - log1p(observed))²))` | log ns |
| `Median APE` | `median_over_runs_of(|predicted - observed| / observed) × 100` | % |
| `Max APE` | `max_over_runs_of(|predicted - observed| / observed) × 100` | % |
| `CV` | `stddev(observed) / mean(observed)` over the timed runs | unitless (lower is better) |

For the **primary** cell-level comparison, MAPE is the primary metric. The other metrics are reported for completeness.

---

## 13. Exclusion Rules (Pre-Registered, Locked)

Nine exclusion rules, each with explicit trigger, action, and reporting.

| # | Rule | Trigger | Action | Reporting | Confirmatory? |
|--:|---|---|---|---|:-:|
| E1 | **plan_hash mismatch** | per-cell `plan_hash` ≠ local expected value in `tpch-real-modeling-dataset.csv` | **Flag the cell**; do NOT exclude by default. Investigate the cause (EXPLAIN-text diff). Cell is INCLUDED in primary analysis UNLESS the cause is a true plan difference (different join order, different scan strategy) — that determination is made BEFORE unblinding and is documented as a deviation. | Cell marked `PLAN_MISMATCH_<reason>` in the audit log | No (per-cell) |
| E2 | **swap detected** | process RSS > 80% of system RAM OR `dmesg` shows OOM-kill OR swap-in/out > 0 | **Exclude the cell** entirely. Replace with a `RE_RUN_AFTER_INSTANCE_UPGRADE` flag. | Cell marked `EXCLUDED_SWAP` in the audit log | Yes (exclusion before analysis) |
| E3 | **output_rows mismatch** | per-cell `output_rows` ≠ expected value in §6.6 | **Stop the protocol** for the affected cell (or all cells if the issue is systematic). Investigate. | Cell marked `OUTPUT_MISMATCH` in the audit log; investigation log required | Yes (exclusion before analysis) |
| E4 | **CV > 0.30** | per-cell CV > 0.30 over the 10 timed runs | **Flag the cell**; re-run with 5 additional warmups. If CV still > 0.30, the cell is exploratory-only (NOT in primary pass/fail). | Cell marked `HIGH_VARIANCE` in the audit log | No (high-CV cells are exploratory) |
| E5 | **failed process** | DataFusion error, segfault, OOM-kill, or any other non-recoverable failure on a timed run | **Exclude the affected run** (not the cell). Recompute summary from the remaining 9 timed runs. If 5+ runs fail, exclude the cell. | Run marked `RUN_FAILED_<error>`; cell marked `CELL_PARTIAL_FAILURE` if applicable | Yes (per-run exclusion) |
| E6 | **timeout** | single timed run > 600 s (10 minutes) | **Abort the run**; mark the cell as `TIMEOUT`; treat the cell as `EXCLUDED_TIMEOUT`. | Cell marked `EXCLUDED_TIMEOUT` | Yes (exclusion before analysis) |
| E7 | **missing instrumentation** | `MetricsSet` returns None for the per-operator walk OR `read_ns = processing_ns = 0` for a cell | **Exclude the cell** with `EXCLUDED_NO_INSTRUMENTATION`. | Cell marked `EXCLUDED_NO_INSTRUMENTATION` | Yes |
| E8 | **malformed result** | CSV row missing required fields, or `read_ns + processing_ns < 0`, or `output_rows < 0`, or any other schema violation | **Exclude the affected row** (not the cell); recompute summary. | Row marked `MALFORMED` | Yes (per-row exclusion) |
| E9 | **missing operator timing** | `read_ns`, `processing_ns`, or `wall_ns` is NULL or 0 for the cell | **Exclude the cell** with `EXCLUDED_MISSING_TIMING`. | Cell marked `EXCLUDED_MISSING_TIMING` | Yes |

### 13.1 Exclusion log (mandatory)

Every excluded run/cell is logged to `Level2/research/experiments/aws/AWS-03-EXCLUSION-LOG.md` (created in AWS-03, not pre-registered) with:
- (query, SF) cell id
- rule that triggered (E1..E9)
- raw `wall_ns`, `read_ns`, `processing_ns`, `output_rows`
- AWS `explain_text` and `plan_hash`
- investigation notes

No exclusion is ever silent. No exclusion is post-hoc invented (i.e. a rule not in E1..E9).

---

## 14. Outlier Handling (Pre-Registered, Locked)

- **Outlier rule:** 3 × IQR (inter-quartile range) within the 10 timed runs of a single cell.
- **Action:** flag, NOT delete. The outlier runs are reported in the per-cell audit log with their raw `wall_ns` and their `predicted_run`.
- **Effect on analysis:** the per-cell summary is the MEDIAN of the 10 timed runs (not the mean), so the per-cell summary is robust to a single 3-IQR outlier. The reported MAPE is the **mean of the per-run APEs** (not the APE of the median), so the MAPE is sensitive to outliers by design.
- **Re-runs:** outliers are NOT re-run. The 10 runs are the canonical set.

This is consistent with the v3 plan and the published Phase 6 outlier handling.

---

## 15. AWS-Trained Model (Secondary Analysis)

After the primary transfer test, fit the same 2-feature log-log model using the AWS observations only. Report:

- β₀, β_read, β_proc (point estimates)
- 95% confidence intervals (bootstrap, 10,000 resamples; same methodology as AWS-01)
- in-sample log-R², log-RMSE, MAPE

This is **secondary** and does NOT modify the primary transfer result. It is reported as `EXPLORATORY` and labeled accordingly.

---

## 16. Combined Model (Secondary Analysis)

Fit a 2-feature log-log model on the combined Local + AWS dataset (60 cells = 30 local + 30 AWS) with an environment indicator:

$$
\log\bigl(1 + T_{\text{wall}}\bigr) \;=\; \beta_0 \;+\; \beta_{\text{read}} \cdot \log\bigl(1 + T_{\text{read}}\bigr) \;+\; \beta_{\text{proc}} \cdot \log\bigl(1 + T_{\text{processing}}\bigr) \;+\; \beta_{\text{env}} \cdot \mathbb{1}[\text{env}=\text{AWS}]
$$

This is the **environment-aware** model. The hypothesis H₅ is that the environment indicator β_env is small (|β_env| < 0.1 in log space).

This is **secondary** and reported as `EXPLORATORY`.

---

## 17. Per-Query and Per-Scale-Factor Analyses (Exploratory)

Per-query (Q1, Q3, Q6, Q9, Q18) and per-scale-factor (SF1..SF20) breakdowns are computed for the full 30-cell matrix and reported with `EXPLORATORY` labels. They are NOT used to modify the primary pass/fail decision.

The per-SF analysis investigates whether prediction error changes systematically with scale factor (e.g. the local model under-predicts at higher SF; see AWS-01 §8). If AWS shows a different pattern, it is reported as an observation, not a finding to redefine H₀.

---

## 18. Plan-Hash Analysis

Every (query, SF) cell records the AWS `plan_hash`. This is compared against the local expected value in `tpch-real-modeling-dataset.csv`. A `query × scale_factor` matrix is produced with cells marked `MATCH` or `MISMATCH` (with reason).

Plan-hash mismatch is **not** automatically evidence of model failure (per E1). The cause is investigated separately.

---

## 19. Bootstrap (Pre-Registered Methodology)

- 10,000 bootstrap resamples at the cell level (with replacement).
- Closed-form OLS refit on each resample.
- Confidence intervals: 2.5th and 97.5th percentiles of the bootstrap distribution.
- This is the **same** methodology used for the local 9A-16 refit (see `aws01_real_model_validation.py`).
- Computed for: β₀, β_read, β_proc, MAPE.

The bootstrap is computed on:
- The 30 local cells (already done in AWS-01).
- The 30 AWS cells (post-AWS-02).
- The 60 combined cells (post-AWS-02).

This allows a clean comparison of the bootstrap distributions across environments.

---

## 20. Multiple Comparisons

The **6 primary cells** are the confirmatory comparisons. Holm-Bonferroni correction is applied to any inferential statistic computed per primary cell (e.g. the per-cell MAPE being < 15% is a one-sided test; the effective per-comparison α is 0.05/6 ≈ 0.0083).

The **24 exploratory cells** are NOT subject to Holm-Bonferroni (they are exploratory). They are reported with raw (uncorrected) confidence intervals.

The boundary between CONFIRMATORY and EXPLORATORY is fixed in §4 and §5.

---

## 21. AWS-Stopping Rules and Pilot Decision Tree

The pilot decision tree is in §8.3. The full stopping rules:

- **Stop after pilot** if any of P1, P2, P5, P6 fails.
- **Stop the full matrix** if more than 2 cells fail the per-cell 15% MAPE threshold (i.e. the cohort is failing).
- **Stop on OOM or repeated failure** if 3 consecutive timed runs fail with the same error.
- **Always document the stop** in the audit log.

There is **no** "stop because the result is bad and we want to redo it differently" — the pre-registration is locked.

---

## 22. Budget (Pre-Registered Planning Estimate)

Per the v3 plan, the estimated AWS spend is a **planning estimate**, not actual cost. The estimate is recorded here as a reference for the user; the actual cost depends on the user's AWS account and is not under the agent's control.

| Item | Estimate |
|---|---:|
| m5.4xlarge on-demand, us-west-1, ~6 hours | ~$8-12 USD |
| 100 GB gp3 EBS, ~6 hours | ~$0.30 USD |
| Data egress | ~$0 (no cross-region transfer) |
| S3 storage (if used, ~20 GB) | ~$0.50 USD/month |
| **Total estimated** | **~$10-15 USD** |

The actual cost will be tracked in `Level2/research/experiments/aws/AWS-03-COST-LOG.md` (created in AWS-03). The agent will NOT spend more than $20 USD without explicit user approval.

If the actual cost approaches the budget cap, the agent STOPS and asks the user.

---

## 23. Deviations Policy (Pre-Registered)

Any deviation from this pre-registration is documented in `Level2/research/experiments/aws/AWS-03-DEVIATIONS.md` (created in AWS-03) BEFORE any analysis is unblinded. The deviation record includes:
- The §-number of the pre-registered rule being deviated from.
- The reason for the deviation.
- The analysis implication (does the deviation affect the primary result?).
- The user sign-off (in writing, in the chat session log).

A deviation that affects the primary result invalidates the primary analysis. The user is informed.

---

## 24. Reproducibility

To reproduce this pre-registration:
```
git log --oneline | grep 6a09a70   # the 9A-16 commit that contains the local data + harness
git show 6a09a70:Level2/research/experiments/aws/AWS-02-PREREGISTRATION.md
```

To reproduce the local baseline (used as the frozen model in §3):
```
python3.11 Level2/tpch-benchmark/scripts/refit_model_a.py \
    /Users/harshkashyap/data/tpch-real-modeling-dataset.csv
```

This produces the exact β₀, β_read, β_proc values frozen in §3.

To reproduce the local 5-fold LOOQ (which the AWS 5-fold LOOQ is compared against):
```
python3.11 Level2/tpch-benchmark/scripts/aws01_real_model_validation.py
```

The AWS pilot and full matrix use the **same harness code** as the local 30-cell run, compiled with the same Rust toolchain. The DataFusion version is pinned to 50.3.0 in `Cargo.lock`.

---

## 25. Sign-off Section

This pre-registration is **DRAFT** until the user signs off. The pre-registration must be committed to Git BEFORE the AWS pilot is launched.

| # | Item | Status | Sign-off date |
|--:|---|:-:|---|
| 1 | Primary hypothesis frozen | ✅ | 2026-08-27 (in this draft) |
| 2 | Primary cells frozen (6 cells) | ✅ | 2026-08-27 |
| 3 | Exploratory cells defined (24 cells) | ✅ | 2026-08-27 |
| 4 | Local coefficients frozen (β₀=+0.0272, β_read=+0.9621, β_proc=+0.0385) | ✅ | 2026-08-27 |
| 5 | MAPE < 15% threshold frozen | ✅ | 2026-08-27 |
| 6 | CV < 0.30 threshold frozen | ✅ | 2026-08-27 |
| 7 | Plan-hash rule frozen (E1) | ✅ | 2026-08-27 |
| 8 | Correctness rule frozen (E3) | ✅ | 2026-08-27 |
| 9 | Swap rule frozen (E2) | ✅ | 2026-08-27 |
| 10 | Outlier rule frozen (3×IQR, flag-not-delete) | ✅ | 2026-08-27 |
| 11 | Bootstrap method frozen (10,000 resamples, same as AWS-01) | ✅ | 2026-08-27 |
| 12 | Multiple-comparison method frozen (Holm-Bonferroni, k=6) | ✅ | 2026-08-27 |
| 13 | Run counts reconciled (2 warmup + 10 timed per cell; 30 cells × 12 = 360 total) | ✅ | 2026-08-27 |
| 14 | Timing protocol frozen (`std::time::Instant`, pre-collect only) | ✅ | 2026-08-27 |
| 15 | AWS configuration defined (m5.4xlarge, us-west-1, Ubuntu 22.04 LTS, DataFusion 50.3.0) | ✅ | 2026-08-27 |
| 16 | Stopping rules defined (post-pilot) | ✅ | 2026-08-27 |
| 17 | Budget recorded (~$10-15 USD planning estimate) | ✅ | 2026-08-27 |
| 18 | No AWS benchmark data collected | ✅ | 2026-08-27 (audit phase) |
| 19 | Document committed to Git | ⏳ PENDING — requires `/commit` from user | — |

The user signs off by:
1. Reading this document.
2. Confirming acceptance (or requesting changes).
3. Typing `/commit` to commit the pre-registration.
4. Authorizing the AWS pilot launch (a separate step, not in AWS-02).

---

## AWS-02 STATUS

```
Primary hypothesis:        FROZEN
Primary cells:            FROZEN (6 cells: Q1, Q9 × SF1, SF10, SF20)
Exploratory cells:        DEFINED (24 cells: Q1, Q9 × SF2/SF5/SF15 + Q3, Q6, Q18 × all 6 SFs)
Local coefficients:       FROZEN (β₀=+0.0272, β_read=+0.9621, β_proc=+0.0385)
MAPE threshold:           FROZEN (15% per cell, 10% cohort-mean)
CV threshold:             FROZEN (0.30 per cell)
Plan-hash rule:           FROZEN (flag-not-exclude by default, E1)
Correctness rule:         FROZEN (E3 — output_rows match §6.6)
Swap rule:                FROZEN (E2 — process RSS < 80% of RAM)
Outlier rule:             FROZEN (3×IQR, flag-not-delete)
Bootstrap:                FROZEN (10,000 resamples, same methodology as AWS-01)
Multiple comparisons:     FROZEN (Holm-Bonferroni, k=6 primary)
Run counts:               RECONCILED (2 warmup + 10 timed per cell; 30 cells × 12 = 360 total)
Timing protocol:          FROZEN (std::time::Instant, pre-collect only)
AWS configuration:        FROZEN (m5.4xlarge, us-west-1, Ubuntu 22.04 LTS, DataFusion 50.3.0)
Stopping rules:           FROZEN
Budget:                   RECORDED (~$10-15 USD planning estimate)
AWS benchmark data:       NOT COLLECTED
Document committed:        NOT YET (awaiting /commit)
```

**STOPPING per the AWS-02 spec.** Do not begin the AWS pilot before:
1. The user signs off on this pre-registration.
2. The pre-registration is committed to Git (`/commit`).
3. The user explicitly authorizes the AWS pilot launch.

---

## Acceptance criteria checklist (pre-AWS-execution)

- [x] Primary hypothesis frozen
- [x] Primary cells frozen
- [x] Exploratory cells defined
- [x] Local coefficients frozen
- [x] MAPE threshold frozen
- [x] CV threshold frozen
- [x] Plan-hash rule frozen
- [x] Correctness rule frozen
- [x] Swap rule frozen
- [x] Outlier rule frozen
- [x] Bootstrap method frozen
- [x] Multiple-comparison method frozen
- [x] Run counts reconciled
- [x] Timing protocol frozen
- [x] AWS configuration defined
- [x] Stopping rules defined
- [x] Budget recorded
- [x] No AWS benchmark data collected
- [ ] Document committed to Git (awaiting `/commit`)
- [ ] User sign-off on the pre-registration

---

## Version Control

| Item | Value |
|---|---|
| Pre-registration version | v1.0 (draft) |
| Git commit hash BEFORE AWS execution | `6a09a70` (in `Level2/research/experiments/aws/AWS-01-REAL-MODEL-VALIDATION.md`) |
| Timestamp | 2026-08-27 19:30 IST |
| DataFusion version | 50.3.0 |
| Rust toolchain | stable, 1.80+ (same as local 9A-16) |
| `tpch-benchmark` harness version | commit `6a09a70` |
| AWS region | `us-west-1` |
| AWS instance type | `m5.4xlarge` (primary) / `m5.8xlarge` (alt if P2 swap issue) |
| AMI | Ubuntu 22.04 LTS |
