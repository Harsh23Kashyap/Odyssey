"""Phase 6 — Build the modeling dataset.

Reads the Phase 4 cleaned datasets (`master-benchmark-dataset.csv` and
`per-operator-medians.csv`) and produces a single 30-row modelling frame with
the 13 features in `feature_recommendations.csv` (must_keep tier).

The script is idempotent: re-running it produces an identical modelling CSV.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[4]   # /Level2
CLEAN = REPO_ROOT / "research/experiments/tpch/results/clean"
OUT_DIR = REPO_ROOT / "research/models/regression/data"
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_CSV = OUT_DIR / "modeling_dataset.csv"
DICT_MD = OUT_DIR / "feature_dictionary.md"

QUERY_PROFILE = {
    # query_id: (category, joins, aggs, has_subquery)
    "Q1":  ("scan+agg",   0, 1, False),
    "Q6":  ("scan+filter", 0, 1, False),
    "Q3":  ("3-join",      3, 1, False),
    "Q9":  ("6-join",      6, 1, False),
    "Q18": ("subquery",    2, 1, True),     # subquery → RightSemi HashJoin
}

PHASES_FOR_LIGHT = ("filter", "project", "coalesce")

# Reference (dropped) category for one-hot encoding. Q18 is the "intercept" reference
# (because it is the highest-variance cell and gives the most interesting contrast).
ONE_HOT_REFERENCE = "Q18"


def log1p(x: pd.Series) -> pd.Series:
    """np.log1p on a Series, returning a copy."""
    return np.log1p(x.astype(float))


def main() -> int:
    master = pd.read_csv(CLEAN / "master-benchmark-dataset.csv")

    # PER-CELL phase medians via per-run CSV walks. We can NOT use
    # `per-operator-medians.csv` here because that table is across-SF for the
    # same query — the per-query medians would be constant across SFs and the
    # model would degenerate to a 1-parameter-per-query log-log fit. Walk the
    # 360 per-run CSVs once and compute per-cell per-phase partition-max
    # medians from scratch. This is the correct way to expose the
    # 13-feature design matrix the Phase-5 hand-off described.
    per_run_dir = REPO_ROOT / "research/experiments/tpch/results"
    cache_path = OUT_DIR / ".per_cell_phase_cache.csv"
    if cache_path.exists() and len(pd.read_csv(cache_path)) == 30:
        wide = pd.read_csv(cache_path).set_index("Unnamed: 0" if "Unnamed: 0" in pd.read_csv(cache_path, nrows=0).columns else None)
    else:
        print("Walking per-run CSVs (one-time)...")

        def _cell_phase_pct(qid: str, sf: int) -> dict:
            """Compute per-(cell, phase) median partition-max over the cell's timed runs."""
            prefix = f"{qid}_sf{sf}_run_"
            per_op_max: dict[tuple[str, str], int] = {}
            for d in sorted(per_run_dir.iterdir()):
                if not d.is_dir() or not d.name.startswith(prefix) or "_warmup_" in d.name:
                    continue
                csv_path = d / "operator_timings.csv"
                if not csv_path.exists():
                    continue
                with open(csv_path) as f:
                    header_line = f.readline().strip()
                cols = header_line.split(",")
                try:
                    i_opname = cols.index("operator_name")
                    i_opid = cols.index("operator_id")
                    i_phase = cols.index("phase")
                    i_duration = cols.index("duration_ns")
                except ValueError:
                    continue
                with open(csv_path) as f:
                    next(f)  # header
                    for line in f:
                        parts = line.rstrip().split(",")
                        if len(parts) <= i_duration:
                            continue
                        if parts[i_opname] == "__harness__":
                            continue
                        try:
                            d_ns = int(parts[i_duration])
                        except ValueError:
                            continue
                        if d_ns <= 0:
                            continue
                        key = (parts[i_opid], parts[i_phase])
                        if d_ns > per_op_max.get(key, 0):
                            per_op_max[key] = d_ns
            per_phase: dict[str, int] = {}
            for (opid, ph), v in per_op_max.items():
                per_phase[ph] = per_phase.get(ph, 0) + v
            return per_phase

        phase_rows = []
        for _, row in master.iterrows():
            qid = row["query_id"]
            sf = int(row["scale_factor"])
            per_phase = _cell_phase_pct(qid, sf)
            phase_rows.append(per_phase)
        wide = pd.DataFrame(phase_rows, index=master.index)
        for p in ("read", "decode", "scan", "filter", "project", "join", "aggregate",
                  "sort", "repartition", "coalesce", "write", "wall"):
            if p not in wide.columns:
                wide[p] = 0.0
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        wide.to_csv(cache_path)
        print(f"Cached per-cell phase medians at {cache_path}")

    # Build the modelling frame by concatenating wide phase medians onto master
    # (both share `master.index` so this is a simple horizontal concat).
    base = master[["query_id", "scale_factor", "n_timed", "wall_ns_median",
                   "planning_ns_median", "output_rows", "operator_count_median",
                   "csv_bytes_mean"]].copy()
    wide.index = base.index
    df = pd.concat([base, wide], axis=1)

    # Derive light_proc = filter + project + coalesce on raw ns BEFORE log1p.
    df["light_proc_phase_ns"] = (
        df["filter"].fillna(0) + df["project"].fillna(0) + df["coalesce"].fillna(0)
    )

    # n_joins from query profile.
    df["n_joins"] = df["query_id"].map(lambda q: QUERY_PROFILE[q][1])

    # One-hot query_id (Q18 = reference; drop the reference to avoid collinearity).
    for q in QUERY_PROFILE:
        df[f"query_id_{q}"] = (df["query_id"] == q).astype(int)
    df = df.drop(columns=[f"query_id_{ONE_HOT_REFERENCE}"])

    # Drop the raw `query_id` (intercept absorbed by LinearRegression) but keep a copy
    # of the string column for human inspection and per-cell reporting.
    query_id_str = df["query_id"].copy()
    df = df.drop(columns=["query_id"])

    # log1p transforms for the durations and the SF.
    for col in ("read", "decode", "scan", "filter", "project", "join", "aggregate",
                "sort", "repartition", "coalesce", "light_proc_phase_ns",
                "scale_factor", "output_rows", "csv_bytes_mean", "wall_ns_median",
                "planning_ns_median"):
        df[f"log_{col}"] = log1p(df[col])

    # Final column order.
    feature_cols = [
        # one-hot query indicators (Q18 is reference)
        "query_id_Q1", "query_id_Q6", "query_id_Q3", "query_id_Q9",
        # log-transformed continuous features
        "log_scale_factor",
        "log_read", "log_decode", "log_scan",
        "log_repartition", "log_join", "log_aggregate",
        "log_light_proc_phase_ns",
        # raw (no log) for sparse / integer features
        "n_joins",
        "log_output_rows",
        # target
        "log_wall_ns_median",
    ]
    # query_id was dropped earlier; reinsert it before selecting.
    df["query_id"] = query_id_str.values
    metadata_cols = ["query_id", "scale_factor", "n_timed", "wall_ns_median"]
    out = df[metadata_cols + feature_cols].copy()

    # Reorder so query_id, scale_factor first (human-readable), then features, then target.
    ordered = (
        ["query_id", "scale_factor", "n_timed", "wall_ns_median"]
        + feature_cols
    )
    out = out[ordered]

    # Round floats to 9 digits to keep the CSV diffable.
    for c in out.columns:
        if out[c].dtype.kind == "f":
            out[c] = out[c].round(9)

    out.to_csv(OUT_CSV, index=False)
    print(f"wrote {OUT_CSV}  shape={out.shape}")

    # ---------- feature dictionary ----------
    dict_lines = [
        "# Modelling-dataset feature dictionary",
        "",
        "_Generated by `code/build_dataset.py` on 2026-07-06_",
        "",
        "Source files:",
        "- `Level2/research/experiments/tpch/results/clean/master-benchmark-dataset.csv` (30 rows × 15 cols)",
        "- `Level2/research/experiments/tpch/results/clean/per-operator-medians.csv` (1268 rows)",
        "- `Level2/research/analysis/edna/tables/feature_recommendations.csv` (Phase-5 hand-off)",
        "",
        "Each feature is described below. Every duration is in nanoseconds; the `log_*` columns are `np.log1p` of the original.",
        "",
        "| Column | Units | Transform | Source | Description |",
        "|---|---|---|---|---|",
    ]
    rows = [
        ("query_id", "category", "categorical (5 levels)", "master-benchmark-dataset.csv",
         "TPC-H query family identifier: Q1 (scan+agg), Q6 (scan+filter), Q3 (3-join), Q9 (6-join), Q18 (subquery)."),
        ("scale_factor", "1..20", "raw + log1p", "master-benchmark-dataset.csv",
         "TPC-H scale factor. lineitem_rows = 6,001,215 × SF (dropped because r=1.00 with scale_factor)."),
        ("n_timed", "count", "raw", "master-benchmark-dataset.csv",
         "Number of timed runs in the cell (29 cells have 10; Q1 SF1 has 9 — documented Phase-5.1 known issue)."),
        ("wall_ns_median", "ns", "raw + log1p (target)", "master-benchmark-dataset.csv",
         "Median wall time across timed runs of the cell. **Target.**"),
        ("query_id_Q1", "0/1", "binary", "derived",
         "One-hot: 1 if cell is Q1 (scan+agg), 0 otherwise. Q18 is the dropped reference."),
        ("query_id_Q6", "0/1", "binary", "derived",
         "One-hot: 1 if cell is Q6 (scan+filter), 0 otherwise."),
        ("query_id_Q3", "0/1", "binary", "derived",
         "One-hot: 1 if cell is Q3 (3-join), 0 otherwise."),
        ("query_id_Q9", "0/1", "binary", "derived",
         "One-hot: 1 if cell is Q9 (6-join), 0 otherwise."),
        ("log_scale_factor", "log(SF)", "log1p", "derived from scale_factor",
         "Captures the multiplicative dataset-size axis. log1p keeps SF=1 well-defined."),
        ("log_read", "log(ns)", "log1p", "per-operator-medians.csv (phase=read)",
         "Per-cell median of the DataSourceExec `read` phase partition-max across runs. Highest single-feature correlation (Pearson r=0.996)."),
        ("log_decode", "log(ns)", "log1p", "per-operator-medians.csv (phase=decode)",
         "Per-cell median of the DataSourceExec `decode` phase. Pearson r=0.77 globally."),
        ("log_scan", "log(ns)", "log1p", "per-operator-medians.csv (phase=scan)",
         "Per-cell median of the DataSourceExec `scan` phase partition-max."),
        ("log_repartition", "log(ns)", "log1p", "per-operator-medians.csv (phase=repartition)",
         "**The Phase-5 finding.** Pearson r=0.80 with wall-time; +267% mean outlier drift on Q9 SF20; Q9 power-law b=1.17 driven by this. Single most important non-Read feature."),
        ("log_join", "log(ns)", "log1p", "per-operator-medians.csv (phase=join)",
         "Per-cell median HashJoinExec fetch/send. Pearson r=0.95 on the 18 join-cells; zero on scan-only queries."),
        ("log_aggregate", "log(ns)", "log1p", "per-operator-medians.csv (phase=aggregate)",
         "Per-cell median partial+final aggregate timing. Pearson r=0.76 globally."),
        ("log_light_proc_phase_ns", "log(ns)", "log1p(filter+project+coalesce)", "derived",
         "Filter / project / coalesce collapsed. Pearson r ≈ 0 globally; phase 5.6 calls this the lowest-coefficient feature."),
        ("n_joins", "0..6", "raw (categorical integer)", "p5eda.QUERY_PROFILE",
         "Topological feature: 0/0/3/6/2 for Q1/Q6/Q3/Q9/Q18."),
        ("log_output_rows", "log(rows)", "log1p", "master-benchmark-dataset.csv",
         "Output rows of the cell (e.g. Q1: 4; Q3 SF20: 227,611). Phase-5 says it scales sub-linearly with wall."),
    ]
    for c, units, transform, source, desc in rows:
        dict_lines.append(f"| `{c}` | {units} | {transform} | {source} | {desc} |")

    dict_lines += [
        "",
        "## Dropped features (deliberately excluded)",
        "",
        "| Feature | Why dropped |",
        "|---|---|",
        "| `lineitem_rows` | r=1.00 with `scale_factor` (TPC-H spec). |",
        "| `wall_ns_p95`, `wall_ns_std` | multicollinear with target (r=0.976). |",
        "| `wall_ns_p99` | multicollinear with target. |",
        "| `sort_phase_ns` | Pearson r=-0.10 globally (negative — total wall dominated by Read). |",
        "| `filter`, `project` separately | collapsed into `light_proc` (r ≈ 0). |",
        "| `coalesce` separately | r=1.00 within queries (always co-located with merge). Folded into `light_proc`. |",
        "| `__harness__ write row` | r=undefined with target; would leak the target. |",
        "| `compression` | Snappy only (Phase 9 follow-up). |",
        "| `memory` (per-manifest) | only 60/299 manifests have `load_avg_1m` / `ram_gb` populated (mid-Phase-4 schema addition); not enough coverage for a feature. |",
        "",
        "## Per-cell coverage",
        "",
        "All 30 cells are present. Q1 SF1 has n_timed=9 (instead of 10) — see `deliverables/phase5/data-quality.md`. All other 29 cells have n_timed=10.",
        "",
        "## Repro",
        "",
        "```",
        "python3.11 Level2/research/models/regression/code/build_dataset.py",
        "```",
        "",
        "Output: `Level2/research/models/regression/data/modeling_dataset.csv` (30 rows × 18 cols).",
    ]
    DICT_MD.write_text("\n".join(dict_lines) + "\n")
    print(f"wrote {DICT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
