"""Safe PostgreSQL connection helpers for pg_dump and pg_restore."""
from __future__ import annotations

import os
from urllib.parse import parse_qs, unquote, urlsplit


class DatabaseURLError(ValueError):
    """Raised when DATABASE_URL is not a supported PostgreSQL URL."""


def parse_database_url(database_url: str) -> tuple[list[str], dict[str, str]]:
    """Return libpq CLI arguments and a sanitized child-process environment.

    Passwords are passed through PGPASSWORD rather than command-line arguments,
    so they are not exposed in the process argument list.
    """
    if not database_url:
        raise DatabaseURLError("DATABASE_URL is not configured.")

    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise DatabaseURLError("DATABASE_URL must use PostgreSQL.")

    database_name = unquote(parsed.path.lstrip("/"))
    if not parsed.hostname or not database_name:
        raise DatabaseURLError("DATABASE_URL must include a host and database name.")

    try:
        port = parsed.port or 5432
    except ValueError as exc:
        raise DatabaseURLError("DATABASE_URL contains an invalid PostgreSQL port.") from exc
    args = ["--host", parsed.hostname, "--port", str(port), "--dbname", database_name]
    if parsed.username:
        args.extend(["--username", unquote(parsed.username)])

    env = os.environ.copy()
    password = unquote(parsed.password or "")
    if password:
        env["PGPASSWORD"] = password
    else:
        env.pop("PGPASSWORD", None)

    query = parse_qs(parsed.query, keep_blank_values=True)
    env["PGCONNECT_TIMEOUT"] = query.get("connect_timeout", ["10"])[0] or "10"
    for query_name, env_name in (
        ("sslmode", "PGSSLMODE"),
        ("sslrootcert", "PGSSLROOTCERT"),
        ("sslcert", "PGSSLCERT"),
        ("sslkey", "PGSSLKEY"),
        ("gssencmode", "PGGSSENCMODE"),
        ("application_name", "PGAPPNAME"),
    ):
        if query_name in query and query[query_name]:
            env[env_name] = query[query_name][0]

    return args, env
