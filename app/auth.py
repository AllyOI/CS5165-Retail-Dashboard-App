"""
Authentication blueprint: registration, login, logout, and login_required helper.
Collects Username, Email, and Password as required by Requirement #2.
"""
from functools import wraps
import re

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy import func, select
from werkzeug.security import check_password_hash, generate_password_hash

from .db import app_users, ensure_users_table

auth_bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def login_required(view):
    """Decorator to require an authenticated session on a route."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def _safe_next_url(next_url: str | None) -> str:
    """Allow only relative internal redirects after login."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return url_for("main.home")


def _get_engine():
    engine = current_app.config["DB_ENGINE"]
    if not current_app.config.get("_USERS_TABLE_READY"):
        ensure_users_table(engine)
        current_app.config["_USERS_TABLE_READY"] = True
    return engine


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("main.home"))

    form_data = {"username": "", "email": ""}
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        form_data = {"username": username, "email": email}

        errors = []
        if len(username) < 3 or len(username) > 80:
            errors.append("Username must be between 3 and 80 characters.")
        if not EMAIL_RE.match(email) or len(email) > 120:
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if not errors:
            try:
                engine = _get_engine()
                with engine.begin() as conn:
                    existing_user = conn.execute(
                        select(app_users.c.id).where(func.lower(app_users.c.username) == username.lower())
                    ).first()
                    existing_email = conn.execute(
                        select(app_users.c.id).where(func.lower(app_users.c.email) == email)
                    ).first()

                    if existing_user:
                        errors.append("That username is already registered.")
                    if existing_email:
                        errors.append("That email address is already registered.")

                    if not errors:
                        result = conn.execute(
                            app_users.insert().values(
                                username=username,
                                email=email,
                                password_hash=generate_password_hash(password),
                            )
                        )
                        user_id = result.inserted_primary_key[0]
                        session.clear()
                        session["user_id"] = int(user_id)
                        session["username"] = username
                        session["email"] = email
                        flash(f"Account created! Welcome, {username}.", "success")
                        return redirect(url_for("main.home"))
            except Exception as exc:
                errors.append(f"Could not connect to the database: {exc}")

        for err in errors:
            flash(err, "error")

    return render_template("register.html", form=form_data)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("main.home"))

    next_url = request.args.get("next") or request.form.get("next")
    form_data = {"username": "", "email": ""}

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        form_data = {"username": username, "email": email}

        if not username or not email or not password:
            flash("Please enter your username, email, and password.", "error")
        else:
            try:
                engine = _get_engine()
                with engine.connect() as conn:
                    row = conn.execute(
                        select(
                            app_users.c.id,
                            app_users.c.username,
                            app_users.c.email,
                            app_users.c.password_hash,
                        ).where(
                            func.lower(app_users.c.username) == username.lower(),
                            func.lower(app_users.c.email) == email,
                        )
                    ).mappings().first()

                if row and check_password_hash(row["password_hash"], password):
                    session.clear()
                    session["user_id"] = int(row["id"])
                    session["username"] = row["username"]
                    session["email"] = row["email"]
                    flash(f"Signed in as {row['username']}.", "success")
                    return redirect(_safe_next_url(next_url))

                flash("Invalid username, email, or password.", "error")
            except Exception as exc:
                flash(f"Could not connect to the database: {exc}", "error")

    return render_template("login.html", form=form_data, next_url=next_url or "")


@auth_bp.route("/logout", methods=["POST", "GET"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
