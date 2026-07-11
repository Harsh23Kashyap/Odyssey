"""Phase 7.4 — Generalization study (per-query and per-SF).

Re-generates:
    tables/04_per_query_sf_matrix.csv
    figures/04_boxplot_query.png
    figures/04_boxplot_sf.png
    figures/04_loglog_pred_vs_actual.png
    figures/04_query_sf_heatmap.png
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
    FIGURES_DIR, MODELING_DATASET, TABLES_DIR, fit_A, predict_A
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    intercept, b_read, b_proc = fit_A(df)
    y_pred = predict_A(df, intercept, b_read, b_proc)
    y_pred_ns = np.expm1(y_pred)
    y_true_ns = df["wall_ns_median"].to_numpy()
    abs_pct = np.abs(y_pred_ns - y_true_ns) / np.maximum(y_true_ns, 1.0) * 100.0
    df = df.copy()
    df["abs_err_pct"] = abs_pct

    # 5x6 heatmap matrix
    matrix = df.pivot_table(index="query_id", columns="scale_factor",
                            values="abs_err_pct", aggfunc="first")
    matrix = matrix.reindex(["Q1", "Q3", "Q6", "Q9", "Q18"])
    matrix.to_csv(TABLES_DIR / "04_per_query_sf_matrix.csv")

    # Boxplots
    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    data_q = [df.loc[df.query_id == q, "abs_err_pct"].values for q in ["Q1", "Q3", "Q6", "Q9", "Q18"]]
    ax.boxplot(data_q, tick_labels=["Q1", "Q3", "Q6", "Q9", "Q18"])
    ax.set_ylabel("abs err %"); ax.set_title("Per-query abs err %")
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "04_boxplot_query.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    data_sf = [df.loc[df.scale_factor == s, "abs_err_pct"].values for s in [1, 2, 5, 10, 15, 20]]
    ax.boxplot(data_sf, tick_labels=["1", "2", "5", "10", "15", "20"])
    ax.set_xlabel("scale factor"); ax.set_ylabel("abs err %")
    ax.set_title("Per-SF abs err %")
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "04_boxplot_sf.png", dpi=150)
    plt.close(fig)

    # Log-log
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    ax.scatter(y_true_ns, y_pred_ns, c="steelblue", s=40, alpha=0.8, edgecolor="k")
    lo, hi = min(y_true_ns.min(), y_pred_ns.min()), max(y_true_ns.max(), y_pred_ns.max())
    ax.plot([lo, hi], [lo, hi], "k--", lw=1)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("actual wall_ns"); ax.set_ylabel("predicted wall_ns")
    ax.set_title("Log-log pred vs actual")
    ax.grid(True, alpha=0.3)
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "04_loglog_pred_vs_actual.png", dpi=150)
    plt.close(fig)

    # Heatmap
    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    im = ax.imshow(matrix.values, aspect="auto", cmap="RdYlGn_r",
                   vmin=0, vmax=matrix.values.max())
    ax.set_xticks(range(len(matrix.columns))); ax.set_xticklabels(matrix.columns)
    ax.set_yticks(range(len(matrix.index))); ax.set_yticklabels(matrix.index)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            v = matrix.values[i, j]
            if not np.isnan(v):
                ax.text(j, i, f"{v:.1f}", ha="center", va="center", color="black", fontsize=8)
    ax.set_xlabel("scale factor"); ax.set_ylabel("query")
    ax.set_title("Per-(query,SF) MAPE — green=good, red=bad")
    fig.colorbar(im, ax=ax, label="abs err %")
    fig.tight_layout(); fig.savefig(FIGURES_DIR / "04_query_sf_heatmap.png", dpi=150)
    plt.close(fig)

    per_q = df.groupby("query_id")["abs_err_pct"].agg(["mean", "max"]).round(2)
    per_sf = df.groupby("scale_factor")["abs_err_pct"].agg(["mean", "max"]).round(2)
    print(f"04 generalization: best query = {per_q['mean'].idxmin()} ({per_q['mean'].min():.2f}%), "
          f"worst = {per_q['mean'].idxmax()} ({per_q['mean'].max():.2f}%)")
    print(f"                  best SF = {per_sf['mean'].idxmin()} ({per_sf['mean'].min():.2f}%), "
          f"worst = {per_sf['mean'].idxmax()} ({per_sf['mean'].max():.2f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
