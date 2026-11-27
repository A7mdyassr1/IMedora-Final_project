# IMedora backend API.
# Build from the REPOSITORY ROOT (it also carries the migrations):
#     docker build -f backend/Dockerfile -t imedora-backend .
#
# Two targets:
#   runtime (default)  the API: uvicorn app.main:app, ONE worker (the Decision 7 data-token ledger and call budget
#                      are per process - app/core/ai_data_access.py), non-root, read-only application files.
#   migrate            one-shot `alembic upgrade head` (database/migrations), run before the API starts.
#
# Configuration comes from environment variables only: no .env is copied (/.dockerignore), no secret is baked in.
# Required at runtime: DATABASE_URL, JWT_SECRET_KEY (32+ characters). Attachments are written to STORAGE_DIR, which
# must be a persistent volume. The AI context signing key is mounted read-only at runtime (never in the image).
#
# STATUS: written without a Docker engine on the authoring machine - not yet built or run (see
# docs/deployment/README.md, "Runtime verification").
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
# Runtime pins only: the test-only packages of requirements.txt (pytest) stay out of the image.
COPY backend/requirements.txt /tmp/requirements.txt
RUN grep -v -E '^\s*pytest(==|\s|$)' /tmp/requirements.txt > /tmp/runtime-requirements.txt \
    && pip install -r /tmp/runtime-requirements.txt \
    && rm /tmp/requirements.txt /tmp/runtime-requirements.txt \
    && useradd --system --uid 10002 --no-create-home --shell /usr/sbin/nologin imedora


# ---- one-shot migrations ----------------------------------------------------------------------------------
FROM base AS migrate
# database/requirements.txt range (alembic>=1.13,<2.0); pin it once a version has been tested against PostgreSQL.
RUN pip install "alembic>=1.13,<2.0"
COPY alembic.ini /app/alembic.ini
COPY database/migrations /app/database/migrations
RUN chmod -R a-w /app
USER 10002
CMD ["alembic", "upgrade", "head"]


# ---- the API ----------------------------------------------------------------------------------------------
FROM base AS runtime
ENV APP_ENV=production \
    LOG_JSON=true \
    STORAGE_DIR=/data/attachments
COPY backend/app /app/app
RUN chmod -R a-w /app \
    && mkdir -p /data/attachments && chown 10002:10002 /data/attachments
USER 10002

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"]

# One worker (see above). --timeout-graceful-shutdown stays below compose's stop_grace_period. uvicorn's own access
# log is off: app/core/request_logging.py writes one line per request without query values.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--no-server-header", "--no-access-log", "--timeout-graceful-shutdown", "35"]
