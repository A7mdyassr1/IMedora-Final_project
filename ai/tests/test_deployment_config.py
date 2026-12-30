"""Phase AI-11.2: static checks of the deployment files (Docker is not available in the test environment,
so these pin the security-relevant structure of the text; they do not build or run containers)."""
import re
import sys
from pathlib import Path

from ai.config import AISettings
from ai.services.llm.factory import build_llm_service

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "ai" / "Dockerfile").read_text(encoding="utf-8")
DOCKERIGNORE = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
CONSTRAINTS = (ROOT / "ai" / "constraints.txt").read_text(encoding="utf-8")
EMBEDDING_REQUIREMENTS = (ROOT / "ai" / "requirements-embeddings.txt").read_text(encoding="utf-8")


def service(name: str) -> str:
    """The text of one top-level service block in docker-compose.yml (comments removed)."""
    match = re.search(rf"^  {name}:\n(.*?)(?=^  \S|^\S)", COMPOSE, flags=re.M | re.S)
    assert match, name
    return "\n".join(line.split("#")[0].rstrip() for line in match.group(1).splitlines())


UNCOMMENTED = "\n".join(line.split("#")[0] for line in COMPOSE.splitlines())


def test_the_root_env_is_never_passed_and_only_ai_has_a_dedicated_env_file():
    # The AI service and its one-off index job (same image, same configuration) are the only users.
    assert UNCOMMENTED.count("env_file") == 2 and "env_file" in service("ai") and "env_file" in service("ai-index")
    assert "- path: ./deploy/ai/.env" in service("ai") and "- path: ./deploy/ai/.env" in service("ai-index")
    assert not re.search(r"env_file:\s*\n\s*-\s*(path:\s*)?\.?/?\.env\b", UNCOMMENTED)


def test_nothing_is_interpolated_from_the_root_env():
    # Compose interpolates ${...} from the shell and the ROOT .env: no value may come from there (secrets are files).
    assert not re.findall(r"\$\{([A-Z_]+)", UNCOMMENTED)
    assert "${" not in service("ai")


def test_ai_credentials_reach_only_the_ai_container():
    for other in ("frontend", "backend", "database"):
        assert not re.search(r"LLM_|EMBEDDING_|AI_AUTH_|env_file", service(other)), other
    assert "environment" not in service("frontend")


def test_backend_has_an_explicit_allowlist():
    backend = service("backend")
    block = backend.split("environment:", 1)[1].split("secrets:", 1)[0]
    names = re.findall(r"^\s+([A-Z_]+):", block, flags=re.M)
    assert names == ["APP_ENV", "SECRETS_DIR", "STORAGE_DIR", "AI_SERVICE_URL", "AI_CONTEXT_PRIVATE_KEY_FILE",
                     "AI_SERVICE_TIMEOUT_SECONDS", "AI_DATA_CALLBACKS_ENABLED", "API_DOCS_ENABLED"]
    assert "AI_SERVICE_URL: http://ai:8100" in backend
    assert not re.search(r"(DATABASE_URL|JWT_SECRET_KEY|PASSWORD)\s*:", block)   # secrets only as files


def test_only_the_backend_holds_the_context_signing_key():
    """B9 x AI-11.2: the backend signs with its PRIVATE key (mounted read-only, single file, git-ignored);
    the ai service verifies with the PUBLIC key only."""
    backend = service("backend")
    assert "AI_CONTEXT_PRIVATE_KEY_FILE: /run/imedora/keys/backend_context_private.pem" in backend
    assert "source: ./deploy/backend/keys/backend_context_private.pem" in backend
    assert "target: /run/imedora/keys/backend_context_private.pem" in backend
    mount = backend.split("volumes:", 1)[1]
    assert "read_only: true" in mount and "create_host_path: false" in mount
    assert "private" not in service("ai").lower()
    assert _git_ignored("deploy/backend/keys/backend_context_private.pem")


def test_the_dedicated_ai_env_file_is_gitignored_and_never_in_an_image():
    import subprocess
    ignored = subprocess.run(["git", "check-ignore", "-q", "deploy/ai/.env"], cwd=ROOT).returncode
    assert ignored == 0                                        # matched by the repository's ".env" rule
    assert "deploy/" in DOCKERIGNORE and "**/.env" in DOCKERIGNORE


def _git_ignored(path: str) -> bool:
    import subprocess
    return subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT).returncode == 0


def test_the_ai_key_directory_and_private_keys_are_git_ignored():
    for path in ("deploy/ai/keys/backend_context_public.pem", "deploy/ai/keys/anything.pem", "deploy/ai/keys/",
                 "backend_signing_private.pem", "deploy/backend/context_private.pem", "secrets/ai.key",
                 "cert.p12", "store.pfx"):
        assert _git_ignored(path), path


def test_public_configuration_and_project_files_are_not_ignored():
    for path in ("deploy/ai/env.example", "docs/backend_context_public.pem", "ai/README.md", "ai/config.py",
                 ".env.example", "ai/.env.example", "docker-compose.yml", "ai/Dockerfile"):
        assert not _git_ignored(path), path


