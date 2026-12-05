# IMedora backend image (B11).
#
# Build from the REPOSITORY ROOT, because the image also carries the database migrations
# (alembic.ini + database/migrations), which the one-shot `migrate` service runs:
#
#     docker build -f backend/Dockerfile -t imedora-backend .
#
# The image holds code only: no .env, no secrets, no attachments (see the root .dockerignore).
# Configuration comes from environment variables at run time (docs/deployment.md).

ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

# Dependencies first, so code changes do not reinstall them. Exact pins (backend/requirements*.txt).
RUN python -m venv /opt/venv
COPY backend/requirements.txt backend/requirements-migrations.txt /tmp/requirements/
RUN pip install -r /tmp/requirements/requirements.txt -r /tmp/requirements/requirements-migrations.txt \
    && rm -rf /tmp/requirements

WORKDIR /app
COPY alembic.ini ./alembic.ini
COPY database/migrations ./database/migrations
COPY backend/app ./backend/app
COPY backend/scripts ./backend/scripts

# An unprivileged user owns nothing but the attachments directory (a volume in compose), the
# folder of temporary import previews (B12; lost on restart, which only means "preview again") and
# the profile pictures (B14; a volume of its own in compose).
RUN useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin imedora \
    && mkdir -p /data/attachments /data/imports \
    && chown imedora /data/attachments \
    && chown imedora /data/imports && chmod 700 /data/imports \
    && mkdir -p /data/avatars && chown imedora /data/avatars && chmod 700 /data/avatars
USER imedora

# FORWARDED_ALLOW_IPS: uvicorn trusts X-Forwarded-For / -Proto only from these addresses (the reverse
# proxy). Compose sets it for its internal network, where the backend has no published port.
ENV APP_ENV=production \
    STORAGE_DIR=/data/attachments \
    IMPORT_DIR=/data/imports \
    AVATAR_DIR=/data/avatars \
    FORWARDED_ALLOW_IPS=127.0.0.1

WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# WEB_CONCURRENCY (uvicorn) sets the number of worker processes; default 1.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
