"""Read-only safety check of the disposable integration-test database `imedora_disposable_test`.

Run before anything touches that database: by setup_test_database.ps1 before and after the migrations,
and by run_integration_tests.ps1 before pytest (and as all of `-PreflightOnly`).

    cd backend
    python -I scripts/integration_db_check.py --env TEST_DATABASE_URL --expect migrated
    python -I scripts/integration_db_check.py --env DATABASE_URL --expect fresh

The URL is read from the environment variable named by --env, never from the command line. Output is
names, booleans and counts only: never a URL or a password. It fails closed: anything missing,
unparseable or ambiguous is a refusal.

Checks, in order (the first failure stops it):
  configuration  the URL is PostgreSQL on a loopback host with an explicit port, no query parameters,
                 database AND user exactly `imedora_disposable_test` (`imedora` and `imedora_test` are
                 refused by name); no libpq variable that could redirect the connection (PGSERVICE,
                 PGSERVICEFILE, PGHOSTADDR, PGOPTIONS); the development DATABASE_URL (root .env, and
                 the process when --env is TEST_DATABASE_URL) is valid and names another database;
                 the root .env does not define TEST_DATABASE_URL (two sources would be ambiguous)
  connection     inside a READ ONLY transaction (rolled back): current_database(), current_user and
                 session_user are `imedora_disposable_test`; the server address is loopback; the
                 database's owner is that role; the role can log in, is not superuser and has no
                 CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS, and is a member of no other role
  state          --expect fresh: no table, view or sequence outside the system schemas, no schema but
                 public. --expect migrated: alembic_version holds exactly one row, the single head of
                 database/migrations.

Exit codes: 0 every check passed; 1 refused (the reason is printed); 2 usage error.
"""
from __future__ import annotations

import argparse
import ipaddress
import os
import sys
from pathlib import Path
from typing import Mapping
from urllib.parse import quote

APPROVED_DATABASE = "imedora_disposable_test"
APPROVED_ROLE = "imedora_disposable_test"
FORBIDDEN_DATABASES = frozenset({"imedora", "imedora_test", "imedora_integration_test", "imedora_demo"})
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
REDIRECTING_LIBPQ_VARIABLES = ("PGSERVICE", "PGSERVICEFILE", "PGHOSTADDR", "PGOPTIONS")
REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT_ENV = REPO_ROOT / ".env"
MIGRATIONS = REPO_ROOT / "database" / "migrations"
TARGETS = ("TEST_DATABASE_URL", "DATABASE_URL")


class Refused(Exception):
    """A check failed; the message is safe to print (no URL, no password)."""


def _parse(raw: str, what: str):
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import ArgumentError

    try:
        return make_url(raw)
    except ArgumentError:
        raise Refused(f"{what} is not a valid database URL") from None


def validate_configuration(target: str, environ: Mapping[str, str], root_env: Mapping[str, str | None]):
    """Configuration checks (no connection). Returns the parsed URL of `target`."""
    if target not in TARGETS:
        raise Refused(f"--env must be one of {', '.join(TARGETS)}")
    raw = environ.get(target)
    if not raw or not raw.strip():
        raise Refused(f"{target} is not set")
    url = _parse(raw, target)
    if url.database in FORBIDDEN_DATABASES:
        raise Refused(f"the database '{url.database}' is never used for tests")
    if url.get_backend_name() != "postgresql":
        raise Refused(f"{target} is not a PostgreSQL URL")
    if url.database != APPROVED_DATABASE:
        raise Refused(f"{target} must name the database '{APPROVED_DATABASE}'")
    if url.username != APPROVED_ROLE:
        raise Refused(f"{target} must connect as the role '{APPROVED_ROLE}'")
    if not url.password:
        raise Refused(f"{target} has no password")
    if url.host not in LOOPBACK_HOSTS:
        raise Refused(f"{target} must name a loopback host ({', '.join(sorted(LOOPBACK_HOSTS))})")
    if url.port is None:
        raise Refused(f"{target} must name its port explicitly")
    if url.query:
        raise Refused(f"{target} must not have query parameters")
    for name in REDIRECTING_LIBPQ_VARIABLES:
        if environ.get(name):
            raise Refused(f"the environment variable {name} is set; it could redirect the connection")

    if root_env.get("TEST_DATABASE_URL"):
        raise Refused("the root .env defines TEST_DATABASE_URL; keep it only in the encrypted store")
    dev_sources = [("DATABASE_URL in the root .env", root_env.get("DATABASE_URL"))]
    if target == "TEST_DATABASE_URL":
        dev_sources.append(("DATABASE_URL in this process", environ.get("DATABASE_URL")))
    for what, dev_raw in dev_sources:
        if dev_raw:
            if _parse(dev_raw, what).database == APPROVED_DATABASE:
                raise Refused(f"{what} names '{APPROVED_DATABASE}': it must be a different database")
    return url


def migration_head() -> str:
    """The single head of database/migrations (read from the revision files; no database)."""
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise Refused(f"database/migrations has {len(heads)} heads; expected exactly one")
    return heads[0]


