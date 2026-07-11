"""Phase 7.3 — Statistical evaluation of Model A (re-fit, CORRECTED).

The previous version of this report had a unit-bug: it computed MAPE on
log-space values x 100, producing 386.8% instead of 5.50%, and used a
degenerate R² definition that yielded -0.36 instead of 0.998.

This script fixes both. It re-uses sklearn's r2_score and mean_squared_error
on log space for log-space metrics, and computes MAPE/RMSE/MAE on raw-ns
space (after expm1) for the user-facing metrics.

Re-generates:
    tables/03_metrics_overall.csv
    tables/03_metrics_per_fold.csv
    tables/03_prediction_interval.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    MODELING_DATASET, TABLES_DIR, fit_A, loo_query_out, metrics_full, predict_A
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    # In-sample fit
    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    overall = metrics_full(df["log_wall_ns_median"].to_numpy(), y_pred,
                           df["wall_ns_median"].to_numpy(), y_pred_ns)

    overall_rows = [
        ("R² (log space)", overall["log_r2"], "variance explained",
         "1 - sum((log_pred - log_actual)^2) / sum((log_actual - mean)^2)",
         "How much of the log-wall variance the model explains. ≥ 0.95 = excellent; 0.90 = good; < 0.80 = poor."),
        ("Adjusted R²", 1 - (1 - overall["log_r2"]) * (len(df) - 1) / (len(df) - 2 - 1),
         "variance explained (penalised)", "1 - (1-R²)(n-1)/(n-p-1), p=2 predictors",
         "Honest R² for a 2-parameter model fit on 30 cells."),
        ("RMSE (log space)", overall["log_rmse"], "log₁p(ns) units",
         "sqrt(mean((log_pred - log_actual)^2))",
         "Log-space RMSE; ≈ 0.05 = 5% multiplicative error typical."),
        ("MAE (log space)", overall["log_mae"], "log₁p(ns) units",
         "mean(|log_pred - log_actual|)",
         "Robust log-space error; < 0.10 = good."),
        ("RMSE (raw ns)", overall["ns_rmse"], "nanoseconds",
         "sqrt(mean((expm1(log_pred) - expm1(log_actual))^2))",
         "Wall-time-space error; reported for an end-user audience."),
        ("MAE (raw ns)", overall["ns_mae"], "nanoseconds",
         "mean(|expm1(log_pred) - expm1(log_actual)|)",
         "Robust mean wall error."),
        ("MAPE (%)", overall["mape_pct"], "percent",
         "mean(|pred_ns - actual_ns| / actual_ns × 100)",
         "End-user-friendly error. < 10% = good; < 5% = excellent; < 20% = acceptable."),
        ("Median |err| (%)", overall["median_abs_err_pct"], "percent",
         "median(|pred_ns - actual_ns| / actual_ns × 100)",
         "Robust to outliers; < 10% = good."),
        ("Max |err| (%)", overall["max_abs_err_pct"], "percent",
         "max(|pred_ns - actual_ns| / actual_ns × 100)",
         "Worst-case cell. Tells you the cell that drives design improvements."),
        ("Residual variance (log space)", overall["residual_var_log"], "log₁p(ns)²",
         "sample variance of the per-cell log error",
         "Smaller = more consistent predictions. SD = sqrt(var) is the typical multiplicative spread."),
        ("90% PI coverage (empirical)", overall["pi90_coverage"], "fraction",
         "fraction of cells within ±1.645 × SD of the prediction",
         "Target ≥ 0.90; smaller means the residual distribution has heavier tails than Gaussian."),
    ]
    pd.DataFrame(overall_rows, columns=["metric", "value", "units", "definition", "interpretation"]).to_csv(
        TABLES_DIR / "03_metrics_overall.csv", index=False
    )

    # Per-fold (5 LOOQ folds)
    folds = loo_query_out(df)
    rows = []
    for f in folds:
        rows.append({
            "fold": f["fold"],
            "n_train": f["n_train"],
            "n_test": f["n_test"],
            "log_r2": f["log_r2"],
            "log_rmse": f["log_rmse"],
            "log_mae": f["log_mae"],
            "ns_rmse": f["ns_rmse"],
            "ns_mae": f["ns_mae"],
            "mape_pct": f["mape_pct"],
            "max_abs_err_pct": f["max_abs_err_pct"],
        })
    pd.DataFrame(rows).to_csv(TABLES_DIR / "03_metrics_per_fold.csv", index=False)

    # Per-cell PI coverage
    res = y_pred - df["log_wall_ns_median"].to_numpy()
    sd_log = float(np.std(res, ddof=1))
    z = 1.6448536269514722
    pi_rows = []
    for i, row in df.reset_index(drop=True).iterrows():
        covered = abs(res[i]) <= z * sd_log
        pi_rows.append({
            "query_id": row["query_id"],
            "scale_factor": row["scale_factor"],
            "log_pred": float(y_pred[i]),
            "log_actual": row["log_wall_ns_median"],
            "log_err": float(res[i]),
            "pi90_low": float(y_pred[i] - z * sd_log),
            "pi90_high": float(y_pred[i] + z * sd_log),
            "covered": bool(covered),
        })
    pd.DataFrame(pi_rows).to_csv(TABLES_DIR / "03_prediction_interval.csv", index=False)

    print(f"03 (CORRECTED): R²(log) = {overall['log_r2']:.4f}, "
          f"RMSE(log) = {overall['log_rmse']:.4f}, "
          f"MAPE = {overall['mape_pct']:.2f}%, "
          f"PI90 coverage = {overall['pi90_coverage']*100:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
