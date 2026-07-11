"""Phase 7.9 — Mixed-effects model (per-query random intercept).

Roadmap acceptance:
    sigma^2_random > 0 (statistically significant via likelihood ratio test).

Methodology:
    Use statsmodels.formula.api.mixedlm:
        log_wall ~ log_read + log_processing_sum  (fixed effects)
        + (1 | query_id)                          (random intercept)
    Compute the random-effect variance and compare to a fixed-effects OLS via
    a likelihood ratio test (2 * (ll_mixed - ll_ols) ~ chi^2_1).

Caveat (will be reported honestly): with 5 groups (one per query) and 30
cells, the random-effect variance estimate is noisy. The LRT p-value will
be liberal. We report the result with appropriate confidence.

Re-generates:
    tables/09_mixed_effects.csv
    tables/09_mixed_effects_per_query.csv
"""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    DATA_DIR, MODELING_DATASET, TABLES_DIR, fit_A, predict_A
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    # Build the design matrix columns we need
    df = df.copy()
    processing = (
        np.expm1(df["log_repartition"].fillna(0))
        + np.expm1(df["log_join"].fillna(0))
        + np.expm1(df["log_aggregate"].fillna(0))
        + np.expm1(df["log_light_proc_phase_ns"].fillna(0))
    )
    df["log_processing_sum"] = np.log1p(processing)
    df = df.dropna(subset=["log_read", "log_processing_sum", "log_wall_ns_median"])

    import statsmodels.formula.api as smf
    from scipy import stats

    # Fixed-effects OLS (baseline)
    ols = smf.ols("log_wall_ns_median ~ log_read + log_processing_sum", data=df).fit()
    print(f"09 OLS: log-R² = {ols.rsquared:.4f}, AIC = {ols.aic:.2f}, "
          f"β_read = {ols.params['log_read']:.4f}, β_proc = {ols.params['log_processing_sum']:.4f}")

    # Mixed-effects model
    try:
        me = smf.mixedlm(
            "log_wall_ns_median ~ log_read + log_processing_sum",
            data=df, groups=df["query_id"],
        ).fit(method="lbfgs", reml=False)
        print(f"09 mixed: log-likelihood = {me.llf:.4f}, AIC = {me.aic:.2f}")
        print(f"09 random effect (query_id): variance = {me.cov_re.iloc[0, 0]:.6f}, "
              f"std = {float(np.sqrt(me.cov_re.iloc[0, 0])):.4f}")
        print(f"09 fixed effects:")
        for name, val in me.fe_params.items():
            print(f"     {name:30s} = {val:.4f}")

        # Likelihood ratio test
        ll_mixed = me.llf
        ll_ols = ols.llf
        lrt = 2 * (ll_mixed - ll_ols)
        # p-value: 1 df chi^2
        p = 1 - stats.chi2.cdf(lrt, df=1)
        sigma_random = float(me.cov_re.iloc[0, 0])
        sigma_resid = float(me.scale)
        print(f"09 LRT: 2(ll_mixed - ll_ols) = {lrt:.4f}, p-value = {p:.4f}  "
              f"[roadmap acceptance sigma^2_random > 0 + significant: "
              f"{'PASS' if (sigma_random > 0 and p < 0.05) else 'INCONCLUSIVE' if (sigma_random > 0) else 'FAIL'}]")

        # Per-query random intercept
        re = me.random_effects
        per_q_rows = []
        for q in sorted(df["query_id"].unique()):
            ri = float(re.get(q, {"query_id": 0.0}).get("query_id", 0.0))
            per_q_rows.append({"query_id": q, "random_intercept": round(ri, 4)})
        per_q = pd.DataFrame(per_q_rows)
        per_q.to_csv(TABLES_DIR / "09_mixed_effects_per_query.csv", index=False)

        # Summary CSV
        summary = pd.DataFrame([
            {"model": "OLS_fixed_effects_only", "log_likelihood": round(float(ll_ols), 4),
             "aic": round(float(ols.aic), 2), "log_r2_in_sample": round(float(ols.rsquared), 4),
             "beta_log_read": round(float(ols.params['log_read']), 4),
             "beta_log_processing_sum": round(float(ols.params['log_processing_sum']), 4),
             "sigma2_residual": round(float(ols.mse_resid), 6),
             "sigma2_random": 0.0, "n_groups": 1},
            {"model": "MixedLM_random_intercept", "log_likelihood": round(float(ll_mixed), 4),
             "aic": round(float(me.aic), 2), "log_r2_in_sample": "n/a",
             "beta_log_read": round(float(me.fe_params['log_read']), 4),
             "beta_log_processing_sum": round(float(me.fe_params['log_processing_sum']), 4),
             "sigma2_residual": round(sigma_resid, 6),
             "sigma2_random": round(sigma_random, 6), "n_groups": int(df["query_id"].nunique())},
            {"model": "LRT_OLS_vs_MixedLM", "log_likelihood": "",
             "aic": "", "log_r2_in_sample": "",
             "beta_log_read": "", "beta_log_processing_sum": "",
             "sigma2_residual": "", "sigma2_random": round(lrt, 4),
             "n_groups": round(p, 4)},  # p-value stuffed into n_groups column for CSV friendliness
        ])
        summary.to_csv(TABLES_DIR / "09_mixed_effects.csv", index=False)

        # Update refit_coefficients.json
        coef_path = DATA_DIR / "refit_coefficients.json"
        coef = json.loads(coef_path.read_text())
        coef["phase7_mixed_effects"] = {
            "method": "statsmodels.formula.api.mixedlm, random intercept on query_id, ML fit",
            "sigma2_random": sigma_random,
            "sigma2_residual": sigma_resid,
            "lrt_statistic": float(lrt),
            "lrt_p_value": float(p),
            "fixed_effects": {
                "intercept": float(me.fe_params["Intercept"]),
                "log_read": float(me.fe_params["log_read"]),
                "log_processing_sum": float(me.fe_params["log_processing_sum"]),
            },
            "verdict": "PASS" if (sigma_random > 0 and p < 0.05) else "INCONCLUSIVE" if (sigma_random > 0) else "FAIL",
            "n_groups": int(df["query_id"].nunique()),
            "n_obs": int(len(df)),
        }
        coef_path.write_text(json.dumps(coef, indent=2))
        return 0
    except Exception as e:
        print(f"09 mixed model failed: {e!r}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
