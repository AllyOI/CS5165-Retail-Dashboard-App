"""
Flask blueprint for the dashboard page. Register it in the main app:

    from dashboard.routes import dashboard_bp
    app.register_blueprint(dashboard_bp)          # page at /dashboard

The blueprint expects the app to provide a SQLAlchemy engine in app.config["DB_ENGINE"]
(the same engine the search and upload pages use). If the app has a login system,
add its login-required decorator to the view below.
"""
from flask import Blueprint, current_app, render_template, request

try:                                   # imported as part of the dashboard package (the app)
    from .dashboard_data import FILTERS, SEGMENTS, get_dashboard, get_filter_options
except ImportError:                    # imported directly (try_dashboard.py)
    from dashboard_data import FILTERS, SEGMENTS, get_dashboard, get_filter_options

dashboard_bp = Blueprint("dashboard", __name__, template_folder="templates")


@dashboard_bp.route("/dashboard")
# @login_required          # <- use the app's own decorator if it has one
def dashboard():
    engine = current_app.config["DB_ENGINE"]
    filters = {k: request.args.get(k, "").strip() for k in FILTERS}
    filters = {k: v for k, v in filters.items() if v}
    segment = request.args.get("segment", "loyalty")
    with engine.connect() as conn:
        data = get_dashboard(conn, filters, segment)
        options = get_filter_options(conn)
    return render_template("dashboard.html", data=data, options=options, segments=SEGMENTS)
