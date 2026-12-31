"""Usernames of the four synthetic demo accounts (app/core/demo_login.py). No database: the user lookup is a stand-in, the
rest of POST /auth/login (validation, Argon2 check, account status, token) is the real code."""
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.engine import make_url

from app.core import demo_login
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import decode_token, hash_password
from app.repositories.hospital_repository import HospitalRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import CurrentUserResponse
from app.api.endpoints import auth as auth_endpoint

URL = "/api/v1/auth/login"
PASSWORD = "synthetic-test-password"
ROLES = {"admin": "admin", "engineer": "biomedical_engineer", "technician": "technician", "nurse": "department_user"}
OTHER = "someone@hospital.example"


@pytest.fixture
def accounts(app, monkeypatch):
    now, stored = datetime.now(timezone.utc), hash_password(PASSWORD)
    rows = {}
    for email, role in [*((demo_login.DEMO_ACCOUNTS[n], r) for n, r in ROLES.items()), (OTHER, "technician")]:
        rows[email] = SimpleNamespace(id=uuid.uuid4(), email=email, role=role, password_hash=stored, is_active=True,
                                      deleted_at=None, organization_id=uuid.uuid4(), hospital=SimpleNamespace(is_active=True))
    monkeypatch.setattr(UserRepository, "get_by_email", lambda self, email: rows.get(email.strip().lower()))
    monkeypatch.setattr(HospitalRepository, "get_organization", lambda self, _: SimpleNamespace(is_active=True))
    monkeypatch.setattr(auth_endpoint, "_current", lambda user, db: CurrentUserResponse.model_construct(
        id=user.id, email=user.email, role=user.role, created_at=now))
    app.dependency_overrides[get_db] = lambda: None
    yield rows
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def enabled(monkeypatch):
    # The names work only on the demo database (tested below); the database of the tests stands in for it here.
    monkeypatch.setattr(get_settings(), "demo_login_aliases_enabled", True)
    monkeypatch.setattr(demo_login, "DEMO_DATABASE", make_url(get_settings().database_url.get_secret_value()).database)


def sign_in(client, identifier, password=PASSWORD):
    return client.post(URL, json={"identifier": identifier, "password": password})


@pytest.mark.parametrize("name", ROLES)
def test_a_username_and_its_email_sign_in_to_the_same_account_with_the_same_role(client, accounts, enabled, name):
    account = accounts[demo_login.DEMO_ACCOUNTS[name]]
    for typed in (name, name.upper(), f" {name.title()} ", account.email, account.email.upper()):
        r = sign_in(client, typed)
        assert r.status_code == 200, typed
        assert r.json()["user"]["role"] == ROLES[name] and r.json()["user"]["id"] == str(account.id)
        assert decode_token(r.json()["access_token"]).user_id == account.id


@pytest.mark.parametrize("name", ROLES)
def test_a_wrong_password_is_refused_like_an_unknown_name(client, accounts, enabled, name):
    wrong, unknown = sign_in(client, name, "not-the-password"), sign_in(client, "nobody")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()


def test_an_inactive_demo_account_stays_blocked(client, accounts, enabled):
    accounts[demo_login.DEMO_ACCOUNTS["nurse"]].is_active = False
    assert sign_in(client, "nurse").status_code == 401


def test_other_accounts_get_no_username(client, accounts, enabled):
    assert sign_in(client, OTHER).status_code == 200 and sign_in(client, "someone").status_code == 401


@pytest.mark.parametrize("name", ROLES)
def test_usernames_are_off_by_default_and_emails_keep_working(client, accounts, name):
    assert get_settings().demo_login_aliases_enabled is False
    assert sign_in(client, name).status_code == 401
    assert sign_in(client, demo_login.DEMO_ACCOUNTS[name]).status_code == 200


@pytest.mark.parametrize("env, database, on, active", [
    ("development", "imedora_demo", True, True), ("development", "imedora_demo", False, False),
    ("production", "imedora_demo", True, False), ("development", "imedora", True, False),
    ("development", "imedora_demo_2", True, False), ("development", "x?options=imedora_demo", True, False),
    ("development", "imedora_integration_test", True, False),
])
def test_usernames_need_the_setting_the_synthetic_database_and_no_production(env, database, on, active):
    settings = Settings(_env_file=None, app_env=env, jwt_secret_key="x" * 40, demo_login_aliases_enabled=on,
                        database_url=f"postgresql+psycopg2://u:p@127.0.0.1:1/{database}")
    assert demo_login.aliases_active(settings) is active
