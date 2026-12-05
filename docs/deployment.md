# IMedora — Deployment (B11)

One deployment serves one organization (on-premise or private cloud), with its own PostgreSQL. This guide
runs the backend with Docker Compose from the repository root. Files: `docker-compose.yml`,
`backend/Dockerfile`, `.dockerignore`, `deploy/nginx/imedora.conf`, `deploy/smoke_test.py`,
`backend/scripts/setup_db_roles.py`, `.env.example`.

## 1. What runs

| Service | Image | Role |
|---|---|---|
| `database` | `postgres:16` | The database. Data in the `db_data` volume. Port 5432 is published on **127.0.0.1 only** (for local tools); the network never reaches it. |
| `migrate` | the backend image | One-shot, before the backend: `alembic upgrade head`, then `scripts/setup_db_roles.py` (the API's database role). Runs as the database **owner**. |
| `backend` | the backend image | The API (uvicorn), as the restricted role. Attachments in the `attachments` volume, profile pictures (B14) in the `avatars` volume. Not published: reached through the proxy only. |
| `reminders` | the backend image | Every `REMINDER_INTERVAL_MINUTES` (default 60): `python -m scripts.run_reminders` sends maintenance and QA due / overdue notifications (B13). Same restricted role as the API; no port. Each reminder reaches a user once, so restarts and repeats are harmless. |
| `proxy` | `nginx:1.27-alpine` | The only published port (`API_HOST_PORT`, default **8000**). Rate limits, request size cap, timeouts. |
| `ai`, `frontend` | — | Placeholders (`--profile ai`, `--profile frontend`) until those services can be built. `docker compose up` does not start them. |

Start order: `database` healthy → `migrate` exits 0 → `backend` healthy → `proxy`. If `migrate` fails, the
backend does not start (see its log).

The backend image (`backend/Dockerfile`) is built from the repository root, because it also carries the
migrations. It runs as an unprivileged user (uid 10001), has a `/health` healthcheck, and holds no
configuration or secrets: `.dockerignore` keeps `.env`, `storage/`, `.git`, tests and the other services out.

## 2. Configure

```bash
cp .env.example .env
```

Fill in every `<...>` of `.env` (never commit it). Passwords and keys: long, random and **URL-safe**,
because they go into connection URLs: `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

| Variable | Required | Meaning |
|---|---|---|
| `POSTGRES_PASSWORD` | yes | The database owner's password (`POSTGRES_USER`, default `imedora`; `POSTGRES_DB`, default `imedora`). Used only by `migrate`. |
| `APP_DB_PASSWORD` | yes | The API's own role (`APP_DB_USER`, default `imedora_app`). |
| `JWT_SECRET_KEY` | yes | At least 32 characters. Changing it signs everyone out. |
| `CORS_ORIGINS` | in production | The web frontend's origin(s), e.g. `https://imedora.hospital.local`. Exact origins (`scheme://host[:port]`, no path); `*` is refused when `APP_ENV=production` (the default in compose). The mobile app is not a browser and needs no entry. |
| `API_HOST_PORT` | no | Published port of the proxy (default 8000). |
| `DB_HOST_PORT` | no | Local port of PostgreSQL (default 5432, 127.0.0.1 only). |
| `API_DOCS_ENABLED` | no | `true` (default) serves `/docs`, `/redoc` and `/openapi.json`; set `false` where people who should not browse the API can reach it (B13). |
| `REMINDER_DAYS_AHEAD`, `REMINDER_INTERVAL_MINUTES` | no | Reminders: work due within 7 days is announced (and again once overdue), checked every 60 minutes (B13). |
| `MAX_UPLOAD_MB`, `IMPORT_MAX_MB`, `IMPORT_MAX_ROWS`, `IMPORT_PREVIEW_TTL_MINUTES`, `LOG_LEVEL`, `LOG_JSON`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `WEB_CONCURRENCY`, `AI_SERVICE_*` | no | As in `backend/.env.example`. |

Compose refuses to start with a clear message if a required value is missing. The backend container receives
only the API's own settings (no `env_file`): the owner's password never reaches it.

**An existing database volume** (from an earlier `docker compose up database`) keeps the user and password it
was created with: set `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` to those values (previously
`imedora` / `imedora` / `imedora`). The volume name (`db_data`) is unchanged, so its data is reused.

## 3. Start

```bash
docker compose up -d --build
docker compose ps           # database, backend: healthy; migrate: exited (0); proxy: running
curl http://localhost:8000/health/db
```

**First start only:**

1. **An organization and its first administrator.** No API creates an organization (one per deployment).
   Either load the demo data (`python database/seeds/run_all.py` from this machine, with
   `DATABASE_URL=postgresql+psycopg2://<owner>:<password>@127.0.0.1:5432/imedora`), or create the
   organization and hospital in SQL as the owner. Then the administrator:

   ```bash
   docker compose exec backend python -m scripts.create_user --email admin@hospital.org \
       --full-name "Administrator" --role admin --organization-code <ORG> --hospital-code <HOSPITAL>
   ```

   The password is asked in a hidden prompt (`-it` terminal; or `-e IMEDORA_USER_PASSWORD=...`).
2. **Maintenance types.** The migrations create none: an administrator adds them with
   `POST /api/v1/maintenance-types` (at least `preventive` and `corrective`, which the analytics use).

**Clients:**

- Web frontend: `http://<server>:8000/api/v1`, with its origin in `CORS_ORIGINS`.
- Mobile app: `--dart-define=API_BASE_URL=http://<server>:8000/api/v1`; the Android emulator on the same
  machine uses `http://10.0.2.2:8000/api/v1`.
- API reference: `http://<server>:8000/docs`.

## 4. Verify

```bash
python deploy/smoke_test.py --base-url http://localhost:8000 --email admin@hospital.org \
    --device-code DEV-001 --yes-write-test-data [--check-rate-limit]
```

It needs only Python (no packages) and checks, through the proxy: health, sign-in, reads of every module
including analytics, a ticket with a photo (upload into the volume, private download, delete; the ticket
is then cancelled), forgot-password, the AI chat (503 `ai_unavailable` until an AI service is configured),
and the proxy's 413 and 429 answers. **It writes test data**: run it on a new or test deployment. With
`--check-rate-limit`, sign-in from that machine is refused for about a minute afterwards.

## 5. The database role (`scripts/setup_db_roles.py`)

The migrations run as the owner, which creates and owns every table. The API connects as its own role:

- reads and writes rows of every table (SELECT, INSERT, UPDATE, DELETE);
- `audit_logs`: **SELECT and INSERT only**; UPDATE, DELETE and TRUNCATE are revoked (also from PUBLIC), so
  the audit trail is append-only for everyone but the owner (database layer, Phase 5: "a deployment-time
  hardening step");
- `alembic_version`: SELECT only;
- no CREATE on the database or schema, owns nothing, no SUPERUSER / CREATEDB / CREATEROLE / REPLICATION /
  BYPASSRLS.

`migrate` runs it after every upgrade (it is idempotent, so new tables are granted too, and a privilege
added by hand is removed). It works in one transaction and checks the result before committing; on any
difference it rolls back and exits 1, and the backend does not start. `--check` only verifies. Running it
again with a new `APP_DB_PASSWORD` rotates the password. To verify an existing deployment:

```bash
docker compose run --rm -w /app/backend migrate python -m scripts.setup_db_roles --check
```

Outside compose, run it from `backend/` with the owner's `DATABASE_URL` (see the script's header).

Keep statement logging off on the server while it runs (the password is in the `ALTER ROLE` statement).

## 6. The reverse proxy (`deploy/nginx/imedora.conf`)

| Limit | Value | Answer |
|---|---|---|
| Sign-in and forgot-password, per client address | 10 per minute, bursts of 20 | 429 `rate_limited` (`Retry-After: 10`) |
| AI chat, per client address | 20 per minute, bursts of 10 | 429 `rate_limited` |
| Request body | 6 MB (the API's own photo limit is `MAX_UPLOAD_MB`, default 5) | 413 `file_too_large` |
| Backend unreachable / too slow | 60 s (AI chat 75 s) | 503 `service_unavailable` / 504 `gateway_timeout` |

These answers use the API's error format. The API's own errors pass through unchanged. If `MAX_UPLOAD_MB`
is raised, raise `client_max_body_size` with it. A whole ward behind one address shares the sign-in limit:
raise `rate` or `burst` if shift changes are refused. The proxy overwrites `X-Forwarded-For` with the
client's address, and the backend trusts that header only because nothing else can reach it.

**TLS:** the proxy speaks HTTP. In production, terminate TLS in front of it (the hospital's reverse proxy or
load balancer), or add a `listen 443 ssl` server with the hospital's certificate to this file and publish
443.

**Behind another proxy or load balancer**, every request arrives from that machine's address, so all clients
would share one rate limit and the logs would show only that address. Tell nginx which address to trust and
where the client's address is, at the top of `imedora.conf` (real_ip module, part of the nginx image):

```nginx
set_real_ip_from 10.0.0.5;          # the front proxy's address (or its subnet)
real_ip_header   X-Forwarded-For;
```

and forward the original scheme: `proxy_set_header X-Forwarded-Proto $http_x_forwarded_proto;`.

## 7. Back up, restore, upgrade

**Back up the volumes together** (the attachments belong to database rows; the `avatars` volume, B14,
holds the profile pictures, one file per user id). Import previews (B12,
`/data/imports` inside the backend container) are temporary and need no backup; a restart only means
previewing the file again.

```bash
docker compose exec -T database pg_dump -U imedora -d imedora -Fc > imedora-$(date +%F).dump
docker run --rm --entrypoint tar -v <project>_attachments:/data -v "$PWD":/backup postgres:16 \
    czf /backup/attachments-$(date +%F).tgz -C /data .
docker run --rm --entrypoint tar -v <project>_avatars:/data -v "$PWD":/backup postgres:16 \
    czf /backup/avatars-$(date +%F).tgz -C /data .
```

(`<project>` is the compose project name, by default the directory's name; `docker volume ls` shows it.
Any image with `tar` will do; `postgres:16` is already on the machine.)

**Restore** into a fresh deployment (same `.env`):

```bash
docker compose up -d database
docker compose exec -T database pg_restore -U imedora -d imedora --clean --if-exists --no-acl < imedora-<date>.dump
docker run --rm --entrypoint sh -v <project>_attachments:/data -v "$PWD":/backup postgres:16 \
    -c "tar xzf /backup/attachments-<date>.tgz -C /data && chown -R 10001:10001 /data"
docker run --rm --entrypoint sh -v <project>_avatars:/data -v "$PWD":/backup postgres:16 \
    -c "tar xzf /backup/avatars-<date>.tgz -C /data && chown -R 10001:10001 /data && chmod 700 /data"
docker compose up -d
```

`--no-acl` skips the dump's privileges: `migrate` creates the API's role and grants them again.

**Upgrade:** `git pull` (or apply the new patches), then `docker compose up -d --build`. `migrate` applies
new migrations and refreshes the role before the new backend starts. Back up first.

## 8. Operations

- **Logs:** `docker compose logs -f backend` (JSON lines; database errors are logged by type, SQLSTATE and
  constraint, never with the values a user typed); `docker compose logs proxy`.
- **Workers:** `WEB_CONCURRENCY` (default 1) sets uvicorn processes; each has its own connection pool
  (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`).
- **Secrets rotation:** `APP_DB_PASSWORD` (letters, digits, `. _ ~ -` only): change it and
  `docker compose up -d` (migrate re-runs and the backend restarts with it; tested).
  `JWT_SECRET_KEY`: change and restart; everyone signs in again.
- **Stop:** `docker compose down` keeps the volumes; `docker compose down -v` **deletes the data**.

## 9. Not covered

- The AI service and the web frontend are not built yet; their compose entries are placeholders.
- TLS certificates and the hospital's network setup are site-specific (§6).
- The image is built from `python:3.12-slim`; the pinned Python packages are those tested in the suite.
