"""
Production database role for the API (B11).

The migrations run as the database OWNER (the role that creates and owns every table). The API should
not: it needs to read and write rows, never to change the schema, and the audit log must stay
append-only (database/README.md: "true immutability via REVOKE UPDATE, DELETE is a deployment-time
hardening step"). This script creates or updates a separate LOGIN role for the API and gives it
exactly that:

- CONNECT on the database, USAGE on schema public; no CREATE anywhere, owns nothing;
- SELECT, INSERT, UPDATE, DELETE on every table of schema public, except:
  - `audit_logs` and `stock_movements`: SELECT and INSERT only (no UPDATE, DELETE or TRUNCATE: append-only);
  - `alembic_version`: SELECT only (the schema version can be read, only the migrations change it);
- USAGE and SELECT on the sequences of schema public;
- no superuser, CREATEDB, CREATEROLE, REPLICATION or BYPASSRLS attribute.

It is idempotent: run it after every `alembic upgrade head` (the compose `migrate` service does), so
tables added by a later migration are granted too. Everything happens in one transaction, and the
result is checked before the commit; the script exits non-zero if any check fails.

Run from the backend/ directory, as the owner:
    cd backend
    DATABASE_URL=<owner URL> APP_DB_USER=imedora_app APP_DB_PASSWORD=<password> \\
        python -m scripts.setup_db_roles

- DATABASE_URL: the OWNER's connection (the migrations' URL), read from the environment or the
  repository-root .env.
- APP_DB_USER: the API's role name (default `imedora_app`); lower-case letters, digits and `_`.
- APP_DB_PASSWORD: its password (12+ characters, URL-safe: letters, digits, . _ ~ -); asked in a hidden
  prompt when unset. It is sent to
  the server inside ALTER ROLE; keep statement logging off while this runs. Never printed.
- `--check`: only verify an existing role's privileges (changes nothing).

The API then connects as that role: DATABASE_URL=postgresql+psycopg2://imedora_app:<password>@host/db

Exit codes: 0 = done and verified, 1 = a check failed, 2 = bad input or configuration.
"""
import argparse
import getpass
import os
import re
import sys
from typing import List

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from app.core.config import REPO_ROOT

DEFAULT_APP_ROLE = "imedora_app"
ROLE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
MIN_PASSWORD_LENGTH = 12
# The password goes into the API's DATABASE_URL (compose builds it as text), where '@', ':', '/' and the
# like would break the URL: only characters that need no escaping in a URL.
URL_SAFE = re.compile(r"^[A-Za-z0-9._~-]+$")
SCHEMA = "public"
APPEND_ONLY = ("audit_logs", "stock_movements")  # SELECT, INSERT
READ_ONLY = ("alembic_version",)        # SELECT
DML = ("SELECT", "INSERT", "UPDATE", "DELETE")


class ChecksFailed(Exception):
    def __init__(self, problems: List[str]):
        super().__init__(f"{len(problems)} check(s) failed")
        self.problems = problems


def _q(conn: Connection, name: str) -> str:
    return conn.dialect.identifier_preparer.quote(name)


