"""Alembic refuses protected and unknown databases BEFORE it connects or writes any SQL (database/migrations/target_guard.py).

No database is needed or reached. The real `alembic` command and the real env.py run in child processes where psycopg2.connect
is a stub that only reports the call."""
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
guard = runpy.run_path(str(REPO / "database" / "migrations" / "target_guard.py"))
refusal, NEVER, ALLOWED = guard["refusal"], guard["NEVER"], guard["ALLOWED"]
SERVER = "postgresql+psycopg2://u:S3cr3t@127.0.0.1:1"
UPGRADE, DOWNGRADE = ["upgrade", "head"], ["downgrade", "-1"]
CONFIRMED = {"demo-migration": "upgrade", "demo-backup": "verified"}


def x(options):
    return [part for key, value in options.items() for part in ("-x", f"{key}={value}")]


# ---- the rule ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["imedora_integration_test", "imedora_test"])
@pytest.mark.parametrize("command", ["upgrade", "downgrade", "stamp", "current", None])
@pytest.mark.parametrize("options", [{}, CONFIRMED, {**CONFIRMED, "demo-migration": "downgrade"}, {"force": "yes"}])
def test_the_permanently_protected_databases_have_no_override(name, command, options):
    assert "permanently protected" in refusal(f"{SERVER}/{name}", command, options)


@pytest.mark.parametrize("command, options", [
    ("upgrade", {}),
    ("upgrade", {"database": "imedora_demo"}),                                      # its name alone
    ("upgrade", {"demo-migration": "imedora_demo", "demo-backup": "verified"}),
    ("upgrade", {"demo-migration": "upgrade"}),                                     # half of it
    ("upgrade", {"demo-backup": "verified"}),
    ("upgrade", {"demo-migration": "", "demo-backup": ""}),
    ("upgrade", {"demo-migration": "upgrade", "demo-backup": "yes"}),
    ("downgrade", CONFIRMED),                                                       # given for another operation
    ("upgrade", {"demo-migration": "downgrade", "demo-backup": "verified"}),
    (None, CONFIRMED), (None, {"demo-migration": "None", "demo-backup": "verified"}),  # called from Python
])
def test_the_demo_is_refused_without_the_full_opt_in(command, options):
    assert "is the live demo" in refusal(f"{SERVER}/imedora_demo", command, options)


@pytest.mark.parametrize("command", ["upgrade", "downgrade"])
def test_the_demo_is_allowed_for_the_stated_operation_only(command):
    assert refusal(f"{SERVER}/imedora_demo", command, {**CONFIRMED, "demo-migration": command}) is None


@pytest.mark.parametrize("url", [
    "x", "   ", "not a url", "sqlite:///imedora", "mysql://u:S3cr3t@127.0.0.1:1/imedora", "dbname=imedora password=S3cr3t",
    "postgresql://imedora:S3cr3t@127.0.0.1:1", f"{SERVER}/", f"{SERVER}?sslmode=disable", "postgresql://u:S3cr3t@h:port/imedora",
    f"{SERVER}/?dbname=imedora", f"{SERVER}/imedora?dbname=imedora_demo", f"{SERVER}/imedora?dbname=imedora_integration_test",
    f"{SERVER}/imedora?db%6eame=imedora_demo", f"{SERVER}/imedora?dbname=a&dbname=b", f"{SERVER}/imedora?service=demo",
    f"{SERVER}/hospital", f"{SERVER}/postgres", f"{SERVER}/imedora2", f"{SERVER}/imedora/x", f"{SERVER}/imedora%20",
    f"{SERVER}/IMEDORA", f"{SERVER}/IMEDORA_DEMO", f"{SERVER}/imedora%5Fdemo", f"{SERVER}/imedora_integration%5Ftest", f"{SERVER}/Imedora_Integration_Test",
])
def test_missing_hidden_and_unknown_targets_are_refused_even_with_the_demo_opt_in(url):
    reason = refusal(url, "upgrade", CONFIRMED)
    assert reason and "S3cr3t" not in reason and "live demo" not in reason


