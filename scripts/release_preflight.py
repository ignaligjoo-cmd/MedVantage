"""Check a configured PostgreSQL database before a MedVantage release.

Run after applying migrations:
    python -m scripts.release_preflight

This command never prints DATABASE_URL, passwords, or host details.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

EXPECTED_REVISION = "20261205_0005"
REQUIRED_COLUMNS = {
    "purchases": {"ordered_at", "status", "reference_number"},
    "users": {"session_version", "is_active_account"},
    "audit_logs": {"ip_address", "user_agent", "created_at"},
    "batches": {"is_quarantined", "supplier_id", "quantity"},
}
REQUIRED_TABLES = {
    "users", "medicines", "barcodes", "suppliers", "batches",
    "stock_movements", "purchases", "purchase_items", "purchase_receipts",
    "purchase_receipt_items", "dispensings", "dispensing_items", "audit_logs",
    "alembic_version",
}


def normalize_database_url(database_url: str) -> str:
    """Normalize Railway's generic Postgres URL to the installed psycopg 3 driver."""
    parsed = make_url(database_url)
    if parsed.drivername in {"postgres", "postgresql"}:
        parsed = parsed.set(drivername="postgresql+psycopg")
    elif parsed.drivername != "postgresql+psycopg":
        raise ValueError("Release preflight requires PostgreSQL with the psycopg 3 driver.")
    return parsed.render_as_string(hide_password=False)


def main() -> int:
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        print("FAIL  DATABASE_URL is not configured.", file=sys.stderr)
        return 1

    try:
        database_url = normalize_database_url(database_url)
    except Exception as exc:
        print(f"FAIL  DATABASE_URL is invalid for PostgreSQL ({type(exc).__name__}).", file=sys.stderr)
        return 1

    environment = os.environ.get("ENVIRONMENT", "development").lower()
    if environment == "production":
        secret = os.environ.get("SECRET_KEY", "")
        if len(secret) < 32 or secret == "local-development-only-not-for-production":
            print("FAIL  Production SECRET_KEY must be unique and at least 32 characters.", file=sys.stderr)
            return 1
        if os.environ.get("COOKIE_SECURE", "false").lower() != "true":
            print("FAIL  Production COOKIE_SECURE must be true.", file=sys.stderr)
            return 1

    engine = None
    try:
        engine = create_engine(database_url, pool_pre_ping=True, connect_args={"connect_timeout": 8})
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            inspector = inspect(connection)
            tables = set(inspector.get_table_names())
            missing = sorted(REQUIRED_TABLES - tables)
            if missing:
                print("FAIL  Missing database tables: " + ", ".join(missing), file=sys.stderr)
                return 1
            incompatible = []
            for table_name, expected_columns in REQUIRED_COLUMNS.items():
                present = {column["name"] for column in inspector.get_columns(table_name)}
                absent = sorted(expected_columns - present)
                if absent:
                    incompatible.append(f"{table_name}: {', '.join(absent)}")
            if incompatible:
                print("FAIL  Missing required columns: " + "; ".join(incompatible), file=sys.stderr)
                return 1
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
            if revision != EXPECTED_REVISION:
                print(
                    f"FAIL  Database migration is {revision or 'unknown'}; expected {EXPECTED_REVISION}. "
                    "Run: flask --app app db upgrade",
                    file=sys.stderr,
                )
                return 1
            user_count = connection.execute(text("SELECT COUNT(*) FROM users")).scalar_one()
            print("PASS  PostgreSQL connection is healthy.")
            print(f"PASS  Required schema tables are present ({len(REQUIRED_TABLES)} checked).")
            print(f"PASS  Critical schema columns are present ({sum(map(len, REQUIRED_COLUMNS.values()))} checked).")
            print(f"PASS  Database is at migration revision {revision}.")
            print(f"INFO  User accounts registered: {user_count}.")
            if user_count == 0:
                print("INFO  Create the first administrator at /setup after starting the application.")
            print("PASS  MedVantage release preflight completed.")
            return 0
    except Exception as exc:
        # Do not echo connection strings or raw driver exception text; those can contain host data.
        print(f"FAIL  Database preflight could not complete ({type(exc).__name__}).", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
