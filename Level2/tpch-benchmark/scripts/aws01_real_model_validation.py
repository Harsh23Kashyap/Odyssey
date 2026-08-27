#!/usr/bin/env python3.11
"""AWS-01 — Real-Data Model Validation.

Validates the new real-data Model A baseline recovered during 9A.

Inputs:
    /Users/harshkashyap/data/tpch-real-modeling-dataset.csv  (5×6 = 30 cells)

Outputs (in this script's directory):
    aws01_results.json    — all numeric results
    aws01_pred_vs_actual.png   — Fig 1
    aws01_residual_hist.png    — Fig 2
    aws01_resid_vs_sf.png      — Fig 3
    aws01_mape_by_query.png    — Fig 4
    aws01_mape_by_sf.png       — Fig 5
    aws01_bootstrap_cis.png     — Fig 6
    aws01_read_vs_wall.png     — Fig 7
    aws01_proc_vs_wall.png     — Fig 8
    aws01_corr_heatmap.png      — Fig 9

Run:
    python3.11 aws01_real_model_validation.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------
DATA_CSV = Path("/Users/harshkashyap/data/tpch-real-modeling-dataset.csv")
OUT_DIR = Path(__file__).resolve().parent

# Documented 9A-16 values (for verification)
EXPECTED = {
    "intercept": 0.0272,
    "log_read": 0.9621,
    "log_processing_sum": 0.0385,
    "in_sample_log_r2": 0.9997,
    "in_sample_log_rmse": 0.0198,
    "in_sample_mape_pct": 1.82,
}
TOL = 0.01  # absolute tolerance for β match; relative for R²/MAPE

# Historical (synthetic) reference (frozen, NOT to overwrite)
SYNTHETIC = {
    "intercept": -1.5085,
    "log_read": 0.6393,
    "log_processing_sum": 0.3632,
    "in_sample_r2": 0.9976,
    "loocv_r2": 0.9919,
    "mape_pct": 9.01,
    "loocv_r2_std": 0.0065,
    "mape_pct_std": 5.61,
    "source": "Level2/research/SYNTHETIC_DO_NOT_USE/models/regression/tables/01_baseline_3term_coefficients.json (frozen historical)",
}

QUERIES = ["Q1", "Q3", "Q6", "Q9", "Q18"]
SFS = [1, 2, 5, 10, 15, 20]

# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

def fit_ols(X: np.ndarray, y: np.ndarray) -> dict:
    """Closed-form OLS via normal equations; same math as `refit_model_a.py`.

    Returns dict with β, R², adjusted R², log-RMSE, MAPE (raw ns), log-MAE.
    """
    XtX = X.T @ X
    Xty = X.T @ y
    XtX += np.eye(XtX.shape[0]) * 1e-12  # tiny ridge for numerical safety
    beta = np.linalg.solve(XtX, Xty)
    y_pred = X @ beta
    residuals = y - y_pred
    n, p = X.shape
    ss_res = float(np.sum(residuals**2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot
    adj_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - p - 1)
    log_rmse = float(np.sqrt(ss_res / n))
    log_mae = float(np.mean(np.abs(residuals)))
    y_raw = np.expm1(y)
    y_pred_raw = np.expm1(y_pred)
    mape_pct = float(np.mean(np.abs(y_pred_raw - y_raw) / np.maximum(y_raw, 1.0))) * 100.0
    median_ape_pct = float(np.median(np.abs(y_pred_raw - y_raw) / np.maximum(y_raw, 1.0)) * 100.0)
    max_ape_pct = float(np.max(np.abs(y_pred_raw - y_raw) / np.maximum(y_raw, 1.0)) * 100.0)
    return {
        "beta": beta,
        "y_pred": y_pred,
        "y_pred_raw": y_pred_raw,
        "residuals": residuals,
        "n": n,
        "p": p,
        "r2": r2,
        "adj_r2": adj_r2,
        "log_rmse": log_rmse,
        "log_mae": log_mae,
        "mape_pct": mape_pct,
        "median_ape_pct": median_ape_pct,
        "max_ape_pct": max_ape_pct,
    }


def design_matrix(log_read: np.ndarray, log_proc: np.ndarray) -> np.ndarray:
    """Intercept + 2 features. log_read and log_proc are already log1p(ns)."""
    return np.column_stack([np.ones_like(log_read), log_read, log_proc])


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main() -> int:
    if not DATA_CSV.exists():
        print(f"ERROR: data CSV not found at {DATA_CSV}", file=sys.stderr)
        return 1

    # --- Load dataset ---------------------------------------------------
    df = pd.read_csv(DATA_CSV)
    print(f"Loaded {len(df)} cells from {DATA_CSV}")

    # Coverage table (Table 1)
    coverage = []
    for q in QUERIES:
        for sf in SFS:
            row = df[(df.query_id == q) & (df.scale_factor == sf)]
            if len(row) == 0:
                coverage.append({"query": q, "sf": sf, "present": False})
            else:
                r = row.iloc[0]
                coverage.append({
                    "query": q,
                    "sf": sf,
                    "present": True,
                    "wall_ns": int(r.wall_ns_median),
                    "read_ns": int(r.read_ns),
                    "processing_ns": int(r.processing_ns),
                    "output_rows": int(r.output_rows),
                    "n_timed": int(r.n_timed),
                })
    missing = [c for c in coverage if not c["present"]]
    if missing:
        print(f"ERROR: missing cells: {missing}", file=sys.stderr)
        return 1
    print(f"Coverage OK: all 30 cells present (5 queries × 6 SFs).")

    # --- Build design matrix -------------------------------------------
    y = df["log_wall_ns_median"].to_numpy(dtype=float)
    log_read = np.log1p(df["read_ns"].to_numpy(dtype=float))
    log_proc = np.log1p(df["processing_ns"].to_numpy(dtype=float))
    X = design_matrix(log_read, log_proc)

    # --- 1. In-sample reproduction (Table 2) ---------------------------
    fit = fit_ols(X, y)
    beta0, beta_read, beta_proc = (float(b) for b in fit["beta"])
    in_sample = {
        "intercept": beta0,
        "log_read": beta_read,
        "log_processing_sum": beta_proc,
        "n": int(fit["n"]),
        "p": int(fit["p"]),
        "in_sample_log_r2": fit["r2"],
        "in_sample_adj_log_r2": fit["adj_r2"],
        "in_sample_log_rmse": fit["log_rmse"],
        "in_sample_log_mae": fit["log_mae"],
        "in_sample_mape_pct": fit["mape_pct"],
        "in_sample_median_ape_pct": fit["median_ape_pct"],
        "in_sample_max_ape_pct": fit["max_ape_pct"],
    }

    # Verify against EXPECTED (the 9A-16 documented values)
    verification = {
        "intercept": {"expected": EXPECTED["intercept"], "actual": beta0,
                     "abs_diff": abs(beta0 - EXPECTED["intercept"]),
                     "pass": abs(beta0 - EXPECTED["intercept"]) < TOL},
        "log_read": {"expected": EXPECTED["log_read"], "actual": beta_read,
                    "abs_diff": abs(beta_read - EXPECTED["log_read"]),
                    "pass": abs(beta_read - EXPECTED["log_read"]) < TOL},
        "log_processing_sum": {"expected": EXPECTED["log_processing_sum"], "actual": beta_proc,
                              "abs_diff": abs(beta_proc - EXPECTED["log_processing_sum"]),
                              "pass": abs(beta_proc - EXPECTED["log_processing_sum"]) < TOL},
        "in_sample_log_r2": {"expected": EXPECTED["in_sample_log_r2"], "actual": fit["r2"],
                            "abs_diff": abs(fit["r2"] - EXPECTED["in_sample_log_r2"]),
                            "pass": abs(fit["r2"] - EXPECTED["in_sample_log_r2"]) < TOL},
        "in_sample_log_rmse": {"expected": EXPECTED["in_sample_log_rmse"], "actual": fit["log_rmse"],
                              "abs_diff": abs(fit["log_rmse"] - EXPECTED["in_sample_log_rmse"]),
                              "pass": abs(fit["log_rmse"] - EXPECTED["in_sample_log_rmse"]) < TOL},
        "in_sample_mape_pct": {"expected": EXPECTED["in_sample_mape_pct"], "actual": fit["mape_pct"],
                              "rel_diff_pct": abs(fit["mape_pct"] - EXPECTED["in_sample_mape_pct"]) / max(EXPECTED["in_sample_mape_pct"], 1e-6) * 100.0,
                              "pass": abs(fit["mape_pct"] - EXPECTED["in_sample_mape_pct"]) < TOL},
    }

    print("\n=== In-sample reproduction ===")
    for k, v in verification.items():
        flag = "PASS" if v["pass"] else "FAIL"
        print(f"  {k}: expected {v['expected']:.4f}, actual {v['actual']:.4f}  [{flag}]")

    # --- 2. Real LOOQ (Table 3) ---------------------------------------
    # No leakage: fold i trains on the 4 queries != Q[i] and tests on Q[i].
    looq_results = []
    for held_out_query in QUERIES:
        mask_train = df.query_id != held_out_query
        mask_test = df.query_id == held_out_query
        X_train, y_train = X[mask_train.to_numpy()], y[mask_train.to_numpy()]
        X_test, y_test = X[mask_test.to_numpy()], y[mask_test.to_numpy()]
        # Fit on training only.
        fit_train = fit_ols(X_train, y_train)
        # Predict on held-out query.
        y_pred_test = X_test @ fit_train["beta"]
        y_pred_test_raw = np.expm1(y_pred_test)
        y_test_raw = np.expm1(y_test)
        # Compute test metrics.
        n_test = int(mask_test.sum())
        ss_res_test = float(np.sum((y_test - y_pred_test) ** 2))
        ss_tot_test = float(np.sum((y_test - y_test.mean()) ** 2))
        if ss_tot_test > 0:
            test_log_r2 = 1.0 - ss_res_test / ss_tot_test
        else:
            test_log_r2 = float("nan")  # 1-cell test fold; ss_tot=0
        log_rmse = float(np.sqrt(ss_res_test / n_test))
        log_mae = float(np.mean(np.abs(y_test - y_pred_test)))
        rmse_ns = float(np.sqrt(np.mean((y_test_raw - y_pred_test_raw) ** 2)))
        mae_ns = float(np.mean(np.abs(y_test_raw - y_pred_test_raw)))
        mape = float(np.mean(np.abs(y_pred_test_raw - y_test_raw) / np.maximum(y_test_raw, 1.0)) * 100.0)
        median_ape = float(np.median(np.abs(y_pred_test_raw - y_test_raw) / np.maximum(y_test_raw, 1.0)) * 100.0)
        max_ape = float(np.max(np.abs(y_pred_test_raw - y_test_raw) / np.maximum(y_test_raw, 1.0)) * 100.0)
        looq_results.append({
            "held_out_query": held_out_query,
            "n_train": int(mask_train.sum()),
            "n_test": n_test,
            "train_intercept": float(fit_train["beta"][0]),
            "train_log_read": float(fit_train["beta"][1]),
            "train_log_processing_sum": float(fit_train["beta"][2]),
            "test_log_r2": test_log_r2,
            "test_log_rmse": log_rmse,
            "test_log_mae": log_mae,
            "test_rmse_ns": rmse_ns,
            "test_mae_ns": mae_ns,
            "test_mape_pct": mape,
            "test_median_ape_pct": median_ape,
            "test_max_ape_pct": max_ape,
        })

    # Aggregate (mean ± std across 5 folds, log-R² with nanmean to handle single-cell-fold case)
    log_r2_arr = np.array([r["test_log_r2"] for r in looq_results], dtype=float)
    log_rmse_arr = np.array([r["test_log_rmse"] for r in looq_results], dtype=float)
    mape_arr = np.array([r["test_mape_pct"] for r in looq_results], dtype=float)
    median_ape_arr = np.array([r["test_median_ape_pct"] for r in looq_results], dtype=float)
    max_ape_arr = np.array([r["test_max_ape_pct"] for r in looq_results], dtype=float)
    looq_summary = {
        "log_r2_mean": float(np.nanmean(log_r2_arr)),
        "log_r2_std": float(np.nanstd(log_r2_arr, ddof=0)),
        "log_rmse_mean": float(np.mean(log_rmse_arr)),
        "log_rmse_std": float(np.std(log_rmse_arr, ddof=0)),
        "mape_mean": float(np.mean(mape_arr)),
        "mape_std": float(np.std(mape_arr, ddof=0)),
        "median_ape_mean": float(np.mean(median_ape_arr)),
        "max_ape_mean": float(np.mean(max_ape_arr)),
        "max_ape_worst": float(np.max(max_ape_arr)),
        "max_ape_worst_query": looq_results[int(np.argmax(max_ape_arr))]["held_out_query"],
    }
    print("\n=== Real-data LOOQ (5 folds, no leakage) ===")
    for r in looq_results:
        print(f"  Held out {r['held_out_query']}: test_log_R²={r['test_log_r2']:.4f}, "
              f"log_RMSE={r['test_log_rmse']:.4f}, MAPE={r['test_mape_pct']:.2f}%, "
              f"max_APE={r['test_max_ape_pct']:.2f}%")
    print(f"  Mean ± std: log-R²={looq_summary['log_r2_mean']:.4f} ± {looq_summary['log_r2_std']:.4f}, "
          f"MAPE={looq_summary['mape_mean']:.2f}% ± {looq_summary['mape_std']:.2f}%, "
          f"worst max-APE={looq_summary['max_ape_worst']:.2f}% (held out {looq_summary['max_ape_worst_query']})")

    # --- 3. Per-query analysis (Table 4) ------------------------------
    # For each query, fit a 1-feature model log(wall) ~ log(read) on the
    # 6 SFs of that query only.
    per_query_results = []
    for q in QUERIES:
        mask = df.query_id == q
        n = int(mask.sum())
        y_q = y[mask.to_numpy()]
        log_read_q = log_read[mask.to_numpy()]
        X_q = np.column_stack([np.ones(n), log_read_q])
        fit_q = fit_ols(X_q, y_q)
        y_pred_q = X_q @ fit_q["beta"]
        y_pred_raw_q = np.expm1(y_pred_q)
        y_raw_q = np.expm1(y_q)
        per_query_results.append({
            "query": q,
            "n_cells": n,
            "intercept": float(fit_q["beta"][0]),
            "log_read": float(fit_q["beta"][1]),
            "in_sample_log_r2": fit_q["r2"],
            "in_sample_log_rmse": fit_q["log_rmse"],
            "in_sample_mape_pct": fit_q["mape_pct"],
        })

    # --- 4. Per-scale-factor analysis (Table 5) -----------------------
    per_sf_results = []
    for sf in SFS:
        mask = df.scale_factor == sf
        y_sf = y[mask.to_numpy()]
        y_pred_sf = fit["y_pred"][mask.to_numpy()]
        y_pred_raw_sf = np.expm1(y_pred_sf)
        y_raw_sf = np.expm1(y_sf)
        per_sf_results.append({
            "sf": sf,
            "n_cells": int(mask.sum()),
            "log_rmse": float(np.sqrt(np.mean((y_sf - y_pred_sf) ** 2))),
            "mape_pct": float(np.mean(np.abs(y_pred_raw_sf - y_raw_sf) / np.maximum(y_raw_sf, 1.0)) * 100.0),
            "median_ape_pct": float(np.median(np.abs(y_pred_raw_sf - y_raw_sf) / np.maximum(y_raw_sf, 1.0)) * 100.0),
            "max_ape_pct": float(np.max(np.abs(y_pred_raw_sf - y_raw_sf) / np.maximum(y_raw_sf, 1.0)) * 100.0),
            "mean_residual_log": float(np.mean(y_sf - y_pred_sf)),
        })

    # --- 5. Bootstrap (Table 6) --------------------------------------
    # 10,000 resamples, cell-level (rows) with replacement.
    rng = np.random.default_rng(20260827)  # deterministic for reproducibility
    n_boot = 10_000
    n_obs = len(df)
    boot_intercept = np.empty(n_boot)
    boot_log_read = np.empty(n_boot)
    boot_log_proc = np.empty(n_boot)
    boot_mape = np.empty(n_boot)
    boot_r2 = np.empty(n_boot)
    for b in range(n_boot):
        idx = rng.integers(0, n_obs, size=n_obs)
        X_b, y_b = X[idx], y[idx]
        try:
            fit_b = fit_ols(X_b, y_b)
        except np.linalg.LinAlgError:
            boot_intercept[b] = np.nan
            boot_log_read[b] = np.nan
            boot_log_proc[b] = np.nan
            boot_mape[b] = np.nan
            boot_r2[b] = np.nan
            continue
        boot_intercept[b] = fit_b["beta"][0]
        boot_log_read[b] = fit_b["beta"][1]
        boot_log_proc[b] = fit_b["beta"][2]
        boot_mape[b] = fit_b["mape_pct"]
        boot_r2[b] = fit_b["r2"]

    def ci(arr: np.ndarray, alpha: float = 0.05):
        arr = arr[~np.isnan(arr)]
        return {
            "n_valid": int(arr.size),
            "mean": float(arr.mean()),
            "std": float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
            "ci_2.5": float(np.percentile(arr, 100 * alpha / 2)),
            "ci_97.5": float(np.percentile(arr, 100 * (1 - alpha / 2))),
            "median": float(np.median(arr)),
        }

    bootstrap = {
        "n_resamples": n_boot,
        "intercept": ci(boot_intercept),
        "log_read": ci(boot_log_read),
        "log_processing_sum": ci(boot_log_proc),
        "mape_pct": ci(boot_mape),
        "in_sample_log_r2": ci(boot_r2),
    }

    # --- 6. Read-vs-processing analysis -------------------------------
    # Pearson correlations between (raw) read, processing, and wall; plus
    # standardized contributions = β × σ(feature) / σ(target).
    sd_read = float(np.std(df["read_ns"].to_numpy(dtype=float)))
    sd_proc = float(np.std(df["processing_ns"].to_numpy(dtype=float)))
    sd_wall = float(np.std(df["wall_ns_median"].to_numpy(dtype=float)))
    sd_log_read = float(np.std(log_read))
    sd_log_proc = float(np.std(log_proc))
    sd_log_wall = float(np.std(y))
    log_corr = pd.DataFrame({
        "log_wall": y,
        "log_read": log_read,
        "log_processing": log_proc,
        "log_scale_factor": np.log1p(df["scale_factor"].to_numpy(dtype=float)),
    }).corr()

    read_vs_proc = {
        "pearson_log_read_log_wall": float(np.corrcoef(log_read, y)[0, 1]),
        "pearson_log_proc_log_wall": float(np.corrcoef(log_proc, y)[0, 1]),
        "pearson_log_read_log_proc": float(np.corrcoef(log_read, log_proc)[0, 1]),
        "pearson_log_read_log_sf": float(np.corrcoef(log_read, np.log1p(df["scale_factor"].to_numpy(dtype=float)))[0, 1]),
        "pearson_log_proc_log_sf": float(np.corrcoef(log_proc, np.log1p(df["scale_factor"].to_numpy(dtype=float)))[0, 1]),
        "std_log_wall": sd_log_wall,
        "std_log_read": sd_log_read,
        "std_log_processing": sd_log_proc,
        "standardized_contrib_log_read": beta_read * sd_log_read / sd_log_wall,
        "standardized_contrib_log_processing": beta_proc * sd_log_proc / sd_log_wall,
        "ratio_contrib_read_to_proc": (beta_read * sd_log_read) / (beta_proc * sd_log_proc) if (beta_proc * sd_log_proc) != 0 else float("inf"),
    }

    # --- 7. Figures ---------------------------------------------------
    wall_raw = np.expm1(y)
    y_pred_raw_global = fit["y_pred_raw"]
    residuals = fit["residuals"]

    # Fig 1: predicted vs actual
    fig, ax = plt.subplots(figsize=(6, 6))
    ax.scatter(wall_raw / 1e9, y_pred_raw_global / 1e9, c="C0", s=40, alpha=0.7)
    lo = min(wall_raw.min(), y_pred_raw_global.min()) / 1e9
    hi = max(wall_raw.max(), y_pred_raw_global.max()) / 1e9
    ax.plot([lo, hi], [lo, hi], "k--", lw=1, label="y=x (perfect)")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Actual wall (s) — log")
    ax.set_ylabel("Predicted wall (s) — log")
    ax.set_title("Predicted vs actual wall time (real 30 cells)\nlog1p(wall_ns) = 0.0272 + 0.9621·log1p(read) + 0.0385·log1p(proc)")
    ax.legend(loc="upper left")
    for q in QUERIES:
        idx_q = df.query_id == q
        for sf in SFS:
            idx = idx_q & (df.scale_factor == sf)
            if idx.any():
                r = df[idx].iloc[0]
                actual_s = r.wall_ns_median / 1e9
                pred_s = y_pred_raw_global[idx.idxmax()] / 1e9
                ax.annotate(f"{q}·SF{sf}", (actual_s, pred_s), fontsize=6, alpha=0.6,
                            xytext=(2, 2), textcoords="offset points")
    ax.grid(True, which="both", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_pred_vs_actual.png", dpi=120)
    plt.close(fig)

    # Fig 2: residual histogram
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(residuals, bins=12, color="C0", edgecolor="black", alpha=0.7)
    ax.axvline(0, color="k", linestyle="--", lw=1)
    ax.set_xlabel("log-space residual (actual − predicted)")
    ax.set_ylabel("Count")
    ax.set_title("Residual distribution (real 30 cells, log space)")
    ax.text(0.02, 0.95, f"μ = {residuals.mean():+.4f}\nσ = {residuals.std(ddof=1):.4f}\nskew = {stats.skew(residuals):+.3f}\nkurt = {stats.kurtosis(residuals):+.3f}",
            transform=ax.transAxes, va="top", fontsize=9, family="monospace",
            bbox=dict(boxstyle="round", facecolor="white", edgecolor="gray"))
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_residual_hist.png", dpi=120)
    plt.close(fig)

    # Fig 3: residual vs SF
    fig, ax = plt.subplots(figsize=(6, 4))
    sf_arr = df.scale_factor.to_numpy()
    for q in QUERIES:
        mask = df.query_id == q
        ax.scatter(df[mask].scale_factor, residuals[mask.to_numpy()], s=40, label=q, alpha=0.7)
    ax.axhline(0, color="k", linestyle="--", lw=1)
    ax.set_xscale("log")
    ax.set_xlabel("Scale factor — log")
    ax.set_ylabel("log-space residual")
    ax.set_title("Residual vs scale factor (one color per query)")
    ax.legend(loc="best", fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_resid_vs_sf.png", dpi=120)
    plt.close(fig)

    # Fig 4: MAPE by query (using global fit residuals)
    fig, ax = plt.subplots(figsize=(6, 4))
    query_mapes = []
    for q in QUERIES:
        mask = df.query_id == q
        y_q = np.expm1(y[mask.to_numpy()])
        y_pred_q = np.expm1(fit["y_pred"][mask.to_numpy()])
        m = float(np.mean(np.abs(y_pred_q - y_q) / np.maximum(y_q, 1.0)) * 100.0)
        query_mapes.append((q, m))
    qs = [q for q, _ in query_mapes]
    ms = [m for _, m in query_mapes]
    ax.bar(qs, ms, color="C0", edgecolor="black")
    for q, m in zip(qs, ms):
        ax.text(q, m + 0.05, f"{m:.2f}%", ha="center", fontsize=9)
    ax.set_xlabel("Query (5 representative TPC-H)")
    ax.set_ylabel("MAPE on raw wall_ns (%)")
    ax.set_title("MAPE by query (real 30 cells, global model)")
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_mape_by_query.png", dpi=120)
    plt.close(fig)

    # Fig 5: MAPE by SF
    fig, ax = plt.subplots(figsize=(6, 4))
    sf_mapes = []
    for sf in SFS:
        mask = df.scale_factor == sf
        y_sf = np.expm1(y[mask.to_numpy()])
        y_pred_sf = np.expm1(fit["y_pred"][mask.to_numpy()])
        m = float(np.mean(np.abs(y_pred_sf - y_sf) / np.maximum(y_sf, 1.0)) * 100.0)
        sf_mapes.append((sf, m))
    labels = [f"SF{sf}" for sf, _ in sf_mapes]
    vals = [m for _, m in sf_mapes]
    ax.bar(labels, vals, color="C1", edgecolor="black")
    for lab, v in zip(labels, vals):
        ax.text(lab, v + 0.05, f"{v:.2f}%", ha="center", fontsize=9)
    ax.set_xlabel("Scale factor")
    ax.set_ylabel("MAPE on raw wall_ns (%)")
    ax.set_title("MAPE by scale factor (real 30 cells, global model)")
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_mape_by_sf.png", dpi=120)
    plt.close(fig)

    # Fig 6: bootstrap CIs
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.5))
    names = [("intercept", boot_intercept, beta0),
             ("β_read", boot_log_read, beta_read),
             ("β_proc", boot_log_proc, beta_proc)]
    for ax, (name, arr, point) in zip(axes, names):
        ax.hist(arr[~np.isnan(arr)], bins=40, color="C2", edgecolor="black", alpha=0.7)
        ax.axvline(point, color="k", linestyle="--", lw=1, label=f"point={point:.4f}")
        ci_lo, ci_hi = ci(arr)["ci_2.5"], ci(arr)["ci_97.5"]
        ax.axvspan(ci_lo, ci_hi, alpha=0.15, color="red", label=f"95% CI [{ci_lo:.3f}, {ci_hi:.3f}]")
        ax.set_title(f"{name}\nmean={ci(arr)['mean']:.4f}, std={ci(arr)['std']:.4f}")
        ax.set_xlabel("bootstrap estimate")
        ax.set_ylabel("count")
        ax.legend(fontsize=8)
        ax.grid(True, alpha=0.3)
    fig.suptitle("Bootstrap coefficient distributions (10,000 resamples, real 30 cells)")
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_bootstrap_cis.png", dpi=120)
    plt.close(fig)

    # Fig 7: read vs wall
    fig, ax = plt.subplots(figsize=(6, 5))
    for q in QUERIES:
        mask = df.query_id == q
        ax.scatter(df[mask].read_ns / 1e9, df[mask].wall_ns_median / 1e9, s=40, label=q, alpha=0.7)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Read time (s) — log scale")
    ax.set_ylabel("Wall time (s) — log scale")
    ax.set_title("Read time vs wall time (real 30 cells)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_read_vs_wall.png", dpi=120)
    plt.close(fig)

    # Fig 8: processing vs wall
    fig, ax = plt.subplots(figsize=(6, 5))
    for q in QUERIES:
        mask = df.query_id == q
        ax.scatter(df[mask].processing_ns / 1e9, df[mask].wall_ns_median / 1e9, s=40, label=q, alpha=0.7)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Processing time (s) — log scale")
    ax.set_ylabel("Wall time (s) — log scale")
    ax.set_title("Processing time vs wall time (real 30 cells)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_proc_vs_wall.png", dpi=120)
    plt.close(fig)

    # Fig 9: feature correlation heatmap
    fig, ax = plt.subplots(figsize=(5, 4))
    cols = ["log_wall", "log_read", "log_processing", "log_scale_factor"]
    im = ax.imshow(log_corr.loc[cols, cols].values, cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(cols))); ax.set_xticklabels(cols, rotation=30, ha="right")
    ax.set_yticks(range(len(cols))); ax.set_yticklabels(cols)
    for i in range(len(cols)):
        for j in range(len(cols)):
            ax.text(j, i, f"{log_corr.loc[cols, cols].values[i, j]:.3f}",
                    ha="center", va="center",
                    color="white" if abs(log_corr.loc[cols, cols].values[i, j]) > 0.5 else "black",
                    fontsize=9)
    ax.set_title("Feature correlation matrix (Pearson, log space)")
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_corr_heatmap.png", dpi=120)
    plt.close(fig)

    # --- 8. Q-Q plot for residual normality check --------------------
    fig, ax = plt.subplots(figsize=(5, 5))
    (osm, osr), (slope, intercept, r) = stats.probplot(residuals, dist="norm", plot=None)
    ax.scatter(osm, osr, s=30, alpha=0.7)
    xx = np.linspace(osm.min(), osm.max(), 50)
    ax.plot(xx, slope * xx + intercept, "r--", lw=1, label=f"R²={r**2:.3f}")
    ax.set_xlabel("Theoretical normal quantiles")
    ax.set_ylabel("Sample residual quantiles")
    ax.set_title("Q-Q plot of log-space residuals (vs normal)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "aws01_qq_plot.png", dpi=120)
    plt.close(fig)

    # --- 9. Assemble JSON results ------------------------------------
    correlation_matrix = {row: {col: float(log_corr.loc[row, col]) for col in log_corr.columns}
                          for row in log_corr.index}

    results = {
        "data_source": str(DATA_CSV),
        "n_cells": int(len(df)),
        "verification": verification,
        "in_sample_fit": in_sample,
        "looq_per_fold": looq_results,
        "looq_summary": looq_summary,
        "per_query": per_query_results,
        "per_scale_factor": per_sf_results,
        "bootstrap": bootstrap,
        "read_vs_processing": read_vs_proc,
        "correlation_matrix": correlation_matrix,
        "synthetic_historical_reference": SYNTHETIC,
        "expected_documented": EXPECTED,
    }
    out_json = OUT_DIR / "aws01_results.json"
    out_json.write_text(json.dumps(results, indent=2) + "\n")
    print(f"\nWrote {out_json}")
    print(f"Figures written to {OUT_DIR}/aws01_*.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
