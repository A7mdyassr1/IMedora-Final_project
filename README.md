<p align="center">
  <img src="banner.png" alt="IMedora banner" width="100%">
</p>

<h1 align="center">IMedora</h1>

<p align="center">
  <strong>Intelligent Medical Equipment Management, Built for Healthcare.</strong>
</p>

<p align="center">
  One place for a hospital's medical devices: records, maintenance, tickets, spare parts, risk and quality,<br>
  with an AI assistant that answers from the hospital's own records and reference documents.
</p>

<p align="center">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white">
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React_19-20232A?style=flat-square&logo=react&logoColor=white">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white">
  <img alt="Tailwind CSS" src="https://img.shields.io/badge/Tailwind_CSS-0E7490?style=flat-square&logo=tailwindcss&logoColor=white">
  <img alt="Flutter" src="https://img.shields.io/badge/Flutter-02569B?style=flat-square&logo=flutter&logoColor=white">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python_3.11+-3776AB?style=flat-square&logo=python&logoColor=white">
  <img alt="Ollama" src="https://img.shields.io/badge/Ollama-333333?style=flat-square&logo=ollama&logoColor=white">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#core-modules">Modules</a> ·
  <a href="#system-architecture">Architecture</a> ·
  <a href="#ai-architecture">AI</a> ·
  <a href="#run-locally">Run locally</a> ·
  <a href="#testing-and-validation">Validation</a> ·
  <a href="#documentation">Documentation</a>
</p>

---

> [!IMPORTANT]
> IMedora is a graduation project. It works end to end on a local Windows development machine. It is **not deployed and
> not validated for production**: in Docker, the database, the backend and the web app run on one computer only, the AI
> container has not been started, and the mobile app has not been tested on a physical phone. Current state of every module:
> [Graduation status](docs/release/GRADUATION_STATUS.md).

## Table of contents

