"""First-installation command, `python -m app.bootstrap` (app/bootstrap.py, app/services/bootstrap_service.py).

The database tests are OPT-IN and EMPTY the database they use, so they accept only a disposable, migrated database
named exactly `imedora_bootstraptest` on this machine. They never use DATABASE_URL or TEST_DATABASE_URL.

    createdb imedora_bootstraptest
    DATABASE_URL=postgresql+psycopg2://<user>:<pw>@localhost:5432/imedora_bootstraptest alembic upgrade head   # repo root
    cd backend && TEST_BOOTSTRAP_DATABASE_URL=<the same URL> pytest -q tests/test_bootstrap.py
"""
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

import app.bootstrap as cli
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import verify_password
from app.models import AuditLog, Department, Hospital, Organization, Role, User
from app.services import bootstrap_service
from app.repositories.user_repository import UserRepository
from app.services.user_service import UserService
from scripts import setup_db_roles

DB_NAME = "imedora_bootstraptest"
URL = os.environ.get("TEST_BOOTSTRAP_DATABASE_URL")
BACKEND = Path(__file__).resolve().parents[1]
API = "/api/v1"
PW = "Boot-" + uuid.uuid4().hex
EMAIL = "first.admin@bootstrap.test"
ARGS = ["--organization-name", "Boot Org", "--organization-code", "BOOT", "--hospital-name", "Boot Main",
        "--hospital-code", "BOOT-MAIN", "--admin-name", "First Admin", "--admin-email", EMAIL]


def _refuse_unless_disposable(url: str) -> None:
    parsed = make_url(url)
    if parsed.database != DB_NAME or parsed.host not in ("localhost", "127.0.0.1", "::1") or parsed.query:
        pytest.fail(f"Refusing: TEST_BOOTSTRAP_DATABASE_URL must name '{DB_NAME}' on this machine.", pytrace=False)


@pytest.fixture
def sessions(monkeypatch):
    if not URL:
        pytest.skip("Set TEST_BOOTSTRAP_DATABASE_URL (see the module docstring)")
    _refuse_unless_disposable(URL)
    engine = create_engine(URL, hide_parameters=True)
    with engine.begin() as c:
        assert c.scalar(text("SELECT current_database()")) == DB_NAME
        tables = c.scalars(text("SELECT quote_ident(tablename) FROM pg_tables WHERE schemaname = 'public' "
                                "AND tablename <> 'alembic_version'")).all()
        c.execute(text("TRUNCATE " + ", ".join(tables) + " CASCADE"))
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(cli, "get_engine", lambda: engine)
    monkeypatch.setattr(cli, "get_session_factory", lambda: factory)
    monkeypatch.setenv(cli.PASSWORD_ENV, PW)
    interrupt = signal.getsignal(signal.SIGINT)     # the command ignores Ctrl+C while it reports
    yield factory
    signal.signal(signal.SIGINT, interrupt)
    engine.dispose()


def _counts(sessions):
    with sessions() as db:
        return tuple(db.scalar(select(func.count()).select_from(m)) for m in (Organization, Hospital, User, Role, AuditLog))


EMPTY = (0, 0, 0, 0, 0)


def _fails(capsys, code, args=ARGS):
    """Runs the command, expects this exit code, returns what it printed (never the password)."""
    with pytest.raises(SystemExit) as stop:
        cli.main(args)
    out = capsys.readouterr()
    assert stop.value.code == code, out.err
    assert PW not in out.out + out.err and "Traceback" not in out.err
    return out.err


# ---- without a database ---------------------------------------------------------------------------------------

def test_there_is_no_http_route_for_it(app):
    paths = " ".join(app.openapi()["paths"])
    assert not any(word in paths for word in ("bootstrap", "initialize", "setup", "install"))
    for folder in ("api", "middleware"):
        for f in (BACKEND / "app" / folder).rglob("*.py"):
            assert "bootstrap" not in f.read_text(encoding="utf-8"), f.name
    assert "bootstrap" not in (BACKEND / "app" / "main.py").read_text(encoding="utf-8")


