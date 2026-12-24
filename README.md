# IMedora

IMedora is a medical device management platform for hospitals. It covers device records, maintenance, tickets,
parts, risk and QA records, and an AI assistant that answers staff questions using the hospital's own data and
reference documents.

## Project status

**Works end to end on a local Windows development machine. Not deployed, and not validated for production.**

| Part | State |
|---|---|
| Backend API (`backend/`) | Implemented: FastAPI + SQLAlchemy on PostgreSQL. Covers organizations and hospitals, users, devices and catalog, tickets, maintenance, parts, notifications, attachments, risk and QA records, device history, analytics, imports, staff, audit logs, and the AI chat proxy. |
| AI service (`ai/`) | Implemented as a standalone service: chatbot agent, tool calls into hospital data, document retrieval (RAG), grounding checks, and deterministic answer verification (QVL v1.0). |
| Database (`database/`) | PostgreSQL schema owned by Alembic migrations (`database/migrations`, head `0006_phase6_hardening`). The backend is the only component that connects to it. |
| Web frontend (`frontend/`) | React and TypeScript application, Arabic and English, light and dark themes. Uses the backend API for all data and for the AI assistant; it has no mock data ([frontend/README.md](frontend/README.md)). Its container has not been built or run. |
| Mobile app (`mobile/`, Flutter) | Connected to the backend API, including the AI assistant, for all four roles; Arabic and English. Mock data is an explicit option of debug builds only. **Not yet tested on a physical phone** ([mobile/README.md](mobile/README.md)). |
| Deployment | Docker Compose files are prepared, but **no image has been built and no container has run** (see [Validation status](#validation-status)). |

## Architecture

```
web app, mobile app ──HTTP (no TLS yet), user JWT──▶ backend (FastAPI, :8000) ──▶ PostgreSQL
                                                     │   ▲
                            signed context (Ed25519) │   │ read-only data callbacks (off by default)
                                                     ▼   │
                                             AI service (:8100, internal network only) ──▶ LLM server (external)
```

- **The backend** is the only public API and the only component that talks to PostgreSQL. It authenticates users
  (JWT), applies the organization and hospital scope rules, and proxies chat requests to the AI service
  (`POST /api/v1/ai/chat`).
- **The AI service** is a separate process and container, with its own image and configuration. It is reachable
  only from the backend over the internal `ai_internal` network: no port is published. It never connects to the
  database and holds no database or JWT secrets. The language model runs outside it, either as a local
  OpenAI-compatible server such as Ollama or as a hosted API.

### How the backend and the AI service trust each other

- **Signed context.** Every backend → AI request carries a context signed with the backend's Ed25519 **private**
  key. The AI service holds only the **public** key. The context says who is asking (user, organization, hospitals,
  permissions). It is short-lived and single-use: replays are refused.
- **Tenant isolation.** The backend's scope rules decide what a user may see. The AI service filters every record
  again by the hospitals in the verified context, as defence in depth. It never takes authorization from model
  output, documents or record contents. Limitation: the document index is shared by all organizations, so only
  public reference documents may be indexed today.
- **Read-only callbacks (Decision 7), off by default.** While they are off (`AI_DATA_CALLBACKS_ENABLED=false`, in the
  code and in the Compose file), the assistant answers from reference documents and general knowledge, and says that
  hospital records are unavailable. When enabled, the AI reads hospital data **back through the backend API**
  as the requesting user. It uses a data token minted for that one chat request: read-only (`GET` only), limited to
  an allowlist of routes, with a call budget, and revoked when the chat ends. Department users never get one. The
  token ledger lives in the backend process, so the backend runs **one worker** while callbacks are on.

Full contract: [docs/api/ai-service-contract.md](docs/api/ai-service-contract.md).

### AI answer verification (QVL v1.0)

The Quality & Verification Layer (`ai/quality/`, policy `qvl-1.0`) gives every chatbot reply one deterministic
outcome, decided in code without any extra model call. The approved catalogue has **24 stable rules**: 7 force
`BLOCK`, 15 force `REVIEW_REQUIRED` and 2 force `PASS`. The worst rule that applies decides the outcome.

| Outcome | Meaning | What the user sees |
|---|---|---|
| `PASS` | Every claim the deterministic checks can evaluate passed. This is not a guarantee that every statement is correct. | The reply, unchanged. |
| `REVIEW_REQUIRED` | The reply could not be fully verified (this includes every Arabic reply). | The reply plus a fixed "not verified" notice. |
| `BLOCK` | Unsafe to show: contradicted or fabricated record or document claims, or data outside the caller's scope. | A fixed message written by the code; the generated text is withheld. |

**A missing or unreadable verification result is never treated as `PASS`.** The backend handles it as
`REVIEW_REQUIRED` (`QVL-SYS-003`) and adds the "not verified" notice, once. Errors inside the gate also fail closed.

Scope of v1:
- Chat replies only. Reports and exports are not verified; a future contract for them is documented but not
  implemented.
- The backend returns the outcome as an additive `verification` field of `POST /api/v1/ai/chat`. The web and
  Flutter apps show it with the answer. The reply text alone is also safe to show, because the notice
  or the fixed `BLOCK` message is part of the text.
- No second model reviews the answer, and nothing is corrected automatically.

Details: [docs/ai/quality-verification-layer.md](docs/ai/quality-verification-layer.md).

## Run locally

Development only: plain HTTP on the loopback address. Run each service in its own terminal, from the repository root
unless a step says otherwise. The commands are for a Linux or macOS shell; on Windows, activate a virtual environment
with `.venv\Scripts\activate`.

You need Python 3.11+, PostgreSQL, Node 22+, and Flutter 3.47+ with the Android SDK for the mobile app. For AI answers
from a real model, also an OpenAI-compatible model server such as Ollama.

1. **Database.** Copy `.env.example` to `.env`, set `DATABASE_URL`, then run `alembic upgrade head`
   ([database/README.md](database/README.md)).
2. **Key pair for the backend and the AI service** (the keys are git-ignored):
   ```bash
   mkdir -p deploy/backend/keys deploy/ai/keys
   openssl genpkey -algorithm ed25519 -out deploy/backend/keys/backend_context_private.pem
   openssl pkey -in deploy/backend/keys/backend_context_private.pem -pubout -out deploy/ai/keys/backend_context_public.pem
   ```
3. **AI service**, on `127.0.0.1:8100` ([ai/README.md](ai/README.md)). Copy `ai/.env.example` to `ai/.env` and set the
   model server ([local LLM guide](docs/ai/local-llm-configuration.md)). Also change the data provider: the template's
   `mock` answers with invented hospital records.
   ```
   DATA_PROVIDER=backend
   BACKEND_API_BASE_URL=http://127.0.0.1:8000
   ```
   The `AI_AUTH_*` values are read from the process environment only, not from `ai/.env`:
   ```bash
   export AI_AUTH_PUBLIC_KEY_FILE="$PWD/deploy/ai/keys/backend_context_public.pem"
   export AI_AUTH_ISSUER=imedora-backend AI_AUTH_AUDIENCE=imedora-ai
   python -m ai.service
   ```
   The repository includes a small document index for keyword search, so development needs no embedding model.
4. **Backend**, on `127.0.0.1:8000` ([backend/README.md](backend/README.md#running)). Add these values to the root `.env`:
   ```
   JWT_SECRET_KEY=<at least 32 random characters>
   AI_SERVICE_URL=http://127.0.0.1:8100
   AI_CONTEXT_PRIVATE_KEY_FILE=<absolute path>/deploy/backend/keys/backend_context_private.pem
   ```
   Then run `cd backend && uvicorn app.main:app --port 8000`. An empty database has no organization: load the synthetic
   development data with `python database/seeds/run_all.py` (repository root), then give a user a password with
   `python -m scripts.create_user` (from `backend/`; see the backend README).
5. **Web app**, on <http://127.0.0.1:5173>: `cd frontend && npm ci --ignore-scripts && npm run dev`.
6. **Mobile app**: `cd mobile && flutter pub get && flutter run`. The default address is the Android emulator's. For a
   phone connected by USB, run `adb reverse tcp:8000 tcp:8000` and add
   `--dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1`.

Check: `http://127.0.0.1:8000/health/db` and `http://127.0.0.1:8100/health/ready` return 200. The API documentation is at
`http://127.0.0.1:8000/docs`.

## Deployment

The Compose file defines these services:

| Service | Purpose | Started by default |
|---|---|---|
| `database` | `postgres:16`, port not published; health check `pg_isready` over TCP | yes |
| `migrate` | one-shot `alembic upgrade head` before the API starts | yes |
| `backend` | the API on port `8000` (plain HTTP, no reverse proxy) | yes |
| `ai` | the AI service, on `ai_internal` only | yes |
| `ai-index` | one-off job that builds the document index into the `ai_index` volume (profile `tools`) | no |
| `frontend` | the web app on port `3000`, forwarding `/api` to the backend (profile `frontend`) | no |

**Prerequisites** (details in the deployment guide):
- A Linux host with Docker and Compose v2.24+.
- Secret files under `deploy/secrets/`.
- The backend's Ed25519 key pair: the private key goes to the backend, the public key to the AI.
- `deploy/ai/.env`, created from `deploy/ai/env.example`.
- A local embedding-model cache under `deploy/ai/models`. No embedding model is production-approved yet.
- A reachable LLM server.

None of these files is ever committed.

**First-start order** (*unverified*: these commands have not been run):

```bash
# Preparation: starts no containers
docker compose config --quiet
docker compose build
docker compose --profile tools build ai-index

# First start: these start containers, in this order
docker compose --profile tools run --rm ai-index                 # 1. build the document index (exit code 0, failed=0)
docker compose --profile tools run --rm ai-index python -m ai.services.rag.ingest --verify   # 2. "OK ... manifest=verified"
docker compose up -d database migrate backend                    # 3. database, migrations, API
curl -fsS http://127.0.0.1:8000/health/db                        #    the backend's /health checks the process only
docker compose up -d ai                                          # 4. AI service, only after steps 1-2 succeeded
docker compose --profile frontend up -d --build frontend         # 5. web app, on port 3000
```

The index job is never part of a normal start or restart: run it again only when the documents or the embedding
settings change. Without an index, the AI service refuses to start (fail closed).

Detailed instructions, failure handling and operator decisions (CORS, API docs exposure, Ollama connectivity,
file permissions, TLS):
- [docs/deployment/README.md](docs/deployment/README.md): whole-system Compose deployment.
- [docs/deployment/ai-service.md](docs/deployment/ai-service.md): the AI service (configuration, health, logging,
  rollback).

## Validation status

**Automated tests are not deployment validation.** What has been verified, on a Windows development machine
(2026-12-08, final QA):

- The AI test suite passes.
- The backend test suite passes, without a database and against a disposable PostgreSQL 17.11 test database.
- A local end-to-end smoke test passes: backend + AI service, with a scripted model, including tenant isolation,
  the read-only callbacks and QVL forwarding.
- Static tests check the Compose and Dockerfile structure without Docker.

On the same machine on 2026-12-24, with the web and mobile apps merged:

- The AI, backend (without a database), web and Flutter test suites pass, and the web app and the Android debug APK build.
- Backend, AI service, a local model (Ollama), PostgreSQL 17.11 and the web app ran together. The web app was checked in
  a browser for all four roles. The mobile app's code was checked against the running backend on the PC, not on a phone.
- `docker-compose.yml` is valid against the official Compose schema.

Exact commands and counts: [docs/release/FINAL_QA_REPORT.md](docs/release/FINAL_QA_REPORT.md). Release status:
[docs/release/RELEASE_CHECKLIST.md](docs/release/RELEASE_CHECKLIST.md). Earlier integration results:
[BACKEND_AI_INTEGRATION_REPORT.md](BACKEND_AI_INTEGRATION_REPORT.md).

**Still pending:**
- **Physical Android phone.** Installation, camera (QR and photos) and stored sessions are untested on a device.
- **Docker runtime validation.** No image has been built and no container has run.
- **PostgreSQL 16 migration validation.** The migration chain ran on PostgreSQL 17.11 (the local test server). It
  has not run against `postgres:16`, the version the Compose file uses.
- **Linux host permission validation.** The documented least-privilege ownership of secrets and keys is untested.
- **First administrator in Docker.** The backend image does not contain `scripts/create_user.py`, the database port is
  not published, and migrations create no organization. A fresh Docker installation therefore has no way to sign in
  until this is decided (see the deployment guide, "Operator decisions").
- **Container-to-Ollama connectivity.** The AI container has not reached a model server.
- **Other open items:**
  - approval of an embedding model (the P18 evaluation is not closed);
  - TLS or a reverse proxy.

## Documentation

| Topic | Where |
|---|---|
| Backend: setup, structure, tests | [backend/README.md](backend/README.md) |
| AI service | [ai/README.md](ai/README.md), [docs/ai/](docs/ai/) |
| AI answer verification (QVL v1.0) | [docs/ai/quality-verification-layer.md](docs/ai/quality-verification-layer.md) |
| Release status and final QA | [docs/release/](docs/release/) |
| Backend ↔ AI contract | [docs/api/ai-service-contract.md](docs/api/ai-service-contract.md) |
| Mobile API contract | [docs/api/mobile-contract.md](docs/api/mobile-contract.md) |
| Database and migrations | [database/README.md](database/README.md), [docs/database/](docs/database/) |
| Deployment | [docs/deployment/](docs/deployment/) |
| Web app | [frontend/README.md](frontend/README.md) |
| Mobile app | [mobile/README.md](mobile/README.md) |

## Team

* Development Team
* Hardware / Biomedical Engineering Team
* AI Team
* UI/UX Team

## License

This project is currently private and under development.
