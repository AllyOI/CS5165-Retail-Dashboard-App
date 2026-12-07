# Requirement 9: External Data and Demand Forecasting

**Question:** Do holidays change how much customers buy, and which products they buy? Can a holiday calendar make our sales forecasts more accurate?

## External data
**U.S. holiday and retail-event calendar, 2018–2021** (`output/us_holidays_2018_2021.csv`)

The calendar covers federal holidays (New Year's Day, Memorial Day, Independence Day, Labor Day, Thanksgiving, Christmas) and retail events (Halloween, Black Friday, Cyber Monday, Christmas Eve, New Year's Eve). The script builds it from each holiday's official rule. For example, Thanksgiving is the 4th Thursday of November. The dates match the federal holiday schedule published by the U.S. Office of Personnel Management (opm.gov).

**How it joins:** by **date**. Each day of sales gets features computed from the calendar:
- `holiday_eve`: the day before a major family-meal holiday, such as the Wednesday before Thanksgiving or New Year's Eve
- `is_holiday`: the holiday itself
- `days_to_holiday`: the number of days until the next major holiday

## Method
1. Total the cleaned transactions by day. That gives 68 days: the last 7 days of Aug–Dec in 2018 and 2019, with stores closed on Dec 25.
2. Compare holiday-related days with normal days **of the same weekday**. This matters because weekends are naturally busier.
3. For each product category, compare its sales in the 4 days before a major holiday with what's normal for those weekdays.
4. Train a forecasting model (Ridge linear regression) twice:
   - **Baseline:** day of week + year trend, using no external data
   - **With holidays:** the same features + `holiday_eve` + `is_holiday`
5. Test both models with **leave-one-window-out validation**. Each of the 10 seven-day windows is predicted by a model trained only on the other 9, so every forecast is for days the model never saw.
6. Retrain on all the data and forecast the five 2020 windows.

## Findings

### Holidays reshape demand around the holiday itself
| Day type | Days | Avg. daily sales | vs. normal day of same weekday |
|---|---|---|---|
| Eve (day before a major holiday) | 3 | $6,598 | **+72%** |
| 2–4 days before | 14 | $5,229 | +8% |
| Holiday itself (Thanksgiving 2019) | 1 | $1,760 | **−51%** |
| Day after | 3 | $3,332 | −13% |
| Normal day | 47 | $4,544 | – |

Customers stock up at the last minute. The **Wednesday before Thanksgiving 2019** had the most shopping trips of any day in the data (175). Thanksgiving Day was the slowest day, and Black Friday stayed weak: it's a big day for general retail, but not for grocery shopping.

### What customers buy before holidays
In the 4 days before a major holiday, compared with normal days of the same weekdays:
- **Turkey: +92%**
- Other meats: +62%. Pork +56%, sausage +53%, seafood +44%.
- Specialty foods: +60%
- Alcohol: +39%
- Floral: +33%

### Holiday data makes the forecast more accurate
| Model | Avg. error ($/day) | Avg. error (%) | Error on days around holidays |
|---|---|---|---|
| Weekday + trend (no external data) | $737 | 17.7% | 34.3% |
| **Weekday + trend + holidays** | **$619** | **15.3%** | **25.7%** |

Adding the calendar cuts the average daily error by **16%**, and the error on days near holidays by a quarter.

The best evidence is that the model **learned the "eve" spike from the New Year's Eve days and correctly applied it to Thanksgiving**. That window was held out, so the model had never seen a Thanksgiving. For the Wednesday before Thanksgiving 2019, it forecast **$5,789** against an actual **$6,774**. The baseline forecast only $3,860.

What the model learned, in dollars per day:
- **+$2,118** on a holiday eve
- **−$1,357** on the holiday itself
- **+$1,763** on Sundays compared with Mondays
- **+$257** per year of growth

### 2020 forecast
`output/forecast_2020.csv` holds daily forecasts for the five 2020 windows. Expect a spike on **Wed Nov 25** (~$6,300) and **Thu Dec 31** (~$6,200), and a dip on **Thanksgiving, Nov 26** (~$2,700).

## How the retailer can use this
- **Inventory planning:** stock turkey, meats, seafood, specialty foods, alcohol and flowers well ahead of Thanksgiving and New Year's Eve. Demand for these categories rises by a third to nearly double.
- **Demand forecasting:** add the holiday calendar to every store forecast. It's free, known years in advance, and measurably improves accuracy.
- **Staffing and the customer experience:** the eve of a holiday is the busiest day of the period. Schedule extra cashiers and restock shelves overnight, so customers don't face long lines and empty shelves when they're under the most time pressure. That directly serves the project goal, "Make the Customer's Life Easier."
- **Promotions:** run holiday-meal bundles (turkey, sides, flowers, wine) in the run-up days. Shift other promotions away from Thanksgiving Day and Black Friday, when grocery traffic is low.
- **Product availability:** use the category list above to set a higher safety stock in holiday weeks only, instead of holding extra inventory all year.

## Limitations
- **Small sample:** there are only 68 days of data. The eve effect comes from 3 days, and Thanksgiving Day itself appears only once. The direction of the effects is clear, but the exact percentages are uncertain.
- **Feature choice:** I tried a few ways of defining "holiday" days and kept the one with the lowest validation error. Because that choice used the same data, the true improvement may be somewhat smaller than measured.
- **2020 was not a normal year:** COVID-19 changed grocery shopping heavily in 2020, so treat the 2020 forecast as an illustration of the method, not a prediction to rely on.
- **No region-level external data:** stores are only labeled EAST, WEST, SOUTH and CENTRAL, with no cities, so weather data couldn't be matched to stores reliably. The holiday calendar applies nationwide.

## Run it
```bash
pip install pandas scikit-learn matplotlib
python forecasting/holiday_forecast.py data/clean forecasting/output
```
Outputs in `forecasting/output/`: the holiday calendar CSV, `holiday_effects.csv`, `holiday_category_lift.csv`, `forecast_accuracy.csv`, `model_coefficients.csv`, `forecast_2020.csv`, and four charts (PNG).
