"""Checks of the Compose files for a local run (no Docker, no database), and of deploy/local/keep_model_loaded.py."""
import http.server
import importlib.util
import json
import re
import threading
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")  # PyYAML comes with uvicorn[standard]

ROOT = Path(__file__).resolve().parents[2]
FILES = ("docker-compose.yml", "docker-compose.local.yml", "docker-compose.ai-data.yml")
BASE, LOCAL, AI_DATA = (yaml.safe_load((ROOT / f).read_text(encoding="utf-8")) for f in FILES)
FULL = {**{f"base-{k}": v for k, v in BASE["services"].items()}, "local-ai-model": LOCAL["services"]["ai-model"]}


def _megabytes(value: str) -> int:
    assert re.fullmatch(r"\d+m", value), value
    return int(value[:-1])


def test_every_published_port_is_bound_to_this_computer():
    ports = [str(p) for doc in (BASE, LOCAL, AI_DATA) for s in doc["services"].values() for p in s.get("ports", [])]
    assert sorted(ports) == ["127.0.0.1:13000:3000", "127.0.0.1:18000:8000"]


def test_project_name_database_version_and_volumes_are_fixed():
    assert BASE["name"] == "imedora" and "name" not in LOCAL and "name" not in AI_DATA
    assert BASE["services"]["database"]["image"] == "postgres:17"
    assert set(BASE["volumes"]) == {"db_data", "attachments", "avatars", "ai_index"}
    assert "db_data:/var/lib/postgresql/data" in BASE["services"]["database"]["volumes"]


@pytest.mark.parametrize("name", FULL)
def test_every_container_has_limits_and_log_rotation(name):
    service = FULL[name]
    assert _megabytes(service["mem_limit"]) > 0 and service["cpus"] > 0 and service["pids_limit"] > 0
    assert service["logging"] == {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}


def test_the_running_services_fit_the_6_gb_docker_machine():
    running = ("base-database", "base-migrate", "base-backend", "base-ai", "base-frontend", "local-ai-model")
    assert sum(_megabytes(FULL[n]["mem_limit"]) for n in running) <= 4096


def test_health_checks_cover_the_database_and_the_web_app_waits():
    services = BASE["services"]
    assert "/health/db" in services["backend"]["healthcheck"]["test"][-1]
    assert "/health/ready" in services["ai"]["healthcheck"]["test"][-1]
    assert services["frontend"]["depends_on"] == {"backend": {"condition": "service_healthy"}}
    assert services["ai-index"]["healthcheck"] == {"disable": True}


@pytest.mark.parametrize("name", ["backend", "ai"])
def test_health_check_commands_are_valid_python(name):
    command = BASE["services"][name]["healthcheck"]["test"]
    assert command[:3] == ["CMD", "python", "-c"]
    compile(command[3], name, "exec")


def test_the_index_is_built_by_the_image_that_reads_it():
    ai, index, model = BASE["services"]["ai"], BASE["services"]["ai-index"], LOCAL["services"]["ai-model"]
    assert ai["image"] == index["image"] == model["image"] == "imedora-ai:local"
    for borrowed in (index, model):
        assert "build" not in borrowed and borrowed["pull_policy"] == "never"


def test_only_the_opt_in_file_turns_on_hospital_data():
    assert BASE["services"]["backend"]["environment"]["AI_DATA_CALLBACKS_ENABLED"] == "false"
    assert "backend" not in LOCAL["services"]
    assert AI_DATA == {"services": {"backend": {"environment": {"AI_DATA_CALLBACKS_ENABLED": "true"}}}}


def test_the_local_file_starts_the_assistant_after_the_model_and_holds_no_secret():
    ai, model = LOCAL["services"]["ai"], LOCAL["services"]["ai-model"]
    assert ai["depends_on"] == {"ai-model": {"condition": "service_healthy"}}
    assert ai["extra_hosts"] == model["extra_hosts"] == ["host.docker.internal:host-gateway"]
    assert model["networks"] == ["ai_internal"] and "secrets" not in model and "ports" not in model
    assert model["read_only"] is True and model["cap_drop"] == ["ALL"]
    assert model["security_opt"] == ["no-new-privileges:true"]


@pytest.mark.parametrize("name", FILES)
def test_no_file_takes_a_value_from_the_root_env(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "${" not in "\n".join(line.split("#")[0] for line in text.splitlines())


# ---- deploy/local/keep_model_loaded.py --------------------------------------------------------------------
@pytest.fixture(scope="module")
def keeper():
    spec = importlib.util.spec_from_file_location("keep_model_loaded", ROOT / "deploy/local/keep_model_loaded.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def model_server():
    """A stand-in for Ollama on a free port of this computer; it records requests and answers what the test sets."""
    seen, answer = [], {"status": 200, "body": b'{"done": true, "done_reason": "load"}'}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(answer["status"])
            self.end_headers()
            self.wfile.write(answer["body"])

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", seen, answer
    server.shutdown()
    server.server_close()


def test_it_loads_the_model_without_a_prompt_or_the_api_key(keeper, model_server, tmp_path, monkeypatch):
    base_url, seen, _ = model_server
    monkeypatch.setenv("LLM_API_KEY", "must-not-be-sent")
    marker = tmp_path / "loaded"
    assert keeper.attempt(keeper.load_url(base_url), "qwen", marker) is True and marker.exists()
    (path, headers, body), = seen
    assert path == "/api/generate" and json.loads(body) == {"model": "qwen", "keep_alive": "10m", "stream": False}
    assert "must-not-be-sent" not in f"{headers}{body}"


@pytest.mark.parametrize("status, body", [(404, b'{"error": "model not found"}'), (200, b"not json"),
                                          (200, b'{"done": false}'), (500, b"")])
def test_a_failed_load_removes_the_marker(keeper, model_server, tmp_path, status, body):
    base_url, _, answer = model_server
    answer.update(status=status, body=body)
    marker = tmp_path / "loaded"
    marker.touch()
    assert keeper.attempt(keeper.load_url(base_url), "qwen", marker) is False and not marker.exists()


@pytest.mark.parametrize("url", ["", "https://api.openai.com/v1", "http://example.com/v1", "http://192.168.1.5:11434/v1",
                                 "http://user:secret@localhost:11434/v1", "file:///etc/passwd"])
def test_it_refuses_anything_but_a_local_model_server(keeper, url):
    with pytest.raises(ValueError) as refused:
        keeper.load_url(url)
    assert "secret" not in str(refused.value)


def test_the_configured_address_becomes_the_load_address(keeper):
    assert keeper.load_url("http://host.docker.internal:11434/v1") == "http://host.docker.internal:11434/api/generate"


def test_renewal_is_well_inside_the_keep_alive_and_loading_inside_the_start_period(keeper):
    assert keeper.KEEP_ALIVE == "10m" and 2 * keeper.RENEW_SECONDS < 600
    start = LOCAL["services"]["ai-model"]["healthcheck"]["start_period"]
    assert int(start.rstrip("s")) > keeper.LOAD_TIMEOUT_SECONDS


def test_missing_settings_stop_it_with_an_error(keeper, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(keeper, "LOADED", tmp_path / "loaded")
    monkeypatch.setattr(keeper.signal, "signal", lambda *_: None)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert keeper.main() == 2
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert keeper.main() == 2 and "LLM_MODEL" in capsys.readouterr().err
