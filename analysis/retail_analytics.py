"""
Reproducible CLV, basket, and disengagement-risk analyses for the retail project.

Usage:
    python -m analysis.retail_analytics

The analyses enforce the project's last-seven-days-of-August-through-December
scope even when given a wider transaction file.
"""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import (
    StratifiedKFold,
    cross_val_predict,
    train_test_split,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

PROJECT_MONTHS = tuple(range(8, 13))
HISTORY_YEAR = 2018
TARGET_YEAR = 2019
DEMOGRAPHIC_COLUMNS = (
    "LOYALTY_FLAG",
    "AGE_RANGE",
    "MARITAL_STATUS",
    "INCOME_RANGE",
    "HOMEOWNER_DESC",
    "HSHD_COMPOSITION",
    "HSHD_SIZE",
    "CHILDREN",
)

MODEL_OVERVIEW = (
    "Linear Regression estimates a continuous outcome from a weighted sum of "
    "features; its coefficients are straightforward to interpret, but it "
    "assumes mostly linear relationships. Random Forest averages many "
    "decision trees, capturing nonlinear patterns and feature interactions "
    "with less sensitivity to individual trees. Gradient Boosting builds "
    "trees sequentially, each correcting earlier errors; it can be accurate "
    "but needs careful tuning to avoid overfitting."
)
BLUE, ORANGE, RED, GRAY = "#257de0", "#f47230", "#ec4647", "#9c9c9c"
TEXT, TEXT2, GRID = "#191919", "#666666", "#ececea"


def _require_columns(data: pd.DataFrame, required: tuple[str, ...], name: str):
    missing = sorted(set(required) - set(data.columns))
    if missing:
        raise ValueError(f"{name} is missing required columns: {', '.join(missing)}")


def _prepare_transactions(
    transactions: pd.DataFrame,
    required: tuple[str, ...],
) -> pd.DataFrame:
    """Validate transaction columns and apply the assignment's date window."""
    _require_columns(transactions, required, "transactions")
    data = transactions.copy()
    data["PURCHASE_DATE"] = pd.to_datetime(data["PURCHASE_DATE"], errors="raise")
    data["HSHD_NUM"] = pd.to_numeric(data["HSHD_NUM"], errors="raise").astype(int)
    if "BASKET_NUM" in data.columns:
        data["BASKET_NUM"] = pd.to_numeric(data["BASKET_NUM"], errors="raise").astype(int)
    if "PRODUCT_NUM" in data.columns:
        data["PRODUCT_NUM"] = pd.to_numeric(data["PRODUCT_NUM"], errors="raise").astype(int)
    if "SPEND" in data.columns:
        data["SPEND"] = pd.to_numeric(data["SPEND"], errors="raise")
    if "UNITS" in data.columns:
        data["UNITS"] = pd.to_numeric(data["UNITS"], errors="raise")

    days_left = data["PURCHASE_DATE"].dt.days_in_month - data["PURCHASE_DATE"].dt.day
    in_scope = data["PURCHASE_DATE"].dt.month.isin(PROJECT_MONTHS) & (days_left < 7)
    return data.loc[in_scope].copy()


def _unique_households(households: pd.DataFrame) -> pd.DataFrame:
    _require_columns(households, ("HSHD_NUM",), "households")
    data = households.copy()
    data["HSHD_NUM"] = pd.to_numeric(data["HSHD_NUM"], errors="raise").astype(int)
    if data["HSHD_NUM"].duplicated().any():
        raise ValueError("households must contain at most one row per HSHD_NUM")
    return data


def analyze_basket(
    transactions: pd.DataFrame,
    products: pd.DataFrame,
    min_pair_count: int = 25,
) -> pd.DataFrame:
    """Return commodity pairs with support, directional confidence, and lift."""
    if min_pair_count < 1:
        raise ValueError("min_pair_count must be at least 1")
    data = _prepare_transactions(
        transactions,
        ("HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE", "PRODUCT_NUM", "SPEND", "UNITS"),
    )
    _require_columns(products, ("PRODUCT_NUM", "COMMODITY"), "products")
    product_data = products[["PRODUCT_NUM", "COMMODITY"]].copy()
    product_data["PRODUCT_NUM"] = pd.to_numeric(
        product_data["PRODUCT_NUM"], errors="raise"
    ).astype(int)
    if product_data["PRODUCT_NUM"].duplicated().any():
        raise ValueError("products must contain at most one row per PRODUCT_NUM")

    data = data.loc[(data["UNITS"] > 0) & (data["SPEND"] > 0)]
    data = data.merge(product_data, on="PRODUCT_NUM", how="inner", validate="many_to_one")
    data["COMMODITY"] = data["COMMODITY"].astype("string").str.strip()
    data = data.loc[data["COMMODITY"].notna() & data["COMMODITY"].ne("")]
    basket_columns = ["HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE"]
    baskets = data.groupby(basket_columns, sort=False)["COMMODITY"].agg(
        lambda values: sorted(set(values))
    )
    basket_count = len(baskets)
    columns = [
        "commodity_a",
        "commodity_b",
        "pair_baskets",
        "basket_count",
        "support",
        "confidence_a_to_b",
        "confidence_b_to_a",
        "lift",
    ]
    if basket_count == 0:
        return pd.DataFrame(columns=columns)

    item_counts: Counter = Counter()
    pair_counts: Counter = Counter()
    for items in baskets:
        item_counts.update(items)
        pair_counts.update(combinations(items, 2))

    rules = []
    for (commodity_a, commodity_b), count in pair_counts.items():
        if count < min_pair_count:
            continue
        confidence_a_to_b = count / item_counts[commodity_a]
        confidence_b_to_a = count / item_counts[commodity_b]
        support = count / basket_count
        rules.append({
            "commodity_a": commodity_a,
            "commodity_b": commodity_b,
            "pair_baskets": count,
            "basket_count": basket_count,
            "support": support,
            "confidence_a_to_b": confidence_a_to_b,
            "confidence_b_to_a": confidence_b_to_a,
            "lift": confidence_a_to_b / (item_counts[commodity_b] / basket_count),
        })
    if not rules:
        return pd.DataFrame(columns=columns)
    return pd.DataFrame(rules, columns=columns).sort_values(
        ["lift", "pair_baskets", "support"],
        ascending=[False, False, False],
        ignore_index=True,
    )


def analyze_churn(
    transactions: pd.DataFrame,
    households: pd.DataFrame,
    test_size: float = 0.2,
    random_state: int = 42,
) -> dict:
    """Classify 2018-active households with no purchases in the sampled 2019 windows."""
    data = _prepare_transactions(
        transactions,
        (
            "HSHD_NUM",
            "BASKET_NUM",
            "PURCHASE_DATE",
            "PRODUCT_NUM",
            "SPEND",
            "UNITS",
        ),
    )
    data["year"] = data["PURCHASE_DATE"].dt.year
    data = data.loc[data["year"].isin((HISTORY_YEAR, TARGET_YEAR))].copy()
    if not (data["year"] == HISTORY_YEAR).any() or not (data["year"] == TARGET_YEAR).any():
        raise ValueError("churn classification requires filtered transactions from both 2018 and 2019")
    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1")

    household_data = _unique_households(households)
    history = data.loc[data["year"] == HISTORY_YEAR].copy()
    history["sample_window"] = history["PURCHASE_DATE"].dt.to_period("M")
    basket_counts = history.drop_duplicates(
        ["HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE"]
    ).groupby("HSHD_NUM").size().rename("shopping_trips_2018")
    behavioral = history.groupby("HSHD_NUM").agg(
        net_spend_2018=("SPEND", "sum"),
        units_2018=("UNITS", "sum"),
        active_windows_2018=("sample_window", "nunique"),
        distinct_products_2018=("PRODUCT_NUM", "nunique"),
    ).join(basket_counts).reset_index()

    cohort = household_data.loc[
        household_data["HSHD_NUM"].isin(history["HSHD_NUM"].unique())
    ].merge(behavioral, on="HSHD_NUM", how="inner", validate="one_to_one")
    active_2019 = set(data.loc[data["year"] == TARGET_YEAR, "HSHD_NUM"])
    cohort["no_2019_sampled_purchases"] = (
        ~cohort["HSHD_NUM"].isin(active_2019)
    ).astype(int)

    behavioral_columns = [
        "net_spend_2018",
        "units_2018",
        "active_windows_2018",
        "distinct_products_2018",
        "shopping_trips_2018",
    ]
    demographic_columns = [
        column for column in DEMOGRAPHIC_COLUMNS if column in cohort.columns
    ]
    for column in demographic_columns:
        cohort[column] = cohort[column].fillna("Unknown").astype(str)
    feature_columns = demographic_columns + behavioral_columns
    X = cohort[feature_columns]
    y = cohort["no_2019_sampled_purchases"]
    class_counts = y.value_counts()
    if len(class_counts) < 2 or int(class_counts.min()) < 2:
        raise ValueError("churn classification requires at least two households in each class")

    train_indices, test_indices = train_test_split(
        np.arange(len(cohort)),
        test_size=test_size,
        random_state=random_state,
        stratify=y,
    )
    if y.iloc[test_indices].nunique() < 2:
        raise ValueError("churn holdout must contain both classes; adjust test_size")
    X_train, X_test = X.iloc[train_indices], X.iloc[test_indices]
    y_train, y_test = y.iloc[train_indices], y.iloc[test_indices]

    preprocess = ColumnTransformer(
        transformers=[
            ("demographics", OneHotEncoder(handle_unknown="ignore"), demographic_columns),
            ("behavior", StandardScaler(), behavioral_columns),
        ]
    )
    model = Pipeline([
        ("preprocess", preprocess),
        ("classifier", LogisticRegression(
            class_weight="balanced",
            C=0.5,
            max_iter=2000,
        )),
    ])
    model.fit(X_train, y_train)
    holdout_probabilities = model.predict_proba(X_test)[:, 1]
    holdout_predictions = (holdout_probabilities >= 0.5).astype(int)

    baseline = DummyClassifier(strategy="most_frequent")
    baseline.fit(np.zeros((len(y_train), 1)), y_train)
    baseline_predictions = baseline.predict(np.zeros((len(y_test), 1)))
    baseline_probabilities = baseline.predict_proba(np.zeros((len(y_test), 1)))[:, 1]

    def metric_row(
        name: str,
        predictions: np.ndarray,
        probabilities: np.ndarray,
    ) -> dict:
        return {
            "model": name,
            "accuracy": accuracy_score(y_test, predictions),
            "balanced_accuracy": balanced_accuracy_score(y_test, predictions),
            "precision": precision_score(y_test, predictions, zero_division=0),
            "recall": recall_score(y_test, predictions, zero_division=0),
            "f1": f1_score(y_test, predictions, zero_division=0),
            "average_precision": average_precision_score(y_test, probabilities),
        }

    metrics = pd.DataFrame([
        metric_row("Logistic Regression", holdout_predictions, holdout_probabilities),
        metric_row("Most-frequent baseline", baseline_predictions, baseline_probabilities),
    ])
    matrix = confusion_matrix(y_test, holdout_predictions, labels=[0, 1])
    confusion = pd.DataFrame(
        matrix,
        index=["Actual sampled purchases", "Actual no sampled purchases"],
        columns=["Predicted sampled purchases", "Predicted no sampled purchases"],
    )
    holdout = pd.DataFrame({
        "HSHD_NUM": cohort.iloc[test_indices]["HSHD_NUM"].to_numpy(),
        "actual_no_2019_sampled_purchases": y_test.to_numpy(),
        "predicted_no_2019_sampled_purchases": holdout_predictions,
        "predicted_probability": holdout_probabilities,
    })

    folds = min(5, int(class_counts.min()))
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=random_state)
    out_of_fold_probabilities = cross_val_predict(
        clone(model),
        X,
        y,
        cv=cv,
        method="predict_proba",
    )[:, 1]
    risk = pd.DataFrame({
        "HSHD_NUM": cohort["HSHD_NUM"],
        "observed_no_2019_sampled_purchases": y,
        "predicted_probability": out_of_fold_probabilities,
        "predicted_no_2019_sampled_purchases": (
            out_of_fold_probabilities >= 0.5
        ).astype(int),
        "net_spend_2018": cohort["net_spend_2018"],
        "shopping_trips_2018": cohort["shopping_trips_2018"],
        "active_windows_2018": cohort["active_windows_2018"],
    })
    risk["risk_level"] = np.where(
        risk["predicted_no_2019_sampled_purchases"].eq(1),
        "Predicted inactive",
        "Not predicted inactive",
    )
    risk = risk.sort_values(
        ["predicted_probability", "HSHD_NUM"],
        ascending=[False, True],
        ignore_index=True,
    )

    return {
        "metrics": metrics,
        "confusion_matrix": confusion,
        "holdout_predictions": holdout,
        "risk": risk,
        "eligible_households": len(cohort),
        "positive_households": int(y.sum()),
        "negative_households": int(len(y) - y.sum()),
        "training_households": len(train_indices),
        "testing_households": len(test_indices),
        "training_positive": int(y_train.sum()),
        "testing_positive": int(y_test.sum()),
        "cv_folds": folds,
        "threshold": 0.5,
    }


