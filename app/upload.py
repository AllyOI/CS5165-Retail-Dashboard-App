"""
Data Upload Application blueprint (Requirement #5).
Accepts new CSV files for Households, Products, and/or Transactions in either
clean format (data/clean/*.csv) or raw AnalyticsIQ format (400_*.csv),
loads them into the cloud database, confirms row counts, and links straight
to Household Data Search (#4) for newly uploaded households.
"""
from io import BytesIO
from pathlib import Path

from flask import Blueprint, current_app, flash, render_template, request
import pandas as pd
from sqlalchemy import bindparam, text

from .db import check_db_status

upload_bp = Blueprint("upload", __name__)

TABLE_SPECS = {
    "households": {
        "label": "Households",
        "pk": "HSHD_NUM",
        "columns": [
            "HSHD_NUM", "LOYALTY_FLAG", "AGE_RANGE", "MARITAL_STATUS",
            "INCOME_RANGE", "HOMEOWNER_DESC", "HSHD_COMPOSITION",
            "HSHD_SIZE", "CHILDREN",
        ],
        "aliases": {
            "L": "LOYALTY_FLAG",
            "MARITAL": "MARITAL_STATUS",
            "HOMEOWNER": "HOMEOWNER_DESC",
            "HH_SIZE": "HSHD_SIZE",
        },
        "int_cols": ["HSHD_NUM"],
    },
    "products": {
        "label": "Products",
        "pk": "PRODUCT_NUM",
        "columns": [
            "PRODUCT_NUM", "DEPARTMENT", "COMMODITY",
            "BRAND_TYPE", "NATURAL_ORGANIC_FLAG",
        ],
        "aliases": {
            "BRAND_TY": "BRAND_TYPE",
        },
        "int_cols": ["PRODUCT_NUM"],
    },
    "transactions": {
        "label": "Transactions",
        "pk": None,
        "columns": [
            "BASKET_NUM", "HSHD_NUM", "PURCHASE_DATE", "PRODUCT_NUM",
            "SPEND", "UNITS", "STORE_REGION", "WEEK_NUM", "YEAR",
        ],
        "aliases": {
            "PURCHASE_": "PURCHASE_DATE",
            "DATE": "PURCHASE_DATE",
            "STORE_R": "STORE_REGION",
        },
        "int_cols": ["BASKET_NUM", "HSHD_NUM", "PRODUCT_NUM", "UNITS", "WEEK_NUM", "YEAR"],
    },
}

UPLOAD_ORDER = ("households", "products", "transactions")


def _parse_dates(series: pd.Series) -> pd.Series:
    """Parse both ISO dates (YYYY-MM-DD) and raw AnalyticsIQ dates (17-AUG-18)."""
    parsed = pd.to_datetime(series, format="%Y-%m-%d", errors="coerce")
    if parsed.isna().any():
        alt = pd.to_datetime(series, format="%d-%b-%y", errors="coerce")
        parsed = parsed.fillna(alt)
    if parsed.isna().any():
        fallback = pd.to_datetime(series, errors="coerce")
        parsed = parsed.fillna(fallback)
    if parsed.isna().any():
        bad_val = series[parsed.isna()].iloc[0]
        raise ValueError(f"Could not parse PURCHASE_DATE value: '{bad_val}'")
    return parsed.dt.date