FACTS_SQL = """
SELECT current_database()                                    AS database,
       current_user::text                                    AS current_role,
       session_user::text                                    AS session_role,
       host(inet_server_addr())                              AS server_addr,
       pg_get_userbyid(d.datdba)::text                       AS database_owner,
       r.rolcanlogin, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolreplication, r.rolbypassrls,
       (SELECT count(*) FROM pg_auth_members m WHERE m.member = r.oid)          AS memberships,
       (SELECT count(*) FROM pg_namespace n
         WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'public')
           AND n.nspname NOT LIKE 'pg\\_toast%' AND n.nspname NOT LIKE 'pg\\_temp\\_%')  AS extra_schemas,
       (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
           AND n.nspname NOT IN ('pg_catalog', 'information_schema')
           AND n.nspname NOT LIKE 'pg\\_toast%' AND n.nspname NOT LIKE 'pg\\_temp\\_%')  AS relations,
       to_regclass('public.alembic_version') IS NOT NULL      AS has_alembic_version
  FROM pg_database d, pg_roles r
 WHERE d.datname = current_database() AND r.rolname = current_user
"""


def read_facts(url) -> dict:
    """One connection, one READ ONLY transaction (rolled back). Nothing is written."""
    from sqlalchemy import create_engine, text

    engine = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 10})
    try:
        with engine.connect() as conn:
            conn.execute(text("SET TRANSACTION READ ONLY"))
            if conn.execute(text("SHOW transaction_read_only")).scalar() != "on":
                raise Refused("could not make the check's transaction read-only")
            row = conn.execute(text(FACTS_SQL)).mappings().first()
            if row is None:
                raise Refused("the connected role or database could not be read from the catalog")
            facts = dict(row)
            facts["versions"] = (
                list(conn.execute(text("SELECT version_num FROM public.alembic_version")).scalars())
                if facts["has_alembic_version"] else []
            )
            conn.rollback()
    finally:
        engine.dispose()
    return facts


def _is_loopback(addr: str | None) -> bool:
    if addr is None:  # a Unix-domain socket: local by definition
        return True
    try:
        return ipaddress.ip_address(addr.split("/")[0]).is_loopback
    except ValueError:
        return False


def check_facts(facts: Mapping, expect: str, head: str) -> None:
    """Connection and state checks on what read_facts() returned."""
    if facts["database"] in FORBIDDEN_DATABASES or facts["database"] != APPROVED_DATABASE:
        raise Refused(f"connected to the database '{facts['database']}', not '{APPROVED_DATABASE}'")
    for key in ("current_role", "session_role", "database_owner"):
        if facts[key] != APPROVED_ROLE:
            raise Refused(f"{key.replace('_', ' ')} is '{facts[key]}', not '{APPROVED_ROLE}'")
    if not _is_loopback(facts["server_addr"]):
        raise Refused("the server address is not a loopback address")
    if not facts["rolcanlogin"]:
        raise Refused("the role cannot log in")
    for attr in ("rolsuper", "rolcreatedb", "rolcreaterole", "rolreplication", "rolbypassrls"):
        if facts[attr]:
            raise Refused(f"the role has {attr[3:].upper()}; a least-privilege role is required")
    if facts["memberships"]:
        raise Refused(f"the role is a member of {facts['memberships']} other role(s); expected none")
    if facts["extra_schemas"]:
        raise Refused(f"the database has {facts['extra_schemas']} schema(s) besides public")

    if expect == "fresh":
        if facts["relations"] or facts["has_alembic_version"]:
            raise Refused(f"expected an empty database; found {facts['relations']} relation(s)"
                          f"{' and alembic_version' if facts['has_alembic_version'] else ''}")
    elif expect == "migrated":
        if not facts["has_alembic_version"]:
            raise Refused("expected a migrated database; alembic_version does not exist")
        if list(facts["versions"]) != [head]:
            raise Refused(f"alembic_version is {list(facts['versions'])}, expected ['{head}']")
    else:
        raise Refused("--expect must be fresh or migrated")


def scrub(message: str, url) -> str:
    """The first line of an error message, without the password in any spelling."""
    line = (message.strip().splitlines() or [""])[0][:300]
    password = url.password or ""
    for secret in {password, quote(password, safe="")} - {""}:
        line = line.replace(secret, "***")
    return line


def load_root_env() -> dict:
    if not ROOT_ENV.exists():
        return {}
    from dotenv import dotenv_values

    return dict(dotenv_values(ROOT_ENV))


def run(target: str, expect: str, environ: Mapping[str, str]) -> None:
    url = validate_configuration(target, environ, load_root_env())
    print(f"[ok] configuration: {target} names database '{url.database}' as role '{url.username}' "
          f"on {url.host}:{url.port}")
    head = migration_head()
    print(f"[ok] migration head of the repository: {head}")
    try:
        facts = read_facts(url)
    except Refused:
        raise
    except Exception as exc:  # noqa: BLE001 - reported without secrets, then refused
        raise Refused(f"could not read the database ({type(exc).__name__}): {scrub(str(exc), url)}") from None
    check_facts(facts, expect, head)
    print(f"[ok] connected: database '{facts['database']}', role '{facts['current_role']}', "
          f"owner '{facts['database_owner']}', loopback server")
    print("[ok] role: LOGIN, no SUPERUSER/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS, no memberships")
    if expect == "fresh":
        print("[ok] state: empty (no relations, no alembic_version)")
    else:
        print(f"[ok] state: migrated to {head} ({facts['relations']} relations)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only safety check of imedora_disposable_test.")
    parser.add_argument("--env", required=True, choices=TARGETS)
    parser.add_argument("--expect", required=True, choices=("fresh", "migrated"))
    args = parser.parse_args(argv)
    try:
        run(args.env, args.expect, os.environ)
    except Refused as exc:
        print(f"REFUSED: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - fail closed; the message could quote configuration, so not shown
        print(f"REFUSED: unexpected error ({type(exc).__name__}); nothing was changed")
        return 1
    print("PASS: every safety check passed (read-only; nothing was changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
