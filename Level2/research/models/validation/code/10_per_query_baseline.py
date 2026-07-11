"""Phase 7.10 — Per-query baseline (5 separate 1-feature log-log models).

Roadmap acceptance:
    If per-query R^2 > global Model A R^2 (0.998), the global model is missing
    query-specific structure and Phase 8 should incorporate per-query coefficients.

Methodology:
    For each query Q in {Q1, Q3, Q6, Q9, Q18}, fit the 1-feature model
        log_wall ~ log_read
    on Q's 6 cells. Report R^2 per query, and the average.

Re-generates:
    tables/10_per_query_baseline.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    DATA_DIR, MODELING_DATASET, TABLES_DIR, fit_A, predict_A
)


def _fit_1feature_log_log(sub: pd.DataFrame) -> dict:
    """Fit log_wall ~ log_read on the subset. Return R^2, slope, intercept."""
    x = sub["log_read"].to_numpy()
    y = sub["log_wall_ns_median"].to_numpy()
    A = np.vstack([np.ones_like(x), x]).T
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    y_pred = beta[0] + beta[1] * x
    ss_res = float(np.sum((y - y_pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    return {
        "intercept": float(beta[0]),
        "slope": float(beta[1]),
        "r2": r2,
        "rmse_log": float(np.sqrt(np.mean((y - y_pred) ** 2))),
    }


def main() -> int:
    df = pd.read_csv(MODEL_DATASET := MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    # Global Model A R^2 (in-sample)
    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    ss_res = float(np.sum((df["log_wall_ns_median"].to_numpy() - y_pred) ** 2))
    ss_tot = float(np.sum((df["log_wall_ns_median"].to_numpy() - df["log_wall_ns_median"].mean()) ** 2))
    r2_global = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")
    print(f"10 global Model A in-sample R² = {r2_global:.4f}")

    rows = []
    per_query_r2 = []
    for q in ["Q1", "Q3", "Q6", "Q9", "Q18"]:
        sub = df.loc[df["query_id"] == q]
        fit = _fit_1feature_log_log(sub)
        rows.append({
            "query_id": q,
            "n_cells": int(len(sub)),
            "intercept": round(fit["intercept"], 4),
            "slope_log_read": round(fit["slope"], 4),
            "r2": round(fit["r2"], 4),
            "rmse_log": round(fit["rmse_log"], 4),
        })
        per_query_r2.append(fit["r2"])
        print(f"10 {q}: intercept={fit['intercept']:.4f}, slope={fit['slope']:.4f}, R²={fit['r2']:.4f}")
    per_query_r2_mean = float(np.mean(per_query_r2))
    print(f"10 mean per-query R² = {per_query_r2_mean:.4f}  vs global R² = {r2_global:.4f}  "
          f"[roadmap acceptance: per-query > global => 'PASS (Phase 8 trigger)' "
          f"else 'inconclusive (small n)']")

    out = pd.DataFrame(rows)
    out.to_csv(TABLES_DIR / "10_per_query_baseline.csv", index=False)

    # Update refit_coefficients.json
    coef_path = DATA_DIR / "refit_coefficients.json"
    coef = json.loads(coef_path.read_text())
    coef["phase7_per_query_baseline"] = {
        "method": "5 separate 1-feature log-log models (log_wall ~ log_read)",
        "global_model_A_in_sample_r2": float(r2_global),
        "mean_per_query_r2": per_query_r2_mean,
        "per_query": rows,
        "verdict": "PASS_trigger_Phase8_per_query" if per_query_r2_mean > r2_global else "inconclusive_small_n",
    }
    coef_path.write_text(json.dumps(coef, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
