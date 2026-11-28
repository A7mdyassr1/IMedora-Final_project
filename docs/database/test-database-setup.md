# Disposable PostgreSQL test database (`imedora_test`)

The backend's integration tests (377 of them on 2026-11-27, including every Decision 7 isolation test) run only
when `TEST_DATABASE_URL` points at a database named exactly `imedora_test`. `backend/tests/conftest.py` refuses any
other name and refuses the development database. The tests create and delete their own rows.

## One-time setup (you run it; it needs the `postgres` administrator password)

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_test_database.ps1
```

The script:
1. generates a random password for a new role `imedora_test`. The password is never displayed and never on a
   command line.
2. creates the role (no superuser, no create-db) and the database `imedora_test` owned by it. psql asks you for
   the `postgres` password. Nothing existing is dropped: it stops if the role already exists.
3. installs `alembic>=1.13,<2.0` into `D:\imedora\venvs\backend` if it is missing (asks first).
4. runs `alembic upgrade head` against `imedora_test` only. The migrations need no extensions or superuser rights.
5. asks where to keep `TEST_DATABASE_URL` (the value is never shown): **1** append it to the root `.env`
   (starting on a new line, no BOM; it refuses if the key is already there), **2** save it as a user environment
   variable (new PowerShell windows see it, no repository file holds it), or **3** run the backend tests once,
   right away, without saving it. A plain `$env:` setting would not work here: the script runs in its own
   process, so the variable and its never-shown password would be lost when the script exits.

## Then

```powershell
cd backend
D:\imedora\venvs\backend\Scripts\python.exe -m pytest            # about 14 min; expect 0 skipped "Set TEST_DATABASE_URL"
```

What the PostgreSQL tests add for Decision 7 and tenant isolation:
- `test_ai_token.py`: every non-GET is refused and every GET outside the allowlist is 403.
- `test_ai_token.py`: technicians, engineers and admins see exactly what their own login token sees.
- `test_ai_token.py`: another hospital's device and guessed ids are 404, and another organization's data is
  invisible.
- `test_ai_token.py`: department users are refused; correlation mismatch is 401; budget exhaustion is 429; a
  revoked token is 401; a password change or deactivation ends the token.
- `test_ai_chat_api.py`: the full chat flow, where the data token is sent, works during the chat, is refused
  after it, and is never sent for department users.
- `test_access_scope.py`, `test_authz_matrix.py` and the domain suites: tenant and role scope of every endpoint.

The separate seed smoke test needs its own database named exactly `imedora_seedtest`
(see `backend/tests/test_seed_smoke.py`).

## Removing it

```powershell
& "C:\Program Files\PostgreSQL\17\bin\psql.exe" -h localhost -U postgres -c "DROP DATABASE imedora_test" -c "DROP ROLE imedora_test"
```
Then delete the `TEST_DATABASE_URL` line from `.env`.
