# Retail Analytics: Cloud Computing Final Project

An end-to-end cloud analytics solution built on the *Complete Retail Journey* sample: 400 households, with transactions from 2018-08-17 to 2020-08-15. The solution stores retail data in a cloud database, serves it through a web app, and turns it into dashboards and models that help the retailer make customers' lives easier.

**Live app:** https://cs5165-final-team4-b5c6cje0a9hvdgbh.mexicocentral-01.azurewebsites.net/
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
app/             Flask web application                    (#2, #3, #4, #5)
dashboard/       Analytics dashboard Flask blueprint      (#6)
analysis/        CLV, basket and churn analysis           (#1, #7, #8)
forecasting/     External data and demand forecasting     (#9)
tests/           Unit and integration tests for the web app
docs/            Data prep, dashboard, and deployment notes
wsgi.py          WSGI entry point for local run and cloud deployment
Procfile         Gunicorn process definition for cloud hosting
```

## Analytics

The reproducible CLV proxy, basket analysis, and disengagement-risk workflow is
documented in [analysis/README.md](analysis/README.md). Run it from the
repository root with:

```bash
python -m analysis.retail_analytics
```

The command reads `data/clean/` and writes report-ready tables and a summary to
`analysis/results/`.

## Data scope

The assignment uses only **the last 7 days of August, September, October, November and December**. The data covers two years, so the filtered set has 10 windows (Aug–Dec 2018 and Aug–Dec 2019) and **84,609 transaction rows**. The raw data has no 2020 rows in these windows, and stores had no sales on Dec 25. See `docs/data_prep.md` for details.

## Web application features

The Flask application in `app/` connects to the shared cloud database via SQLAlchemy (`DATABASE_URL`), integrates the `dashboard/` blueprint, and uses a unified light/dark theme across every page:

| Route | Requirement | Description |
|---|---|---|
| `/register`, `/login`, `/logout` | #2 | User registration and sign-in requiring **Username**, **Email**, and **Password** (passwords hashed with `werkzeug.security`, stored in `app_users`). All application routes require an active session. |
| `/` | #2 | Home hub showing signed-in user details, live cloud database connection status, table row counts, and navigation to each module. |
| `/household/10` | #3 | Pre-loaded webpage displaying `HSHD_NUM = 10` joined across `transactions`, `households`, and `products`, sorted by `HSHD_NUM → BASKET_NUM → PURCHASE_DATE → PRODUCT_NUM → DEPARTMENT → COMMODITY` (137 rows on the baseline dataset). |
| `/search` | #4 | Household Data Search accepting any `HSHD_NUM`, showing KPI summary tiles, household demographics, all 21 joined and sorted columns, quick-jump samples, and live row filtering. |
| `/upload` | #5 | Multi-file CSV uploader for `households`, `products`, and `transactions`. Accepts both cleaned CSVs (`data/clean/*.csv`) and raw AnalyticsIQ CSVs (`400_*.csv`), supports **Append / Upsert** (preventing primary-key conflicts) and **Replace** modes, confirms loaded row counts, and provides direct links to search newly uploaded households on `/search`. |
| `/dashboard` | #6 | Interactive Customer Spending Dashboard blueprint (`dashboard/routes.py`) with filters, KPIs, SVG charts, and business insights. |
| `/health` | #2 | Public health-check endpoint returning `{"status": "ok"}` for cloud hosting checks. |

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

### 5. Run the web app locally
```bash
python wsgi.py
```
Open `http://127.0.0.1:5000`, create an account (Username, Email, Password), and sign in.

*(Windows note: connecting locally to Azure SQL requires **Microsoft ODBC Driver 18 for SQL Server** and your IP allowed in Azure SQL's firewall. If `DATABASE_URL` is omitted, the app falls back to a local SQLite file for development.)*

### 6. Run tests
```bash
python -m unittest discover -s tests -v
```
Covers authentication and protected routes (`tests/test_auth.py`), Household #10 and search sorting (`tests/test_search.py`), and CSV upload-to-search integration for both clean and raw formats (`tests/test_upload.py`).

## Cloud deployment

The app is configured for **Azure App Service (Linux, Python 3.11/3.12)** using `wsgi.py` and Gunicorn:

- **Startup command:** `gunicorn --bind=0.0.0.0:8000 --timeout 600 wsgi:app`
- **App settings:** `DATABASE_URL`, `SECRET_KEY`, and `SCM_DO_BUILD_DURING_DEPLOYMENT=true`
- **Azure SQL Networking:** enable *"Allow Azure services and resources to access this server"*

See `docs/deployment.md` for the full step-by-step Azure deployment guide.

## Data cleaning notes

- The raw headers and values are padded with spaces, and missing values are the text `null`.
- IDs have leading zeros (`0010`) and are stored as integers, so `HSHD_NUM = 10` works.
- Raw columns are renamed to clear names: `PURCHASE_` → `PURCHASE_DATE`, `STORE_R` → `STORE_REGION`, `L` → `LOYALTY_FLAG`, `BRAND_TY` → `BRAND_TYPE`, `MARITAL` → `MARITAL_STATUS`, `HOMEOWNER` → `HOMEOWNER_DESC`, `HH_SIZE` → `HSHD_SIZE`.
- Negative `SPEND` values are returns and are kept.

## Working together

- Work on your own branch and merge into `main` with a pull request.
- Use the clean column names above in all code and SQL.
- Keep secrets in `.env` or App Service configuration, never in code.
