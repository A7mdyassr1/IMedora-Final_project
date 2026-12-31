# IMedora — Deployment (Docker Compose)

**Status (2026-12-31): runs on one Windows computer with Docker Desktop.** The images are built; `database`, `backend` and
`frontend` are healthy, `migrate` finished at `0012_stock_ledger`, the first administrator was created and the document index was
built. **Not done yet:** starting `ai`, a real restore, a Linux host. Parts of this page marked *unverified* or pending mean
exactly that. Current state: [GRADUATION_STATUS.md](../release/GRADUATION_STATUS.md).

## Compose files

| File | Use |
|---|---|
| `docker-compose.yml` | always |
| `docker-compose.local.yml` | the language model runs in Ollama on this computer, outside Docker |
| `docker-compose.app-role.yml` | **in use since 31 December 2026, never leave it out**: the API connects as a restricted database role; see [Restricted database role](#restricted-database-role) |
| `docker-compose.tunnel.yml` | the web app on an owned domain; see [Domain](#domain-cloudflare-tunnel). Not started yet |
| `docker-compose.ai-data.yml` | the assistant may read hospital data; local environment only, after [the checks](#before-turning-on-hospital-data) |

Set the list once per PowerShell window, in this folder, before any command of this page. `;` separates the files on Windows,
`:` on Linux:

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
```

> **Warning:** without `docker-compose.app-role.yml`, `docker compose up` recreates the backend with the database **superuser**
> connection, without any error. This also happens with a command that names only `frontend`, which depends on the backend.
> Only the first start of a **new, empty** installation uses the list without it, because the role does not exist yet.

The project name is fixed (`imedora`), so the volumes are always `imedora_db_data`, `imedora_attachments`,
`imedora_avatars` and `imedora_ai_index`, whatever the folder is called. **`docker compose down -v` deletes them.**

The AI service on its own - runtime, configuration, secrets, dependency lock, image, provider connectivity,
health, shutdown, logging and rollback - is in [ai-service.md](ai-service.md).

## Services

| Service | Image | Network | Published | Notes |
|---|---|---|---|---|
| `database` | `postgres:17` | default | **no** | password from a secret file; `pg_isready` health check over TCP (see [PostgreSQL readiness](#postgresql-readiness-first-boot)) |
| `migrate` | `backend/Dockerfile` target `migrate` | default | no | one-shot `alembic upgrade head`; the backend waits for it to succeed |
| `backend` | `backend/Dockerfile` target `runtime` | default + `ai_internal` | `127.0.0.1:18000` | one uvicorn worker (Decision 7 ledger is per process); container health `/health/db` = process and database |
| `ai` | `ai/Dockerfile` | `ai_internal` only | **no** | production mode, fail closed; health `/health/ready` |
| `ai-model` | the `ai` image | `ai_internal` | no | only with `docker-compose.local.yml`: loads the Ollama model and keeps it loaded; `ai` starts after it |
| `ai-index` | the `ai` image | none | no | profile `tools`: builds the document index into the `ai_index` volume |
| `frontend` | `frontend/Dockerfile` (nginx, uid 101) | default | `127.0.0.1:13000` | profile `frontend`, not started by default; serves the web app and forwards `/api` to `backend` (`frontend/nginx.conf`) |

Volumes: `db_data` (database), `attachments` (uploaded photos) and `avatars` (profile pictures), both to be backed up with
the database, and `ai_index` (document index). Every application container runs as a non-root user, without capabilities and with `no-new-privileges`. All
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
   a human decision. `intfloat/multilingual-e5-small` is accepted for **local testing only** (owner decision, 2026-12-26).
5. **Document index**: built by a one-off job in "First start" below, after steps 3–4 and **before** `ai` is first
   started. The image ships no index (`/.dockerignore`), so without it the `ai` container refuses to start with
   `RAG_INDEX_MISSING` (fail closed).
6. **Operator decisions**: settle the items in [Operator decisions](#operator-decisions-before-the-first-start).

## Commands that start nothing (preparation, *unverified*)

These validate files and build images. They start no service container.

```bash
docker compose config --quiet                      # the file parses (Compose v2.24+ for env_file.required)
docker compose build backend                       # one at a time: building needs more memory than running
docker compose build migrate
docker compose build ai                            # ai-index and ai-model run this same image
docker compose --profile frontend build frontend   # the web app is in profile "frontend"
```

`ai-index` has no build of its own: the index must be built with the same code, embedding settings and package versions
as the service that loads it. Always use `config --quiet`: without it the command prints `LLM_API_KEY`.

## First start (these commands start containers, *unverified*)

**Only for a new, empty installation, never for the existing one.** Here `COMPOSE_FILE` is
`docker-compose.yml;docker-compose.local.yml`. After step 6, switch to the [restricted database role](#restricted-database-role).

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
   curl -fsS http://127.0.0.1:18000/health/db       # {"status":"ok","database":"up"}
   ```
   `backend` "healthy" means that the API answers and reaches the database (see [Backend health](#backend-health)).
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
   curl -fsS http://127.0.0.1:13000/api/v1/health   # answered by the backend through the web container
   ```
   Then open `http://127.0.0.1:13000` on this computer and sign in as the administrator of step 4.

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

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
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

- In Compose, a `healthy` backend means that the API answers **and reaches the database**: the health check calls
  `GET /health/db`. Docker does not restart an unhealthy container; `frontend` waits for a healthy backend at the start.
- The image's own `HEALTHCHECK`, used without Compose, calls `GET /health`, which never touches the database.
- **Database readiness** is a separate endpoint: `GET /health/db` returns `200 {"status":"ok","database":"up"}`,
  or `503 {"status":"unavailable","database":"unreachable"}`. The API also starts when the database is unreachable
  at that moment: it logs an error and reports the problem through `/health/db`. Use `/health/db` for monitoring
  and for any check that needs the database.
- Compose starts `backend` only after `database` is healthy and `migrate` has exited 0.

## Local model server

With `docker-compose.local.yml`, `ai` reaches Ollama on this computer as `http://host.docker.internal:11434/v1`
(`LLM_BASE_URL` in `deploy/ai/.env`). Ollama listens on `127.0.0.1` by default. **Whether a container reaches it there is
not verified**, so test it first, before any build:

```powershell
docker run --rm curlimages/curl -sS -m 10 http://host.docker.internal:11434/api/version
```

A version number means it works. If it fails, stop and choose another way, such as Ollama in a container on
`ai_internal`. Do not set `OLLAMA_HOST=0.0.0.0`: it can open the model to the network without a password.

**Loading time.** Loading the model took about 40 s in a native test, and the backend waits 30 s for an answer. The timeouts
stay as they are, because the data token and the shutdown depend on them. Instead, `ai-model` loads the model before `ai`
starts and renews it every 4 minutes. About 10 minutes after it stops, Ollama frees the memory. If Ollama is not running,
`docker compose up` reports `ai-model` as unhealthy and does not start `ai`; the database, API and web app are not
affected. If Ollama stops later, `ai-model` turns unhealthy and loads the model again when Ollama is back.
`docker compose logs ai-model` shows the reason.

## Before turning on hospital data

`AI_DATA_CALLBACKS_ENABLED` is `false` in `docker-compose.yml`, and only `docker-compose.ai-data.yml` turns it on. Use that
file only on a local environment, after all of this has passed on the version that will run:

1. **Automated tests with a database**, on the disposable test server (`docs/database/test-database-setup.md`):
   `tests/test_ai_token.py` and `tests/test_ai_chat_api.py`, with no skipped test. They cover read-only access, the list of
   allowed routes, other hospitals and organizations, department users, expired and reused tokens.
2. **By hand in Docker**, with synthetic data only: create two hospitals, and a technician and a department user in the first.
   Add the file, then ask about a device of each hospital.
   - Technician, own hospital: the answer uses the device's data, and the backend log shows
     `AI data callback … outcome=allowed`.
   - Technician, other hospital: no data of that device.
   - Department user: no hospital data, and no `AI data callback` line.

If any check fails, remove the file from the command and start the backend again.

## Resource limits and logs

| Service | Memory | CPUs |
|---|---|---|
| `database` | 512 MB | 2 |
| `backend` | 512 MB | 2 |
| `ai`, and the one-off `ai-index` | 2.5 GB | 4 |
| `migrate` (one-off) | 256 MB | 1 |
| `frontend` | 128 MB | 1 |
| `ai-model` | 128 MB | 0.5 |

These are estimates; correct them with `docker stats --no-stream`. A container that needs more memory than its limit can be
stopped by Docker (`docker inspect` then shows `OOMKilled: true`). Do not run `ai-index` while `ai` runs on a small machine.
Each container keeps at most three log files of 10 MB.

## Backup and restore

```powershell
powershell -ExecutionPolicy Bypass -File deploy\backup.ps1
powershell -ExecutionPolicy Bypass -File deploy\check-backup.ps1 -Backup D:\imedora\backups\docker\<time>
```

- **`backup.ps1`** stops only the backend for a few seconds, so that database and files match, and starts it again. It saves the
  database (`imedora.dump`), the attachments, avatars and document index (`files.tar.gz`), the row counts and SHA-256 hashes.
- **`check-backup.ps1`** restores the dump into a throwaway container without network or volume, compares the row count of every
  table, checks that every attachment is in the archive, and removes that container. The running installation is not touched.
- **Not in the backup:** `deploy/secrets/`, `deploy/*/keys/` and `deploy/ai/.env`. Keep a copy in a safe place of your own. Without
  the keys the data can still be restored, with new secrets; everyone then signs in again.

**State on 31 December 2026:** the current, proven backup is `D:\imedora\backups\docker\20261231-173350`: 35 tables restored with equal
row counts, 4 attachments. It holds the separate demo passwords (as hashes) and the rights of the restricted role. The one before,
`20261231-171554-before-app-role`, is older than both changes: after a restore from it the old shared password works again.

**A copy outside this PC.** A backup on the same disk does not survive the loss of the PC, and it holds names, e-mail addresses
and password hashes. Copy the backup folder, and separately `deploy/secrets`, `deploy/*/keys` and `deploy/ai/.env`, to a USB
drive encrypted with BitLocker To Go (right-click the drive, *Turn on BitLocker*). Keep its recovery key somewhere else. Compare
afterwards: `Get-ChildItem E:\<folder> | Get-FileHash` against `SHA256.txt`.

**Real restore**, after a loss: only into an installation with an **empty** database, and never over a running one.

1. Start `database` alone and copy the dump in.
2. Create the role that the backup refers to. Without it the restore stops with `role "imedora_app" does not exist`:
   `docker compose exec database psql -U imedora -d imedora -c "CREATE ROLE imedora_app NOLOGIN"`
3. `pg_restore -U imedora -d imedora --no-owner --exit-on-error --single-transaction`, then unpack `files.tar.gz` into the three volumes.
4. Start `migrate`. Run `deploy\restrict-database-role.ps1`: it lets the role sign in and checks its rights.
5. Start `backend` and `frontend`, with `docker-compose.app-role.yml` in `COMPOSE_FILE`.

These steps were rehearsed as a whole on 31 December 2026 in an isolated installation, with `20261231-173350`: 35 equal tables, then a
complete workflow without errors. A restore into the real volumes was not tried.

## Restricted database role

`imedora_app` reads and writes rows. It cannot change the schema, and the audit log and stock movements are append-only for it.
Active since 31 December 2026 on this PC. The commands below are for a new installation; make a backup first.

```powershell
powershell -ExecutionPolicy Bypass -File deploy\restrict-database-role.ps1
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
docker compose up -d --no-deps --no-build backend      # the API was away for 4 seconds
```

From then on every command needs the third file in `COMPOSE_FILE`. **After every migration run the script again**: new tables
need rights too. Rollback, back to the superuser: set `COMPOSE_FILE` without the third file and repeat the last command; the role may stay.

## Demonstration passwords

Done on this PC on 31 December 2026: `engineer`, `nurse1`, `nurse2`, `technician1` and `technician2` (all `@imedora.example`) each
have their own password, in `deploy\secrets\demo_accounts.txt`. The old shared password no longer works for them. The
administrator's password was not changed. Hand each person only their own password, in person; do not send the file.

**Do not run this again on the present installation.** It is for a new one, after the demonstration data is loaded. It works from
any folder; `CODE` is the organization code:

```powershell
powershell -ExecutionPolicy Bypass -File D:\imedora\docker-runtime\deploy\separate-demo-passwords.ps1 -Organization CODE
```

It finds its files in `deploy\secrets` by itself; `-OwnerUrlFile`, `-SharedFile` and `-AccountsFile` name other ones. Everyone with
one of the five accounts must sign in again. If it stops halfway, the same command finishes the job.

**Undo**, back to the shared password for all five (changes the live accounts): the same command with `-Undo` at the end. It reads
the shared password from `demo_accounts_password`, so that file is still needed for this.

`demo_accounts_password` is closed to other standard Windows accounts since 31 December 2026, like the other secrets. The command, for a new
installation:

```powershell
icacls deploy\secrets\demo_accounts_password /inheritance:r /grant:r "${env:USERNAME}:F" "*S-1-5-18:F" "*S-1-5-32-544:F"
```

Undo: `icacls deploy\secrets\demo_accounts_password /reset`.

## Other devices on the local network

The web app stays on 127.0.0.1. Over plain HTTP, passwords and sign-in tokens would cross the network unencrypted, and browsers
refuse a function that the assistant page needs. Other devices use the HTTPS address of the next section. A phone with the
mobile app uses USB (`mobile/README.md`).

## Domain (Cloudflare Tunnel)

*Prepared, never started.* The tunnel only makes an outgoing connection: no router or firewall port is opened.

**Before:** the web image with the request limits, the restricted database role and separate demonstration passwords are in use.

1. Buy a domain; add it to a Cloudflare account that has two-factor sign-in.
2. In Cloudflare Zero Trust create the **Access application first**, for `imedora.<domain>`: policy *Allow*, a list of named email
   addresses, sign-in by one-time code, a short session. Without it, step 3 would publish the site to everyone.
3. Create a tunnel with one public host name: `imedora.<domain>` to `http://frontend:3000`. Nothing else.
4. Save its token yourself as `deploy\secrets\cloudflare_tunnel_token` (one line, no quotes). Never send it to anyone.
5. Start:

   ```powershell
   $env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml;docker-compose.tunnel.yml'
   docker compose --profile frontend up -d --no-deps --no-build frontend    # joins the separate network "edge"
   docker compose --profile tunnel up -d --no-deps cloudflared
   ```
6. Check from a phone on mobile data: the Access page appears **before** IMedora; an address that is not invited gets no access;
   signing in works; more than 20 quick wrong sign-ins give 429 for that phone while another device can still sign in.

**Take it offline:** `docker compose --profile tunnel stop cloudflared`. `http://127.0.0.1:13000` keeps working. The tunnel does
not come back by itself after a restart of Docker or the PC. **If the token leaks:** renew it in Cloudflare, replace the file,
recreate `cloudflared`. The PC must be on and awake while the site is needed. The mobile app cannot pass the Access page:
remote use needs either the Cloudflare WARP app on the phone with an Access rule for it, or a decision to do without. Not tried.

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
2. `docker compose build` succeeds for `backend`, `migrate`, `ai` (with the embedding packages) and `frontend`.
3. "First start" above, on **empty** volumes: the index job exits 0 with `failed=0`; `--verify` prints `OK … manifest=verified`;
   `database` turns healthy only **after** its log shows `PostgreSQL init process complete; ready for start up.`,
   and `migrate` starts after that and exits 0; `backend` and `ai` become healthy; `/health/db` returns 200; `ai`
   logs `production_guard=passed`.
4. `docker compose exec backend python -c "import os; print(os.listdir('/run/secrets'))"` lists only the two backend
   secrets; `docker compose exec ai env | grep -c -E 'JWT|DATABASE'` prints `0`.
   With `docker-compose.local.yml`, `ai-model` is healthy before `ai` starts, and the first question is answered in time.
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
  `SHOW server_version`, 2026-12-08). Compose uses `postgres:17` since 2026-12-26; the full chain, `0001 → 0012`, ran
  there on the first start.
- **Reminders** are not part of the Compose files: no reminder is sent.
- **The restricted database role depends on `COMPOSE_FILE`:** a start without `docker-compose.app-role.yml` undoes it silently.
- **Request limits** are in the web container (`frontend/nginx.conf`): sign-in and password requests together 10 per minute and
  address (a burst of 10 more), AI questions 6 per minute and session (a burst of 4 more); then 429. Port 18000 of the backend
  has no limit and must stay on 127.0.0.1.
- The nginx of `frontend` forwards `/api` for the web app only; it is not the deferred
  general reverse proxy and does not end TLS.

## Operator decisions before the first start

These choices are left to the operator. The repository sets no production value for them, and the compose topology
stays as it is.

| Item | Current state (from the files) | Decision needed |
|---|---|---|
| `CORS_ORIGINS` | Not set in compose. The backend default is `http://localhost:3000` (`backend/app/core/config.py`). With `APP_ENV=production`, `*` is refused. The Flutter app is not a browser and needs no entry. | None for the `frontend` service: it forwards `/api`, so the browser sees one origin. If the web app is served from another address, set the exact origin(s) (`scheme://host[:port]`) through the backend's `environment:` allowlist or an override file. |
| `API_DOCS_ENABLED` | `false` in compose: `/docs`, `/redoc` and `/openapi.json` are not served. | None. Turn it on in a private override file if you need them. |
| Ollama connectivity | Decided 2026-12-26: Ollama stays native at first (`docker-compose.local.yml`, `host.docker.internal`). Whether a container reaches a server that listens on `127.0.0.1` only is not verified. | Run the test in [Local model server](#local-model-server). If it fails, decide again; an Ollama container on `ai_internal` is the recommended fallback. |
| PostgreSQL image | The migration chain ran in Docker up to `0012_stock_ledger`. The image tag is `postgres:17`, not pinned by digest. | Decide whether to pin the image by digest. |
| Linux permissions of secrets and keys | Compose (non-swarm) bind-mounts these files with their host owner and mode. The documented target is owner-only read for each reader's uid: backend 10002, AI 10001, and the `postgres` image user ([Secret and key permissions](#secret-and-key-permissions-host-validation-pending)). That target is **not validated** on a host. | Apply it on the Linux host and confirm that every container still starts (runtime verification). Never use world-readable modes. Never place the private key where the `ai` service can mount it. Keep `deploy/` out of backups that are less protected than the database. |
| HTTP only, no TLS | The backend and the web app are published on `127.0.0.1` only, over plain HTTP. No reverse proxy is wired (the Nginx proxy is deferred by owner decision Q1(a)), and uvicorn trusts no `X-Forwarded-*` headers. On a network, passwords, JWTs and hospital data would travel unencrypted. | None for use on this computer. For other devices use [the domain](#domain-cloudflare-tunnel), which ends TLS. |
