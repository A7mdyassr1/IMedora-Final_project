"""scripts/integration_db_check.py and scripts/scram_verifier.py, without a database.

The connection itself is replaced (read_facts) - these tests check that every configuration and catalog fact
the check relies on is enforced, that it fails closed, and that nothing it prints contains a secret.
"""
import base64
import hashlib
import hmac
import io
from urllib.parse import quote

import pytest
from sqlalchemy.engine import make_url

from scripts import integration_db_check as chk
from scripts import scram_verifier
from tests import db_guard

SECRET = "pw-SENTINEL-7d1e"
GOOD = f"postgresql+psycopg2://imedora_disposable_test:{SECRET}@localhost:5432/imedora_disposable_test"
DEV = "postgresql+psycopg2://imedora:devpw@localhost:5432/imedora"
HEAD = "0012_stock_ledger"  # the newest migration: update it with every new one


def with_db(name: str) -> str:
    return GOOD.rsplit("/", 1)[0] + "/" + name


def configure(target="TEST_DATABASE_URL", value=GOOD, root=None, **extra):
    environ = {target: value, **extra}
    return chk.validate_configuration(target, environ, {"DATABASE_URL": DEV} if root is None else root)


def facts(**overrides):
    base = dict(
        database="imedora_disposable_test", current_role="imedora_disposable_test",
        session_role="imedora_disposable_test", database_owner="imedora_disposable_test",
        server_addr="127.0.0.1", rolcanlogin=True, rolsuper=False, rolcreatedb=False, rolcreaterole=False,
        rolreplication=False, rolbypassrls=False, memberships=0, extra_schemas=0, relations=20,
        has_alembic_version=True, versions=[HEAD],
    )
    base.update(overrides)
    return base


# ---- constants agree with the pytest guard ----------------------------------------------------------------

def test_the_check_and_the_pytest_guard_approve_and_forbid_the_same_names():
    assert chk.APPROVED_DATABASE == chk.APPROVED_ROLE == db_guard.APPROVED_TEST_DATABASE == "imedora_disposable_test"
    assert chk.FORBIDDEN_DATABASES == db_guard.FORBIDDEN_TEST_DATABASES == {"imedora", "imedora_test", "imedora_integration_test", "imedora_demo"}


def test_the_repository_has_exactly_one_migration_head():
    assert chk.migration_head() == HEAD


# ---- configuration (no connection) -------------------------------------------------------------------------

@pytest.mark.parametrize("target", ["TEST_DATABASE_URL", "DATABASE_URL"])
def test_accepts_the_approved_configuration(target):
    url = configure(target)
    assert (url.database, url.username, url.host, url.port) == ("imedora_disposable_test",) * 2 + ("localhost", 5432)


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]"])
def test_accepts_loopback_addresses(host):
    configure(value=GOOD.replace("@localhost:", f"@{host}:"))


@pytest.mark.parametrize("value, reason", [
    (None, "is not set"),
    ("   ", "is not set"),
    (f"garbage {SECRET}", "not a valid database URL"),
    (with_db("imedora"), "never used for tests"),
    (with_db("imedora_test"), "never used for tests"),
    (with_db("imedora_integration_test"), "never used for tests"),
    (with_db("imedora_demo"), "never used for tests"),
    (with_db("imedora_seedtest"), "must name the database"),
    (with_db("IMEDORA_DISPOSABLE_TEST"), "must name the database"),
    (GOOD.replace("postgresql+psycopg2", "sqlite", 1), "not a PostgreSQL URL"),
    (GOOD.replace("//imedora_disposable_test:", "//postgres:"), "must connect as the role"),
    (GOOD.replace(f":{SECRET}@", "@"), "has no password"),
    (GOOD.replace("@localhost:", "@db.example:"), "loopback host"),
    (GOOD.replace(":5432/", "/"), "port explicitly"),
    (GOOD + "?dbname=imedora", "query parameters"),
    (GOOD + "?host=db.example", "query parameters"),
])
def test_refuses_bad_urls_without_quoting_them(value, reason):
    environ = {} if value is None else {"TEST_DATABASE_URL": value}
    with pytest.raises(chk.Refused, match=reason) as info:
        chk.validate_configuration("TEST_DATABASE_URL", environ, {"DATABASE_URL": DEV})
    assert SECRET not in str(info.value) and "://" not in str(info.value)


@pytest.mark.parametrize("variable", ["PGSERVICE", "PGSERVICEFILE", "PGHOSTADDR", "PGOPTIONS"])
def test_refuses_libpq_variables_that_could_redirect_the_connection(variable):
    with pytest.raises(chk.Refused, match=variable):
        configure(**{variable: "x"})


def test_refuses_test_database_url_in_the_root_env_as_ambiguous():
    with pytest.raises(chk.Refused, match="root .env defines TEST_DATABASE_URL"):
        configure(root={"DATABASE_URL": DEV, "TEST_DATABASE_URL": GOOD})


