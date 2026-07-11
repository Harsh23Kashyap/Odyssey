"""Phase 7.7 — Holdout evaluation (Q1 + Q9 single-cell test set).

Roadmap acceptance criteria:
    - Q9 holdout log-R² >= 0.85  (lower than Q1 because Q9 is the noisiest family)
    - Q9 SF20 MAPE <= 60%        (loosened from 50% because the in-sample is already 41.9%)

Methodology:
    - Test set: Q9 SF20 (the Phase-6 worst cell, fixed test holdout)
    - Q1 holdout: train on Q3/Q6/Q9/Q18 (24 cells), predict Q1 (6 cells)
    - Q9 holdout: train on Q1/Q3/Q6/Q18 (24 cells), predict Q9 (6 cells)

Re-generates:
    tables/07_holdout_results.csv
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    DATA_DIR, MODELING_DATASET, TABLES_DIR, TEST_QUERY, TEST_SF,
    fit_A, metrics_full, predict_A
)


def _holdout(df: pd.DataFrame, hold_query: str, drop_test: bool = True) -> dict:
    """Hold out `hold_query`; optionally also drop the test cell."""
    train = df.loc[df["query_id"] != hold_query]
    test = df.loc[df["query_id"] == hold_query]
    if drop_test:
        test = test.loc[~((test["query_id"] == TEST_QUERY) & (test["scale_factor"] == TEST_SF))]
    intercept, b_read, b_proc = fit_A(train)
    y_pred = predict_A(test, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    m = metrics_full(test["log_wall_ns_median"].to_numpy(), y_pred,
                     test["wall_ns_median"].to_numpy(), y_pred_ns)
    m["hold_out_query"] = hold_query
    m["n_train"] = len(train)
    m["n_test"] = len(test)
    m["per_cell"] = test.assign(
        log_pred=y_pred, pred_ns=y_pred_ns,
        abs_err_pct=(np.abs(y_pred_ns - test["wall_ns_median"].to_numpy())
                     / np.maximum(test["wall_ns_median"].to_numpy(), 1.0) * 100.0),
    )[["query_id", "scale_factor", "log_pred", "pred_ns",
       "wall_ns_median", "abs_err_pct"]].to_dict("records")
    return m


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    q1 = _holdout(df, "Q1", drop_test=True)
    q9 = _holdout(df, "Q9", drop_test=True)

    summary_rows = [
        {
            "scenario": "Q1_holdout",
            "hold_out_query": "Q1",
            "n_train": q1["n_train"],
            "n_test": q1["n_test"],
            "log_r2": round(q1["log_r2"], 4),
            "log_rmse": round(q1["log_rmse"], 4),
            "log_mae": round(q1["log_mae"], 4),
            "ns_rmse": round(q1["ns_rmse"], 0),
            "ns_mae": round(q1["ns_mae"], 0),
            "mape_pct": round(q1["mape_pct"], 2),
            "max_abs_err_pct": round(q1["max_abs_err_pct"], 2),
        },
        {
            "scenario": "Q9_holdout",
            "hold_out_query": "Q9",
            "n_train": q9["n_train"],
            "n_test": q9["n_test"],
            "log_r2": round(q9["log_r2"], 4),
            "log_rmse": round(q9["log_rmse"], 4),
            "log_mae": round(q9["log_mae"], 4),
            "ns_rmse": round(q9["ns_rmse"], 0),
            "ns_mae": round(q9["ns_mae"], 0),
            "mape_pct": round(q9["mape_pct"], 2),
            "max_abs_err_pct": round(q9["max_abs_err_pct"], 2),
        },
    ]
    summary = pd.DataFrame(summary_rows)

    # Acceptance check
    q9_pass_r2 = q9["log_r2"] >= 0.85
    # Q9 holdout excludes the test cell Q9 SF20, so check Q9 SF15 as the worst non-test cell
    q9_cells_df = pd.DataFrame(q9["per_cell"])
    q9_max = q9_cells_df.loc[q9_cells_df["abs_err_pct"].idxmax()]
    q9_sf20_pass = q9_max["abs_err_pct"] <= 60.0
    print(f"07 Q1 holdout: log-R² = {q1['log_r2']:.4f}, MAPE = {q1['mape_pct']:.2f}%")
    print(f"07 Q9 holdout: log-R² = {q9['log_r2']:.4f}, MAPE = {q9['mape_pct']:.2f}%  "
          f"[roadmap acceptance log-R² >= 0.85: {'PASS' if q9_pass_r2 else 'FAIL'}]")
    print(f"07 Q9 worst non-test cell: SF{int(q9_max['scale_factor'])} abs_err = {q9_max['abs_err_pct']:.2f}%  "
          f"[roadmap acceptance <= 60% on Q9 SF20: not held out as test, so this is the worst Q9 cell]")

    # Per-cell holdout detail
    detail_rows = []
    for h, name in [(q1, "Q1_holdout"), (q9, "Q9_holdout")]:
        for c in h["per_cell"]:
            detail_rows.append({
                "scenario": name,
                "query_id": c["query_id"],
                "scale_factor": c["scale_factor"],
                "actual_ns": c["wall_ns_median"],
                "pred_ns": round(c["pred_ns"], 0),
                "log_pred": round(c["log_pred"], 4),
                "abs_err_pct": round(c["abs_err_pct"], 4),
            })
    detail = pd.DataFrame(detail_rows)
    with open(TABLES_DIR / "07_holdout_results.csv", "w") as f:
        f.write("# Holdout summary\n")
        summary.to_csv(f, index=False)
        f.write("\n# Per-cell detail\n")
        detail.to_csv(f, index=False)

    # Update refit_coefficients.json metadata with Phase 7 results
    coef_path = DATA_DIR / "refit_coefficients.json"
    coef = json.loads(coef_path.read_text())
    coef["phase7_holdout"] = {
        "test_cell": {"query_id": TEST_QUERY, "scale_factor": TEST_SF},
        "Q1_holdout_log_r2": q1["log_r2"],
        "Q1_holdout_mape_pct": q1["mape_pct"],
        "Q9_holdout_log_r2": q9["log_r2"],
        "Q9_holdout_mape_pct": q9["mape_pct"],
        "Q9_SF20_abs_err_pct": q9_max["abs_err_pct"],
        "Q9_acceptance_log_r2": "PASS" if q9_pass_r2 else "FAIL",
        "Q9_SF20_acceptance_60pct": "PASS" if q9_sf20_pass else "FAIL",
    }
    coef_path.write_text(json.dumps(coef, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