def test_the_ai_env_template_lists_only_ai_settings_and_no_values_for_secrets():
    from ai.config import AI_SETTING_NAMES
    template = (ROOT / "deploy" / "ai" / "env.example").read_text(encoding="utf-8")
    entries = dict(line.split("=", 1) for line in template.splitlines() if line and not line.startswith("#"))
    for name in entries:
        assert name in AI_SETTING_NAMES or name.startswith("AI_AUTH_"), name
    assert entries["LLM_API_KEY"] == "" and "DATABASE_URL" not in entries
    assert not {"AI_ENVIRONMENT", "AI_AUTH_PUBLIC_KEY_FILE"} & set(entries)  # fixed by compose


def test_the_ai_service_is_internal_only():
    ai = service("ai")
    assert "ports:" not in ai and "expose:" in ai
    assert re.search(r"networks:\n\s+- ai_internal\s*$", ai.strip()) and "- default" not in ai
    assert "- ai_internal" in service("backend") and "networks" not in service("frontend")


def test_only_a_public_key_is_mounted_read_only_as_a_single_file():
    ai = service("ai")
    assert "read_only: true" in ai and "create_host_path: false" in ai
    assert "target: /run/imedora/keys/backend_context_public.pem" in ai
    assert "private" not in ai.lower()
    assert re.search(r"^\s+read_only: true$", ai, flags=re.M)  # container root filesystem read-only too
    assert "cap_drop:" in ai and "no-new-privileges:true" in ai


def test_ai_is_always_production_in_compose_and_the_key_path_is_fixed():
    ai = service("ai")
    assert "AI_ENVIRONMENT: production" in ai          # not overridable from the env file (environment wins)
    assert "AI_AUTH_PUBLIC_KEY_FILE: /run/imedora/keys/backend_context_public.pem" in ai
    assert "source: ./deploy/ai/keys/backend_context_public.pem" in ai
    assert "required: false" in ai                      # missing file -> mock defaults -> refused in production


def test_dockerfile_is_production_non_root_single_worker_and_keyless():
    assert "AI_ENVIRONMENT=production" in DOCKERFILE
    assert re.search(r"^USER 10001$", DOCKERFILE, flags=re.M)
    assert 'CMD ["python", "-m", "ai.service"]' in DOCKERFILE
    copies = [line for line in DOCKERFILE.splitlines() if line.startswith("COPY")]
    # Deployment Preparation: the requirement files and the lock, then the code (pins live in ai/constraints.txt)
    assert copies == ["COPY ai/requirements.txt ai/requirements-providers.txt ai/requirements-embeddings.txt "
                      "ai/constraints.txt /app/ai/", "COPY ai /app/ai"]
    assert ".env" not in "\n".join(copies) and ".pem" not in DOCKERFILE  # no key file is ever baked in
    instructions = "\n".join(line for line in DOCKERFILE.splitlines() if not line.lstrip().startswith("#"))
    assert "-c /app/ai/constraints.txt" in instructions and "requirements-dev" not in instructions
    assert re.search(r"^anthropic==[\d.]+$", CONSTRAINTS, flags=re.M)  # provider SDKs pinned
    assert re.search(r"^openai==[\d.]+$", CONSTRAINTS, flags=re.M)


def test_dockerignore_keeps_secrets_and_tests_out_of_the_image():
    for pattern in (".env", "**/.env", "**/*.pem", "**/*.key", "secrets/", ".venv/", "ai/tests/", ".git/"):
        assert pattern in DOCKERIGNORE, pattern


def test_an_empty_base_url_from_compose_means_not_set(monkeypatch):
    made = {}

    class FakeSDK:
        def __init__(self, **kw):
            made.update(kw)

    fake_openai = type(sys)("openai")
    setattr(fake_openai, "OpenAI", FakeSDK)
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    for empty in ("", "   "):
        build_llm_service(AISettings(_env_file=None,  # pyright: ignore[reportCallIssue]  (pydantic-settings init option)
                                     llm_provider="openai", llm_model="m", llm_api_key="k",
                                     llm_base_url=empty))
        assert made["base_url"] is None
    build_llm_service(AISettings(_env_file=None,  # pyright: ignore[reportCallIssue]  (pydantic-settings init option)
                                 llm_provider="openai", llm_model="m", llm_api_key="k",
                                 llm_base_url="https://example.test/v1"))
    assert made["base_url"] == "https://example.test/v1"



# ---- deployment readiness (integration): secrets, migrations, health, shutdown, storage --------------------
BACKEND_DOCKERFILE = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")


