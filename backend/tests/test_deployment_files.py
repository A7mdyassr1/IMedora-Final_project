"""B11: checks of the deployment files (no Docker needed).

These tests catch the mistakes that are easy to make in the files and hard to see: code left out of the image,
secrets let into it, an image that runs as root, more than one API worker.

Integration 2026-12-08 (BACKEND_AI_INTEGRATION_REPORT.md): the deployment files are main's AI-11.2 design
(multi-stage `backend/Dockerfile` with `migrate`/`runtime` targets, ONE uvicorn worker, secrets as files, no root
`.env` interpolation) plus the B12/B14 storage folders. Owner decision Q1(a) defers the nginx reverse proxy, running
the API as the restricted database role, the reminders service and the proxy smoke test: their B11 tests are kept
below unchanged and marked DEFERRED (skipped, with the reason shown in every run) until that pass.
ai/tests/test_deployment_config.py checks the AI side of the same files (allowlisted backend environment, exact COPY
set, key mounts, timeouts).
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "backend" / "Dockerfile"
DOCKERIGNORE = ROOT / ".dockerignore"
API_UID = "10002"   # the image's unprivileged user (USER 10002)

DEFERRED = pytest.mark.skip(
    reason="deferred by owner decision Q1(a), 2026-12-08: nginx proxy, restricted DB role wiring, reminders service "
           "and the proxy smoke test are not part of this deployment pass")


def _dockerignore_patterns():
    rules = []
    for line in DOCKERIGNORE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        negate = line.startswith("!")
        pattern = line[1:] if negate else line
        pattern = pattern.strip("/")  # Docker cleans the pattern and matches from the context root
        regex = ""
        i = 0
        while i < len(pattern):
            if pattern.startswith("**/", i):
                regex, i = regex + "(?:.*/)?", i + 3
            elif pattern.startswith("**", i):
                regex, i = regex + ".*", i + 2
            elif pattern[i] == "*":
                regex, i = regex + "[^/]*", i + 1
            elif pattern[i] == "?":
                regex, i = regex + "[^/]", i + 1
            else:
                regex, i = regex + re.escape(pattern[i]), i + 1
        rules.append((negate, re.compile(regex + "$")))
    return rules


def excluded(path: str) -> bool:
    """Whether the build context leaves `path` out: a pattern that matches the path or one of its parent
    directories excludes it; later patterns win (Docker's rule)."""
    parts = path.split("/")
    candidates = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
    result = False
    for negate, rx in _dockerignore_patterns():
        if any(rx.match(c) for c in candidates):
            result = not negate
    return result


def _copied_files():
    """What the backend image reads from the build context (COPY or the bind-mounted migration pins)."""
    for base in ("backend/app", "database/migrations"):
        for f in (ROOT / base).rglob("*.py"):
            if "__pycache__" not in f.parts:
                yield f.relative_to(ROOT).as_posix()
    yield "alembic.ini"
    yield "backend/requirements.txt"
    yield "backend/requirements-migrations.txt"


def _stage(name: str) -> str:
    """The text of one build stage of backend/Dockerfile."""
    m = re.search(rf"^FROM \S+ AS {name}\n(.*?)(?=^FROM |\Z)", DOCKERFILE.read_text(encoding="utf-8"), re.M | re.S)
    assert m, f"no stage {name}"
    return m.group(1)


def test_dockerignore_matcher_follows_docker_rules():
    assert excluded(".env") and excluded("backend/.env") and excluded(".env.production")
    assert excluded("storage/attachments/ab/cd.jpg") and not excluded("backend/app/storage/local.py")
    assert excluded("backend/tests/test_x.py") and excluded("app/__pycache__/x.pyc")


@pytest.mark.parametrize("path", sorted(_copied_files()))
def test_everything_the_image_copies_is_in_the_build_context(path):
    """A pattern such as **/storage/ would silently drop app/storage (a code package) from the image."""
    assert not excluded(path), f"{path} is excluded by .dockerignore but the image needs it"


@pytest.mark.parametrize("path", ["ai/service/app.py", "ai/requirements.txt", "ai/constraints.txt"])
def test_the_ai_image_sources_stay_in_the_shared_build_context(path):
    """The AI image (ai/Dockerfile) builds from the same repository-root context: never exclude ai/."""
    assert not excluded(path), f"{path} is excluded by .dockerignore but the AI image needs it"


@pytest.mark.parametrize("path", [".env", "backend/.env", "mobile/lib/main.dart", "deploy/secrets/database_url",
                                  "deploy/backend/keys/backend_context_private.pem", "storage/attachments/x.jpg",
                                  ".git/config", "database/seeds/seed_phase1.py", "ai/tests/test_x.py"])
def test_secrets_private_files_and_other_services_stay_out_of_the_image(path):
    assert excluded(path)


def test_the_image_runs_unprivileged_with_a_healthcheck_and_no_secrets():
    text = DOCKERFILE.read_text(encoding="utf-8")
    instructions = [line.split(None, 1) for line in text.splitlines() if line and not line.startswith(("#", " "))]
    users = [parts[1].strip() for parts in instructions if parts[0] == "USER" and len(parts) > 1]
    assert users and all(u not in ("root", "0") for u in users), "no stage may run as root"
    assert "HEALTHCHECK" in text and "/health" in text
    assert not re.search(r"^(COPY|ADD)\s+.*\.env\b", text, re.M), "never copy an .env into the image"
    assert not re.search(r"^ENV\s+.*(SECRET|PASSWORD|DATABASE_URL)", text, re.M | re.I)


def test_the_api_runs_exactly_one_worker_and_trusts_no_forwarded_headers():
    """Decision 7: the AI data-token ledger and call budget live in one process (app/core/ai_data_access.py); a
    second worker would refuse the AI's callbacks. No reverse proxy is wired (Q1(a)), so no X-Forwarded-* trust."""
    runtime = _stage("runtime")
    assert '"--workers", "1"' in runtime
    assert "WEB_CONCURRENCY" not in DOCKERFILE.read_text(encoding="utf-8")
    assert "--proxy-headers" not in runtime and "FORWARDED_ALLOW_IPS" not in runtime


def test_migration_requirements_are_exact_pins_and_the_migrate_stage_installs_them():
    lines = [line.split("#")[0].strip() for line in
             (ROOT / "backend" / "requirements-migrations.txt").read_text(encoding="utf-8").splitlines()]
    pins = [line for line in lines if line]
    assert pins and all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][0-9A-Za-z.]*", p) for p in pins)
    migrate = _stage("migrate")
    assert "source=backend/requirements-migrations.txt" in migrate and "pip install -r" in migrate
    assert not re.search(r"pip install\s+\"?alembic[><~]", migrate), "no unpinned alembic range"


