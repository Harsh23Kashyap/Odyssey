# Phase 5.10 — Phase 6 Modeling Recommendations

_Generated: 2026-07-06T16:44:06+00:00_

A concrete recipe for the Phase 6 cost-model regression, derived from the
Phase 5 EDA findings. Read this before writing the regression script.

---

## 1. Dataset

Use **`clean/master-benchmark-dataset.csv`** (30 rows × 15 columns) as the primary
input. This is the canonical regression-ready table.

For per-phase timing breakdowns, use **`clean/per-operator-medians.csv`** (1268 rows).
Note this table is **across-SF** for the same query — for per-cell phase timing,
rerun `04_operator_contribution.py` over the per-run CSVs.

For per-run reproducibility / repeatability CV (validation check #6), use the
**`_logs/<cell>.runs.jsonl`** files (Phase 4 outputs).

---

## 2. Feature set (final)

| Feature | Type | Transform | Source |
|---|---|---|---|
| `query_id_Q1` | one-hot | binary | master-benchmark-dataset.csv |
| `query_id_Q6` | one-hot | binary | master-benchmark-dataset.csv |
| `query_id_Q3` | one-hot | binary | master-benchmark-dataset.csv |
| `query_id_Q9` | one-hot | binary | master-benchmark-dataset.csv |
| `query_id_Q18` (reference) | drop | - | master-benchmark-dataset.csv |
| `scale_factor` | continuous | log1p | master-benchmark-dataset.csv |
| `read_phase_ns` | continuous | log1p | per-operator-medians.csv (phase=read) |
| `decode_phase_ns` | continuous | log1p | per-operator-medians.csv (phase=decode) |
| `repartition_phase_ns` | continuous | log1p | per-operator-medians.csv (phase=repartition) |
| `join_phase_ns` | continuous | log1p | per-operator-medians.csv (phase=join) |
| `aggregate_phase_ns` | continuous | log1p | per-operator-medians.csv (phase=aggregate) |
| `light_proc_phase_ns` | continuous | log1p | sum(filter+project+coalesce) |
| `n_joins` | continuous | raw | QUERY_PROFILE (0/0/3/6/2) |
| `output_rows` | continuous | log1p | master-benchmark-dataset.csv |

**Dropped (would leak / multicollinear / weak):**
- `wall_ns_p95`, `wall_ns_std` (multicollinear with target)
- `lineitem_rows` (multicollinear with `scale_factor` at r=1.0)
- `filter`, `project` separately (collapsed to `light_proc`)
- `sort` (Pearson r = -0.10 globally)
- `wall_time median` (target — included as the dependent variable)

---

## 3. Target

`wall_time_ns` from `clean/master-benchmark-dataset.csv`, transformed `log1p(wall_time_ns)`.

Use log-R² as the primary accuracy metric, **matching Level 1 ridge** (R² ≈ 0.81 on log scale). This makes Level 1 ↔ Level 2 comparison fair.

Also compute RMSE / MAPE in original (ns) units for an apples-to-apples benchmark:
- RMSE_target = sqrt(mean((wall_predicted_ns - wall_actual_ns)²))
- MAPE_target = mean(|wall_pred - wall_actual| / wall_actual) × 100%

Phase 8 holds out Q1, Q9 as the test set. Train on the remaining 4 queries × 6 SFs = 24 cells; test on the 6 holdout cells.

---

## 4. Models to fit

In order of complexity:

1. **Mentor 3-term** (baseline — must reproduce Level 1 reported accuracy ±small noise):
   - `log1p(wall) ~ log1p(read_phase_ns) + log1p(repartition_phase_ns + aggregate_phase_ns + join_phase_ns + light_proc_phase_ns) + log1p(write_ns_omitted)`
   - Use only `read` + `processing (sum)` + a constant — this is the form mentor expected.
   - Document R², RMSE, MAPE on the 24-cell train + 6-cell holdout.

2. **Recommended 4-term** (must include Repartition):
   - `log1p(wall) ~ log1p(read_phase_ns) + log1p(repartition_phase_ns) + log1p(join_phase_ns + aggregate_phase_ns + light_proc_phase_ns) + intercept`
   - Hyp: 4-term R² > 3-term R² ≥ 0.05; matches Phase 5.3 / 5.4 / 5.6.

3. **Full EDA-driven 6-term** with interactions:
   - `log1p(wall) ~ query_id_one_hot + scale_factor + read + repartition + join + aggregate + light_proc + n_joins + output_rows + scale_factor × repartition + n_joins × join`
   - Hyp: 6-term R² ≥ 0.92 on the join-heavy cells.

4. **Lasso / ridge** (regularized form):
   - Same 6-term design matrix, drop low-coefficient features.
   - Reports which interactions survive regularization.

---

## 5. Validation protocol

For every model:

- **Train set:** 4 queries × 6 SFs = 24 cells (drop Q1 *or* Q9 as holdout).
- **Test set:** 6 cells (the held-out query × 6 SFs).
- **5-fold CV** within the train set by query (leave-one-query-out).
- Report per-test-cell residuals (especially Q9 SF20).

Reject a model if:
- log-R² on test < 0.6 — fails Phase 8's < 0.81 target.
- MAPE > 50% on Q9 SF20 — fails Phase 5.9's specific Q9 constraint.

---

## 6. Caveats (from Phase 5)

- **Built-in CPU metrics over-count vs wall.** Phase 5.4 shows phase sums can exceed wall by 30–80% on join cells. The model **should not be trained on `wall_actual = sum_phase_actual`** because that target is artificial. Train on the actual `wall_time_ns` from the manifest.
- **Q9 SF20 variance is the worst case.** Any model that fits other cells but has Q9 SF20 with > 100% MAPE has captured the wrong pattern. **Fit with sample weights** = 1 / (CV²) to downweight the noisiest cells, OR exclude Q9 SF20 and document the exclusion.
- **Filter / Project noise.** Even after collapsing to `light_proc`, the global Pearson r is below 0.3. Don't be surprised if `light_proc` is the lowest-coefficient feature.
- **Phase 4 known limitation on `sum_vs_wall`.** Phase 6 metrics should NOT use `sum_vs_wall` as a primary fit criterion; use `wall_time_ns` from manifests only.
- **Don't normalize across cells.** Each cell is one observation; fit the regression globally but treat the 30 cells as independent. If multi-level modeling is desired, use a mixed-effects model with `query_id` as a group — but this is Phase 7+ scope.

---

## 7. Recommended next-step workflow

1. Implement Phase 6 script `01_baseline_3term.py` and report the mentor-spec accuracy.
2. Implement `02_recommended_4term.py` with Repartition term.
3. Compare 3-term vs 4-term on the holdout set.
4. Document a "Repartition matters" finding in the Phase 6 lessons-learned.md.
5. If time permits: `03_6term_interactions.py`.

---

## 8. Quality gate for Phase 6 completion

- [ ] 3-term mentor fit documented (log-R², RMSE, MAPE)
- [ ] 4-term Repartition fit documented
- [ ] 5-fold CV used (leave-one-query-out)
- [ ] Q9 SF20 explicit residual analysis included
- [ ] Holdout (Phase 8) predictions saved to `deliverables/phase6/predictions.csv`
- [ ] Coefficients saved as JSON
- [ ] Residual plot saved as PNG (Phase 8 figure reference)

---

## 9. Looking ahead to Phase 7

If Phase 6 does not reach Phase 8's R² ≥ 0.81 target:
- Add `light_proc` separately (currently collapsed).
- Add per-operator contributions (`HashJoinExec`, `CoalesceBatchesExec`).
- Consider operator interaction features (`hash_join_build_rows × join_phase_ns`).
- Consider measurement uncertainty features (`max_gap_in_cell`, `run_to_run_variance`).

Do **not** add more features until the model is validated against Q9 SF20 — adding noise degrades a model that's already adequate on other cells.
