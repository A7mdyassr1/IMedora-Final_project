"""The seed and wipe scripts in database/seeds refuse the demo database and its rollback copy before connecting."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

SEEDS = Path(__file__).resolve().parents[2] / "database" / "seeds"
SCRIPTS = sorted(p.name for p in SEEDS.glob("*.py") if p.name != "protected.py")


@pytest.mark.parametrize("url", ["postgresql+psycopg2://u:p@127.0.0.1:1/imedora_demo",
                                 "postgresql://u:p@127.0.0.1:1/imedora_integration_test",
                                 "postgresql://u:p@127.0.0.1:1/other?dbname=imedora_demo"])
@pytest.mark.parametrize("script", SCRIPTS)
def test_protected_databases_are_refused(script, url):
    if script != "run_all.py" and "refuse_protected_database()" not in (SEEDS / script).read_text(encoding="utf-8"):
        pytest.fail(f"{script} has no guard")
    run = subprocess.run([sys.executable, str(SEEDS / script)], env={**os.environ, "DATABASE_URL": url}, input="",
                         capture_output=True, text=True, timeout=60)
    assert run.returncode != 0 and "is a protected database" in run.stderr


@pytest.mark.parametrize("database", ["imedora_demo", "imedora_integration_test", "imedora_test"])
@pytest.mark.parametrize("name", ["contracts", "devices", "inventory"])
def test_demo_commands_never_connect_to_them(name, database, monkeypatch, capsys):
    from importlib import import_module

    from app.core.config import get_settings
    module = import_module(f"scripts.demo.seed_{name}")
    monkeypatch.setenv("DATABASE_URL", f"postgresql+psycopg2://u:p@127.0.0.1:1/{database}")
    monkeypatch.setattr(module, "get_session_factory", lambda: pytest.fail("connected"))
    get_settings.cache_clear()
    try:
        assert module.main(["--hospital", "x", "--admin", "x"]) == 2
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert "is a protected database" in capsys.readouterr().err
