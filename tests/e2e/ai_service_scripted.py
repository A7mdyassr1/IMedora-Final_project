"""AI service for the local end-to-end smoke test (started by tests/e2e/run_e2e_smoke.ps1; repo .venv).

The REAL HTTP service (`ai.service`, one worker, guarded startup, Ed25519 context verification, replay guard)
and the REAL `BackendDataProvider` (DATA_PROVIDER=backend), so the Decision 7 callback goes to the running
backend with the data token. Only the model is local: the mock model, SCRIPTED so that it plans exactly one
`get_device` call for the device named in the smoke question and then answers with a fixed marker. No network
call leaves the machine; no model provider is configured.

Refuses to start unless AI_ENVIRONMENT=development and LLM_PROVIDER=mock (the production guard refuses mocks
anyway). Sequential use only: the planner alternates "plan" / "no more tools" per question.
"""
import json
import os
import re
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

MARKER = "E2E-SMOKE"
QUESTION = re.compile(MARKER + r" device ([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
NO_MORE_TOOLS = json.dumps({"tool_calls": []})


def build_handler():
    planned = set()
    lock = threading.Lock()

    def handler(prompt: str, system):
        match = QUESTION.search(prompt or "")
        if "Decide which tools" in (prompt or ""):
            if not match:
                return NO_MORE_TOOLS
            with lock:
                if match.group(1) in planned:
                    planned.discard(match.group(1))
                    return NO_MORE_TOOLS
                planned.add(match.group(1))
            return json.dumps({"tool_calls": [{"tool": "get_device", "arguments": {"device_id": match.group(1)}}]})
        return f"{MARKER} answer: the device record was looked up for this question."

    return handler


def main() -> None:
    if os.environ.get("AI_ENVIRONMENT") != "development" or os.environ.get("LLM_PROVIDER") != "mock":
        sys.exit("refusing: the scripted smoke model runs only with AI_ENVIRONMENT=development and LLM_PROVIDER=mock")
    import ai.services.llm.factory as factory
    from ai.services.llm.mock_llm import MockLLMService

    llm = MockLLMService(handler=build_handler())
    factory.get_llm_service = lambda: llm  # the startup, agent and handler import it from the module at call time
    from ai.service.__main__ import main as serve

    serve()


if __name__ == "__main__":
    main()
