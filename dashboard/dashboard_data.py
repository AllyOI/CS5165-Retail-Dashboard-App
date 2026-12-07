"""
Data layer for the analytics dashboard (requirement #6).

Business questions the dashboard answers:
  1. Are customers spending more or less than a year ago, and is it from more
     trips or bigger baskets?
  2. Which product categories are growing or shrinking?
  3. Which customer groups are most valuable, and which are slipping?

Every number compares the current year's windows with the same windows one year
earlier (the "vs. Year Ago" view in the case-study KPI tree).

Works with any SQLAlchemy engine/connection (Azure SQL, PostgreSQL) and, for local
testing, with a plain sqlite3 connection. The SQL uses only portable syntax, and all
filter values are passed as bound parameters.
"""
from __future__ import annotations

import pandas as pd

# Filters a user can set: form field -> (SQL column, label)
FILTERS = {
    "region": ("t.STORE_REGION", "Region"),
    "loyalty": ("h.LOYALTY_FLAG", "Loyalty member"),
    "income": ("h.INCOME_RANGE", "Income"),
    "department": ("p.DEPARTMENT", "Department"),
}

# Ways to break down "spend per household": form value -> (SQL column, label, sort order)
SEGMENTS = {
    "loyalty": ("h.LOYALTY_FLAG", "Loyalty member", ["Y", "N"]),
    "income": ("h.INCOME_RANGE", "Income range",
               ["UNDER 35K", "35-49K", "50-74K", "75-99K", "100-150K", "150K+"]),
    "size": ("h.HSHD_SIZE", "Household size", ["1", "2", "3", "4", "5+"]),
    "children": ("h.CHILDREN", "Children", ["1", "2", "3+"]),
    "region": ("t.STORE_REGION", "Store region", ["CENTRAL", "EAST", "SOUTH", "WEST"]),
}
SEGMENT_VALUE_LABELS = {"loyalty": {"Y": "Member", "N": "Non-member"}}

MONTH_NAMES = {8: "Aug", 9: "Sep", 10: "Oct", 11: "Nov", 12: "Dec"}

BASE_FROM = """
FROM transactions t
JOIN households h ON h.HSHD_NUM = t.HSHD_NUM
JOIN products  p ON p.PRODUCT_NUM = t.PRODUCT_NUM
"""


# ---------------------------------------------------------------- helpers
def _query(conn, sql: str, params: dict) -> pd.DataFrame:
    """Run SQL with :named parameters on a SQLAlchemy connection/engine or sqlite3."""
    if hasattr(conn, "dialect") or hasattr(conn, "engine"):
        from sqlalchemy import text
        return pd.read_sql(text(sql), conn, params=params)
    return pd.read_sql(sql, conn, params=params)


def _where(filters: dict) -> tuple[str, dict]:
    clauses, params = [], {}
    for key, value in (filters or {}).items():
        if key in FILTERS and value:
            clauses.append(f"{FILTERS[key][0]} = :{key}")
            params[key] = value
    return ("WHERE " + " AND ".join(clauses)) if clauses else "", params


def _pct(cur, prev):
    if prev in (0, None) or pd.isna(prev) or pd.isna(cur):
        return None
    return round((cur / prev - 1) * 100, 1)


def _num(x, digits=2):
    return None if x is None or pd.isna(x) else round(float(x), digits)


# ---------------------------------------------------------------- public API
def get_filter_options(conn) -> dict:
    """Distinct values for each filter dropdown."""
    options = {}
    for key, (col, label) in FILTERS.items():
        table = {"t": "transactions", "h": "households", "p": "products"}[col[0]]
        column = col.split(".")[1]
        df = _query(conn, f"SELECT DISTINCT {column} AS v FROM {table} "
                          f"WHERE {column} IS NOT NULL ORDER BY {column}", {})
        values = [str(v) for v in df["v"]]
        order = SEGMENTS.get(key, (None, None, []))[2]
        values = [v for v in order if v in values] + [v for v in values if v not in order]
        names = SEGMENT_VALUE_LABELS.get(key, {})
        options[key] = {"label": label,
                        "values": [{"value": v, "label": names.get(v, v)} for v in values]}
    return options


