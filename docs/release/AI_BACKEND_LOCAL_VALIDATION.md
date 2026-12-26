# IMedora — AI backend: local validation and production backlog (2026-12-10)

**Scope.** This document closes the *AI backend local-development and Flutter-handoff* milestone. It does not
close the IMedora project.

**Not a production result.** Everything below ran on one Windows development machine, natively (no Docker), against a
test database. Nothing here is deployed or production-ready.

- Branch `integration/ai-backend-b9` at `8bbd05d`.
- Flutter guide: [`../api/mobile-integration-status.md`](../api/mobile-integration-status.md), "AI backend handoff".
- Contract: [`../api/mobile-contract.md`](../api/mobile-contract.md) §4.5.

## Environment

| Part | Setup |
|---|---|
| Backend | uvicorn, 1 worker, `127.0.0.1:8000`, `APP_ENV=development`, database `imedora_integration_test` (PostgreSQL 17) |
| AI service | `python -m ai.service`, `127.0.0.1:8100`, `AI_ENVIRONMENT=development` (production mode is refused; see B-1) |
| Model | Ollama `127.0.0.1:11434`, `qwen3:4b-instruct-2507-q4_K_M`, local GPU, OpenAI-compatible provider |
| RAG | `intfloat/multilingual-e5-small` @ `614241f6…`; candidate index: 8 documents, 4,372 chunks, 384 dimensions (evaluation candidate, P18 not closed) |
| Backend → AI | `AI_SERVICE_URL=http://127.0.0.1:8100`, Ed25519 signed context (key pair checked), `AI_DATA_CALLBACKS_ENABLED=false` (default) |
| Test data | Exactly one synthetic organization `SYN-AICHAT`, one hospital `SYN-AICHAT-H1`, one `department_user` without a department (owner-approved). No other rows except the automatic audit row of the user's creation. |

Every secret was passed to the processes through environment variables or files. Nothing was printed or committed.
The local launch scripts and test tools live outside the repository (`D:\imedora\localhost\native-run`).

## Acceptance matrix

| Area | Result | Evidence |
|---|---|---|
| Candidate RAG index | PASS | `ai.services.rag.ingest --verify`: OK. The embedder id matches the configuration. Files byte-identical before and after. |
| AI service startup and readiness | PASS (development) / FAIL (production) | `/health/live`, `/health/ready`, `/health/provider` 200. Production refused: `CONFLICTING_ENV_FILE` (B-1). |
| Login and `GET /auth/me` | PASS | 200; role, organization and hospital correct. Wrong password gives 401. |
| English chat via `POST /api/v1/ai/chat` | PASS | 200, 6.5 s (first call), QVL `PASS`. |
| Arabic chat via the API | PASS (status, shape and QVL) | 200, 1.2 s, `REVIEW_REQUIRED` (QVL-GRD-010). The answer language was verified against the AI service directly, not captured through the API. |
| Document RAG via the API (EN / AR) | PASS | 200, 4.8 s / 4.6 s, `source_type: rag_document`. EN `REVIEW_REQUIRED` (QVL-GRD-007, 1 unsupported claim of 9 checks); AR `REVIEW_REQUIRED` (QVL-GRD-010). |
| Response contract (`text`, not `message`) | PASS | Live OpenAPI schema and the backend's own models. The keys captured for every 200 match. 26 offline parser tests. |
| Signed context and user scope | PASS | Each chat carried a `bk-` correlation id. The AI saw the synthetic user and organization and no hospitals (department user). `ai_data_reads=off`. |
| Signed-context rejection (AI side) | PASS | Unknown key, wrong issuer or audience, expired, replayed, missing, duplicate header: 401/400. |
| Invalid authentication (API) | PASS | No token, garbage, tampered signature, tampered payload: 401. |
| AI unavailable / timeout | PASS | Backend instances pointed at a closed port, or with a 1 s deadline: 503 `ai_unavailable` (2.5 s / 1.5 s). |
| Scope fields in the body | PASS (ignored) | `organization_id` / `hospital_id` are dropped (200, scope unchanged). A `device_id` from a department user without a department gives 403. |
| Cross-tenant isolation (two organizations) | BLOCKED | Needs a second synthetic tenant (not approved). Covered by the backend's DB integration tests, not run here. |
| Hospital-record answers (data callbacks) | BLOCKED | Callbacks off; no devices; department user. |
| Chat history end to end | BLOCKED | Not exercised live. The request schema and limits are unit-tested. |
| Unit tests (no database) | PASS | Backend auth/chat/AI/errors/mobile contract: 286 passed, 61 skipped (the PostgreSQL tests). AI chatbot/QVL/trust/HTTP service/data provider: 469 passed. |
| Loopback-only exposure | PASS | 8000, 8100 and 11434 are bound to 127.0.0.1; LAN connections refused. |
| Log secret scan | PASS | 0 occurrences of database passwords, JWT secret, private key, password hashes or tokens in the run logs. |
| Flutter app against the API | BLOCKED | No Flutter SDK on this machine; the app still uses mocks. |

