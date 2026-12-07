"""
Test the dashboard against the real database without the team's web app.

Run from the repo root (it reads DATABASE_URL from .env):

    python dashboard/try_dashboard.py                 # run every query, print the results
    python dashboard/try_dashboard.py --html          # also save dashboard_test.html to open in a browser
    python dashboard/try_dashboard.py --serve         # run the page at http://127.0.0.1:5000/dashboard

--html and --serve need Flask:  pip install flask
"""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from sqlalchemy import create_engine  # noqa: E402

import dashboard_data as dd  # noqa: E402

# Filter combinations to exercise every query path, including one that matches nothing.
CASES = [
    ("No filters", {}, "loyalty"),
    ("Central + Food, by income", {"region": "CENTRAL", "department": "FOOD"}, "income"),
    ("Loyalty members only, by household size", {"loyalty": "Y"}, "size"),
    ("Income 75-99K, by children", {"income": "75-99K"}, "children"),
    ("All regions, by region", {}, "region"),
    ("Filter that matches nothing", {"region": "NOWHERE"}, "loyalty"),
]


def make_engine():
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is not set. Put it in .env at the repo root.")
    kwargs = {"fast_executemany": True} if url.startswith("mssql") else {}
    return create_engine(url, **kwargs)


def run_checks(engine) -> bool:
    ok = True
    with engine.connect() as conn:
        t = time.time()
        options = dd.get_filter_options(conn)
        print(f"Filter options ({time.time() - t:.1f}s)")
        for key, opt in options.items():
            print(f"  {opt['label']}: {', '.join(v['label'] for v in opt['values'])}")

        for name, filters, segment in CASES:
            t = time.time()
            try:
                r = dd.get_dashboard(conn, filters, segment)
            except Exception as e:                      # show the failing case and keep going
                ok = False
                print(f"\nFAILED  {name}: {type(e).__name__}: {e}")
                continue
            print(f"\n{name}  ({time.time() - t:.1f}s)")
            if r["empty"]:
                print("  (no rows; the page shows 'No transactions match these filters')")
                continue
            for k in r["kpis"]:
                chg = "n/a" if k["change_pct"] is None else f"{k['change_pct']:+.1f}%"
                print(f"  {k['label']:<20} {k['current']:>12,.2f}   vs {r['previous_year']}: {chg}")
            print(f"  Months: {', '.join(m['month'] for m in r['monthly'])}")
            print(f"  Categories shown: {len(r['categories'])}   Segment bars: {len(r['segments'])}")
            for line in r["insights"]:
                print(f"  * {line}")

        # Sanity check: unfiltered totals should match the loaded data.
        r = dd.get_dashboard(conn, {}, "loyalty")
        if not r["empty"]:
            visits = sum(k["current"] + (k["previous"] or 0) for k in r["kpis"] if k["key"] == "visits")
            print(f"\nTotal shopping trips across both years: {visits:,.0f} "
                  f"(expected 8,238 with the original data)")
    print("\nAll queries ran." if ok else "\nSome queries failed; see above.")
    return ok


def make_app(engine):
    from flask import Flask
    from routes import dashboard_bp
    app = Flask(__name__, template_folder=str(HERE / "templates"))
    app.config["DB_ENGINE"] = engine
    app.register_blueprint(dashboard_bp)
    return app


if __name__ == "__main__":
    engine = make_engine()
    ok = run_checks(engine)
    if "--html" in sys.argv or "--serve" in sys.argv:
        app = make_app(engine)
        if "--html" in sys.argv:
            html = app.test_client().get("/dashboard").data
            Path("dashboard_test.html").write_bytes(html)
            print("Saved dashboard_test.html. Open it in a browser (filters won't work in the file; use --serve).")
        if "--serve" in sys.argv:
            print("Open http://127.0.0.1:5000/dashboard  (Ctrl+C to stop)")
            app.run(debug=True, use_reloader=False)
    sys.exit(0 if ok else 1)
