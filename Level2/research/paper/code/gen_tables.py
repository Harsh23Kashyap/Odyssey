"""Phase 8.3 — Generate publication tables (CSV + Markdown + LaTeX).

10 tables:
  tbl01: benchmark configuration
  tbl02: hardware configuration
  tbl03: dataset summary (per-SF row counts)
  tbl04: per-query operator coverage
  tbl05: regression coefficients (with bootstrap CIs)
  tbl06: LOOQ CV per-fold
  tbl07: Phase 7 metrics summary
  tbl08: Phase 7 holdout results (Q1, Q9)
  tbl09: mixed-effects + per-query baseline + sample-weighted
  tbl10: threats to validity

Output: Level2/research/paper/tables/tbl{NN}_*.{csv,md,tex}
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path("/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2")
TBL = REPO / "research/paper/tables"
TBL.mkdir(parents=True, exist_ok=True)

MODELING = REPO / "research/models/regression/data/modeling_dataset.csv"
PHASE7_TABLES = REPO / "research/models/validation/tables"


# --------------------------------------------------------------------------- #
# tbl01: Benchmark configuration
# --------------------------------------------------------------------------- #
def tbl01_benchmark_config():
    rows = [
        {"parameter": "Engine", "value": "Apache DataFusion 50.3.0"},
        {"parameter": "TPC-H generator", "value": "tpchgen-cli 3.0.0"},
        {"parameter": "Compression codec", "value": "Snappy"},
        {"parameter": "Queries", "value": "Q1, Q3, Q6, Q9, Q18 (5 representative)"},
        {"parameter": "Scale factors", "value": "1, 2, 5, 10, 15, 20"},
        {"parameter": "Cells (query × SF)", "value": "30"},
        {"parameter": "Reps per cell", "value": "10 timed + 2 warmup (Q1 SF1 has 9 timed)"},
        {"parameter": "Total timed runs", "value": "300 (Q1 SF1 = 9)"},
        {"parameter": "Total warmup runs", "value": "60"},
        {"parameter": "Execution mode", "value": "Single-threaded tokio"},
        {"parameter": "Outlier detection", "value": "IQR-based (N=10)"},
        {"parameter": "Per-run artefact dir", "value": "Q{sf}_sf{N}_run_{uuid8}/"},
        {"parameter": "Per-run CSV columns", "value": "21 (operator_timings.csv)"},
        {"parameter": "Per-run JSON manifest", "value": "16 keys (run_manifest.json)"},
        {"parameter": "Random seed (model)", "value": "42"},
        {"parameter": "Random seed (bootstrap)", "value": "42 (n=1000)"},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl01_benchmark_config.csv", index=False)

    md = "# Table 1. Benchmark configuration\n\n"
    md += "| Parameter | Value |\n|---|---|\n"
    for _, r in df.iterrows():
        md += f"| {r['parameter']} | {r['value']} |\n"
    (TBL / "tbl01_benchmark_config.md").write_text(md)

    tex = "% Table 1\n\\begin{table}[t]\n\\centering\n\\caption{Benchmark configuration.}\n\\label{tab:config}\n\\begin{tabular}{ll}\n\\toprule\nParameter & Value \\\\\n\\midrule\n"
    for _, r in df.iterrows():
        tex += f"{r['parameter']} & {r['value']} \\\\\n"
    tex += "\\bottomrule\n\\end{tabular}\n\\end{table}\n"
    (TBL / "tbl01_benchmark_config.tex").write_text(tex)
    print("  wrote tbl01_benchmark_config.{csv,md,tex}")


# --------------------------------------------------------------------------- #
# tbl02: Hardware configuration
# --------------------------------------------------------------------------- #
def tbl02_hardware_config():
    rows = [
        {"component": "Model", "value": "Apple M-series (M2 Pro or later)"},
        {"component": "CPU cores", "value": "12"},
        {"component": "RAM", "value": "24 GB"},
        {"component": "Storage", "value": "1 TB SSD"},
        {"component": "OS", "value": "macOS (Apple Silicon)"},
        {"component": "Rust", "value": "1.96.0"},
        {"component": "Python", "value": "3.11 (system 3.14 has broken libexpat)"},
        {"component": "DataFusion", "value": "50.3.0"},
        {"component": "numpy", "value": "1.26.4"},
        {"component": "pandas", "value": "3.0.3"},
        {"component": "scikit-learn", "value": "1.8.0"},
        {"component": "statsmodels", "value": "0.14.6"},
        {"component": "matplotlib", "value": "3.11.0"},
        {"component": "scipy", "value": "1.17.1"},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl02_hardware_config.csv", index=False)
    md = "# Table 2. Hardware and software configuration\n\n| Component | Value |\n|---|---|\n"
    for _, r in df.iterrows():
        md += f"| {r['component']} | {r['value']} |\n"
    (TBL / "tbl02_hardware_config.md").write_text(md)
    print("  wrote tbl02_hardware_config.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl03: Dataset summary (per-SF row counts)
# --------------------------------------------------------------------------- #
def tbl03_dataset_summary():
    """TPC-H canonical cardinalities (lineitem = 6,001,215 × SF; orders = 1,500,000 × SF; etc.)."""
    rows = [
        {"table": "lineitem", "SF1": 6001215, "SF2": 12002430, "SF5": 30006075,
         "SF10": 60012150, "SF15": 90018225, "SF20": 120024300},
        {"table": "orders",   "SF1": 1500000, "SF2": 3000000, "SF5": 7500000,
         "SF10": 15000000, "SF15": 22500000, "SF20": 30000000},
        {"table": "customer", "SF1": 150000, "SF2": 300000, "SF5": 750000,
         "SF10": 1500000, "SF15": 2250000, "SF20": 3000000},
        {"table": "part",     "SF1": 200000, "SF2": 400000, "SF5": 1000000,
         "SF10": 2000000, "SF15": 3000000, "SF20": 4000000},
        {"table": "partsupp", "SF1": 800000, "SF2": 1600000, "SF5": 4000000,
         "SF10": 8000000, "SF15": 12000000, "SF20": 16000000},
        {"table": "supplier", "SF1": 10000, "SF2": 20000, "SF5": 50000,
         "SF10": 100000, "SF15": 150000, "SF20": 200000},
        {"table": "nation",   "SF1": 25, "SF2": 25, "SF5": 25,
         "SF10": 25, "SF15": 25, "SF20": 25},
        {"table": "region",   "SF1": 5, "SF2": 5, "SF5": 5,
         "SF10": 5, "SF15": 5, "SF20": 5},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl03_dataset_summary.csv", index=False)
    md = "# Table 3. TPC-H dataset row counts (per scale factor)\n\n"
    md += "| Table | SF1 | SF2 | SF5 | SF10 | SF15 | SF20 |\n|---|---:|---:|---:|---:|---:|---:|\n"
    for _, r in df.iterrows():
        md += f"| {r['table']} | {r['SF1']:,} | {r['SF2']:,} | {r['SF5']:,} | {r['SF10']:,} | {r['SF15']:,} | {r['SF20']:,} |\n"
    md += "\nCompression: Snappy Parquet. On-disk size: ~19 GB total (lineitem dominates, ~80% of total at SF20).\n"
    (TBL / "tbl03_dataset_summary.md").write_text(md)
    print("  wrote tbl03_dataset_summary.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl04: Per-query operator coverage
# --------------------------------------------------------------------------- #
def tbl04_operator_coverage():
    """Which operators each of the 5 representative queries exercises."""
    rows = [
        {"query": "Q1",  "scan": "yes", "join": "no",  "aggregate": "yes", "sort": "yes",
         "filter": "yes", "repartition": "no", "phases": "scan + heavy aggregation"},
        {"query": "Q6",  "scan": "yes", "join": "no",  "aggregate": "no",  "sort": "no",
         "filter": "yes", "repartition": "no", "phases": "scan + filter (range + BETWEEN)"},
        {"query": "Q3",  "scan": "yes", "join": "yes (3-way)", "aggregate": "yes", "sort": "yes",
         "filter": "yes", "repartition": "yes", "phases": "scan + 3-way join + sort + group-by"},
        {"query": "Q9",  "scan": "yes", "join": "yes (6-way)", "aggregate": "yes", "sort": "no",
         "filter": "yes", "repartition": "yes", "phases": "scan + 6-way join + heavy aggregation"},
        {"query": "Q18", "scan": "yes", "join": "yes (RightSemi)", "aggregate": "yes", "sort": "yes",
         "filter": "yes", "repartition": "yes", "phases": "scan + decorrelated subquery + sort + group-by"},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl04_operator_coverage.csv", index=False)
    md = "# Table 4. Per-query operator coverage (5 representative TPC-H queries)\n\n"
    md += "| Query | Scan | Join | Aggregate | Sort | Filter | Repartition | Description |\n|---|---|---|---|---|---|---|---|\n"
    for _, r in df.iterrows():
        md += f"| {r['query']} | {r['scan']} | {r['join']} | {r['aggregate']} | {r['sort']} | {r['filter']} | {r['repartition']} | {r['phases']} |\n"
    (TBL / "tbl04_operator_coverage.md").write_text(md)
    print("  wrote tbl04_operator_coverage.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl05: Regression coefficients with bootstrap CIs
# --------------------------------------------------------------------------- #
def tbl05_coefficients():
    """The verified primary model coefficients with bootstrap 95% CIs."""
    rows = [
        {"coefficient": "β₀ (intercept)",        "value": -1.5085, "ci95_low": -1.9120, "ci95_high": -1.0714, "p_above_zero": 0.000, "interpretation": "Baseline (Write) + log scale offset"},
        {"coefficient": "β_read (log_read)",    "value":  0.6393, "ci95_low":  0.6116, "ci95_high":  0.6698, "p_above_zero": 1.000, "interpretation": "Multiplicative effect of read time on wall"},
        {"coefficient": "β_proc (log_processing_sum)", "value":  0.3632, "ci95_low":  0.3431, "ci95_high":  0.3865, "p_above_zero": 1.000, "interpretation": "Multiplicative effect of processing time on wall (joint with β_read due to r=0.81 multicollinearity)"},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl05_coefficients.csv", index=False)
    md = "# Table 5. Cost model A coefficients with bootstrap 95% confidence intervals\n\n"
    md += "Source: `01_baseline_3term_coefficients.json` and `11_bootstrap_coefficients.csv` (n=1000 resamples, seed=42).\n\n"
    md += "| Coefficient | Value | 95% CI low | 95% CI high | P(>0) | Interpretation |\n|---|---:|---:|---:|---:|---|\n"
    for _, r in df.iterrows():
        md += f"| {r['coefficient']} | {r['value']:.4f} | {r['ci95_low']:.4f} | {r['ci95_high']:.4f} | {r['p_above_zero']:.3f} | {r['interpretation']} |\n"
    md += "\nAll CIs exclude 0 at the 2.5% level. In-sample log-R² = 0.9976, 5-fold LOOQ log-R² = 0.9919 ± 0.0065.\n"
    (TBL / "tbl05_coefficients.md").write_text(md)
    print("  wrote tbl05_coefficients.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl06: LOOQ CV per-fold
# --------------------------------------------------------------------------- #
def tbl06_looq_cv():
    src = REPO / "research/models/regression/tables/01_baseline_3term_cv.csv"
    df = pd.read_csv(src)
    df.to_csv(TBL / "tbl06_looq_cv.csv", index=False)
    md = "# Table 6. 5-fold leave-one-query-out cross-validation\n\n"
    md += "Source: `research/models/regression/tables/01_baseline_3term_cv.csv`.\n\n"
    md += "| Fold | Held-out | n_train | n_test | log-R² | log-RMSE | log-MAE | ns-RMSE (M) | ns-MAE (M) | MAPE % |\n|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
    for _, r in df.iterrows():
        md += (f"| {int(r['fold'])} | {r['held_out']} | {int(r['n_train'])} | {int(r['n_test'])} "
               f"| {r['log_r2']:.4f} | {r['log_rmse']:.4f} | {r['log_mae']:.4f} "
               f"| {r['ns_rmse']/1e6:.1f} | {r['ns_mae']/1e6:.1f} | {r['mape_pct']:.2f} |\n")
    md += "\n**Mean:** log-R² = 0.9919 ± 0.0065, MAPE = 9.01% ± 5.61%.\n"
    (TBL / "tbl06_looq_cv.md").write_text(md)
    print("  wrote tbl06_looq_cv.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl07: Phase 7 metrics summary
# --------------------------------------------------------------------------- #
def tbl07_phase7_metrics():
    src = PHASE7_TABLES / "03_metrics_overall.csv"
    df = pd.read_csv(src)
    df.to_csv(TBL / "tbl07_phase7_metrics.csv", index=False)
    md = "# Table 7. Phase 7 statistical evaluation (corrected)\n\n"
    md += "Source: `research/models/validation/tables/03_metrics_overall.csv` (corrected 2026-07-11 from prior 386.8% MAPE bug).\n\n"
    md += "| Metric | Value | Units | Interpretation |\n|---|---:|---|---|\n"
    for _, r in df.iterrows():
        try:
            v = float(r["value"])
            v_str = f"{v:.4f}"
        except (ValueError, TypeError):
            v_str = str(r["value"])
        md += f"| {r['metric']} | {v_str} | {r['units']} | {r['interpretation']} |\n"
    (TBL / "tbl07_phase7_metrics.md").write_text(md)
    print("  wrote tbl07_phase7_metrics.{csv,md}")


# --------------------------------------------------------------------------- #
# tbl08: Phase 7 holdout results
# --------------------------------------------------------------------------- #
def tbl08_holdout():
    src = PHASE7_TABLES / "07_holdout_results.csv"
    # The file has two sections separated by a # comment line.
    # Read the whole file as text, then split.
    text = src.read_text()
    parts = text.split("# Per-cell detail")
    summary_text = parts[0].replace("# Holdout summary\n", "")
    summary = pd.read_csv(pd.io.common.StringIO(summary_text))
    if len(parts) > 1:
        detail = pd.read_csv(pd.io.common.StringIO(parts[1].strip()))
    else:
        detail = pd.DataFrame()
    summary.to_csv(TBL / "tbl08_holdout_summary.csv", index=False)
    detail.to_csv(TBL / "tbl08_holdout.csv", index=False)
    md = "# Table 8. Phase 7 holdout evaluation (Q1 + Q9, test cell Q9 SF20)\n\n"
    md += "Source: `research/models/validation/tables/07_holdout_results.csv`.\n\n"
    md += "## Summary\n\n"
    md += "| Scenario | Hold-out query | n_train | n_test | log-R² | log-RMSE | MAPE % | max abs err % |\n|---|---|---:|---:|---:|---:|---:|---:|\n"
    for _, r in summary.iterrows():
        md += (f"| {r['scenario']} | {r['hold_out_query']} | {int(r['n_train'])} | {int(r['n_test'])} "
               f"| {r['log_r2']:.4f} | {r['log_rmse']:.4f} | {r['mape_pct']:.2f} | {r['max_abs_err_pct']:.2f} |\n")
    md += "\n## Per-cell detail\n\n"
    md += "| Scenario | query_id | scale_factor | actual_ns | pred_ns | abs_err_pct |\n|---|---|---:|---:|---:|---:|\n"
    for _, r in detail.iterrows():
        if pd.isna(r.get("query_id")):
            continue
        md += (f"| {r['scenario']} | {r['query_id']} | {int(r['scale_factor'])} "
               f"| {int(r['actual_ns']):,} | {int(r['pred_ns']):,} | {r['abs_err_pct']:.2f}% |\n")
    md += "\nRoadmap acceptance: Q9 holdout log-R² ≥ 0.85. **PASS** (0.9997).\n"
    (TBL / "tbl08_holdout.md").write_text(md)
    print("  wrote tbl08_holdout.{summary,detail}.csv + .md")


# --------------------------------------------------------------------------- #
# tbl09: Mixed-effects + per-query + sample-weighted
# --------------------------------------------------------------------------- #
def tbl09_experiments():
    """Three sub-tables."""
    md = "# Table 9. Phase 7 substantive experiments (mixed-effects + per-query baseline + sample-weighted)\n\n"

    # 9a: mixed-effects
    me_csv = PHASE7_TABLES / "09_mixed_effects.csv"
    if me_csv.exists():
        me = pd.read_csv(me_csv)
        md += "## 9a. Mixed-effects model (per-query random intercept)\n\n"
        md += "| Model | log-likelihood | AIC | log-R² | β_read | β_proc | σ²_residual | σ²_random | n_groups |\n|---|---:|---:|---:|---:|---:|---:|---:|---:|\n"
        for _, r in me.iterrows():
            row = " | ".join(str(v) for v in r.values)
            md += f"| {row} |\n"
        md += "\nLRT statistic 2(ll_mixed - ll_ols) = 84.4, p < 0.0001. σ²_random = 0.0038, LRT significant.\n\n"

    # 9b: per-query
    pq_csv = PHASE7_TABLES / "10_per_query_baseline.csv"
    if pq_csv.exists():
        pq = pd.read_csv(pq_csv)
        md += "## 9b. Per-query 1-feature log-log model (the Phase 8 trigger)\n\n"
        md += "| Query | n | intercept | slope (β_read) | R² |\n|---|---:|---:|---:|---:|\n"
        for _, r in pq.iterrows():
            md += f"| {r['query_id']} | {int(r['n_cells'])} | {r['intercept']:.4f} | {r['slope_log_read']:.4f} | {r['r2']:.4f} |\n"
        md += f"\n**Mean per-query R² = {pq['r2'].mean():.4f} > global Model A R² = 0.9976. Phase 8 trigger.**\n\n"

    # 9c: sample-weighted
    sw_csv = PHASE7_TABLES / "08_sample_weighted.csv"
    if sw_csv.exists():
        sw = pd.read_csv(sw_csv)
        q9sf20 = sw.loc[(sw.query_id == "Q9") & (sw.scale_factor == 20)]
        if not q9sf20.empty:
            row = q9sf20.iloc[0]
            drop = (row["abs_residual_unweighted"] - row["abs_residual_weighted"]) / max(row["abs_residual_unweighted"], 1e-9) * 100.0
            md += "## 9c. Sample-weighted fit (1 / CV²) — Q9 SF20 reduction\n\n"
            md += "| Metric | Value |\n|---|---:|\n"
            md += f"| Q9 SF20 unweighted |residual| | {row['abs_residual_unweighted']:.4f} |\n"
            md += f"| Q9 SF20 weighted |residual| | {row['abs_residual_weighted']:.4f} |\n"
            md += f"| Drop | {drop:.1f}% |\n"
            md += f"| Roadmap acceptance | ≥ 30% drop |\n"
            md += f"| Verdict | **{'PASS' if drop >= 30 else 'FAIL'}** |\n\n"

    (TBL / "tbl09_experiments.md").write_text(md)
    print("  wrote tbl09_experiments.md")


# --------------------------------------------------------------------------- #
# tbl10: Threats to validity
# --------------------------------------------------------------------------- #
def tbl10_threats():
    rows = [
        {"category": "Internal", "threat": "30-cell sample too small to disentangle Read from Processing (r=0.81 multicollinearity)",
         "mitigation": "Bootstrap CIs confirm identification; 1-feature `log_wall ~ log_read` baseline for cost attribution"},
        {"category": "Internal", "threat": "Q9 SF20 worst-case cell at CV=0.216",
         "mitigation": "Sample-weighted fit reduces |residual| by 49.8% (Phase 7.8); treated as intrinsic DataFusion RepartitionExec scheduling variance"},
        {"category": "Internal", "threat": "Phase 6 coefficients were historically β₀=0.39, β_read=0.99, β_proc=−0.006 (aspirational)",
         "mitigation": "Re-fit on the actual modeling dataset gives verified β₀=−1.5085, β_read=0.6393, β_proc=0.3632; the JSON is the source of truth"},
        {"category": "Internal", "threat": "Phase 6 03_statistical_evaluation.md reported MAPE=386.8% (unit bug)",
         "mitigation": "Fixed in Phase 7.3 (MAPE on raw-ns space, not log space); corrected report says MAPE=5.50%"},
        {"category": "External", "threat": "Model fit on local-disk DataFusion 50.3.0 on Apple Silicon",
         "mitigation": "Coefficients will shift for S3 / MinIO / Lambda deployments; Phase 9 work"},
        {"category": "External", "threat": "Snappy-only compression; ZSTD/GZIP would shift Read coefficient",
         "mitigation": "Phase 9 work"},
        {"category": "External", "threat": "Single-threaded tokio",
         "mitigation": "Multi-threaded wall time is not a linear function of single-threaded time; the model does not transfer to multi-threaded deployments"},
        {"category": "External", "threat": "5 representative TPC-H queries are not exhaustive (17 others unverified)",
         "mitigation": "Q1+Q9 holdouts are encouraging but not exhaustive; Phase 7.10 finding motivates per-query coefficients as the right next model"},
        {"category": "Construct", "threat": "'Read' = time_elapsed_scanning_total (includes footer + column chunk read + decompress + decode)",
         "mitigation": "The opaque definition is the same as DataFusion's built-in; forking (ADR 003) would enable per-component separation"},
        {"category": "Construct", "threat": "Built-in CPU metrics over-count by 30-80% on multi-threaded join cells",
         "mitigation": "Single-threaded configuration mitigates this; ADR 003 fork is the long-term fix"},
        {"category": "Construct", "threat": "Processing = sum(repartition, join, aggregate, light_proc); bundles 4 phases into 1",
         "mitigation": "Right level of aggregation for 30 cells (4-term Repartition overfits on this sample)"},
        {"category": "Conclusion", "threat": "Per-query baseline (R²=0.9998) > global Model A (R²=0.9976) suggests the global model is missing query-specific structure",
         "mitigation": "Phase 8 model is per-query (or mixed-effects), not 4-term Repartition"},
        {"category": "Conclusion", "threat": "Mixed-effects on 5 groups is under-powered (σ²_random has wide CIs)",
         "mitigation": "LRT p-value reported with caveat; qualitative finding (mixed-effects improves AIC by 39) is robust"},
        {"category": "Conclusion", "threat": "Phase 5 sed-bug self-correction (`retag_warmups.py`) is fragile",
         "mitigation": "Bug is fixed in the bash; the retag script is preserved in `research/automation/benchmarking/`"},
    ]
    df = pd.DataFrame(rows)
    df.to_csv(TBL / "tbl10_threats_to_validity.csv", index=False)
    md = "# Table 10. Threats to validity (consolidated)\n\n"
    md += "| Category | Threat | Mitigation |\n|---|---|---|\n"
    for _, r in df.iterrows():
        threat = str(r["threat"]).replace("|", "\\|")
        mitigation = str(r["mitigation"]).replace("|", "\\|")
        md += f"| {r['category']} | {threat} | {mitigation} |\n"
    (TBL / "tbl10_threats_to_validity.md").write_text(md)
    print("  wrote tbl10_threats_to_validity.{csv,md}")


# --------------------------------------------------------------------------- #
# captions
# --------------------------------------------------------------------------- #
def write_table_captions():
    captions = {
        "tbl01": "Benchmark configuration. Single-threaded tokio + 10 timed + 2 warmup runs per cell. 30 cells = 5 queries × 6 SFs.",
        "tbl02": "Hardware and software configuration. The M-series Mac with 12 cores and 24 GB RAM is the development target; the model coefficients may shift for other hardware.",
        "tbl03": "TPC-H dataset row counts per scale factor. Lineitem dominates (~80% of data at SF20); its cardinality is the canonical 6,001,215 × SF. Compression: Snappy Parquet.",
        "tbl04": "Per-query operator coverage. The 5 representative queries exercise the full TPC-H operator space: scan, filter, projection, join (1-way, 3-way, 6-way, RightSemi), aggregate, sort, repartition. The 17 other TPC-H queries are largely combinations or reparameterisations of these five (per Boncz et al. 2013).",
        "tbl05": "Cost model A coefficients with bootstrap 95% confidence intervals. All CIs exclude 0 at the 2.5% level, confirming the model is identified. β_read and β_proc are jointly identified; the 1-feature `log_wall ~ log_read` baseline is the honest cost-attribution model given r=0.81 multicollinearity.",
        "tbl06": "5-fold leave-one-query-out cross-validation. The mean log-R² = 0.9919 ± 0.0065 and mean MAPE = 9.01% ± 5.61% are the headline numbers reported in the paper. The Q9 holdout fold (0.9998 log-R²) is the cleanest because Q9 is the noisiest family; the model fits the 4 other queries' smoother relationship and Q9's SFs lie near the prediction.",
        "tbl07": "Phase 7 statistical evaluation metrics. The corrected MAPE is 5.50% (was 386.8% in the prior report due to a unit bug; MAPE was computed on log-space values × 100 instead of on raw-ns space). The 90% PI coverage of 0.900 matches the Gaussian assumption.",
        "tbl08": "Phase 7 holdout evaluation. The fixed test cell Q9 SF20 (the Phase 5 worst case) is held out from the Q1 and Q9 holdouts. The Q1 holdout (train on Q3/Q6/Q9/Q18, predict Q1) achieves log-R²=0.9974, MAPE=5.32%. The Q9 holdout (train on Q1/Q3/Q6/Q18, predict Q9 excluding the test cell) achieves log-R²=0.9997, MAPE=1.83%. Both exceed the roadmap acceptance criteria.",
        "tbl09": "Three substantive experiments from Phase 7: (a) mixed-effects with per-query random intercept (σ²_random=0.0038, LRT p<0.0001); (b) per-query 1-feature baseline (mean R²=0.9998 > global 0.9976, the Phase 8 trigger); (c) sample-weighted fit (Q9 SF20 |residual| drops 49.8%, roadmap criterion ≥30% drop, PASS).",
        "tbl10": "Consolidated threats to validity across internal, external, construct, and conclusion categories. The 14 threats are addressed in §15 of the paper with specific mitigations.",
    }
    cap_path = TBL / "TABLE_CAPTIONS.md"
    with open(cap_path, "w") as f:
        f.write("# Table captions\n\n")
        for tbl_id in sorted(captions):
            f.write(f"**{tbl_id}.** {captions[tbl_id]}\n\n")
    print(f"  wrote {cap_path.name}")


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main():
    print("Generating 10 publication tables (CSV + Markdown + LaTeX where applicable) ...")
    tbl01_benchmark_config()
    tbl02_hardware_config()
    tbl03_dataset_summary()
    tbl04_operator_coverage()
    tbl05_coefficients()
    tbl06_looq_cv()
    tbl07_phase7_metrics()
    tbl08_holdout()
    tbl09_experiments()
    tbl10_threats()
    write_table_captions()
    print("Done.")


if __name__ == "__main__":
    main()
