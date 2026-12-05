# MedVantage 2.0 — Milestone 6: Integration & Deployment Readiness

MedVantage is a local-first Python 3.12 + Flask + PostgreSQL medicine inventory web application, prepared for deployment to Railway.

## Implemented modules

- Authentication: initial administrator setup, login/logout, failed-login lockout, password hashing, password change, eight-hour session lifetime, and session invalidation after a password change.
- Access control: administrator, pharmacist, inventory, cashier, and viewer roles enforced on routes.
- Medicine catalog: create, edit, archive, search, and unique barcode assignment.
- Barcode scanning: browser camera scanner and USB keyboard-wedge scanner, with local barcode lookup. Custom Code 128 internal identifiers are not treated as GTINs.
- Inventory: batch/lot receiving, expiration dates, stock adjustments, quarantine, stock movement ledger, and FEFO dispensing allocation.
- Suppliers and purchasing: supplier directory, purchase orders, partial receiving, receipt history, and batch/stock updates.
- Reports: inventory valuation, expiration, stock movements, purchase receipts, dispensing history, and CSV/Excel/PDF exports.
- Analytics: inventory and monthly movement summaries/charts.
- Administration: paginated, read-only audit log.
- Operations: PostgreSQL backup and restore command-line tools with archive verification and SHA-256 manifests.
- Release checks: role-permission acceptance tests, PostgreSQL deployment preflight, and a release checklist.
- Deployment: non-root Docker runtime, Gunicorn, PostgreSQL migrations, Railway health check, and deployment instructions.

## Requirements

- Python 3.12+
- PostgreSQL 14+ (local development and production)
- PostgreSQL client tools (`pg_dump` and `pg_restore`) for backup/restore commands
- VS Code or another code editor
- A current browser. Camera scanning requires browser camera permission; hosted camera access requires HTTPS.

## Windows PowerShell setup

Create a PostgreSQL database (for example with pgAdmin or `psql`):

```sql
CREATE DATABASE medvantage;
```

Run from the extracted `MedVantage` project folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Edit `.env` with a strong development secret and your local PostgreSQL credentials. Generate a fresh secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`:

```env
SECRET_KEY=replace-with-a-long-random-secret-of-at-least-32-characters
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/medvantage
COOKIE_SECURE=false
ENVIRONMENT=development
APP_TIMEZONE=Asia/Manila
```

Apply migrations and start the app:

```powershell
flask --app app db upgrade
flask --app app run
```

Open `http://127.0.0.1:5000/setup` and create the first administrator account. Initial setup closes after the first user is created.

## Migration history

- `20261204_0001` — initial schema
- `20261204_0002` — inventory quarantine controls
- `20261205_0003` — supplier purchasing and partial receipts
- `20261205_0004` — session-version invalidation and audit metadata/indexes
- `20261205_0005` — purchase order placement timestamp

For a fresh database, run `flask --app app db upgrade`. For an existing installation, back it up first and inspect `flask --app app db current` before applying migrations. After applying Milestone 5, all users should sign in again once because the new session-version format invalidates old cookies. Do not stamp an unknown database schema and do not use `db.create_all()` as a substitute for migrations. Keep the `migrations/` directory and all revision files with the source.

## Operational workflows

### Inventory and dispensing

- Receive stock into a medicine batch and record its lot, expiry, price, location, and supplier.
- Adjust stock only after a physical count; the system stores the signed difference in the movement ledger.
- Quarantine suspect or recalled batches; quarantined and expired stock is excluded from dispensing.
- Dispensing allocates stock by FEFO (earliest expiry first) from eligible batches and writes batch-level movement entries.

### Purchasing

- Create and place purchase orders with a supplier and multiple medicine lines.
- Receive all or part of an order. The actual batch/lot and expiration data are captured at receipt.
- Each posted receipt updates batch quantities, purchase-line received quantities, stock movements, receipt records, and audit entries in one database transaction.

### Barcode behavior

- USB scanners that emulate a keyboard can type a decoded barcode and send Enter.
- The camera page first uses the browser-native `BarcodeDetector` API when available. If that API is unavailable, it loads the ZXing fallback from unpkg on demand, which requires internet unless already cached. Camera access requires localhost or HTTPS. USB keyboard-wedge scanning and registered local database lookups do not require Wi-Fi. The locally bundled interface and charts do not depend on external UI libraries.
- Local lookup only matches barcode strings registered in the local PostgreSQL database. It does not need an external medicine API or internet access, as long as the local web app and database are running.
- Code 128 identifiers such as `202600000011` can be stored as internal IDs; the application does not run GTIN checksum validation on those internal IDs.

## Backups and restoration

The tools in `scripts/` create PostgreSQL custom-format dumps, verify the dump with `pg_restore --list`, and write a SHA-256 sidecar manifest. The `.dump` and `.dump.json` files must be kept together. The checksum detects accidental or incomplete changes; it is not a digital signature.

