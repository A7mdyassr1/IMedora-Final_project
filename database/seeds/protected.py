"""The one rule for which databases the seed, wipe and validation scripts may use. Used by database/seeds, database/tests and
backend/scripts/demo. It only reads the address: it never connects."""
import os
import re
import sys

from dotenv import load_dotenv
from psycopg2 import ProgrammingError
from psycopg2.extensions import parse_dsn

PROTECTED = frozenset({"imedora_demo", "imedora_integration_test", "imedora_test"})


def refusal(url: str) -> str | None:
    """Why this address may not be used; None if it may. The text never contains the address, which holds a password.

    The name must stand in the address itself, once and in plain letters. Otherwise the driver could open another database
    than the one a reader sees: without a name it uses PGDATABASE or the user's name, `?dbname=` replaces the name in the
    path, and `service` takes it from a file."""
    url, is_url = re.subn(r"^postgres(ql)?(\+\w+)?://", "postgresql://", url)
    try:
        dsn = parse_dsn(url) if is_url else {}
    except (ProgrammingError, UnicodeError):
        dsn = {}
    if not dsn:
        return "DATABASE_URL is missing or is not a valid PostgreSQL URL."
    name = dsn.get("dbname", "")        # as the driver reads it
    if name.strip().lower() in PROTECTED:
        return f"'{name}' is a protected database."
    if "service" in dsn or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", name) or not url.partition("?")[0].endswith("/" + name):
        return "DATABASE_URL must name its database plainly, once: postgresql://user:password@host:port/name."
    return None


def refuse_protected_database() -> None:
    """Stops the script before it connects."""
    load_dotenv()
    if reason := refusal(os.environ.get("DATABASE_URL", "")):
        sys.exit(f"Refusing: {reason} Nothing was changed.")
