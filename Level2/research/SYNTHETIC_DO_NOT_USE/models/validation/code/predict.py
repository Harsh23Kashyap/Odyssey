"""Phase 7 — Cost model predictor.

Reconstructed from `code/__pycache__/predict.cpython-311.pyc` on 2026-07-11.
The bytecode constants and disassembled control flow were recovered; the source
below is a clean re-implementation of the same logic with two small fixes:

1. The default coefficients path now points to `data/refit_coefficients.json`
   (the verified primary-model coefficients from `01_baseline_3term.py`), not
   the stale `research/research/...` path with the aspirational 0.39/0.99/-0.006
   numbers. The legacy numbers are kept under `LEGACY_DOCUMENTED_COEFS` for
   reference but are not the default.

2. The default `DEFAULT_FEATURES_PATH` is no longer used; coefficient
   resolution is by path argument.

The 6 reports (`01_validation_dataset.py` ... `06_robustness.py`) and the
4 substantive experiments (`07_holdout_evaluation.py` ... `10_per_query_baseline.py`)
all use `set_coefficients(path)` to point at a coefficient file before
calling `predict_cell(features)`.

Design matrix (matches Model A primary):
    X = [log_read, log_processing_sum]
    log_processing_sum = log1p(expm1(log_repartition) + expm1(log_join)
                              + expm1(log_aggregate) + expm1(log_light_proc))
    log_wall = intercept + beta_read * log_read + beta_proc * log_processing_sum
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]  # .../Level2/research/models/validation/code -> Level2
DATA_DIR = HERE.parent / "data"
DEFAULT_COEFS = DATA_DIR / "refit_coefficients.json"
DEFAULT_FEATURES_PATH = DATA_DIR / "feature_dictionary.md"

# Columns that the predictor expects when given a raw-ns DataFrame.
PROCESSING_RAW_FEATURES = [
    "repartition", "join", "aggregate",
    "filter", "project", "coalesce",
]

# Columns that the predictor expects when given a log-ns DataFrame.
PROCESSING_LOG_FEATURES = [
    "log_repartition", "log_join", "log_aggregate", "log_light_proc_phase_ns",
]

# Legacy / aspirational coefficients. Kept for the Phase-6 publication record
# (REPRODUCIBILITY.md line 86) but NOT the default. These are the numbers that
# appeared in earlier prose-style documentation and were superseded by the
# refit on the actual modelling dataset (see 01_baseline_3term_coefficients.json).
LEGACY_DOCUMENTED_COEFS: dict[str, Any] = {
    "model": "A_3term_mentor (legacy / aspirational prose numbers)",
    "intercept": 0.39243742478694443,
    "coefficients": {
        "log_read": 0.9852113792463929,
        "log_processing_sum": -0.005488429856362664,
    },
    "intercept_ci95": [-0.49107854969051185, 1.3495388340675964],
    "log_read_ci95": [0.9315586970145672, 1.0327132913825872],
    "log_processing_sum_ci95": [-0.022985714623432126, 0.011773725472240678],
    "in_sample_r2": 0.9919999344836706,
    "n_obs": 30,
    "n_features": 2,
    "fit_target": "log1p(wall_ns_median)",
    "_source": "Phase 6 fallback (REPRODUCIBILITY.md line 86); superseded by refit.",
}

# Module-level coefficient state. Overwritten by `set_coefficients(path)`.
MODEL_COEFFICIENTS: dict[str, Any] = json.loads(DEFAULT_COEFS.read_text())


# --------------------------------------------------------------------------- #
# Coefficient loading
# --------------------------------------------------------------------------- #
def load_coefficients(path: Path | str) -> dict[str, Any]:
    """Load a coefficient JSON file and return the dict."""
    return json.loads(Path(path).read_text())


def set_coefficients(path: Path | str) -> None:
    """Set the module-level `MODEL_COEFFICIENTS` to the file at `path`."""
    global MODEL_COEFFICIENTS
    MODEL_COEFFICIENTS = load_coefficients(path)


# --------------------------------------------------------------------------- #
# Design-matrix builders
# --------------------------------------------------------------------------- #
def _log_processing_sum_from_log(df: pd.DataFrame) -> np.ndarray:
    """Compute log1p(processing_sum) from log_* columns.

    The "processing sum" is the sum of repartition, join, aggregate, and
    light_proc (filter+project+coalesce, stored in a single column
    `log_light_proc_phase_ns` in the modelling dataset). Each log_* value is
    expm1'd, summed, and log1p'd back. NaN -> 0 (handles Q1/Q6 which have
    log_repartition = NaN because they have no Repartition phase).
    """
    cols = PROCESSING_LOG_FEATURES
    if all(c in df.columns for c in cols):
        return np.log1p(
            np.expm1(df["log_repartition"].fillna(0))
            + np.expm1(df["log_join"].fillna(0))
            + np.expm1(df["log_aggregate"].fillna(0))
            + np.expm1(df["log_light_proc_phase_ns"].fillna(0))
        )
    # Fall back to the 6-raw-column shape (filter, project, coalesce separate).
    raw_cols = ["log_repartition", "log_join", "log_aggregate",
                "filter", "project", "coalesce"]
    if all(c in df.columns for c in raw_cols):
        return np.log1p(
            np.expm1(df["log_repartition"].fillna(0))
            + np.expm1(df["log_join"].fillna(0))
            + np.expm1(df["log_aggregate"].fillna(0))
            + df["filter"].fillna(0)
            + df["project"].fillna(0)
            + df["coalesce"].fillna(0)
        )
    raise KeyError(
        f"_log_processing_sum_from_log needs either {cols} or {raw_cols}; got {list(df.columns)}"
    )


def _log_light_proc_from_raw(df: pd.DataFrame) -> np.ndarray:
    """If light_proc is split into filter/project/coalesce, sum them."""
    return (
        df["filter"].fillna(0)
        + df["project"].fillna(0)
        + df["coalesce"].fillna(0)
    )


def build_design_from_log(df: pd.DataFrame) -> pd.DataFrame:
    """Build the 2-column design matrix from log_* columns.

    Returns a DataFrame with columns [log_read, log_processing_sum].
    """
    if "log_read" not in df.columns and "read" in df.columns:
        df = df.copy()
        df["log_read"] = np.log1p(df["read"])
    return pd.DataFrame({
        "log_read": df["log_read"],
        "log_processing_sum": _log_processing_sum_from_log(df),
    })


def build_design_from_raw(df: pd.DataFrame) -> pd.DataFrame:
    """Build the 2-column design matrix from raw-ns columns."""
    if "log_read" not in df.columns and "read" in df.columns:
        df = df.copy()
        df["log_read"] = np.log1p(df["read"])
    return build_design_from_log(df)


# --------------------------------------------------------------------------- #
# Prediction
# --------------------------------------------------------------------------- #
def predict_cell(features: dict[str, float]) -> float:
    """Predict log1p(wall_ns) for a single cell.

    `features` is a dict that must contain enough info to build the 2-column
    design matrix. Accepts either:
        - 7 log columns: log_read, log_repartition, log_join, log_aggregate,
          log_filter, log_project, log_coalesce
        - 7 raw-ns columns: read, repartition, join, aggregate,
          filter, project, coalesce
    """
    df = pd.DataFrame([features])
    if any(c.startswith("log_") for c in features):
        X = build_design_from_log(df)
    else:
        X = build_design_from_raw(df)

    intercept = MODEL_COEFFICIENTS["intercept"]
    b_read = MODEL_COEFFICIENTS["coefficients"]["log_read"]
    b_proc = MODEL_COEFFICIENTS["coefficients"]["log_processing_sum"]

    log_read = X["log_read"].to_numpy()
    log_proc = X["log_processing_sum"].to_numpy()
    return float(intercept + b_read * log_read + b_proc * log_proc)


def predict_cell_ns(features: dict[str, float]) -> float:
    """Predict wall_ns (not log1p) for a single cell."""
    return float(np.expm1(predict_cell(features)))


def predict_batch(df: pd.DataFrame) -> pd.DataFrame:
    """Predict every row in `df`.

    `df` must contain the columns needed to build the design matrix (either
    log_* or raw). Returns a 1-column DataFrame `log_pred`.
    """
    if any(c.startswith("log_") for c in df.columns):
        X = build_design_from_log(df)
    else:
        X = build_design_from_raw(df)

    intercept = MODEL_COEFFICIENTS["intercept"]
    b_read = MODEL_COEFFICIENTS["coefficients"]["log_read"]
    b_proc = MODEL_COEFFICIENTS["coefficients"]["log_processing_sum"]
    log_pred = intercept + b_read * X["log_read"] + b_proc * X["log_processing_sum"]
    return pd.DataFrame({"log_pred": log_pred})


def from_features(features: dict[str, float]) -> dict[str, float]:
    """Add the 2-column design matrix keys to a features dict (debug helper)."""
    df = pd.DataFrame([features])
    if any(c.startswith("log_") for c in features):
        X = build_design_from_log(df)
    else:
        X = build_design_from_raw(df)
    return {
        "log_read": float(X["log_read"].iloc[0]),
        "log_processing_sum": float(X["log_processing_sum"].iloc[0]),
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _cli() -> int:
    p = argparse.ArgumentParser(description="Predict wall_ns from operator timings.")
    p.add_argument("--coefficients", type=Path, default=DEFAULT_COEFS,
                   help="Path to coefficients JSON. Default: data/refit_coefficients.json")
    p.add_argument("--input", type=Path, required=True,
                   help="Path to input CSV (one row per cell, must contain 7 phase columns).")
    p.add_argument("--output", type=Path, required=True,
                   help="Path to output CSV (one row per cell + log_pred + pred_ns).")
    p.add_argument("--scale-factor-col", default="scale_factor",
                   help="Optional column to preserve through prediction.")
    p.add_argument("--query-id-col", default="query_id",
                   help="Optional column to preserve through prediction.")
    args = p.parse_args()

    set_coefficients(args.coefficients)
    df = pd.read_csv(args.input)
    preds = predict_batch(df)
    out = df.copy()
    out["log_pred"] = preds["log_pred"].values
    out["pred_ns"] = np.expm1(out["log_pred"])
    keep = [c for c in (args.query_id_col, args.scale_factor_col) if c in out.columns]
    cols = keep + ["log_pred", "pred_ns"]
    if "wall_ns_median" in out.columns:
        out["actual_ns"] = out["wall_ns_median"]
        cols.append("actual_ns")
    out[cols].to_csv(args.output, index=False)
    print(f"wrote {args.output} ({len(out)} rows, using coefficients from {args.coefficients})")
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
