# IMedora - Release checklist (Backend + AI, 2026-12-08)

Status words:
- **DONE**: evidence exists (linked).
- **PENDING**: work or a decision is still needed.
- **BLOCKED (external)**: needs an environment, a person or a decision outside this repository.

**IMedora is not released or deployed.** This list says what stands between the current branch and a first
deployment.

## Code and tests

| Item | Status | Evidence |
|---|---|---|
| Backend API (B1-B14) integrated with the AI service | DONE | commit `b5ea4ef`; [BACKEND_AI_INTEGRATION_REPORT.md](../../BACKEND_AI_INTEGRATION_REPORT.md) |
| Signed context (Ed25519), tenant scope, read-only data callbacks (Decision 7) | DONE | [ai-service-contract.md](../api/ai-service-contract.md); E2E smoke 21/21 |
| QVL v1.0 answer verification (24 rules, backend forwarding, missing = `REVIEW_REQUIRED`) | DONE | commit `7eb17f4`; [quality-verification-layer.md](../ai/quality-verification-layer.md) |
| Final QA: AI, backend (no DB and PostgreSQL), E2E, static checks | DONE (0 failures) | [FINAL_QA_REPORT.md](FINAL_QA_REPORT.md) |
| Deployment preparation (Compose, health checks, first-start order, permissions guidance) | DONE (static only) | commit `f63b3de`; [docs/deployment/](../deployment/) |
| Pre-existing type-check findings (9 in `agent.py`, 1 in backend `ai_client.py`) | PENDING (not release-blocking; predate this release work) | [FINAL_QA_REPORT.md](FINAL_QA_REPORT.md) #8 |

## Runtime validation (needs a Linux host with Docker)

| Item | Status |
|---|---|
| `docker compose config` / `build` (backend both targets, `ai`, `ai-index`) | BLOCKED (external): no Docker on the preparation machine |
| First start on empty volumes: index job, `--verify`, database health over TCP, `migrate`, backend, `/health/db`, `ai` `production_guard=passed` | BLOCKED (external) |
| Migrations on `postgres:16` (validated on PostgreSQL 17.11 only) | BLOCKED (external) |
| Linux host permissions for secrets and keys (least-privilege ownership) | BLOCKED (external) |
| AI container → Ollama (or another model server) connectivity | BLOCKED (external) |
| Memory and CPU limits measured | BLOCKED (external) |
| Local native-Windows run (backend + AI + local model, one synthetic user, no Docker) | DONE (local development only, 2026-12-10): [AI_BACKEND_LOCAL_VALIDATION.md](AI_BACKEND_LOCAL_VALIDATION.md), with the production backlog B-1…B-12 |

Procedure: [docs/deployment/README.md, "Runtime verification"](../deployment/README.md#runtime-verification-pending--do-this-on-linux-with-docker).

## Operator and owner decisions

| Item | Status |
|---|---|
| `CORS_ORIGINS`, `API_DOCS_ENABLED`, TLS / reverse proxy, Ollama topology | PENDING (operator): [deployment README, "Operator decisions"](../deployment/README.md#operator-decisions-before-the-first-start) |
| Production embedding model | BLOCKED (external): depends on the P18 evaluation, which is not closed (owner decisions and human reviewers required) |
| Hash-locked AI dependencies, vulnerability audit, base image pinned by digest | PENDING: [ai-service.md §5, §12](../deployment/ai-service.md) |
| Push of `7eb17f4` (QVL) and `1db770e` (release docs) | DONE: pushed with owner approval on 2026-12-08; `origin/integration/ai-backend-b9` = `1db770e` |
| P18 evaluation-harness work (uncommitted `ai/evaluation/xling/` files and `docs/ai/rag-retrieval.md`) | BLOCKED (external): it may be committed only after the P18 technical review and the owner's commit decision (governance v7 EVAL-21u, C-1); not part of this release |
| Integration notes `BACKEND_AI_INTEGRATION_AUDIT.md`, `BACKEND_AI_INTEGRATION_PLAN.md` (never committed) | DONE: archived outside the repository with owner approval on 2026-12-08, in `D:\imedora\reports\integration-archive\` (SHA-256 in `SHA256SUMS.txt`) |
| Merge of `integration/ai-backend-b9` into `main` | PENDING (owner): not requested yet |

## Not part of this release

- Web frontend: empty scaffold.
- Flutter app integration: the app runs on mock data. It does not read QVL `verification` yet; the reply text
  alone is safe to show.
- Verification of reports and exports: a future contract only, not implemented.
- Nginx proxy, the restricted database role in the containers, and the reminders service: deferred by owner decision
  Q1(a).