Install PostgreSQL client tools and make sure `pg_dump` and `pg_restore` are on `PATH`. From the project root, with `.env` configured:

```powershell
# Create a backup under .\backups\
py -m scripts.db_backup

# Create an empty restore target first (run in psql/pgAdmin):
# CREATE DATABASE medvantage_restore;
# Temporarily point DATABASE_URL in .env to medvantage_restore, then:
py -m scripts.db_restore .\backups\medvantage-YYYYMMDDTHHMMSSZ.dump --confirm "RESTORE MEDVANTAGE DATABASE"
```

The restore command requires an exact confirmation phrase and blocks non-local database hosts by default, even when `ENVIRONMENT=development`; production is also blocked. `--allow-production` is required in addition to the confirmation to target a remote or production database. If the target database already contains objects from the backup, PostgreSQL may report conflicts. The optional `--clean` flag tells `pg_restore` to drop/recreate objects represented in the backup and can replace existing data; use it only after verifying the target and keeping a separate backup.

Do a restore drill into a separate scratch database before trusting a backup. Verify login, medicines, batches, stock movements, purchases, and audit records afterward. Store backups off the application computer and restrict access because they contain operational records and account data. Do not commit backups to GitHub; the `backups/` folder is ignored.

The CLI tool writes to the machine where it runs. Railway application containers are replaceable and their local filesystem is not a durable backup destination. For Railway, enable the managed PostgreSQL backup/PITR features available to your plan, and maintain an offsite logical dump using Railway's private network from a dedicated backup job or an approved external TCP connection. Do not rely on a dump left only inside the web service container. See `RAILWAY-DEPLOYMENT.md`.

## Security hardening in this release

- Production startup rejects weak/default secrets, non-PostgreSQL databases, and insecure session-cookie configuration.
- Session cookies are HttpOnly and SameSite=Lax; production requires Secure cookies.
- Sessions use an eight-hour idle timeout. Password changes increment a per-user session version and invalidate prior sessions. Deactivated accounts are rejected by the user loader on the next request.
- CSRF protection remains enabled for state-changing forms and requests.
- Security headers include frame denial, MIME sniffing protection, referrer policy, and camera-only Permissions Policy. Authenticated pages are marked private/no-store.
- Audit events record action, actor, record, timestamp, request IP, and user agent when created in a web request. Admins can view the paginated read-only log. IP address and user agent are operational personal data; restrict access and follow an appropriate retention policy.
- Passwords created through the UI must be at least 12 characters and include letters and numbers. Existing password hashes remain valid until changed.

## Release preflight

After applying migrations, run the preflight check against the configured PostgreSQL database. It confirms database connectivity, the required schema tables, and that the database is at the current migration revision. It does not print the database URL or credentials.

```powershell
python -m scripts.release_preflight
```

## Automated tests

Install development requirements and run:

```powershell
pytest -q

# Optional: run real-PostgreSQL integration tests against a dedicated *_test database
$env:TEST_POSTGRES_URL = "postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/medvantage_test"
pytest -q tests/test_postgres_integration.py
```

The automated suite uses isolated SQLite databases for speed and includes service, route, report, audit, backup-tool, role-boundary, and critical-route tests. An optional real-PostgreSQL integration test is included; set `TEST_POSTGRES_URL` to a dedicated database ending in `_test` before running it. **That test drops and recreates MedVantage tables in the named database; never point it at production or Railway data.** SQLite tests do not prove PostgreSQL locking behavior. Before real deployment, also exercise concurrent receipts/adjustments and a full restore drill. See `RELEASE-CHECKLIST.md` for the functional and deployment acceptance checks.

## Railway deployment

See `RAILWAY-DEPLOYMENT.md` and `RELEASE-CHECKLIST.md`. The Dockerfile and `railway-start.sh` are configured for Railway's injected `PORT`; the start script performs secret-safe environment validation and starts Gunicorn with stdout/stderr logging. Railway's dashboard still requires the PostgreSQL variable reference, production secrets, pre-deploy migration, and `/health` readiness path. Follow the deployment guide exactly; do not override the Dockerfile start command.

## Important operational limitation

This is an inventory-management application, not a certified pharmacy system or clinical decision tool. It does not validate prescriptions, calculate doses, recommend treatments, or replace pharmacist judgment. Validate applicable Philippine regulatory, privacy, retention, and professional workflow requirements before real-world use.


## Release status

Milestone 6 adds release-readiness tests, a PostgreSQL release-preflight command, a non-root Docker image, a consolidated acceptance checklist, and migration `20261205_0005` for the purchase-order placement timestamp. The package has been statically checked, but this build environment could not install Flask dependencies or connect to a PostgreSQL server. Run `pytest -q`, `python -m scripts.release_preflight`, and the full release checklist on the local PostgreSQL workstation before considering a production release.