def test_runtime_dependencies_are_exact_pins():
    """B12 added openpyxl / et-xmlfile / defusedxml: the image installs requirements.txt (minus pytest)."""
    lines = [line.split("#")[0].strip() for line in
             (ROOT / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    pins = [line for line in lines if line]
    assert all("==" in p for p in pins), [p for p in pins if "==" not in p]
    names = {p.split("==")[0].split("[")[0].lower() for p in pins}
    assert {"cryptography", "openpyxl", "et-xmlfile", "defusedxml"} <= names


# ---- compose (main's AI-11.2 topology) -------------------------------------------------------------------
COMPOSE = ROOT / "docker-compose.yml"
NGINX = ROOT / "deploy" / "nginx" / "imedora.conf"


@pytest.fixture(scope="module")
def compose():
    yaml = pytest.importorskip("yaml")  # PyYAML comes with uvicorn[standard]
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))


def test_the_backend_environment_names_only_real_settings(compose):
    """Every variable compose gives the backend is a setting the API reads (or SECRETS_DIR, read by get_settings):
    a typo would silently fall back to the default."""
    from app.core.config import Settings
    for key in compose["services"]["backend"]["environment"]:
        assert key == "SECRETS_DIR" or key.lower() in Settings.model_fields, key


def test_secrets_are_files_and_nothing_is_interpolated(compose):
    text = COMPOSE.read_text(encoding="utf-8")
    uncommented = "\n".join(line.split("#")[0] for line in text.splitlines())
    assert "${" not in uncommented, "no value may come from the root .env"
    assert all("file" in spec for spec in compose["secrets"].values())


