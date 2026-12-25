"""Usernames for the four synthetic demo accounts - not a username system.

IMedora signs people in with their email. For the local demo, POST /auth/login also accepts four short names, each
standing for the email of one demo account. All of this must hold, otherwise a name is just an unknown email:
  - DEMO_LOGIN_ALIASES_ENABLED=true (default: false);
  - APP_ENV is not production;
  - DATABASE_URL names exactly `imedora_integration_test`.
Only the identifier is translated: the password check, account status, role and token are those of the account.
"""
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings

DEMO_DATABASE = "imedora_integration_test"
_DOMAIN = "synthetic-aichat.imedora.example"
DEMO_ACCOUNTS = {name: f"demo-{name}@{_DOMAIN}" for name in ("admin", "engineer", "technician", "nurse")}


def aliases_active(settings: Settings) -> bool:
    return (settings.demo_login_aliases_enabled and settings.app_env != "production"
            and make_url(settings.database_url.get_secret_value()).database == DEMO_DATABASE)


def login_email(identifier: str) -> str:
    """The email to look up for what was typed: a demo account's for its username (letter case ignored)."""
    email = DEMO_ACCOUNTS.get(identifier.strip().lower())
    return email if email and aliases_active(get_settings()) else identifier
