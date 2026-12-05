# Milestone 6 — Integration & Deployment Readiness

## Added

- Corrective Alembic migration `20261205_0005` adds `purchases.ordered_at`. The purchasing service already records this timestamp when a draft order is placed; the previous migration chain omitted the column, which would have caused a PostgreSQL error despite SQLite model-created tests passing.

- PostgreSQL release preflight command (`python -m scripts.release_preflight`) that checks connectivity, expected schema tables, and the current Alembic revision without printing credentials.
- Acceptance tests for viewer, inventory staff, and cashier permission boundaries.
- Optional PostgreSQL integration test for receiving, purchase receipt, and FEFO dispensing. It requires an isolated database ending in `_test` and recreates the app tables.
- Health endpoint/security-header test.
- Open-redirect regression test for the login `next` parameter.
- Unknown-barcode controlled not-found regression test.
- Consolidated functional and Railway release checklist.
- Non-root Docker image runtime and `.dockerignore` to keep secrets, backups, and development artifacts out of the build context.
- Replaced Bootstrap and Chart.js CDN dependencies with locally served utility styling, alert behavior, and canvas charts so the main UI and reports remain available without Wi-Fi.
- Changed the camera scanner to load its ZXing fallback only when the browser lacks native `BarcodeDetector`; that fallback still needs internet unless cached. USB barcode scanning remains fully local.
- More explicit Gunicorn process settings and environment-driven worker count.
- Split runtime dependencies (`requirements.txt`) from test-only development dependencies (`requirements-dev.txt`) so the production image does not install pytest.
- Updated Railway deployment notes to configure deployment settings in the dashboard and avoid legacy `railway.json` Config-as-Code.

## Verification boundaries

- Python syntax compilation: run during packaging.
- Jinja template parsing: run during packaging.
- Scanner JavaScript syntax: run during packaging.
- Migration revision chain consistency: statically checked.
- ZIP archive integrity: checked.
- Flask application and PostgreSQL integration: not executed in this build environment because Flask dependencies could not be downloaded and no PostgreSQL server/client is available.
- Railway deployment: prepared but not performed; it requires the user's Railway project, repository connection, service variables, and deployment action.

## Release gate

Run `pip install -r requirements-dev.txt`, `flask --app app db upgrade`, `pytest -q`, and `python -m scripts.release_preflight` on the PostgreSQL workstation. Complete `RELEASE-CHECKLIST.md` and restore a backup into a scratch database before live use.

## Railway deployment hardening follow-up

- Added `railway-start.sh` as the Docker runtime entrypoint. It validates the assigned port and production environment variables without printing secrets, then starts Gunicorn bound to `0.0.0.0:$PORT`.
- Reduced the default Gunicorn worker count to one and configured four threads as a conservative small-instance default; both values can be changed with `WEB_CONCURRENCY` and `GUNICORN_THREADS`.
- Enabled explicit Gunicorn access/error logs to stdout/stderr and graceful shutdown settings for easier Railway diagnostics.
- Added `/health/live` for liveness diagnostics while keeping `/health` as the database-aware readiness endpoint Railway should use before routing traffic.
- Added a safe warning to app logs when PostgreSQL readiness fails; no database URL or password is logged.
- Rewrote the Railway guide and checklist to clarify GitHub root-directory layout, Dockerfile selection, pre-deploy migrations, variable references, dynamic port handling, health check, first-admin setup, and 502 troubleshooting.
- Updated the README's migration list to include `20261205_0005`.
