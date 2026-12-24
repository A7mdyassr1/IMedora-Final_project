# IMedora — Backend ↔ AI Integration Report (Phase 4 + verification)

> **Status note (added 2026-12-08, after the fact).** This report records the state *before* its changes were
> committed. They were committed in `b5ea4ef` and pushed, so the "uncommitted" statements below (§15, O-6) are
> historical. Later commits: `f63b3de` (deployment preparation), `7eb17f4` (QVL v1.0), `1db770e` (release docs).
> Current test results: [docs/release/FINAL_QA_REPORT.md](docs/release/FINAL_QA_REPORT.md).

| | |
|---|---|
| Date | 2026-12-08 |
| Branch / HEAD | `integration/ai-backend-b9` @ `93e1bfc` (unchanged; no commit, push, deployment or publication) |
| Approved by owner | Phase 4 with Q1 = (a) minimal deployment scope, Q2 = yes (three exact pins), Q3 = (a) disposable test database — **amended 2026-12-08:** the pre-existing `imedora_test` is preserved untouched; the tests use a new dedicated `imedora_integration_test` (§9.1, §11) |
| Inputs | `BACKEND_AI_INTEGRATION_AUDIT.md`, `BACKEND_AI_INTEGRATION_PLAN.md` (this folder) |
| Verdict | **INTEGRATED AND VERIFIED (backend + AI + PostgreSQL + local E2E)** (2026-12-08, §12–§14). Results, all with 0 failed: full backend suite against PostgreSQL `imedora_integration_test` 1525 passed / 18 skipped (environment or owner deferral); backend without a database 939 passed; AI 3034 passed / 12 skipped; local Backend + AI E2E smoke 20/20. Three defects were found by the first database run and fixed (§12.2). Not verified on this machine: the Docker image (no engine) and the clients (the web frontend is an empty scaffold; the Flutter app runs on mocks and no SDK is installed, §14) |

---

## 1. Summary

- **Already working before this pass (HEAD `93e1bfc`):** the AI service (`ai/`) and main's backend AI integration — Ed25519-signed
  single-use context on `POST /internal/v1/chat`, Decision-7 read-only data token with a 16-route allow-list, request logging without
  query values, one-worker deployment.
- **Found at the start:** the new backend (`integration_staging/backend_sources/backend_final_jana/backend`) had been copied over
  `backend/` at 2026-12-08 00:22, reverting that AI integration to the obsolete shared-key client (audit §0).
- **Done in this pass:** main's AI layer restored exactly; the 9 two-sided Python/doc files merged hunk by hunk with main as the base;
  the B11 overall chat deadline ported onto the signed-context client; all B10–B14 features kept (verified against their SHA-256
  manifest); Dockerfile/compose/.dockerignore extended for B12/B14 storage under Q1(a); deployment tests adapted (deferred ones visibly
  skipped); API docs added. No change to `ai/`, `database/`, `.claude/` or `integration_staging/` (694 files, hash-verified).

## 2. Safety measures

| Measure | Evidence |
|---|---|
| Backup before any change | `D:\imedora\backups\imedora-integration-ai-backend-b9-20261207T225041Z-pre-backend-merge.{bundle,-worktree.patch,-worktree.tar}` + `.sha256`. `sha256sum -c`: 3 × OK; `git bundle verify`: complete history; tar: 272 entries, 0 `.env`; the patch reverse-applies cleanly to the pre-change tree |
| Protected trees | SHA-256 manifest of `ai/`, `database/`, `.claude/`, `integration_staging/` (694 files) taken before the first edit; re-checked after all edits: **694/694 identical, no file added or removed** (§8) |
| Merges | `git merge-file` 3-way (base `687834b`, ours = HEAD, theirs = staged) into a scratch folder; every conflict resolved by hand and reviewed before copying into the repository |
| Git | no `git add`, commit, stash, branch, merge or push; HEAD files restored with `git checkout HEAD -- <8 explicit paths>`; the index has 0 staged entries |
| Secrets | no `.env` opened or printed; checks for `TEST_DATABASE_URL` tested presence only; no key material created |
| Database | no database contacted, created, migrated or changed (§5) |

## 3. Files changed in this pass and why

### 3.1 Restored exactly from HEAD `93e1bfc` (blob-identical, verified with `git hash-object`)

| File | Why |
|---|---|
| `backend/app/api/deps.py` | Decision-7 callback gate `check_ai_data_callback` (GET only, no department users, route allow-list, `cid` binding, call budget, value-free log) |
| `backend/app/api/endpoints/ai.py` | builds the signed-context `AiServiceClient` from the private-key file |
| `backend/app/core/security.py` | data token with `scp=read`, `aud=imedora-ai-data`, `jti`, `cid`; login tokens refuse those claims |
| `backend/app/core/logging_config.py` | `httpx`/`httpcore` at WARNING (no URLs at INFO); uvicorn access-log filter |
| `backend/app/repositories/hospital_repository.py` | `active_hospital_ids` (admin hospital scope in the signed context) |
| `backend/app/services/ai_chat_service.py` | signed context + data-token lifecycle (register, revoke when the chat ends), `db.rollback()` before the AI call |
| `backend/tests/test_ai_chat_api.py`, `backend/tests/test_ai_token.py` | tests of the above |

### 3.2 Merged (HEAD as base + staged hunks)