def test_refuses_a_development_url_that_names_the_test_database():
    with pytest.raises(chk.Refused, match="root .env"):
        configure(root={"DATABASE_URL": GOOD})
    with pytest.raises(chk.Refused, match="this process"):
        configure(DATABASE_URL=GOOD)


def test_refuses_an_unparseable_development_url():
    with pytest.raises(chk.Refused, match="not a valid database URL"):
        configure(root={"DATABASE_URL": "not-a-url"})


def test_a_missing_root_env_or_dev_url_is_not_needed_to_identify_the_target():
    configure(root={})


def test_refuses_an_unknown_target():
    with pytest.raises(chk.Refused, match="--env"):
        chk.validate_configuration("PGPASSWORD", {"PGPASSWORD": GOOD}, {})


# ---- facts read after connecting ---------------------------------------------------------------------------

def test_accepts_a_migrated_and_a_fresh_database():
    chk.check_facts(facts(), "migrated", HEAD)
    chk.check_facts(facts(relations=0, has_alembic_version=False, versions=[]), "fresh", HEAD)


@pytest.mark.parametrize("overrides, reason", [
    ({"database": "imedora"}, "connected to the database 'imedora'"),
    ({"database": "imedora_test"}, "connected to the database 'imedora_test'"),
    ({"database": "imedora_integration_test"}, "connected to the database 'imedora_integration_test'"),
    ({"current_role": "postgres"}, "current role"),
    ({"session_role": "postgres"}, "session role"),
    ({"database_owner": "imedora_test"}, "database owner"),
    ({"server_addr": "10.1.2.3"}, "loopback"),
    ({"rolcanlogin": False}, "cannot log in"),
    ({"rolsuper": True}, "SUPER"),
    ({"rolcreatedb": True}, "CREATEDB"),
    ({"rolcreaterole": True}, "CREATEROLE"),
    ({"rolreplication": True}, "REPLICATION"),
    ({"rolbypassrls": True}, "BYPASSRLS"),
    ({"memberships": 1}, "member of 1"),
    ({"extra_schemas": 1}, "besides public"),
    ({"has_alembic_version": False, "versions": []}, "alembic_version does not exist"),
    ({"versions": ["0005_phase5_supporting"]}, f"expected \\['{HEAD}'\\]"),
    ({"versions": [HEAD, HEAD]}, f"expected \\['{HEAD}'\\]"),
    ({"versions": []}, f"expected \\['{HEAD}'\\]"),
])
def test_refuses_every_unexpected_fact_when_migrated(overrides, reason):
    with pytest.raises(chk.Refused, match=reason):
        chk.check_facts(facts(**overrides), "migrated", HEAD)


@pytest.mark.parametrize("overrides", [
    {"relations": 1, "has_alembic_version": False, "versions": []},
    {"relations": 0, "has_alembic_version": True, "versions": []},
])
def test_fresh_means_empty(overrides):
    with pytest.raises(chk.Refused, match="expected an empty database"):
        chk.check_facts(facts(**overrides), "fresh", HEAD)


@pytest.mark.parametrize("addr, loopback", [
    (None, True), ("127.0.0.1", True), ("::1", True), ("127.0.0.1/32", True), ("10.0.0.1", False), ("x", False),
])
def test_loopback_detection(addr, loopback):
    assert chk._is_loopback(addr) is loopback


# ---- main(): fail closed, read-only path, no secrets in the output -----------------------------------------

@pytest.fixture(autouse=True)
def no_dummy_database_url(monkeypatch):
    # conftest.py points DATABASE_URL at an unreachable dummy named like the test database; the check would
    # (rightly) refuse that as a development URL, so the main() tests run without it.
    monkeypatch.delenv("DATABASE_URL", raising=False)


def test_main_refuses_without_connecting_when_the_configuration_is_wrong(monkeypatch, capsys):
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setattr(chk, "read_facts", lambda url: pytest.fail("must not connect"))
    assert chk.main(["--env", "TEST_DATABASE_URL", "--expect", "migrated"]) == 1
    assert "REFUSED: TEST_DATABASE_URL is not set" in capsys.readouterr().out


