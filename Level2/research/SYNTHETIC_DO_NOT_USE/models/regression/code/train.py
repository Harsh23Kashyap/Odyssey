"""Phase 6.4.2 — Training pipeline.

CLI:
    python3.11 train.py --output-dir results/run1 --seed 42 [--hold-out Q1]

Trains the primary model (Model A — 3-term mentor baseline) on the modelling
dataset, fits on the training set, evaluates on the holdout, and writes:
    - model_coefficients.json
    - predictions_train.csv
    - predictions_holdout.csv
    - training_report.json
    - run_summary.txt
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validation_protocol import (
    RAW_WALL_COL, Y_COL, load_modeling_dataset, holdout_split, metrics,
)

PROCESSING_FEATURES = [
    "log_repartition", "log_join", "log_aggregate", "log_light_proc_phase_ns",
]


def _design(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "log_read": df["log_read"].fillna(0.0),
        "log_processing_sum": np.log1p(
            np.expm1(df[PROCESSING_FEATURES]).sum(axis=1)
        ),
    })


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--hold-out", default="Q1",
                    help="Comma-separated query ids to hold out from training (default: Q1)")
    ap.add_argument("--data", default=None,
                    help="Path to modelling_dataset.csv (default: research/.../data/modeling_dataset.csv)")
    args = ap.parse_args()

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)

    if args.data:
        df = pd.read_csv(args.data)
    else:
        df = load_modeling_dataset()

    np.random.seed(args.seed)

    train_df, test_df = holdout_split(df, hold_out=args.hold_out)
    Xtr = _design(train_df)
    Xte = _design(test_df)
    y_tr = train_df[Y_COL].to_numpy()
    y_te = test_df[Y_COL].to_numpy()
    y_te_raw = test_df[RAW_WALL_COL].to_numpy()

    model = LinearRegression().fit(Xtr, y_tr)
    train_pred = model.predict(Xtr)
    test_pred = model.predict(Xte)

    train_metrics = metrics(y_tr, train_pred, train_df[RAW_WALL_COL].to_numpy())
    test_metrics = metrics(y_te, test_pred, y_te_raw)

    # Save artifacts.
    coefs = {
        "model": "A_3term_mentor",
        "intercept":   float(model.intercept_),
        "coefficients": {
            "log_read":          float(model.coef_[0]),
            "log_processing_sum": float(model.coef_[1]),
        },
        "n_train":       int(len(train_df)),
        "n_test":        int(len(test_df)),
        "hold_out":      args.hold_out,
        "seed":          args.seed,
        "train_metrics": {k: float(v) for k, v in train_metrics.items()},
        "test_metrics":  {k: float(v) for k, v in test_metrics.items()},
        "in_sample_r2":  float(1 - np.sum((train_pred - y_tr) ** 2)
                                / np.sum((y_tr - y_tr.mean()) ** 2)),
    }
    (out / "model_coefficients.json").write_text(json.dumps(coefs, indent=2) + "\n")

    pd.DataFrame({
        "query_id":      train_df["query_id"].values,
        "scale_factor":  train_df["scale_factor"].values,
        "y_actual_log":  y_tr,
        "y_pred_log":    train_pred,
    }).to_csv(out / "predictions_train.csv", index=False)

    pd.DataFrame({
        "query_id":      test_df["query_id"].values,
        "scale_factor":  test_df["scale_factor"].values,
        "y_actual_log":  y_te,
        "y_pred_log":    test_pred,
    }).to_csv(out / "predictions_holdout.csv", index=False)

    report = {
        "model":            "A_3term_mentor",
        "hold_out":         args.hold_out,
        "seed":             args.seed,
        "n_train":          int(len(train_df)),
        "n_test":           int(len(test_df)),
        "train_metrics":    {k: float(v) for k, v in train_metrics.items()},
        "test_metrics":     {k: float(v) for k, v in test_metrics.items()},
        "in_sample_log_r2": float(1 - np.sum((train_pred - y_tr) ** 2)
                                   / np.sum((y_tr - y_tr.mean()) ** 2)),
    }
    (out / "training_report.json").write_text(json.dumps(report, indent=2) + "\n")

    summary = (
        f"Model: A_3term_mentor\n"
        f"Hold-out: {args.hold_out}\n"
        f"Seed: {args.seed}\n"
        f"n_train: {len(train_df)}  n_test: {len(test_df)}\n"
        f"Train metrics: log-R² = {train_metrics['log_r2']:.4f}  RMSE = {train_metrics['log_rmse']:.4f}  MAPE = {train_metrics.get('mape_pct', float('nan')):.2f}%\n"
        f"Test  metrics: log-R² = {test_metrics['log_r2']:.4f}  RMSE = {test_metrics['log_rmse']:.4f}  MAPE = {test_metrics.get('mape_pct', float('nan')):.2f}%\n"
    )
    (out / "run_summary.txt").write_text(summary)

    print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
