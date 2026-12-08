# IMedora

IMedora is a medical device management platform for hospitals. It covers device records, maintenance, tickets,
parts, risk and QA records, and an AI assistant that answers staff questions using the hospital's own data and
reference documents.

## Project status

**Under development. Not deployed, and not validated for production.**

| Part | State |
|---|---|
| Backend API (`backend/`) | Implemented: FastAPI + SQLAlchemy on PostgreSQL. Covers organizations and hospitals, users, devices and catalog, tickets, maintenance, parts, notifications, attachments, risk and QA records, device history, analytics, imports, staff, audit logs, and the AI chat proxy. |
| AI service (`ai/`) | Implemented as a standalone service: chatbot agent, tool calls into hospital data, document retrieval (RAG), grounding checks. |
| Database (`database/`) | PostgreSQL schema owned by Alembic migrations (`database/migrations`). |
| Web frontend (`frontend/`) | Empty scaffold. No framework has been chosen and no application exists yet. |
| Mobile app (`mobile/`, Flutter) | Runs on mock data and is **not yet connected** to the backend ([integration status](docs/api/mobile-integration-status.md)). |
| Deployment | Docker Compose files are prepared, but **no image has been built and no container has run** (see [Validation status](#validation-status)). |

## Architecture

```
client ──HTTP (no TLS yet), user JWT──▶ backend (FastAPI, :8000) ──▶ PostgreSQL
                                   │   ▲
          signed context (Ed25519) │   │ read-only data callbacks (optional)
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
- **Read-only callbacks (Decision 7).** When enabled, the AI reads hospital data **back through the backend API**
  as the requesting user. It uses a data token minted for that one chat request: read-only (`GET` only), limited to
  an allowlist of routes, with a call budget, and revoked when the chat ends. Department users never get one. The
  token ledger lives in the backend process, so the backend runs **one worker** while callbacks are on.

Full contract: [docs/api/ai-service-contract.md](docs/api/ai-service-contract.md).

### AI answer verification (QVL v1.0): implemented locally, not yet committed

> The Quality & Verification Layer described here is implemented and tested in the local working tree, but it is
> **not yet committed to this branch**. Its code and documentation will arrive in a separate commit.

Every chatbot reply gets one deterministic outcome, decided in code without any extra model call:

| Outcome | Meaning | What the user sees |
|---|---|---|
| `PASS` | Every claim the deterministic checks can evaluate passed. This is not a guarantee that every statement is correct. | The reply, unchanged. |
| `REVIEW_REQUIRED` | The reply could not be fully verified (this includes every Arabic reply). | The reply plus a fixed "not verified" notice. |
| `BLOCK` | Unsafe to show: contradicted or fabricated record or document claims, or data outside the caller's scope. | A fixed message written by the code; the generated text is withheld. |

**A missing or unreadable verification result is never treated as `PASS`.** The backend handles it as
`REVIEW_REQUIRED` and adds the "not verified" notice. Errors inside the gate also fail closed.

## Deployment

The Compose file defines these services:

| Service | Purpose | Started by default |
|---|---|---|
| `database` | `postgres:16`, port not published; health check `pg_isready` over TCP | yes |
| `migrate` | one-shot `alembic upgrade head` before the API starts | yes |
| `backend` | the API on port `8000` (plain HTTP, no reverse proxy) | yes |
| `ai` | the AI service, on `ai_internal` only | yes |
| `ai-index` | one-off job that builds the document index into the `ai_index` volume (profile `tools`) | no |
| `frontend` | placeholder (profile `frontend`); no application yet | no |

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
```

The index job is never part of a normal start or restart: run it again only when the documents or the embedding
settings change. Without an index, the AI service refuses to start (fail closed).

Detailed instructions, failure handling and operator decisions (CORS, API docs exposure, Ollama connectivity,
file permissions, TLS):
- [docs/deployment/README.md](docs/deployment/README.md): whole-system Compose deployment.
- [docs/deployment/ai-service.md](docs/deployment/ai-service.md): the AI service (configuration, health, logging,
  rollback).

## Validation status

**Automated tests are not deployment validation.** What has been verified, on a Windows development machine:

- The AI and backend test suites pass.
- The backend's PostgreSQL integration tests pass on a disposable local test database.
- A local end-to-end smoke test passes (backend + AI service, with a scripted model).
- Static tests check the Compose and Dockerfile structure without Docker.

Recorded results: [BACKEND_AI_INTEGRATION_REPORT.md](BACKEND_AI_INTEGRATION_REPORT.md).

**Still pending:**
- **Docker runtime validation.** No image has been built and no container has run.
- **PostgreSQL 16 migration validation.** The migration chain ran on a local test database whose PostgreSQL major
  version was not recorded. It has not run against `postgres:16`.
- **Linux host permission validation.** The documented least-privilege ownership of secrets and keys is untested.
- **Container-to-Ollama connectivity.** The AI container has not reached a model server.
- **Other open items:** approval of an embedding model, TLS or a reverse proxy, and the frontend and Flutter
  integration.

## Documentation

| Topic | Where |
|---|---|
| Backend: setup, structure, tests | [backend/README.md](backend/README.md) |
| AI service | [ai/README.md](ai/README.md), [docs/ai/](docs/ai/) |
| Backend ↔ AI contract | [docs/api/ai-service-contract.md](docs/api/ai-service-contract.md) |
| Mobile API contract | [docs/api/mobile-contract.md](docs/api/mobile-contract.md) |
| Database and migrations | [database/README.md](database/README.md), [docs/database/](docs/database/) |
| Deployment | [docs/deployment/](docs/deployment/) |
| Mobile app | [mobile/README.md](mobile/README.md) |

## Team

* Development Team
* Hardware / Biomedical Engineering Team
* AI Team
* UI/UX Team

## License

This project is currently private and under development.