def test_nothing_starts_it_automatically():
    root = BACKEND.parent
    for f in (root / "docker-compose.yml", BACKEND / "Dockerfile"):
        assert "app.bootstrap" not in f.read_text(encoding="utf-8")


def test_a_password_given_as_an_option_is_refused_and_not_echoed(capsys):
    for args in (["--password", PW], ["--admin-password=" + PW], [PW]):
        assert "never an option" in _fails(capsys, 2, args)


@pytest.mark.parametrize("url", ["postgresql+psycopg2://u:p@localhost/imedora_integration_test",
                                 "postgresql+psycopg2://u:p@localhost/imedora",
                                 "postgresql+psycopg2://u:p@db.example.org/imedora_bootstraptest"])
def test_these_tests_refuse_any_other_database(url):
    with pytest.raises(pytest.fail.Exception):
        _refuse_unless_disposable(url)


# ---- first initialization ---------------------------------------------------------------------------------------

def test_a_new_installation_is_initialized(sessions, capsys):
    cli.main(ARGS)
    out = capsys.readouterr()
    assert PW not in out.out + out.err and EMAIL in out.out and "BOOT-MAIN" in out.out
    with sessions() as db:
        org, hospital, user = (db.scalars(select(m)).one() for m in (Organization, Hospital, User))
        assert (org.name, org.code, org.is_active) == ("Boot Org", "BOOT", True)
        assert (hospital.organization_id, hospital.code, hospital.is_active) == (org.id, "BOOT-MAIN", True)
        assert (user.organization_id, user.hospital_id, user.department_id) == (org.id, hospital.id, None)
        assert (user.role_name, user.email, user.full_name, user.is_active) == ("admin", EMAIL, "First Admin", True)
        assert user.password_hash.startswith("$argon2") and verify_password(PW, user.password_hash)
        assert set(db.scalars(select(Role.name))) == {"admin", "biomedical_engineer", "technician", "department_user"}
        assert not db.scalar(select(func.count()).select_from(Department))
        audit = db.scalars(select(AuditLog)).all()
        assert sorted(a.table_name for a in audit) == ["hospitals", "organizations", "users"]
        assert all(a.organization_id == org.id and a.user_id is None for a in audit)
        assert "password" not in str([a.new_values for a in audit]) and PW not in str([a.new_values for a in audit])


def test_the_administrator_works_through_the_normal_api_and_scope_rules(sessions, app, client):
    cli.main(ARGS)

    def override():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = override

    def login(email, password):
        return client.post(f"{API}/auth/login", json={"identifier": email, "password": password})

    assert login(EMAIL, "wrong-" + PW).status_code == 401
    signed_in = login(EMAIL, PW)
    assert signed_in.status_code == 200, signed_in.text
    admin = {"Authorization": f"Bearer {signed_in.json()['token']}"}
    me = client.get(f"{API}/auth/me", headers=admin).json()
    assert (me["role"], me["hospital_name"]) == ("admin", "Boot Main")
    tech = {"email": "tech@bootstrap.test", "full_name": "Tech", "password": PW, "role": "technician",
            "hospital_id": me["hospital_id"]}
    assert client.post(f"{API}/users", json=tech, headers=admin).status_code == 201
    second = client.post(f"{API}/hospitals", json={"name": "Second", "code": "BOOT-2"}, headers=admin)
    assert second.status_code == 201, second.text

    technician = {"Authorization": f"Bearer {login(tech['email'], PW).json()['token']}"}
    assert client.get(f"{API}/users", headers=technician).status_code == 403
    assert client.post(f"{API}/hospitals", json={"name": "X", "code": "X"}, headers=technician).status_code == 403
    assert client.get(f"{API}/hospitals", headers=admin).json()["total"] == 2
    assert client.get(f"{API}/hospitals", headers=technician).json()["total"] == 1      # own hospital only
    assert client.get(f"{API}/users").status_code == 401


