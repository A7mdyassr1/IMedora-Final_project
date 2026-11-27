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

Build it with ai.runtime.startup.build_guarded_request_handler() (or run the HTTP service, ai/service/).
In production the handler accepts only the verifier built from configuration (AI-11.2 review M-2).
"""
import re
from typing import Any, List, Mapping, Optional

from ai.agents.base import AgentRequest
from ai.agents.orchestrator import OrchestrationResult, Orchestrator
from ai.models.agent import ExecutionStatus
from ai.models.chat import ChatMessage, ChatRole
from ai.security.audit import log_security_event
from ai.security.errors import AuthErrorCode, AuthorizationError
from ai.security.verification import ContextVerifier

ALLOWED_FIELDS = frozenset({"question", "device_id", "history", "agent"})
_FIELD_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,39}")  # a plain identifier; anything else is never echoed
MAX_HISTORY_MESSAGES = 50


def require_production_verifier(verifier: Any) -> None:
    """AI-11.2 (review M-2): with AI_ENVIRONMENT=production only the verifier built from AI_AUTH_* configuration
    by ai.runtime.trust.build_trusted_verifier() is accepted - AI-9 Ed25519 under the configured keys, canonical
    form, single use. An injected verifier (a test issuer's, a lenient one, a bare AI-9 verifier without replay
    protection, a wrapper or subclass) is refused, whichever entry point builds the handler. No effect elsewhere."""
    from ai.runtime.guard import GuardViolation, is_production
    if not is_production():
        return
    from ai.runtime.errors import ProductionGuardError
    from ai.runtime.trust import is_configured_verifier
    if not is_configured_verifier(verifier):
        raise ProductionGuardError([GuardViolation(
            "UNTRUSTED_VERIFIER", "verifier",
            "Production accepts only the verifier built from AI_AUTH_* settings (build_trusted_verifier); "
            "an injected verifier is refused.")])


class AIRequestHandler:
    def __init__(self, verifier: ContextVerifier, orchestrator: Orchestrator):
        require_production_verifier(verifier)
        self._verifier, self._orchestrator = verifier, orchestrator

    def handle(self, payload: Any, auth_token: Optional[str], data_token: Optional[str] = None) -> OrchestrationResult:
        """`data_token`: Decision 7's read-only data token from its own header (ai/service/app.py), or None. It is
        bound to the VERIFIED context's correlation id (the backend refuses any other) and used only by the data
        provider for this one request. An unusable token is dropped: data tools then report unavailable."""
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
        credential = None
        if data_token is not None:
            from ai.services.data.backend_provider import DataCredential
            try:
                credential = DataCredential(data_token, trusted.correlation_id)
            except ValueError:
                log_security_event("data_token_rejected", outcome="deny", correlation_id=trusted.correlation_id,
                                   user_id=trusted.context.user_id, detail="unusable data token dropped")
        request = AgentRequest(question=payload["question"], context=trusted, device_id=payload.get("device_id"),
                               history=tuple(history), agent=payload.get("agent"), data_credential=credential)
        return self._orchestrator.handle(request)

    @staticmethod
    def _check_payload(payload: Any) -> Optional[str]:
        if not isinstance(payload, Mapping):
            return "The request must be a JSON object."
        unexpected = [k for k in payload if k not in ALLOWED_FIELDS]
        if unexpected:
            # AI-11.2: only well-formed field NAMES are repeated (to the client and the security log); anything else
            # a client chose (newlines, '=', forged log text...) is counted, never echoed.
            named = sorted(k for k in unexpected if isinstance(k, str) and _FIELD_NAME.fullmatch(k))
            others = len(unexpected) - len(named)
            listed = ", ".join(named[:5]) + (f" (+{len(named) - 5} more)" if len(named) > 5 else "")
            parts = [listed] if named else []
            if others:
                parts.append(f"{others} field(s) with an invalid name")
            return f"Unsupported request field(s): {'; '.join(parts)}. Access scope comes only from the sign-in."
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
                          timeout_seconds: float = 120.0, agent_workers: int = 4) -> AIRequestHandler:
    """Wiring: the configured verifier (fails closed if no backend key), LLM and data provider.

    Without a verifier, the one ai.runtime.trust.build_trusted_verifier() builds from AI_AUTH_* settings - AI-9
    checks under the current + previous keys, canonical form and single-use (replay) protection - never the bare
    AI-9 verifier. In production an injected verifier is refused before anything else is built (review M-2).
    Services should use ai.runtime.startup.build_guarded_request_handler(), which also runs the production guard."""
    from ai.agents.catalog import build_agent_registry
    from ai.tools.registry import build_registry

    if verifier is None:
        from ai.runtime.trust import build_trusted_verifier
        verifier, _ = build_trusted_verifier()
    require_production_verifier(verifier)
    if llm is None:
        from ai.services.llm.factory import get_llm_service
        llm = get_llm_service()
    if provider is None:
        from ai.services.data.factory import get_data_provider
        provider = get_data_provider()
    orchestrator = Orchestrator(build_agent_registry(), build_registry(provider), llm, timeout_seconds=timeout_seconds,
                                max_workers=agent_workers)
    return AIRequestHandler(verifier, orchestrator)
