from sqlalchemy.engine import make_url

from app.core.config import get_settings

PROTECTED = frozenset({"imedora_demo", "imedora_integration_test"})


def protected_database() -> str | None:
    """The configured database when it is the running demo or its rollback copy: the seed commands never connect to them."""
    name = make_url(get_settings().database_url.get_secret_value()).database
    return name if name in PROTECTED else None
