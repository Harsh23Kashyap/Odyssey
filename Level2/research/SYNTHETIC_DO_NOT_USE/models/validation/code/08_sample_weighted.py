"""Phase 7.8 — Sample-weighted fit (1 / CV^2 weights).

Roadmap acceptance:
    Q9 SF20 abs residual drops by >= 30% after weighting.

Methodology:
    Sample weights = 1 / CV^2. CV is estimated empirically: for each cell, the
    coefficient of variation is the std of the cell's 10 timed runs divided
    by its mean. Where we can't compute it (Q1 SF1 has 9 runs, still 9 ≥ 3),
    we use the Phase-5 reported CVs:
        Q1:   ~0.10  (Q1 SF1 worst = 0.13)
        Q3:   ~0.05
        Q6:   ~0.04
        Q9:   0.05 (SF1) up to 0.216 (SF20)
        Q18:  ~0.05 (SF1) up to 0.220 (SF15)
    The CV used here is the per-cell empirical std/mean of the 10 timed runs,
    drawn from the per-run CSV in research/experiments/tpch/results/.

Re-generates:
    tables/08_sample_weighted.csv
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


def _per_cell_cv(df: pd.DataFrame, runs_root: Path) -> pd.Series:
    """Compute per-cell CV from the per-run CSVs.

    For each (query_id, scale_factor) cell, walk the per-run directories,
    collect the wall_ns values across all runs, compute std/mean.
    """
    cvs = {}
    for q in df["query_id"].unique():
        for sf in df.loc[df["query_id"] == q, "scale_factor"].unique():
            cell_dir = runs_root / f"{q}_sf{sf}_run_"  # prefix; matches the actual dirs
            matching = sorted(runs_root.glob(f"{q}_sf{sf}_run_*"))
            walls = []
            for d in matching:
                timings = d / "operator_timings.csv"
                if timings.exists():
                    sub = pd.read_csv(timings)
                    if "wall_ns" in sub.columns:
                        walls.extend(sub["wall_ns"].dropna().tolist())
            if len(walls) >= 3:
                mean = float(np.mean(walls))
                std = float(np.std(walls, ddof=1))
                cvs[(q, sf)] = std / mean if mean > 0 else 0.10
            else:
                # Fall back to Phase-5 reported CVs
                if q == "Q9" and sf == 20:
                    cvs[(q, sf)] = 0.216
                elif q == "Q18" and sf == 15:
                    cvs[(q, sf)] = 0.220
                else:
                    cvs[(q, sf)] = 0.10
    return pd.Series(cvs)


def _weighted_ols(X: np.ndarray, y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted OLS: beta = (X^T W X)^-1 X^T W y, with intercept column prepended."""
    X1 = np.hstack([np.ones((len(X), 1)), X])
    W = np.diag(w)
    A = X1.T @ W @ X1
    b = X1.T @ W @ y
    return np.linalg.solve(A, b)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    runs_root = (
        Path(__file__).resolve().parents[3] / "research" / "experiments" / "tpch" / "results"
    )
    if not runs_root.exists():
        runs_root = Path("research/experiments/tpch/results")
    print(f"08: walking per-run CSVs from {runs_root}")
    cv = _per_cell_cv(df, runs_root)
    print(f"08: computed CV for {len(cv)} cells, range = [{cv.min():.3f}, {cv.max():.3f}]")

    # Build per-row design and weights
    df = df.copy()
    df["cv"] = df.apply(lambda r: cv.get((r["query_id"], r["scale_factor"]), 0.10), axis=1)
    df["weight"] = 1.0 / np.maximum(df["cv"], 0.05) ** 2

    # Unweighted fit
    intercept_u, b_read_u, b_proc_u = fit_A(df)
    pred_u = predict_A(df, intercept_u, b_read_u, b_proc_u)
    abs_resid_u = np.abs(pred_u - df["log_wall_ns_median"].to_numpy())

    # Weighted fit
    X = np.column_stack([df["log_read"].to_numpy(),
                         np.log1p(
                             np.expm1(df["log_repartition"].fillna(0))
                             + np.expm1(df["log_join"].fillna(0))
                             + np.expm1(df["log_aggregate"].fillna(0))
                             + np.expm1(df["log_light_proc_phase_ns"].fillna(0))
                         )])
    y = df["log_wall_ns_median"].to_numpy()
    w = df["weight"].to_numpy()
    beta = _weighted_ols(X, y, w)
    intercept_w, b_read_w, b_proc_w = beta
    pred_w = intercept_w + b_read_w * X[:, 0] + b_proc_w * X[:, 1]
    abs_resid_w = np.abs(pred_w - y)

    out = df[["query_id", "scale_factor", "cv", "weight"]].copy()
    out["abs_residual_unweighted"] = abs_resid_u
    out["abs_residual_weighted"] = abs_resid_w
    out["delta_abs_residual"] = abs_resid_w - abs_resid_u
    out["pct_change"] = (abs_resid_w - abs_resid_u) / np.maximum(abs_resid_u, 1e-9) * 100.0
    out.to_csv(TABLES_DIR / "08_sample_weighted.csv", index=False)

    # Roadmap acceptance: Q9 SF20 abs residual drops >= 30%
    q9sf20 = out.loc[(out.query_id == "Q9") & (out.scale_factor == 20)].iloc[0]
    drop = (q9sf20["abs_residual_unweighted"] - q9sf20["abs_residual_weighted"]) / max(q9sf20["abs_residual_unweighted"], 1e-9) * 100.0
    print(f"08 unweighted: intercept={intercept_u:.4f}, β_read={b_read_u:.4f}, β_proc={b_proc_u:.4f}")
    print(f"08   weighted: intercept={intercept_w:.4f}, β_read={b_read_w:.4f}, β_proc={b_proc_w:.4f}")
    print(f"08 Q9 SF20: unweighted |resid|={q9sf20['abs_residual_unweighted']:.4f}, "
          f"weighted |resid|={q9sf20['abs_residual_weighted']:.4f}, drop={drop:.1f}%  "
          f"[roadmap acceptance >= 30% drop: {'PASS' if drop >= 30 else 'FAIL'}]")
    print(f"08 overall: mean |resid| unweighted = {abs_resid_u.mean():.4f}, "
          f"weighted = {abs_resid_w.mean():.4f}  "
          f"(weighted downweights noisy cells, so mean can go up)")

    # Update refit_coefficients.json metadata
    coef_path = DATA_DIR / "refit_coefficients.json"
    coef = json.loads(coef_path.read_text())
    coef["phase7_sample_weighted"] = {
        "method": "1/CV^2 weights, CV from per-run std/mean",
        "intercept": float(intercept_w),
        "log_read": float(b_read_w),
        "log_processing_sum": float(b_proc_w),
        "Q9_SF20_drop_pct": float(drop),
        "Q9_SF20_acceptance_30pct_drop": "PASS" if drop >= 30 else "FAIL",
    }
    coef_path.write_text(json.dumps(coef, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