def analyze_clv(
    transactions: pd.DataFrame,
    households: pd.DataFrame,
    products: pd.DataFrame,
    test_size: float = 0.2,
    random_state: int = 42,
) -> dict:
    """Predict 2019 filtered-window net spend from 2018 behavior and demographics."""
    data = _prepare_transactions(
        transactions,
        ("HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE", "PRODUCT_NUM", "SPEND", "UNITS"),
    )
    data["year"] = data["PURCHASE_DATE"].dt.year
    data = data.loc[data["year"].isin((HISTORY_YEAR, TARGET_YEAR))].copy()
    if not (data["year"] == HISTORY_YEAR).any() or not (data["year"] == TARGET_YEAR).any():
        raise ValueError("CLV proxy analysis requires filtered transactions from both 2018 and 2019")

    household_data = _unique_households(households)
    product_data = products[["PRODUCT_NUM", "COMMODITY"]].copy()
    product_data["PRODUCT_NUM"] = pd.to_numeric(
        product_data["PRODUCT_NUM"], errors="raise"
    ).astype(int)
    if product_data["PRODUCT_NUM"].duplicated().any():
        raise ValueError("products must contain at most one row per PRODUCT_NUM")

    history = data.loc[data["year"] == HISTORY_YEAR].merge(
        product_data, on="PRODUCT_NUM", how="left", validate="many_to_one"
    )
    basket_counts = history.drop_duplicates(
        ["HSHD_NUM", "BASKET_NUM", "PURCHASE_DATE"]
    ).groupby("HSHD_NUM").size().rename("shopping_trips_2018")
    features = history.groupby("HSHD_NUM").agg(
        spend_2018=("SPEND", "sum"),
        units_2018=("UNITS", "sum"),
        distinct_products_2018=("PRODUCT_NUM", "nunique"),
        distinct_commodities_2018=("COMMODITY", "nunique"),
    ).join(basket_counts).reset_index()
    target = (
        data.loc[data["year"] == TARGET_YEAR]
        .groupby("HSHD_NUM")["SPEND"]
        .sum()
        .rename("net_spend_2019")
        .reset_index()
    )

    dataset = household_data.merge(features, on="HSHD_NUM", how="left").merge(
        target, on="HSHD_NUM", how="left"
    )
    behavioral_columns = [
        "spend_2018",
        "units_2018",
        "distinct_products_2018",
        "distinct_commodities_2018",
        "shopping_trips_2018",
    ]
    dataset[behavioral_columns] = dataset[behavioral_columns].fillna(0)
    dataset["net_spend_2019"] = dataset["net_spend_2019"].fillna(0)
    demographic_columns = [
        column for column in DEMOGRAPHIC_COLUMNS if column in dataset.columns
    ]
    for column in demographic_columns:
        dataset[column] = dataset[column].fillna("Unknown").astype(str)
    feature_columns = demographic_columns + behavioral_columns
    if len(dataset) < 5:
        raise ValueError("CLV proxy analysis requires at least five household records")
    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1")

    X = dataset[feature_columns]
    y = dataset["net_spend_2019"]
    train_indices, test_indices = train_test_split(
        np.arange(len(dataset)),
        test_size=test_size,
        random_state=random_state,
    )
    if len(train_indices) < 2 or len(test_indices) < 2:
        raise ValueError("CLV proxy evaluation requires at least two training and two holdout households")
    X_train, X_test = X.iloc[train_indices], X.iloc[test_indices]
    y_train, y_test = y.iloc[train_indices], y.iloc[test_indices]

    categorical_columns = [column for column in demographic_columns]
    numeric_columns = [column for column in behavioral_columns]
    preprocess = ColumnTransformer(
        transformers=[
            ("demographics", OneHotEncoder(handle_unknown="ignore"), categorical_columns),
            ("behavior", "passthrough", numeric_columns),
        ]
    )
    model = Pipeline([
        ("preprocess", preprocess),
        ("regressor", RandomForestRegressor(
            n_estimators=300,
            max_depth=4,
            min_samples_leaf=4,
            random_state=random_state,
            n_jobs=-1,
        )),
    ])
    model.fit(X_train, y_train)
    model_predictions = model.predict(X_test)
    baseline = DummyRegressor(strategy="mean")
    baseline.fit(np.zeros((len(y_train), 1)), y_train)
    baseline_predictions = baseline.predict(np.zeros((len(y_test), 1)))

    def metric_row(name: str, predictions: np.ndarray) -> dict:
        return {
            "model": name,
            "mae": mean_absolute_error(y_test, predictions),
            "rmse": np.sqrt(mean_squared_error(y_test, predictions)),
            "r2": r2_score(y_test, predictions),
        }

    metrics = pd.DataFrame([
        metric_row("Random Forest", model_predictions),
        metric_row("Mean baseline", baseline_predictions),
    ])
    predictions = pd.DataFrame({
        "HSHD_NUM": dataset.iloc[test_indices]["HSHD_NUM"].to_numpy(),
        "actual_net_spend_2019": y_test.to_numpy(),
        "predicted_net_spend_2019": model_predictions,
    })
    predictions["absolute_error"] = (
        predictions["actual_net_spend_2019"] - predictions["predicted_net_spend_2019"]
    ).abs()

    importance = permutation_importance(
        model,
        X_test,
        y_test,
        scoring="neg_mean_absolute_error",
        n_repeats=5,
        random_state=random_state,
        n_jobs=-1,
    )
    feature_importance = pd.DataFrame({
        "feature": feature_columns,
        "importance": importance.importances_mean,
        "importance_std": importance.importances_std,
    }).sort_values("importance", ascending=False, ignore_index=True)

    return {
        "metrics": metrics,
        "predictions": predictions.sort_values("HSHD_NUM", ignore_index=True),
        "feature_importance": feature_importance,
        "training_households": len(train_indices),
        "testing_households": len(test_indices),
        "eligible_households": len(dataset),
    }


