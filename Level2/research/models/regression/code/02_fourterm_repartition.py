"""Phase 6.2.C — Model C: 4-term mentor form (with Repartition).

log1p(wall) ~ log1p(read) + log1p(repartition) + log1p(join+aggregate+light_proc) + intercept

Hypothesis (from Phase 5.6 + 5.4): Δlog-R² ≥ +0.05 vs Model A on join-heavy cells.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validation_protocol import (
    RAW_WALL_COL, Y_COL, load_modeling_dataset, holdout_split, metrics,
)

# 4-term design: read, repartition, processing_sum (minus repartition), intercept.
PROCESSING_4TERM = [
    "log_join", "log_aggregate", "log_light_proc_phase_ns",
]


def _build_design(df: pd.DataFrame) -> pd.DataFrame:
    """Build the 4-term design matrix. NaN-safe: any phase that is 0 (or NaN)
    in the cell is treated as 0 ns before log1p → log1p(0) = 0."""
    # Fill NaN with 0; then expm1(0) = 0; log1p(0) = 0.
    read = df["log_read"].fillna(0.0)
    repart = df["log_repartition"].fillna(0.0)
    rest_sum = (
        np.expm1(df[PROCESSING_4TERM[0]].fillna(0.0))
        + np.expm1(df[PROCESSING_4TERM[1]].fillna(0.0))
        + np.expm1(df[PROCESSING_4TERM[2]].fillna(0.0))
    )
    X = pd.DataFrame({
        "log_read":           read,
        "log_repartition":    repart,
        "log_processing_rest": np.log1p(rest_sum),
    })
    return X


def main() -> int:
    df = load_modeling_dataset()
    OUT = Path(__file__).resolve().parents[1]
    TABLES = OUT / "tables"
    FIGS = OUT / "figures"
    REPORTS = OUT / "reports"
    for d in (TABLES, FIGS, REPORTS):
        d.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(42)
    queries = sorted(df["query_id"].unique().tolist())

    fold_metrics = []
    for fold_id, hold in enumerate(queries):
        tr = df.loc[df["query_id"] != hold]
        te = df.loc[df["query_id"] == hold]
        y_te = te[Y_COL].to_numpy()
        y_te_raw = te[RAW_WALL_COL].to_numpy()
        m = LinearRegression().fit(_build_design(tr), tr[Y_COL].to_numpy())
        y_pred = m.predict(_build_design(te))
        m_metrics = metrics(y_te, y_pred, y_te_raw)
        m_metrics.update({"fold": fold_id, "held_out": hold,
                          "n_train": len(tr), "n_test": len(te)})
        fold_metrics.append(m_metrics)

    keys = ("log_r2", "log_rmse", "log_mae", "ns_rmse", "ns_mae", "mape_pct")
    mean = {k: float(np.mean([m[k] for m in fold_metrics])) for k in keys}
    std = {k: float(np.std([m[k] for m in fold_metrics], ddof=1)) for k in keys}

    # Q1 holdout.
    tr_h, te_h = holdout_split(df, hold_out="Q1")
    m_h = LinearRegression().fit(_build_design(tr_h), tr_h[Y_COL].to_numpy())
    h_pred = m_h.predict(_build_design(te_h))
    h_metrics = metrics(te_h[Y_COL].to_numpy(), h_pred, te_h[RAW_WALL_COL].to_numpy())

    # Full fit for coefficients + residuals.
    m_full = LinearRegression().fit(_build_design(df), df[Y_COL].to_numpy())
    y_pred_full = m_full.predict(_build_design(df))
    full_resid = pd.DataFrame({
        "query_id":     df["query_id"].values,
        "scale_factor": df["scale_factor"].values,
        "y_actual_log": df[Y_COL].values,
        "y_pred_log":   y_pred_full,
        "residual_log": y_pred_full - df[Y_COL].values,
    })
    full_resid["y_actual_ns"] = df[RAW_WALL_COL].values
    full_resid["y_pred_ns"]   = np.expm1(y_pred_full)
    full_resid["abs_err_pct"] = np.where(
        full_resid["y_actual_ns"] > 0,
        np.abs(full_resid["y_pred_ns"] - full_resid["y_actual_ns"]) / full_resid["y_actual_ns"] * 100,
        np.nan,
    )
    full_resid["abs_residual_log"] = full_resid["residual_log"].abs()
    full_resid = full_resid.sort_values("abs_residual_log", ascending=False).reset_index(drop=True)

    # Save.
    pd.DataFrame(fold_metrics).to_csv(TABLES / "02_fourterm_repartition_cv.csv", index=False)
    full_resid.to_csv(TABLES / "02_fourterm_repartition_residuals.csv", index=False)

    # Predicted vs actual.
    fig, ax = plt.subplots(figsize=(7, 6))
    for q in sorted(df["query_id"].unique()):
        m = df["query_id"] == q
        ax.scatter(full_resid.loc[m, "y_actual_ns"],
                   full_resid.loc[m, "y_pred_ns"], label=q, s=40, alpha=0.8)
    lims = (1e5, 1e8)
    ax.plot(lims, lims, "k--", linewidth=0.8, label="y = x")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(lims)
    ax.set_ylim(lims)
    ax.set_xlabel("Actual wall time (ns)")
    ax.set_ylabel("Predicted wall time (ns, in-sample)")
    ax.set_title("Model C: 4-term Repartition (in-sample)")
    ax.legend()
    ax.grid(True, which="both", linewidth=0.3, alpha=0.4)
    fig.tight_layout()
    fig.savefig(FIGS / "02_fourterm_repartition_pred_vs_actual.png", dpi=150)
    plt.close(fig)

    coefs = {
        "model": "C_4term_repartition",
        "intercept": float(m_full.intercept_),
        "coefficients": {
            "log_read":           float(m_full.coef_[0]),
            "log_repartition":    float(m_full.coef_[1]),
            "log_processing_rest": float(m_full.coef_[2]),
        },
        "in_sample": {
            "log_r2":   float(1 - np.sum((y_pred_full - df[Y_COL].values) ** 2)
                                 / np.sum((df[Y_COL].values - df[Y_COL].mean()) ** 2)),
            "log_rmse": float(np.sqrt(np.mean((y_pred_full - df[Y_COL].values) ** 2))),
            "log_mae":  float(np.mean(np.abs(y_pred_full - df[Y_COL].values))),
        },
        "loocv_mean": {k: float(v) for k, v in mean.items()},
        "loocv_std":  {k: float(v) for k, v in std.items()},
        "holdout_Q1": {k: float(v) for k, v in h_metrics.items()},
    }
    (TABLES / "02_fourterm_repartition_coefficients.json").write_text(
        json.dumps(coefs, indent=2) + "\n"
    )

    report = [
        "# Model C — 4-term Repartition",
        "",
        "_Generated by `code/02_fourterm_repartition.py` on 2026-07-06_",
        "",
        "## Specification",
        "",
        "```",
        "log1p(wall) ~ β₀ + β_read  · log1p(read_phase_ns)",
        "                  + β_repart · log1p(repartition_phase_ns)",
        "                  + β_proc  · log1p(join + aggregate + light_proc)   # raw-ns sum then log1p",
        "```",
        "",
        "The Phase-5 hand-off recommendation: bring Repartition out of the Processing bucket (it has r=0.80 with wall-time, +267% outlier drift on Q9 SF20) and the rest of processing into a residual term.",
        "",
        "## 5-fold leave-one-query-out CV",
        "",
        "| Fold | Held-out | log-R² | log-RMSE | MAPE (%) | n train / test |",
        "|---|---|---:|---:|---:|---|",
    ]
    for fm in fold_metrics:
        report.append(
            f"| {fm['fold']} | {fm['held_out']} | {fm['log_r2']:.4f} | "
            f"{fm['log_rmse']:.4f} | {fm['mape_pct']:.2f} | "
            f"{fm['n_train']} / {fm['n_test']} |"
        )
    report += [
        "",
        "**Mean:**",
        f"- log-R²:    {mean['log_r2']:.4f} ± {std['log_r2']:.4f}",
        f"- log-RMSE:  {mean['log_rmse']:.4f} ± {std['log_rmse']:.4f}",
        f"- MAPE:      {mean['mape_pct']:.2f} % ± {std['mape_pct']:.2f}",
        "",
        "## Q1 holdout",
        "",
        f"- log-R²:    {h_metrics['log_r2']:.4f}",
        f"- MAPE:      {h_metrics['mape_pct']:.2f} %",
        "",
        "## Coefficient table (in-sample)",
        "",
        "| feature | coefficient |",
        f"|---|---|",
        f"| intercept | {m_full.intercept_:.6f} |",
        f"| log_read | {m_full.coef_[0]:.6f} |",
        f"| log_repartition | {m_full.coef_[1]:.6f} |",
        f"| log_processing_rest | {m_full.coef_[2]:.6f} |",
        "",
        "## Strengths",
        "",
        "- **Repartition is its own term** (the Phase-5 finding is now first-class in the model).",
        "- **Same 4 coefficients** as the mentor's 3-term form, but Repartition is uncoupled from the Processing bucket.",
        "",
        "## Weaknesses",
        "",
        "- **Only 4 free parameters**; interaction terms are still missing (handled in 6.2.D).",
        "- **No query_id one-hot** (handled in 6.2.B).",
    ]
    (REPORTS / "02_fourterm_repartition.md").write_text("\n".join(report) + "\n")

    print(f"wrote {TABLES / '02_fourterm_repartition_cv.csv'}")
    print(f"wrote {TABLES / '02_fourterm_repartition_residuals.csv'}")
    print(f"wrote {TABLES / '02_fourterm_repartition_coefficients.json'}")
    print(f"wrote {FIGS / '02_fourterm_repartition_pred_vs_actual.png'}")
    print(f"wrote {REPORTS / '02_fourterm_repartition.md'}")
    print()
    print(f"5-fold LOOQ CV: log-R² = {mean['log_r2']:.4f} ± {std['log_r2']:.4f}, "
          f"MAPE = {mean['mape_pct']:.2f} % ± {std['mape_pct']:.2f}")
    print(f"Q1 holdout:    log-R² = {h_metrics['log_r2']:.4f}, MAPE = {h_metrics['mape_pct']:.2f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
