# Retail Analytics: Cloud Computing Final Project

An end-to-end cloud analytics solution built on the *Complete Retail Journey* sample: 400 households, with transactions from 2018-08-17 to 2020-08-15. The solution stores retail data in a cloud database, serves it through a web app, and turns it into dashboards and models that help the retailer make customers' lives easier.

**Live app:** _add the deployed URL here_
**Team:** 4; Allison Oh, Will Thomas, Elliot Warner

## Team roles

| Area | Owner | Requirements |
|---|---|---|
| Web app and cloud (login, search, upload) | _Elliot Warner_ | #2, #4, #5 |
| Data pipeline, database, dashboard, forecasting | _Allison Oh_ | #3, #6, #9 (extra credit) |
| Analytics and ML (CLV, basket, churn), final report | _Will Thomas_ | #1, #7, #8 |

## Repository layout

```
data/raw/        Original CSVs (not committed; see "Get the data")
data/clean/      Filtered, cleaned CSVs used by everything else
database/        Schema, cleaning script, loader          (#3)
app/             Web application                          (#2, #4, #5)
dashboard/       Analytics dashboard                      (#6)
analysis/        CLV, basket and churn analysis           (#1, #7, #8)
forecasting/     External data and demand forecasting     (#9)
docs/            Data notes and screenshots
```

## Data scope

The assignment uses only **the last 7 days of August, September, October, November and December**. The data covers two years, so the filtered set has 10 windows (Aug–Dec 2018 and Aug–Dec 2019) and **84,609 transaction rows**. The raw data has no 2020 rows in these windows, and stores had no sales on Dec 25. See `docs/data-prep-notes.md` for details.

## Setup

### 1. Install dependencies
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Get the data
`data/clean/` already contains the filtered CSVs, so most people can skip this step.

To rebuild them, download `The_Complete_Retail_Journey_Sample.zip` from the course page and unzip the three `400_*.csv` files into `data/raw/`. Then run:
```bash
python database/clean_filter.py data/raw data/clean
```
The raw transactions file is 128 MB, which is over GitHub's 100 MB limit, so `data/raw/` is gitignored.

### 3. Configure the database connection
```bash
cp .env.example .env               # then fill in the real values in .env
```
Never commit `.env`.

### 4. Create tables and load data
Run `database/schema.sql` against the database once, using the Azure portal query editor, Azure Data Studio or `psql`. Then load the CSVs:
```bash
python database/load_to_db.py data/clean --replace
```
`--replace` empties the tables before loading. Leave it off to append rows.

## Data cleaning notes

- The raw headers and values are padded with spaces, and missing values are the text `null`.
- IDs have leading zeros (`0010`) and are stored as integers, so `HSHD_NUM = 10` works.
- Raw columns are renamed to clear names: `PURCHASE_` → `PURCHASE_DATE`, `STORE_R` → `STORE_REGION`, `L` → `LOYALTY_FLAG`, `BRAND_TY` → `BRAND_TYPE`, `MARITAL` → `MARITAL_STATUS`, `HOMEOWNER` → `HOMEOWNER_DESC`, `HH_SIZE` → `HSHD_SIZE`.
- Negative `SPEND` values are returns and are kept.

## Working together

- Work on your own branch and merge into `main` with a pull request.
- Use the clean column names above in all code and SQL.
- Keep secrets in `.env` or App Service configuration, never in code.
