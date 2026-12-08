"""
Database engine and user table definitions for the retail analytics web app.
Supports Azure SQL Database (mssql+pyodbc), PostgreSQL (postgresql+psycopg2),
and local SQLite fallback for tests/development.
"""
from datetime import datetime, timezone
import os
from pathlib import Path

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, create_engine, text

metadata = MetaData()

app_users = Table(
    "app_users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(80), unique=True, nullable=False),
    Column("email", String(120), unique=True, nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("created_at", DateTime, nullable=False, default=lambda: datetime.now(timezone.utc)),
)


def create_db_engine(database_url: str | None = None):
    """Create a SQLAlchemy engine from DATABASE_URL (or local SQLite if unset)."""
    url = database_url or os.environ.get("DATABASE_URL")
    if not url:
        fallback_path = Path(__file__).resolve().parent / "local_dev.db"
        url = f"sqlite:///{fallback_path.as_posix()}"

    kwargs = {"pool_pre_ping": True}
    if url.startswith("mssql"):
        kwargs["fast_executemany"] = True
    return create_engine(url, **kwargs)


def ensure_users_table(engine) -> None:
    """Create the app_users table if it does not already exist."""
    metadata.create_all(engine, tables=[app_users], checkfirst=True)


def check_db_status(engine) -> dict:
    """Return connection status and basic retail table row counts if available."""
    status = {"connected": False, "dialect": engine.dialect.name, "counts": {}, "error": None}
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            status["connected"] = True
            for table in ("households", "products", "transactions"):
                try:
                    count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
                    status["counts"][table] = int(count)
                except Exception:
                    status["counts"][table] = None
    except Exception as exc:
        status["error"] = str(exc)
    return status
