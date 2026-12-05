FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONFAULTHANDLER=1

WORKDIR /app

# psycopg's binary extra bundles the PostgreSQL client library; no system
# libpq build toolchain is needed in this image.
COPY requirements.txt .
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt \
    && groupadd --system medvantage \
    && useradd --system --gid medvantage --create-home medvantage

COPY --chown=medvantage:medvantage . .

USER medvantage
EXPOSE 5000

# The shell entrypoint validates required production variables without
# printing secrets, then execs Gunicorn so Railway can stop it cleanly.
CMD ["sh", "/app/railway-start.sh"]
