# Disposable PostgreSQL test database (`imedora_integration_test`)

The backend's PostgreSQL integration tests run only when `TEST_DATABASE_URL` points at the database named exactly
`imedora_integration_test`. `backend/tests/conftest.py` (through `backend/tests/db_guard.py`) refuses any other
name, refuses `imedora` (development) and `imedora_test` by name, refuses URL query parameters, and refuses the
development database. The tests create and delete their own rows.

> **`imedora_test` is not used and must not be changed.** A database and role named `imedora_test` already existed
> on the development machine before the setup script was written (a server log entry of 2026-11-27 shows that the
> role already existed then; who created it, and when, is not recorded).
> On 2026-12-08 the owner inspected it: 7,830 kB, only the `public` schema, no application tables, no
> `alembic_version`. The owner decided to preserve it completely: it is never migrated, reset, renamed or dropped by
> anything in this repository, and the tests refuse it.

## Files

| File | Role |
|---|---|
| `backend/tests/db_guard.py` | the name check used by `conftest.py` (no connection) |
| `backend/scripts/setup_test_database.ps1` | one-time creation and migration (you run it) |
| `backend/scripts/scram_verifier.py` | turns the generated password into a SCRAM-SHA-256 verifier (stdin to stdout) |
| `backend/scripts/integration_db_check.py` | read-only safety check (used by setup and runner) |
| `backend/scripts/run_integration_tests.ps1` | runs pytest with the URL in its own process only, after the check |
| `backend/scripts/cleanup_test_database.ps1` | manual removal, with typed confirmation |

## One-time setup (you run it; it needs the `postgres` administrator password)

In your own PowerShell window, from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\setup_test_database.ps1
```

The script:
1. stops, changing nothing, if the encrypted store (below) already exists;
2. generates a random password (32 bytes from the OS CSPRNG, hex) and turns it into a SCRAM-SHA-256 verifier
   (`scram_verifier.py` reads the password from stdin). Only the verifier ever reaches PostgreSQL, so even a failed
   statement written to the server log shows no password;
3. builds the connection URL (user and password URL-encoded) and stores it **DPAPI-encrypted for the current Windows
   user** at `%LOCALAPPDATA%\imedora\secrets\integration-test-db.clixml`, then checks that it decrypts back exactly;
4. opens one `psql` session as `postgres`. The script asks for the `postgres` password **once, at the start**, with
   PowerShell's hidden prompt (`Read-Host -AsSecureString`): psql's own console prompt reads an empty line on a
   machine whose code page is UTF-8 system-wide and fails with `fe_sendauth: no password supplied`. The password
   reaches only that one psql process, through `PGPASSWORD`, which is set immediately before the call and removed in
   `finally` on every exit path; psql runs with `-w`, so it never prompts. A `PGPASSWORD` already set in the window
   is refused. The password is never printed, stored or put on a command line. The SQL goes through stdin. The
   session turns statement logging off for itself, stops if the role or the database
   `imedora_integration_test` already exists, then creates
   - the role `imedora_integration_test`: `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS`,
   - the database `imedora_integration_test`, owned by that role, from `template0`, `UTF8`,
   - and revokes the `PUBLIC` privileges on the database, so no other role (`imedora_test` included) can connect;
5. runs `integration_db_check.py --expect fresh` (read-only), then `alembic upgrade head` with `DATABASE_URL` set for
   the script's own process only, then `integration_db_check.py --expect migrated`.

Nothing is written to `.env`, to any environment variable or to any plaintext file, and neither the password nor the
URL is printed or placed on a command line. If psql fails before creating anything, the encrypted store is removed
again; if it fails later, or the migration fails, everything is kept and the script tells you to run the cleanup.

## Running the tests

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1 -PreflightOnly   # checks only
powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1                  # full backend suite
powershell -ExecutionPolicy Bypass -File backend\scripts\run_integration_tests.ps1 -PytestArgs 'tests/test_schema_compat.py','-q'
```

The runner
- refuses if `TEST_DATABASE_URL` is already set (process, user or machine): the encrypted store is the only source;
- decrypts the store and sets `TEST_DATABASE_URL` in its own process only (pytest is its child);
- runs `integration_db_check.py --env TEST_DATABASE_URL --expect migrated` and does not start pytest if it refuses;
- with `-PreflightOnly` stops there (nothing is written: the check uses one `READ ONLY` transaction, rolled back);
- otherwise runs `python -m pytest` in `backend/` and exits with **pytest's own exit code**;
- always removes `TEST_DATABASE_URL` from its process in `finally`; a cleanup error is a warning and never replaces the
  result. It never removes the database.

### What the safety check verifies (`integration_db_check.py`)

Configuration, before connecting: PostgreSQL URL on a loopback host with an explicit port and no query parameters;
database **and** user exactly `imedora_integration_test` (`imedora`, `imedora_test` refused by name); no `PGSERVICE`,
`PGSERVICEFILE`, `PGHOSTADDR` or `PGOPTIONS` (they could redirect the connection); the development `DATABASE_URL`
(root `.env`, and the process for the runner) parses and names another database; the root `.env` does not define
`TEST_DATABASE_URL`.

After connecting (read-only): `current_database()`, `current_user`, `session_user` and the database owner are all
`imedora_integration_test`; the server address is loopback; the role can log in, has no `SUPERUSER`, `CREATEDB`,
`CREATEROLE`, `REPLICATION` or `BYPASSRLS` and belongs to no other role; no schema besides `public`; and the state is
as expected: empty (`fresh`) or `alembic_version` exactly equal to the single head of `database/migrations`
(`migrated`). Anything missing, unparseable or unexpected is a refusal (exit 1). Output is names, booleans and counts
only.

### What runs

The PostgreSQL tests in `backend/tests` (they use the `real_db_url` / `world` fixtures), among them:
- `test_schema_compat.py`, `test_database.py`: the migrated schema matches the models; `alembic_version` has one row;
- `test_ai_token.py`, `test_ai_chat_api.py`: the Decision 7 data token (read-only, allow-listed GETs, tenant scope,
  budget, revocation) and the full chat flow;
- `test_analytics_api.py`, `test_imports_api.py`, `test_avatar_api.py`, `test_b13_api.py`: B10-B14;
- `test_access_scope.py`, `test_authz_matrix.py`, `test_archive_visibility.py` and the domain suites: tenant and role scope.

Expected skips: `test_db_roles.py` (the role has no `CREATEROLE`, on purpose) and `test_seed_smoke.py` (it needs its
own database `imedora_seedtest`, see `backend/tests/test_seed_smoke.py`). `database/tests/validate_phase*.py` are
not part of this: they have no database-name guard and use `DATABASE_URL`.

## Removing it (manual, never automatic)

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\cleanup_test_database.ps1
```

It asks you to type `imedora_integration_test` exactly, then in one `psql` session as `postgres` stops, changing
nothing, if neither object exists, if the database is owned by another role, if the role has a privilege the setup
never grants, or if the role owns or holds privileges on objects in any other database. Then it drops the database
(this fails while anyone is connected) and the role, each only if it exists, and finally asks whether to delete the
encrypted store. Its target name is fixed and validated; `imedora`, `imedora_test`, `postgres`, `template0` and
`template1` are refused.
