# IMedora AI service (Phase AI-11.2).
# Build from the REPOSITORY ROOT - the code is the `ai` package:
#     docker build -f ai/Dockerfile -t imedora-ai .
#
# - Production by default (AI_ENVIRONMENT=production): the guarded startup refuses mocks, missing keys,
#   an unusable document index... and the container exits instead of serving (fail closed).
# - Configuration comes from environment variables only (no .env is copied - see /.dockerignore).
# - Only the backend's PUBLIC verification key is mounted, read-only, at runtime; no key is baked in.
# - One uvicorn worker: replay protection is per process (ai/runtime/trust.py).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AI_ENVIRONMENT=production \
    AI_HTTP_HOST=0.0.0.0 \
    AI_HTTP_PORT=8100

# Provider SDKs, pinned (the same versions the project venv was tested with).
ARG AI_PROVIDER_PACKAGES="anthropic==2.3.0 openai==3.42.1"

WORKDIR /app
COPY ai/requirements.txt /app/ai/requirements.txt
RUN pip install -r /app/ai/requirements.txt ${AI_PROVIDER_PACKAGES}

COPY ai /app/ai

# Unprivileged user; the application files are read-only for it.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin imedora \
    && chmod -R a-w /app
USER 10001

EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health/live', timeout=2).status == 200 else 1)"]

CMD ["python", "-m", "ai.service"]