def get_dashboard(conn, filters: dict | None = None, segment: str = "loyalty") -> dict:
    """All numbers the dashboard page needs, as a JSON-serializable dict."""
    where, params = _where(filters)
    segment = segment if segment in SEGMENTS else "loyalty"

    # --- KPIs by year ---------------------------------------------------
    k = _query(conn, f"""
        SELECT t.YEAR AS year, SUM(t.SPEND) AS sales, SUM(t.UNITS) AS units,
               COUNT(DISTINCT t.BASKET_NUM) AS visits, COUNT(DISTINCT t.HSHD_NUM) AS households
        {BASE_FROM} {where} GROUP BY t.YEAR ORDER BY t.YEAR""", params)
    if k.empty:
        return {"empty": True, "filters": filters or {}, "segment": segment}
    years = sorted(int(y) for y in k["year"])
    cur_y, prev_y = years[-1], (years[-2] if len(years) > 1 else None)
    k = k.set_index("year")
    k["spend_per_visit"] = k["sales"] / k["visits"]
    k["units_per_visit"] = k["units"] / k["visits"]
    k["spend_per_household"] = k["sales"] / k["households"]

    kpi_defs = [("sales", "Sales", "money0"), ("visits", "Shopping trips", "int"),
                ("spend_per_visit", "Spend per trip", "money2"),
                ("units_per_visit", "Items per trip", "dec1"),
                ("households", "Active households", "int"),
                ("spend_per_household", "Spend per household", "money0")]
    kpis = []
    for key, label, fmt in kpi_defs:
        cur = k.at[cur_y, key]
        prev = k.at[prev_y, key] if prev_y else None
        kpis.append({"key": key, "label": label, "format": fmt, "current": _num(cur),
                     "previous": _num(prev), "change_pct": _pct(cur, prev)})

    # --- Sales by month window --------------------------------------------
    d = _query(conn, f"""
        SELECT t.YEAR AS year, t.PURCHASE_DATE AS day, SUM(t.SPEND) AS sales,
               COUNT(DISTINCT t.BASKET_NUM) AS visits
        {BASE_FROM} {where} GROUP BY t.YEAR, t.PURCHASE_DATE""", params)
    d["month"] = pd.to_datetime(d["day"]).dt.month
    m = d.groupby(["month", "year"])[["sales", "visits"]].sum().unstack("year")
    monthly = []
    for month in sorted(m.index):
        row = {"month": MONTH_NAMES.get(month, str(month))}
        for y in years:
            row[f"sales_{y}"] = _num(m.at[month, ("sales", y)]) if ("sales", y) in m else None
            row[f"visits_{y}"] = int(m.at[month, ("visits", y)]) if ("visits", y) in m and not pd.isna(m.at[month, ("visits", y)]) else None
        monthly.append(row)

    # --- Category growth ------------------------------------------------
    c = _query(conn, f"""
        SELECT p.COMMODITY AS commodity, t.YEAR AS year, SUM(t.SPEND) AS sales
        {BASE_FROM} {where} GROUP BY p.COMMODITY, t.YEAR""", params)
    categories = []
    if prev_y:
        c = c.pivot(index="commodity", columns="year", values="sales").fillna(0)
        c["change"] = c[cur_y] - c[prev_y]
        c = c[(c[cur_y] + c[prev_y]) > 0]
        movers = pd.concat([c.nlargest(6, "change"), c.nsmallest(6, "change")])
        movers = movers[~movers.index.duplicated()].sort_values("change", ascending=False)
        for name, r in movers.iterrows():
            categories.append({"commodity": name, "previous": _num(r[prev_y]),
                               "current": _num(r[cur_y]), "change": _num(r["change"]),
                               "change_pct": _pct(r[cur_y], r[prev_y])})

    # --- Spend per household by segment -----------------------------------
    col, seg_label, order = SEGMENTS[segment]
    seg_where = f"{where} AND {col} IS NOT NULL" if where else f"WHERE {col} IS NOT NULL"
    s = _query(conn, f"""
        SELECT {col} AS seg, t.YEAR AS year, SUM(t.SPEND) AS sales,
               COUNT(DISTINCT t.HSHD_NUM) AS households
        {BASE_FROM} {seg_where} GROUP BY {col}, t.YEAR""", params)
    s["seg"] = s["seg"].astype(str)
    s["per_hh"] = s["sales"] / s["households"]
    labels = SEGMENT_VALUE_LABELS.get(segment, {})
    seg_values = [v for v in order if v in set(s["seg"])] + sorted(set(s["seg"]) - set(order))
    segments = []
    for v in seg_values:
        row = {"segment": labels.get(v, v)}
        for y in years:
            hit = s[(s["seg"] == v) & (s["year"] == y)]
            row[f"per_hh_{y}"] = _num(hit["per_hh"].iloc[0]) if len(hit) else None
            row[f"households_{y}"] = int(hit["households"].iloc[0]) if len(hit) else 0
        row["change_pct"] = _pct(row.get(f"per_hh_{cur_y}"), row.get(f"per_hh_{prev_y}")) if prev_y else None
        segments.append(row)

    return {
        "empty": False,
        "filters": filters or {},
        "years": years, "current_year": cur_y, "previous_year": prev_y,
        "kpis": kpis, "monthly": monthly, "categories": categories,
        "segment": segment, "segment_label": seg_label, "segments": segments,
        "insights": _insights(kpis, monthly, categories, segments, cur_y, prev_y, seg_label),
    }


