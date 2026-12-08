"""
Flask application factory for the CS5165 Retail Analytics Web Application.
Integrates authentication (Step #2), core navigation, and the Analytics Dashboard blueprint (Step #6).
"""
import os

from dotenv import load_dotenv
from flask import Flask, redirect, request, session, url_for

from dashboard.routes import dashboard_bp

from .auth import auth_bp
from .db import create_db_engine, ensure_users_table
from .routes import main_bp
from .search import search_bp
from .upload import upload_bp

PUBLIC_ENDPOINTS = {"auth.login", "auth.register", "auth.logout", "main.health", "static"}


def create_app(test_config: dict | None = None) -> Flask:
    load_dotenv()

    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or "dev-secret-change-in-production"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB CSV upload limit

    if test_config:
        app.config.update(test_config)

    if "DB_ENGINE" not in app.config:
        app.config["DB_ENGINE"] = create_db_engine(app.config.get("DATABASE_URL"))

    # Best-effort initialization of app_users table on startup (also retried lazily in auth routes)
    try:
        ensure_users_table(app.config["DB_ENGINE"])
        app.config["_USERS_TABLE_READY"] = True
    except Exception:
        app.config["_USERS_TABLE_READY"] = False

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(dashboard_bp)

    @app.before_request
    def require_login():
        if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS:
            return None
        if not session.get("user_id"):
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return None

    @app.context_processor
    def inject_user():
        if session.get("user_id"):
            return {
                "current_user": {
                    "id": session["user_id"],
                    "username": session.get("username", ""),
                    "email": session.get("email", ""),
                }
            }
        return {"current_user": None}

    return app
