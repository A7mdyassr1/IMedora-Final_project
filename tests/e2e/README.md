# Local end-to-end smoke test (backend + AI + PostgreSQL)

```powershell
powershell -ExecutionPolicy Bypass -File tests\e2e\run_e2e_smoke.ps1
```

Needs the disposable database `imedora_integration_test`, created and migrated by
`backend\scripts\setup_test_database.ps1` (see `docs/database/test-database-setup.md`), the backend venv
(`D:\imedora\venvs\backend`) and the repository `.venv` (AI service). Nothing leaves the machine.

| Part | What it is |
|---|---|
| `run_e2e_smoke.ps1` | orchestrator: read-only preflight of the database, throwaway Ed25519 key pair and random JWT secret in a temporary folder (deleted afterwards), starts both services on `127.0.0.1` (backend 18000, AI 18100), runs the driver, always stops the services and clears its variables; logs (metadata only) go to `D:\imedora\reports\e2e-<UTC time>` |
| `ai_service_scripted.py` | the real AI HTTP service (`ai.service`, guarded startup, context verification, replay guard, `BackendDataProvider`) with the mock model **scripted** to plan one `get_device` call for the device in the smoke question; refuses to run outside `AI_ENVIRONMENT=development` / `LLM_PROVIDER=mock`; reads no `.env` file (`AI_ENV_FILE` points at an empty file) |
| `smoke_driver.py` | seeds synthetic organizations, hospitals, users and a device model (suffix per run), then over HTTP: health of both services, login (and a wrong password), device creation through the API, tenant isolation (404), AI chat without sign-in (401), a technician's chat (200 with the AI's answer, the Decision 7 callback `GET /api/v1/devices/{id}` allowed, `ai_data_reads=1`), a department user's chat (no data token: no callback, `ai_data_reads=off`), another organization's user (404 before the AI), no token or password in the logs; then removes every synthetic row of the run, also on failure |

The AI service never receives a database URL; the backend receives only the integration database's. The driver
refuses any database other than `imedora_integration_test`.
