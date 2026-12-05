"""Restore a verified PostgreSQL custom-format MedVantage backup."""
from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

from scripts.db_connection import DatabaseURLError, parse_database_url

load_dotenv()

CONFIRMATION = "RESTORE MEDVANTAGE DATABASE"


def is_loopback_database(database_url: str) -> bool:
    """Only allow localhost/loopback restores without the explicit remote-target opt-in."""
    try:
        host = (urlsplit(database_url).hostname or "").lower()
    except ValueError:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_backup(backup_file: Path, pg_restore: str) -> dict:
    backup_file = backup_file.resolve()
    if not backup_file.is_file() or backup_file.stat().st_size == 0:
        raise ValueError("Backup file does not exist or is empty.")
    manifest_file = backup_file.with_suffix(backup_file.suffix + ".json")
    if not manifest_file.is_file():
        raise ValueError("Backup checksum manifest is missing. Keep the .dump and .dump.json files together.")
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Backup manifest is unreadable or invalid.") from exc
    if manifest.get("application") != "MedVantage" or manifest.get("backup_format") != "postgresql-custom":
        raise ValueError("The manifest does not identify a MedVantage PostgreSQL backup.")
    if manifest.get("file_name") != backup_file.name:
        raise ValueError("The backup filename does not match its manifest.")
    if manifest.get("sha256") != sha256_file(backup_file):
        raise ValueError("Backup checksum mismatch. The file may be incomplete or modified.")
    subprocess.run([pg_restore, "--list", str(backup_file)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    return manifest


def restore_backup(database_url: str, backup_file: Path, *, clean: bool = False,
                   allow_production: bool = False, confirmation: str = "",
                   pg_restore: str | None = None, environment: str | None = None) -> dict:
    if confirmation != CONFIRMATION:
        raise ValueError(f"Type the exact confirmation phrase: {CONFIRMATION}")
    runtime_environment = (environment or os.environ.get("ENVIRONMENT", "development")).lower()
    if (runtime_environment == "production" or not is_loopback_database(database_url)) and not allow_production:
        raise ValueError(
            "Restore to production or any non-local database is blocked. Re-run with --allow-production "
            "only after verifying your target database and backup."
        )

    pg_restore = pg_restore or os.environ.get("PG_RESTORE") or shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("PostgreSQL client tool pg_restore was not found. Add it to PATH.")

    manifest = verify_backup(backup_file, pg_restore)
    connection_args, child_env = parse_database_url(database_url)
    command = [pg_restore, "--exit-on-error", "--no-owner", "--no-acl", "--single-transaction"]
    if clean:
        command.extend(["--clean", "--if-exists"])
    command.extend(["--no-password", *connection_args, str(backup_file.resolve())])
    subprocess.run(command, env=child_env, check=True)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore a verified MedVantage PostgreSQL backup.")
    parser.add_argument("backup_file", type=Path, help="Path to a .dump backup with its .dump.json manifest")
    parser.add_argument("--confirm", required=True, help=f"Required phrase: {CONFIRMATION}")
    parser.add_argument("--clean", action="store_true",
                        help="Drop objects included in the backup before restoring. This can replace existing data.")
    parser.add_argument("--allow-production", action="store_true",
                        help="Explicitly permit restoration to a non-local or production database.")
    args = parser.parse_args()

    if args.clean:
        print("WARNING: --clean can replace existing database objects and data included in this backup.")
    target_url = os.environ.get("DATABASE_URL", "")
    if os.environ.get("ENVIRONMENT", "development").lower() == "production" or not is_loopback_database(target_url):
        print("WARNING: This restore targets a production or non-local database. Verify DATABASE_URL carefully.")

    try:
        manifest = restore_backup(os.environ.get("DATABASE_URL", ""), args.backup_file,
                                  clean=args.clean, allow_production=args.allow_production,
                                  confirmation=args.confirm)
    except (DatabaseURLError, RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Restore failed: {exc}", file=sys.stderr)
        return 1
    print(f"Restore completed from: {args.backup_file.resolve()}")
    print(f"Backup created at: {manifest.get('created_at_utc', 'unknown')} UTC")
    print("Verify application login, inventory totals, and audit history before normal use.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
