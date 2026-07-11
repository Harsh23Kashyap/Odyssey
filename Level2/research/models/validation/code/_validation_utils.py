"""Phase 7 — Shared validation utilities.

Used by 01_validation_dataset.py ... 11_bootstrap_coefficients.py.
Provides the cross-validation machinery (LOCO/LOOQ/LOSFO), the metric
computations (R², RMSE, MAE, MAPE, median, max, residual variance, PI),
and the per-cell residual table builder.

All metric definitions match the regression package's `validation_protocol.metrics`
and use expm1 to convert log1p(wall) back to wall_ns before computing raw-space
errors. This fixes the bug in the prior `03_statistical_evaluation.md` (which
computed MAPE on log-space values x 100, yielding 386.8% instead of 5.50%).
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
DATA_DIR = HERE.parent / "data"
TABLES_DIR = HERE.parent / "tables"
FIGURES_DIR = HERE.parent / "figures"

# Source-of-truth dataset (30 cells, 5 queries x 6 SFs).
MODELING_DATASET = (
    REPO_ROOT / "research" / "models" / "regression" / "data" / "modeling_dataset.csv"
)
# Per-cell CV (for sample-weighted fit; comes from Phase 4 master dataset).
MASTER_DATASET = (
    REPO_ROOT / "research" / "experiments" / "tpch" / "results" / "clean" / "master-benchmark-dataset.csv"
)

# Splits: Q9 SF20 is the fixed test cell (per the prior validation report).
TEST_QUERY = "Q9"
TEST_SF = 20
SEED = 42

# 5-fold LOOQ uses 5 query-level holdouts.
LOOQ_FOLDS = ["Q1", "Q3", "Q6", "Q9", "Q18"]
# 6-fold LOSFO uses 6 SF-level holdouts.
LOSFO_FOLDS = [1, 2, 5, 10, 15, 20]


# --------------------------------------------------------------------------- #
# Metrics — correct definitions (the fix for the 386.8% MAPE bug)
# --------------------------------------------------------------------------- #
def metrics_log(y_true_log: np.ndarray, y_pred_log: np.ndarray) -> dict[str, float]:
    """Metrics in log space (no expm1)."""
    return {
        "log_r2": float(r2_score(y_true_log, y_pred_log)),
        "log_rmse": float(math.sqrt(mean_squared_error(y_true_log, y_pred_log))),
        "log_mae": float(mean_absolute_error(y_true_log, y_pred_log)),
        "residual_var_log": float(np.var(y_true_log - y_pred_log, ddof=1)),
    }


def metrics_raw(y_true_ns: np.ndarray, y_pred_ns: np.ndarray) -> dict[str, float]:
    """Metrics in raw-ns space (after expm1)."""
    return {
        "ns_rmse": float(math.sqrt(mean_squared_error(y_true_ns, y_pred_ns))),
        "ns_mae": float(mean_absolute_error(y_true_ns, y_pred_ns)),
    }


def metrics_full(y_true_log: np.ndarray, y_pred_log: np.ndarray,
                 y_true_ns: np.ndarray, y_pred_ns: np.ndarray) -> dict[str, float]:
    """All metrics: log-space + raw-space + MAPE + median + max + 90% PI."""
    out = metrics_log(y_true_log, y_pred_log)
    out.update(metrics_raw(y_true_ns, y_pred_ns))

    # MAPE: must be computed in raw-ns space, NOT in log space.
    abs_pct = np.abs(y_pred_ns - y_true_ns) / np.maximum(y_true_ns, 1.0)
    out["mape_pct"] = float(np.mean(abs_pct) * 100.0)
    out["median_abs_err_pct"] = float(np.median(abs_pct) * 100.0)
    out["max_abs_err_pct"] = float(np.max(abs_pct) * 100.0)

    # 90% prediction interval: residual SD in log space, z=1.645, expm1 back.
    res_log = y_pred_log - y_true_log
    sd_log = float(np.std(res_log, ddof=1))
    z90 = 1.6448536269514722
    out["residual_sd_log"] = sd_log
    out["pi90_log_halfwidth"] = z90 * sd_log

    # Empirical coverage: fraction of cells whose actual log is within
    # ±1.645 * SD of the prediction.
    covered = np.abs(res_log) <= (z90 * sd_log)
    out["pi90_coverage"] = float(np.mean(covered))

    return out


# --------------------------------------------------------------------------- #
# Model A (primary) — the 3-term mentor form
# --------------------------------------------------------------------------- #
def build_design_A(df: pd.DataFrame) -> pd.DataFrame:
    """Build the 2-column design matrix [log_read, log_processing_sum].

    Matches 01_baseline_3term.py:_build_design.
    """
    processing_raw = (
        np.expm1(df["log_repartition"].fillna(0))
        + np.expm1(df["log_join"].fillna(0))
        + np.expm1(df["log_aggregate"].fillna(0))
        + np.expm1(df["log_light_proc_phase_ns"].fillna(0))
    )
    return pd.DataFrame({
        "log_read": df["log_read"],
        "log_processing_sum": np.log1p(processing_raw),
    })


def fit_A(train: pd.DataFrame) -> tuple[float, float, float]:
    """Fit Model A on `train` (closed-form OLS). Returns (intercept, b_read, b_proc)."""
    X = build_design_A(train).to_numpy()
    y = train["log_wall_ns_median"].to_numpy()
    # OLS: beta = (X^T X)^-1 X^T y, with intercept column prepended.
    X1 = np.hstack([np.ones((len(X), 1)), X])
    beta, *_ = np.linalg.lstsq(X1, y, rcond=None)
    return float(beta[0]), float(beta[1]), float(beta[2])


def predict_A(df: pd.DataFrame, intercept: float, b_read: float, b_proc: float) -> np.ndarray:
    """Predict log1p(wall) on `df` using the given coefficients."""
    X = build_design_A(df).to_numpy()
    return intercept + b_read * X[:, 0] + b_proc * X[:, 1]


# --------------------------------------------------------------------------- #
# Cross-validation
# --------------------------------------------------------------------------- #
def loo_query_out(df: pd.DataFrame) -> list[dict[str, Any]]:
    """5-fold LOOQ: hold out one query at a time."""
    folds = []
    for hold in LOOQ_FOLDS:
        train = df.loc[df["query_id"] != hold]
        test = df.loc[df["query_id"] == hold]
        if len(test) == 0:
            continue
        intercept, b_read, b_proc = fit_A(train)
        y_pred = predict_A(test, intercept, b_read, b_proc)
        y_true_log = test["log_wall_ns_median"].to_numpy()
        y_true_ns = test["wall_ns_median"].to_numpy()
        y_pred_ns = np.expm1(y_pred)
        m = metrics_full(y_true_log, y_pred, y_true_ns, y_pred_ns)
        m["fold"] = hold
        m["n_train"] = len(train)
        m["n_test"] = len(test)
        folds.append(m)
    return folds


def losfo(df: pd.DataFrame) -> list[dict[str, Any]]:
    """6-fold LOSFO: hold out one scale factor at a time."""
    folds = []
    for hold in LOSFO_FOLDS:
        train = df.loc[df["scale_factor"] != hold]
        test = df.loc[df["scale_factor"] == hold]
        if len(test) == 0:
            continue
        intercept, b_read, b_proc = fit_A(train)
        y_pred = predict_A(test, intercept, b_read, b_proc)
        y_true_log = test["log_wall_ns_median"].to_numpy()
        y_true_ns = test["wall_ns_median"].to_numpy()
        y_pred_ns = np.expm1(y_pred)
        m = metrics_full(y_true_log, y_pred, y_true_ns, y_pred_ns)
        m["fold"] = int(hold)
        m["n_train"] = len(train)
        m["n_test"] = len(test)
        folds.append(m)
    return folds


def loco(df: pd.DataFrame) -> list[dict[str, Any]]:
    """30-fold LOCO: hold out one cell at a time."""
    folds = []
    for idx in range(len(df)):
        test = df.iloc[[idx]]
        train = df.drop(df.index[idx])
        intercept, b_read, b_proc = fit_A(train)
        y_pred = predict_A(test, intercept, b_read, b_proc)
        y_true_log = test["log_wall_ns_median"].to_numpy()
        y_true_ns = test["wall_ns_median"].to_numpy()
        y_pred_ns = np.expm1(y_pred)
        m = metrics_full(y_true_log, y_pred, y_true_ns, y_pred_ns)
        m["fold"] = int(idx)
        m["cell"] = f"{test['query_id'].iloc[0]}_SF{test['scale_factor'].iloc[0]}"
        m["n_train"] = len(train)
        m["n_test"] = 1
        folds.append(m)
    return folds


# --------------------------------------------------------------------------- #
# Per-cell residual table
# --------------------------------------------------------------------------- #
def per_cell_residuals(df: pd.DataFrame) -> pd.DataFrame:
    """Fit Model A on all 30 cells and return per-cell residuals."""
    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    y_true_ns = df["wall_ns_median"].to_numpy()
    out = df[["query_id", "scale_factor", "n_timed", "wall_ns_median"]].copy()
    out["log_actual"] = df["log_wall_ns_median"].values
    out["log_predicted"] = y_pred
    out["log_err"] = y_pred - df["log_wall_ns_median"].values
    out["pred_ns"] = y_pred_ns
    out["abs_err_ns"] = np.abs(y_pred_ns - y_true_ns)
    out["abs_err_pct"] = out["abs_err_ns"] / np.maximum(y_true_ns, 1.0) * 100.0
    out["signed_err_pct"] = (y_pred_ns - y_true_ns) / np.maximum(y_true_ns, 1.0) * 100.0
    out["underestimate"] = out["signed_err_pct"] < 0
    return out.sort_values("log_err", key=lambda c: c.abs(), ascending=False).reset_index(drop=True)