def _markdown_table(data: pd.DataFrame, columns: list[str] | None = None) -> str:
    if data.empty:
        return "_No results met the analysis criteria._"
    if columns is not None:
        data = data[columns]
    headers = list(data.columns)
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in data.itertuples(index=False, name=None):
        values = [str(value) for value in row]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def _write_charts(
    output_dir: Path,
    clv: dict,
    basket_rules: pd.DataFrame,
    churn: dict,
) -> None:
    """Write report-ready charts for CLV, basket, and churn-classifier results."""
    chart_dir = output_dir / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)

    metrics = clv["metrics"].set_index("model").reindex(
        ["Random Forest", "Mean baseline"]
    )
    labels = ["Random forest", "Mean baseline"]
    colors = [BLUE, GRAY]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2))
    for ax, metric, title in zip(
        axes,
        ("mae", "rmse", "r2"),
        ("MAE (lower is better)", "RMSE (lower is better)", "R-squared (higher is better)"),
    ):
        values = metrics[metric].to_numpy(dtype=float)
        bars = ax.bar(labels, values, color=colors, width=0.6)
        ax.axhline(0, color=TEXT2, linewidth=0.7)
        span = max(max(values) - min(values), max(abs(values)), 1.0)
        for bar, value in zip(bars, values):
            offset = span * 0.035
            ax.text(
                bar.get_x() + bar.get_width() / 2,
                value + offset if value >= 0 else value - offset,
                f"${value:,.0f}" if metric != "r2" else f"{value:.3f}",
                ha="center",
                va="bottom" if value >= 0 else "top",
                fontsize=8,
                color=TEXT,
            )
        lower = min(0.0, float(values.min()) - span * 0.12)
        upper = max(0.0, float(values.max()) + span * 0.18)
        ax.set_ylim(lower, upper if upper > lower else lower + 1)
        ax.set_title(title, fontsize=9, color=TEXT)
        ax.tick_params(axis="x", labelsize=8, colors=TEXT2)
        ax.tick_params(axis="y", labelsize=8, colors=TEXT2)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(GRID)
        ax.spines["bottom"].set_color(GRID)
        ax.grid(axis="y", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle("2019 net-spend proxy: holdout model comparison", x=0.02, ha="left",
                 fontsize=11, color=TEXT)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(chart_dir / "clv_model_performance.png", dpi=180, bbox_inches="tight")
    plt.close(fig)

    if not basket_rules.empty:
        top_pairs = basket_rules.head(5).sort_values("lift", ascending=True)
        pair_labels = [
            f"{row.commodity_a} + {row.commodity_b}"
            for row in top_pairs.itertuples(index=False)
        ]
        fig, ax = plt.subplots(figsize=(7.2, 3.8))
        bars = ax.barh(pair_labels, top_pairs["lift"], color=BLUE, height=0.62)
        max_lift = float(top_pairs["lift"].max())
        for bar, row in zip(bars, top_pairs.itertuples(index=False)):
            ax.text(
                row.lift + max_lift * 0.025,
                bar.get_y() + bar.get_height() / 2,
                f"{row.lift:.2f} (n={row.pair_baskets})",
                va="center",
                fontsize=8,
                color=TEXT,
            )
        ax.axvline(1, color=ORANGE, linestyle="--", linewidth=1,
                   label="Lift = 1 (no association)")
        ax.set_xlim(0, max_lift * 1.35)
        ax.set_xlabel("Lift; pair count shown at bar end", color=TEXT2)
        ax.set_title("Top commodity pairs by lift", loc="left", fontsize=11, color=TEXT)
        ax.tick_params(axis="y", labelsize=8, colors=TEXT2)
        ax.tick_params(axis="x", labelsize=8, colors=TEXT2)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color(GRID)
        ax.spines["bottom"].set_color(GRID)
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=8, loc="lower right")
        fig.tight_layout()
        fig.savefig(chart_dir / "basket_pair_lift.png", dpi=180, bbox_inches="tight")
        plt.close(fig)

    top_risk = churn["risk"].head(10).sort_values(
        "predicted_probability", ascending=True
    )
    labels = [f"HSHD {household}" for household in top_risk["HSHD_NUM"]]
    colors = [
        RED if inactive else BLUE
        for inactive in top_risk["observed_no_2019_sampled_purchases"]
    ]
    fig, ax = plt.subplots(figsize=(8, 4.9))
    bars = ax.barh(
        labels,
        top_risk["predicted_probability"],
        color=colors,
        height=0.65,
    )
    for bar, score in zip(bars, top_risk["predicted_probability"]):
        ax.text(
            score + 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{score:.2f}",
            va="center",
            fontsize=8,
            color=TEXT,
        )
    ax.axvline(0.5, color=ORANGE, linestyle="--", linewidth=1)
    ax.set_xlim(0, 1.12)
    ax.set_xlabel("Out-of-fold classifier score (not calibrated)", color=TEXT2)
    ax.set_title("Households with highest sampled-inactivity scores",
                 loc="left", fontsize=11, color=TEXT)
    ax.tick_params(axis="y", labelsize=8, colors=TEXT2)
    ax.tick_params(axis="x", labelsize=8, colors=TEXT2)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    fig.legend(
        handles=[
            Patch(facecolor=RED, label="No sampled 2019 purchases"),
            Patch(facecolor=BLUE, label="At least one sampled 2019 purchase"),
            Line2D([0], [0], color=ORANGE, linestyle="--", label="0.50 threshold"),
        ],
        loc="lower center",
        bbox_to_anchor=(0.5, 0.01),
        ncol=3,
        frameon=False,
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.11, 1, 1))
    fig.savefig(chart_dir / "churn_top_households.png", dpi=180, bbox_inches="tight")
    plt.close(fig)


