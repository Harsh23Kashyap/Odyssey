# Equations

The final analytical cost equation, with full notation, variable definitions, coefficient interpretations, and modelling assumptions.

## 1. The cost equation (log space)

$$
\hat{y} \equiv \log_1\!\mathrm{p}\!\left(\widehat{wall\_ns}\right) = \beta_0 + \beta_{\mathrm{read}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{read}\right) + \beta_{\mathrm{proc}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{processing\_sum}\right)
$$

The verified coefficients (from `research/models/regression/tables/01_baseline_3term_coefficients.json`):

| Coefficient | Value | Bootstrap 95% CI | P(>0) |
|---|---:|---:|---:|
| $\beta_0$ (intercept) | **−1.5085** | [−1.9120, −1.0714] | 0.000 |
| $\beta_{\mathrm{read}}$ | **0.6393** | [0.6116, 0.6698] | 1.000 |
| $\beta_{\mathrm{proc}}$ | **0.3632** | [0.3431, 0.3865] | 1.000 |

The coefficients sum to **1.0025** (β_read + β_proc = 1.0025), which is consistent with the expected 1:1 wall-vs-input scaling (the model says "wall time scales linearly with read + processing time, in log space").

## 2. The processing-sum sub-equation

The "processing sum" is the **raw-ns** sum of four operator phases, then `log1p`'d:

$$
\mathrm{processing\_sum}_i = \mathrm{expm1}\!\left(\log\_\mathrm{repartition}_i\right) + \mathrm{expm1}\!\left(\log\_\mathrm{join}_i\right) + \mathrm{expm1}\!\left(\log\_\mathrm{aggregate}_i\right) + \mathrm{expm1}\!\left(\log\_\mathrm{light\_proc}_i\right)
$$

where $\log\_\mathrm{light\_proc}_i = \log_1\!\mathrm{p}\!\left(\mathrm{filter} + \mathrm{projection} + \mathrm{coalesce}\right)$ (the "light processing" bucket, which folds Filter, Projection, and CoalesceBatchesExec into one term; this is a Phase 5 decision documented in `research/analysis/edna/phase5/reports/feature-engineering_research.md`).

The `expm1` / `log1p` round-trip is used to convert from log space back to raw-ns space, sum the four phases, then convert back to log space. This avoids the additive bias that would result from summing log-space values directly.

## 3. Inverse transform (raw ns)

For planner integration, the inverse transform is:

$$
\widehat{wall\_ns} = \exp\!\left( \beta_0 + \beta_{\mathrm{read}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{read}\right) + \beta_{\mathrm{proc}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{processing\_sum}\right) \right) - 1
$$

In Excel: `=EXP(-1.5085 + 0.6393*LN(1+read_ns) + 0.3632*LN(1+processing_sum_ns)) - 1`.

In Python (using the recovered `predict.py`):

```python
import sys; sys.path.insert(0, "research/models/validation/code")
from predict import predict_cell_ns, set_coefficients
set_coefficients("research/models/validation/data/refit_coefficients.json")
wall_ns = predict_cell_ns({"read": 5e8, "repartition": 0, "join": 0,
                            "aggregate": 1e8, "filter": 0, "project": 0,
                            "coalesce": 0})
```

## 4. Variable definitions

| Symbol | Definition | Units | Source |
|---|---|---|---|
| $\widehat{wall\_ns}$ | Predicted wall-clock execution time | nanoseconds | inverse of `log1p(wall_ns_median)` |
| $\mathrm{read}$ | Read phase time (parquet read + decompress + decode) | nanoseconds | `time_elapsed_scanning_total` |
| $\mathrm{repartition}$ | Repartition phase time | nanoseconds | `fetch_time + send_time` on `RepartitionExec` |
| $\mathrm{join}$ | Join phase time | nanoseconds | `build_time + probe_time` on `HashJoinExec` |
| $\mathrm{aggregate}$ | Aggregate phase time | nanoseconds | `elapsed_compute` on `AggregateExec` |
| $\mathrm{filter}$ | Filter phase time | nanoseconds | `elapsed_compute` on `FilterExec` |
| $\mathrm{project}$ | Projection phase time | nanoseconds | `elapsed_compute` on `ProjectionExec` |
| $\mathrm{coalesce}$ | CoalesceBatches phase time | nanoseconds | `elapsed_compute` on `CoalesceBatchesExec` |
| $\mathrm{light\_proc}$ | `filter + project + coalesce` | nanoseconds | derived; same as $\log\_\mathrm{light\_proc\_phase\_ns}$ in the dataset |
| $\mathrm{processing\_sum}$ | `repartition + join + aggregate + light_proc` | nanoseconds | derived; the Processing bucket |
| $\beta_0$ | Baseline wall time (Write + scale offset) | log ns | OLS estimate |
| $\beta_{\mathrm{read}}$ | Multiplicative effect of Read on wall | unitless | OLS estimate |
| $\beta_{\mathrm{proc}}$ | Multiplicative effect of Processing on wall | unitless | OLS estimate (joint with β_read) |

## 5. Coefficient interpretations