**Live re-run limitation.** The synthetic user's password existed only in memory during the 2026-12-10 run. A new
authenticated run needs an owner-approved password reset (`scripts.create_user --reset-password`, which writes an
audit row). The first local run read the answer from `message` instead of `text`, so it recorded no answer lengths.
The corrected parser (outside the repository) asserts a non-empty `text` and the full response structure.

## Production and quality backlog

Priorities:
- **P0**: blocks any production release.
- **P1**: needed before real users.
- **P2**: quality and operations.

| # | Pri | Item | Why it matters | What to do | Proof of completion |
|---|---|---|---|---|---|
| B-1 | P0 | `ai/.env` production conflict | The AI service refuses to start in production: `CONFLICTING_ENV_FILE` (`ai/.env` defines `LLM_*` but is not the selected file). | Owner decides: remove the `LLM_*` lines from `ai/.env`, or select a production file explicitly with `AI_ENV_FILE`. No secrets in the repository. | AI startup log `production_guard=passed`, no violations. |
| B-2 | P0 | Docker/WSL deployment and acceptance | Nothing has been built or run in containers. | Run [`../deployment/README.md`](../deployment/README.md) "Runtime verification" on a Docker host: build, first start, `migrate`, index job, health. | [`RELEASE_CHECKLIST.md`](RELEASE_CHECKLIST.md) runtime rows DONE, with logs. |
| B-3 | P0 | Production secrets and configuration | Local runs used development settings and locally generated keys. | Production JWT secret, database URL, Ed25519 key pair, `CORS_ORIGINS`, TLS / reverse proxy, `API_DOCS_ENABLED`, all from a secret store. | Production guard passes; config review signed off; no secret in the image or repository. |
| B-4 | P0 | PostgreSQL network exposure | The local server listens on `0.0.0.0:5432` (LAN-reachable). | Bind to localhost or the container network only; restrict `pg_hba.conf`; least-privilege roles. | `Get-NetTCPConnection` / `ss -ltn` shows no wildcard bind; LAN connection refused. |
| B-5 | P1 | Cold model load vs request timeout | Loading the model takes about 40 s locally, longer than the 30 s backend deadline, so the first chat gets a 503. | Keep the model loaded (Ollama `keep_alive`) and warm it at startup, or schedule a warm-up; revisit the timeouts only together with B-2. | A chat right after a restart returns 200 within the deadline. |
| B-6 | P1 | Cross-tenant isolation (live) | Only one tenant has been exercised live. | Owner-approved second synthetic organization, hospital and user (and devices); try cross-tenant `device_id` and chats. | 404/403 across tenants; the AI log shows only the caller's scope. |
| B-7 | P1 | Hospital-data callbacks | The `structured_data` answers (Decision 7) were not run live. | Enable `AI_DATA_CALLBACKS_ENABLED` in a test environment with technician/admin users and synthetic devices; check the route allowlist, budget and revocation. | Callback log lines `outcome=allowed` only for allowlisted GET routes; refusals for everything else; tests green. |
| B-8 | P1 | Arabic QVL and terminology | Every Arabic answer is `REVIEW_REQUIRED` (QVL-GRD-010). One answer rendered "preventive maintenance" as "predictive" (التنبؤية). | Arabic claim checking in QVL; terminology glossary; native-speaker review (relates to the P18 evaluation, which is not closed). | Arabic answers verified claim by claim; reviewed sample without terminology errors. |
| B-9 | P1 | Full Flutter runtime validation | The app runs on mocks. | Implement the steps in [`mobile-integration-status.md`](../api/mobile-integration-status.md) and run the end-to-end check on a device or emulator. | Login → chat (EN/AR, RTL) → error states, recorded on a device. |
| B-10 | P2 | Chat history | It is stateless on the server and not validated live. | Validate multi-turn `history` through the API; decide whether server-side persistence is wanted (product decision). | Live multi-turn test; a decision recorded. |
| B-11 | P2 | AI keeps working after the backend times out | The AI service finishes a request (7.4 s seen) after the backend has already returned 503. | Cancel the agent work when the client disconnects, or align the deadlines. | AI log shows the cancellation; no work after the deadline. |
| B-12 | P2 | Document titles in replies | The app cannot show which manual was used. | If wanted: add an additive `sources` field to `AiChatResponse` (contract change, versioned). | Contract test and documentation updated. |
