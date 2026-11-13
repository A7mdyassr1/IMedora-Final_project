"""
Backend integration boundary (Phase AI-9): the ONE entry point the backend calls.

    handler.handle(payload, auth_token)

- `auth_token`: the signed context token (ai/security/verification.py). The backend
  sends it on its own channel (e.g. a request header it sets after authenticating the
  user) - never inside the user's message.
- `payload`: only what the user asked - question, device_id, history, agent.
  Any other field is rejected: scope fields such as hospital_id or organization_id
  can only come from the signed context, so a client cannot even attempt to set them.

Returns an OrchestrationResult; `.public_dict()` is what may be forwarded to the client.
The AI service is meant to be reachable only from the backend (internal network).
"""
from typing import Any, List, Mapping, Optional

from ai.agents.base import AgentRequest
from ai.agents.orchestrator import OrchestrationResult, Orchestrator
from ai.models.agent import ExecutionStatus
from ai.models.chat import ChatMessage, ChatRole
from ai.security.audit import log_security_event
from ai.security.errors import AuthErrorCode, AuthorizationError
from ai.security.verification import ContextVerifier

ALLOWED_FIELDS = frozenset({"question", "device_id", "history", "agent"})
MAX_HISTORY_MESSAGES = 50


class AIRequestHandler:
    def __init__(self, verifier: ContextVerifier, orchestrator: Orchestrator):
        self._verifier, self._orchestrator = verifier, orchestrator

    def handle(self, payload: Any, auth_token: Optional[str]) -> OrchestrationResult:
        try:
            trusted = self._verifier.verify(auth_token)
        except AuthorizationError as exc:
            log_security_event("context_verification", outcome="deny", code=exc.code.value, detail=exc.detail)
            return OrchestrationResult(status=ExecutionStatus.DENIED, error_code=exc.code.value,
                                       error_message=exc.public_message)
        problem = self._check_payload(payload)
        if problem:
            log_security_event("request_rejected", outcome="deny", code=AuthErrorCode.INVALID_TOOL_ARGUMENTS.value,
                               correlation_id=trusted.correlation_id, user_id=trusted.context.user_id, detail=problem)
            return OrchestrationResult(correlation_id=trusted.correlation_id, status=ExecutionStatus.INVALID_INPUT,
                                       error_code=AuthErrorCode.INVALID_TOOL_ARGUMENTS.value, error_message=problem)
        history: List[ChatMessage] = [ChatMessage(role=ChatRole(m["role"]), content=m["content"])
                                      for m in payload.get("history") or []]
        request = AgentRequest(question=payload["question"], context=trusted, device_id=payload.get("device_id"),
                               history=tuple(history), agent=payload.get("agent"))
        return self._orchestrator.handle(request)

    @staticmethod
    def _check_payload(payload: Any) -> Optional[str]:
        if not isinstance(payload, Mapping):
            return "The request must be a JSON object."
        extra = sorted(str(k)[:40] for k in payload if k not in ALLOWED_FIELDS)
        if extra:
            return f"Unsupported request field(s): {', '.join(extra[:5])}. Access scope comes only from the sign-in."
        if not isinstance(payload.get("question"), str):
            return "question is required and must be text."
        for key in ("device_id", "agent"):
            if payload.get(key) is not None and not isinstance(payload[key], str):
                return f"{key} must be text."
        history = payload.get("history") or []
        if not isinstance(history, list) or len(history) > MAX_HISTORY_MESSAGES:
            return f"history must be a list of at most {MAX_HISTORY_MESSAGES} messages."
        for m in history:
            if (not isinstance(m, Mapping) or m.get("role") not in ("user", "assistant")
                    or not isinstance(m.get("content"), str) or set(m) - {"role", "content"}):
                return "Each history message needs a role (user or assistant) and text content only."
        return None


def build_request_handler(verifier: Optional[ContextVerifier] = None, llm: Any = None, provider: Any = None,
                          timeout_seconds: float = 120.0) -> AIRequestHandler:
    """Production wiring: the configured verifier (fails closed if no backend key), LLM and data provider."""
    from ai.agents.catalog import build_agent_registry
    from ai.tools.registry import build_registry

    if verifier is None:
        from ai.security.settings import build_verifier
        verifier = build_verifier()
    if llm is None:
        from ai.services.llm.factory import get_llm_service
        llm = get_llm_service()
    if provider is None:
        from ai.services.data.factory import get_data_provider
        provider = get_data_provider()
    orchestrator = Orchestrator(build_agent_registry(), build_registry(provider), llm, timeout_seconds=timeout_seconds)
    return AIRequestHandler(verifier, orchestrator)