def test_import_previews_have_a_private_writable_folder_in_the_image(compose):
    """B12: previews are kept on the server; the unprivileged user must be able to write them, under a read-only
    root filesystem: a tmpfs owned by the API user (temporary by design)."""
    runtime = _stage("runtime")
    assert "IMPORT_DIR=/data/imports" in runtime
    assert re.search(rf"chown {API_UID}:{API_UID} /data/imports", runtime) and "chmod 700 /data/imports" in runtime
    backend = compose["services"]["backend"]
    assert backend["read_only"] is True
    assert f"/data/imports:uid={API_UID},gid={API_UID},mode=0700" in backend["tmpfs"]
    assert f"USER {API_UID}" in runtime


def test_profile_pictures_have_a_private_persistent_volume(compose):
    """B14: avatars survive restarts (a named volume), apart from the attachments, writable only by the API user."""
    runtime = _stage("runtime")
    assert "AVATAR_DIR=/data/avatars" in runtime
    assert re.search(rf"chown {API_UID}:{API_UID} /data/imports /data/avatars", runtime)
    assert "chmod 700 /data/imports /data/avatars" in runtime
    backend = compose["services"]["backend"]
    assert "avatars:/data/avatars" in backend["volumes"] and "avatars" in compose["volumes"]
    assert "attachments:/data/attachments" in backend["volumes"]
    assert "STORAGE_DIR=/data/attachments" in runtime


