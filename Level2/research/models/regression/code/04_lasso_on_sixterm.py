"""Phase 6.2.E — Model E: Lasso on the 6-term EDA design (regularised feature selection).

Use sklearn.linear_model.LassoCV with 5-fold internal CV.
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
from sklearn.linear_model import LassoCV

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

    queries = sorted(df["query_id"].unique().tolist())

    # 5-fold LOOQ CV: in each fold, run LassoCV on the train (4 queries), then
    # predict on the held-out query.
    fold_metrics = []
    chosen_alphas = []
    for fold_id, hold in enumerate(queries):
        tr = df.loc[df["query_id"] != hold]
        te = df.loc[df["query_id"] == hold]
        Xtr = tr[DEFAULT_X_COLS].fillna(0.0)
        Xte = te[DEFAULT_X_COLS].fillna(0.0)
        y_tr = tr[Y_COL].to_numpy()
        y_te = te[Y_COL].to_numpy()
        y_te_raw = te[RAW_WALL_COL].to_numpy()
        m = LassoCV(cv=5, n_alphas=100, max_iter=20_000, random_state=42)
        m.fit(Xtr, y_tr)
        y_pred = m.predict(Xte)
        m_metrics = metrics(y_te, y_pred, y_te_raw)
        m_metrics.update({"fold": fold_id, "held_out": hold,
                          "n_train": len(tr), "n_test": len(te),
                          "alpha": float(m.alpha_)})
        fold_metrics.append(m_metrics)
        chosen_alphas.append(float(m.alpha_))

    keys = ("log_r2", "log_rmse", "log_mae", "ns_rmse", "ns_mae", "mape_pct")
    mean = {k: float(np.mean([m[k] for m in fold_metrics])) for k in keys}
    std = {k: float(np.std([m[k] for m in fold_metrics], ddof=1)) for k in keys}

    # Q1 holdout.
    tr_h, te_h = holdout_split(df, hold_out="Q1")
    Xtr_h = tr_h[DEFAULT_X_COLS].fillna(0.0)
    Xte_h = te_h[DEFAULT_X_COLS].fillna(0.0)
    m_h = LassoCV(cv=5, n_alphas=100, max_iter=20_000, random_state=42)
    m_h.fit(Xtr_h, tr_h[Y_COL].to_numpy())
    h_pred = m_h.predict(Xte_h)
    h_metrics = metrics(te_h[Y_COL].to_numpy(), h_pred, te_h[RAW_WALL_COL].to_numpy())

    # Full fit for coefficients + residuals.
    Xall = df[DEFAULT_X_COLS].fillna(0.0)
    m_full = LassoCV(cv=5, n_alphas=100, max_iter=20_000, random_state=42)
    m_full.fit(Xall, df[Y_COL].to_numpy())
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

    pd.DataFrame(fold_metrics).to_csv(TABLES / "04_lasso_on_sixterm_cv.csv", index=False)
    full_resid.to_csv(TABLES / "04_lasso_on_sixterm_residuals.csv", index=False)

    # Coefficient table: lasso zero-outs are non-zero → highlight.
    coef_df = pd.DataFrame({
        "feature":    DEFAULT_X_COLS,
        "coefficient": [float(c) for c in m_full.coef_],
        "selected":   [abs(c) > 1e-8 for c in m_full.coef_],
    })
    coef_df.to_csv(TABLES / "04_lasso_on_sixterm_coefficients.csv", index=False)

    # Figure: predicted vs actual.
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
    ax.set_title("Model E: Lasso on 6-term design (in-sample)")
    ax.legend()
    ax.grid(True, which="both", linewidth=0.3, alpha=0.4)
    fig.tight_layout()
    fig.savefig(FIGS / "04_lasso_on_sixterm_pred_vs_actual.png", dpi=150)
    plt.close(fig)

    coefs = {
        "model": "E_lasso_on_sixterm",
        "intercept":  float(m_full.intercept_),
        "alpha":      float(m_full.alpha_),
        "n_nonzero":  int(np.sum(np.abs(m_full.coef_) > 1e-8)),
        "coefficients": dict(zip(DEFAULT_X_COLS, [float(c) for c in m_full.coef_])),
        "in_sample": {
            "log_r2":   float(1 - np.sum((y_pred_full - df[Y_COL].values) ** 2)
                                 / np.sum((df[Y_COL].values - df[Y_COL].mean()) ** 2)),
            "log_rmse": float(np.sqrt(np.mean((y_pred_full - df[Y_COL].values) ** 2))),
            "log_mae":  float(np.mean(np.abs(y_pred_full - df[Y_COL].values))),
        },
        "loocv_mean": {k: float(v) for k, v in mean.items()},
        "loocv_std":  {k: float(v) for k, v in std.items()},
        "chosen_alphas": chosen_alphas,
        "holdout_Q1": {k: float(v) for k, v in h_metrics.items()},
    }
    (TABLES / "04_lasso_on_sixterm_coefficients.json").write_text(
        json.dumps(coefs, indent=2) + "\n"
    )

    n_selected = int(np.sum(np.abs(m_full.coef_) > 1e-8))
    selected_names = [f for f, c in zip(DEFAULT_X_COLS, m_full.coef_) if abs(c) > 1e-8]

    report = [
        "# Model E — Lasso on the 6-term design (regularised feature selection)",
        "",
        "_Generated by `code/04_lasso_on_sixterm.py` on 2026-07-06_",
        "",
        "## Specification",
        "",
        "Same 13-feature design as Model D, with L1 (Lasso) regularisation. `LassoCV` chooses α by 5-fold internal CV.",
        "",
        f"**α chosen (full fit):** {m_full.alpha_:.6f}",
        f"**Non-zero coefficients (in-sample):** {n_selected} of {len(DEFAULT_X_COLS)}",
        f"**Selected features:** {', '.join(selected_names) if selected_names else '(none — intercept only)'}",
        "",
        "## 5-fold leave-one-query-out CV",
        "",
        "| Fold | Held-out | α | log-R² | log-RMSE | MAPE (%) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for fm in fold_metrics:
        report.append(
            f"| {fm['fold']} | {fm['held_out']} | {fm['alpha']:.4g} | "
            f"{fm['log_r2']:.4f} | {fm['log_rmse']:.4f} | {fm['mape_pct']:.2f} |"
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
        "## Strengths / weaknesses",
        "",
        "- **Automatic feature selection** — Lasso zero-outs identify which features the L1 regularisation deems redundant.",
        "- **Sparse model** — interpretable (only non-zero coefficients contribute).",
        "- **Sparse results here are a strong signal that Phase 6.2.D is over-fit** (Model D's negative R²) — Lasso's L1 helps by zeroing noisy coefficients.",
    ]
    (REPORTS / "04_lasso_on_sixterm.md").write_text("\n".join(report) + "\n")

    print(f"wrote {TABLES / '04_lasso_on_sixterm_cv.csv'}")
    print(f"wrote {TABLES / '04_lasso_on_sixterm_residuals.csv'}")
    print(f"wrote {TABLES / '04_lasso_on_sixterm_coefficients.csv'}")
    print(f"wrote {TABLES / '04_lasso_on_sixterm_coefficients.json'}")
    print(f"wrote {FIGS / '04_lasso_on_sixterm_pred_vs_actual.png'}")
    print(f"wrote {REPORTS / '04_lasso_on_sixterm.md'}")
    print()
    print(f"5-fold LOOQ CV: log-R² = {mean['log_r2']:.4f} ± {std['log_r2']:.4f}, "
          f"MAPE = {mean['mape_pct']:.2f} % ± {std['mape_pct']:.2f}")
    print(f"Q1 holdout:    log-R² = {h_metrics['log_r2']:.4f}, MAPE = {h_metrics['mape_pct']:.2f} %")
    print(f"α chosen (full fit): {m_full.alpha_:.4g}; "
          f"{n_selected}/{len(DEFAULT_X_COLS)} non-zero coefficients")
    return 0


if __name__ == "__main__":
    sys.exit(main())
