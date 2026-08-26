"""Phase 7.1 — Validation dataset + 3 nested CV layers.

Re-generates:
    tables/01_loco_per_fold.csv
    tables/01_looq_per_fold.csv
    tables/01_losfo_per_fold.csv
    tables/01_per_cell_summary.csv

Idempotent. Run from anywhere: `python3.11 research/models/validation/code/01_validation_dataset.py`.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _validation_utils import (
    MODELING_DATASET, TABLES_DIR, loco, loo_query_out, losfo, per_cell_residuals
)


def main() -> int:
    df = pd.read_csv(MODELING_DATASET)
    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    loco_folds = pd.DataFrame(loco(df))
    loco_folds.to_csv(TABLES_DIR / "01_loco_per_fold.csv", index=False)
    print(f"01_loco_per_fold: {len(loco_folds)} folds, mean MAPE = {loco_folds['mape_pct'].mean():.2f}%")

    looq_folds = pd.DataFrame(loo_query_out(df))
    looq_folds.to_csv(TABLES_DIR / "01_looq_per_fold.csv", index=False)
    print(f"01_looq_per_fold: {len(looq_folds)} folds, mean MAPE = {looq_folds['mape_pct'].mean():.2f}%")

    losfo_folds = pd.DataFrame(losfo(df))
    losfo_folds.to_csv(TABLES_DIR / "01_losfo_per_fold.csv", index=False)
    print(f"01_losfo_per_fold: {len(losfo_folds)} folds, mean MAPE = {losfo_folds['mape_pct'].mean():.2f}%")

    summary = per_cell_residuals(df)
    summary.to_csv(TABLES_DIR / "01_per_cell_summary.csv", index=False)
    print(f"01_per_cell_summary: {len(summary)} cells, mean abs err = {summary['abs_err_pct'].mean():.2f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