# ---- DEFERRED (Q1(a)): the B11 proxy / restricted role / reminders topology, kept for the next pass -------
@DEFERRED
def test_compose_has_the_services_and_starts_only_the_working_ones(compose):
    services = compose["services"]
    assert {"database", "migrate", "backend", "proxy"} <= set(services)
    for name in ("database", "migrate", "backend", "proxy"):
        assert "profiles" not in services[name], name
    assert services["ai"]["profiles"] == ["ai"] and services["frontend"]["profiles"] == ["frontend"]
    assert services["backend"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert services["migrate"]["depends_on"]["database"]["condition"] == "service_healthy"
    assert services["proxy"]["depends_on"]["backend"]["condition"] == "service_healthy"
    assert "profiles" not in services["reminders"]
    assert services["reminders"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"


@DEFERRED
def test_the_reminders_service_runs_the_job_as_the_restricted_role(compose):
    """B13: same image and database role as the API, never published, no API healthcheck."""
    backend, reminders = compose["services"]["backend"], compose["services"]["reminders"]
    assert reminders["environment"]["DATABASE_URL"] == backend["environment"]["DATABASE_URL"]
    assert "env_file" not in reminders and "ports" not in reminders
    assert reminders["image"] == backend["image"] and reminders["healthcheck"] == {"disable": True}
    command = " ".join(reminders["command"])
    assert "python -m scripts.run_reminders" in command and "${REMINDER_INTERVAL_MINUTES:-60}" in command
    from app.core.config import Settings
    assert reminders["environment"]["REMINDER_DAYS_AHEAD"] == \
        f"${{REMINDER_DAYS_AHEAD:-{Settings.model_fields['reminder_days_ahead'].default}}}"


@DEFERRED
def test_only_the_proxy_is_published_and_the_database_only_locally(compose):
    services = compose["services"]
    for name in ("backend", "migrate", "ai", "reminders"):
        assert "ports" not in services[name], f"{name} must not be published"
    assert all(str(p).startswith("127.0.0.1:") for p in services["database"]["ports"])
    assert [str(p) for p in services["proxy"]["ports"]] == ["${API_HOST_PORT:-8000}:80"]


@DEFERRED
def test_the_api_runs_as_the_restricted_role_and_never_sees_the_owner_password(compose):
    backend, migrate = compose["services"]["backend"], compose["services"]["migrate"]
    url = backend["environment"]["DATABASE_URL"]
    assert url.startswith("postgresql+psycopg2://${APP_DB_USER:-imedora_app}:${APP_DB_PASSWORD}@database:")
    assert "env_file" not in backend, "the shared .env holds the owner's password"
    assert not any("POSTGRES_PASSWORD" in str(v) for v in backend["environment"].values())
    assert "${POSTGRES_USER:-imedora}:${POSTGRES_PASSWORD}@database:" in migrate["environment"]["DATABASE_URL"]
    assert "setup_db_roles" in " ".join(migrate["command"]) and "alembic upgrade head" in " ".join(migrate["command"])
    assert "attachments:/data/attachments" in backend["volumes"]


def _nginx():
    return NGINX.read_text(encoding="utf-8")


def _location(name):
    m = re.search(r"location\s+" + re.escape(name) + r"\s*\{(.*?)\n    \}", _nginx(), re.S)
    assert m, f"no location {name}"
    return m.group(1)


@DEFERRED
@pytest.mark.parametrize("path, zone", [("= /api/v1/auth/login", "imedora_auth"),
                                        ("= /api/v1/auth/forgot-password", "imedora_auth"),
                                        ("= /api/v1/ai/chat", "imedora_ai")])
def test_sign_in_password_reset_and_chat_are_rate_limited(path, zone):
    assert f"limit_req zone={zone}" in _location(path)


@DEFERRED
def test_the_proxy_body_cap_fits_the_api_upload_limit():
    from app.core.config import Settings
    from app.middleware.upload_limit import MULTIPART_OVERHEAD
    cap = int(re.search(r"client_max_body_size\s+(\d+)m;", _nginx()).group(1)) * 1024 * 1024
    default_mb = Settings.model_fields["max_upload_mb"].default
    assert cap >= default_mb * 1024 * 1024 + MULTIPART_OVERHEAD, "the API, not the proxy, must answer a 5 MB photo"
    import_mb = Settings.model_fields["import_max_mb"].default
    assert cap >= import_mb * 1024 * 1024 + MULTIPART_OVERHEAD, "a default-size import file must pass the proxy"
    avatar_mb = Settings.model_fields["avatar_max_mb"].default
    assert cap >= avatar_mb * 1024 * 1024 + MULTIPART_OVERHEAD, "a default-size profile picture must pass the proxy"


@DEFERRED
def test_the_proxy_overwrites_forwarded_for_and_answers_errors_as_json():
    import json
    text = _nginx()
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in text  # never $proxy_add_x_forwarded_for
    bodies = re.findall(r"return (\d{3}) '(\{.*?\})';", text)
    assert {status for status, _ in bodies} == {"413", "429", "503", "504"}
    for status, body in bodies:
        error = json.loads(body)["error"]
        assert set(error) == {"code", "message", "details"} and error["code"], status


@DEFERRED
def test_the_chat_timeout_at_the_proxy_exceeds_the_api_timeout():
    from app.core.config import Settings
    read = int(re.search(r"proxy_read_timeout\s+(\d+)s;", _location("= /api/v1/ai/chat")).group(1))
    assert read > Settings.model_fields["ai_service_timeout_seconds"].default * 2


def _smoke_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("imedora_smoke_test", ROOT / "deploy" / "smoke_test.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@DEFERRED
def test_the_smoke_test_refuses_to_write_without_the_flag(capsys):
    smoke = _smoke_module()
    assert smoke.main(["--email", "a@b.test", "--device-code", "DEV-001"]) == 2
    assert "--yes-write-test-data" in capsys.readouterr().err


@DEFERRED
def test_the_smoke_test_photo_is_a_png_the_api_accepts():
    import io

    from PIL import Image

    from app.utils.images import sanitize  # the API's own check and re-encoding
    data = _smoke_module().tiny_png()
    assert Image.open(io.BytesIO(data)).size == (2, 2)
    assert sanitize(data)