def _insights(kpis, monthly, categories, segments, cur_y, prev_y, seg_label) -> list[str]:
    """Plain-language takeaways computed from the current (filtered) numbers."""
    if not prev_y:
        return []
    out = []
    by = {k["key"]: k for k in kpis}
    sales, trips, basket = by["sales"], by["visits"], by["spend_per_visit"]
    if sales["change_pct"] is not None:
        direction = "up" if sales["change_pct"] >= 0 else "down"
        b, t = basket["change_pct"] or 0, trips["change_pct"] or 0
        if abs(b) >= abs(t):
            driver = "bigger baskets" if b >= 0 else "smaller baskets"
        else:
            driver = "more shopping trips" if t >= 0 else "fewer shopping trips"
        out.append(f"Sales are {direction} {abs(sales['change_pct']):.1f}% vs. {prev_y}, "
                   f"driven mostly by {driver} (spend per trip {basket['change_pct']:+.1f}%, "
                   f"trips {trips['change_pct']:+.1f}%).")
    best = max(monthly, key=lambda r: ((r.get(f"sales_{cur_y}") or 0) - (r.get(f"sales_{prev_y}") or 0)), default=None)
    if best and best.get(f"sales_{prev_y}"):
        chg = _pct(best[f"sales_{cur_y}"], best[f"sales_{prev_y}"])
        note = " (Thanksgiving and Black Friday fall inside the 2019 window but not the 2018 one)" \
            if best["month"] == "Nov" and cur_y == 2019 else ""
        out.append(f"{best['month']} shows the biggest year-over-year gain, {chg:+.1f}%{note}.")
    if categories:
        up, down = categories[0], categories[-1]
        if up["change"] > 0:
            out.append(f"Fastest-growing category: {up['commodity'].title()} "
                       f"(+${up['change']:,.0f}, {up['change_pct']:+.1f}%).")
        if down["change"] < 0:
            out.append(f"Biggest decline: {down['commodity'].title()} "
                       f"(-${-down['change']:,.0f}, {down['change_pct']:+.1f}%), a candidate for promotions "
                       f"or a range review.")
    valid = [s for s in segments if s.get(f"per_hh_{cur_y}")]
    if len(valid) > 1:
        top = max(valid, key=lambda s: s[f"per_hh_{cur_y}"])
        low = min(valid, key=lambda s: s[f"per_hh_{cur_y}"])
        out.append(f"By {seg_label.lower()}: {top['segment']} households spend "
                   f"${top[f'per_hh_{cur_y}']:,.0f} each, {top[f'per_hh_{cur_y}'] / low[f'per_hh_{cur_y}']:.1f}x "
                   f"the {low['segment']} group (${low[f'per_hh_{cur_y}']:,.0f}).")
    return out
