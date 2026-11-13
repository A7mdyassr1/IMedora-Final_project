"""
Central authorization engine (Phase AI-9).

Deny by default. Decisions depend only on the verified TrustedAuthContext, the
tool's fixed ToolPolicy and the requested arguments - never on the language
model's reasoning. The LLM may ASK for an operation; only this engine allows it.

Hospital scope resolution for a hospital-level tool (permission P):
  eligible = authorized hospitals whose grant includes P (none -> PERMISSION_DENIED)
  1. the tool's hospital argument is set (an untrusted request, e.g. from the LLM):
       not an authorized hospital          -> HOSPITAL_SCOPE_DENIED
       authorized but P not granted there  -> PERMISSION_DENIED
       otherwise that hospital only
  2. else the context's active hospital (a selection among authorized hospitals; it never widens access)
  3. else, if only one hospital is eligible, that one
  4. else the call would span several hospitals: allowed only if the tool supports it AND the
     organization grants cross_hospital:read; otherwise CROSS_HOSPITAL_ACCESS_DENIED.
A platform role grants nothing at organization or hospital level.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Optional, Tuple

from ai.security.audit import log_security_event
from ai.security.context import TrustedAuthContext
from ai.security.errors import PUBLIC_MESSAGES, AuthErrorCode
from ai.security.permissions import CROSS_HOSPITAL_READ, Scope
from ai.security.tool_policies import ToolPolicy


@dataclass(frozen=True)
class AuthorizationDecision:
    allowed: bool
    code: Optional[AuthErrorCode] = None
    scope: Optional[Scope] = None
    hospital_ids: Tuple[str, ...] = ()
    organization_id: Optional[str] = None
    detail: str = ""  # for the security log only

    @property
    def public_message(self) -> str:
        return PUBLIC_MESSAGES[self.code] if self.code else ""


def _deny(code: AuthErrorCode, detail: str = "", organization_id: Optional[str] = None) -> AuthorizationDecision:
    return AuthorizationDecision(False, code, detail=detail, organization_id=organization_id)


class AuthorizationEngine:
    def __init__(self, clock: Optional[Callable[[], datetime]] = None):
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    # ---- context ----
    def check_context(self, trusted: Any) -> AuthorizationDecision:
        if trusted is None:
            return _deny(AuthErrorCode.AUTH_CONTEXT_MISSING, "no context")
        if not isinstance(trusted, TrustedAuthContext):
            return _deny(AuthErrorCode.AUTH_CONTEXT_INVALID, f"unverified {type(trusted).__name__}")
        if trusted.is_expired(self._clock()):
            return _deny(AuthErrorCode.AUTH_CONTEXT_EXPIRED, "expired")
        c = trusted.context
        if c.user_status != "active" or c.organization_status != "active":
            return _deny(AuthErrorCode.AUTH_CONTEXT_INVALID, "inactive user or organization", c.organization_id)
        return AuthorizationDecision(True, organization_id=c.organization_id)

    # ---- tools ----
    def tool_usable(self, trusted: TrustedAuthContext, policy: Optional[ToolPolicy]) -> bool:
        """Could this context use the tool at all? (Catalogue filtering - no logging, no scope resolution.)"""
        if policy is None or not policy.enforceable or not self.check_context(trusted).allowed:
            return False
        c = trusted.context
        if policy.level == Scope.ORGANIZATION:
            return policy.permission in c.organization_permissions
        if policy.level == Scope.PLATFORM:
            return c.platform_role != "none" and policy.permission in c.platform_permissions
        return bool(c.hospitals_with(policy.permission))

    def authorize_tool(
        self, trusted: Any, tool: str, policy: Optional[ToolPolicy], arguments: Mapping[str, Any],
    ) -> AuthorizationDecision:
        decision = self._decide_tool(trusted, policy, arguments)
        c = trusted.context if isinstance(trusted, TrustedAuthContext) else None
        log_security_event(
            "tool_authorization", outcome="allow" if decision.allowed else "deny",
            code=decision.code.value if decision.code else None, tool=tool,
            correlation_id=c.correlation_id if c else None, user_id=c.user_id if c else None,
            organization_id=c.organization_id if c else None, hospital_ids=decision.hospital_ids,
            detail=decision.detail,
        )
        return decision

    def _decide_tool(self, trusted: Any, policy: Optional[ToolPolicy], arguments: Mapping[str, Any]) -> AuthorizationDecision:
        checked = self.check_context(trusted)
        if not checked.allowed:
            return checked
        c = trusted.context
        org = c.organization_id
        if policy is None or not policy.enforceable:
            return _deny(AuthErrorCode.TOOL_NOT_AUTHORIZED, "no enforceable policy", org)
        if policy.level == Scope.ORGANIZATION:
            if policy.permission not in c.organization_permissions:
                return _deny(AuthErrorCode.PERMISSION_DENIED, f"missing {policy.permission}", org)
            return AuthorizationDecision(True, scope=Scope.ORGANIZATION, organization_id=org)
        if policy.level == Scope.PLATFORM:
            if c.platform_role == "none" or policy.permission not in c.platform_permissions:
                return _deny(AuthErrorCode.PERMISSION_DENIED, f"missing platform {policy.permission}", org)
            return AuthorizationDecision(True, scope=Scope.PLATFORM, organization_id=org)

        eligible = c.hospitals_with(policy.permission)
        if not eligible:
            return _deny(AuthErrorCode.PERMISSION_DENIED, f"missing {policy.permission} in every hospital", org)
        requested = arguments.get(policy.hospital_param) if policy.hospital_param else None
        if requested is not None:
            if not isinstance(requested, str):
                return _deny(AuthErrorCode.INVALID_TOOL_ARGUMENTS, "hospital selector is not text", org)
            if requested not in c.authorized_hospital_ids:
                return _deny(AuthErrorCode.HOSPITAL_SCOPE_DENIED, "requested hospital not authorized", org)
            if requested not in eligible:
                return _deny(AuthErrorCode.PERMISSION_DENIED, f"missing {policy.permission} in requested hospital", org)
            hospitals: Tuple[str, ...] = (requested,)
        elif c.active_hospital_id is not None:
            if c.active_hospital_id not in eligible:
                return _deny(AuthErrorCode.PERMISSION_DENIED, f"missing {policy.permission} in active hospital", org)
            hospitals = (c.active_hospital_id,)
        elif len(eligible) == 1:
            hospitals = eligible
        else:
            if not policy.multi_hospital:
                return _deny(AuthErrorCode.CROSS_HOSPITAL_ACCESS_DENIED, "tool needs one selected hospital", org)
            if CROSS_HOSPITAL_READ not in c.organization_permissions:
                return _deny(AuthErrorCode.CROSS_HOSPITAL_ACCESS_DENIED, "no cross_hospital:read", org)
            hospitals = eligible
        scope = Scope.MULTI_HOSPITAL if len(hospitals) > 1 else Scope.HOSPITAL
        return AuthorizationDecision(True, scope=scope, hospital_ids=tuple(hospitals), organization_id=org)

    # ---- agents ----
    def agent_usable(self, trusted: Any, required_any: Iterable[str]) -> bool:
        """Quiet check for availability listings (no logging); authorize_agent is the enforcing call."""
        if not self.check_context(trusted).allowed:
            return False
        c = trusted.context
        required = set(required_any)
        return not required or bool(required & set(c.organization_permissions).union(*(g.permissions for g in c.hospitals)))

    def authorize_agent(self, trusted: Any, agent: str, required_any: Iterable[str]) -> AuthorizationDecision:
        """An agent may run if the context is valid and holds at least one of the agent's required permissions."""
        decision = self.check_context(trusted)
        if decision.allowed:
            c = trusted.context
            held = set(c.organization_permissions).union(*(g.permissions for g in c.hospitals))
            required = set(required_any)
            if required and not (required & held):
                decision = _deny(AuthErrorCode.PERMISSION_DENIED, "no permission the agent needs", c.organization_id)
        c = trusted.context if isinstance(trusted, TrustedAuthContext) else None
        log_security_event(
            "agent_authorization", outcome="allow" if decision.allowed else "deny",
            code=decision.code.value if decision.code else None, agent=agent,
            correlation_id=c.correlation_id if c else None, user_id=c.user_id if c else None,
            organization_id=c.organization_id if c else None, detail=decision.detail,
        )
        return decision
