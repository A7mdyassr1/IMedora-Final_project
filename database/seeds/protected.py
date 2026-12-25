"""The databases the seed and wipe scripts in this folder never touch: the demo and its rollback copy."""
import os
import sys

from dotenv import load_dotenv
from psycopg2.extensions import parse_dsn

PROTECTED = frozenset({"imedora_demo", "imedora_integration_test"})


def refuse_protected_database() -> None:
    """Stops the script before it connects. parse_dsn reads the URL as the driver does, `?dbname=` included."""
    load_dotenv()
    url = os.environ["DATABASE_URL"].replace("postgresql+psycopg2://", "postgresql://")
    name = parse_dsn(url).get("dbname")
    if name in PROTECTED:
        sys.exit(f"Refusing: '{name}' is a protected demo database. Nothing was changed.")
