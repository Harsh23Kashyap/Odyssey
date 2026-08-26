#!/usr/bin/env python3.11
"""9A-16 / Phase 9B — Refit Model A on real TPC-H data.

Reads the 30-cell modeling dataset produced by `tpch_model_input` and
fits the same closed-form OLS that the original Phase 6 used:

    log1p(wall_ns) = β₀ + β_read · log1p(read_ns) + β_proc · log1p(processing_ns)

Comparison vs the published (synthetic-derived) β₀=-1.5085, β_read=0.6393,
β_proc=0.3632: this is the methodological finding for Phase 9B.

Usage: python3.11 refit_model_a.py <path-to-30cell-csv>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# Published (synthetic-derived) coefficients from
# Level2/research/models/regression/tables/01_baseline_3term_coefficients.json
# (now quarantined to SYNTHETIC_DO_NOT_USE; the numbers are still cited here
# for the synthetic-vs-real comparison).
SYNTHETIC_BETAS = {
    "intercept": -1.5085,
    "log_read": 0.6393,
    "log_processing_sum": 0.3632,
    "in_sample_r2": 0.9976,
    "loocv_r2": 0.9919,
    "mape_pct": 9.01,
}


def fit_ols(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, dict]:
    """Closed-form OLS via the normal equations; returns (β, stats)."""
    # β = (X'X)^-1 X'y
    XtX = X.T @ X
    Xty = X.T @ y
    # Slightly regularize to avoid singular matrices in degenerate cases.
    XtX += np.eye(XtX.shape[0]) * 1e-12
    beta = np.linalg.solve(XtX, Xty)
    y_pred = X @ beta
    residuals = y - y_pred
    n, p = X.shape
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot
    # MAPE on raw ns: expm1 to invert the log1p
    y_raw = np.expm1(y)
    y_pred_raw = np.expm1(y_pred)
    mape_pct = float(np.mean(np.abs(y_pred_raw - y_raw) / np.maximum(y_raw, 1.0))) * 100.0
    # Adjusted R²
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - p - 1)
    return beta, {
        "n": n,
        "p": p,
        "r2": r2,
        "adj_r2": adj_r2,
        "mape_pct": mape_pct,
        "log_rmse": float(np.sqrt(ss_res / n)),
    }


def main(csv_path: str) -> int:
    df = pd.read_csv(csv_path)
    expected_cols = {
        "query_id", "scale_factor", "n_timed", "wall_ns_median",
        "log_read", "log_decode", "log_scan", "log_repartition", "log_join",
        "log_aggregate", "log_light_proc_phase_ns", "n_joins", "log_output_rows",
        "log_wall_ns_median", "query_id_Q1", "query_id_Q6", "query_id_Q3",
        "query_id_Q9", "log_scale_factor", "read_ns", "processing_ns",
        "output_rows", "plan_hash",
    }
    missing = expected_cols - set(df.columns)
    if missing:
        print(f"ERROR: missing columns in {csv_path}: {missing}", file=sys.stderr)
        return 1

    print(f"Loaded {len(df)} cells from {csv_path}")
    print(df[["query_id", "scale_factor", "wall_ns_median", "read_ns", "processing_ns", "output_rows"]].to_string(index=False))
    print()

    # The 9A-16 plan_walk emits `read_ns` and `processing_ns` as raw ns.
    # The legacy published (synthetic) model uses `log1p(processing_sum)`
    # where processing_sum = repartition + join + aggregate + light_proc.
    # In 9A-16 we collapsed these into a single `processing_ns` (sum of all
    # non-DataSourceExec elapsed_compute). The 9B refit on real data uses
    # this collapsed feature as the `log_processing_sum` approximation;
    # a future 9A-15+ refinement can re-bucket into 4 sub-features.
    y = df["log_wall_ns_median"].to_numpy(dtype=float)
    log_read = np.log1p(df["read_ns"].to_numpy(dtype=float))
    log_processing = np.log1p(df["processing_ns"].to_numpy(dtype=float))

    # Intercept + 2 features (matches the published A_3term_mentor form)
    X = np.column_stack([np.ones_like(log_read), log_read, log_processing])
    beta, stats = fit_ols(X, y)

    print("=" * 60)
    print("Real-data Model A refit (closed-form OLS, n={}, p={})".format(stats["n"], stats["p"]))
    print("=" * 60)
    print(f"  intercept (β₀)              = {beta[0]: .4f}")
    print(f"  log_read (β_read)         = {beta[1]: .4f}")
    print(f"  log_processing_sum (β_proc) = {beta[2]: .4f}")
    print()
    print(f"  in-sample log-R²         = {stats['r2']:.4f}")
    print(f"  in-sample adj log-R²     = {stats['adj_r2']:.4f}")
    print(f"  in-sample log-RMSE       = {stats['log_rmse']:.4f}")
    print(f"  in-sample MAPE (raw ns)  = {stats['mape_pct']:.2f} %")
    print()

    print("=" * 60)
    print("Synthetic-vs-Real comparison (synthetic from Jul 2026 commit f070386)")
    print("=" * 60)
    print(f"{'parameter':<30} {'synthetic':>12} {'real':>12} {'delta':>12}")
    for name, syn, real in [
        ("intercept (β₀)",            SYNTHETIC_BETAS["intercept"],        beta[0]),
        ("log_read (β_read)",         SYNTHETIC_BETAS["log_read"],          beta[1]),
        ("log_processing_sum (β_proc)", SYNTHETIC_BETAS["log_processing_sum"], beta[2]),
    ]:
        delta = real - syn
        print(f"{name:<30} {syn:>+12.4f} {real:>+12.4f} {delta:>+12.4f}")
    print()
    print(f"{'metric':<30} {'synthetic':>12} {'real':>12}")
    print(f"{'in-sample log-R²':<30} {SYNTHETIC_BETAS['in_sample_r2']:>12.4f} {stats['r2']:>12.4f}")
    print(f"{'MAPE (%)':<30} {SYNTHETIC_BETAS['mape_pct']:>12.4f} {stats['mape_pct']:>12.4f}")
    print()

    print("=" * 60)
    print("Interpretation (per the user's 9A-00 direction)")
    print("=" * 60)
    print(
        "Per the user's direction, the new real β's are NOT expected to match the\n"
        "synthetic ones. The published β's were fit on fabricated data; the new β's\n"
        "are fit on real DataFusion 50.3.0 measurements of real TPC-H Parquet. A\n"
        "different β_read (e.g. 0.72 or 0.55) is a legitimate result, not a failure.\n"
        "The 'synthetic vs real' comparison is a methodological finding (synthetic\n"
        "data is misleading for cost-model training), not a refutation of the cost-model\n"
        "framework."
    )
    print()

    # Write JSON output for the doc / paper to consume.
    out_path = Path(csv_path).with_suffix(".betas.json")
    out = {
        "n_cells": stats["n"],
        "intercept": float(beta[0]),
        "log_read": float(beta[1]),
        "log_processing_sum": float(beta[2]),
        "in_sample_log_r2": stats["r2"],
        "in_sample_log_rmse": stats["log_rmse"],
        "in_sample_mape_pct": stats["mape_pct"],
        "synthetic_for_comparison": SYNTHETIC_BETAS,
    }
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <30cell.csv>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
