# IMedora AI service (Phase AI-11.2; Deployment Preparation 2026-11-28).
# Build from the REPOSITORY ROOT - the code is the `ai` package:
#     docker build -f ai/Dockerfile -t imedora-ai .
#     docker build -f ai/Dockerfile --build-arg AI_WITH_EMBEDDINGS=false -t imedora-ai:no-embeddings .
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
# - Dependencies: ai/requirements*.txt (ranges) installed with the ai/constraints.txt lock (exact versions). The lock
#   has no hashes yet (generated offline from the tested venvs) - see the header of ai/constraints.txt.
# - No document index in the image (/.dockerignore): build it into the `ai_index` volume with the `ai-index` job.
#   Without one the service refuses to start in production (RAG_INDEX_MISSING) - fail closed.
# - The base image is referenced by tag; pin it by digest once it has been pulled and verified in an approved
#   environment.
# STATUS: built, and used for the document index; the service itself has not been started in Docker yet - see
# docs/deployment/README.md, "Runtime verification".
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AI_ENVIRONMENT=production \
    AI_HTTP_HOST=0.0.0.0 \
    AI_HTTP_PORT=8100 \
    AI_LOG_FORMAT=json \
    HF_HOME=/models \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

# Local embeddings on CPU (production refuses mock embeddings). false: an image without them.
ARG AI_WITH_EMBEDDINGS=true
ARG TORCH_INDEX_URL="https://download.pytorch.org/whl/cpu"

WORKDIR /app
COPY ai/requirements.txt ai/requirements-providers.txt ai/requirements-embeddings.txt ai/constraints.txt /app/ai/
# Runtime + provider SDKs, then (optionally) the embedding stack - every package held to the lock's version. The
# test tools (ai/requirements-dev.txt) are never installed here.
RUN pip install -r /app/ai/requirements.txt -r /app/ai/requirements-providers.txt -c /app/ai/constraints.txt \
    && if [ "${AI_WITH_EMBEDDINGS}" = "true" ]; then \
         pip install --extra-index-url "${TORCH_INDEX_URL}" -r /app/ai/requirements-embeddings.txt \
             -c /app/ai/constraints.txt; \
       fi \
    && pip check

COPY ai /app/ai

# Unprivileged user; the application files are read-only for it. Only the index directory is writable by it, so
# the `ai-index` job (docker-compose.yml) can rebuild the index in the `ai_index` volume (which copies this
# ownership when first created); the serving container mounts that volume read-only.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin imedora \
    && mkdir -p /app/ai/data/processed \
    && chmod -R a-w /app \
    && chown -R 10001:10001 /app/ai/data/processed \
    && chmod -R u+w /app/ai/data/processed
USER 10001

EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=3s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8100/health/ready', timeout=2).status == 200 else 1)"]

CMD ["python", "-m", "ai.service"]
