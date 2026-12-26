"""The seed, wipe and validation scripts refuse protected and unidentified databases BEFORE they connect.

No database is needed or reached. The scripts run in child processes where psycopg2.connect is a stub that only reports the
call, so a script that lost its guard could not connect from here either."""
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SEEDS = sorted(p.name for p in (REPO / "database" / "seeds").glob("*.py") if p.name != "protected.py")  # a new one is tested too
CHECKS = sorted(p.name for p in (REPO / "database" / "tests").glob("*.py"))
DEMO = sorted(p.stem for p in (REPO / "backend" / "scripts" / "demo").glob("seed_*.py"))
TOOLS = [*(f"database/seeds/{n}" for n in SEEDS), *(f"database/tests/{n}" for n in CHECKS), *(f"scripts.demo.{n}" for n in DEMO)]
PROTECTED = ["imedora_integration_test", "imedora_demo", "imedora_test"]
refusal = runpy.run_path(str(REPO / "database" / "seeds" / "protected.py"))["refusal"]
SERVER = "postgresql+psycopg2://u:S3cr3t@127.0.0.1:1"
NO_NAME = "postgresql://imedora_integration_test:S3cr3t@127.0.0.1:1"       # the driver would use the user's name
HIDDEN = f"{SERVER}/imedora_disposable_test?dbname=imedora_demo"
UNIDENTIFIED = [
    "", "   ", "imedora", "not a url", "sqlite:///imedora", "mysql://u:S3cr3t@127.0.0.1:1/imedora",
    "dbname=imedora host=127.0.0.1 password=S3cr3t",                        # not an address
    NO_NAME, NO_NAME + "/", NO_NAME + "/?sslmode=disable",                  # missing
    f"{SERVER}/other?service=demo", f"{SERVER}?service=demo",               # taken from a file
    f"{SERVER}/?dbname=other", f"{SERVER}/imedora?dbname=other",            # hidden, or two names
    f"{SERVER}/a?dbname=b&dbname=c", f"{SERVER}/a?db%6eame=b",
    f"{SERVER}/imed%6fra", f"{SERVER}/a/b", f"{SERVER}/a%20b", f"{SERVER}/a%3Db", f"{SERVER}/a#b",
]


@pytest.mark.parametrize("url", [
    *(f"{SERVER}/{n}" for n in PROTECTED), *(f"postgres://u:S3cr3t@127.0.0.1:1/{n.upper()}" for n in PROTECTED),
    *(f"{SERVER}/{n}?sslmode=disable" for n in PROTECTED), *(f"{SERVER}/other?dbname={n}" for n in PROTECTED),
    f"{SERVER}/imedora%5Fdemo", f"{SERVER}/%20imedora_demo", f"{SERVER}/a?dbname=b&dbname=imedora_test",
])
def test_protected_names_are_refused_however_they_are_written(url):
    assert refusal(url).endswith("is a protected database.") and "S3cr3t" not in refusal(url)


@pytest.mark.parametrize("url", UNIDENTIFIED)
def test_an_address_that_does_not_name_its_database_plainly_is_refused(url):
    reason = refusal(url)
    assert reason and reason.startswith("DATABASE_URL ") and "S3cr3t" not in reason


@pytest.mark.parametrize("name", ["imedora", "imedora_disposable_test", "imedora_seedtest", "imedora_demo2", "hospital-1"])
@pytest.mark.parametrize("tail", ["", "?sslmode=disable"])
def test_other_plainly_named_databases_are_allowed(name, tail):
    assert refusal(f"{SERVER}/{name}{tail}") is None


# ---- every script ------------------------------------------------------------------------------------------------

CONNECTED = 99
RUN = f"""
import runpy, sys
from pathlib import Path
import psycopg2
def stub(*args, **kwargs):
    print("CONNECT CALLED", flush=True)
    raise SystemExit({CONNECTED})
psycopg2.connect = stub
try:
    import faker
except ImportError:      # only makes up names, after the connection: a stand-in is enough here
    from unittest.mock import MagicMock
    sys.modules["faker"] = MagicMock()
script = sys.argv[1]
sys.argv = sys.argv[1:]
if script.endswith(".py"):
    sys.path.insert(0, str(Path(script).parent))
    runpy.run_path(script, run_name="__main__")
else:
    runpy.run_module(script, run_name="__main__", alter_sys=True)
"""


def run_tool(tool: str, url: str) -> subprocess.CompletedProcess:
    demo = tool.startswith("scripts.")
    args = ["--yes"] if "wipe" in tool else ["--hospital", "x", "--admin", "x"] if demo else []
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    return subprocess.run([sys.executable, "-c", RUN, tool if demo else str(REPO / tool), *args],
                          env={**env, "DATABASE_URL": url}, cwd=REPO / "backend", input="", capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("tool", TOOLS)
@pytest.mark.parametrize("url", [*(f"{SERVER}/{n}" for n in PROTECTED), NO_NAME, HIDDEN, f"{SERVER}/other?service=demo"])
def test_scripts_refuse_before_connecting(tool, url):
    done = run_tool(tool, url)
    output = done.stdout + done.stderr
    assert done.returncode in (1, 2) and re.search(r"^(Refusing|Stopped): ", done.stderr, re.M), output
    assert "CONNECT CALLED" not in output and "S3cr3t" not in output and "Traceback" not in output


@pytest.mark.parametrize("tool", TOOLS)
def test_scripts_stop_without_an_address(tool):
    done = run_tool(tool, "")
    # The demo commands read the application's settings, which reject an empty address before the guard sees it.
    expected = "ValidationError: 1 validation error for Settings\ndatabase_url" if tool.startswith("scripts.") else "Refusing: DATABASE_URL is missing"
    assert done.returncode == 1 and expected in done.stderr and "CONNECT CALLED" not in done.stdout, done.stderr


@pytest.mark.parametrize("tool", TOOLS)
def test_an_ordinary_database_passes_the_guard(tool):
    """Shows that the refusals above come from the address, not from a broken script."""
    done = run_tool(tool, f"{SERVER}/imedora_disposable_test")
    assert done.returncode == CONNECTED and "CONNECT CALLED" in done.stdout, done.stderr


def test_the_expected_scripts_are_covered():
    assert {f"validate_phase{i}.py" for i in range(1, 7)} <= set(CHECKS)
    assert {"generate_bulk_data.py", "run_all.py", "wipe_bulk_data.py", *(f"seed_phase{i}.py" for i in range(1, 7))} <= set(SEEDS)


def test_every_script_that_can_connect_calls_the_guard_first():
    for path in [*(REPO / "database" / "tests" / n for n in CHECKS), *(REPO / "database" / "seeds" / n for n in SEEDS)]:
        text = path.read_text(encoding="utf-8")
        if "psycopg2" in text:
            assert text.index("\nrefuse_protected_database()") < text.index("psycopg2.connect("), path.name