1. [Overview](#overview)
2. [Core modules](#core-modules)
3. [System architecture](#system-architecture)
4. [Technology stack](#technology-stack)
5. [AI architecture](#ai-architecture)
6. [Security and authorization](#security-and-authorization)
7. [Demo material](#demo-material)
8. [Run locally](#run-locally)
9. [Deployment](#deployment)
10. [Testing and validation](#testing-and-validation)
11. [Known limitations](#known-limitations)
12. [Documentation](#documentation)
13. [Team](#team)
14. [License and project status](#license-and-project-status)

## Overview

**The problem.** The history of a medical device is often spread over paper files, spreadsheets and people's memory. It is
then hard to say where a device is, when its next maintenance is due, what was repaired, and which part was used.

**The solution.** IMedora keeps the whole life of a device in one system, from installation to decommissioning. Engineers,
technicians, department staff and administrators work on the same records, each within their own role and hospital. The
interface is in Arabic and English, on the web and in a mobile app.

## Core modules

| Module | What it covers |
|---|---|
| **Equipment lifecycle** | Device catalog, records, status, location, warranty, documents and photos, QR codes, history, import from Excel |
| **Preventive and corrective maintenance** | Maintenance records, schedules with due dates, parts used and their cost |
| **Maintenance contracts** | Companies, contracts, covered devices, amendments, visits, and a bilingual protocol as PDF |
| **Tickets and work orders** | From a reported fault to its resolution: priority, assignment, waiting for parts, resolved, closed |
| **Spare parts and inventory** | Stock per hospital, append-only stock ledger, receipts, transfers, stock counts, low-stock and purchase lists |
| **Risk and quality records** | Risk assessments with levels; inspection, calibration and compliance records with follow-up dates |
| **Analytics, reports and audit trail** | Dashboards, PDF and Excel reports in Arabic and English, an audit log for administrators |
| **AI Biomedical Assistant** | Answers questions about devices, maintenance, tickets, stock and reference documents ([details](#ai-architecture)) |

### State of each part

| Part | State |
|---|---|
| Backend API (`backend/`) | Implemented: FastAPI and SQLAlchemy on PostgreSQL. |
| AI service (`ai/`) | Implemented as a separate service: chatbot, tool calls, document retrieval (RAG), claim checks and answer verification (QVL). |
| Database (`database/`) | PostgreSQL schema owned by Alembic migrations (`database/migrations`, head `0012_stock_ledger`). |
| Web app (`frontend/`) | Implemented, Arabic and English, light and dark themes. It has no mock data ([frontend/README.md](frontend/README.md)). Its container runs locally. |
| Mobile app (`mobile/`) | Connected to the backend, including the AI assistant, for all four roles; Arabic and English. Mock data is an explicit option of debug builds only. **Not yet tested on a physical phone** ([mobile/README.md](mobile/README.md)). |
| Deployment | Docker Compose, **on one local computer**: database, migrations, backend and web app run. The document index is built; the AI container has not been started. |

## System architecture

```mermaid
flowchart LR
    web["Web app<br/>React"]
    mobile["Mobile app<br/>Flutter"]
    api["Backend API<br/>FastAPI :8000"]
    db[("PostgreSQL")]
    ai["AI service<br/>:8100, internal only"]
    index[("Document index")]
    llm["Language model server<br/>e.g. Ollama"]

    web -->|"HTTP + user JWT"| api
    mobile -->|"HTTP + user JWT"| api
    api --> db
    api -->|"signed context (Ed25519)"| ai
    ai -.->|"read-only callbacks, off by default"| api
    ai --> index
    ai --> llm
```

- **The backend** is the only public API and the only component that talks to PostgreSQL. It authenticates users
  (JWT), applies the organization and hospital scope rules, and proxies chat requests to the AI service
  (`POST /api/v1/ai/chat`).
- **The AI service** is a separate process with its own configuration. In the Compose file it is reachable only from the
  backend, over the internal `ai_internal` network: no port is published. It never connects to the database and holds no
  database or JWT secrets.
- **The language model** runs outside the AI service, either as a local OpenAI-compatible server such as Ollama or as a
  hosted API.
- There is **no TLS yet**: all traffic is plain HTTP.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Database | PostgreSQL 17 (tested on 17.11) |
| Web | React 19, TypeScript, Vite, Tailwind CSS 4, Radix UI |
| Mobile | Flutter 3.47+, Dart |
| AI | OpenAI-compatible model server (Ollama locally), keyword or embedding search over an own document index |
| Security | Argon2id password hashes, JWT, Ed25519 signatures |
| Documents | fpdf2 (PDF), openpyxl (Excel) |
| Tests | pytest, Node test runner, Flutter test |

## AI architecture

```mermaid
sequenceDiagram
    actor U as User
    participant B as Backend
    participant A as AI service
    participant M as Language model
    U->>B: Question + JWT
    B->>A: Question + signed, single-use context
    A->>M: Which lookups are needed?
    M-->>A: Tool calls
    A->>B: Read-only lookups as this user (only if enabled)
    B-->>A: Records this user may see
    A->>A: Search in reference documents
    A->>M: Question + evidence
    M-->>A: Draft answer
    A->>A: Claim checks and QVL decision
    A-->>B: Answer + verification
    B-->>U: Answer, sources and notice
```

- **Tool calling.** The model can only ask for lookups from a fixed registry of 47 tools. The code checks the arguments
  and permissions of every call and runs it. The tools only read: the assistant cannot change a record.
- **Document retrieval (RAG).** Reference documents are split into passages and indexed. Answers name the documents and
  pages they come from. The repository includes a small index for keyword search. Embedding search is optional, and no
  embedding model is approved for production yet.
- **Tenant isolation.** The AI service filters every record again by the hospitals in the signed context.
- **Local first.** A local model server keeps questions and hospital data on your own network; a hosted API does not.

### Answer verification (QVL)

The Quality & Verification Layer (`ai/quality/`, policy `qvl-1.1`) gives every chatbot reply one deterministic
outcome, decided in code without any extra model call. Of its **26 stable rules**, 7 force `BLOCK`, 17 force
`REVIEW_REQUIRED` and 2 are `PASS` information rules. The worst rule that applies decides the outcome.

| Outcome | Meaning | What the user sees |
|---|---|---|
| `PASS` | Every claim the deterministic checks can evaluate passed. | The reply, unchanged. |
| `REVIEW_REQUIRED` | The reply could not be fully verified. This includes every Arabic reply written by the model. | The reply with one "not verified" notice: a person must check it. |
| `BLOCK` | Unsafe to show: a contradicted or fabricated record or document claim, or data outside the caller's scope. | A fixed message; the generated text is withheld. |

> [!NOTE]
> **`PASS` does not guarantee that an answer is correct.** The checks cover what they can extract, such as dates, numbers,
> codes, statuses and citations. A wrong statement without such a value can go unnoticed. The assistant supports staff;
> it does not replace the record, the manual or a qualified engineer.

- A missing or unreadable verification is never treated as `PASS`: the backend handles it as `REVIEW_REQUIRED`
  (`QVL-SYS-003`). Errors inside the gate also fail closed.
- The outcome is the `verification` field of `POST /api/v1/ai/chat`. The web and mobile apps show it with the answer; for
  other clients the backend adds the notice to the text.
- Chat replies only: reports and exports hold no AI text. No second model reviews an answer, and nothing is corrected
  automatically.

Details: [docs/ai/quality-verification-layer.md](docs/ai/quality-verification-layer.md).

## Security and authorization

| Role | Access |
|---|---|
| `admin` | All hospitals of the organization, users and the audit log |
| `biomedical_engineer` | Equipment work in their own hospital, including contracts and stock prices |
| `technician` | Maintenance and tickets in their own hospital; no prices |
| `department_user` | Devices of their department and the tickets they reported; no inventory, and no hospital records through the assistant |

The backend enforces roles and scopes on every request; hiding a button in an app is never the protection. Passwords are
stored as Argon2id hashes.

**How the backend and the AI service trust each other**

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

## Demo material

- **Sample reports** in Arabic and English, with fictional data only: [docs/samples/](docs/samples/). For example, a
  [maintenance record](docs/samples/maintenance-record-en.pdf), a [device history](docs/samples/device-history-en.pdf)
  and a [contract protocol draft](docs/samples/protocol-draft-en.pdf).
- **Graduation dataset** and the steps of the demonstration: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md).
- **Synthetic demo data** for development: see the seeds in [database/README.md](database/README.md).
- The repository holds no application screenshots yet, so none are shown here.
- The **Contact Us** form of the landing page is for demonstration only: it sends and stores nothing.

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
   Then run `cd backend && uvicorn app.main:app --port 8000`. An empty database has no organization: create the first
   one, with its hospital and administrator, with `python -m app.bootstrap` (from `backend/`). To work with synthetic
   development data instead, see the seeds in [database/README.md](database/README.md).
5. **Web app**, on <http://127.0.0.1:5173>: `cd frontend && npm ci --ignore-scripts && npm run dev`.
6. **Mobile app**: `cd mobile && flutter pub get && flutter run`. The default address is the Android emulator's. For a
   phone connected by USB, run `adb reverse tcp:8000 tcp:8000` and add
   `--dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1`.

Check: `http://127.0.0.1:8000/health/db` and `http://127.0.0.1:8100/health/ready` return 200. The API documentation is at
`http://127.0.0.1:8000/docs`.

## Deployment

> [!WARNING]
> Used on one Windows computer with Docker Desktop, published on 127.0.0.1 only. The AI service has not been started in Docker.
> This is not evidence of a production deployment.

The Compose file defines these services:

| Service | Purpose | Started by default |
|---|---|---|
| `database` | `postgres:17`, port not published; health check `pg_isready` over TCP | yes |
| `migrate` | one-shot `alembic upgrade head` before the API starts | yes |
| `backend` | the API on `127.0.0.1:18000` (plain HTTP, no reverse proxy) | yes |
| `ai` | the AI service, on `ai_internal` only | yes |
| `ai-index` | one-off job that builds the document index into the `ai_index` volume (profile `tools`) | no |
| `frontend` | the web app on `127.0.0.1:13000`, forwarding `/api` to the backend (profile `frontend`) | no |

**Prerequisites** (details in the deployment guide):
- Docker with Compose v2.24+.
- Secret files under `deploy/secrets/`.
- The backend's Ed25519 key pair: the private key goes to the backend, the public key to the AI.
- `deploy/ai/.env`, created from `deploy/ai/env.example`.
- A local embedding-model cache under `deploy/ai/models`. No embedding model is production-approved yet.
- A reachable LLM server. For Ollama on the same computer, add `docker-compose.local.yml` (see the guide).

None of these files is ever committed.

**The existing installation** is started with [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md), always with this list of files. Without
`docker-compose.app-role.yml` the backend returns to the database **superuser** connection, without any error:

```powershell
$env:COMPOSE_FILE = 'docker-compose.yml;docker-compose.local.yml;docker-compose.app-role.yml'
```

**First-start order, only for a new, empty installation** (then switch to the
[restricted database role](docs/deployment/README.md#restricted-database-role)):

```bash
# Preparation: starts no containers
docker compose config --quiet
docker compose build                                             # ai-index runs the image of ai

# First start: these start containers, in this order
docker compose --profile tools run --rm ai-index                 # 1. build the document index (exit code 0, failed=0)
docker compose --profile tools run --rm ai-index python -m ai.services.rag.ingest --verify   # 2. "OK ... manifest=verified"
docker compose up -d database migrate backend                    # 3. database, migrations, API
curl -fsS http://127.0.0.1:18000/health/db                       #    API and database answer
docker compose run --rm backend python -m app.bootstrap          # 4. once: first organization, hospital and administrator (asks)
docker compose up -d ai                                          # 5. AI service, only after steps 1-2 succeeded
docker compose --profile frontend up -d --build frontend         # 6. web app, on http://127.0.0.1:13000
```

The index job is never part of a normal start or restart: run it again only when the documents or the embedding
settings change. Without an index, the AI service refuses to start (fail closed).

Detailed instructions, failure handling and operator decisions (CORS, API docs exposure, Ollama connectivity,
file permissions, TLS):
- [docs/deployment/README.md](docs/deployment/README.md): whole-system Compose deployment.
- [docs/deployment/ai-service.md](docs/deployment/ai-service.md): the AI service (configuration, health, logging,
  rollback).

## Testing and validation

**Automated tests are not deployment validation.** They ran on a Windows development machine:

| Suite | Result | Date |
|---|---|---|
| AI service | 3,487 passed, 23 skipped | 26&nbsp;Dec&nbsp;2026 |
| Web | 89 passed; type check, lint and build without errors | 26&nbsp;Dec&nbsp;2026 |
| Mobile (Flutter) | 331 passed | 26&nbsp;Dec&nbsp;2026 |
| Backend with PostgreSQL 17.11 | 1,560 passed, 18 skipped | 8&nbsp;Dec&nbsp;2026 |
| Backend without a database | 970 passed, 608 skipped (they need PostgreSQL) | 8&nbsp;Dec&nbsp;2026 |
| End-to-end smoke test (backend, AI service, scripted model, PostgreSQL) | 21 checks passed | 8&nbsp;Dec&nbsp;2026 |

The rows of 8 December are documented, with their commands, in
[docs/release/FINAL_QA_REPORT.md](docs/release/FINAL_QA_REPORT.md). Later backend work has its own results:
[contracts and reports](docs/CONTRACTS_REPORT.md), [inventory](docs/INVENTORY_REPORT.md). The rows of 26 December are local
runs without a report in the repository.

**Checked by hand on the same machine (2026-12-24).** Backend, AI service, a local model (Ollama), PostgreSQL 17.11 and the
web app ran together, and the web app was checked in a browser for all four roles. The Android debug APK builds; the mobile
app's code was checked against the running backend on the PC, not on a phone. `docker-compose.yml` is valid against the
official Compose schema.

Release status: [docs/release/RELEASE_CHECKLIST.md](docs/release/RELEASE_CHECKLIST.md). Earlier integration results:
[BACKEND_AI_INTEGRATION_REPORT.md](BACKEND_AI_INTEGRATION_REPORT.md).

## Known limitations

**Not validated yet**

- **Physical Android phone.** Installation, camera (QR and photos) and stored sessions are untested on a device.
- **AI service in Docker.** Its image and document index are built, but the container has not been started.
- **Restore in Docker.** A backup was restored and checked in a throwaway container, not yet in a real installation.
- **Linux host permissions.** The documented least-privilege ownership of secrets and keys is untested.
- **Container-to-Ollama connectivity.** The AI container has not reached a model server.

**Open before production**

- TLS or a reverse proxy, with a rate limit for password-reset requests there.
- Approval of an embedding model (the P18 evaluation is not closed).
- The backend runs one worker: sign-outs and the AI data tokens are kept in its memory.
- The document index is shared by all organizations, so only public reference documents may be indexed.
- The clause texts of the contract protocol need a legal review.

**AI assistant**

- An answer can be wrong, also with `PASS`. Answers of small local models vary.
- The claim-by-claim check reads English only.
- The assistant cannot look up maintenance contracts.

## Documentation

| Topic | Where |
|---|---|
| Status of every module, tests, security review, open points | [docs/release/GRADUATION_STATUS.md](docs/release/GRADUATION_STATUS.md) |
| User guide, roles and permissions | [docs/USER_GUIDE.md](docs/USER_GUIDE.md) |
| Demonstration: start, stop, data, scenario | [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) |
| Backend: setup, structure, tests | [backend/README.md](backend/README.md) |
| AI service | [ai/README.md](ai/README.md), [docs/ai/](docs/ai/) |
| AI answer verification (QVL) | [docs/ai/quality-verification-layer.md](docs/ai/quality-verification-layer.md) |
| Release status and final QA | [docs/release/](docs/release/) |
| Backend ↔ AI contract | [docs/api/ai-service-contract.md](docs/api/ai-service-contract.md) |
| Mobile API contract | [docs/api/mobile-contract.md](docs/api/mobile-contract.md) |
| Database and migrations | [database/README.md](database/README.md), [docs/database/](docs/database/) |
| Deployment | [docs/deployment/](docs/deployment/) |
| Web app | [frontend/README.md](frontend/README.md) |
| Mobile app | [mobile/README.md](mobile/README.md) |
| Contracts, reports and inventory | [docs/CONTRACTS_REPORT.md](docs/CONTRACTS_REPORT.md), [docs/INVENTORY_REPORT.md](docs/INVENTORY_REPORT.md) |

## Team

IMedora is the joint work of four teams:

- Development Team
- Hardware / Biomedical Engineering Team
- AI Team
- UI/UX Team

It is built on the open-source projects named in the [technology stack](#technology-stack).

## License and project status

The repository is public and the project is under development. The repository has no license file, so no permission to use, copy
or distribute the code is granted.