- **$\beta_0$ = −1.5085** (intercept): the baseline wall time when `log1p(read) = 0` and `log1p(processing_sum) = 0`, i.e., when both are 0 ns. This is $\exp(-1.5085) - 1 = 0.221$ ns — a small but non-zero value, which is the harness's overhead (planning, write, scheduling). The intercept is dominated by the constant overhead and the Write phase.

- **$\beta_{\mathrm{read}}$ = 0.6393** (log_read coefficient): a 1-unit increase in `log1p(read)` (i.e., a multiplicative increase in read time) is associated with a 0.6393-unit increase in `log1p(wall)`. In raw-ns terms, doubling the read time multiplies the wall time by $2^{0.6393} = 1.56$ (a 56% increase in wall for a 100% increase in read).

- **$\beta_{\mathrm{proc}}$ = 0.3632** (log_processing_sum coefficient): a 1-unit increase in `log1p(processing_sum)` is associated with a 0.3632-unit increase in `log1p(wall)`. Doubling the processing time multiplies the wall by $2^{0.3632} = 1.29$ (a 29% increase in wall for a 100% increase in processing).

- **Sum: 1.0025**: a 1% increase in both Read and Processing (geometric mean) is associated with a 1% increase in wall. The model is "calibrated" to the expected 1:1 wall-vs-input scaling.

## 6. Modelling assumptions

1. **Multiplicative cost structure.** The relationship is multiplicative (2× rows → ~1.5× wall, not +10 ms), so we fit in log space. This converts multiplicative cost relationships into additive ones, making the residuals approximately Gaussian and homoscedastic.

2. **OLS on log space, no standardisation.** Features are not standardised. The OLS is closed-form (`np.linalg.lstsq`); results are bit-reproducible given the same input data and seed.

3. **Linear model.** No interactions between log_read and log_processing_sum. The multicollinearity (r=0.81) means the joint estimate is identified but the individual coefficients are biased by the correlation structure. The 1-feature `log_wall ~ log_read` baseline is the honest cost-attribution model.

4. **Random seed = 42.** Used for the bootstrap and any stochastic operations. Re-runs produce identical numbers.

5. **Bootstrap n=1000, 95% CIs.** The CIs are the 2.5th and 97.5th percentiles of the 1000 bootstrap resamples. They exclude 0 for all three coefficients.

6. **Multicollinearity caveat.** r = 0.81 between log_read and log_processing_sum. For prediction, this is fine (log-R² = 0.992). For cost attribution, the β_proc estimate is biased toward zero (negative due to multicollinearity); the 1-feature baseline is the honest model.

7. **Small sample (n=30).** The 30-cell sample is at the edge of statistical power. The model is identified (bootstrap CIs exclude 0) but the mixed-effects σ²_random estimate has wide CIs that the LRT p-value doesn't fully reflect.

## 7. The 1-feature cost-attribution model

For cost attribution (rather than prediction), the 1-feature model is the honest form:

$$
\hat{y} = \alpha_0 + \alpha_{\mathrm{read}} \cdot \log_1\!\mathrm{p}\!\left(\mathrm{read}\right)
$$

with per-query coefficients (Phase 7.10 finding):

| Query | α_0 | α_read | R² |
|---|---:|---:|---:|
| Q1 | −2.79 | 1.06 | 0.9996 |
| Q3 | −1.68 | 1.00 | 0.9999 |
| Q6 | −2.17 | 1.01 | 0.9999 |
| Q9 | −1.34 | 1.00 | 0.9998 |
| Q18 | −0.91 | 0.99 | 0.9998 |

The α_read values are all close to 1.0, confirming the expected 1:1 wall-vs-input scaling. The α_0 values differ across queries, reflecting per-query overhead (the Q18 intercept is the lowest, meaning Q18 has the lowest fixed cost; the Q1 intercept is the highest, meaning Q1 has the highest fixed cost — driven by the single-pass aggregation overhead).

## 8. Notation conventions

- $\hat{}$ denotes a predicted value (e.g., $\widehat{wall\_ns}$ is the predicted wall time).
- $\log_1\!\mathrm{p}$ is the natural-log-of-1-plus-x transform, used for non-negative values.
- $\mathrm{expm1}$ is the inverse: $\exp(x) - 1$.
- $i$ is the cell index; the model is fit on 30 cells $i = 1, \ldots, 30$.
- $\sigma$ denotes sample standard deviation.
- $\chi^2$ is the chi-squared distribution (used in the LRT for mixed-effects).
- $r$ is the Pearson correlation coefficient.
- 95% CIs are 2.5th-97.5th percentiles of the bootstrap distribution.

## 9. Reproducibility

```bash
cd /Users/harshkashyap/Projects/Research/University of Edinburgh/Level2
python3.11 research/models/regression/code/build_dataset.py
python3.11 research/models/regression/code/01_baseline_3term.py
python3.11 research/paper/code/gen_figures.py  # 12 figures
python3.11 research/paper/code/gen_tables.py   # 10 tables
```

All scripts are idempotent. Total wall time: ~3 minutes on M-series.
