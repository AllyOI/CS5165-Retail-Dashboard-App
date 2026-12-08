# Retail analytics

Run the CLV proxy, basket analysis, and disengagement-risk analyses from the
repository root:

```powershell
python -m analysis.retail_analytics
```

By default, the command reads the cleaned project data from `data/clean/` and
writes report-ready files to `analysis/results/`. Override either directory with
`--data-dir` or `--output-dir`. Required Python packages are already listed in
the root `requirements.txt`.

## Outputs

- `analytics_summary.md`: report-ready model descriptions, metrics, findings,
  methodology, and limitations.
- `clv_metrics.csv`, `clv_holdout_predictions.csv`, and
  `clv_feature_importance.csv`: model evaluation and holdout evidence.
- `basket_rules.csv`: commodity pairs with basket counts, support, confidence,
  and lift.
- `churn_risk.csv`: household-level out-of-fold probabilities, predicted
  inactivity labels, and 2018 predictors.
- `churn_classifier_metrics.csv`, `churn_confusion_matrix.csv`, and
  `churn_holdout_predictions.csv`: holdout evaluation for the churn classifier.
- `charts/`: report-ready PNGs for CLV model comparison, basket-pair lift, and
  the ten households with the highest out-of-fold churn-proxy scores.