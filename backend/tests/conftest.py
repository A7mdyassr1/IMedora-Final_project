"""
Test environment.

Tests must never touch the developer's real database, so DATABASE_URL is
forced BEFORE the app is imported:
  - TEST_DATABASE_URL set  -> that (disposable) database is used, and the
                              integration tests run against it
  - TEST_DATABASE_URL unset -> an unreachable dummy URL; the engine is lazy,
                              so unit tests never open a connection and the
                              integration tests are skipped

B1 tests only run SELECTs, but later phases will write data, so point
TEST_DATABASE_URL at a throwaway database (e.g. imedora_test), never
your dev data.

B5: uploaded attachments go to a temporary STORAGE_DIR created for this test session and
removed at its end - never to the real storage folder. B12: the same for import previews (IMPORT_DIR).
B14: and for profile pictures (AVATAR_DIR).
"""
import atexit
import os
import shutil
import tempfile
from pathlib import Path
from sqlalchemy.engine import make_url

import pytest
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")  # picks up TEST_DATABASE_URL if kept there

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
DEV_DATABASE_URL = os.environ.get("DATABASE_URL")

if TEST_DATABASE_URL:
    test_db = make_url(TEST_DATABASE_URL)

    if (
        test_db.get_backend_name() != "postgresql"
        or test_db.database != "imedora_test"
    ):
        raise RuntimeError(
            "Unsafe test database: expected PostgreSQL database 'imedora_test'."
        )

    if DEV_DATABASE_URL:
        dev_db = make_url(DEV_DATABASE_URL)

        if test_db.database == dev_db.database:
            raise RuntimeError(
                "Test database must be different from the development database."
            )
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or "postgresql+psycopg2://test:test@127.0.0.1:1/imedora_test"
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-not-used-anywhere-else-0123456789"
os.environ["LOG_JSON"] = "false"
_STORAGE = tempfile.mkdtemp(prefix="imedora-test-attachments-")
os.environ["STORAGE_DIR"] = _STORAGE
atexit.register(shutil.rmtree, _STORAGE, ignore_errors=True)
# B12: import previews too (a temporary folder per test session).
_IMPORTS = tempfile.mkdtemp(prefix="imedora-test-imports-")
os.environ["IMPORT_DIR"] = _IMPORTS
atexit.register(shutil.rmtree, _IMPORTS, ignore_errors=True)
# B14: profile pictures too.
_AVATARS = tempfile.mkdtemp(prefix="imedora-test-avatars-")
os.environ["AVATAR_DIR"] = _AVATARS
atexit.register(shutil.rmtree, _AVATARS, ignore_errors=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


@pytest.fixture
def real_db_url():
    if not TEST_DATABASE_URL:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")
    return TEST_DATABASE_URL


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    with TestClient(app) as c:  # entering the context runs the startup/shutdown lifespan
        yield c


from tests.world import world  # noqa: E402,F401  (registers the shared fixture)