| File | Δ vs HEAD | Content |
|---|---|---|
| `backend/app/core/config.py` | +52 −0 | + `hide_input_in_errors`, CORS origin validation and no `*` in production, `import_*`, `avatar_*`, `reminder_days_ahead`, `api_docs_enabled`, byte properties. Kept: signed-context settings, data-callback settings, absolute key-path validator, `SECRETS_DIR`. **Not** taken: `ai_service_api_key`, `ai_token_expire_minutes` |
| `backend/app/main.py` | +4 −0 | + `API_DOCS_ENABLED` toggle for `/docs`, `/redoc`, `/openapi.json`; HEAD's `RequestLogMiddleware` kept |
| `backend/app/core/exceptions.py` | +14 −5 | + value-free DB error logs (`log_summary`/`log_stack`); HEAD's route-template log for unhandled errors kept |
| `backend/app/services/ai_client.py` | +8 −1 | HEAD's client + B11 **overall deadline** (`time.monotonic()` checked per chunk; raises `httpx.ReadTimeout` → 503 `ai_unavailable`). Nothing else from the staged client |
| `backend/requirements.txt` | +4 −0 | `cryptography==50.0.2` (HEAD) + `openpyxl==3.1.5`, `et-xmlfile==2.0.0`, `defusedxml==0.7.1` (B12) |
| `backend/tests/test_ai_client_unit.py` | +44 −0 | HEAD's tests + the two B11 deadline tests rewritten for `AiServiceClient(url, signer, timeout, transport)` / `chat(payload, CALLER)`; the trickle test also asserts the request path, a verifiable signed context and no `x-api-key` |
| `backend/tests/test_config.py` | +54 −0 | HEAD's `SECRETS_DIR` tests + staged CORS / value-free errors / docs-toggle tests |
| `backend/.env.example` | +19 −0 | HEAD's AI sections + B12–B14 settings; the staged `WEB_CONCURRENCY` / `FORWARDED_ALLOW_IPS` lines replaced by a note (one worker, no proxy yet) |
| `backend/README.md` | +95 −1 | HEAD's AI sections + B10–B14 sections; the staged "Deployment (B11)" section rewritten for Q1(a); deployment link → `docs/deployment/README.md`; integration status note |

### 3.3 Deployment (Q1(a))

| File | Δ vs HEAD | Content |
|---|---|---|
| `backend/Dockerfile` | +16 −5 | HEAD's `base`/`migrate`/`runtime` design kept (python 3.13, uid 10002, **`--workers 1`**, `--no-access-log`, read-only `/app`). `migrate`: exact pins from `backend/requirements-migrations.txt` via a BuildKit bind mount (replaces the unpinned `alembic>=1.13,<2.0`). `runtime`: `IMPORT_DIR=/data/imports`, `AVATAR_DIR=/data/avatars`, both created `0700` and owned by 10002 |
| `docker-compose.yml` | +6 −0 | backend: `avatars:/data/avatars` volume; `/data/imports` tmpfs `uid=10002,gid=10002,mode=0700`; top-level `avatars` volume. Nothing else (no proxy, no reminders service, no role wiring, no new environment variable) |
| `.dockerignore` | +13 −0 | + `/storage`, `backend/tests/`, `database/seeds/`, `database/tests/`, `**/venv/`, `*.egg-info/`, `*.zip`, `*.patch`, `*.bundle`. `ai/` deliberately **not** excluded (the AI image uses the same context) |
| `backend/tests/test_deployment_files.py` *(new, untracked)* | — | staged B11 test adapted to main's design: one worker, no `--proxy-headers`/`WEB_CONCURRENCY`, pinned migration install, exact runtime pins, AI sources stay in the build context, private import tmpfs and avatar volume, backend environment names only real settings, no root-`.env` interpolation. **12 staged tests kept unchanged and marked `skip`** with the reason "deferred by owner decision Q1(a)…" (proxy, restricted role, reminders service, smoke test). Two staged tests about `${VAR:-default}` interpolation (`test_secrets_have_no_defaults`, `test_compose_defaults_equal_the_api_defaults`) do not apply to main's file-secret design and were **replaced** by `test_secrets_are_files_and_nothing_is_interpolated` and `test_the_backend_environment_names_only_real_settings` |

**Deviation from the plan (Step 5), recorded:** the plan said the image would `COPY` `requirements-migrations.txt` and `backend/scripts`.
`ai/tests/test_deployment_config.py::test_backend_image_is_non_root_single_worker_keyless_and_without_test_tools` requires the backend
Dockerfile's `COPY` lines to be exactly HEAD's four, and `ai/` may not be changed. So the pins are **bind-mounted** (no `COPY`, still one
source of truth) and `backend/scripts` is **not** in the image (nothing runs it under Q1(a)); `run_reminders`/`setup_db_roles` run from a
checkout. Likewise `IMPORT_DIR`/`AVATAR_DIR` are set in the image, not in compose, because the AI test
`test_backend_has_an_explicit_allowlist` pins the backend's compose environment names.

### 3.4 Documentation

| File | Change |
|---|---|
| `docs/api/{analytics,avatars,imports,staff-documents-reminders-audit}.md` *(new)* | copied from staging; 3 passages reworded: links to `docs/deployment/README.md`, proxy caps described as "not wired yet (Q1(a))" |
| `docs/api/README.md` | HEAD's AI-contract line ("implemented on both sides") + links to the 4 new docs (staged "proposal" line dropped) |
| `docs/api/mobile-contract.md` | staged additions (`avatar_url`; `risk_level_changed`, `maintenance_due`, `qa_due`) **without** the reverse-proxy error table (Q1(a)) |
| `docs/README.md` | unchanged (the staged change only linked `docs/deployment.md`, which is not taken) |

### 3.5 Unchanged staged code kept in place (already in the working tree; verified)

59 B10–B14 `backend/` files (new endpoints, services, repositories, schemas, scripts, tests, `requirements-migrations.txt`):
**59/59 match `integration_staging/backend_sources/_manifests/backend_final_jana/SHA256SUMS.txt`.**

### 3.6 Local environment (outside the repository)

`D:\imedora\venvs\backend`: `pip install --no-deps openpyxl==3.1.5 et-xmlfile==2.0.0 defusedxml==0.7.1`. `pip freeze` before/after
differs by exactly these three lines; `pip check`: no broken requirements. No global Python change.

