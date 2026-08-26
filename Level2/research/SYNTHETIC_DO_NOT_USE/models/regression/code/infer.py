"""Phase 6.4.2 — Inference pipeline.

CLI:
    python3.11 infer.py --model model_coefficients.json --input <new-cell-csv>

Predicts wall_time_ns for new (query, SF) cells. The expected CSV schema is:

    query_id, scale_factor, log_read, log_repartition, log_join, log_aggregate, log_light_proc_phase_ns

Output:
    <output>.csv with columns: query_id, scale_factor, predicted_wall_ns, predicted_log_wall
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROCESSING_FEATURES = [
    "log_repartition", "log_join", "log_aggregate", "log_light_proc_phase_ns",
]


def _design(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "log_read": df["log_read"].fillna(0.0),
        "log_processing_sum": np.log1p(
            np.expm1(df[PROCESSING_FEATURES]).sum(axis=1)
        ),
    })


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="Path to model_coefficients.json (from train.py)")
    ap.add_argument("--input", required=True, help="Path to input CSV with the 7 feature columns")
    ap.add_argument("--output", default=None, help="Path to output CSV (default: <input>.predictions.csv)")
    args = ap.parse_args()

    coefs = json.loads(Path(args.model).read_text())
    intercept = coefs["intercept"]
    b_read    = coefs["coefficients"]["log_read"]
    b_proc    = coefs["coefficients"]["log_processing_sum"]

    df = pd.read_csv(args.input)
    X = _design(df)
    y_log = intercept + b_read * X["log_read"] + b_proc * X["log_processing_sum"]
    y_ns  = np.expm1(y_log)

    out = df.copy()
    out["predicted_log_wall"] = y_log
    out["predicted_wall_ns"]   = y_ns
    out_path = Path(args.output) if args.output else Path(args.input).with_suffix(".predictions.csv")
    out.to_csv(out_path, index=False)
    print(f"wrote {out_path}  (n={len(out)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
