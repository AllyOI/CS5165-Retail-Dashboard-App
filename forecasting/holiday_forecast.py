"""
Requirement #9: external data and demand forecasting.

External data: the U.S. holiday and retail-event calendar for 2018-2020, built from
the official rules (e.g. Thanksgiving = 4th Thursday of November). The dates match
the federal holiday schedule published by the U.S. Office of Personnel Management
(opm.gov). The calendar is saved as a CSV so it can be loaded like any other dataset.

Steps:
  1. Build the holiday calendar and join it to daily sales by date.
  2. Measure how holidays change daily sales and which categories they lift.
  3. Train a forecast model with and without the holiday data and compare accuracy.
  4. Forecast the 2020 windows and save charts and tables.

Usage (from the repo root):
    python forecasting/holiday_forecast.py data/clean forecasting/output
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error

MONTHS = [8, 9, 10, 11, 12]
WINDOW_DAYS = 7

# Chart colors (validated categorical palette, light mode)
BLUE, ORANGE, RED, GRAY = "#257de0", "#f47230", "#ec4647", "#9c9c9c"
TEXT, TEXT2, GRID = "#191919", "#666666", "#ececea"
plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.grid": True, "grid.color": GRID, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 150,
})


# --------------------------------------------------------------------------- 1. calendar
def nth_weekday(year, month, weekday, n):
    """n-th given weekday (Mon=0) of a month; n=-1 means the last one."""
    if n > 0:
        d = date(year, month, 1)
        d += timedelta((weekday - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    d = date(year, month + 1, 1) - timedelta(1) if month < 12 else date(year, 12, 31)
    return d - timedelta((d.weekday() - weekday) % 7)


def build_holiday_calendar(years) -> pd.DataFrame:
    rows = []
    for y in years:
        thanksgiving = nth_weekday(y, 11, 3, 4)
        rows += [
            (date(y, 1, 1), "New Year's Day", "federal holiday", True),
            (nth_weekday(y, 5, 0, -1), "Memorial Day", "federal holiday", True),
            (date(y, 7, 4), "Independence Day", "federal holiday", True),
            (nth_weekday(y, 9, 0, 1), "Labor Day", "federal holiday", True),
            (date(y, 10, 31), "Halloween", "retail event", False),
            (thanksgiving, "Thanksgiving", "federal holiday", True),
            (thanksgiving + timedelta(1), "Black Friday", "retail event", False),
            (thanksgiving + timedelta(4), "Cyber Monday", "retail event", False),
            (date(y, 12, 24), "Christmas Eve", "retail event", False),
            (date(y, 12, 25), "Christmas Day", "federal holiday", True),
            (date(y, 12, 31), "New Year's Eve", "retail event", False),
        ]
    cal = pd.DataFrame(rows, columns=["date", "holiday", "type", "major_meal_holiday"])
    # Holidays people stock up for: big family meals or gatherings
    cal["major_meal_holiday"] = cal["holiday"].isin(
        ["Thanksgiving", "Christmas Day", "New Year's Day", "Labor Day", "Independence Day", "Memorial Day"])
    cal["date"] = pd.to_datetime(cal["date"])
    return cal.sort_values("date").reset_index(drop=True)


def holiday_features(dates: pd.Series, cal: pd.DataFrame) -> pd.DataFrame:
    """Per-day features derived from the holiday calendar."""
    f = pd.DataFrame({"date": pd.to_datetime(dates)})
    big = cal[cal["major_meal_holiday"]]["date"]
    def days_to_next(d):
        later = big[big >= d]
        return (later.min() - d).days if len(later) else 99
    f["days_to_holiday"] = f["date"].apply(days_to_next)
    f["is_holiday"] = f["date"].isin(big).astype(int)                       # e.g. Thanksgiving Day
    f["holiday_eve"] = (f["days_to_holiday"] == 1).astype(int)              # last-minute stock-up day
    f["pre_holiday"] = f["days_to_holiday"].between(1, 4).astype(int)       # holiday run-up (descriptive)
    f["day_after_holiday"] = f["date"].isin(big + timedelta(1)).astype(int)  # Black Friday, Dec 26
    by_date = cal.groupby("date")["holiday"].agg(", ".join)
    f["holiday_name"] = f["date"].map(by_date).fillna("")
    return f


def in_windows(d: pd.Series) -> pd.Series:
    return d.dt.month.isin(MONTHS) & ((d.dt.days_in_month - d.dt.day) < WINDOW_DAYS)


# --------------------------------------------------------------------------- 2. data
def load_daily(clean: Path):
    t = pd.read_csv(clean / "transactions.csv", parse_dates=["PURCHASE_DATE"])
    p = pd.read_csv(clean / "products.csv")
    t = t.merge(p[["PRODUCT_NUM", "COMMODITY"]], on="PRODUCT_NUM", how="left")
    daily = (t.groupby("PURCHASE_DATE")
               .agg(sales=("SPEND", "sum"), trips=("BASKET_NUM", "nunique"))
               .reset_index().rename(columns={"PURCHASE_DATE": "date"}))
    cat_daily = (t.groupby(["PURCHASE_DATE", "COMMODITY"])["SPEND"].sum()
                   .unstack(fill_value=0).rename_axis("date").reset_index())
    return daily, cat_daily


def model_frame(dates: pd.Series, cal: pd.DataFrame) -> pd.DataFrame:
    f = holiday_features(dates, cal)
    f["year"] = f["date"].dt.year
    f["window"] = f["date"].dt.strftime("%Y-%m")
    f["dow"] = f["date"].dt.day_name()
    return f


DOW = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
# Model features from the calendar. Chosen by comparing a few definitions with
# leave-one-window-out error: a 1-4 day "run-up" flag and a "day after" flag did not
# help; the eve and the holiday itself did. (See README for the comparison.)
HOLIDAY_COLS = ["holiday_eve", "is_holiday"]
ANY_HOLIDAY = ["is_holiday", "pre_holiday", "day_after_holiday"]   # for describing effects


def design(f: pd.DataFrame, with_holidays: bool, base_year: int) -> pd.DataFrame:
    X = pd.get_dummies(pd.Categorical(f["dow"], categories=DOW), drop_first=True).astype(float)
    X.index = f.index
    X["year_trend"] = f["year"] - base_year
    if with_holidays:
        X[HOLIDAY_COLS] = f[HOLIDAY_COLS].astype(float)
    return X


def fit(X, y):
    return Ridge(alpha=0.5).fit(X, y)    # light regularization: only ~68 training days


# --------------------------------------------------------------------------- 3. evaluation
def leave_one_window_out(f, y, with_holidays, base_year):
    """Hold out each 7-day window in turn, train on the other nine, predict it."""
    pred = pd.Series(index=f.index, dtype=float)
    for w in f["window"].unique():
        test = f["window"] == w
        Xtr = design(f[~test], with_holidays, base_year)
        Xte = design(f[test], with_holidays, base_year)
        pred[test] = fit(Xtr, y[~test]).predict(Xte)
    return pred


def mape(a, p):
    return float(np.mean(np.abs((a - p) / a)) * 100)


# --------------------------------------------------------------------------- charts
def chart_daily(f, y, pred_base, pred_hol, out):
    windows = sorted(f["window"].unique())
    years = sorted({w[:4] for w in windows})
    fig, axes = plt.subplots(len(years), 5, figsize=(12, 5.2), sharey=True)
    for r, yr in enumerate(years):
        for c, m in enumerate(MONTHS):
            ax = axes[r][c]
            w = f"{yr}-{m:02d}"
            idx = f.index[f["window"] == w]
            if len(idx) == 0:
                ax.set_visible(False); continue
            d = f.loc[idx, "date"]
            for i in idx:
                if f.at[i, "is_holiday"] or f.at[i, "holiday_eve"]:
                    ax.axvspan(f.at[i, "date"] - timedelta(hours=12), f.at[i, "date"] + timedelta(hours=12),
                               color="#efefef", zorder=0, lw=0)
                if f.at[i, "holiday_name"]:
                    n_lab = sum(1 for j in idx if j < i and f.at[j, "holiday_name"])
                    ax.text(f.at[i, "date"], 8.6 - 0.55 * n_lab, f.at[i, "holiday_name"],
                            ha="center", va="top", fontsize=6.5, color=TEXT2)
            ax.plot(d, y[idx] / 1000, color=BLUE, lw=2, marker="o", ms=3.5, label="Actual")
            ax.plot(d, pred_base[idx] / 1000, color=GRAY, lw=1.5, ls=":", label="Forecast without holidays")
            ax.plot(d, pred_hol[idx] / 1000, color=ORANGE, lw=1.5, ls="--", label="Forecast with holidays")
            ax.set_title(pd.Timestamp(w + "-01").strftime("%b %Y"), fontsize=9, color=TEXT, loc="left")
            ax.set_xticks(list(d)); ax.set_xticklabels([x.strftime("%a\n%-d") for x in d], fontsize=6.5)
            ax.set_ylim(0, 8.8)
            if c == 0:
                ax.set_ylabel("Daily sales ($k)")
    axes[0][0].legend(loc="lower left", fontsize=7, frameon=False)
    fig.suptitle("Daily sales vs. forecasts (each window predicted by a model that never saw it; shaded = holiday or its eve)",
                 x=0.01, ha="left", fontsize=11, color=TEXT)
    fig.tight_layout()
    fig.savefig(out / "daily_actual_vs_forecast.png"); plt.close(fig)


def chart_accuracy(results, out):
    fig, ax = plt.subplots(figsize=(6, 2.6))
    labels = list(results["model"])
    ax.barh(labels, results["MAPE_%"], color=[GRAY, BLUE][:len(labels)], height=0.5)
    for i, v in enumerate(results["MAPE_%"]):
        ax.text(v + 0.3, i, f"{v:.1f}%", va="center", color=TEXT)
    ax.set_xlabel("Average forecast error (MAPE, lower is better)")
    ax.invert_yaxis(); ax.grid(axis="y", visible=False)
    ax.set_title("Adding holiday data to the forecast", loc="left", color=TEXT, fontsize=10)
    fig.tight_layout(); fig.savefig(out / "forecast_accuracy.png"); plt.close(fig)


def chart_category_lift(lift, out):
    top = lift.head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.barh(top.index.str.title(), top["lift_%"], color=BLUE, height=0.6)
    for i, (v, s) in enumerate(zip(top["lift_%"], top["stock_up_daily_sales"])):
        ax.text(v + 2, i, f"+{v:.0f}%", va="center", color=TEXT, fontsize=8)
    ax.set_xlabel("Sales in the 4 days before a major holiday vs. normal days of the same weekday")
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"+{v:.0f}%"))
    ax.set_xlim(0, top["lift_%"].max() * 1.15)
    ax.grid(axis="y", visible=False)
    ax.set_title("Categories that rise before major holidays (+% vs. normal)", loc="left", color=TEXT, fontsize=10)
    fig.tight_layout(); fig.savefig(out / "holiday_category_lift.png"); plt.close(fig)


def chart_forecast_2020(fc, out):
    fig, ax = plt.subplots(figsize=(10, 3))
    x = np.arange(len(fc))
    ax.bar(x, fc["forecast_sales"] / 1000, color=[ORANGE if h else BLUE for h in
           (fc["is_holiday"] | fc["holiday_eve"])], width=0.7)
    ax.set_xticks(x)
    ax.set_xticklabels([d.strftime("%b %-d") for d in fc["date"]], rotation=90, fontsize=6.5)
    for i, n in enumerate(fc["holiday_name"]):
        if n:
            ax.text(i, fc["forecast_sales"].iloc[i] / 1000 + 0.15, n, rotation=90, ha="center",
                    va="bottom", fontsize=6.5, color=TEXT2)
    ax.set_ylabel("Forecast sales ($k)"); ax.grid(axis="x", visible=False)
    ax.set_ylim(0, fc["forecast_sales"].max() / 1000 * 1.55)
    ax.set_title("2020 forecast for the five windows (orange = holiday-affected day)",
                 loc="left", color=TEXT, fontsize=10)
    fig.tight_layout(); fig.savefig(out / "forecast_2020.png"); plt.close(fig)


# --------------------------------------------------------------------------- main
def main(clean: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    cal = build_holiday_calendar([2018, 2019, 2020, 2021])  # 2021 for New Year's Day 2021
    cal.to_csv(out / "us_holidays_2018_2021.csv", index=False)

    daily, cat_daily = load_daily(clean)
    f = model_frame(daily["date"], cal)
    y = daily["sales"].values
    y = pd.Series(y, index=f.index)
    base_year = int(f["year"].min())

    # --- How holidays affect demand
    f["sales"] = y
    dow_mean = f[(f[ANY_HOLIDAY].sum(axis=1) == 0)].groupby("dow")["sales"].mean()
    f["vs_normal_%"] = (f["sales"] / f["dow"].map(dow_mean) - 1) * 100
    effects = (f.assign(day_type=np.select(
                    [f["is_holiday"] == 1, f["holiday_eve"] == 1, f["pre_holiday"] == 1,
                     f["day_after_holiday"] == 1],
                    ["Holiday itself", "Eve (1 day before)", "2-4 days before", "Day after"], "Normal day"))
               .groupby("day_type").agg(days=("sales", "size"), avg_sales=("sales", "mean"),
                                        avg_vs_same_weekday_pct=("vs_normal_%", "mean")).round(1))
    effects.to_csv(out / "holiday_effects.csv")

    # Category lift on stock-up (pre-holiday) days, controlling for weekday
    cd = cat_daily.set_index("date")
    feats = f.set_index("date")
    normal = feats.index[feats[ANY_HOLIDAY].sum(axis=1) == 0]
    stock = feats.index[feats["pre_holiday"] == 1]
    rows = []
    for cat in cd.columns:
        base = cd.loc[normal, cat].groupby(feats.loc[normal, "dow"]).mean()
        expected = feats.loc[stock, "dow"].map(base).sum()
        actual = cd.loc[stock, cat].sum()
        if expected > 0 and cd[cat].sum() > 1500:          # skip tiny categories
            rows.append((cat, actual / len(stock), expected / len(stock), (actual / expected - 1) * 100))
    lift = (pd.DataFrame(rows, columns=["commodity", "stock_up_daily_sales", "expected_daily_sales", "lift_%"])
              .set_index("commodity").sort_values("lift_%", ascending=False).round(1))
    lift.to_csv(out / "holiday_category_lift.csv")

    # --- Forecast accuracy with and without holiday data
    pred_base = leave_one_window_out(f, y, False, base_year)
    pred_hol = leave_one_window_out(f, y, True, base_year)
    results = pd.DataFrame({
        "model": ["Weekday + trend (no external data)", "Weekday + trend + holidays"],
        "MAE_$": [mean_absolute_error(y, pred_base), mean_absolute_error(y, pred_hol)],
        "MAPE_%": [mape(y, pred_base), mape(y, pred_hol)],
    }).round(1)
    hol_days = (f["days_to_holiday"] <= 2) | (f["day_after_holiday"] == 1)   # days around holidays
    results["MAPE_on_holiday_days_%"] = [mape(y[hol_days], pred_base[hol_days]),
                                         mape(y[hol_days], pred_hol[hol_days])]
    results = results.round(1)
    results.to_csv(out / "forecast_accuracy.csv", index=False)

    # Final model on all data; coefficients show each factor's effect in $/day
    X = design(f, True, base_year)
    model = fit(X, y)
    coefs = pd.Series(model.coef_, index=X.columns).round(0)
    coefs["intercept (Monday, 2018)"] = round(model.intercept_)
    coefs.to_csv(out / "model_coefficients.csv", header=["dollars_per_day"])

    # --- 2020 forecast for the five windows
    days_2020 = pd.Series(pd.date_range("2020-08-01", "2020-12-31"))
    days_2020 = days_2020[in_windows(days_2020)]
    # Stores were closed on Christmas Day (no sales on Dec 25 in 2018 or 2019)
    days_2020 = days_2020[~((days_2020.dt.month == 12) & (days_2020.dt.day == 25))]
    f20 = model_frame(days_2020.reset_index(drop=True), cal)
    fc = f20[["date", "dow", "holiday_name"] + HOLIDAY_COLS].copy()
    fc["forecast_sales"] = model.predict(design(f20, True, base_year)).round(0)
    fc.to_csv(out / "forecast_2020.csv", index=False)

    # --- charts
    chart_daily(f, y, pred_base, pred_hol, out)
    chart_accuracy(results, out)
    chart_category_lift(lift, out)
    chart_forecast_2020(fc, out)

    pd.set_option("display.width", 160)
    print("Holiday effects on daily sales:\n", effects, "\n")
    print("Top categories on stock-up days:\n", lift.head(10), "\n")
    print("Forecast accuracy (leave-one-window-out):\n", results.to_string(index=False), "\n")
    print("Model coefficients ($/day):\n", coefs.to_string(), "\n")
    print("2020 forecast by window ($):\n",
          fc.groupby(fc["date"].dt.strftime("%b"), sort=False)["forecast_sales"].sum().to_string())
    print(f"\nSaved tables and charts to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
