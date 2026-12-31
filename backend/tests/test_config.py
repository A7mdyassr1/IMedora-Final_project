import pytest
from pydantic import ValidationError

from app.core.config import Settings

URL = "postgresql+psycopg2://u:secretpw@localhost:5432/imedora"
SECRET = "k" * 40


def make(**kw):
    kw.setdefault("jwt_secret_key", SECRET)
    return Settings(_env_file=None, **kw)


def test_cors_origins_are_split_and_trimmed():
    s = make(database_url=URL, cors_origins="http://a.example, http://b.example ,")
    assert s.cors_origins_list == ["http://a.example", "http://b.example"]


def test_non_postgres_url_is_rejected():
    with pytest.raises(ValidationError):
        make(database_url="sqlite:///dev.db")


def test_database_url_is_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, jwt_secret_key=SECRET)


def test_jwt_secret_is_required_and_must_be_long(monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url=URL)
    with pytest.raises(ValidationError):
        make(database_url=URL, jwt_secret_key="short")


def test_jwt_secret_never_appears_in_repr():
    assert SECRET not in repr(make(database_url=URL))


def test_password_never_appears_in_repr():
    s = make(database_url=URL)
    assert "secretpw" not in repr(s) and "secretpw" not in str(s)


def test_access_token_lifetime_defaults_to_one_shift(monkeypatch):
    monkeypatch.delenv("ACCESS_TOKEN_EXPIRE_MINUTES", raising=False)
    assert make(database_url=URL).access_token_expire_minutes == 480


def test_access_token_lifetime_is_configurable_within_bounds(monkeypatch):
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
    assert make(database_url=URL).access_token_expire_minutes == 60
    for bad in ("0", "1441"):
        monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", bad)
        with pytest.raises(ValidationError):
            make(database_url=URL)


def test_log_level_is_case_insensitive():
    assert make(database_url=URL, log_level="debug").log_level == "DEBUG"


def test_secrets_dir_supplies_secrets_without_environment_variables(tmp_path, monkeypatch):
    """Docker secrets (deployment): JWT_SECRET_KEY and DATABASE_URL may come from files in SECRETS_DIR."""
    from app.core.config import get_settings
    (tmp_path / "jwt_secret_key").write_text("s" * 40, encoding="utf-8")
    (tmp_path / "database_url").write_text("postgresql+psycopg2://u:p@database:5432/imedora", encoding="utf-8")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("SECRETS_DIR", str(tmp_path))
    monkeypatch.setitem(Settings.model_config, "env_file", None)   # never the repository's real .env here
    get_settings.cache_clear()
    try:
        s = get_settings()
        assert s.jwt_secret_key.get_secret_value() == "s" * 40
        assert s.database_url.get_secret_value().endswith("@database:5432/imedora")
    finally:
        get_settings.cache_clear()


def test_a_missing_secrets_dir_is_refused(tmp_path, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setenv("SECRETS_DIR", str(tmp_path / "absent"))
    get_settings.cache_clear()
    try:
        with pytest.raises(ValueError):
            get_settings()
    finally:
        get_settings.cache_clear()


# ---- B11: CORS origins are checked ----------------------------------------------------------------
@pytest.mark.parametrize("origins", [
    "http://localhost:3000", "https://imedora.hospital.local", "http://10.0.2.2:8000",
    "http://localhost:3000,https://imedora.example.org:8443", "*", "http://[::1]:3000", "",
])
def test_valid_cors_origins_are_accepted(origins):
    assert make(database_url=URL, cors_origins=origins).cors_origins == origins


@pytest.mark.parametrize("bad", [
    "http://localhost:3000/", "https://imedora.example.org/app", "localhost:3000", "ftp://x.example",
    "http://a.example,https://b.example/", "http://exa mple.org",
])
def test_cors_entries_that_are_not_origins_are_refused(bad):
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        make(database_url=URL, cors_origins=bad)


def test_wildcard_cors_is_refused_in_production_only():
    with pytest.raises(ValidationError, match="explicit origins"):
        make(database_url=URL, app_env="production", cors_origins="https://a.example,*")
    assert make(database_url=URL, app_env="development", cors_origins="*").cors_origins_list == ["*"]
    assert make(database_url=URL, app_env="production", cors_origins="https://a.example").cors_origins_list == [
        "https://a.example"]


def test_configuration_errors_never_show_the_values():
    """B11: startup errors (container logs) name the rule, not the inputs (DATABASE_URL holds a password)."""
    password = "Pw-should-not-appear-91f2"
    with pytest.raises(ValidationError) as exc:
        make(database_url=f"postgresql+psycopg2://u:{password}@db:5432/imedora", app_env="production",
             cors_origins="*", jwt_secret_key="j" * 40)
    text = str(exc.value)
    assert "explicit origins" in text and password not in text and "j" * 40 not in text
    with pytest.raises(ValidationError) as exc:
        make(database_url=f"mysql://u:{password}@db/imedora")
    assert "PostgreSQL URL" in str(exc.value) and password not in str(exc.value)


def test_api_docs_can_be_turned_off(monkeypatch):
    """B13: API_DOCS_ENABLED=false removes /docs, /redoc and /openapi.json; the API itself is unchanged."""
    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.main import create_app

    for enabled, expected in ((True, 200), (False, 404)):
        monkeypatch.setattr(get_settings(), "api_docs_enabled", enabled)
        with TestClient(create_app()) as c:
            for path in ("/docs", "/redoc", "/openapi.json"):
                assert c.get(path).status_code == expected, (enabled, path)
            assert c.get("/health").status_code == 200