def test_the_values_can_be_typed_in(sessions, monkeypatch, capsys):
    monkeypatch.delenv(cli.PASSWORD_ENV)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    answers = iter(ARGS[1::2])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: PW)
    cli.main([])
    assert _counts(sessions)[:3] == (1, 1, 1)
    assert PW not in capsys.readouterr().out


# ---- refusals ---------------------------------------------------------------------------------------------------

def test_a_second_run_is_refused_and_changes_nothing(sessions, capsys):
    cli.main(ARGS)
    before = _counts(sessions)
    other = [a.replace("BOOT", "OTHER").replace("first.admin", "second.admin") for a in ARGS]
    assert "already exists" in _fails(capsys, 1, other)
    assert _counts(sessions) == before


@pytest.mark.parametrize("change", ["is_active = false", "deleted_at = now()"])
def test_an_inactive_or_deleted_administrator_still_counts(sessions, capsys, change):
    cli.main(ARGS)
    with sessions() as db:
        db.execute(text(f"UPDATE users SET {change}"))
        db.commit()
    assert "An administrator already exists" in _fails(capsys, 1)


@pytest.mark.parametrize("active", [True, False])
def test_an_existing_organization_without_an_administrator_is_refused(sessions, capsys, active):
    with sessions() as db:
        db.add(Organization(name="Earlier", code="EARLIER", is_active=active))
        db.commit()
    assert "An organization already exists" in _fails(capsys, 1)
    assert _counts(sessions) == (1, 0, 0, 0, 0)


@pytest.mark.parametrize("option,value", [("--admin-email", "not-an-email"), ("--admin-name", "   "),
                                          ("--organization-code", "C" * 51), ("--hospital-name", "  ")])
def test_invalid_values_are_refused(sessions, capsys, option, value):
    args = list(ARGS)
    args[args.index(option) + 1] = value
    assert "Invalid" in _fails(capsys, 2, args)
    assert _counts(sessions) == EMPTY


@pytest.mark.parametrize("password", ["", "short-pw", "x" * 129])
def test_an_invalid_password_is_refused_and_not_echoed(sessions, monkeypatch, capsys, password):
    monkeypatch.setenv(cli.PASSWORD_ENV, password)
    err = _fails(capsys, 2)
    assert "password" in err and (not password or password not in err)
    assert _counts(sessions) == EMPTY


def test_missing_credentials_without_a_terminal_are_refused(sessions, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    assert "--admin-email" in _fails(capsys, 2, ARGS[:-2])
    monkeypatch.delenv(cli.PASSWORD_ENV)
    assert cli.PASSWORD_ENV in _fails(capsys, 2)
    assert _counts(sessions) == EMPTY


def test_two_different_typed_passwords_are_refused(sessions, monkeypatch, capsys):
    monkeypatch.delenv(cli.PASSWORD_ENV)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    typed = iter([PW, PW + "x"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt: next(typed))
    assert "do not match" in _fails(capsys, 2)
    assert _counts(sessions) == EMPTY


# ---- failures and concurrency --------------------------------------------------------------------------------------

@pytest.mark.parametrize("error,shown", [(RuntimeError("secret detail " + PW), "RuntimeError"),
                                         (AppError("Refused."), "Refused."),
                                         (OperationalError("INSERT", {}, Exception(PW)), "The database could not be used"),
                                         (KeyboardInterrupt(), "Cancelled")])
def test_a_failure_after_the_first_rows_rolls_everything_back(sessions, monkeypatch, capsys, error, shown):
    seen = []

    def fail(self, organization_id, data, acting=None):
        seen.append(self.db.scalar(select(func.count()).select_from(Hospital)))   # already written, not committed
        raise error
    monkeypatch.setattr(UserService, "create_user", fail)
    assert shown in _fails(capsys, 1)
    assert seen == [1] and _counts(sessions) == EMPTY


def test_a_failure_of_the_commit_itself_rolls_everything_back(sessions):
    with sessions() as db:
        service = bootstrap_service.BootstrapService(db)

        def broken_commit():
            db.flush()
            raise OperationalError("COMMIT", {}, Exception("connection lost"))
        db.commit = broken_commit
        with pytest.raises(OperationalError):
            service.initialize(*_inputs())
    assert _counts(sessions) == EMPTY


# ---- the commit boundary: the report must match what the database holds ----------------------------------------------

def _assert_saved(sessions, organization="BOOT", hospital="BOOT-MAIN"):
    """Read on a new session: the administrator is really in the database and can sign in."""
    assert _counts(sessions) == (1, 1, 1, 4, 3)
    with sessions() as db:
        user = db.scalars(select(User)).one()
        assert (user.role_name, user.email, user.is_active) == ("admin", EMAIL, True)
        assert verify_password(PW, user.password_hash)
        assert db.scalars(select(Organization.code)).one() == organization
        assert db.scalars(select(Hospital.code)).one() == hospital


def _succeeds(capsys):
    cli.main(ARGS)      # exit code 0: no SystemExit
    out = capsys.readouterr()
    assert "Initialized organization 'BOOT'" in out.out and EMAIL in out.out
    assert "Nothing was changed" not in out.out + out.err and "not known" not in out.err and PW not in out.out + out.err


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OperationalError("SELECT", {}, Exception("gone")), RuntimeError()])
def test_anything_after_the_commit_still_reports_success(sessions, monkeypatch, capsys, error):
    """Regression: Ctrl+C in the first query after the commit printed "Cancelled. Nothing was changed."."""
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(UserRepository, "get_by_id", fail)      # UserService reads the user back after its commit
    _succeeds(capsys)
    _assert_saved(sessions)


