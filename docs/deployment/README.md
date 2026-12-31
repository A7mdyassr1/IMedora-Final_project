# IMedora — Deployment (Docker Compose)

**Status (2026-11-27): static configuration only. Nothing here has been built or run yet** — the machine it was
written on has no Docker engine. The structure is pinned by `ai/tests/test_deployment_config.py` (text checks, not
a build). Follow "Runtime verification" below on a Linux host with Docker before calling it deployable.
The 2026-12-08 preparation pass (database health check over TCP, explicit first-start order, operator decisions) is
also static: none of it has been run. On 2026-12-24 the web app's container files were added and `docker-compose.yml` was
validated against the official Compose schema; still no image has been built.

The AI service on its own - runtime, configuration, secrets, dependency lock, image, provider connectivity,
health, shutdown, logging and rollback - is in [ai-service.md](ai-service.md).

## Services

| Service | Image | Network | Published | Notes |
|---|---|---|---|---|
| `database` | `postgres:16` | default | **no** | password from a secret file; `pg_isready` health check over TCP (see [PostgreSQL readiness](#postgresql-readiness-first-boot)) |
| `migrate` | `backend/Dockerfile` target `migrate` | default | no | one-shot `alembic upgrade head`; the backend waits for it to succeed |
| `backend` | `backend/Dockerfile` target `runtime` | default + `ai_internal` | `8000` | one uvicorn worker (Decision 7 ledger is per process); container health `/health` = **process only**, database via `/health/db` |
| `ai` | `ai/Dockerfile` | `ai_internal` only | **no** | production mode, fail closed; health `/health/ready` |
| `ai-index` | `ai/Dockerfile` | none | no | profile `tools`: builds the document index into the `ai_index` volume |
| `frontend` | `frontend/Dockerfile` (nginx, uid 101) | default | `3000` | profile `frontend`, not started by default; serves the web app and forwards `/api` to `backend` (`frontend/nginx.conf`); **not built or run yet** |

Volumes: `db_data` (database), `attachments` (uploaded photos; back up with the database), `ai_index` (document
index). Every application container runs as a non-root user, without capabilities and with `no-new-privileges`. All
except the one-off `ai-index` job also have a read-only root filesystem.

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
   ```
   File permissions: see [Secret and key permissions](#secret-and-key-permissions-host-validation-pending).
   Never make these files world-readable (no `chmod 0444` / `0644`).
   The backend reads `JWT_SECRET_KEY` and `DATABASE_URL` from `/run/secrets` (`SECRETS_DIR`,
   `backend/app/core/config.py`); PostgreSQL reads `POSTGRES_PASSWORD_FILE`. No secret is an environment variable
   in compose, and nothing is interpolated from the root `.env`.
2. **Backend context-signing key pair** (Ed25519; the private key never leaves the backend):
   ```bash
   mkdir -p deploy/backend/keys deploy/ai/keys
   openssl genpkey -algorithm ed25519 -out deploy/backend/keys/backend_context_private.pem
   openssl pkey -in deploy/backend/keys/backend_context_private.pem -pubout -out deploy/ai/keys/backend_context_public.pem
   ```
   The private key is read only by the backend (uid 10002). Never make it world-readable; see
   [Secret and key permissions](#secret-and-key-permissions-host-validation-pending).
   Rotation: `docs/api/ai-service-contract.md` §6.

   #### Secret and key permissions (host validation pending)

   Compose without swarm bind-mounts `secrets:` files and the key files with their **host** owner and mode. Docker
   does not remap them. Each container reads them as its own non-root user, so least privilege means each file is
   readable by its reader's uid only:

   | File | Read in the container by | Least-privilege target |
   |---|---|---|
   | `deploy/secrets/jwt_secret_key` | backend, uid **10002** (`backend/Dockerfile`) | owner 10002, mode `0400` |
   | `deploy/secrets/database_url` | backend and `migrate`, both uid **10002** | owner 10002, mode `0400` |
   | `deploy/backend/keys/backend_context_private.pem` | backend, uid **10002** | owner 10002, mode `0400` |
   | `deploy/ai/keys/backend_context_public.pem` | AI, uid **10001** (`ai/Dockerfile`); not secret, but integrity-critical | owner 10001, mode `0400` |
   | `deploy/secrets/postgres_password` | the `postgres` image's `postgres` user (not set by this repository) | owner = that user's uid, mode `0400` |
   | `deploy/ai/.env` | not mounted: the compose client reads it on the host (it can hold `LLM_API_KEY`) | the deploying account only, mode `0600` |

   Equivalent commands, run as root on the host after the files exist (generate `database_url` first, because
   it reads `postgres_password`):
   ```bash
   chown 10002 deploy/secrets/jwt_secret_key deploy/secrets/database_url deploy/backend/keys/backend_context_private.pem
   chown 10001 deploy/ai/keys/backend_context_public.pem
   chmod 0400 deploy/secrets/jwt_secret_key deploy/secrets/database_url \
              deploy/backend/keys/backend_context_private.pem deploy/ai/keys/backend_context_public.pem
   chmod 0600 deploy/ai/.env
   ```
   `postgres_password` is left out on purpose. Its reader's uid comes from the upstream image, not from this
   repository, so read it from the pulled image before setting the owner.

   **Pending (not validated anywhere):** these permissions have not been tested on a Linux host. Nobody has
   confirmed that each container can still read its file with exactly this ownership: at the first start, the
   backend and `migrate` must start, the database must initialize, and `ai` must pass `production_guard`. Nobody
   has confirmed it under rootless Docker or user-namespace remapping either, where host uids map differently. No
   host group scheme is proposed. If a container cannot read its file, fix the ownership for that file. Do not fall
   back to world-readable modes.
3. **AI configuration**: `cp deploy/ai/env.example deploy/ai/.env` and fill it in (LLM, embeddings). For a local LLM
   see `docs/ai/local-llm-configuration.md`. `DATA_PROVIDER=backend` (Decision 7) is the template default; the
   backend has `AI_DATA_CALLBACKS_ENABLED=false` in compose (the same default as the code), so no data token is sent
   and hospital-data questions are answered as unavailable. Document questions still work. Turning the callbacks on
   is a separate security decision.
4. **Embedding model** (Hugging Face cache layout, mounted read-only at `/models`; never downloaded at runtime):
   copy a verified cache into `deploy/ai/models/`, e.g. `deploy/ai/models/hub/models--intfloat--multilingual-e5-small/…`,
   and set `EMBEDDING_MODEL`, `EMBEDDING_MODEL_REVISION` (the snapshot's 40-hex commit), `EMBEDDING_LOCAL_FILES_ONLY=true`
   and, for E5, `EMBEDDING_QUERY_PREFIX="query: "` / `EMBEDDING_DOCUMENT_PREFIX="passage: "`.
   **No embedding model is production-approved yet** (`ai/evaluation/xling/model_specs.py`, P18): choosing one is
   a human decision.
5. **Document index**: built by a one-off job in "First start" below, after steps 3–4 and **before** `ai` is first
   started. The image ships no index (`/.dockerignore`), so without it the `ai` container refuses to start with
   `RAG_INDEX_MISSING` (fail closed).
6. **Operator decisions**: settle the items in [Operator decisions](#operator-decisions-before-the-first-start).

## Commands that start nothing (preparation, *unverified*)

These validate files and build images. They start no service container.

```bash
docker compose config --quiet                      # the file parses (Compose v2.24+ for env_file.required)
docker compose build                               # migrate, backend, ai (the default, profile-less services)
docker compose --profile tools build ai-index      # the index job's image is in profile "tools": build it too
docker compose --profile frontend build frontend   # the web app is in profile "frontend"
```

Build `ai` and `ai-index` from the same checkout: both come from `ai/Dockerfile`, and the index must be built with
the same code, embedding settings and package versions as the service that loads it.

## First start (these commands start containers, *unverified*)

Run in this order. Step 1 is the only one that writes the `ai_index` volume.

1. **Build the document index** (a one-off container: no network, writes the `ai_index` volume, removed after):
   ```bash
   docker compose --profile tools run --rm ai-index
   echo $?                                          # 0 = every document indexed; 1 = at least one failed
   ```
   The last lines are the job's summary, `added=<n> updated=0 skipped=0 removed=0 failed=0 chunks_added=<n>`.
   `failed` must be `0` and `added` / `chunks_added` greater than `0`.
2. **Verify the index** (reads the volume, loads no model, writes nothing):
   ```bash
   docker compose --profile tools run --rm ai-index python -m ai.services.rag.ingest --verify
   ```
   Expected: `OK index chunks=<n> documents=<n> dimensions=<n> manifest=verified embedder=<id>`, exit code 0. The
   `embedder` must name the configured local model and revision. It must never begin with `mock`: the service
   refuses such an index (`MOCK_RAG_INDEX`). `INDEX INVALID: …` with exit code 1 means rebuild (step 1).
3. **Database, migrations, API:**
   ```bash
   docker compose up -d database migrate backend
   docker compose ps                                # database healthy, migrate exited 0, backend healthy
   curl -fsS http://127.0.0.1:8000/health/db        # {"status":"ok","database":"up"}
   ```
   `backend` "healthy" only means its process answers `/health` (see [Backend health](#backend-health)).
4. **First organization, hospital and administrator** (once per installation; step 3 must have succeeded):
   ```bash
   docker compose run --rm backend python -m app.bootstrap
   ```
   It asks for the names, codes and email, and for the password twice (not shown). Details, automation and failures:
   [First administrator](#first-administrator-once-per-installation).
5. **AI service** (only after steps 1–2 succeeded):
   ```bash
   docker compose up -d ai
   docker compose ps ai                             # healthy once /health/ready answers 200
   docker compose logs ai | grep production_guard   # production_guard=passed
   ```
6. **Web app** (optional; needs the backend from step 3):
   ```bash
   docker compose --profile frontend up -d frontend
   curl -fsS http://127.0.0.1:3000/api/v1/health    # answered by the backend through the web container
   ```
   Then open `http://<host>:3000` and sign in as the administrator of step 4.

**If indexing fails:**

- **Do not start `ai`.** Without a valid index it exits with `RAG_INDEX_MISSING` and, because of
  `restart: unless-stopped`, restarts in a loop until stopped (`docker compose stop ai`).
- A **non-zero exit with a traceback and no summary line** usually means a refused configuration (for example
  missing `deploy/ai/.env`, a mock or incomplete `EMBEDDING_*`, or no model under `deploy/ai/models`). The image
  sets `AI_ENVIRONMENT=production` (do not override it in `deploy/ai/.env`), and in that mode the job refuses mock
  embeddings before it writes anything. Fix the configuration and run step 1 again.
- **Exit code 1 with `FAILED <file>: <error>` lines**: the other documents were indexed and **the index was saved
  without the failed files**. Fix or remove those files, then run step 1 again (`--rebuild` re-embeds
  everything). Do not serve an index that has failures.
- Always re-run step 2 before starting `ai`.
- The `ai-index` service's command is `--rebuild`, so every run replaces the whole index. Before rebuilding an
  index that is in use, see [ai-service.md §12](ai-service.md#12-rollback-updates-and-security-before-production)
  (keep the previous volume during the rollback window).

## First administrator (once per installation)

`python -m app.bootstrap` (`backend/app/bootstrap.py`) creates the first organization, its first hospital, the four
standard roles and one administrator, in a single transaction. Nothing runs it automatically and no HTTP route reaches
it: it needs access to the Docker host. The command was tested against PostgreSQL 17.11 without Docker; running it in
the container is *unverified*.

- **It works only on an uninitialized database.** If any organization or administrator exists, even an inactive one, it
  changes nothing and exits with 1. Two runs at the same time initialize once. Further hospitals and users are added
  in the application, by the administrator.
- **Password:** 10 to 128 characters. It is asked for in the terminal and is never an option of the command, because
  options end up in the shell history. It is never printed; the database keeps only its Argon2 hash.
- **Automation** (no terminal): pass the password through the environment by name only, so its value is not on a
  command line, and unset it afterwards. While the container runs, its environment can be read by anyone with access to
  Docker on the host, so prefer the prompt.
  ```bash
  read -rs IMEDORA_BOOTSTRAP_PASSWORD && export IMEDORA_BOOTSTRAP_PASSWORD
  docker compose run --rm -T -e IMEDORA_BOOTSTRAP_PASSWORD backend python -m app.bootstrap \
    --organization-name "City Health" --organization-code CITY \
    --hospital-name "City Main Hospital" --hospital-code CITY-MAIN \
    --admin-name "Admin Name" --admin-email admin@example.org
  unset IMEDORA_BOOTSTRAP_PASSWORD
  ```
- **Exit codes:** 0 initialized; 1 refused or failed, nothing changed; 2 missing or invalid input. Once the data is saved
  the result is always 0, also after Ctrl+C or when the console cannot show a name. If the connection ends while the
  data is being saved, the command says that the result is not known (exit code 1): run it again. It refuses if the
  first run had succeeded.

## Normal start, stop and restart (*unverified*)

```bash
docker compose up -d database migrate backend ai   # never runs ai-index (profile "tools", not a dependency)
docker compose --profile frontend up -d frontend   # the web app, if used
docker compose restart backend ai
docker compose stop
```

Indexing is **never** part of a normal start or restart: `ai` mounts the existing `ai_index` volume read-only.
Run the index job (and the verify step) again only when the documents, `EMBEDDING_*` settings, the embedding model
or the embedding packages change. Then restart `ai`, which reads the index at startup.

## PostgreSQL readiness (first boot)

The `database` health check is `pg_isready -h 127.0.0.1 -U imedora -d imedora`, so it tests **TCP** on the
container's loopback interface.

On the first boot (empty `db_data` volume), the official image's entrypoint runs `initdb` and then starts a
**temporary** server with `listen_addresses=''`. That server listens on the Unix socket only. The entrypoint creates
the `imedora` role and database, stops the temporary server, and then starts the real server, which listens on TCP
(`listen_addresses='*'` in the image's configuration). The earlier check, `pg_isready` without `-h`, used the Unix
socket. It could report healthy against the temporary server, so `migrate` could start while that server was about
to stop. Over TCP the check only succeeds once the real server runs. Later boots skip initialization, and the check
behaves the same way.

The check allows 10 retries at 10 s intervals. `pg_isready` checks that the server accepts connections; it does not
check the password. The password is checked by `migrate` and by `/health/db`. This behaviour is taken from the
upstream entrypoint and has **not** been observed on a running container here (runtime verification, step 3).

## Backend health

- The backend image's `HEALTHCHECK` calls `GET /health`, which never touches the database. A `healthy` backend
  container means only that **the API process answers**.
- **Database readiness** is a separate endpoint: `GET /health/db` returns `200 {"status":"ok","database":"up"}`,
  or `503 {"status":"unavailable","database":"unreachable"}`. The API also starts when the database is unreachable
  at that moment: it logs an error and reports the problem through `/health/db`. Use `/health/db` for monitoring
  and for any check that needs the database.
- Compose starts `backend` only after `database` is healthy and `migrate` has exited 0.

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
2. `docker compose build` succeeds for `backend` (both targets) and `ai` (with the embedding packages), and
   `docker compose --profile tools build ai-index` succeeds.
3. "First start" above, on **empty** volumes: the index job exits 0 with `failed=0`; `--verify` prints `OK … manifest=verified`;
   `database` turns healthy only **after** its log shows `PostgreSQL init process complete; ready for start up.`,
   and `migrate` starts after that and exits 0; `backend` and `ai` become healthy; `/health/db` returns 200; `ai`
   logs `production_guard=passed`.
4. `docker compose exec backend python -c "import os; print(os.listdir('/run/secrets'))"` lists only the two backend
   secrets; `docker compose exec ai env | grep -c -E 'JWT|DATABASE'` prints `0`.
5. Sign in through `POST /api/v1/auth/login`, ask `POST /api/v1/ai/chat` about a device as a technician: with the
   default (`AI_DATA_CALLBACKS_ENABLED=false`) the answer has no hospital data, the backend log has no
   `AI data callback` line, and no data token is sent. Only where the callbacks were approved and turned on: the log
   shows `AI data callback … outcome=allowed` lines and `ai_data_reads=<n>`, and a department user still gets no
   hospital data and no data token.
6. Upload an attachment, `docker compose restart backend`, download it again (persistent volume).
7. `docker compose stop` finishes without `SIGKILL` (graceful shutdown inside the grace periods).
8. `nc -z <host> 5432` from outside fails (database not published); the `ai` port is not reachable from the host.

## Known limits

- **One backend worker** while AI data callbacks are on. Several workers would fail closed (callbacks reaching a
  worker that did not mint the token are refused), not open. A shared ledger (database or Redis) is needed to scale.
- **No CI** and no image scanning yet.
- **Alembic** is pinned in the `migrate` image from `backend/requirements-migrations.txt` (`alembic==1.20.1`,
  `Mako==1.4.3`). `database/requirements.txt` keeps the database team's range (`alembic>=1.13,<2.0`, which includes
  1.20.1), and the image does not use it. The chain `0001 → 0006` ran with these pins against the disposable local
  test database (`imedora_integration_test`, 2026-12-08). That server is **PostgreSQL 17.11** (read with
  `SHOW server_version`, 2026-12-08), so the run on `postgres:16`, the version the compose file uses, is still open
  (see "Operator decisions").
- The `frontend` image has not been built or run. Its nginx forwards `/api` for the web app only; it is not the deferred
  general reverse proxy and does not end TLS.

## Operator decisions before the first start

These choices are left to the operator. The repository sets no production value for them, and the compose topology
stays as it is.

| Item | Current state (from the files) | Decision needed |
|---|---|---|
| `CORS_ORIGINS` | Not set in compose. The backend default is `http://localhost:3000` (`backend/app/core/config.py`). With `APP_ENV=production`, `*` is refused. The Flutter app is not a browser and needs no entry. | None for the `frontend` service: it forwards `/api`, so the browser sees one origin. If the web app is served from another address, set the exact origin(s) (`scheme://host[:port]`) through the backend's `environment:` allowlist or an override file. |
| `API_DOCS_ENABLED` | Not set in compose, so the default `true` applies: `/docs`, `/redoc` and `/openapi.json` are served on the published port 8000. | Decide whether people who can reach port 8000 may browse the API description. If not, set `API_DOCS_ENABLED=false` for the backend. |
| Ollama connectivity | `ai` is only on `ai_internal`, and compose defines no `extra_hosts`. Inside the container, `localhost` is the container itself. Ollama listens on `127.0.0.1:11434` by default, which containers cannot reach. | Choose host Ollama (an override with `host.docker.internal:host-gateway`, Ollama bound to a reachable address and firewalled) or an Ollama container on `ai_internal`. Then set `LLM_BASE_URL` in `deploy/ai/.env`. Details and caveats: [ai-service.md §7](ai-service.md#7-provider-connectivity). |
| PostgreSQL 16 migration validation | The migration chain has not been run against `postgres:16` (see "Known limits"). The image tag is `postgres:16`, not pinned by digest. | Run "First start" step 3 on an empty `db_data` volume in staging and confirm that `migrate` exits 0 at head `0006_phase6_hardening`. Then decide whether to pin the image by digest. |
| Linux permissions of secrets and keys | Compose (non-swarm) bind-mounts these files with their host owner and mode. The documented target is owner-only read for each reader's uid: backend 10002, AI 10001, and the `postgres` image user ([Secret and key permissions](#secret-and-key-permissions-host-validation-pending)). That target is **not validated** on a host. | Apply it on the Linux host and confirm that every container still starts (runtime verification). Never use world-readable modes. Never place the private key where the `ai` service can mount it. Keep `deploy/` out of backups that are less protected than the database. |
| HTTP only, no TLS | The backend publishes `8000:8000` on every host interface over plain HTTP. No reverse proxy is wired (the Nginx proxy is deferred by owner decision Q1(a)), and uvicorn trusts no `X-Forwarded-*` headers. Passwords, JWTs and hospital data cross the network unencrypted. | Accept it only on a trusted, isolated network, or terminate TLS before the backend (outside this compose file). Restrict who can reach port 8000 with a host firewall. |
