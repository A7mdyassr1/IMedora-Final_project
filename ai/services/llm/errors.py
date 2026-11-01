"""LLM errors. Messages never contain API keys or prompt text."""


class LLMError(Exception):
    """The language model could not produce an answer (network, auth, quota, empty reply...)."""


class LLMNotConfiguredError(LLMError):
    """The chosen provider is missing something needed (model name, SDK, API key)."""


class LLMOutputError(LLMError):
    """The model answered, but not in the JSON shape that was asked for."""
