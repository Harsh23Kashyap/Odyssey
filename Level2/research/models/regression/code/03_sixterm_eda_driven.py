"""Phase 6.2.D — Model D: 6-term EDA-driven (full Phase-5 hand-off design).

log1p(wall) ~ log1p(read) + log1p(decode) + log1p(repartition) + log1p(join) + log1p(aggregate) + log1p(light_proc)
              + log_scale_factor + n_joins + log_output_rows

No interaction terms. (Interactions in 6.2.F polynomial if justified.)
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
    DEFAULT_X_COLS, RAW_WALL_COL, Y_COL,
    load_modeling_dataset, holdout_split, metrics,
)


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

    # Phase-5 hand-off: 13 features (5 dummies + log_scale_factor + 7 per-phase + n_joins
    # + log_output_rows). The "light_proc" is already part of the default X_COLS.
    X_COLS = DEFAULT_X_COLS

    fold_metrics = []
    for fold_id, hold in enumerate(queries):
        tr = df.loc[df["query_id"] != hold]
        te = df.loc[df["query_id"] == hold]
        y_te = te[Y_COL].to_numpy()
        y_te_raw = te[RAW_WALL_COL].to_numpy()
        # NaN safety: per-cell phase medians can be 0 for some queries (Q6 has no
        # Repartition, Q1 has no Join). The default X_COLS only have log_* values; we
        # need to convert missing back to 0 before fitting.
        Xtr = tr[X_COLS].fillna(0.0)
        Xte = te[X_COLS].fillna(0.0)
        m = LinearRegression().fit(Xtr, tr[Y_COL].to_numpy())
        y_pred = m.predict(Xte)
        m_metrics = metrics(y_te, y_pred, y_te_raw)
        m_metrics.update({"fold": fold_id, "held_out": hold,
                          "n_train": len(tr), "n_test": len(te)})
        fold_metrics.append(m_metrics)

    keys = ("log_r2", "log_rmse", "log_mae", "ns_rmse", "ns_mae", "mape_pct")
    mean = {k: float(np.mean([m[k] for m in fold_metrics])) for k in keys}
    std = {k: float(np.std([m[k] for m in fold_metrics], ddof=1)) for k in keys}

    # Q1 holdout.
    tr_h, te_h = holdout_split(df, hold_out="Q1")
    Xtr_h = tr_h[X_COLS].fillna(0.0)
    Xte_h = te_h[X_COLS].fillna(0.0)
    m_h = LinearRegression().fit(Xtr_h, tr_h[Y_COL].to_numpy())
    h_pred = m_h.predict(Xte_h)
    h_metrics = metrics(te_h[Y_COL].to_numpy(), h_pred, te_h[RAW_WALL_COL].to_numpy())

    # Full fit + coefficients + residuals.
    Xall = df[X_COLS].fillna(0.0)
    m_full = LinearRegression().fit(Xall, df[Y_COL].to_numpy())
    y_pred_full = m_full.predict(Xall)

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

    pd.DataFrame(fold_metrics).to_csv(TABLES / "03_sixterm_eda_driven_cv.csv", index=False)
    full_resid.to_csv(TABLES / "03_sixterm_eda_driven_residuals.csv", index=False)

    # Figure.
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
    ax.set_title("Model D: 6-term EDA-driven (in-sample)")
    ax.legend()
    ax.grid(True, which="both", linewidth=0.3, alpha=0.4)
    fig.tight_layout()
    fig.savefig(FIGS / "03_sixterm_eda_driven_pred_vs_actual.png", dpi=150)
    plt.close(fig)

    coefs = {
        "model": "D_6term_eda_driven",
        "intercept": float(m_full.intercept_),
        "coefficients": dict(zip(X_COLS, [float(c) for c in m_full.coef_])),
        "in_sample": {
            "log_r2":   float(1 - np.sum((y_pred_full - df[Y_COL].values) ** 2)
                                 / np.sum((df[Y_COL].values - df[Y_COL].mean()) ** 2)),
            "log_rmse": float(np.sqrt(np.mean((y_pred_full - df[Y_COL].values) ** 2))),
            "log_mae":  float(np.mean(np.abs(y_pred_full - df[Y_COL].values))),
        },
        "loocv_mean": {k: float(v) for k, v in mean.items()},
        "loocv_std":  {k: float(v) for k, v in std.items()},
        "holdout_Q1": {k: float(v) for k, v in h_metrics.items()},
        "n_features": len(X_COLS),
        "n_obs":      len(df),
    }
    (TABLES / "03_sixterm_eda_driven_coefficients.json").write_text(
        json.dumps(coefs, indent=2) + "\n"
    )

    report = [
        "# Model D — 6-term EDA-driven (full Phase-5 hand-off)",
        "",
        "_Generated by `code/03_sixterm_eda_driven.py` on 2026-07-06_",
        "",
        "## Specification",
        "",
        "```",
        "log1p(wall) ~ log_scale_factor",
        "              + log_read + log_decode + log_scan",
        "              + log_repartition + log_join + log_aggregate + log_light_proc_phase_ns",
        "              + log_output_rows",
        "              + n_joins",
        "              + query_id_Q1 + query_id_Q6 + query_id_Q3 + query_id_Q9    (Q18 = reference)",
        "```",
        "",
        f"13 features on 30 cells. log-R² baseline target ≥ 0.81 (matches Level 1 ridge on the synthetic dataset).",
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
        "## Strengths",
        "",
        "- **The full Phase-5 hand-off design matrix.**",
        "- **Query_id one-hot** absorbs scan-only vs join-heavy family intercepts.",
        "- **Per-phase terms are uncoupled** (Repartition, Join, Aggregate each get their own coefficient).",
        "",
        "## Weaknesses",
        "",
        "- **High parameter-to-observation ratio** (~14 d.f. on 24 train cells). Adjusted R² will be the honest metric; report it.",
        "- **No regularisation** — if overfit, lasso / ridge (6.2.E / 6.2.F) will help.",
        "- **No interaction terms** — added in polynomial model 6.2.F if justified.",
    ]
    (REPORTS / "03_sixterm_eda_driven.md").write_text("\n".join(report) + "\n")

    print(f"wrote {TABLES / '03_sixterm_eda_driven_cv.csv'}")
    print(f"wrote {TABLES / '03_sixterm_eda_driven_residuals.csv'}")
    print(f"wrote {TABLES / '03_sixterm_eda_driven_coefficients.json'}")
    print(f"wrote {FIGS / '03_sixterm_eda_driven_pred_vs_actual.png'}")
    print(f"wrote {REPORTS / '03_sixterm_eda_driven.md'}")
    print()
    print(f"5-fold LOOQ CV: log-R² = {mean['log_r2']:.4f} ± {std['log_r2']:.4f}, "
          f"MAPE = {mean['mape_pct']:.2f} % ± {std['mape_pct']:.2f}")
    print(f"Q1 holdout:    log-R² = {h_metrics['log_r2']:.4f}, MAPE = {h_metrics['mape_pct']:.2f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
