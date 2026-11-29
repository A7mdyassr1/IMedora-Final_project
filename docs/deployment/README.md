# IMedora — Deployment (Docker Compose)

**Status (2026-11-27): static configuration only. Nothing here has been built or run yet** — the machine it was
written on has no Docker engine. The structure is pinned by `ai/tests/test_deployment_config.py` (text checks, not
a build). Follow "Runtime verification" below on a Linux host with Docker before calling it deployable.

The AI service on its own - runtime, configuration, secrets, dependency lock, image, provider connectivity,
health, shutdown, logging and rollback - is in [ai-service.md](ai-service.md).

## Services

| Service | Image | Network | Published | Notes |
|---|---|---|---|---|
| `database` | `postgres:16` | default | **no** | password from a secret file; `pg_isready` health check |
| `migrate` | `backend/Dockerfile` target `migrate` | default | no | one-shot `alembic upgrade head`; the backend waits for it to succeed |
| `backend` | `backend/Dockerfile` target `runtime` | default + `ai_internal` | `8000` | one uvicorn worker (Decision 7 ledger is per process); health `/health` |
| `ai` | `ai/Dockerfile` | `ai_internal` only | **no** | production mode, fail closed; health `/health/ready` |
| `ai-index` | `ai/Dockerfile` | none | no | profile `tools`: builds the document index into the `ai_index` volume |
| `frontend` | — | — | — | profile `frontend`; **no application exists yet** (empty scaffold, no Dockerfile) |

Volumes: `db_data` (database), `attachments` (uploaded photos; back up with the database), `ai_index` (document
index). Every application container runs as a non-root user with a read-only root filesystem, no capabilities and
`no-new-privileges`.

## One-time preparation (on the host, in the repository root)

Nothing below is ever committed: `deploy/secrets/`, `deploy/*/keys/`, `deploy/ai/models/` and `deploy/ai/.env` are
git-ignored and excluded from every image (`/.dockerignore`).

1. **Secrets** (`deploy/secrets/`, one value per file, no quotes):
   ```bash
   mkdir -p deploy/secrets
   openssl rand -base64 48 | tr -d '\n' > deploy/secrets/jwt_secret_key          # 32+ characters
   openssl rand -hex 24 | tr -d '\n' > deploy/secrets/postgres_password
   printf 'postgresql+psycopg2://imedora:%s@database:5432/imedora' "$(cat deploy/secrets/postgres_password)" \
     > deploy/secrets/database_url
   chmod 0444 deploy/secrets/*   # compose (non-swarm) bind-mounts these files with their host permissions;
                                 # the containers run as non-root users that must be able to read them
   ```
   The backend reads `JWT_SECRET_KEY` and `DATABASE_URL` from `/run/secrets` (`SECRETS_DIR`,
   `backend/app/core/config.py`); PostgreSQL reads `POSTGRES_PASSWORD_FILE`. No secret is an environment variable
   in compose, and nothing is interpolated from the root `.env`.
2. **Backend context-signing key pair** (Ed25519; the private key never leaves the backend):
   ```bash
   mkdir -p deploy/backend/keys deploy/ai/keys
   openssl genpkey -algorithm ed25519 -out deploy/backend/keys/backend_context_private.pem
   openssl pkey -in deploy/backend/keys/backend_context_private.pem -pubout -out deploy/ai/keys/backend_context_public.pem
   chmod 0444 deploy/backend/keys/backend_context_private.pem   # read by the backend's non-root user (uid 10002)
   ```
   Rotation: `docs/api/ai-service-contract.md` §6.
3. **AI configuration**: `cp deploy/ai/env.example deploy/ai/.env` and fill it in (LLM, embeddings). For a local LLM
   see `docs/ai/local-llm-configuration.md`. `DATA_PROVIDER=backend` (Decision 7) is the template default; the
   backend has `AI_DATA_CALLBACKS_ENABLED=true` in compose.
4. **Embedding model** (Hugging Face cache layout, mounted read-only at `/models`; never downloaded at runtime):
   copy a verified cache into `deploy/ai/models/`, e.g. `deploy/ai/models/hub/models--intfloat--multilingual-e5-small/…`,
   and set `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION` (the snapshot's 40-hex commit), `EMBEDDING_LOCAL_FILES_ONLY=true`
   and, for E5, `EMBEDDING_QUERY_PREFIX="query: "` / `EMBEDDING_DOCUMENT_PREFIX="passage: "`.
   **No embedding model is production-approved yet** (`ai/evaluation/xling/model_specs.py`, P18): choosing one is
   a human decision.
5. **Document index** (after steps 3–4): `docker compose --profile tools run --rm ai-index`. Until then the `ai`
   container refuses to start (the image's shipped index uses mock embeddings: `MOCK_RAG_INDEX`) — fail closed.

## Start

```bash
docker compose build
docker compose up -d database migrate backend ai
docker compose ps        # database healthy, migrate exited 0, backend + ai healthy
```

## Timeouts, workers and shutdown (aligned)

| Setting | Value | Why |
|---|---|---|
| backend `AI_SERVICE_TIMEOUT_SECONDS` | 30 | how long the backend waits for the AI |
| ai `AI_HTTP_AGENT_TIMEOUT_SECONDS` / `AI_HTTP_REQUEST_TIMEOUT_SECONDS` | 28 / 29 | the AI stops before the backend gives up |
| Decision 7 data token lifetime | min(60, 30) = 30 s | never outlives the backend's wait; revoked when the chat ends |
| AI agent workers | = `AI_HTTP_MAX_CONCURRENT_REQUESTS` (8) | an admitted request never queues for a worker (audit F-04) |
| backend graceful shutdown / `stop_grace_period` | 35 s / 40 s | Docker waits longer than uvicorn needs (audit F-07) |
| ai graceful shutdown / `stop_grace_period` | 30 s / 40 s | same |
| workers per process | backend 1, ai 1 | per-process ledgers: Decision 7 token ledger, AI replay cache |

## Runtime verification (pending — do this on Linux with Docker)

1. `docker compose config` succeeds (needs Compose v2.24+ for `env_file.required`).
2. `docker compose build` succeeds for `backend` (both targets) and `ai` (with the embedding packages).
3. `docker compose up -d …`: `migrate` exits 0; `backend` and `ai` become healthy; `ai` logs
   `production_guard=passed`.
4. `docker compose exec backend python -c "import os; print(os.listdir('/run/secrets'))"` lists only the two backend
   secrets; `docker compose exec ai env | grep -c -E 'JWT|DATABASE'` prints `0`.
5. Sign in through `POST /api/v1/auth/login`, ask `POST /api/v1/ai/chat` about a device as a technician: the backend
   log shows `AI data callback … outcome=allowed` lines and `ai_data_reads=<n>`; as a department user the answer
   has no hospital data and no data token is sent.
6. Upload an attachment, `docker compose restart backend`, download it again (persistent volume).
7. `docker compose stop` finishes without `SIGKILL` (graceful shutdown inside the grace periods).
8. `nc -z <host> 5432` from outside fails (database not published); the `ai` port is not reachable from the host.

## Known limits

- **One backend worker** while AI data callbacks are on. Several workers would fail closed (callbacks reaching a
  worker that did not mint the token are refused), not open. A shared ledger (database or Redis) is needed to scale.
- **No CI** and no image scanning yet.
- **Alembic** is installed from `database/requirements.txt`'s range (`>=1.13,<2.0`), not pinned: pin it once a
  version has run against PostgreSQL here.
- The `frontend` service is a placeholder until the web application exists.
