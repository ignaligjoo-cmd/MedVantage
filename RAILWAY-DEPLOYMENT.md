# Railway deployment — MedVantage 2.0

This release is packaged to run on Railway with the included Dockerfile, `railway-start.sh`, Gunicorn, Flask application factory, PostgreSQL/psycopg 3, and Flask-Migrate migrations. Railway still needs the database reference and production secrets entered in the service environment. Do not deploy with the sample `.env` values.

## 1. Confirm the GitHub repository layout

Railway must receive the folder that contains `Dockerfile`, `requirements.txt`, and `wsgi.py` together. The expected repository root is:

```text
MedVantage/
├── Dockerfile
├── railway-start.sh
├── requirements.txt
├── wsgi.py
├── config.py
├── app/
├── migrations/
└── scripts/
```

If those files appear directly on the GitHub repository's main page, keep Railway's **Root Directory** set to `/` (or leave it blank/default). If the repository instead contains a parent folder named `MedVantage` and the files are inside that folder, set **Service → Settings → Source → Root Directory** to `/MedVantage`.

Do not set the root directory to `app/`. The Dockerfile and requirements file must be in the selected root.

## 2. Create the Railway PostgreSQL service

1. Open the Railway project.
2. Select **New → Database → PostgreSQL**.
3. Wait until the PostgreSQL service is deployed and shows healthy.
4. Keep the database private. Do not create a public TCP proxy for normal application traffic.