Second install (owner's completion mission: "Install Alembic only if it is declared by the project's dependency files. Use the exact
declared version"): `pip install -r backend/requirements-migrations.txt` → `alembic==1.20.1`, `Mako==1.4.3` (the declared pins) plus
`MarkupSafe==3.0.4` (Mako's required dependency, previously absent). A `--dry-run` first showed only these three additions; `pip freeze`
before/after differs by exactly these three lines; SQLAlchemy 2.1.8 and typing-extensions 4.16.0 already satisfied (not changed);
`pip check`: no broken requirements; `alembic --version` → 1.20.1.

### 3.7 Not changed in this pass but present in the diff

`ai/evaluation/xling/**` (12 files) and `docs/ai/rag-retrieval.md`: pre-existing, uncommitted P18 evaluation work from before this task.
Untouched (hash-verified).

## 4. Integration details

- **Routes:** 130 API operations (main 107 + 23 B10–B14): analytics 7, imports 6, staff 1, audit logs 2, avatars 3, device and
  maintenance-record documents 4. `POST /api/v1/ai/chat` is the only route that calls the AI service.
- **Frontend contract:** additive only (`avatar_url` on login and `/auth/me`; three new notification types). `/ai/chat` request and
  response schemas unchanged (`schemas/ai.py` identical on both sides).
- **Layering:** endpoints → services → repositories → models, unchanged; every new route depends on `get_current_user`; read scope
  from `core/access.py` (`scope_for`), identical on both sides.

## 5. Database verification and migration status

| Item | Status |
|---|---|
| Connection | `backend/app/core/database.py`: lazy engine from `DATABASE_URL` (SecretStr), pool 5+10, `pool_pre_ping`; staged `hide_parameters=True` kept |
| Models / migrations | unchanged and identical on both sides: 17 models; Alembic chain `0001_phase1_core → … → 0006_phase6_hardening`, single head, `target_metadata = None`; no migration created |
| Migrations executed | **none**, against any database |
| Database changes | **none**; no database contacted. Tests that need PostgreSQL were skipped (no `TEST_DATABASE_URL`); others used the suite's unreachable dummy URL `127.0.0.1:1` |
| Tenant isolation | `AccessScope` unchanged; new code uses `scope_for` / admin-only checks / organization+owner binding; the reminder job sends only to staff of the device's own organization and hospital |

## 6. AI security verification

| Property | How verified | Result |
|---|---|---|
| Signed Ed25519 context, `POST /internal/v1/chat` | `ai_client.py` diff vs HEAD = deadline only; `CHAT_PATH = "/internal/v1/chat"`; `test_ai_client_unit.py` (signature verifies with the key pair, fresh context per request, path, no `x-api-key`); AI side `test_backend_context_contract.py` verifies the backend signer with the AI's real verifier | pass |
| No shared-key authentication | grep of `backend/`, `docker-compose.yml`, `.dockerignore` for `ai_service_api_key`, `AI_SERVICE_API_KEY`, `AI_TOKEN_EXPIRE`, `ai_token_expire`, `X-API-Key`: only 4 test assertions that the header is **absent**; no `"/v1/chat"` outside `/internal/` | pass |
| Read-only data token + allow-list | `deps.py`/`security.py`/`ai_data_access.py` = HEAD; `test_ai_token.py` (non-DB part); route check: 16 allow-listed routes all exist as GET routes; the AI provider's 16 routes equal the allow-list; **0** of the 23 new operations on the allow-list (fail-closed) | pass (DB-backed callback tests: not run, §9.1) |
| Tenant / hospital context | signed context built in `ai_chat_service.py` (HEAD) from `AccessScope`; `active_hospital_ids` restored | code restored; DB-backed `test_ai_chat_api.py` cases not run |
| Timeouts / errors | 503/502/403 mapping (HEAD) + overall deadline; trickle test cut off < 1.5 s with a 1 s deadline | pass |
| Logging | `test_request_logging.py` (route templates, no bodies, httpx quiet): 6 tests that failed before this pass now pass | pass |
| One worker | `--workers 1` in the runtime stage; no `WEB_CONCURRENCY`/`--proxy-headers`; backend and AI deployment tests | pass |
| Import-preview / avatar storage | Dockerfile `0700` dirs owned by 10002; compose tmpfs `uid=10002,gid=10002,mode=0700` and `avatars` volume; deployment tests | static checks pass; **not built or run** (no Docker) |

## 7. Tests and checks — exact commands and results

Backend commands run from `backend/` with `D:\imedora\venvs\backend\Scripts\python.exe` (Python 3.13.15), `PYTHONDONTWRITEBYTECODE=1`,
`-p no:cacheprovider`. AI commands from the repository root with `.venv\Scripts\python.exe`.

### 7.1 Before integration (audit baseline, for comparison)

| Command | Result |
|---|---|
| `pytest tests/test_ai_context.py tests/test_ai_client_unit.py tests/test_ai_token.py tests/test_request_logging.py tests/test_config.py` | 91 passed, **6 failed**, 10 skipped (all failures in `test_request_logging.py`) |
| full suite `pytest -q -rfE` | interrupted: 2 collection errors (`openpyxl` missing) |
| full suite `--continue-on-collection-errors` | started, then stopped on the owner's instruction: **no result** |
| AI: `pytest ai/tests/test_backend_context_contract.py ai/tests/test_backend_data_provider.py ai/tests/test_auth_context.py` | 141 passed |

### 7.2 After integration

| # | Check | Command | Result |
|---|---|---|---|
| 1 | Grep gates | see §6 | pass |
| 2 | Routes and allow-list | scratch script `check_routes.py` (imports `create_app`, dummy DB URL, no `AI_*` env) | 130 operations; 16/16 allow-listed routes present; AI provider routes == allow-list; 0 new routes allow-listed; exit 0. (A first run reported a mismatch for `/api/v1/devices`; cause: an off-by-one slice in the script's text parsing of the AI module, fixed and re-run) |
| 3 | Deployment files (backend) | `pytest -rs tests/test_deployment_files.py` | **170 passed, 12 skipped** (all 12: Q1(a) deferral) |
| 4 | Deployment files (AI side) | `pytest ai/tests/test_deployment_config.py ai/tests/test_deployment_preparation.py` | **57 passed** |
| 5 | Targeted backend (AI, auth, config, logging, deployment, B12/B14 units, DB-error logs) | `pytest -rfE tests/test_ai_context.py tests/test_ai_client_unit.py tests/test_ai_token.py tests/test_request_logging.py tests/test_config.py tests/test_security.py tests/test_deployment_files.py tests/test_imports_unit.py tests/test_avatar_unit.py tests/test_documents_unit.py tests/test_db_errors.py` | **437 passed, 0 failed, 24 skipped** (12 Q1(a) deferrals, 12 `test_ai_token.py` PostgreSQL cases) |
| 6 | Full backend suite (no `TEST_DATABASE_URL`) | `pytest -p no:cacheprovider -q -rfE` | **823 passed, 0 failed, 604 skipped**, exit 0, 1277 s. The skips are the PostgreSQL-backed tests ("Set TEST_DATABASE_URL …") plus the 12 Q1(a) deferrals; a per-reason breakdown was not captured in this run (it will be with the database run) |
| 7 | Full AI suite | `env -u IMEDORA_REAL_MODEL_TEST -u IMEDORA_SEMANTIC_BENCHMARK -u IMEDORA_XLING_REAL_MODELS .venv\Scripts\python.exe -m pytest ai --ignore=ai/tests/test_semantic_rag_benchmark.py -p no:cacheprovider -q -rfE` (repository root) | **3034 passed, 0 failed, 12 skipped**, exit 0, 151 s. Skips: opt-in real-provider / real-model tests (not run, no paid or network API). The 2026-11-29 baseline was 2785 passed / 12 skipped; the difference is the uncommitted P18 xling tests now present in the tree |
| 7a | Backend starts as a real process | scratch `start_check.py`: `uvicorn app.main:app --workers 1 --no-access-log` on 127.0.0.1:8765, `DATABASE_URL` = unreachable dummy (the root `.env` database never used), no `AI_*` | started; `GET /health` 200; `GET /api/v1/health/db` 503 `unreachable` (expected); `/openapi.json` 130 operations; `POST /api/v1/ai/chat` and `GET /api/v1/analytics/overview` without a token → 401 `unauthorized`; request log lines carry `route=<template>`; uvicorn's access line shows `q=[redacted]`; the probe value `PATIENT-SECRET-77` is **absent** from the server log. (Two earlier attempts hung in the driver — a pipe held open by the venv launcher's child process — and were stopped; no process was left on the port) |
| 8 | pyright (changed backend files; `D:\imedora\venvs\typecheck`) | `python -m pyright --pythonpath <backend venv> <13 files>` vs the same files at HEAD (staged `test_deployment_files.py` for that file) | merged 331 errors vs HEAD 252. Per file: `config.py` 3→3, `exceptions.py` 2→1, `ai_client.py` 1→1, `test_config.py` 5→5, `test_deployment_files.py` 5→5, `test_ai_client_unit.py` 236→316. All 316 in the last file are in HEAD's lines (none in the ported tests): the pre-existing `Settings(**BASE, …)` pattern reports every non-`str` field per call, and `Settings` gained 16 fields. **No new type error in changed logic** |
| 9 | Protected trees | `sha256sum -c` of the 694-file manifest | 694/694 OK, no files added/removed |
| 10 | Staged code integrity | SHA-256 of 59 staged-only backend files vs the staging manifest | 59/59 match |

### 7.3 Not executed (blocked or out of scope)

| Test / check | Why |
|---|---|
| ~~PostgreSQL integration tests~~, ~~`alembic upgrade head` on `imedora_integration_test`~~, ~~end-to-end smoke test~~ | **all run since then; see §12 and §13.** `imedora_test` was never migrated or used |
| `test_db_roles.py` (5 tests) | skipped by design: the test role has no `CREATEROLE` (least privilege) |
| `test_seed_smoke.py` (1 test) | opt-in, needs a separate seeded `imedora_seedtest`; not requested |
| Docker build / `docker compose config` / container run | no Docker engine on this machine |
| AI real-provider tests | opt-in (`IMEDORA_REAL_MODEL_TEST=1`), not requested |

## 8. Git state

| Item | Value |
|---|---|
| Branch / HEAD | `integration/ai-backend-b9` @ `93e1bfc` = `origin/integration/ai-backend-b9` |
| Last reflog entry | `HEAD@{2026-11-29 16:17:01 +0200}: commit: feat(ai): complete independent AI development` — **no commit, reset, checkout of a branch, merge, push or deployment in this work** |
| Index | 0 staged entries (nothing `git add`-ed) |
| `git status --porcelain` | 175 `M`, 54 `??`, 0 deleted. Of the 175, **46 have content changes** vs HEAD (`git diff --ignore-cr-at-eol --shortstat HEAD`: 46 files, +1526 −196); the other 129 differ only in line endings (`core.autocrlf=true`; the copied files are LF) |
| The 46 content changes | **29 under `backend/`**: 19 tracked files modified by B10–B14 (kept as copied, manifest-verified: `endpoints/{attachments,auth}.py`, `router.py`, `core/{database,db_errors}.py`, `middleware/upload_limit.py`, `repositories/{attachment,notification}_repository.py`, `schemas/{auth,user}.py`, `services/{attachment,auth,device,notification,risk}_service.py`, `storage/local.py`, `tests/{conftest,test_attachment_delete_api,test_database}.py`) + 10 merged/rebuilt in this pass (`core/config.py`, `main.py`, `core/exceptions.py`, `services/ai_client.py`, `requirements.txt`, `tests/test_ai_client_unit.py`, `tests/test_config.py`, `.env.example`, `README.md`, `Dockerfile`); **4 root/docs**: `docker-compose.yml`, `.dockerignore`, `docs/api/README.md`, `docs/api/mobile-contract.md`; **13 pre-existing P18 files** (`ai/evaluation/xling/**` 12, `docs/ai/rag-retrieval.md`) not touched by this work |
| Untracked (54 entries; git lists a new directory as one entry) | 31 `backend/` entries (the B10–B14 new files incl. the `services/imports/` directory, and the adapted `tests/test_deployment_files.py`), 4 new `docs/api/*.md`, the 3 `BACKEND_AI_INTEGRATION_*.md` reports, `integration_staging/`, `.claude/`, 14 pre-existing P18 `ai/evaluation/xling/` entries |
| Restored files | the 8 files of §3.1 are blob-identical to HEAD, so they no longer appear as changed |

## 9. Remaining issues and limitations

### 9.1 Blocker — PostgreSQL test database (Q3)

**What was inspected (no credential used or exposed):**

| Check | Result |
|---|---|
| Service `postgresql-x64-17` | Running, start type Automatic; `psql` 17.11 |
| Accepts connections on `localhost:5432` | yes: connections reach the authentication stage (`pg_isready.exe` itself is refused by local application control: "Permission denied") |
| Passwordless access | **none.** `psql -w` with `PGPASSWORD` unset and `PGPASSFILE` pointed at an empty file, as the Windows user's role, `postgres` and `imedora_test`: each `fe_sendauth: no password supplied` |
| Does `imedora_test` exist? Can the current role create databases? | **cannot be determined without a password** — not guessed, not assumed |
| `TEST_DATABASE_URL` | not set in this shell, not a user environment variable, not provided by the root `.env` (the suite skips with "Set TEST_DATABASE_URL …"); `.env` was not opened |
| Declared migration dependencies | `backend/requirements-migrations.txt`: `alembic==1.20.1`, `Mako==1.4.3` — now installed (§3.6); `database/requirements.txt` declares the range `alembic>=1.13,<2.0` (1.20.1 is inside it) |
| Migration chain needs | `gen_random_uuid()` only (built into PostgreSQL 13+): no extension, so an unprivileged database owner can run `0001 → 0006` |
| `test_db_roles.py` | needs a role with `CREATEROLE` and skips itself otherwise; the setup script creates `imedora_test` with `NOCREATEROLE` on purpose, so these tests will be reported as **skipped (environment)**; elevating the role is not proposed |

**Outcome of the pre-check (2026-12-08) — the earlier owner action is superseded.** The owner's pre-check found that a database
`imedora_test` (owner `imedora_test`) and a role `imedora_test` **already exist**. Read-only findings:

| Source | Finding |
|---|---|
| Repository | `imedora_test` has been the documented test-database name since the B1 backend foundation (`4d82622`, 2026-10-16); nothing records who created the existing objects or when |
| PostgreSQL server log | 2026-11-27 15:46:01: `ERROR: role "imedora_test" already exists` for `CREATE ROLE imedora_test LOGIN;` (not the setup script's form; the script was committed on 2026-11-28) — the role predates the script |
| Owner's metadata inspection | 7,830 kB; role non-superuser, NOCREATEDB, NOCREATEROLE, LOGIN, password set; only schema `public`; no application tables; no `public.alembic_version`; no migrations applied |
| Credentials | no `TEST_DATABASE_URL` (process, user, machine, root `.env`), no `PGPASSWORD`, no `pgpass.conf` |

**Owner decision:** preserve `imedora_test` (database and role) completely — never modified, renamed, dropped, reset or migrated —
and use a separate disposable database `imedora_integration_test` with its own least-privilege role. The test guard now accepts only
that name and refuses `imedora` and `imedora_test` by name. Implementation, safeguards and the new owner action: **§11**.

### 9.2 Other open items

| ID | Item | Impact |
|---|---|---|
| O-1 | Docker images and compose never built or run here (no engine). Unverified at runtime: BuildKit bind mount in `migrate`, tmpfs `uid/gid/mode` options, `0700` folders | deployment risk until built on a Docker host |
| O-2 | Q1(b) deferred: nginx proxy (rate limits on login/forgot-password/AI chat, 6 MB cap), API as restricted DB role (`setup_db_roles.py`), reminders service, proxy smoke test, `deploy/nginx/imedora.conf`, `deploy/smoke_test.py`, `docs/deployment.md` | B13 reminders are not scheduled; no edge rate limit; API runs as DB owner |
| O-3 | `backend/scripts/` not in the image (see §3.3 deviation) | reminders / role script run from a checkout, not the container |
| O-4 | Chat capacity with one worker is bounded by the threadpool (~40 concurrent chats) | capacity note |
| O-5 | `MarkupSafe` (Mako's dependency) is not pinned in `requirements-migrations.txt` (staged file, unchanged) | the migrate image resolves it at build time |
| O-6 | The staged B11–B14 work exists on no git ref (only in `integration_staging/` and this working tree) | loss risk until committed; commit needs your approval |
| O-7 | `integration_staging/` and `.claude/` are untracked and not git-ignored | never use `git add -A`; stage explicit paths |
| O-8 | pyright: pre-existing error backlog in tests (pydantic-settings kwargs, Optional access; e.g. `tests/test_avatar_api.py:321`, from B10–B14) | not new; not fixed. Every file changed in this work: 0 errors |
| O-9 | `services/imports/base.py` falls back to today's FIXED UTC offset when the database time zone is unknown to `zoneinfo`; that is wrong across DST. With `tzdata` pinned (§12.2) the fallback is reached only for a zone name IANA does not know | latent; code unchanged (behaviour decision for the B12 owner) |
| O-10 | The root `.env` and `ai/.env` contain `LLM_*` keys (only key NAMES were read). The AI service does not load either (its settings come from its own env file); the E2E run used an empty one | hygiene: keep provider keys out of shared `.env` files |
| O-11 | The integration database and its DPAPI store stay in place for reruns. Removal is manual: `backend\scripts\cleanup_test_database.ps1` | none until removed |

## 10. Final status

> **Superseded on 2026-12-08 by §12–§14: integrated and verified against PostgreSQL and end to end.** The text below is the status
> before `imedora_integration_test` existed and is kept as the record of that point.

**Verdict (before §12): 2 — INTEGRATED — DATABASE TESTS BLOCKED.**

- Done and passing: all implementation steps; full backend suite without PostgreSQL (823 passed / 0 failed / 604 skipped); full AI
  suite with every live-provider opt-in unset (3034 passed / 0 failed / 12 skipped); backend starts as a one-worker uvicorn process with
  130 operations, unauthenticated chat/analytics refused, query values redacted from logs; route allow-list = AI provider routes;
  no shared-key authentication; 694 protected files unchanged; no new type errors in changed logic. No test failed, so Phase C (fixes)
  had nothing to fix.
- Blocked (counted as **not run**, not as passed): every PostgreSQL-backed test (inside the 604 skipped), `alembic upgrade head` against
  `imedora_integration_test`, and the local end-to-end smoke test — all wait for the owner-run creation of `imedora_integration_test`
  (§9.1, §11). `imedora_test` is preserved and will not be used.
- Not available on this machine: Docker build/run (O-1).
- Verdict 1 is not claimed. Nothing was committed, pushed, deployed or published; no database was contacted beyond the
  authentication refusal, created, migrated or changed.

## 11. Dedicated test database `imedora_integration_test` (2026-12-08, implemented; created and migrated by the owner, §12)

Owner-approved implementation (A–G plus mandatory safeguards). The owner created the role and database with the setup script after
the fix in §11.3. `imedora` and `imedora_test` were never touched, nothing was committed, pushed or deployed, and `.claude/` is unchanged.
Backup before the change: `D:\imedora\backups\imedora-integration-ai-backend-b9-20261208T000739Z-pre-integration-testdb.{bundle,
-worktree.patch,-worktree.tar,.sha256}` (bundle verified; checksums OK; the tar holds all 537 changed/untracked files).

### 11.1 Files

| File | Change |
|---|---|
| `backend/tests/db_guard.py` (new) | the only accepted test database: PostgreSQL, exactly `imedora_integration_test`; `imedora`/`imedora_test` refused by name; no URL query parameters (psycopg2 would let `?dbname=`/`?host=` override the URL); never the development database; messages never quote the URL |
| `backend/tests/conftest.py` | uses `db_guard.check_test_database_url`; the unreachable dummy URL (`127.0.0.1:1`) now names `imedora_integration_test`; docstring |
| `backend/scripts/integration_db_check.py` (new) | read-only safety check (configuration, then one `READ ONLY` transaction: connected database/roles/owner, loopback server, role attributes and memberships, schemas, fresh/migrated state against the single repository head); fails closed; prints no secret |
| `backend/scripts/scram_verifier.py` (new) | SCRAM-SHA-256 verifier from a password on stdin (RFC 7677 test vector checked); tolerates a leading UTF-8 BOM |
| `backend/scripts/setup_test_database.ps1` (rewritten in place) | creates role + database `imedora_integration_test` (least privilege, from `template0`, PUBLIC revoked) with only the SCRAM verifier sent and statement logging off for the session; DPAPI CurrentUser store; check → `alembic upgrade head` → check |
| `backend/scripts/run_integration_tests.ps1` (new) | URL only in its own process, preflight check, `-PreflightOnly`, pytest's exit code kept, `finally` cleanup that cannot mask the result |
| `backend/scripts/cleanup_test_database.ps1` (new) | manual removal: fixed and validated name, typed confirmation, ownership/privilege/other-database checks before `DROP`, never automatic |
| both admin scripts (fix after the first attempt, §11.3) | administrator password read by PowerShell (`Read-Host -AsSecureString`), passed to the one psql process through a `PGPASSWORD` that is removed in `finally`; psql `-w` |
| `backend/tests/test_db_guard.py`, `test_integration_db_check.py`, `test_integration_db_scripts.py` (new) | guard, check, SCRAM, URL-encoding and static script checks (no database) |
| `docs/database/test-database-setup.md`, `backend/README.md`, `backend/.env.example` | new setup, runner, encrypted storage, manual cleanup; `TEST_DATABASE_URL` no longer suggested for `.env` |

### 11.2 Secret handling

The password: 32 bytes from the OS CSPRNG; in memory only; to Python through stdin; never printed, on a command line, in a file or
sent to PostgreSQL (only its SCRAM verifier is). The URL: user and password percent-encoded (`[Uri]::EscapeDataString`, round trip
through SQLAlchemy verified with reserved characters and IPv6), stored only as a DPAPI CurrentUser `SecureString`
(`%LOCALAPPDATA%\imedora\secrets\integration-test-db.clixml`), decrypted into the runner's process environment only. No plaintext
temporary file. Residual: if the server has `pg_stat_statements`, the `CREATE ROLE` text there contains the SCRAM verifier (a salted
hash, not the password).

Found and fixed while verifying: Windows PowerShell 5.1 encodes text piped to a program with `[Console]::InputEncoding`; in this
session that encoding writes a UTF-8 BOM, which would have preceded the password (SCRAM helper) and the SQL (psql). The scripts
now switch to UTF-8 without BOM only while piping and restore the console encoding afterwards; the SCRAM helper also drops a BOM.

### 11.3 First setup attempt (failed safely) and fix

The owner's first run stopped with `fe_sendauth: no password supplied`. The script reported that nothing had been created, and it
removed its encrypted store. Root cause: psql 17 prompts for the administrator password on the console. On this machine, with UTF-8
as the system-wide code page (ACP=OEMCP=65001), that prompt read an empty line, so libpq gave up before it authenticated. The server
log has no entry for the attempt; a wrong password would have logged `FATAL: password authentication failed`. `OSTYPE`, `PGPASSWORD`,
`PGPASSFILE` and `pgpass.conf` were all checked and ruled out.

Nothing was left behind. Read-only check of the cluster catalog file `global/1262` (pg_database) on disk: `imedora_integration_test`
appears 0 times, while `imedora` and `imedora_test` each appear once (controls). No database directory was created on 2026-12-08.
The role catalog could not be read without a credential, but psql never authenticated, so no SQL ran.

Fix (owner-approved), in `setup_test_database.ps1` and `cleanup_test_database.ps1`:
- PowerShell asks for the password itself, with `Read-Host -AsSecureString`. Setup asks before anything is generated or stored; cleanup asks after the typed confirmation.
- The password reaches the single psql process only through `PGPASSWORD`. The variable is set inside `try` immediately before the call and removed in `finally`, and the BSTR is zeroed.
- psql runs with `-w`, so it never prompts.
- A `PGPASSWORD` that is already set is refused.
- The SecureString is disposed in `finally`.
- Authentication and the server configuration are unchanged.

Residual: while that one psql runs, its environment is readable by the same Windows user and by administrators.

Verified without PostgreSQL by running the scripts' own helper functions against a stub psql:
- psql receives `PGPASSWORD` and `-w`, and its exit code (3) reaches the script.
- `PGPASSWORD` is absent after a normal return and after a launch failure.
- A preset `PGPASSWORD` is refused.

Two static tests were added: every psql call uses `-w` and has no password on its command line; `PGPASSWORD` is assigned exactly once, inside the helper's `try`, and removed in its `finally`.

## 12. PostgreSQL migration and test results (2026-12-08)

Backup taken before this workflow, then verified (bundle OK, checksums OK, 551/551 files, no secret-like entries):
`D:\imedora\backups\imedora-integration-ai-backend-b9-20261208T002710Z-pre-db-workflow.{bundle,-worktree.patch,-worktree.tar,.sha256}`.

### 12.1 Results

Every database run went through `backend\scripts\run_integration_tests.ps1`. Before pytest started, each run passed the read-only
preflight: the database is `imedora_integration_test`, connected as the role of the same name (which also owns it) on a loopback
server; the role has LOGIN and no SUPERUSER, CREATEDB, CREATEROLE, REPLICATION, BYPASSRLS or memberships; the database is migrated
to the single repository head. `TEST_DATABASE_URL` existed only inside the runner process and was absent after every run.

| Stage | Result |
|---|---|
| Setup script (run by the owner): check `fresh` → `alembic upgrade head` → check `migrated` | done; head `0006_phase6_hardening`, 24 relations |
| Preflight (`-PreflightOnly`, read-only) | PASS; pytest not run; exit 0 |
| Schema and database (`test_schema_compat`, `test_database`) | 72 passed, 0 skipped |
| Tenant isolation and authorization (`test_access_scope`, `test_authz_matrix`, `test_archive_visibility`) | 145 passed |
| AI token and chat + B10–B14 APIs (`test_ai_token`, `test_ai_chat_api`, `test_analytics_api`, `test_imports_api`, `test_avatar_api`, `test_b13_api`) | first run: **64 failed**, 1 failed + 116 passed in the AI pair; after the fixes in §12.2: **325 passed, 0 failed** |
| **Full backend suite against PostgreSQL** | **1525 passed, 18 skipped, 0 failed** (13 min). Skips: 5 `test_db_roles` (no CREATEROLE by design), 12 `test_deployment_files` (deferred by owner decision Q1(a)), 1 `test_seed_smoke` (opt-in) |
| `test_avatar_api` rerun after a type-only edit | 20 passed |
| Full backend suite without a database (all changes) | 939 passed, 604 skipped, 0 failed (baseline before the changes: 823 passed) |
| New guard, check and script tests | 116 passed (included in the 939) |
| Full AI suite (`ai`, without the semantic benchmark) | 3034 passed, 12 skipped, 0 failed |
| pyright on every changed Python file | 0 errors |
| PowerShell parser on the four scripts | 0 errors |

### 12.2 Defects found by the first database run, and fixes

| # | Failure | Root cause | Fix |
|---|---|---|---|
| D-1 | 61 analytics tests: `ZoneInfoNotFoundError: Africa/Cairo`; 1 import test: wall time off by 1 h (`01:00` instead of `00:00` for 2025-06-01) | Windows has no IANA zone database and the backend venv had no `tzdata` package. The analytics test oracle crashed. The importer (`services/imports/base.py`) fell back to today's fixed UTC offset (+2), which is wrong for a June date under DST (+3). The production image `python:3.13-slim` ships the system tzdata, so the defect appears only on Windows hosts | `backend/requirements.txt`: `tzdata==2026.6` (pure data, from the CPython core team), installed into the backend venv from the PyPI wheel. App code unchanged (see O-9) |
| D-2 | `test_avatar_api`: `create_ai_token() missing 'correlation_id'` | the B10–B14 test predates Decision 7: old signature, no ledger registration, and it expected the AI data token to READ the avatar (200) | test updated to the current contract: the token is minted and registered like `AiChatService` does; a read is `403 ai_route_not_allowed` (the avatar is not on the 16-route allowlist) and writes are `403 read_only_token`. Security code unchanged; the test is now stricter |
| D-3 | `test_ai_chat_api:208`: payload `{question, device_id}` ≠ `{question, device_id, history}` | stale assertion: the client contract is `{"question", "device_id"?, "history"?}`, and `encode_request` deliberately omits an empty history (both came in with the same commit `9169046`; the test could not run before without a database) | assertion corrected to `{question, device_id}`; client unchanged |

## 13. Local Backend + AI end-to-end smoke test (2026-12-08)

Files (new, root `tests/e2e/`): `run_e2e_smoke.ps1` (orchestrator), `smoke_driver.py` (backend venv), `ai_service_scripted.py` (AI
venv: the real AI service with a scripted `MockLLMService`; it refuses unless `AI_ENVIRONMENT=development` and `LLM_PROVIDER=mock`),
`README.md`.

How it runs:
- The orchestrator decrypts the DPAPI store into its own process only and runs the preflight.
- It creates throwaway Ed25519 keys, a random JWT secret and empty storage folders in a temporary directory, deleted in `finally`.
- It starts the AI service on 127.0.0.1:18100. The AI gets no database URL and no LLM key.
- It starts the backend (uvicorn, one worker) on 127.0.0.1:18000 with `AI_DATA_CALLBACKS_ENABLED=true`.
- It runs the driver, then stops both processes and scans the logs.

The driver seeds two synthetic organizations, with a unique suffix per run, and deletes them again. Logs:
`D:\imedora\reports\e2e-<timestamp>`.

**Result (run `e2e-20261208T100203Z`): 20 passed, 0 failed.** What was checked:
- both health endpoints;
- wrong password → 401;
- 5 logins;
- devices created through the API in two tenants;
- tenant isolation: the other organization's device → 404;
- chat without sign-in → 401;
- technician chat → 200 with the AI's answer;
- **Decision 7:** the AI read the device back through the backend with the data token. The backend logged `outcome=allowed` for the callback, and the chat line records `ai_data_reads=1 outcome=ok`;
- department user chat → 200, with no data token issued (`ai_data_reads=off`, no callback);
- another organization's user → 404 before the AI is reached;
- no token or password in the backend log;
- every synthetic row removed.

Afterwards: no listener on 18000/18100, no leftover process, no temporary key folder. `TEST_DATABASE_URL` and `DATABASE_URL` were not left set.

Fixed in my own harness while running it:
- the foreign tenant's device had no `department_id`, which is required (422);
- the log scan flagged the backend's startup line, which carries the database URL with the password masked as `***`. The scan now flags a URL only when its password is not masked; any `Bearer ` or JWT is still flagged.

## 14. Frontend integration status (2026-12-08)

Inspected; no client code was changed or invented.

| Client | State | Missing deliverables (exact) |
|---|---|---|
| Web `frontend/` | **No application**: `package.json` (scripts are TODO placeholders, no dependencies), `README.md` ("No application code has been implemented yet"), and `.gitkeep`-only `src/` folders | everything: framework choice, project setup, API client (base URL + `/api/v1`, bearer token, error mapping), login/session, device list/detail, tickets, notifications, AI chat screen, build and test tooling. Nothing exists to integrate |
| Mobile `mobile/` (Flutter) | complete UI on mock data: 52 Dart files, `AppConfig.useMock = true`, `Mock{Auth,Device,Ticket,Notification}Repository` behind abstract interfaces; **no HTTP dependency** in `pubspec.yaml`; `lib/core/network/` empty; no Flutter/Dart SDK on this machine | (1) `http` dependency + `lib/core/network/api_client.dart`; (2) `Api`/`Http` implementations of `AuthRepository`, `DeviceRepository` (QR lookup is `GET /devices/qr/{qr}`), `TicketRepository`, `NotificationRepository`, and a backend `AiAssistantService` (`POST /ai/chat`); (3) swap them in `main.dart` / `useMock=false`; (4) `flutter analyze` + `flutter test` on a machine with the SDK. Step-by-step plan and field/error mapping: `docs/api/mobile-integration-status.md` and `docs/api/mobile-contract.md` (the backend side is implemented and now verified against PostgreSQL) |

## 15. Files changed in this workflow (2026-12-08, uncommitted)

| File | Status | Purpose |
|---|---|---|
| `backend/scripts/setup_test_database.ps1` | modified (rewritten) | §11; administrator password via PowerShell + `PGPASSWORD` cleared in `finally` (§11.3) |
| `backend/scripts/run_integration_tests.ps1`, `cleanup_test_database.ps1`, `integration_db_check.py`, `scram_verifier.py` | new | §11 |
| `backend/tests/db_guard.py`, `test_db_guard.py`, `test_integration_db_check.py`, `test_integration_db_scripts.py` | new | §11 (116 tests, no database needed) |
| `backend/tests/conftest.py` | modified | uses `db_guard`; dummy URL names the approved database |
| `backend/tests/test_avatar_api.py` (untracked, from B10–B14) | modified | D-2 |
| `backend/tests/test_ai_chat_api.py` | modified | D-3 |
| `backend/requirements.txt` | modified | D-1 (`tzdata==2026.6`) |
| `backend/README.md`, `backend/.env.example`, `docs/database/test-database-setup.md` | modified | test database setup, runner, cleanup |
| `tests/e2e/{run_e2e_smoke.ps1, smoke_driver.py, ai_service_scripted.py, README.md}` | new | §13 |
| `BACKEND_AI_INTEGRATION_REPORT.md` | untracked | this report |

Outside the repository: `tzdata 2026.6` installed into `D:\imedora\venvs\backend`; the DPAPI store
`%LOCALAPPDATA%\imedora\secrets\integration-test-db.clixml` (created by the owner's setup run); E2E logs in `D:\imedora\reports\`.

Git: `integration/ai-backend-b9` @ `93e1bfc` = origin; 0 staged, 0 stashes, no commit, push or deployment. `git status`: 178 `M`, 63 `??`,
0 deleted; content diff vs HEAD (ignoring line endings): 49 files, +1819 −348. `ai/`, `database/`, `.claude/`, `integration_staging/`
and every other protected tree are unchanged by this work.

**Remaining blockers / not verified:**
- Docker build and run: no engine on this machine (O-1).
- Q1(b) deployment items: deferred by the owner (O-2).
- Web frontend: not started.
- Mobile app: API wiring not implemented, and no Flutter SDK on this machine to build or test it (§14).
- The whole B10–B14 + integration change set is uncommitted, so it is at risk until you approve a commit (O-6).
