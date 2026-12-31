"""B11: the production database role for the API (scripts/setup_db_roles.py).

Runs against the disposable test database. The test's database user must be allowed to create roles
(CREATEROLE or superuser, as the compose `database` service's owner is); otherwise the module is
skipped. Each test creates a uniquely named role and drops it again.
"""
import secrets
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError

from scripts import setup_db_roles as roles


@pytest.fixture
def owner_engine(real_db_url):
    engine = create_engine(real_db_url, hide_parameters=True)
    with engine.connect() as conn:
        can = conn.execute(text("SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user")).scalar()
    if not can:
        engine.dispose()
        pytest.skip("the test database user may not create roles (needs CREATEROLE)")
    yield engine
    engine.dispose()


@pytest.fixture
def app_role(owner_engine, real_db_url):
    """(role name, password, URL of a connection as that role); the role is dropped afterwards."""
    name = f"b11_app_{uuid.uuid4().hex[:10]}"
    password = secrets.token_urlsafe(18)
    url = make_url(real_db_url).set(username=name, password=password)
    yield name, password, url
    drop_role(owner_engine, name)


def drop_role(engine, name):
    """Revokes what setup granted (the owner may; DROP OWNED BY needs the role's own privileges) and drops it."""
    with engine.begin() as conn:
        if conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": name}).first():
            db = conn.execute(text("SELECT current_database()")).scalar_one()
            for sql in ("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {r}",
                        "REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {r}",
                        "REVOKE ALL ON SCHEMA public FROM {r}",
                        f'REVOKE ALL ON DATABASE "{db}" FROM {{r}}',
                        "DROP ROLE {r}"):
                conn.execute(text(sql.format(r=f'"{name}"')))


def _setup(owner_engine, name, password):
    with owner_engine.begin() as conn:
        roles.apply(conn, name, password)
        return roles.verify(conn, name)


def _denied(engine, sql):
    with engine.connect() as conn:
        with pytest.raises(ProgrammingError) as exc:
            conn.execute(text(sql))
        conn.rollback()
    return getattr(exc.value.orig, "pgcode", None)


def test_the_role_reads_and_writes_rows_but_never_changes_the_schema(owner_engine, app_role):
    name, password, url = app_role
    assert _setup(owner_engine, name, password) == []
    app = create_engine(url)
    try:
        with app.connect() as conn:
            assert conn.execute(text("SELECT current_user")).scalar_one() == name
            conn.execute(text("SELECT count(*) FROM devices")).scalar_one()
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()  # read only
            # The API's writes: an ordinary table, and the audit log (insert only)
            conn.execute(text("UPDATE organizations SET name = name WHERE false"))
            conn.execute(text("DELETE FROM notifications WHERE false"))
            conn.execute(text(
                "INSERT INTO audit_logs (organization_id, table_name, record_id, action) "
                "SELECT id, 'b11_probe', gen_random_uuid(), 'insert' FROM organizations LIMIT 1"))
            conn.rollback()
        for sql in ("UPDATE audit_logs SET table_name = table_name WHERE false",
                    "DELETE FROM audit_logs WHERE false",
                    "TRUNCATE audit_logs",
                    "UPDATE stock_movements SET reason = reason WHERE false",
                    "DELETE FROM stock_movements WHERE false",
                    "TRUNCATE stock_movements",
                    "UPDATE alembic_version SET version_num = version_num",
                    "CREATE TABLE b11_probe (id int)",
                    "ALTER TABLE devices ADD COLUMN b11_probe int",
                    "DROP TABLE notifications",
                    "CREATE SCHEMA b11_probe"):
            assert _denied(app, sql) == "42501", sql  # insufficient_privilege
    finally:
        app.dispose()


def test_a_rerun_removes_privileges_given_by_hand(owner_engine, app_role):
    name, password, _ = app_role
    assert _setup(owner_engine, name, password) == []
    with owner_engine.begin() as conn:
        conn.execute(text(f'GRANT UPDATE, DELETE, TRUNCATE ON audit_logs TO "{name}"'))
        conn.execute(text(f'GRANT DELETE ON alembic_version TO "{name}"'))
    assert _setup(owner_engine, name, password) == []


def test_setup_is_idempotent_and_rotates_the_password(owner_engine, app_role):
    name, password, url = app_role
    assert _setup(owner_engine, name, password) == []
    try:
        with create_engine(url.set(password="not-the-password")).connect():
            pytest.skip("the test server does not check passwords (trust authentication)")
    except pytest.skip.Exception:
        raise
    except Exception:
        pass  # passwords are checked: the rotation below is meaningful
    new_password = secrets.token_urlsafe(18)
    assert _setup(owner_engine, name, new_password) == []
    with pytest.raises(Exception):
        with create_engine(url).connect():
            pass
    with create_engine(url.set(password=new_password)).connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar_one() == name


def test_verify_reports_every_extra_or_missing_privilege(owner_engine, app_role):
    name, password, _ = app_role
    assert _setup(owner_engine, name, password) == []
    with owner_engine.begin() as conn:
        superuser = conn.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar_one()
        conn.execute(text(f'GRANT UPDATE ON audit_logs TO "{name}"'))
        conn.execute(text(f'REVOKE DELETE ON devices FROM "{name}"'))
        conn.execute(text(f'GRANT INSERT ON alembic_version TO "{name}"'))
        if superuser:  # only a superuser may give a role CREATEDB
            conn.execute(text(f'ALTER ROLE "{name}" CREATEDB'))
        problems = roles.verify(conn, name)
        conn.rollback()
    assert f"{name} has UPDATE on audit_logs" in problems
    assert f"{name} lacks DELETE on devices" in problems
    assert f"{name} has INSERT on alembic_version" in problems
    assert (f"role {name} has CREATEDB" in problems) == superuser
    assert len(problems) == 3 + superuser


def test_the_script_checks_its_input_and_rolls_back_when_a_check_fails(owner_engine, app_role, monkeypatch,
                                                                     real_db_url, capsys):
    name, password, _ = app_role
    monkeypatch.setenv("DATABASE_URL", real_db_url)
    monkeypatch.setenv("APP_DB_USER", name)
    monkeypatch.setenv("APP_DB_PASSWORD", password)
    assert roles.main([]) == 0
    assert roles.main(["--check"]) == 0
    assert password not in capsys.readouterr().out

    # A failing check: nothing of the run is kept (the password change included)
    monkeypatch.setattr(roles, "verify", lambda conn, role: ["forced failure"])
    monkeypatch.setenv("APP_DB_PASSWORD", secrets.token_urlsafe(18))
    assert roles.main([]) == 1
    assert "FAIL: forced failure" in capsys.readouterr().err
    monkeypatch.undo()
    with create_engine(make_url(real_db_url).set(username=name, password=password)).connect():
        pass  # the old password still works

    monkeypatch.setenv("DATABASE_URL", real_db_url)
    for env, value in (("APP_DB_USER", "Bad-Name"), ("APP_DB_USER", make_url(real_db_url).username)):
        monkeypatch.setenv("APP_DB_USER", value)
        monkeypatch.setenv("APP_DB_PASSWORD", password)
        assert roles.main([]) == 2, value
    monkeypatch.setenv("APP_DB_USER", name)
    for bad in ("short", "has@an-at-sign-and/slash", "with space in it!"):
        monkeypatch.setenv("APP_DB_PASSWORD", bad)
        assert roles.main([]) == 2, bad
    monkeypatch.delenv("DATABASE_URL")
    monkeypatch.setattr(roles, "REPO_ROOT", roles.REPO_ROOT / "no-such-dir")
    assert roles.main(["--check"]) == 2
