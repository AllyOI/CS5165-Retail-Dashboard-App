"""
Load the cleaned CSVs (from clean_filter.py) into the cloud database.
Run schema.sql in the database first so the tables and indexes exist.

Usage:
    pip install pandas sqlalchemy pyodbc          # Azure SQL
    pip install pandas sqlalchemy psycopg2-binary # PostgreSQL
    export DATABASE_URL="..."                     # never commit this
    python load_to_db.py <clean_data folder> [--replace]

DATABASE_URL examples:
    Azure SQL:  mssql+pyodbc://USER:PASSWORD@SERVER.database.windows.net:1433/DBNAME?driver=ODBC+Driver+18+for+SQL+Server
    PostgreSQL: postgresql+psycopg2://USER:PASSWORD@SERVER.postgres.database.azure.com:5432/DBNAME?sslmode=require

--replace empties each table before loading. Without it, rows are appended
(Teammate A's upload page can call load_table() the same way).
"""
import os
import sys
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

try:                                  # read DATABASE_URL from a .env file if present
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

TABLES = ["households", "products", "transactions"]


def load_table(engine, name: str, csv_path: Path, replace: bool = False) -> int:
    df = pd.read_csv(csv_path)
    if "PURCHASE_DATE" in df.columns:
        df["PURCHASE_DATE"] = pd.to_datetime(df["PURCHASE_DATE"]).dt.date
    with engine.begin() as conn:
        if replace:
            conn.execute(text(f"DELETE FROM {name}"))
        df.to_sql(name, conn, if_exists="append", index=False, chunksize=1000)
    return len(df)


def main(folder: Path, replace: bool):
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("Set the DATABASE_URL environment variable first (see the top of this file).")
    kwargs = {"fast_executemany": True} if url.startswith("mssql") else {}
    engine = create_engine(url, **kwargs)
    for name in TABLES:
        n = load_table(engine, name, folder / f"{name}.csv", replace)
        print(f"Loaded {n:,} rows into {name}")
    with engine.connect() as conn:
        for name in TABLES:
            print(f"  {name}: {conn.execute(text(f'SELECT COUNT(*) FROM {name}')).scalar():,} rows in database")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--replace"]
    if len(args) != 1:
        sys.exit(__doc__)
    main(Path(args[0]), "--replace" in sys.argv)
