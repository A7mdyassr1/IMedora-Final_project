# IMedora AI service (Phase AI-11.2).
# Build from the REPOSITORY ROOT - the code is the `ai` package:
#     docker build -f ai/Dockerfile -t imedora-ai .
#
# - Production by default (AI_ENVIRONMENT=production): the guarded startup refuses mocks, missing keys,
#   an unusable document index... and the container exits instead of serving (fail closed).
# - Configuration comes from environment variables only (no .env is copied - see /.dockerignore).
# - Only the backend's PUBLIC verification key is mounted, read-only, at runtime; no key is baked in.
# - One uvicorn worker: replay protection is per process (ai/runtime/trust.py).
# - Local embeddings: sentence-transformers on CPU torch (pinned: the versions the candidate index was built and
#   smoke-tested with). The model itself is NOT in the image: mount it read-only at /models (HF_HOME) and set
#   EMBEDDING_MODEL / EMBEDDING_MODEL_REVISION / EMBEDDING_LOCAL_FILES_ONLY=true (deploy/ai/env.example).
#   HF_HUB_OFFLINE / TRANSFORMERS_OFFLINE stop any runtime download.
# STATUS: this version has not been built or run (no Docker engine on the authoring machine) - see
# docs/deployment/README.md, "Runtime verification".
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AI_ENVIRONMENT=production \
    AI_HTTP_HOST=0.0.0.0 \
    AI_HTTP_PORT=8100 \
    HF_HOME=/models \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

# Provider SDKs, pinned (the same versions the project venv was tested with).
ARG AI_PROVIDER_PACKAGES="anthropic==2.3.0 openai==3.42.1"
# Local embeddings on CPU (production refuses mock embeddings). Set to "" to build an image without them.
ARG AI_EMBEDDING_PACKAGES="torch==2.15.0 sentence-transformers==6.3.0"
ARG TORCH_INDEX_URL="https://download.pytorch.org/whl/cpu"

WORKDIR /app
COPY ai/requirements.txt /app/ai/requirements.txt
# The test runner (pytest) stays out of the image.
RUN grep -v -E '^[[:space:]]*pytest' /app/ai/requirements.txt > /tmp/runtime-requirements.txt \
    && pip install -r /tmp/runtime-requirements.txt ${AI_PROVIDER_PACKAGES} \
    && if [ -n "${AI_EMBEDDING_PACKAGES}" ]; then \
         pip install --extra-index-url "${TORCH_INDEX_URL}" ${AI_EMBEDDING_PACKAGES}; \
       fi \
    && rm /tmp/runtime-requirements.txt

COPY ai /app/ai

# Unprivileged user; the application files are read-only for it. Only the index directory is writable by it, so
# the `ai-index` job (docker-compose.yml) can rebuild the index in the `ai_index` volume (which copies this
# ownership when first created); the serving container mounts that volume read-only.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin imedora \
    && chmod -R a-w /app \
    && chown -R 10001:10001 /app/ai/data/processed \
    && chmod -R u+w /app/ai/data/processed
USER 10001

EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health/ready', timeout=2).status == 200 else 1)"]

CMD ["python", "-m", "ai.service"]
