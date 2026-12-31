"""Static checks of the PowerShell scripts for the disposable integration-test database (no PowerShell, no
database): they only ever create, drop or alter `imedora_disposable_test`, keep secrets off command lines,
out of files and out of the output, and the runner always cleans up and keeps pytest's exit code."""
import re
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
SETUP = (SCRIPTS / "setup_test_database.ps1").read_text(encoding="utf-8")
RUNNER = (SCRIPTS / "run_integration_tests.ps1").read_text(encoding="utf-8")
CLEANUP = (SCRIPTS / "cleanup_test_database.ps1").read_text(encoding="utf-8")
ALL = {"setup": SETUP, "runner": RUNNER, "cleanup": CLEANUP}
DDL = re.compile(r"\b(CREATE|DROP|ALTER)\s+(ROLE|DATABASE|USER)\s+(?:WITH\s+)?(\S+)", re.IGNORECASE)


@pytest.mark.parametrize("name", ["setup", "cleanup"])
def test_the_target_is_fixed_to_the_disposable_database(name):
    assert '$Name = "imedora_disposable_test"' in ALL[name]


@pytest.mark.parametrize("name", ["setup", "cleanup"])
def test_every_create_drop_or_alter_names_only_the_fixed_target(name):
    targets = [m.group(3).rstrip(";.,") for m in DDL.finditer(ALL[name])]
    assert "$Name" in targets, "expected DDL on $Name"
    assert set(targets) <= {"$Name", "imedora_disposable_test"}, targets  # the literal only in the help text


def test_no_script_runs_sql_against_imedora_or_imedora_test():
    for text in ALL.values():
        assert not re.search(r"\b(CREATE|DROP|ALTER|REVOKE|GRANT)\b[^\n;]*\bimedora(_test)?\b(?!_)", text, re.I)


@pytest.mark.parametrize("name", list(ALL))
def test_secrets_never_reach_files_env_vars_or_the_console(name):
    text = ALL[name]
    assert "SetEnvironmentVariable" not in text
    assert not re.search(r"Join-Path\s+\$RepoRoot\s+\"\.env\"", text)
    assert not re.search(r"(Set-Content|Add-Content|Out-File|AppendAllText|WriteAllText)", text)
    for line in text.splitlines():
        if re.search(r"Write-(Host|Output|Warning|Verbose)", line):
            assert not re.search(r"\$(Password|AdminPassword|Url|Verifier|bstr|secure)\b|TEST_DATABASE_URL\)", line), line


def test_the_password_is_used_only_through_stdin_and_url_encoding():
    uses = [line.strip() for line in SETUP.splitlines() if "$Password" in line]
    for line in uses:
        assert (line.startswith("$Password =")
                or line.startswith("$scramOut = @(Invoke-WithPlainStdin { $Password |")
                or "[Uri]::EscapeDataString($Password)" in line), line


def test_setup_sends_only_the_scram_verifier_and_silences_statement_logging():
    assert "PASSWORD '$Verifier'" in SETUP
    assert "SET log_statement = 'none';" in SETUP and "SET log_min_error_statement = 'panic';" in SETUP
    assert SETUP.index("SET log_min_error_statement") < SETUP.index("CREATE ROLE")
    assert re.search(r"NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS", SETUP)
    assert "REVOKE ALL ON DATABASE $Name FROM PUBLIC;" in SETUP
    assert "already exists - nothing changed" in SETUP


def test_setup_stores_the_url_only_dpapi_encrypted_and_checks_before_and_after_migrating():
    assert "ConvertTo-SecureString -String $Url -AsPlainText -Force | Export-Clixml" in SETUP
    fresh = SETUP.index("--expect fresh")
    upgrade = SETUP.index("alembic upgrade head")
    migrated = SETUP.index("--expect migrated")
    assert fresh < upgrade < migrated


def test_the_runner_sets_the_url_only_in_its_process_and_always_removes_it():
    assert "$env:TEST_DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)" in RUNNER
    finally_block = RUNNER[RUNNER.rindex("} finally {"):]
    assert "Remove-Item Env:TEST_DATABASE_URL" in finally_block
    assert RUNNER.rstrip().endswith("exit $exitCode")
    # the cleanup cannot overwrite the result: $exitCode is only assigned before the finally block
    assert "$exitCode" not in finally_block.replace("exit $exitCode", "")


