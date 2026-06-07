from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATA_DIR.mkdir(exist_ok=True)

df = pd.DataFrame({
    "id":[1,2,3,4],
    "name":["Alice","Bob","Charlie","David"],
    "salary":[120000,80000,150000,95000]
})

df.to_parquet(DATA_DIR / "employees.parquet")