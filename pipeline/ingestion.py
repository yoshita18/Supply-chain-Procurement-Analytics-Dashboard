"""
Ingestion module — exports DB tables to CSV in data/processed/ and
optionally reads raw CSVs from data/raw/ for incremental loads.
Can be extended to pull from real ERP/S3 sources.
"""

import sqlite3
from pathlib import Path

import pandas as pd

BASE_DIR      = Path(__file__).resolve().parent.parent
DB_PATH       = BASE_DIR / "db" / "scpa.db"
PROCESSED_DIR = BASE_DIR / "data" / "processed"

TABLES = [
    "business_units",
    "suppliers",
    "purchase_orders",
    "invoices",
    "supplier_performance",
    "anomaly_log",
]


def export_to_csv():
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    for tbl in TABLES:
        df = pd.read_sql(f"SELECT * FROM {tbl}", con)
        out = PROCESSED_DIR / f"{tbl}.csv"
        df.to_csv(out, index=False)
        print(f"Exported {len(df):,} rows → {out.name}")
    con.close()


def load_raw_csv(filepath: Path, table: str):
    """Load a raw CSV file into a DB table (append mode)."""
    con = sqlite3.connect(DB_PATH)
    df  = pd.read_csv(filepath)
    df.to_sql(table, con, if_exists="append", index=False)
    con.commit()
    con.close()
    print(f"Loaded {len(df):,} rows from {filepath.name} → {table}")


if __name__ == "__main__":
    export_to_csv()
