"""LLM errors. Messages never contain API keys or prompt text."""


class LLMError(Exception):
    """The language model could not produce an answer (network, auth, quota, empty reply...)."""


class LLMNotConfiguredError(LLMError):
    """The chosen provider is missing something needed (model name, SDK, API key)."""


class LLMOutputError(LLMError):
    """The model answered, but not in the JSON shape that was asked for."""


class LLMTruncatedError(LLMError):
    """AI-12 Phase 2: the provider reported that the answer stopped at the output token limit (OpenAI-compatible
    finish_reason "length", Anthropic stop_reason "max_tokens"). The text is INCOMPLETE: never use it as a complete
    answer or a complete JSON plan. `partial_text` is what was generated (for an explicitly labelled partial reply)."""

    def __init__(self, message: str, partial_text: str = ""):
        super().__init__(message)
        self.partial_text = partial_text
