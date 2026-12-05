"""Create and verify a PostgreSQL custom-format backup of MedVantage."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from scripts.db_connection import DatabaseURLError, parse_database_url

load_dotenv()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(database_url: str, output_dir: Path, pg_dump: str | None = None,
                  pg_restore: str | None = None) -> tuple[Path, Path]:
    """Run pg_dump, verify the archive, and write a checksum manifest."""
    pg_dump = pg_dump or os.environ.get("PG_DUMP") or shutil.which("pg_dump")
    pg_restore = pg_restore or os.environ.get("PG_RESTORE") or shutil.which("pg_restore")
    if not pg_dump or not pg_restore:
        raise RuntimeError("PostgreSQL client tools pg_dump and pg_restore were not found. Add them to PATH.")

    connection_args, child_env = parse_database_url(database_url)
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_file = (output_dir / f"medvantage-{stamp}.dump").resolve()
    manifest_file = output_file.with_suffix(output_file.suffix + ".json")
    if output_file.exists() or manifest_file.exists():
        raise FileExistsError(f"Backup target already exists: {output_file}")

    command = [pg_dump, "--format=custom", "--compress=6", "--no-owner", "--no-acl",
               "--no-password", *connection_args, "--file", str(output_file)]
    try:
        subprocess.run(command, env=child_env, check=True)
        if not output_file.exists() or output_file.stat().st_size == 0:
            raise RuntimeError("pg_dump returned without creating a non-empty backup archive.")

        verify_command = [pg_restore, "--list", str(output_file)]
        subprocess.run(verify_command, env=child_env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            output_file.chmod(0o600)
        except OSError:
            # Windows does not implement POSIX permission bits in the same way.
            pass

        parsed_database = database_url.split("?", 1)[0].rsplit("/", 1)[-1]
        manifest = {
            "application": "MedVantage",
            "backup_format": "postgresql-custom",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "database_name": parsed_database,
            "file_name": output_file.name,
            "file_size_bytes": output_file.stat().st_size,
            "sha256": sha256_file(output_file),
        }
        manifest_file.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        try:
            manifest_file.chmod(0o600)
        except OSError:
            pass
        return output_file, manifest_file
    except Exception:
        output_file.unlink(missing_ok=True)
        manifest_file.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a verified MedVantage PostgreSQL backup.")
    parser.add_argument("--output-dir", type=Path, default=Path("backups"),
                        help="Backup destination directory (default: ./backups)")
    args = parser.parse_args()
    try:
        backup, manifest = create_backup(os.environ.get("DATABASE_URL", ""), args.output_dir)
    except (DatabaseURLError, RuntimeError, FileExistsError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1
    print(f"Backup created: {backup}")
    print(f"Checksum manifest: {manifest}")
    print("Keep both files together and store a copy outside this computer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
