"""
Clean the Complete Retail Journey sample and keep only the last 7 days of
August-December (requirement #3). Writes clean CSVs ready to load into the database.

Usage:
    python clean_filter.py <folder with 400_*.csv> <output folder>
"""
import sys
from pathlib import Path

import pandas as pd

MONTHS = [8, 9, 10, 11, 12]          # August .. December
WINDOW_DAYS = 7                      # last 7 days of each month

# Raw header -> clean column name
HOUSEHOLD_COLS = {
    "HSHD_NUM": "HSHD_NUM", "L": "LOYALTY_FLAG", "AGE_RANGE": "AGE_RANGE",
    "MARITAL": "MARITAL_STATUS", "INCOME_RANGE": "INCOME_RANGE",
    "HOMEOWNER": "HOMEOWNER_DESC", "HSHD_COMPOSITION": "HSHD_COMPOSITION",
    "HH_SIZE": "HSHD_SIZE", "CHILDREN": "CHILDREN",
}
PRODUCT_COLS = {
    "PRODUCT_NUM": "PRODUCT_NUM", "DEPARTMENT": "DEPARTMENT", "COMMODITY": "COMMODITY",
    "BRAND_TY": "BRAND_TYPE", "NATURAL_ORGANIC_FLAG": "NATURAL_ORGANIC_FLAG",
}
TRANSACTION_COLS = {
    "BASKET_NUM": "BASKET_NUM", "HSHD_NUM": "HSHD_NUM", "PURCHASE_": "PURCHASE_DATE",
    "PRODUCT_NUM": "PRODUCT_NUM", "SPEND": "SPEND", "UNITS": "UNITS",
    "STORE_R": "STORE_REGION", "WEEK_NUM": "WEEK_NUM", "YEAR": "YEAR",
}


def read_clean(path: Path, rename: dict) -> pd.DataFrame:
    """Read every column as text, strip the fixed-width padding, turn 'null' into missing."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    df = df.apply(lambda s: s.str.strip())
    df = df.replace({"null": pd.NA, "NULL": pd.NA, "": pd.NA})
    missing = set(rename) - set(df.columns)
    if missing:
        raise ValueError(f"{path.name}: missing expected columns {sorted(missing)}")
    return df[list(rename)].rename(columns=rename)


def clean_households(df):
    df["HSHD_NUM"] = df["HSHD_NUM"].astype(int)          # '0010' -> 10
    return df.drop_duplicates("HSHD_NUM")


def clean_products(df):
    df["PRODUCT_NUM"] = df["PRODUCT_NUM"].astype(int)
    return df.drop_duplicates("PRODUCT_NUM")


def clean_transactions(df):
    df["PURCHASE_DATE"] = pd.to_datetime(df["PURCHASE_DATE"], format="%d-%b-%y")
    for c in ["BASKET_NUM", "HSHD_NUM", "PRODUCT_NUM", "WEEK_NUM", "YEAR"]:
        df[c] = df[c].astype(int)
    df["SPEND"] = df["SPEND"].astype(float)       # negative values are returns; kept
    df["UNITS"] = df["UNITS"].astype(int)
    return df


def last_days_filter(dates: pd.Series) -> pd.Series:
    """True when a date is in the last WINDOW_DAYS days of an Aug-Dec month."""
    days_left = dates.dt.days_in_month - dates.dt.day     # 0 on the last day
    return dates.dt.month.isin(MONTHS) & (days_left < WINDOW_DAYS)


def main(src: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    hh = clean_households(read_clean(src / "400_households.csv", HOUSEHOLD_COLS))
    pr = clean_products(read_clean(src / "400_products.csv", PRODUCT_COLS))
    tx = clean_transactions(read_clean(src / "400_transactions.csv", TRANSACTION_COLS))

    print(f"All transactions: {len(tx):,} rows, {tx.PURCHASE_DATE.min():%Y-%m-%d} to {tx.PURCHASE_DATE.max():%Y-%m-%d}")
    tx = tx[last_days_filter(tx["PURCHASE_DATE"])].sort_values(
        ["HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE", "PRODUCT_NUM"])
    print(f"Kept (last {WINDOW_DAYS} days of Aug-Dec): {len(tx):,} rows")
    windows = tx.groupby(tx.PURCHASE_DATE.dt.to_period("M")).PURCHASE_DATE.agg(["min", "max", "count"])
    print(windows.to_string())

    orphans = ~tx.PRODUCT_NUM.isin(pr.PRODUCT_NUM)
    if orphans.any():
        print(f"Warning: {orphans.sum()} transaction rows have no matching product")
    orphans = ~tx.HSHD_NUM.isin(hh.HSHD_NUM)
    if orphans.any():
        print(f"Warning: {orphans.sum()} transaction rows have no matching household")

    tx["PURCHASE_DATE"] = tx["PURCHASE_DATE"].dt.strftime("%Y-%m-%d")
    hh.to_csv(out / "households.csv", index=False)
    pr.to_csv(out / "products.csv", index=False)
    tx.to_csv(out / "transactions.csv", index=False)
    print(f"Wrote households ({len(hh)}), products ({len(pr):,}), transactions ({len(tx):,}) to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