def test_the_runner_checks_before_pytest_and_preflight_only_never_runs_pytest():
    check = RUNNER.index("--expect migrated")
    pytest_call = RUNNER.index("-m pytest @PytestArgs")
    assert check < pytest_call
    branch = RUNNER[RUNNER.index("} elseif ($PreflightOnly) {"):RUNNER.index("} else {", check)]
    assert "pytest" not in branch.replace("pytest not run", "")
    assert "$exitCode = $LASTEXITCODE" in RUNNER[pytest_call:]
    assert 'GetEnvironmentVariable("TEST_DATABASE_URL", $scope)' in RUNNER


@pytest.mark.parametrize("name", ["setup", "cleanup"])
def test_text_piped_to_psql_and_python_never_starts_with_a_byte_order_mark(name):
    text = ALL[name]
    assert "[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false" in text
    assert "finally { try { [Console]::InputEncoding = $previous }" in text
    pipes = [line for line in text.splitlines() if re.search(r"\| & \$", line)]
    assert pipes and all("Invoke-WithPlainStdin {" in line for line in pipes), pipes


@pytest.mark.parametrize("name", ["setup", "cleanup"])
def test_psql_never_prompts_and_never_gets_the_password_on_its_command_line(name):
    text = ALL[name]
    calls = [line for line in text.splitlines() if re.search(r"&\s+\$PsqlPath\b", line)]
    assert len(calls) == 1, calls
    for line in calls:
        assert re.search(r"\s-w\s", line), line                       # psql's own (failing) prompt is never used
        assert not re.search(r"PGPASSWORD|Password|\$bstr|--password|\s-W\s", line), line
    assert "Read-Host \"Password for PostgreSQL user '$AdminUser' (not shown)\" -AsSecureString" in text
    for line in text.splitlines():                                    # the SecureString itself is never printed
        if re.search(r"Write-(Host|Output|Warning|Verbose)", line):
            assert "$AdminPassword" not in line and "$secure" not in line, line


@pytest.mark.parametrize("name", ["setup", "cleanup"])
def test_pgpassword_is_set_only_around_the_one_psql_call_and_removed_in_finally(name):
    text = ALL[name]
    sets = [m.start() for m in re.finditer(r"\$env:PGPASSWORD\s*=", text)]
    assert len(sets) == 1, "PGPASSWORD must be assigned exactly once"
    func = text[text.index("function Invoke-PsqlAsAdmin"):]
    func = func[:func.index("\n}\n") + 3]
    try_at, set_at, call_at = func.index("try {"), func.index("$env:PGPASSWORD ="), func.index("& $PsqlPath")
    finally_at = func.index("} finally {")
    assert try_at < set_at < call_at < finally_at                      # set inside the try, right before psql
    finally_block = func[finally_at:]
    assert "Remove-Item Env:PGPASSWORD" in finally_block
    assert "ZeroFreeBSTR($bstr)" in finally_block
    assert text.index(func) < sets[0] < text.index(func) + len(func)  # nowhere else
    # a PGPASSWORD left in the window is refused instead of silently used or overwritten
    assert 'if ($env:PGPASSWORD) { throw' in text
    # the SecureString is disposed on every path after the call
    assert re.search(r"Invoke-PsqlAsAdmin \$sql \$AdminPassword\)[\s\S]{0,80}\} finally \{ \$AdminPassword\.Dispose\(\) \}", text)
    assert "SetEnvironmentVariable" not in text and "[Environment]::SetEnvironmentVariable" not in text


def test_cleanup_requires_the_typed_name_and_validates_before_dropping():
    assert re.search(r"\$typed\s+-cne\s+\$Name", CLEANUP)
    typed_at = CLEANUP.index("$typed = Read-Host")
    # typed confirmation first, then the password, then the one psql session that drops
    assert typed_at < CLEANUP.index("$AdminPassword = Read-AdminPassword") < CLEANUP.index("Invoke-PsqlAsAdmin $sql")
    assert '"imedora", "imedora_test", "imedora_integration_test", "imedora_demo"' in CLEANUP
    assert CLEANUP.index("is owned by %") < CLEANUP.rindex("DROP DATABASE")
    assert "WITH (FORCE)" not in CLEANUP