def _write_summary(
    path: Path,
    clv: dict,
    basket_rules: pd.DataFrame,
    churn: dict,
) -> None:
    metrics = clv["metrics"].copy()
    metrics[["mae", "rmse", "r2"]] = metrics[["mae", "rmse", "r2"]].round(3)
    top_baskets = basket_rules.head(10).copy()
    if basket_rules.empty:
        basket_findings = "_No pairs met the minimum basket count._"
    else:
        strongest = basket_rules.iloc[0]
        most_frequent = basket_rules.sort_values(
            "pair_baskets", ascending=False
        ).iloc[0]
        basket_findings = (
            f"The highest-lift pair meeting the count threshold is "
            f"**{strongest['commodity_a']} + {strongest['commodity_b']}** "
            f"(lift {strongest['lift']:.2f}, {int(strongest['pair_baskets'])} baskets). "
            f"The most frequent pair is **{most_frequent['commodity_a']} + "
            f"{most_frequent['commodity_b']}** "
            f"({int(most_frequent['pair_baskets'])} baskets). Consider testing "
            f"co-placement or a recommendation for the high-lift pair; make the "
            f"frequent pair easy to find together, and measure results against a control."
        )
    if not top_baskets.empty:
        for column in ("support", "confidence_a_to_b", "confidence_b_to_a", "lift"):
            top_baskets[column] = top_baskets[column].map(lambda value: f"{value:.3f}")
    churn_metrics = churn["metrics"].copy()
    metric_columns = [column for column in churn_metrics.columns if column != "model"]
    churn_metrics[metric_columns] = churn_metrics[metric_columns].round(3)
    risk = churn["risk"]
    risk_counts = risk["risk_level"].value_counts()
    risk_preview = risk.head(10).copy()
    risk_preview["predicted_probability"] = risk_preview[
        "predicted_probability"
    ].map(lambda value: f"{value:.3f}")
    risk_preview["net_spend_2018"] = risk_preview["net_spend_2018"].map(
        lambda value: f"{value:.2f}"
    )
    confusion = churn["confusion_matrix"].rename_axis("Actual").reset_index()
    random_forest_mae = clv["metrics"].loc[
        clv["metrics"]["model"] == "Random Forest", "mae"
    ].iloc[0]
    baseline_mae = clv["metrics"].loc[
        clv["metrics"]["model"] == "Mean baseline", "mae"
    ].iloc[0]
    if random_forest_mae < baseline_mae:
        model_comparison = (
            f"On this holdout, Random Forest MAE was {random_forest_mae:.2f}, "
            f"versus {baseline_mae:.2f} for the mean baseline."
        )
    else:
        model_comparison = (
            f"On this holdout, Random Forest MAE was {random_forest_mae:.2f}, "
            f"which did not beat the mean baseline ({baseline_mae:.2f})."
        )
    summary = f"""# CLV, basket, and disengagement-risk analysis

All analysis uses the last seven days of August through December, as required. The cleaned sample contains 2018 and 2019 windows; reported revenue is net spend (returns remain negative).

## Requirement 1: Model overview and CLV proxy

{MODEL_OVERVIEW}

**Selected model: Random Forest Regression.** It can model nonlinear relationships between household characteristics and prior shopping patterns without requiring feature scaling. Tree depth and leaf size are constrained for this small household sample, and performance is compared with a mean-prediction baseline.

**Target limitation:** The available data does not observe customers' true lifetime revenue. The model predicts 2019 filtered-window net spend from 2018 filtered-window behavior and demographics; treat this as a one-year observed-value proxy, not a lifetime forecast. The holdout is a reproducible random 20% of households, and MAE/RMSE are in spend units.

Eligible households: {clv["eligible_households"]}; training: {clv["training_households"]}; holdout: {clv["testing_households"]}.

{model_comparison}

{_markdown_table(metrics)}

![CLV proxy holdout performance](charts/clv_model_performance.png)

### Most influential holdout features

{_markdown_table(clv["feature_importance"].head(8).round(3))}

## Requirement 7: Basket analysis

Pairs are measured at the commodity level. A basket is keyed by household, basket number, and purchase date. Rows with non-positive spend or units are excluded to avoid treating returns/zero-unit rows as purchases. Support uses all eligible baskets; the results CSV includes pair counts, directional confidence, and lift. The default minimum is 25 baskets per pair, reducing emphasis on rare coincidences.

{basket_findings}

{_markdown_table(top_baskets)}

![Top commodity pairs by lift](charts/basket_pair_lift.png)

Use high-count, high-lift pairs as candidates for adjacent placement, bundles, or recommendations; validate these opportunities with the retailer before launch.

## Requirement 8: Churn classification

We trained a class-weighted Logistic Regression classifier to predict whether a household with observed 2018 purchases had **no purchases in any of the five sampled 2019 windows**. Inputs are limited to 2018 household demographics and shopping behavior. The cohort contains {churn["eligible_households"]} households: {churn["positive_households"]} meet the inactivity label and {churn["negative_households"]} have at least one sampled 2019 purchase. This class imbalance makes accuracy alone misleading.

The model was evaluated on a stratified holdout of {churn["testing_households"]} households, including {churn["testing_positive"]} positive examples; the training sample contains {churn["training_households"]} households and {churn["training_positive"]} positives. Precision, recall, F1, balanced accuracy, and average precision are reported alongside a most-frequent-class baseline. Household risk scores in the CSV are {churn["cv_folds"]}-fold out-of-fold model scores, not calibrated probabilities; scores of 0.5 or greater are classified as predicted inactivity.

{_markdown_table(churn_metrics)}

### Holdout confusion matrix

{_markdown_table(confusion)}

![Top households by out-of-fold sampled-inactivity score](charts/churn_top_households.png)

The highest out-of-fold scores are shown below.

{_markdown_table(risk_preview, [
    "HSHD_NUM",
    "observed_no_2019_sampled_purchases",
    "predicted_no_2019_sampled_purchases",
    "predicted_probability",
    "net_spend_2018",
    "active_windows_2018",
])}

This is a classifier for **inactivity in the sampled 2019 windows**, not confirmed real-world churn. The sample has only {churn["positive_households"]} positive examples, so model results and individual scores are uncertain. Treat flagged households as candidates for follow-up, and validate any retention offer with a controlled test.
"""
    path.write_text(summary, encoding="utf-8")


