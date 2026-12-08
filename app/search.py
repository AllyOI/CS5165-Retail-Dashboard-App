"""
Household Data Search blueprint (Requirements #3 and #4).
Joins transactions, households, and products and sorts strictly by:
    HSHD_NUM -> BASKET_NUM -> PURCHASE_DATE -> PRODUCT_NUM -> DEPARTMENT -> COMMODITY
"""
from flask import Blueprint, current_app, redirect, render_template, request, url_for
from sqlalchemy import text

search_bp = Blueprint("search", __name__)

HOUSEHOLD_JOIN_SQL = text("""
    SELECT t.HSHD_NUM,
           t.BASKET_NUM,
           t.PURCHASE_DATE,
           t.PRODUCT_NUM,
           p.DEPARTMENT,
           p.COMMODITY,
           t.SPEND,
           t.UNITS,
           t.STORE_REGION,
           t.WEEK_NUM,
           t.YEAR,
           p.BRAND_TYPE,
           p.NATURAL_ORGANIC_FLAG,
           h.LOYALTY_FLAG,
           h.AGE_RANGE,
           h.MARITAL_STATUS,
           h.INCOME_RANGE,
           h.HOMEOWNER_DESC,
           h.HSHD_COMPOSITION,
           h.HSHD_SIZE,
           h.CHILDREN
    FROM transactions t
    JOIN households h ON h.HSHD_NUM = t.HSHD_NUM
    JOIN products   p ON p.PRODUCT_NUM = t.PRODUCT_NUM
    WHERE t.HSHD_NUM = :hshd_num
    ORDER BY t.HSHD_NUM,
             t.BASKET_NUM,
             t.PURCHASE_DATE,
             t.PRODUCT_NUM,
             p.DEPARTMENT,
             p.COMMODITY
""")

HOUSEHOLD_INFO_SQL = text("""
    SELECT HSHD_NUM,
           LOYALTY_FLAG,
           AGE_RANGE,
           MARITAL_STATUS,
           INCOME_RANGE,
           HOMEOWNER_DESC,
           HSHD_COMPOSITION,
           HSHD_SIZE,
           CHILDREN
    FROM households
    WHERE HSHD_NUM = :hshd_num
""")

COLUMNS = [
    ("HSHD_NUM", "HSHD_NUM", "num"),
    ("BASKET_NUM", "BASKET_NUM", "num"),
    ("PURCHASE_DATE", "DATE", "date"),
    ("PRODUCT_NUM", "PRODUCT_NUM", "num"),
    ("DEPARTMENT", "DEPARTMENT", "text"),
    ("COMMODITY", "COMMODITY", "text"),
    ("SPEND", "SPEND", "money"),
    ("UNITS", "UNITS", "num"),
    ("STORE_REGION", "REGION", "text"),
    ("WEEK_NUM", "WEEK", "num"),
    ("YEAR", "YEAR", "num"),
    ("BRAND_TYPE", "BRAND", "text"),
    ("NATURAL_ORGANIC_FLAG", "ORGANIC", "text"),
    ("LOYALTY_FLAG", "LOYALTY", "text"),
    ("AGE_RANGE", "AGE", "text"),
    ("MARITAL_STATUS", "MARITAL", "text"),
    ("INCOME_RANGE", "INCOME", "text"),
    ("HOMEOWNER_DESC", "HOMEOWNER", "text"),
    ("HSHD_COMPOSITION", "COMPOSITION", "text"),
    ("HSHD_SIZE", "HH_SIZE", "text"),
    ("CHILDREN", "CHILDREN", "text"),
]


def _upper_keys(row_mapping) -> dict:
    return {k.upper(): v for k, v in row_mapping.items()}


def query_household(engine, hshd_num: int) -> dict:
    """Query joined household/transaction/product rows for a single HSHD_NUM."""
    with engine.connect() as conn:
        raw_rows = conn.execute(HOUSEHOLD_JOIN_SQL, {"hshd_num": hshd_num}).mappings().all()
        rows = [_upper_keys(r) for r in raw_rows]

        hh_row = conn.execute(HOUSEHOLD_INFO_SQL, {"hshd_num": hshd_num}).mappings().first()
        household_info = _upper_keys(hh_row) if hh_row else None

    baskets = {r["BASKET_NUM"] for r in rows}
    total_spend = sum(float(r["SPEND"] or 0) for r in rows)
    total_units = sum(int(r["UNITS"] or 0) for r in rows)

    return {
        "hshd_num": hshd_num,
        "rows": rows,
        "row_count": len(rows),
        "basket_count": len(baskets),
        "total_spend": total_spend,
        "total_units": total_units,
        "household": household_info,
    }


def get_sample_households(engine, limit: int = 8) -> list[int]:
    """Return a few available HSHD_NUM values (always putting 10 first if present)."""
    try:
        dialect = engine.dialect.name
        if dialect == "mssql":
            sql = text(f"SELECT DISTINCT TOP {int(limit)} HSHD_NUM FROM transactions ORDER BY HSHD_NUM")
        else:
            sql = text(f"SELECT DISTINCT HSHD_NUM FROM transactions ORDER BY HSHD_NUM LIMIT {int(limit)}")
        with engine.connect() as conn:
            nums = [int(r[0]) for r in conn.execute(sql).all()]
        if 10 in nums:
            nums.remove(10)
            nums.insert(0, 10)
        return nums
    except Exception:
        return [10]


def _render_search(raw_input: str | None, page_title: str, page_subtitle: str, is_sample_10: bool = False):
    engine = current_app.config["DB_ENGINE"]
    samples = get_sample_households(engine)
    result = None
    error = None
    query_str = (raw_input or "").strip()

    if query_str:
        try:
            hshd_num = int(query_str)
            if hshd_num < 0:
                raise ValueError("negative")
        except ValueError:
            error = f'"{query_str}" is not a valid household number. Please enter a whole number such as 10.'
        else:
            try:
                result = query_household(engine, hshd_num)
            except Exception as exc:
                error = f"Database query failed: {exc}"

    return render_template(
        "search.html",
        page_title=page_title,
        page_subtitle=page_subtitle,
        is_sample_10=is_sample_10,
        query=query_str,
        result=result,
        error=error,
        columns=COLUMNS,
        samples=samples,
    )


@search_bp.route("/search", methods=["GET", "POST"])
def search():
    if request.method == "POST":
        raw = request.form.get("hshd_num", "").strip()
        return redirect(url_for("search.search", hshd_num=raw))

    raw = request.args.get("hshd_num", "")
    return _render_search(
        raw_input=raw,
        page_title="Household Data Search",
        page_subtitle="Enter a HSHD_NUM to inspect joined household, transaction, and product records.",
        is_sample_10=False,
    )


@search_bp.route("/household/<int:hshd_num>")
def household_detail(hshd_num: int):
    is_10 = hshd_num == 10
    subtitle = (
        "Requirement #3 sample view · Joined Households, Transactions, and Products sorted by "
        "HSHD_NUM → BASKET_NUM → DATE → PRODUCT_NUM → DEPARTMENT → COMMODITY."
        if is_10
        else "Joined Households, Transactions, and Products sorted by "
        "HSHD_NUM → BASKET_NUM → DATE → PRODUCT_NUM → DEPARTMENT → COMMODITY."
    )
    return _render_search(
        raw_input=str(hshd_num),
        page_title=f"Household #{hshd_num} Data",
        page_subtitle=subtitle,
        is_sample_10=is_10,
    )
