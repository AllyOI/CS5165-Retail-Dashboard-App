"""
Core application routes (Home hub and health check).
"""
from flask import Blueprint, current_app, jsonify, render_template

from .db import check_db_status

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    engine = current_app.config["DB_ENGINE"]
    db_status = check_db_status(engine)
    return render_template("home.html", db_status=db_status)


@main_bp.route("/health")
def health():
    return jsonify({"status": "ok"})
