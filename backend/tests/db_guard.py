"""The one database the PostgreSQL integration tests may use.

Strict on purpose: PostgreSQL only, exactly the database `imedora_disposable_test`, never the
development database, and no URL query parameters (with psycopg2 a `?dbname=...` or `?host=...` would
override the database or host named in the URL). `imedora` (development), `imedora_test` (an older
database that is kept, untouched, for its owner), `imedora_demo` (the demo database) and `imedora_integration_test`
(the demo's rollback copy: it was once the test database) are refused by name as well.

Messages never contain the URL. backend/scripts/integration_db_check.py repeats these checks and adds
the ones that need a connection (connected database, role, privileges, migration state).
"""
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

APPROVED_TEST_DATABASE = "imedora_disposable_test"
FORBIDDEN_TEST_DATABASES = frozenset({"imedora", "imedora_test", "imedora_integration_test", "imedora_demo"})


class UnsafeTestDatabase(RuntimeError):
    """The configured test database is not the approved disposable one."""


def _parse(url: str, what: str):
    try:
        return make_url(url)
    except ArgumentError:
        raise UnsafeTestDatabase(f"{what} is not a valid database URL.") from None


def check_test_database_url(test_url: str, dev_url: str | None) -> None:
    """Raise UnsafeTestDatabase unless `test_url` names the approved test database."""
    test_db = _parse(test_url, "TEST_DATABASE_URL")
    if test_db.database in FORBIDDEN_TEST_DATABASES:
        raise UnsafeTestDatabase(f"Refusing the database '{test_db.database}': it is never used for tests.")
    if test_db.get_backend_name() != "postgresql" or test_db.database != APPROVED_TEST_DATABASE:
        raise UnsafeTestDatabase(
            f"Unsafe test database: expected PostgreSQL database '{APPROVED_TEST_DATABASE}'."
        )
    if test_db.query:
        raise UnsafeTestDatabase("TEST_DATABASE_URL must not have query parameters.")
    if dev_url:
        dev_db = _parse(dev_url, "DATABASE_URL")
        if dev_db.database == test_db.database:
            raise UnsafeTestDatabase("Test database must be different from the development database.")