def test_secrets_are_files_from_a_git_ignored_directory():
    top = COMPOSE.split("\nsecrets:\n", 1)[1].split("\nnetworks:", 1)[0]
    assert re.findall(r"file: (\S+)", top) == ["./deploy/secrets/postgres_password", "./deploy/secrets/database_url",
                                               "./deploy/secrets/jwt_secret_key"]
    for name in ("postgres_password", "database_url", "jwt_secret_key"):
        assert _git_ignored(f"deploy/secrets/{name}"), name
    assert "deploy/" in DOCKERIGNORE                                  # never in a build context either
    assert "POSTGRES_PASSWORD_FILE: /run/secrets/postgres_password" in service("database")
    assert not re.search(r"POSTGRES_PASSWORD\s*:", service("database"))
    assert set(re.findall(r"^\s+- (\w+)$", service("backend").split("secrets:", 1)[1].split("depends_on:", 1)[0],
                          flags=re.M)) == {"jwt_secret_key", "database_url"}
    assert "secrets:" not in service("ai")                             # the AI gets no database or JWT secret


def test_the_database_port_is_not_published_and_it_reports_health():
    db = service("database")
    assert "ports:" not in db and "pg_isready" in db


def test_migrations_run_before_the_api_starts():
    backend, migrate = service("backend"), service("migrate")
    assert "target: migrate" in migrate and "alembic upgrade head" in migrate
    assert re.search(r"migrate:\n\s+condition: service_completed_successfully", backend)
    assert re.search(r"database:\n\s+condition: service_healthy", backend)
    assert re.search(r"database:\n\s+condition: service_healthy", migrate)


def test_attachments_are_persistent_and_containers_are_hardened():
    backend = service("backend")
    assert "STORAGE_DIR: /data/attachments" in backend and "- attachments:/data/attachments" in backend
    for name in ("backend", "ai", "migrate"):
        block = service(name)
        assert re.search(r"^\s+read_only: true$", block, flags=re.M), name
        assert "cap_drop:" in block and "no-new-privileges:true" in block, name


def test_shutdown_and_timeouts_are_aligned():
    backend, ai = service("backend"), service("ai")
    assert "stop_grace_period: 40s" in backend and "--timeout-graceful-shutdown\", \"35\"" in BACKEND_DOCKERFILE
    assert "stop_grace_period: 40s" in ai                      # the AI service's own graceful shutdown is 30 s
    backend_wait = int(re.search(r'AI_SERVICE_TIMEOUT_SECONDS: "(\d+)"', backend).group(1))
    agent = int(re.search(r'AI_HTTP_AGENT_TIMEOUT_SECONDS: "(\d+)"', ai).group(1))
    request = int(re.search(r'AI_HTTP_REQUEST_TIMEOUT_SECONDS: "(\d+)"', ai).group(1))
    assert agent < request < backend_wait                      # the AI never works on after the backend gave up


def test_backend_image_is_non_root_single_worker_keyless_and_without_test_tools():
    assert re.search(r"^USER 10002$", BACKEND_DOCKERFILE, flags=re.M)
    assert '"--workers", "1"' in BACKEND_DOCKERFILE            # Decision 7 ledger is per process
    copies = [line for line in BACKEND_DOCKERFILE.splitlines() if line.startswith("COPY")]
    assert copies == ["COPY backend/requirements.txt /tmp/requirements.txt", "COPY alembic.ini /app/alembic.ini",
                      "COPY database/migrations /app/database/migrations", "COPY backend/app /app/app"]
    assert ".env" not in "\n".join(copies) and ".pem" not in BACKEND_DOCKERFILE
    assert "grep -v" in BACKEND_DOCKERFILE and "pytest" in BACKEND_DOCKERFILE   # pytest filtered out
    assert "HEALTHCHECK" in BACKEND_DOCKERFILE and "/health" in BACKEND_DOCKERFILE


def test_the_ai_model_cache_is_mounted_read_only_and_never_downloaded():
    ai = service("ai")
    assert "target: /models" in ai and "source: ./deploy/ai/models" in ai
    assert re.search(r"target: /app/ai/data/processed\n\s+read_only: true", ai)
    for env in ("HF_HOME=/models", "HF_HUB_OFFLINE=1", "TRANSFORMERS_OFFLINE=1"):
        assert env in DOCKERFILE, env
    # exact embedding-stack versions (the index was built with them), installed by the Dockerfile with the lock
    for text in (EMBEDDING_REQUIREMENTS, CONSTRAINTS):
        assert re.search(r"^sentence-transformers==[\d.]+$", text, flags=re.M)
        assert re.search(r"^torch==[\d.]+$", text, flags=re.M)
    assert "-r /app/ai/requirements-embeddings.txt" in DOCKERFILE
    assert _git_ignored("deploy/ai/models/hub/version.txt")
    index = service("ai-index")
    assert "network_mode: none" in index and 'profiles: ["tools"]' in index


def test_request_logs_carry_no_query_values():
    """Access-log privacy: the backend container logs requests through its middleware (route templates, no query
    values) instead of uvicorn's access log; both services keep httpx (full URLs at INFO) quiet."""
    assert '"--no-access-log"' in BACKEND_DOCKERFILE
    from ai.service.__main__ import configure_logging
    import logging
    configure_logging()
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING, name
