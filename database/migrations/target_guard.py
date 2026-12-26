"""Which database Alembic may work on. env.py asks this before it connects or writes any SQL. It never connects.

It stays in this folder, apart from database/seeds/protected.py, because the Docker migration image holds only this folder."""
from collections.abc import Mapping

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

NEVER = frozenset({"imedora_integration_test", "imedora_test"})     # no option allows these
DEMO = "imedora_demo"
# Development and Docker, then the disposable databases of the tests. Every other name is refused.
ALLOWED = frozenset({"imedora", "imedora_disposable_test", "imedora_seedtest", "imedora_bootstraptest"})


def refusal(url: str, command: str | None, options: Mapping[str, str]) -> str | None:
    """Why Alembic may not run; None if it may. `command`: upgrade, downgrade, ...; `options`: the -x options.
    The text never contains the address, which holds a password."""
    try:
        target = make_url(url)
    except (ArgumentError, ValueError):
        return "DATABASE_URL is not a valid database URL."
    if target.get_backend_name() != "postgresql":
        return "DATABASE_URL is not a PostgreSQL URL."
    # `?dbname=` replaces the name in the path, `service` takes the target from a file, and %5F hides a letter.
    if (not target.database or not url.partition("?")[0].endswith("/" + target.database)
            or {key.lower() for key in target.query} & {"dbname", "database", "service"}):
        return "DATABASE_URL must name its database once, plainly, in the path: postgresql+psycopg2://user:password@host:port/name."
    if target.database in NEVER:
        return f"'{target.database}' is permanently protected. No option allows migrations on it."
    if target.database == DEMO:
        if command and options.get("demo-migration") == command and options.get("demo-backup") == "verified":
            return None
        return (f"'{DEMO}' is the live demo. Make a backup and check it, then state the operation and the backup: "
                f"alembic -x demo-migration={command or 'COMMAND'} -x demo-backup=verified {command or 'COMMAND'} ...")
    if target.database not in ALLOWED:
        return "the database in DATABASE_URL is not in the list of known databases (database/migrations/target_guard.py)."
    return None
