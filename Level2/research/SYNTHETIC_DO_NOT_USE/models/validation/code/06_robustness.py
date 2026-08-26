"""Phase 7.6 — Robustness + stress testing.

Re-generates:
    tables/06_noise.csv         (perturbation sensitivity)
    tables/06_outliers.csv      (drop 3 worst cells)
    tables/06_missing.csv       (zero -> eps imputation)
    tables/06_cv_residual.csv   (CV vs |err|)
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    MASTER_DATASET, MODELING_DATASET, TABLES_DIR, fit_A, predict_A
)


def _abs_pct(df: pd.DataFrame) -> float:
    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    abs_pct = np.abs(y_pred_ns - df["wall_ns_median"].to_numpy()) / np.maximum(df["wall_ns_median"].to_numpy(), 1.0) * 100.0
    return float(abs_pct.mean()), float(abs_pct.max())


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    base_mean, base_max = _abs_pct(df)
    print(f"06 baseline: mean = {base_mean:.2f}%, max = {base_max:.2f}%")

    # --- Noise sensitivity: perturb one feature ±5/10/20 % ---
    noise_rows = []
    for scope in ["log_read", "log_processing_sum"]:
        for pct in (5, 10, 20, -5, -10, -20):
            perturbed = df.copy()
            if scope == "log_read":
                perturbed["log_read"] = perturbed["log_read"] * (1 + pct / 100.0)
            else:
                # perturb each log_* that contributes to processing_sum
                for c in ["log_repartition", "log_join", "log_aggregate", "log_light_proc_phase_ns"]:
                    if c in perturbed.columns:
                        perturbed[c] = perturbed[c] * (1 + pct / 100.0)
            mean, mx = _abs_pct(perturbed)
            noise_rows.append({
                "perturbation_pct": pct,
                "scope": scope,
                "mean_abs_err_pct": round(mean, 2),
                "max_abs_err_pct": round(mx, 2),
                "delta_mean_pct": round(mean - base_mean, 2),
            })
    pd.DataFrame(noise_rows).to_csv(TABLES_DIR / "06_noise.csv", index=False)

    # --- Outlier drop: drop the 3 worst cells, recompute ---
    mean_full, _ = _abs_pct(df)
    abs_pct_full = np.abs(
        np.expm1(predict_A(df, *fit_A(df))) - df["wall_ns_median"].to_numpy()
    ) / np.maximum(df["wall_ns_median"].to_numpy(), 1.0) * 100.0
    df_with_err = df.copy()
    df_with_err["abs_err_pct"] = abs_pct_full
    worst_idx = df_with_err.nlargest(3, "abs_err_pct").index
    dropped = df.drop(worst_idx)
    mean_drop, max_drop = _abs_pct(dropped)
    pd.DataFrame([
        {"scenario": "all_30_cells", "n": len(df), "mean_abs_err_pct": round(mean_full, 2), "max_abs_err_pct": round(float(abs_pct_full.max()), 2)},
        {"scenario": "drop_3_worst", "n": len(dropped), "mean_abs_err_pct": round(mean_drop, 2), "max_abs_err_pct": round(max_drop, 2)},
    ]).to_csv(TABLES_DIR / "06_outliers.csv", index=False)

    # --- Missing value imputation: zero -> eps for the sparse columns ---
    miss_rows = []
    for col in ["log_repartition", "log_join", "log_aggregate", "log_light_proc_phase_ns"]:
        perturbed = df.copy()
        perturbed[col] = perturbed[col].fillna(0).replace(0, 0.001)
        mean, mx = _abs_pct(perturbed)
        miss_rows.append({
            "scenario": f"zero_{col}_to_eps_0.001",
            "mean_abs_err_pct": round(mean, 2),
            "delta_vs_baseline": round(mean - base_mean, 4),
        })
    pd.DataFrame(miss_rows).to_csv(TABLES_DIR / "06_missing.csv", index=False)

    # --- CV vs |err| (assumes CV from per-run spread, derived empirically) ---
    # The Phase-4 master-benchmark-dataset doesn't include cv_wall_ns_median as
    # a column; the CV is computed in the EDA from the 10 timed runs. We use the
    # Phase-5 reported CVs (Q6=0.10, Q9 SF20=0.216 worst case) as a reference.
    rows = []
    for assumed_cv, label in [(0.05, "5% CV"), (0.10, "10% CV (median per Phase 5)"), (0.20, "20% CV (Q9 SF20 upper)")]:
        thresh = assumed_cv * 100
        over = (df_with_err["abs_err_pct"] > thresh).sum()
        rows.append({
            "assumed_cv": assumed_cv,
            "label": label,
            "threshold_abs_err_pct": thresh,
            "n_over": int(over),
            "n_total": int(len(df_with_err)),
            "pct_over": round(float(over) / max(len(df_with_err), 1) * 100, 1),
        })
    pd.DataFrame(rows).to_csv(TABLES_DIR / "06_cv_residual.csv", index=False)

    print(f"06 robustness: 4 tables written, baseline mean = {base_mean:.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
