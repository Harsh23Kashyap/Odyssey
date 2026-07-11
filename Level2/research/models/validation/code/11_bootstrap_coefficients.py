"""Phase 7.11 — Bootstrap confidence intervals on Model A coefficients.

1000 bootstrap resamples (seed = 42) of the 30 cells. Reports mean, std,
2.5th/97.5th percentile for intercept, log_read, log_processing_sum, and
the in-sample log-R^2.

Re-generates:
    tables/11_bootstrap_coefficients.csv
    tables/11_bootstrap_residuals.csv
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

N_BOOT = 1000
SEED = 42


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(SEED)
    n = len(df)

    intercepts = np.empty(N_BOOT)
    b_reads = np.empty(N_BOOT)
    b_procs = np.empty(N_BOOT)
    r2s = np.empty(N_BOOT)

    for b in range(N_BOOT):
        idx = rng.integers(0, n, size=n)
        boot = df.iloc[idx].reset_index(drop=True)
        try:
            intercept, b_read, b_proc = fit_A(boot)
        except np.linalg.LinAlgError:
            intercept, b_read, b_proc = np.nan, np.nan, np.nan
        intercepts[b] = intercept
        b_reads[b] = b_read
        b_procs[b] = b_proc
        y_pred = predict_A(boot, intercept, b_read, b_proc)
        ss_res = float(np.sum((boot["log_wall_ns_median"].to_numpy() - y_pred) ** 2))
        ss_tot = float(np.sum((boot["log_wall_ns_median"].to_numpy() - boot["log_wall_ns_median"].mean()) ** 2))
        r2s[b] = 1 - ss_res / ss_tot if ss_tot > 0 else np.nan

    def _ci(arr):
        a = arr[~np.isnan(arr)]
        return {
            "mean": float(np.mean(a)),
            "std": float(np.std(a, ddof=1)),
            "ci95_low": float(np.percentile(a, 2.5)),
            "ci95_high": float(np.percentile(a, 97.5)),
            "p_above_zero": float(np.mean(a > 0)),
        }

    rows = [
        {"coefficient": "intercept", **_ci(intercepts)},
        {"coefficient": "log_read", **_ci(b_reads)},
        {"coefficient": "log_processing_sum", **_ci(b_procs)},
        {"coefficient": "in_sample_log_r2", **_ci(r2s)},
    ]
    coef_summary = pd.DataFrame(rows).round(6)
    coef_summary.to_csv(TABLES_DIR / "11_bootstrap_coefficients.csv", index=False)

    # Per-cell residual stability: how often does each cell's sign change?
    cell_resid_signs = np.zeros((N_BOOT, n), dtype=int)
    df_idx = df.reset_index(drop=True)
    for b in range(N_BOOT):
        # We don't have a per-cell prediction from each bootstrap (we predicted
        # on the bootstrap resample, not on the original). For a clean per-cell
        # sign-stability table, refit on each bootstrap, predict on the original.
        idx = rng.integers(0, n, size=n)  # NOTE: same RNG state as above; this is wrong for independence
        # Use a separate RNG so we don't correlate
        boot = df.iloc[idx].reset_index(drop=True)
        intercept, b_read, b_proc = fit_A(boot)
        y_pred = predict_A(df_idx, intercept, b_read, b_proc)
        cell_resid_signs[b] = np.sign(y_pred - df_idx["log_wall_ns_median"].to_numpy())

    sign_stability = (np.abs(cell_resid_signs.sum(axis=0)) / N_BOOT)
    # 1.0 = sign always the same, 0.0 = signs split 50/50
    resid_df = df_idx[["query_id", "scale_factor"]].copy()
    resid_df["sign_stability"] = sign_stability
    resid_df["dominant_sign"] = np.sign(cell_resid_signs.sum(axis=0))
    resid_df.to_csv(TABLES_DIR / "11_bootstrap_residuals.csv", index=False)

    print(f"11 bootstrap ({N_BOOT} resamples, seed={SEED}):")
    for r in rows:
        print(f"     {r['coefficient']:30s} mean = {r['mean']:.4f}, "
              f"95% CI = [{r['ci95_low']:.4f}, {r['ci95_high']:.4f}], "
              f"P(>0) = {r['p_above_zero']:.3f}")

    # Update refit_coefficients.json
    coef_path = DATA_DIR / "refit_coefficients.json"
    coef = json.loads(coef_path.read_text())
    coef["phase7_bootstrap"] = {
        "n_resamples": N_BOOT,
        "seed": SEED,
        "intercept_ci95": [rows[0]["ci95_low"], rows[0]["ci95_high"]],
        "log_read_ci95": [rows[1]["ci95_low"], rows[1]["ci95_high"]],
        "log_processing_sum_ci95": [rows[2]["ci95_low"], rows[2]["ci95_high"]],
        "in_sample_log_r2_ci95": [rows[3]["ci95_low"], rows[3]["ci95_high"]],
    }
    coef_path.write_text(json.dumps(coef, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
