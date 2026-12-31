"""Keeps the local Ollama model in memory (docker-compose.local.yml, service `ai-model`).

Sends Ollama's load request (/api/generate without a prompt: nothing is generated) and repeats it before the model
would be unloaded. /tmp/model-loaded exists while the last attempt succeeded; the container's health check reads it.
Standard library only. It calls a model server on this computer and nothing else, and never sends LLM_API_KEY.
"""
import json
import os
import signal
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

LOADED = Path("/tmp/model-loaded")
LOCAL_HOSTS = {"host.docker.internal", "localhost", "127.0.0.1", "ollama"}
KEEP_ALIVE = "10m"
RENEW_SECONDS = 240     # below KEEP_ALIVE: one failed renewal does not unload the model
RETRY_SECONDS = 10
LOAD_TIMEOUT_SECONDS = 180


def load_url(base_url: str) -> str:
    """http://host:11434/v1 -> http://host:11434/api/generate. ValueError for anything but a local server."""
    parts = urlsplit(base_url.strip())
    if parts.scheme != "http" or parts.hostname not in LOCAL_HOSTS or parts.username or parts.password:
        raise ValueError("LLM_BASE_URL must be the plain http address of a model server on this computer.")
    return f"http://{parts.netloc}/api/generate"


def load(url: str, model: str) -> None:
    body = json.dumps({"model": model, "keep_alive": KEEP_ALIVE, "stream": False}).encode()
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=LOAD_TIMEOUT_SECONDS) as response:
        if json.load(response).get("done") is not True:
            raise ValueError("unexpected answer")


def attempt(url: str, model: str, marker: Path = LOADED) -> bool:
    started = time.monotonic()
    try:
        load(url, model)
    except (OSError, ValueError) as exc:    # URLError, timeouts and invalid JSON are among them
        marker.unlink(missing_ok=True)
        print(f"model not loaded: {type(exc).__name__}: {exc}. Is Ollama running and reachable?", flush=True)
        return False
    if not marker.exists():
        print(f"model loaded in {time.monotonic() - started:.0f} s", flush=True)
    marker.touch()
    return True


def main() -> int:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    LOADED.unlink(missing_ok=True)
    model = os.environ.get("LLM_MODEL", "").strip()
    try:
        url = load_url(os.environ.get("LLM_BASE_URL", ""))
    except ValueError as exc:
        print(f"configuration refused: {exc}", file=sys.stderr)
        return 2
    if not model:
        print("configuration refused: LLM_MODEL is not set.", file=sys.stderr)
        return 2
    while True:
        time.sleep(RENEW_SECONDS if attempt(url, model) else RETRY_SECONDS)


if __name__ == "__main__":
    sys.exit(main())