def run_analysis(data_dir: Path, output_dir: Path) -> dict:
    """Load cleaned CSVs, write analysis tables and a report-ready summary."""
    households = pd.read_csv(data_dir / "households.csv")
    products = pd.read_csv(data_dir / "products.csv")
    transactions = pd.read_csv(data_dir / "transactions.csv")

    clv = analyze_clv(transactions, households, products)
    basket_rules = analyze_basket(transactions, products)
    churn = analyze_churn(transactions, households)
    output_dir.mkdir(parents=True, exist_ok=True)

    clv["metrics"].to_csv(output_dir / "clv_metrics.csv", index=False)
    clv["predictions"].to_csv(output_dir / "clv_holdout_predictions.csv", index=False)
    clv["feature_importance"].to_csv(output_dir / "clv_feature_importance.csv", index=False)
    basket_rules.to_csv(output_dir / "basket_rules.csv", index=False)
    churn["metrics"].to_csv(output_dir / "churn_classifier_metrics.csv", index=False)
    churn["confusion_matrix"].to_csv(output_dir / "churn_confusion_matrix.csv")
    churn["holdout_predictions"].to_csv(
        output_dir / "churn_holdout_predictions.csv", index=False
    )
    churn["risk"].to_csv(output_dir / "churn_risk.csv", index=False)
    _write_charts(output_dir, clv, basket_rules, churn)
    _write_summary(output_dir / "analytics_summary.md", clv, basket_rules, churn)
    return {"clv": clv, "basket_rules": basket_rules, "churn": churn}


def main():
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=project_root / "data" / "clean")
    parser.add_argument("--output-dir", type=Path, default=project_root / "analysis" / "results")
    args = parser.parse_args()

    results = run_analysis(args.data_dir, args.output_dir)
    print(f"CLV metrics:\n{results['clv']['metrics'].to_string(index=False)}")
    print(f"\nBasket pairs meeting minimum count: {len(results['basket_rules']):,}")
    print(
        "Churn proxy labels: "
        f"{results['churn']['positive_households']:,} no-purchase, "
        f"{results['churn']['negative_households']:,} with purchases"
    )
    print(f"Churn classifier metrics:\n{results['churn']['metrics'].to_string(index=False)}")
    print(f"Report and tables written to {args.output_dir}")


if __name__ == "__main__":
    main()