def parse_and_clean_csv(file_bytes: bytes, table_name: str) -> pd.DataFrame:
    """
    Read and normalize a CSV into the exact column schema for `table_name`.
    Supports both clean CSV headers and raw padded AnalyticsIQ headers.
    """
    spec = TABLE_SPECS[table_name]
    try:
        df = pd.read_csv(BytesIO(file_bytes), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        df = pd.read_csv(BytesIO(file_bytes), dtype=str, keep_default_na=False, encoding="latin-1")

    if df.empty and len(df.columns) == 0:
        raise ValueError("The uploaded CSV file is empty.")

    # Normalize headers: strip spaces, uppercase, and apply raw -> clean aliases
    normalized_cols = []
    for col in df.columns:
        c = str(col).strip().upper()
        c = spec["aliases"].get(c, c)
        normalized_cols.append(c)
    df.columns = normalized_cols

    expected = spec["columns"]
    missing = [c for c in expected if c not in df.columns]
    if missing:
        raise ValueError(
            f"Missing required column(s) for {spec['label']}: {', '.join(missing)}. "
            f"Found: {', '.join(df.columns)}"
        )

    # Keep exact expected columns and clean padded values / literal 'null'
    df = df[expected].copy()
    for col in expected:
        df[col] = df[col].str.strip().replace({"null": pd.NA, "NULL": pd.NA, "": pd.NA})

    if df.empty:
        return df

    # Convert numeric / date types
    for col in spec["int_cols"]:
        try:
            df[col] = pd.to_numeric(df[col], errors="raise").astype(int)
        except Exception as exc:
            raise ValueError(f"Column '{col}' must contain integer values ({exc}).") from exc

    if table_name == "transactions":
        try:
            df["SPEND"] = pd.to_numeric(df["SPEND"], errors="raise").astype(float)
        except Exception as exc:
            raise ValueError(f"Column 'SPEND' must contain numeric values ({exc}).") from exc
        df["PURCHASE_DATE"] = _parse_dates(df["PURCHASE_DATE"])

    # Deduplicate primary keys within the uploaded file
    pk = spec["pk"]
    if pk:
        df = df.drop_duplicates(subset=[pk], keep="last")

    # Convert pandas NA to None so SQLAlchemy inserts clean SQL NULLs
    df = df.astype(object).where(pd.notna(df), None)
    return df


def load_dataframe(engine, table_name: str, df: pd.DataFrame, mode: str = "append") -> dict:
    """
    Load a cleaned DataFrame into `table_name`.
    - mode == 'replace': empties the table first, then inserts all rows.
    - mode == 'append': appends rows; for keyed tables (households/products),
      replaces any matching PKs first (cross-dialect upsert) to avoid PK errors.
    """
    spec = TABLE_SPECS[table_name]
    pk = spec["pk"]
    rows_to_load = len(df)
    updated_existing = 0

    with engine.begin() as conn:
        if mode == "replace":
            conn.execute(text(f"DELETE FROM {table_name}"))
        elif pk and rows_to_load > 0:
            # Batch-delete overlapping PKs (batch size 500 stays safely below SQL Server's 2100 param limit)
            ids = [int(v) for v in df[pk].tolist()]
            del_stmt = text(f"DELETE FROM {table_name} WHERE {pk} IN :ids").bindparams(
                bindparam("ids", expanding=True)
            )
            for i in range(0, len(ids), 500):
                batch = ids[i : i + 500]
                res = conn.execute(del_stmt, {"ids": batch})
                if res.rowcount and res.rowcount > 0:
                    updated_existing += int(res.rowcount)

        if rows_to_load > 0:
            df.to_sql(table_name, conn, if_exists="append", index=False, chunksize=1000)

        total_after = int(conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar())

    sample_hshds = []
    if "HSHD_NUM" in df.columns and rows_to_load > 0:
        unique_ids = sorted({int(v) for v in df["HSHD_NUM"].tolist() if v is not None})
        sample_hshds = unique_ids[:8]

    return {
        "table": table_name,
        "label": spec["label"],
        "rows_loaded": rows_to_load,
        "updated_existing": updated_existing,
        "total_after": total_after,
        "mode": mode,
        "sample_hshds": sample_hshds,
    }


@upload_bp.route("/upload", methods=["GET", "POST"])
def upload():
    engine = current_app.config["DB_ENGINE"]
    results = []
    errors = []
    mode = "append"
    uploaded_hshds = []

    if request.method == "POST":
        mode = request.form.get("mode", "append")
        if mode not in ("append", "replace"):
            mode = "append"

        selected = []
        for table_name in UPLOAD_ORDER:
            file_storage = request.files.get(f"{table_name}_file")
            if file_storage and file_storage.filename:
                selected.append((table_name, file_storage))

        if not selected:
            errors.append("Please select at least one CSV file (Households, Products, or Transactions) to upload.")
        else:
            # Parse & validate every uploaded file before mutating the database
            parsed_jobs = []
            for table_name, file_storage in selected:
                filename = Path(file_storage.filename).name
                if not filename.lower().endswith(".csv"):
                    errors.append(f"{filename}: only .csv files are supported.")
                    continue
                raw_bytes = file_storage.read()
                if not raw_bytes:
                    errors.append(f"{filename}: file is empty.")
                    continue
                try:
                    df = parse_and_clean_csv(raw_bytes, table_name)
                    parsed_jobs.append((table_name, filename, df))
                except Exception as exc:
                    errors.append(f"{filename} ({TABLE_SPECS[table_name]['label']}): {exc}")

            if not errors:
                seen_hshds = set()
                for table_name, filename, df in parsed_jobs:
                    try:
                        summary = load_dataframe(engine, table_name, df, mode=mode)
                        summary["filename"] = filename
                        results.append(summary)
                        for h in summary["sample_hshds"]:
                            if h not in seen_hshds:
                                seen_hshds.add(h)
                                uploaded_hshds.append(h)
                    except Exception as exc:
                        errors.append(f"Failed loading {filename} into {table_name}: {exc}")

                if results and not errors:
                    total_rows = sum(r["rows_loaded"] for r in results)
                    flash(
                        f"Successfully loaded {total_rows:,} row(s) across {len(results)} table(s) into the database.",
                        "success",
                    )

    db_status = check_db_status(engine)
    return render_template(
        "upload.html",
        db_status=db_status,
        results=results,
        errors=errors,
        mode=mode,
        uploaded_hshds=sorted(uploaded_hshds)[:10],
        specs=TABLE_SPECS,
    )