def test_an_interruption_while_the_session_closes_still_reports_success(sessions, monkeypatch, capsys):
    session = sessions.class_
    close = session.close

    def interrupted_close(self):
        close(self)
        monkeypatch.setattr(session, "close", close)
        if saved:
            raise KeyboardInterrupt
    saved = []
    monkeypatch.setattr(session, "close", interrupted_close)
    monkeypatch.setattr(bootstrap_service.logger, "info", lambda *a: saved.append(1))    # last step of initialize()
    _succeeds(capsys)
    assert saved
    _assert_saved(sessions)


def test_ctrl_c_is_ignored_once_the_report_starts(sessions, monkeypatch, capsys):
    """A real SIGINT to this process, at the moment the success message is written."""
    say = cli._say

    def interrupted(message, stream):
        if "Initialized" in message:
            signal.raise_signal(signal.SIGINT)
        return say(message, stream)
    monkeypatch.setattr(cli, "_say", interrupted)
    _succeeds(capsys)
    _assert_saved(sessions)


def _commit_as(monkeypatch, sessions, commit_first, error):
    """Replaces the COMMIT sent to PostgreSQL: with or without doing it, the confirmation never arrives."""
    dialect = sessions.kw["bind"].dialect
    commit = dialect.do_commit

    def do_commit(connection):
        monkeypatch.setattr(dialect, "do_commit", commit)
        if commit_first:
            commit(connection)
        raise error
    monkeypatch.setattr(dialect, "do_commit", do_commit)


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OperationalError("COMMIT", {}, Exception("connection lost"))])
def test_a_commit_without_confirmation_is_looked_up(sessions, monkeypatch, capsys, error):
    _commit_as(monkeypatch, sessions, True, error)
    _succeeds(capsys)
    _assert_saved(sessions)


@pytest.mark.parametrize("error", [KeyboardInterrupt(), OperationalError("COMMIT", {}, Exception("connection lost"))])
def test_a_commit_that_cannot_be_confirmed_is_not_reported_as_either(sessions, monkeypatch, capsys, error):
    _commit_as(monkeypatch, sessions, False, error)
    err = _fails(capsys, 1)
    assert "The result is not known" in err and "Nothing was changed" not in err
    assert _counts(sessions) == EMPTY
    monkeypatch.setenv(cli.PASSWORD_ENV, PW)
    _succeeds(capsys)                   # what the message says to do
    _assert_saved(sessions)


