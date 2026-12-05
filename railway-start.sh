#!/bin/sh
# Railway production entrypoint. Keep all diagnostics free of secrets.
set -eu

APP_ENV="$(printf '%s' "${ENVIRONMENT:-development}" | tr '[:upper:]' '[:lower:]')"
PORT_VALUE="${PORT:-5000}"
WORKERS="${WEB_CONCURRENCY:-1}"
THREADS="${GUNICORN_THREADS:-4}"

case "$PORT_VALUE" in
  ''|*[!0-9]*)
    echo "FATAL: PORT must be a numeric TCP port supplied by Railway." >&2
    exit 1
    ;;
esac
if [ "$PORT_VALUE" -lt 1 ] || [ "$PORT_VALUE" -gt 65535 ]; then
  echo "FATAL: PORT must be between 1 and 65535." >&2
  exit 1
fi

case "$WORKERS" in
  ''|*[!0-9]*) echo "FATAL: WEB_CONCURRENCY must be a positive integer." >&2; exit 1 ;;
esac
case "$THREADS" in
  ''|*[!0-9]*) echo "FATAL: GUNICORN_THREADS must be a positive integer." >&2; exit 1 ;;
esac
if [ "$WORKERS" -lt 1 ] || [ "$THREADS" -lt 1 ]; then
  echo "FATAL: WEB_CONCURRENCY and GUNICORN_THREADS must be positive integers." >&2
  exit 1
fi

if [ "$APP_ENV" = "production" ]; then
  SECRET_VALUE="${SECRET_KEY:-}"
  if [ "${#SECRET_VALUE}" -lt 32 ] || [ "$SECRET_VALUE" = "local-development-only-not-for-production" ]; then
    echo "FATAL: Set a unique SECRET_KEY of at least 32 characters in Railway Variables." >&2
    exit 1
  fi
  case "$(printf '%s' "${COOKIE_SECURE:-false}" | tr '[:upper:]' '[:lower:]')" in
    true) ;;
    *) echo "FATAL: Set COOKIE_SECURE=true for production." >&2; exit 1 ;;
  esac
  case "${DATABASE_URL:-}" in
    postgres://*|postgresql://*|postgresql+psycopg://*) ;;
    *) echo "FATAL: DATABASE_URL must reference the Railway PostgreSQL service." >&2; exit 1 ;;
  esac
fi

printf '%s\n' "MedVantage starting: environment=${APP_ENV}, bind=0.0.0.0:${PORT_VALUE}, workers=${WORKERS}, threads=${THREADS}"
exec gunicorn \
  --worker-class gthread \
  --workers "$WORKERS" \
  --threads "$THREADS" \
  --timeout 120 \
  --graceful-timeout 30 \
  --keep-alive 5 \
  --max-requests 1000 \
  --max-requests-jitter 100 \
  --access-logfile - \
  --error-logfile - \
  --capture-output \
  --log-level info \
  --bind "0.0.0.0:${PORT_VALUE}" \
  wsgi:app