@pytest.mark.parametrize("name", ["imedora", "imedora_disposable_test", "imedora_seedtest", "imedora_bootstraptest"])
def test_known_databases_need_no_option(name):
    assert refusal(f"{SERVER}/{name}?sslmode=disable", "upgrade", {}) is None


def test_the_lists_agree_with_the_rule_of_the_seed_scripts():
    seeds = runpy.run_path(str(REPO / "database" / "seeds" / "protected.py"))["PROTECTED"]
    assert NEVER | {"imedora_demo"} == seeds and not ALLOWED & seeds


# ---- the real command --------------------------------------------------------------------------------------------

CONNECTED = 99
RUN = f"""
import sys
import psycopg2
def stub(*args, **kwargs):
    print("CONNECT CALLED", kwargs.get("dbname"), flush=True)
    raise SystemExit({CONNECTED})
psycopg2.connect = stub
from alembic.config import main
main(sys.argv[1:], prog="alembic")
"""


def alembic(url, args, cwd=REPO):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    done = subprocess.run([sys.executable, "-c", RUN, *args], env={**env, "DATABASE_URL": url}, cwd=cwd, input="",
                          capture_output=True, text=True, timeout=60)
    assert "S3cr3t" not in done.stdout + done.stderr
    return done


@pytest.mark.parametrize("args", [UPGRADE, DOWNGRADE, ["downgrade", "base"], ["stamp", "head"], ["current"],
                                  ["upgrade", "head", "--sql"], ["downgrade", "head:base", "--sql"]], ids=" ".join)
@pytest.mark.parametrize("target, options, expected", [
    ("imedora_integration_test", CONFIRMED, "permanently protected"),
    ("imedora_test", CONFIRMED, "permanently protected"),
    ("imedora_demo", {"database": "imedora_demo"}, "is the live demo"),
    ("hospital", CONFIRMED, "not in the list of known databases"),
    ("imedora?dbname=imedora_demo", CONFIRMED, "must name its database once, plainly"),
])
def test_alembic_stops_before_connecting_or_writing_sql(target, options, expected, args):
    done = alembic(f"{SERVER}/{target}", [*x(options), *args])
    output = done.stdout + done.stderr
    assert done.returncode not in (0, CONNECTED) and "Refusing: " in output and expected in output, output
    assert not any(word in output for word in ("CONNECT CALLED", "CREATE ", "DROP ", "Traceback"))


@pytest.mark.parametrize("url", ["", "postgresql://imedora:S3cr3t@127.0.0.1:1"])
def test_alembic_stops_without_a_database(url):
    done = alembic(url, UPGRADE)
    assert done.returncode not in (0, CONNECTED) and "CONNECT CALLED" not in done.stdout


@pytest.mark.parametrize("args", [UPGRADE, DOWNGRADE], ids=" ".join)
def test_the_full_opt_in_lets_only_the_stated_command_reach_the_demo(args):
    stated = x({**CONFIRMED, "demo-migration": args[0]})
    done = alembic(f"{SERVER}/imedora_demo", [*stated, *args])
    assert done.returncode == CONNECTED and "CONNECT CALLED imedora_demo" in done.stdout, done.stderr
    other = DOWNGRADE if args is UPGRADE else UPGRADE
    assert "is the live demo" in "".join(alembic(f"{SERVER}/imedora_demo", [*stated, *other]).stdout)


@pytest.mark.parametrize("name", ["imedora", "imedora_disposable_test"])
def test_development_docker_and_the_test_database_work_as_before(name):
    done = alembic(f"{SERVER}/{name}", UPGRADE)
    assert done.returncode == CONNECTED and f"CONNECT CALLED {name}" in done.stdout, done.stderr


def test_it_works_with_only_the_files_of_the_docker_image(tmp_path):
    shutil.copy(REPO / "alembic.ini", tmp_path)
    shutil.copytree(REPO / "database" / "migrations", tmp_path / "database" / "migrations", ignore=shutil.ignore_patterns("__pycache__"))
    assert alembic(f"{SERVER}/imedora", UPGRADE, tmp_path).returncode == CONNECTED
    assert "permanently protected" in alembic(f"{SERVER}/imedora_integration_test", UPGRADE, tmp_path).stdout
