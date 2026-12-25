"""The ONE place that turns settings (LLM_PROVIDER, LLM_MODEL, LLM_API_KEY) into an LLMService."""
from functools import lru_cache
from typing import Optional

from ai.config import AISettings, get_settings
from ai.services.llm.base import LLMService


LOCAL_TEMPERATURE = 0.2  # factual answers from given data


def build_llm_service(settings: Optional[AISettings] = None) -> LLMService:
    s = settings or get_settings()
    from ai.runtime.guard import check_factory_settings
    check_factory_settings(s, "LLM_PROVIDER")  # AI-11.1: production refuses mocks and stale or forged settings
    if s.llm_provider == "mock":
        from ai.services.llm.mock_llm import MockLLMService
        return MockLLMService()
    if s.llm_provider == "anthropic":
        from ai.services.llm.anthropic_llm import AnthropicLLMService
        return AnthropicLLMService(s.llm_model, s.llm_api_key_value(), s.llm_max_tokens, s.llm_timeout_seconds)
    if s.llm_provider == "openai":
        from ai.services.llm.openai_llm import OpenAILLMService
        # AI-11.2: an empty LLM_BASE_URL (e.g. `LLM_BASE_URL=` left blank in deploy/ai/.env) means "not set".
        base_url = (s.llm_base_url or "").strip() or None
        # The answer length (the context budget's reservation) is enforced on both paths: `max_tokens` for
        # OpenAI-compatible servers, `max_completion_tokens` for the hosted OpenAI API (it refuses `max_tokens`).
        return OpenAILLMService(s.llm_model, s.llm_api_key_value(), s.llm_timeout_seconds, base_url=base_url,
                                max_tokens=s.llm_max_tokens,
                                temperature=LOCAL_TEMPERATURE if s.llm_temperature is None and base_url else s.llm_temperature,
                                token_limit_field="max_tokens" if base_url else "max_completion_tokens")
    raise ValueError(f"Unknown llm_provider: {s.llm_provider!r}")


@lru_cache
def get_llm_service() -> LLMService:
    return build_llm_service()
