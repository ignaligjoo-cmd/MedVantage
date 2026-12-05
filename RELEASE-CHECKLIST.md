# MedVantage 2.0 release checklist

## Before deployment

- [ ] GitHub repository root contains `Dockerfile`, `railway-start.sh`, `requirements.txt`, `wsgi.py`, `app/`, and `migrations/`.
- [ ] If the application files are nested under `/MedVantage`, set Railway Root Directory to `/MedVantage`; otherwise leave it at `/`.
- [ ] `.env`, secrets, local virtual environments, database dumps, and backup manifests are not committed.
- [ ] The target Railway project has a PostgreSQL service deployed and healthy.
- [ ] The web service references the PostgreSQL service's private `DATABASE_URL` variable.
- [ ] `SECRET_KEY` is unique and at least 32 characters.
- [ ] `ENVIRONMENT=production`, `COOKIE_SECURE=true`, and `APP_TIMEZONE=Asia/Manila` are set on the web service.
- [ ] `PORT` is not manually set; Railway provides it.
- [ ] Railway uses the included Dockerfile and has no overriding Start Command.
- [ ] Pre-deploy command is `flask --app app db upgrade`.
- [ ] Healthcheck path is `/health`.
- [ ] Any manually configured domain target port matches the app's runtime port.

## After deployment

- [ ] Build Logs show Dockerfile build success.
- [ ] Pre-deploy Logs show the migration command succeeded.
- [ ] Deploy Logs show the MedVantage startup line and Gunicorn is listening on `0.0.0.0:$PORT`.
- [ ] `/health` returns HTTP 200 and `database=connected`.
- [ ] `/health/live` returns HTTP 200.
- [ ] `/setup` allows creation of the first admin only while no users exist.
- [ ] Admin login and password change work.
- [ ] Each role can access only the intended pages and actions.
- [ ] Medicine create/edit/archive and barcode registration work.
- [ ] Camera scan over HTTPS and USB keyboard-wedge scan work.
- [ ] Batch receiving, stock adjustment, quarantine, stock movements, and FEFO dispensing work.
- [ ] Supplier and purchase-order workflows, including partial receiving, work.
- [ ] CSV, XLSX, and PDF report exports work.
- [ ] `python -m scripts.release_preflight` passes against the deployed PostgreSQL database.
- [ ] An offsite backup has been created and a restore drill completed on a scratch database.
- [ ] Managed PostgreSQL backups/PITR are enabled where available.

## Important

A 502 response means Railway's edge proxy cannot reach the web process. Check Build Logs, Pre-deploy Logs, Deploy Logs, Root Directory, Start Command, runtime `PORT`, and domain target port before changing application code. Never share secrets or full database URLs in support messages.
