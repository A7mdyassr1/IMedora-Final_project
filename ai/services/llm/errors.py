"""LLM errors. Messages never contain API keys or prompt text.

Every LLMError carries a `cause` (Security & Reliability Finalization): a short, fixed code for logs and diagnostics
- never shown to the client, who always gets a generic message. See ai/services/llm/common.py for the provider
mapping (classify_provider_exception)."""

from typing import Optional

# Failure causes (fixed strings: safe to log, no provider text)
CAUSE_UNKNOWN = "unknown"
CAUSE_MODEL_NOT_FOUND = "model_not_found"      # HTTP 404 from the provider / server (unknown model name)
CAUSE_UNREACHABLE = "unreachable"              # the connection could not be made
CAUSE_TIMEOUT = "timeout"                      # the provider did not answer within the call's timeout (or HTTP 408)
CAUSE_RATE_LIMITED = "rate_limited"            # HTTP 429
CAUSE_AUTH_OR_CONFIG = "auth_or_config"        # HTTP 401 / 403, or the provider is not configured
CAUSE_REFUSED = "refused"                      # the provider refused or filtered the answer
CAUSE_TRUNCATED = "truncated"                  # the answer stopped at the output-token limit
CAUSE_BAD_REQUEST = "bad_request"              # HTTP 400 / 422 (e.g. a prompt over the server's context)
CAUSE_SERVER_ERROR = "server_error"            # HTTP 5xx
CAUSE_EMPTY_ANSWER = "empty_answer"
CAUSE_INVALID_OUTPUT = "invalid_output"        # not the JSON shape that was asked for
CAUSE_DEADLINE = "deadline"                    # the request's deadline passed or it was cancelled
CAUSE_PROMPT_BUDGET = "prompt_budget"          # the prompt would not fit the context window (never sent)


class LLMError(Exception):
    """The language model could not produce an answer (network, auth, quota, empty reply...)."""
    cause = CAUSE_UNKNOWN

    def __init__(self, message: str = "", cause: Optional[str] = None):
        super().__init__(message)
        if cause is not None:
            self.cause = cause


class LLMNotConfiguredError(LLMError):
    """The chosen provider is missing something needed (model name, SDK, API key)."""
    cause = CAUSE_AUTH_OR_CONFIG


class LLMOutputError(LLMError):
    """The model answered, but not in the JSON shape that was asked for."""
    cause = CAUSE_INVALID_OUTPUT


class LLMTruncatedError(LLMError):
    """AI-12 Phase 2: the provider reported that the answer stopped at the output token limit (OpenAI-compatible
    finish_reason "length", Anthropic stop_reason "max_tokens"). The text is INCOMPLETE: never use it as a complete
    answer or a complete JSON plan. `partial_text` is what was generated (for an explicitly labelled partial reply)."""
    cause = CAUSE_TRUNCATED

    def __init__(self, message: str, partial_text: str = ""):
        super().__init__(message)
        self.partial_text = partial_text