def test_a_row_refused_while_committing_is_a_certain_failure(sessions, monkeypatch, capsys):
    """The last audit row is written by the commit's own flush, before the COMMIT."""
    inserted = bootstrap_service.AuditService.inserted

    def broken(self, actor_id, obj, organization_id=None):
        row = inserted(self, actor_id, obj, organization_id)
        if isinstance(obj, User):
            row.table_name = None
        return row
    monkeypatch.setattr(bootstrap_service.AuditService, "inserted", broken)
    err = _fails(capsys, 1)
    assert "SQLSTATE 23502" in err and "Nothing was changed" in err
    assert _counts(sessions) == EMPTY


def _inputs(code="BOOT", email=EMAIL):
    from app.schemas.structure import HospitalCreate
    from app.schemas.user import UserCreate
    return (bootstrap_service.OrganizationCreate(name=code, code=code), HospitalCreate(name=code, code=code),
            UserCreate(email=email, full_name="A", password=PW, role="admin", hospital_id=uuid.uuid4()))


def test_runs_at_the_same_time_initialize_once(sessions):
    """Both pass the first check before either writes; the lock decides."""
    barrier, results = threading.Barrier(5), []

    def run(i):
        with sessions() as db:
            service = bootstrap_service.BootstrapService(db)
            service.ensure_uninitialized()
            db.rollback()
            barrier.wait()
            try:
                service.initialize(*_inputs(f"ORG{i}", f"a{i}@bootstrap.test"))
                results.append("created")
            except bootstrap_service.AlreadyInitializedError:
                results.append("refused")
    threads = [threading.Thread(target=run, args=(i,)) for i in range(5)]
    [t.start() for t in threads]
    [t.join(60) for t in threads]
    assert sorted(results) == ["created"] + ["refused"] * 4
    assert _counts(sessions) == (1, 1, 1, 4, 3)


def test_it_waits_for_another_writer_and_then_refuses(sessions, capsys):
    """An organization added by any other tool, not yet committed when the command starts."""
    other = sessions()
    other.add(Organization(name="Other tool", code="OTHER", is_active=True))
    other.flush()
    timer = threading.Timer(1.0, other.commit)
    timer.start()
    started = time.monotonic()
    assert "An organization already exists" in _fails(capsys, 1)
    timer.join()
    other.close()
    assert time.monotonic() - started > 0.5 and _counts(sessions) == (1, 0, 0, 0, 0)


def test_a_writer_that_never_finishes_is_reported(sessions, monkeypatch, capsys):
    monkeypatch.setattr(bootstrap_service, "LOCK_TIMEOUT_SECONDS", 1)
    with sessions() as other:
        other.add(Organization(name="Other tool", code="OTHER", is_active=True))
        other.flush()
        assert "Another process is writing" in _fails(capsys, 1)
    assert _counts(sessions) == EMPTY


# ---- as in the image ------------------------------------------------------------------------------------------------

