"""Phase 7.5 — Per-operator validation (share of processing, residual by presence).

Re-generates:
    tables/05_per_operator_share.csv
    tables/05_per_operator_residual.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    MODELING_DATASET, TABLES_DIR, fit_A, predict_A
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    y_true_ns = df["wall_ns_median"].to_numpy()
    abs_pct = np.abs(y_pred_ns - y_true_ns) / np.maximum(y_true_ns, 1.0) * 100.0
    df = df.copy()
    df["abs_err_pct"] = abs_pct
    df["log_pred"] = y_pred

    # Per-operator log-median
    operator_cols = [
        ("Read", "log_read"),
        ("Decode", "log_decode"),
        ("Scan", "log_scan"),
        ("Projection", None),
        ("Filter", None),
        ("Join", "log_join"),
        ("Aggregate", "log_aggregate"),
        ("Sort", None),
        ("Repartition", "log_repartition"),
        ("LightProc", "log_light_proc_phase_ns"),
    ]
    share_rows = []
    for op_name, col in operator_cols:
        if col is not None and col in df.columns:
            for q in ["Q1", "Q3", "Q6", "Q9", "Q18"]:
                sub = df.loc[df["query_id"] == q, col]
                n_present = sub.notna().sum()
                if n_present == 0:
                    continue
                median_log_op = float(sub.median())
                median_log_pred = float(df.loc[df["query_id"] == q, "log_pred"].median())
                share = median_log_op / max(median_log_pred, 1e-9) * 100.0
                share_rows.append({
                    "operator": op_name,
                    "query_id": q,
                    "n": int(n_present),
                    "median_log_op": round(median_log_op, 3),
                    "median_log_pred": round(median_log_pred, 3),
                    "median_share_pct": round(share, 2),
                })
    pd.DataFrame(share_rows).to_csv(TABLES_DIR / "05_per_operator_share.csv", index=False)

    # Residual by operator presence
    presence_rows = []
    for op_name, col in operator_cols:
        if col is None or col not in df.columns:
            continue
        present = df[col].notna() & (df[col] > 0)
        for label, mask in [("present", present), ("absent", ~present)]:
            if mask.sum() == 0:
                continue
            sub = df.loc[mask, "abs_err_pct"]
            presence_rows.append({
                "operator": op_name,
                "presence": label,
                "n": int(mask.sum()),
                "mean_abs_err_pct": round(float(sub.mean()), 2),
                "max_abs_err_pct": round(float(sub.max()), 2),
            })
    pd.DataFrame(presence_rows).to_csv(TABLES_DIR / "05_per_operator_residual.csv", index=False)

    print(f"05 per-operator: {len(share_rows)} share rows, {len(presence_rows)} presence rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
