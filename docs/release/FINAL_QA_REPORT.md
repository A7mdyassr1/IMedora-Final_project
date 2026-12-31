# IMedora - Final Backend + AI QA report (2026-12-08)

**Scope:** the backend API and the standalone AI service, including QVL v1.0 (commit `7eb17f4`), on branch
`integration/ai-backend-b9`. **This is automated testing on a Windows development machine, not deployment
validation.** No Docker image was built and no container ran (see "Not covered").

## Environment

| Item | Value |
|---|---|
| Machine | Windows 11, no Docker engine |
| AI | repository `.venv`, Python 3.13 |
| Backend | `D:\imedora\venvs\backend`, Python 3.13 |
| Database | the disposable `imedora_integration_test` only, on a local **PostgreSQL 17.11** server (`SHOW server_version`, read-only), migrated to `0006_phase6_hardening`. Role: LOGIN, no SUPERUSER / CREATEDB / CREATEROLE / REPLICATION / BYPASSRLS. |
| Model | none. The AI suites and the E2E test use mock or scripted models; no model server was contacted. |

## Results

All runs: **0 failed, 0 errors.**

| # | Suite | Command | Result |
|---|---|---|---|
| 1 | AI, full, on the **committed** tree (`f63b3de` + the 30 QVL files only, in an isolated git worktree) | `python -m pytest ai -q` | **2902 passed, 13 skipped** |
| 2 | AI, full, on the working tree (also contains uncommitted P18 evaluation-harness work) | `python -m pytest ai -q` | 3151 passed, 13 skipped. The 249 extra tests are the uncommitted P18 harness tests (`ai/evaluation/xling/tests`: 1183 passed / 7 skipped in the working tree vs 934 at HEAD). |
| 3 | Backend, no database (`TEST_DATABASE_URL` unset; DB tests skip) | `cd backend; python -m pytest -q` | **970 passed, 608 skipped** |
| 4 | Backend, PostgreSQL integration | `backend\scripts\run_integration_tests.ps1 -PytestArgs '-q'` (read-only preflight, then pytest) | **1560 passed, 18 skipped** |
| 5 | Backend QVL/AI units on the committed tree (isolated worktree) | `pytest tests/test_ai_verification_unit.py tests/test_ai_client_unit.py tests/test_ai_context.py tests/test_ai_token.py tests/test_deployment_files.py` | 339 passed, 24 skipped |
| 6 | Local end-to-end smoke: real backend + real AI service, scripted model, PostgreSQL | `tests\e2e\run_e2e_smoke.ps1` | **21 passed, 0 failed** |
| 7 | Deployment static checks | `pytest ai/tests/test_deployment_config.py ai/tests/test_deployment_preparation.py`; `backend: pytest tests/test_deployment_files.py` | 57 passed; 170 passed, 12 skipped (the 12 are deferred by owner decision Q1(a)) |
| 8 | Static types (mypy 2.4.1, `--follow-imports=silent`) | `ai/quality/`, `ai/models/verification.py`, `ai/models/chat.py`, `ai/agents/chatbot/agent.py`; backend `ai_client.py`, `ai_chat_service.py`, `schemas/ai.py` | QVL modules: 0 errors. `agent.py`: 9 errors, all pre-existing (identical count at the previous commit, none on a changed line). Backend: 1 pre-existing error (`ai_client.py`, implicit `Optional` for `transport`, present at the previous commit). |

### What the E2E smoke test checked (run `e2e-20261208T203222Z`)

- **Health:** backend `/health` and AI `/health/ready` both answer 200.
- **Login and devices:** logins work, a wrong password gets 401, and devices are created through the API.
- **Tenant isolation:**
  - another organization's device returns 404;
  - another organization's user gets 404 before the AI is called.
- **AI chat as a technician:**
  - chat without sign-in returns 401;
  - the technician's chat returns 200 with the AI's answer;
  - the AI reads the device back through the backend with the read-only data token (Decision 7);
  - **QVL**: the answer carries the AI service's own verification (`outcome=PASS checked=True`), not the backend's
    missing-verification fallback;
  - the chat log line records `ai_data_reads=1` and `verification=PASS`.
- **AI chat as a department user:** no data token is issued (`ai_data_reads=off`).
- **Logs and cleanup:** no token or password appears in the backend log, and every synthetic row is removed.

## QVL v1.0 verification summary

- **Catalogue:** exactly 24 rules under `qvl-1.0`: 7 `BLOCK` (QVL-SCP-001 to 005, QVL-GRD-001, 002), 15
  `REVIEW_REQUIRED` and 2 `PASS` (QVL-GRD-000, QVL-SYS-001). Every id, name and outcome is pinned by
  `ai/tests/test_qvl_rules.py`. The withdrawn draft ids QVL-DAT-002 and 003 are documented as never used and never
  reused.
- **Documentation:** the rule table in `docs/ai/quality-verification-layer.md` matches the code, 24 of 24 rows.
- **Tested behaviours:**
  - the worst rule wins;
  - `BLOCK` withholds the generated text, its sources and its issues;
  - the scope re-check blocks evidence from another organization or hospital, and evidence of unverifiable
    provenance, and writes a security event that contains counts only;
  - a gate error is `REVIEW_REQUIRED`;
  - in the backend, a missing or unreadable verification is `REVIEW_REQUIRED` (QVL-SYS-003), the notice is appended
    once (bilingual for Arabic), and the outcome is never `PASS`;
  - the response field is additive;
  - no content is logged.

## Not covered (runtime NOT validated)

- Docker image builds and container startup (no Docker engine on this machine).
- Migrations on `postgres:16`, the Compose image. They were validated on PostgreSQL 17.11 only.
- Linux host permissions for the secret and key files.
- The AI container reaching Ollama or any other model server.
- Real deployment and production operation.
- Clients: the web frontend is an empty scaffold, and the Flutter app runs on mock data and is not connected.
