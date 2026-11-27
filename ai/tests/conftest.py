"""Test-suite isolation (Phase AI-11.1).

- AI_ENVIRONMENT defaults to "test" (an explicitly exported value is kept): no env file is read, so the
  suite never depends on the working directory, the root .env or ai/.env.
- Provider settings exported in the developer's shell (LLM_*, DATA_PROVIDER, EMBEDDING_*...), AI_ENV_FILE,
  AI_AUTH_* and AI_HTTP_* are removed for the test process, so no real credential can reach a test. The opt-in
  real-model run (IMEDORA_REAL_MODEL_TEST=1) keeps them: it needs
      AI_ENV_FILE=<absolute path to ai/.env>   (or the settings exported)
- Settings and the services built from them are re-read for every test, so a test that changes the
  environment (monkeypatch.setenv) is never served a value cached by an earlier test.

Tests that need another environment (e.g. the production guard tests) set it with monkeypatch.
"""
import os

import pytest

from ai.config import AI_SETTING_NAMES
from ai.runtime.environment import ENV_FILE_VARIABLE, ENVIRONMENT_VARIABLE

REAL_MODEL_RUN = os.environ.get("IMEDORA_REAL_MODEL_TEST") == "1"

os.environ.setdefault(ENVIRONMENT_VARIABLE, "test")
if not REAL_MODEL_RUN:
    for _name in list(os.environ):
        _upper = _name.upper()
        # AI-11.2: verifier (AI_AUTH_*) and HTTP (AI_HTTP_*) settings from the shell never reach tests either.
        if (_upper in AI_SETTING_NAMES or _upper == ENV_FILE_VARIABLE
                or _upper.startswith("AI_AUTH_") or _upper.startswith("AI_HTTP_")):
            del os.environ[_name]


@pytest.fixture(autouse=True)
def _fresh_settings():
    from ai.runtime.startup import clear_runtime_caches
    clear_runtime_caches()
    yield
    clear_runtime_caches()
