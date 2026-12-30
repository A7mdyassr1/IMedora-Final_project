# IMedora backend API.
# Build from the REPOSITORY ROOT (it also carries the migrations):
#     docker build -f backend/Dockerfile -t imedora-backend .
#
# Two targets:
#   runtime (default)  the API: uvicorn app.main:app, ONE worker (the Decision 7 data-token ledger and call budget
#                      are per process - app/core/ai_data_access.py), non-root, read-only application files.
#   migrate            one-shot `alembic upgrade head` (database/migrations), run before the API starts; alembic
#                      comes from the exact pins in backend/requirements-migrations.txt (B11).
#
# Configuration comes from environment variables only: no .env is copied (/.dockerignore), no secret is baked in.
# Required at runtime: DATABASE_URL, JWT_SECRET_KEY (32+ characters). Attachments are written to STORAGE_DIR, which
# must be a persistent volume. The AI context signing key is mounted read-only at runtime (never in the image).
# B12/B14: import previews (IMPORT_DIR=/data/imports, temporary) and profile pictures (AVATAR_DIR=/data/avatars,
# persistent) are private folders of the API user; compose mounts a tmpfs and a volume there (the root is read-only).
#
# Builds with BuildKit (the default of Docker 23+ and Compose v2): the migration pins are bind-mounted, not copied,
# so the image's COPY set stays exactly the four lines ai/tests/test_deployment_config.py checks.
#
# STATUS: written without a Docker engine on the authoring machine - not yet built or run (see
# docs/deployment/README.md, "Runtime verification").
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
# Runtime pins only: the test-only packages of requirements.txt (pytest, pypdfium2) stay out of the image.
COPY backend/requirements.txt /tmp/requirements.txt
RUN grep -v -E '^\s*(pytest|pypdfium2)(==|\s|$)' /tmp/requirements.txt > /tmp/runtime-requirements.txt \
    && pip install -r /tmp/runtime-requirements.txt \
    && rm /tmp/requirements.txt /tmp/runtime-requirements.txt \
    && useradd --system --uid 10002 --no-create-home --shell /usr/sbin/nologin imedora


# ---- one-shot migrations ----------------------------------------------------------------------------------
FROM base AS migrate
# Exact pins (backend/requirements-migrations.txt: alembic, Mako). The migration chain ran with them on the disposable
# local integration test database (imedora_integration_test), a PostgreSQL 17.11 server (2026-12-08);
# a run in the container on postgres:17 is still pending (docs/deployment/README.md, "Runtime verification").
RUN --mount=type=bind,source=backend/requirements-migrations.txt,target=/tmp/requirements-migrations.txt \
    pip install -r /tmp/requirements-migrations.txt
COPY alembic.ini /app/alembic.ini
COPY database/migrations /app/database/migrations
RUN chmod -R a-w /app
USER 10002
CMD ["alembic", "upgrade", "head"]


# ---- the API ----------------------------------------------------------------------------------------------
FROM base AS runtime
ENV APP_ENV=production \
    LOG_JSON=true \
    STORAGE_DIR=/data/attachments \
    IMPORT_DIR=/data/imports \
    AVATAR_DIR=/data/avatars
COPY backend/app /app/app
RUN chmod -R a-w /app \
    && mkdir -p /data/attachments && chown 10002:10002 /data/attachments \
    && mkdir -p /data/imports /data/avatars && chown 10002:10002 /data/imports /data/avatars \
    && chmod 700 /data/imports /data/avatars
USER 10002

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# One worker (see above). --timeout-graceful-shutdown stays below compose's stop_grace_period. uvicorn's own access
# log is off: app/core/request_logging.py writes one line per request without query values.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--no-server-header", "--no-access-log", "--timeout-graceful-shutdown", "35"]