Railway provides a private `DATABASE_URL` variable to services in the same project. In the web service, add a reference to that PostgreSQL service's `DATABASE_URL` rather than copying a public URL. See Railway's [PostgreSQL documentation](https://docs.railway.com/databases/postgresql).

## 3. Configure the MedVantage web service

Deploy the GitHub repository as a separate web service in the same Railway project.

Under **Service → Settings → Build**:

- Builder: **Dockerfile** (Railway also detects the root `Dockerfile` automatically).
- Dockerfile path: `Dockerfile` (only change this if you intentionally stored it elsewhere).
- Build command: leave blank.

Under **Service → Settings → Deploy**:

- Start command: leave blank so Railway uses the Dockerfile `CMD` and `railway-start.sh`.
- Pre-deploy command: `flask --app app db upgrade`
- Healthcheck path: `/health`
- Healthcheck timeout: `300` seconds (or increase it for a large existing database migration).
- Restart policy: `On Failure` with retries enabled, if the option is shown.

The pre-deploy migration runs before the new app container receives traffic. If it exits non-zero, Railway stops the deployment; read the pre-deploy logs and fix the reported problem rather than bypassing the migration. See Railway's [pre-deploy command documentation](https://docs.railway.com/deployments/pre-deploy-command).

The `/health` endpoint is a readiness check: it only returns HTTP 200 when PostgreSQL can answer a simple query. `/health/live` is a liveness-only endpoint and does not prove the database is ready. Use `/health` for Railway's deployment health check.

## 4. Add the web-service variables

Open **MedVantage web service → Variables** and add:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `COOKIE_SECURE` | `true` |
| `APP_TIMEZONE` | `Asia/Manila` |
| `SECRET_KEY` | A newly generated unique secret, at least 32 characters |
| `DATABASE_URL` | A Railway variable reference to the PostgreSQL service's `DATABASE_URL` |

Generate a secret in Windows PowerShell:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy that output directly into Railway's `SECRET_KEY` variable. Do not send it in chat, commit it to GitHub, or put it in a source file.

For `DATABASE_URL`, use Railway's **Add Reference** / variable reference control and select the PostgreSQL service and its `DATABASE_URL`. The textual reference commonly looks like this when the database service is named `Postgres`:

```text
${{Postgres.DATABASE_URL}}
```

The service name is case-sensitive and must match the actual database service name. If the service is named `medvantage-db`, for example, choose that service in the reference picker rather than typing `Postgres`.

Do not set `PORT` manually. Railway injects it at runtime and `railway-start.sh` binds Gunicorn to `0.0.0.0:$PORT`. The default process sizing is one Gunicorn worker with four threads, which is a conservative starting point for a small instance. Optional tuning variables are `WEB_CONCURRENCY` and `GUNICORN_THREADS`; leave them unset initially.

## 5. Verify source and networking settings

- Confirm the deployed source is the intended GitHub repository and branch.
- Confirm the Root Directory points to the folder containing the Dockerfile.
- Confirm there is no custom Start Command overriding the Dockerfile.
- Under Networking, generate a public domain for the web service.
- If a custom domain or generated domain has a manually configured target port, remove an incorrect hard-coded target port or make it match the port the app actually listens on. The app listens on Railway's injected `PORT`; it is not guaranteed to be `5000`.

Railway uses the Dockerfile's `CMD` when there is no Start Command override. Its public edge proxy must target the port the app listens on. See [Dockerfile deployment](https://docs.railway.com/builds/dockerfiles), [Start Commands](https://docs.railway.com/deployments/start-command), and [502 troubleshooting](https://docs.railway.com/networking/troubleshooting/application-failed-to-respond).

## 6. Deploy and create the first administrator

1. Trigger a new deployment from the GitHub branch.
2. Open the deployment logs. Confirm the image builds and the pre-deploy migration command exits successfully.
3. Confirm the application logs include a startup line similar to `MedVantage starting: environment=production, bind=0.0.0.0:<port>...`. The actual port value is assigned by Railway and will vary.
4. Wait for the health check to pass.
5. Open the generated Railway domain and visit `/setup`.
6. Create the first administrator account. Initial setup closes after the first user is created.
7. Sign in, then verify the dashboard, medicine catalog, barcode page, inventory, purchasing, reports, and user permissions.

After the first admin exists, `/setup` should no longer allow another initial account to be created. Use the user-management screen to create additional staff accounts.

## 7. Troubleshoot a 502 “Application failed to respond”

A 502 from Railway's Edge Proxy means it cannot communicate with the app process. It is not, by itself, proof that the database is broken. Check the exact deployment and runtime logs in this order:

1. **Build Logs:** make sure Railway reports that it detected/used the Dockerfile and that the image build completed.
2. **Pre-deploy Logs:** make sure `flask --app app db upgrade` succeeded. If it fails, check the database reference and migration error.
3. **Deploy Logs:** look for the `MedVantage starting:` line. If it is absent, the process may have failed before Gunicorn started. The start script prints safe, actionable messages for missing/invalid production variables without printing credentials.
4. **Root Directory:** make sure Railway's selected root contains `Dockerfile`, `requirements.txt`, and `wsgi.py`.
5. **Start Command:** clear any custom override; let the Dockerfile `CMD` run.
6. **Networking:** make sure the domain's target port is not hard-coded to a different port.
7. **Variables:** verify `ENVIRONMENT=production`, `COOKIE_SECURE=true`, a strong `SECRET_KEY`, and a valid private PostgreSQL `DATABASE_URL` reference.
8. **Readiness:** open `/health`. It should return `{"status":"ok","database":"connected"}`. `/health/live` returning `{"status":"alive"}` only confirms the web process answers requests.

Railway's official [Application Failed to Respond guide](https://docs.railway.com/networking/troubleshooting/application-failed-to-respond) explains the host/port and target-port checks. Share only sanitized log lines when asking for help; never share `SECRET_KEY`, `DATABASE_URL`, passwords, or tokens.

## 8. Database backups and recovery

Use more than one backup layer:

1. Enable Railway PostgreSQL managed backups and point-in-time recovery when available for the selected plan/service.
2. Maintain a separate offsite logical dump. `python -m scripts.db_backup` creates a custom-format dump and checksum manifest. Run it from a trusted backup worker with network access to the database, then upload the output to protected object storage.
3. Perform restore drills into a separate scratch database. Verify key table counts and sample medicine, batch, stock movement, purchase, receipt, dispensing, user, and audit records.

Do not store production backups only on the web service container filesystem. Railway containers are replaceable and their local filesystem is not a durable backup destination. The included backup command does not schedule backups or upload them to object storage.

For restore into an existing database, review the optional `--clean` flag carefully; it can replace objects represented in the backup. Remote restore is blocked by default. Prefer restoring to a new scratch database first.

## 9. Release gate

Before using MedVantage for real inventory operations:

- Run the automated test suite in an environment with dependencies installed: `pytest -q`.
- Run `python -m scripts.release_preflight` against the deployed PostgreSQL database after migrations.
- Confirm the database is at migration revision `20261205_0005`.
- Test login, password changes, deactivated-account behavior, and every role's page/action permissions.
- Test receiving, partial purchase receipts, adjustments, quarantine, and FEFO dispensing against PostgreSQL.
- Verify CSV, XLSX, and PDF report downloads.
- Create an offsite backup and restore it into a scratch database.

This package is configured for Railway, but no source package can guarantee a successful deployment without the user's actual Railway environment variables, database service, repository source/root directory, and deployment logs. The live deployment must be verified in the Railway project.