def tables(conn: Connection) -> List[str]:
    return list(conn.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = :s ORDER BY tablename"), {"s": SCHEMA}).scalars())


def apply(conn: Connection, role: str, password: str) -> None:
    """Creates or updates the role and sets its privileges (in the caller's transaction)."""
    r = _q(conn, role)
    exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
    # psycopg2 binds the password on the client side, so the utility statement accepts it. An existing
    # role only gets LOGIN and the new password: PostgreSQL lets only a superuser restate attributes
    # such as NOSUPERUSER, so any such attribute it has is reported by verify() instead.
    if exists:
        conn.execute(text(f"ALTER ROLE {r} LOGIN PASSWORD :pw"), {"pw": password})
    else:
        conn.execute(text(f"CREATE ROLE {r} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION "
                          f"NOBYPASSRLS PASSWORD :pw"), {"pw": password})

    db = _q(conn, conn.execute(text("SELECT current_database()")).scalar_one())
    conn.execute(text(f"GRANT CONNECT ON DATABASE {db} TO {r}"))
    conn.execute(text(f"REVOKE CREATE ON DATABASE {db} FROM {r}"))
    conn.execute(text(f"REVOKE CREATE ON SCHEMA {SCHEMA} FROM PUBLIC"))  # PostgreSQL 15+ default; older too
    conn.execute(text(f"REVOKE ALL ON SCHEMA {SCHEMA} FROM {r}"))
    conn.execute(text(f"GRANT USAGE ON SCHEMA {SCHEMA} TO {r}"))

    for table in tables(conn):
        t = f"{SCHEMA}.{_q(conn, table)}"
        conn.execute(text(f"REVOKE ALL ON TABLE {t} FROM {r}"))
        granted = ("SELECT",) if table in READ_ONLY else ("SELECT", "INSERT") if table in APPEND_ONLY else DML
        conn.execute(text(f"GRANT {', '.join(granted)} ON TABLE {t} TO {r}"))
        if table in APPEND_ONLY:  # nobody but the owner may rewrite history
            conn.execute(text(f"REVOKE UPDATE, DELETE, TRUNCATE ON TABLE {t} FROM PUBLIC"))
    conn.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {SCHEMA} TO {r}"))


def verify(conn: Connection, role: str) -> List[str]:
    """Problems with the role's privileges; empty when everything is as described above."""
    row = conn.execute(text(
        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolcanlogin "
        "FROM pg_roles WHERE rolname = :r"), {"r": role}).first()
    if row is None:
        return [f"role {role} does not exist"]
    problems = [f"role {role} has {name}" for name, value in
                zip(("SUPERUSER", "CREATEDB", "CREATEROLE", "REPLICATION", "BYPASSRLS"), row[:5]) if value]
    if not row[5]:
        problems.append(f"role {role} cannot log in")
    has = lambda sql, **kw: conn.execute(text(sql), {"r": role, **kw}).scalar_one()  # noqa: E731
    if has("SELECT has_schema_privilege(:r, :s, 'CREATE')", s=SCHEMA):
        problems.append(f"{role} may create objects in schema {SCHEMA}")
    if has("SELECT has_database_privilege(:r, current_database(), 'CREATE')"):
        problems.append(f"{role} may create schemas in the database")
    owned = has("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = :s AND pg_get_userbyid(c.relowner) = :r", s=SCHEMA)
    if owned:
        problems.append(f"{role} owns {owned} object(s) in schema {SCHEMA} (it could alter or drop them)")
    for table in tables(conn):
        t = f"{SCHEMA}.{_q(conn, table)}"
        expected = ({"SELECT"} if table in READ_ONLY else {"SELECT", "INSERT"} if table in APPEND_ONLY
                    else set(DML))
        for privilege in (*DML, "TRUNCATE", "REFERENCES", "TRIGGER"):
            allowed = has("SELECT has_table_privilege(:r, :t, :p)", t=t, p=privilege)
            if allowed and privilege not in expected:
                problems.append(f"{role} has {privilege} on {table}")
            elif not allowed and privilege in expected:
                problems.append(f"{role} lacks {privilege} on {table}")
    return problems


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="only verify the role's privileges")
    args = p.parse_args(argv)

    load_dotenv(REPO_ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL (the owner's connection) is not set.", file=sys.stderr)
        return 2
    role = os.environ.get("APP_DB_USER", DEFAULT_APP_ROLE)
    if not ROLE_NAME.match(role):
        print("APP_DB_USER must be lower-case letters, digits and '_' (at most 63, not starting with a digit).",
              file=sys.stderr)
        return 2

    password = None
    if not args.check:
        password = os.environ.get("APP_DB_PASSWORD") or getpass.getpass(f"Password for {role}: ")
        if len(password) < MIN_PASSWORD_LENGTH:
            print(f"APP_DB_PASSWORD must be at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
            return 2
        if not URL_SAFE.match(password):
            print("APP_DB_PASSWORD may contain only letters, digits and . _ ~ - (it is placed in a URL); "
                  "generate one with: python -c \"import secrets; print(secrets.token_urlsafe(32))\"",
                  file=sys.stderr)
            return 2

    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as conn:  # one transaction: committed only if every check passes
            owner = conn.execute(text("SELECT current_user")).scalar_one()
            if owner == role:
                print(f"APP_DB_USER must not be the owner role ({owner}) that DATABASE_URL connects as.",
                      file=sys.stderr)
                return 2
            if password is not None:
                apply(conn, role, password)
            problems = verify(conn, role)
            if problems:
                raise ChecksFailed(problems)  # rolls the transaction back
    except ChecksFailed as failed:
        for problem in failed.problems:
            print(f"FAIL: {problem}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(f"Role {role}: {'verified' if args.check else 'set up and verified'} "
          f"(tables read/write, audit_logs append-only, no schema changes).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
