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


def service(name: str) -> str:
    """The text of one top-level service block in docker-compose.yml (comments removed)."""
    match = re.search(rf"^  {name}:\n(.*?)(?=^  \S|^\S)", COMPOSE, flags=re.M | re.S)
    assert match, name
    return "\n".join(line.split("#")[0].rstrip() for line in match.group(1).splitlines())


UNCOMMENTED = "\n".join(line.split("#")[0] for line in COMPOSE.splitlines())


def test_the_root_env_is_never_passed_and_only_ai_has_a_dedicated_env_file():
    assert UNCOMMENTED.count("env_file") == 1 and "env_file" in service("ai")
    assert "- path: ./deploy/ai/.env" in service("ai")
    assert not re.search(r"env_file:\s*\n\s*-\s*(path:\s*)?\.?/?\.env\b", UNCOMMENTED)


def test_no_ai_value_is_interpolated_from_the_root_env():
    # Compose interpolates ${...} from the shell and the ROOT .env: no AI setting may come from there.
    for name in re.findall(r"\$\{([A-Z_]+)", UNCOMMENTED):
        assert name == "DATABASE_URL", name
    assert "${" not in service("ai")


def test_ai_credentials_reach_only_the_ai_container():
    for other in ("frontend", "backend", "database"):
        assert not re.search(r"LLM_|EMBEDDING_|AI_AUTH_|env_file", service(other)), other
    assert "environment" not in service("frontend")


def test_backend_has_an_explicit_allowlist():
    backend = service("backend")
    block = backend.split("environment:", 1)[1].split("depends_on:", 1)[0]
    names = re.findall(r"^\s+([A-Z_]+):", block, flags=re.M)
    assert names == ["DATABASE_URL", "AI_SERVICE_URL", "AI_CONTEXT_PRIVATE_KEY_FILE"]
    assert "DATABASE_URL: ${DATABASE_URL:-}" in backend and "AI_SERVICE_URL: http://ai:8100" in backend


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
    assert copies == ["COPY ai/requirements.txt /app/ai/requirements.txt", "COPY ai /app/ai"]
    assert ".env" not in "\n".join(copies) and ".pem" not in DOCKERFILE  # no key file is ever baked in
    assert re.search(r"anthropic==[\d.]+ openai==[\d.]+", DOCKERFILE)  # provider SDKs pinned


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
