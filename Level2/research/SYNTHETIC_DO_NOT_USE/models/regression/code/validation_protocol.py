"""Phase 6 — Shared validation protocol.

Provides:
    - `metrics(y_true_log, y_pred_log)` — R², RMSE (log + ns), MAE, MAPE.
    - `leave_one_query_out_cv(model, train, X_cols, y_col, n_splits=5, seed=42)`
      — 5-fold CV where each fold holds out one query.
    - `holdout_split(df, hold_out)` — splits by query_id.
    - `per_cell_residual_table(model, data, X_cols, y_col)` — DataFrame of
      `y_actual, y_pred, abs_err_log, abs_err_pct, residual_log, log_CV`.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "modeling_dataset.csv"

# Reasonable defaults for all Phase-6 models.
DEFAULT_X_COLS = [
    "query_id_Q1", "query_id_Q6", "query_id_Q3", "query_id_Q9",
    "log_scale_factor",
    "log_read", "log_decode", "log_scan",
    "log_repartition", "log_join", "log_aggregate",
    "log_light_proc_phase_ns",
    "n_joins",
    "log_output_rows",
]
Y_COL = "log_wall_ns_median"
# Source-dataset columns (not features).
RAW_WALL_COL = "wall_ns_median"


def load_modeling_dataset(path: Path = DATA_PATH) -> pd.DataFrame:
    df = pd.read_csv(path)
    return df


def metrics(y_true_log: np.ndarray, y_pred_log: np.ndarray,
           y_true_raw: np.ndarray | None = None) -> dict:
    """Compute the standard error metrics.

    Inputs are in log space. If `y_true_raw` is provided, also report
    RMSE and MAPE in raw nanosecond space.
    """
    res = {
        "log_r2":       float(r2_score(y_true_log, y_pred_log)),
        "log_rmse":     float(math.sqrt(mean_squared_error(y_true_log, y_pred_log))),
        "log_mae":      float(mean_absolute_error(y_true_log, y_pred_log)),
    }
    if y_true_raw is not None:
        y_pred_raw = np.expm1(y_pred_log)
        # Floor at 1 ns to keep MAPE well-defined.
        y_pred_raw = np.maximum(y_pred_raw, 1.0)
        y_true_raw = np.maximum(y_true_raw, 1.0)
        res["ns_rmse"] = float(math.sqrt(mean_squared_error(y_true_raw, y_pred_raw)))
        res["ns_mae"]  = float(mean_absolute_error(y_true_raw, y_pred_raw))
        # MAPE in %.
        with np.errstate(divide="ignore", invalid="ignore"):
            abs_pct = np.abs(y_pred_raw - y_true_raw) / y_true_raw
        res["mape_pct"] = float(np.nanmean(np.where(np.isfinite(abs_pct), abs_pct, np.nan)) * 100.0)
    return res


def _fit_predict(model_factory: Callable[[], Any],
                 X: pd.DataFrame, y: np.ndarray) -> tuple[np.ndarray, Any]:
    """Fit a fresh model on (X, y) and return (y_pred, fitted_model)."""
    model = model_factory()
    model.fit(X, y)
    y_pred = np.asarray(model.predict(X))
    return y_pred, model


def leave_one_query_out_cv(model_factory: Callable[[], Any],
                            train: pd.DataFrame,
                            X_cols: tuple[str, ...] = DEFAULT_X_COLS,
                            y_col: str = Y_COL,
                            n_splits: int = 5,
                            seed: int = 42,
                            raw_wall_col: str = RAW_WALL_COL) -> dict:
    """5-fold leave-one-query-out CV.

    Each fold holds out one query (4 train queries, 1 test query).
    With 5 queries and 5 folds this is 5×1 = 5 train/test splits.

    Returns:
        {
          "fold_metrics":  list of 5 dicts with per-fold log_r2, log_rmse, mape_pct, ns_rmse
          "mean":           dict of mean metrics
          "per_query_holdout": DataFrame, 5 rows, 1 per held-out query
        }
    """
    rng = np.random.default_rng(seed)
    queries = sorted(train["query_id"].unique().tolist())
    # If fewer than n_splits queries, reduce folds.
    n_splits = min(n_splits, len(queries))
    queries = rng.choice(queries, size=len(queries), replace=False).tolist()
    # Round-robin assignment of queries to folds (so each fold has ≈ equal
    # number of queries; with 5 queries and 5 folds = 1 query/fold).
    fold_assignments = [queries[i::n_splits] for i in range(n_splits)]

    fold_metrics = []
    per_query_rows = []
    for fold_id, holdout_queries in enumerate(fold_assignments):
        test_mask = train["query_id"].isin(holdout_queries)
        tr = train.loc[~test_mask]
        te = train.loc[test_mask]
        if len(tr) == 0 or len(te) == 0:
            continue
        y_tr = tr[y_col].to_numpy()
        y_te = te[y_col].to_numpy()
        y_te_raw = te[raw_wall_col].to_numpy()
        y_pred_log, _ = _fit_predict(model_factory, tr[X_cols], y_tr)
        y_pred_te = model_predict_log(model_factory, te[X_cols])  # re-fit
        # Above: _fit_predict already returns the y_pred; but we want the test-set
        # prediction. Refit inside the call.
        m = metrics(y_te, y_pred_te, y_te_raw)
        m["fold"] = fold_id
        m["held_out_queries"] = ",".join(holdout_queries)
        m["n_train"] = len(tr)
        m["n_test"]  = len(te)
        fold_metrics.append(m)
        for q in holdout_queries:
            qmask = te["query_id"] == q
            per_query_rows.append({
                "fold": fold_id,
                "query_id": q,
                "n_test_cells": int(qmask.sum()),
                "log_r2": m["log_r2"],
                "mape_pct": m["mape_pct"],
                "ns_rmse":  m["ns_rmse"],
            })

    if not fold_metrics:
        return {"fold_metrics": [], "mean": {}, "per_query_holdout": pd.DataFrame()}

    keys = ("log_r2", "log_rmse", "log_mae", "ns_rmse", "ns_mae", "mape_pct")
    mean = {k: float(np.mean([m[k] for m in fold_metrics if k in m])) for k in keys}
    return {
        "fold_metrics": fold_metrics,
        "mean": mean,
        "per_query_holdout": pd.DataFrame(per_query_rows),
    }


def model_predict_log(model_factory: Callable[[], Any], X: pd.DataFrame,
                     y_tr: np.ndarray | None = None) -> np.ndarray:
    """Helper: fit the model and return predictions on `X`.

    If `y_tr` is provided, the model is fit on (X, y_tr). Otherwise the
    caller has already fit the model and is calling `model.predict(X)` directly.
    """
    if y_tr is not None:
        y_pred, _ = _fit_predict(model_factory, X, y_tr)
    return y_pred


def holdout_split(df: pd.DataFrame, hold_out: str = "Q1") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split `df` by `query_id`. `hold_out` is a single query id or comma-list."""
    hold_out_set = set(s.strip() for s in hold_out.split(","))
    train = df.loc[~df["query_id"].isin(hold_out_set)].copy()
    test  = df.loc[df["query_id"].isin(hold_out_set)].copy()
    return train, test


