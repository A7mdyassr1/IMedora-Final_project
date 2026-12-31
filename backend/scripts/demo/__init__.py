import runpy
from pathlib import Path

from app.core.config import get_settings


def refusal() -> str | None:
    """Why the configured database may not be used, None if it may: the same rule, from the same file, as database/seeds."""
    rule = runpy.run_path(str(Path(__file__).resolve().parents[3] / "database" / "seeds" / "protected.py"))
    return rule["refusal"](get_settings().database_url.get_secret_value())
