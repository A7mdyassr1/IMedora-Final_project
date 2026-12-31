"""The test-database guard (tests/db_guard.py): exactly `imedora_disposable_test`, PostgreSQL, never the dev
database, no query parameters; messages never quote the URL. No database needed."""
import pytest

from tests.db_guard import (
    APPROVED_TEST_DATABASE,
    FORBIDDEN_TEST_DATABASES,
    UnsafeTestDatabase,
    check_test_database_url,
)

SECRET = "S3cr3t-sentinel-9f2c"
DEV = f"postgresql+psycopg2://imedora:{SECRET}@localhost:5432/imedora"


def url(database: str, scheme: str = "postgresql+psycopg2", query: str = "") -> str:
    return f"{scheme}://u:{SECRET}@localhost:5432/{database}{query}"


def test_the_approved_name_is_the_new_disposable_database():
    assert APPROVED_TEST_DATABASE == "imedora_disposable_test"
    assert {"imedora", "imedora_test", "imedora_integration_test", "imedora_demo"} <= FORBIDDEN_TEST_DATABASES
    assert APPROVED_TEST_DATABASE not in FORBIDDEN_TEST_DATABASES


@pytest.mark.parametrize("scheme", ["postgresql", "postgresql+psycopg2"])
def test_accepts_the_approved_database(scheme):
    check_test_database_url(url("imedora_disposable_test", scheme), DEV)
    check_test_database_url(url("imedora_disposable_test", scheme), None)


@pytest.mark.parametrize("database", ["imedora", "imedora_test", "imedora_integration_test", "imedora_demo"])
def test_refuses_the_development_and_the_preserved_database_by_name(database):
    with pytest.raises(UnsafeTestDatabase, match="never used for tests"):
        check_test_database_url(url(database), DEV)


@pytest.mark.parametrize("database", [
    "imedora_seedtest", "postgres", "template1", "IMEDORA_DISPOSABLE_TEST", "imedora_disposable_test_x",
    "imedora_integration", "",
])
def test_refuses_every_other_database(database):
    with pytest.raises(UnsafeTestDatabase, match="expected PostgreSQL database 'imedora_disposable_test'"):
        check_test_database_url(url(database), DEV)


def test_refuses_other_backends_even_with_the_approved_name():
    with pytest.raises(UnsafeTestDatabase):
        check_test_database_url("sqlite:///imedora_disposable_test", None)
    with pytest.raises(UnsafeTestDatabase):
        check_test_database_url(url("imedora_disposable_test", "mysql+pymysql"), None)


@pytest.mark.parametrize("query", ["?dbname=imedora", "?host=db.example", "?options=-csearch_path%3Dx"])
def test_refuses_query_parameters_that_could_redirect_psycopg2(query):
    with pytest.raises(UnsafeTestDatabase, match="query parameters"):
        check_test_database_url(url("imedora_disposable_test", query=query), DEV)


def test_refuses_a_development_database_with_the_same_name():
    same = f"postgresql+psycopg2://dev:{SECRET}@localhost:5432/imedora_disposable_test"
    with pytest.raises(UnsafeTestDatabase, match="different from the development database"):
        check_test_database_url(url("imedora_disposable_test"), same)


@pytest.mark.parametrize("bad_test, bad_dev", [
    (f"not a url {SECRET}", None),
    (url("imedora_disposable_test"), f"::{SECRET}::"),
    (url("imedora_test"), DEV),
    (url("other"), DEV),
])
def test_messages_never_quote_the_url_or_its_password(bad_test, bad_dev):
    with pytest.raises(UnsafeTestDatabase) as info:
        check_test_database_url(bad_test, bad_dev)
    assert SECRET not in str(info.value)
    assert "://" not in str(info.value)


def test_the_guard_is_a_runtime_error_as_before():
    assert issubclass(UnsafeTestDatabase, RuntimeError)