def per_cell_residual_table(model_factory: Callable[[], Any],
                            data: pd.DataFrame,
                            X_cols: tuple[str, ...] = DEFAULT_X_COLS,
                            y_col: str = Y_COL) -> pd.DataFrame:
    """Fit the model on all of `data` and return per-cell residuals.

    Returns a DataFrame sorted by absolute log residual (worst first).
    """
    y = data[y_col].to_numpy()
    y_pred, _ = _fit_predict(model_factory, data[X_cols], y)
    y_pred_raw = np.expm1(y_pred)
    y_actual_raw = data[RAW_WALL_COL].to_numpy()
    out = pd.DataFrame({
        "query_id":     data["query_id"].values,
        "scale_factor": data["scale_factor"].values,
        "n_timed":      data["n_timed"].values,
        "y_actual_log": y,
        "y_pred_log":   y_pred,
        "residual_log": y_pred - y,
        "y_actual_ns":  y_actual_raw,
        "y_pred_ns":    y_pred_raw,
        "abs_err_pct":  np.where(y_actual_raw > 0, np.abs(y_pred_raw - y_actual_raw) / y_actual_raw * 100, np.nan),
    })
    out["abs_residual_log"] = out["residual_log"].abs()
    return out.sort_values("abs_residual_log", ascending=False).reset_index(drop=True)


def sample_weights(cv: np.ndarray) -> np.ndarray:
    """Convert a per-cell CV vector into sample weights = 1 / CV².

    Clips CV to a small positive floor to avoid division-by-zero.
    """
    cv_safe = np.where(cv <= 0, 0.05, cv)
    return 1.0 / (cv_safe ** 2)