def test_main_passes_and_prints_no_secret(monkeypatch, capsys):
    monkeypatch.setenv("TEST_DATABASE_URL", GOOD)
    monkeypatch.setattr(chk, "load_root_env", lambda: {"DATABASE_URL": DEV})
    monkeypatch.setattr(chk, "read_facts", lambda url: facts())
    assert chk.main(["--env", "TEST_DATABASE_URL", "--expect", "migrated"]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and SECRET not in out and "://" not in out


def test_main_scrubs_the_password_from_connection_errors(monkeypatch, capsys):
    encoded = "p@ss:w/rd%" + SECRET
    monkeypatch.setenv("TEST_DATABASE_URL", GOOD.replace(SECRET, quote(encoded, safe="")))
    monkeypatch.setattr(chk, "load_root_env", lambda: {})

    def boom(url):
        raise RuntimeError(f"auth failed for {url.password} / {quote(url.password, safe='')}\nsecond line")

    monkeypatch.setattr(chk, "read_facts", boom)
    assert chk.main(["--env", "TEST_DATABASE_URL", "--expect", "migrated"]) == 1
    out = capsys.readouterr().out
    assert "REFUSED: could not read the database (RuntimeError)" in out
    assert SECRET not in out and "second line" not in out


def test_main_fails_closed_on_unexpected_errors_without_their_message(monkeypatch, capsys):
    monkeypatch.setenv("TEST_DATABASE_URL", GOOD)

    def explode():
        raise ValueError(SECRET)

    monkeypatch.setattr(chk, "load_root_env", explode)
    assert chk.main(["--env", "TEST_DATABASE_URL", "--expect", "migrated"]) == 1
    out = capsys.readouterr().out
    assert "REFUSED: unexpected error (ValueError)" in out and SECRET not in out


def test_the_catalog_query_runs_in_a_read_only_transaction():
    import inspect

    source = inspect.getsource(chk.read_facts)
    assert source.index("SET TRANSACTION READ ONLY") < source.index("FACTS_SQL")
    assert "transaction_read_only" in source
    for word in ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "GRANT", "TRUNCATE"):
        assert word not in chk.FACTS_SQL.upper().split()


# ---- URL encoding (what setup_test_database.ps1 does with [Uri]::EscapeDataString) ------------------------

@pytest.mark.parametrize("password", ["0123abcdef" * 6, "p@ss:w/rd?#[]%&=+ ;'\"\\~-._!$*()", "äöü€"])
def test_percent_encoded_passwords_round_trip_through_the_url(password):
    # EscapeDataString leaves exactly RFC 3986 unreserved characters as they are, like quote(safe="")
    url = make_url(f"postgresql+psycopg2://imedora_disposable_test:{quote(password, safe='')}"
                   f"@localhost:5432/imedora_disposable_test")
    assert url.password == password
    assert (url.database, url.host, url.port) == ("imedora_disposable_test", "localhost", 5432)


# ---- SCRAM verifier --------------------------------------------------------------------------------------------

def test_scram_keys_match_the_rfc_7677_test_vector():
    salt = base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ==")
    client_key, stored_key, server_key = scram_verifier.scram_keys("pencil", salt, 4096)
    nonce = "rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0"
    auth_message = (f"n=user,r=rOprNGfwEbeRWgbNEkqO,r={nonce},s=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096,"
                    f"c=biws,r={nonce}").encode()
    client_signature = hmac.new(stored_key, auth_message, hashlib.sha256).digest()
    proof = bytes(a ^ b for a, b in zip(client_key, client_signature))
    server_signature = hmac.new(server_key, auth_message, hashlib.sha256).digest()
    assert base64.b64encode(proof).decode() == "dHzbZapWIk4jUhN+Ute9ytag9zjfMHgsqmmiz7AndVQ="
    assert base64.b64encode(server_signature).decode() == "6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4="


def test_the_verifier_has_the_postgresql_format_and_a_fresh_salt():
    a = scram_verifier.scram_sha256_verifier("0123abcd" * 8)
    b = scram_verifier.scram_sha256_verifier("0123abcd" * 8)
    assert a.startswith("SCRAM-SHA-256$4096:") and a != b
    iterations_salt, keys = a.split("$")[1:]
    assert len(base64.b64decode(iterations_salt.split(":")[1])) == 16
    assert [len(base64.b64decode(k)) for k in keys.split(":")] == [32, 32]


@pytest.mark.parametrize("password", ["", "tab\there", "äöü"])
def test_the_verifier_refuses_empty_or_non_printable_ascii(password):
    with pytest.raises(ValueError):
        scram_verifier.scram_sha256_verifier(password)


@pytest.mark.parametrize("raw", [b"0123abcd0123abcd\r\n", b"\xef\xbb\xbf0123abcd0123abcd\r\n", b"0123abcd0123abcd"])
def test_main_reads_the_password_from_stdin_only_and_ignores_a_bom(monkeypatch, capsys, raw):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(raw), encoding="ascii"))
    assert scram_verifier.main() == 0
    out = capsys.readouterr().out
    assert out.startswith("SCRAM-SHA-256$4096:") and "0123abcd0123abcd" not in out


def test_the_bom_is_dropped_but_nothing_else_is_changed():
    assert scram_verifier.read_password(b"\xef\xbb\xbfab cd\r\nsecond") == "ab cd"
    with pytest.raises(ValueError):
        scram_verifier.read_password("äöü".encode("utf-8"))


def test_main_refuses_a_non_ascii_password(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO("pässword\n".encode("utf-8")), encoding="ascii"))
    assert scram_verifier.main() == 1
    assert "printable ASCII" in capsys.readouterr().err
