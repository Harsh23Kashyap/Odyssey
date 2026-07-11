"""Phase 7.2 — Prediction accuracy & per-cell residual analysis.

Re-generates:
    tables/02_per_cell_residuals.csv
    tables/02_by_query.csv
    tables/02_by_sf.csv
    tables/02_by_query_sf.csv
    tables/02_worst_cells.csv
    figures/02_predicted_vs_actual.png
    figures/02_residual_distribution.png
    figures/02_residuals_vs_sf.png
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    FIGURES_DIR, MODELING_DATASET, TABLES_DIR, fit_A, per_cell_residuals, predict_A
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    y_true_ns = df["wall_ns_median"].to_numpy()
    df_out = df[["query_id", "scale_factor", "n_timed", "wall_ns_median"]].copy()
    df_out["log_actual"] = df["log_wall_ns_median"].values
    df_out["log_predicted"] = y_pred
    df_out["residual_log"] = y_pred - df["log_wall_ns_median"].values
    df_out["actual_ns"] = y_true_ns
    df_out["predicted_ns"] = y_pred_ns
    df_out["abs_err_ns"] = np.abs(y_pred_ns - y_true_ns)
    df_out["abs_err_pct"] = df_out["abs_err_ns"] / np.maximum(y_true_ns, 1.0) * 100.0
    df_out["log_abs_err"] = np.abs(df_out["residual_log"])
    df_out["log_err"] = df_out["residual_log"]
    df_out["residual_pct_signed"] = (y_pred_ns - y_true_ns) / np.maximum(y_true_ns, 1.0) * 100.0
    df_out["signed_err_pct"] = df_out["residual_pct_signed"]
    df_out["abs_err_log"] = df_out["log_abs_err"]
    df_out["underestimate"] = df_out["signed_err_pct"] < 0
    df_out = df_out.sort_values("log_abs_err", ascending=False).reset_index(drop=True)
    df_out.to_csv(TABLES_DIR / "02_per_cell_residuals.csv", index=False)

    by_query = df_out.groupby("query_id").agg(
        n=("query_id", "size"),
        mean_abs_err_pct=("abs_err_pct", "mean"),
        median_abs_err_pct=("abs_err_pct", "median"),
        max_abs_err_pct=("abs_err_pct", "max"),
    ).reset_index().sort_values("mean_abs_err_pct", ascending=False)
    by_query.to_csv(TABLES_DIR / "02_by_query.csv", index=False)

    by_sf = df_out.groupby("scale_factor").agg(
        n=("scale_factor", "size"),
        mean_abs_err_pct=("abs_err_pct", "mean"),
        median_abs_err_pct=("abs_err_pct", "median"),
        max_abs_err_pct=("abs_err_pct", "max"),
    ).reset_index().sort_values("scale_factor")
    by_sf.to_csv(TABLES_DIR / "02_by_sf.csv", index=False)

    by_qsf = df_out.groupby(["query_id", "scale_factor"]).agg(
        n=("query_id", "size"),
        abs_err_pct=("abs_err_pct", "first"),
    ).reset_index()
    by_qsf["mape_pct"] = by_qsf["abs_err_pct"]
    by_qsf[["query_id", "scale_factor", "n", "mape_pct"]].to_csv(
        TABLES_DIR / "02_by_query_sf.csv", index=False
    )

    worst = df_out.nlargest(5, "abs_err_pct")[
        ["query_id", "scale_factor", "n_timed", "actual_ns", "predicted_ns",
         "abs_err_ns", "abs_err_pct", "log_abs_err", "log_err"]
    ]
    worst.to_csv(TABLES_DIR / "02_worst_cells.csv", index=False)

    # --- Figures ---
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.scatter(y_true_ns, y_pred_ns, c="steelblue", s=40, alpha=0.8, edgecolor="k")
    lo, hi = min(y_true_ns.min(), y_pred_ns.min()), max(y_true_ns.max(), y_pred_ns.max())
    ax.plot([lo, hi], [lo, hi], "k--", lw=1, label="y = x")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Actual wall_ns (log)"); ax.set_ylabel("Predicted wall_ns (log)")
    ax.set_title(f"Predicted vs Actual — Model A\nmean abs err = {df_out['abs_err_pct'].mean():.2f}%, max = {df_out['abs_err_pct'].max():.2f}%")
    ax.legend(); ax.grid(True, alpha=0.3)
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "02_predicted_vs_actual.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    ax.hist(df_out["residual_log"], bins=20, color="steelblue", edgecolor="k", alpha=0.7)
    ax.axvline(0, color="k", linestyle="--", lw=1)
    ax.set_xlabel("residual_log (log_pred − log_actual)"); ax.set_ylabel("count")
    ax.set_title(f"Residual distribution — Model A\nmean = {df_out['residual_log'].mean():.4f}, std = {df_out['residual_log'].std():.4f}")
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "02_residual_distribution.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    colors = {"Q1": "tab:blue", "Q3": "tab:orange", "Q6": "tab:green",
              "Q9": "tab:red", "Q18": "tab:purple"}
    for q, sub in df_out.groupby("query_id"):
        sub = sub.sort_values("scale_factor")
        ax.plot(sub["scale_factor"], sub["abs_err_pct"], "o-", label=q, color=colors.get(q, "gray"))
    ax.set_xlabel("scale factor"); ax.set_ylabel("abs err %")
    ax.set_title("Residual magnitude vs scale factor, per query")
    ax.legend(); ax.grid(True, alpha=0.3)
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "02_residuals_vs_sf.png", dpi=150)
    plt.close(fig)

    print(f"02: mean abs err = {df_out['abs_err_pct'].mean():.4f}%, "
          f"median = {df_out['abs_err_pct'].median():.4f}%, "
          f"max = {df_out['abs_err_pct'].max():.4f}%")
    print(f"     worst cell: {df_out.iloc[0]['query_id']} SF{df_out.iloc[0]['scale_factor']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
