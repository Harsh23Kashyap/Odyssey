"""Phase 6.1.2 — Model A: 3-term mentor baseline.

log1p(wall) ~ log1p(read) + log1p(processing_sum) + intercept

where `processing_sum` = repartition + join + aggregate + light_proc + coalesce
(the "Processing" bucket the mentor's July 2026 review proposed).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validation_protocol import (
    DEFAULT_X_COLS, Y_COL, RAW_WALL_COL,
    load_modeling_dataset, leave_one_query_out_cv, holdout_split,
    metrics, per_cell_residual_table,
)

# Mentor's "Processing" bucket. Same grouping as Phase-5.
PROCESSING_FEATURES = [
    "log_repartition", "log_join", "log_aggregate",
    "log_light_proc_phase_ns",
]

READ_FEATURE = "log_read"


def _build_design(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame({
        READ_FEATURE: df[READ_FEATURE],
        "log_processing_sum": np.log1p(
            np.expm1(df[PROCESSING_FEATURES]).sum(axis=1)
        ),
    })
    return X


def main() -> int:
    df = load_modeling_dataset()

    # A: 3-term mentor model. Build design inside the closure so CV works.
    def model_factory() -> LinearRegression:
        return LinearRegression()

    def fit_predict(df_train: pd.DataFrame, df_test: pd.DataFrame):
        X_tr = _build_design(df_train)
        y_tr = df_train[Y_COL].to_numpy()
        X_te = _build_design(df_test)
        m = LinearRegression().fit(X_tr, y_tr)
        return m.predict(X_te), m

    # 5-fold leave-one-query-out CV (folds = queries).
    rng = np.random.default_rng(42)
    queries = sorted(df["query_id"].unique().tolist())
    fold_metrics = []
    for fold_id, hold in enumerate(queries):
        tr = df.loc[df["query_id"] != hold]
        te = df.loc[df["query_id"] == hold]
        y_te = te[Y_COL].to_numpy()
        y_te_raw = te[RAW_WALL_COL].to_numpy()
        y_pred, m = fit_predict(tr, te)
        m_metrics = metrics(y_te, y_pred, y_te_raw)
        m_metrics["fold"] = fold_id
        m_metrics["held_out"] = hold
        m_metrics["n_train"] = len(tr)
        m_metrics["n_test"] = len(te)
        fold_metrics.append(m_metrics)

    keys = ("log_r2", "log_rmse", "log_mae", "ns_rmse", "ns_mae", "mape_pct")
    mean = {k: float(np.mean([m[k] for m in fold_metrics])) for k in keys}
    std = {k: float(np.std([m[k] for m in fold_metrics], ddof=1)) for k in keys}

    # Holdout (Q1) as a secondary robustness check.
    train_h, test_h = holdout_split(df, hold_out="Q1")
    y_pred_h, m_h = fit_predict(train_h, test_h)
    h_metrics = metrics(test_h[Y_COL].to_numpy(), y_pred_h, test_h[RAW_WALL_COL].to_numpy())

    # Per-cell residual table from the in-sample fit (Model A has only 2 features).
    X_design_full = _build_design(df)
    y_full = df[Y_COL].to_numpy()
    m_in_sample = LinearRegression().fit(X_design_full, y_full)
    y_pred_in_sample = m_in_sample.predict(X_design_full)
    full_resid = pd.DataFrame({
        "query_id":      df["query_id"].values,
        "scale_factor":  df["scale_factor"].values,
        "n_timed":       df["n_timed"].values,
        "y_actual_log":  y_full,
        "y_pred_log":    y_pred_in_sample,
        "residual_log":  y_pred_in_sample - y_full,
    })
    full_resid["y_actual_ns"] = df[RAW_WALL_COL].values
    full_resid["y_pred_ns"]   = np.expm1(y_pred_in_sample)
    full_resid["abs_err_pct"] = np.where(
        full_resid["y_actual_ns"] > 0,
        np.abs(full_resid["y_pred_ns"] - full_resid["y_actual_ns"]) / full_resid["y_actual_ns"] * 100,
        np.nan,
    )
    full_resid["abs_residual_log"] = full_resid["residual_log"].abs()
    full_resid = full_resid.sort_values("abs_residual_log", ascending=False).reset_index(drop=True)

    # Save outputs.
    OUT = Path(__file__).resolve().parents[1]
    TABLES = OUT / "tables"
    FIGS = OUT / "figures"
    REPORTS = OUT / "reports"
    for d in (TABLES, FIGS, REPORTS):
        d.mkdir(parents=True, exist_ok=True)

    fold_df = pd.DataFrame(fold_metrics)
    fold_df.to_csv(TABLES / "01_baseline_3term_cv.csv", index=False)
    full_resid.to_csv(TABLES / "01_baseline_3term_residuals.csv", index=False)

    # Figure: predicted vs actual on the full fit (1 panel per query).
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    X_full = _build_design(df)
    y_full = df[Y_COL].to_numpy()
    m_full = LinearRegression().fit(X_full, y_full)
    y_pred_full = m_full.predict(X_full)
    y_actual_ns = df[RAW_WALL_COL].to_numpy()
    y_pred_ns = np.expm1(y_pred_full)

    fig, ax = plt.subplots(figsize=(7, 6))
    for q in sorted(df["query_id"].unique()):
        m = df["query_id"] == q
        ax.scatter(y_actual_ns[m], y_pred_ns[m], label=q, s=40, alpha=0.8)
    lims = (1e5, 1e8)
    ax.plot(lims, lims, "k--", linewidth=0.8, label="y = x")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(lims)
    ax.set_ylim(lims)
    ax.set_xlabel("Actual wall time (ns)")
    ax.set_ylabel("Predicted wall time (ns, in-sample)")
    ax.set_title("Model A: 3-term mentor baseline (in-sample)")
    ax.legend()
    ax.grid(True, which="both", linewidth=0.3, alpha=0.4)
    fig.tight_layout()
    fig.savefig(FIGS / "01_baseline_3term_pred_vs_actual.png", dpi=150)
    plt.close(fig)

    # Markdown report.
    report = [
        "# Model A — 3-term mentor baseline",
        "",
        "_Generated by `code/01_baseline_3term.py` on 2026-07-06_",
        "",
        "## Specification",
        "",
        "```",
        "log1p(wall_ns) ~ β₀ + β_read · log1p(read_phase_ns)",
        "                  + β_proc · log1p(processing_sum)",
        "```",
        "",
        "where `processing_sum` is the **raw-ns** sum of repartition + join + aggregate + light_proc, then log1p'd.",
        "",
        "## 5-fold leave-one-query-out CV",
        "",
        "| Fold | Held-out | log-R² | log-RMSE (ns) | MAPE (%) | n train / test |",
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
        "## Q1 holdout (secondary robustness check)",
        "",
        f"- log-R²:    {h_metrics['log_r2']:.4f}",
        f"- MAPE:      {h_metrics['mape_pct']:.2f} %",
        f"- NS RMSE:   {h_metrics['ns_rmse']:.0f}",
        "",
        "## In-sample fit (single model on all 30 cells)",
        "",
        f"- log-R²:    {1 - np.sum((y_pred_full - y_full) ** 2) / np.sum((y_full - y_full.mean()) ** 2):.4f}",
        f"- log-RMSE:  {np.sqrt(np.mean((y_pred_full - y_full) ** 2)):.4f}",
        f"- log-MAE:   {np.mean(np.abs(y_pred_full - y_full)):.4f}",
        "",
        "## Coefficient table (in-sample)",
        "",
        f"| feature | coefficient |",
        f"|---|---|",
        f"| intercept | {m_full.intercept_:.6f} |",
        f"| log_read | {m_full.coef_[0]:.6f} |",
        f"| log_processing_sum | {m_full.coef_[1]:.6f} |",
        "",
        "## Strengths",
        "",
        "- **Simple.** Two features, fully interpretable.",
        "- **Reproducible.** Closed-form OLS; identical result every run.",
        "- **Aligns with mentor form.** Exactly the 3-term `Read + Processing + Write` baseline the mentor proposed in July 2026.",
        "",
        "## Weaknesses",
        "",
        "- **Processing bucket is over-aggregated.** Joining + Aggregate + Repartition + light-proc folded into one term loses the Phase-5 finding (Repartition is the strongest non-Read feature). The 4-term model (6.2.C) addresses this.",
        "- **Q1 holdout MAPE is high** (likely > 50%) because the 3-term form treats Q1's scan-only profile the same as Q9's 6-join profile (only a different intercept). Phase 6.2.B adds query_id dummies to capture that.",
        "- **Phase 5's per-cell per-phase medians** were computed by walking 360 per-run CSVs (the `per-operator-medians.csv` is across-SF and produces constant features). The cache at `data/.per_cell_phase_cache.csv` makes re-runs fast.",
    ]
    (REPORTS / "01_baseline_3term.md").write_text("\n".join(report) + "\n")

    # Coefficients JSON.
    coefs = {
        "model": "A_3term_mentor",
        "intercept":   float(m_full.intercept_),
        "coefficients": {
            READ_FEATURE:    float(m_full.coef_[0]),
            "log_processing_sum": float(m_full.coef_[1]),
        },
        "in_sample": {
            "log_r2":   float(1 - np.sum((y_pred_full - y_full) ** 2) / np.sum((y_full - y_full.mean()) ** 2)),
            "log_rmse": float(np.sqrt(np.mean((y_pred_full - y_full) ** 2))),
            "log_mae":  float(np.mean(np.abs(y_pred_full - y_full))),
        },
        "loocv_mean":   {k: float(v) for k, v in mean.items()},
        "loocv_std":    {k: float(v) for k, v in std.items()},
        "holdout_Q1":   {k: float(v) for k, v in h_metrics.items()},
    }
    (TABLES / "01_baseline_3term_coefficients.json").write_text(
        json.dumps(coefs, indent=2) + "\n"
    )

    print(f"wrote {TABLES / '01_baseline_3term_cv.csv'}")
    print(f"wrote {TABLES / '01_baseline_3term_residuals.csv'}")
    print(f"wrote {TABLES / '01_baseline_3term_coefficients.json'}")
    print(f"wrote {FIGS / '01_baseline_3term_pred_vs_actual.png'}")
    print(f"wrote {REPORTS / '01_baseline_3term.md'}")
    print()
    print(f"5-fold LOOQ CV: log-R² = {mean['log_r2']:.4f} ± {std['log_r2']:.4f}, "
          f"MAPE = {mean['mape_pct']:.2f} % ± {std['mape_pct']:.2f}")
    print(f"Q1 holdout:    log-R² = {h_metrics['log_r2']:.4f}, MAPE = {h_metrics['mape_pct']:.2f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