def test_the_command_runs_from_the_files_the_image_contains(sessions, tmp_path):
    """backend/Dockerfile copies backend/app to /app/app and nothing else of backend/. Configuration as in compose:
    the secrets are files, DATABASE_URL and the key are not in the environment."""
    shutil.copytree(BACKEND / "app", tmp_path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "database_url").write_text(URL, encoding="utf-8")
    (secrets / "jwt_secret_key").write_text("k" * 48, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "JWT_SECRET_KEY", "TEST_BOOTSTRAP_DATABASE_URL")}
    env |= {"SECRETS_DIR": str(secrets), "APP_ENV": "production", cli.PASSWORD_ENV: PW}
    command = [sys.executable, "-m", "app.bootstrap", *ARGS]

    def run():
        return subprocess.Popen(command, cwd=tmp_path, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8")
    runs = [run(), run()]                                        # two real processes at the same time
    outputs = [p.communicate(timeout=60) for p in runs]
    assert sorted(p.returncode for p in runs) == [0, 1], outputs
    assert _counts(sessions) == (1, 1, 1, 4, 3)
    shown = str(outputs)
    assert PW not in shown and "Traceback" not in shown and "already exists" in shown
    password = make_url(URL).password
    assert not password or password not in shown


def _process(url, args, **variables):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TEST_", "PYTHONUTF8", "PYTHONIOENCODING"))}
    env |= {"DATABASE_URL": url, "JWT_SECRET_KEY": "k" * 48, cli.PASSWORD_ENV: PW, **variables}
    return subprocess.Popen([sys.executable, "-m", "app.bootstrap", *args], cwd=BACKEND, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


ARABIC = {"BOOT-MAIN": "\u0627\u0644\u0631\u0626\u064a\u0633\u064a", "BOOT": "\u0645\u0633\u062a\u0634\u0641\u0649",
          "Boot Org": "\u0647\u064a\u0626\u0629 \u0627\u0644\u0635\u062d\u0629", "Boot Main": "\u0645\u0633\u062a\u0634\u0641\u0649 \u0627\u0644\u0645\u062f\u064a\u0646\u0629"}


@pytest.mark.parametrize("encoding", ["cp1252", "ascii", "utf-8"])
def test_a_console_that_cannot_show_arabic_does_not_change_the_result(sessions, encoding):
    """Regression: printing the success message failed and was reported as a failed transaction."""
    p = _process(URL, [ARABIC.get(a, a) for a in ARGS], PYTHONIOENCODING=encoding)
    out, err = (b.decode(encoding) for b in p.communicate(timeout=60))
    assert p.returncode == 0 and err == "", err
    code = ARABIC["BOOT"]
    shown = code if encoding == "utf-8" else code.encode("ascii", "backslashreplace").decode()
    assert f"Initialized organization '{shown}'" in out and EMAIL in out
    assert ("printed as codes" in out) == (encoding != "utf-8")
    _assert_saved(sessions, ARABIC["BOOT"], ARABIC["BOOT-MAIN"])
    with sessions() as db:              # exactly the typed text, not the codes
        assert db.scalars(select(Organization.name)).one() == ARABIC["Boot Org"]
        assert db.scalars(select(Hospital.name)).one() == ARABIC["Boot Main"]


def test_a_closed_output_does_not_change_the_result(sessions):
    p = _process(URL, ARGS)
    p.stdout.close()                    # as in `... | head -0`
    err = p.stderr.read().decode()
    assert p.wait(60) == 0 and "Initialized organization 'BOOT'" in err and "Traceback" not in err
    p.stderr.close()
    _assert_saved(sessions)


# ---- the restricted database role of the API (scripts/setup_db_roles.py) ------------------------------------------------

def test_it_works_with_the_restricted_database_role(sessions):
    name, password = f"boot_app_{uuid.uuid4().hex[:10]}", secrets.token_urlsafe(18)
    owner = sessions.kw["bind"]
    with owner.connect() as conn:
        if not conn.scalar(text("SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user")):
            pytest.skip("the test database user may not create roles (needs CREATEROLE)")
    try:
        with owner.begin() as conn:
            setup_db_roles.apply(conn, name, password)
            assert setup_db_roles.verify(conn, name) == []
        url = make_url(URL).set(username=name, password=password).render_as_string(hide_password=False)
        for expected, message in ((0, "Initialized organization"), (1, "already exists")):
            p = _process(url, ARGS)
            out = b"".join(p.communicate(timeout=60)).decode()
            assert p.returncode == expected and message in out and password not in out, out
            _assert_saved(sessions)
        with owner.connect() as conn:       # the run needed no more than the role has
            assert setup_db_roles.verify(conn, name) == []
    finally:
        with owner.begin() as conn:
            if conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": name}):
                for sql in ("ALL TABLES IN SCHEMA public", "ALL SEQUENCES IN SCHEMA public", "SCHEMA public", f"DATABASE {DB_NAME}"):
                    conn.execute(text(f"REVOKE ALL ON {sql} FROM {name}"))
                conn.execute(text(f"DROP ROLE {name}"))
