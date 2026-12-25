"""Structured authorization and execution errors (Phase AI-9).

Messages are safe to show to an end user or a language model: they never contain
tokens, keys, stack traces, internal host names or another tenant's identifiers.
Technical detail goes to the security log instead (ai/security/audit.py).
"""
from enum import Enum


class AuthErrorCode(str, Enum):
    AUTH_CONTEXT_MISSING = "AUTH_CONTEXT_MISSING"
    AUTH_CONTEXT_INVALID = "AUTH_CONTEXT_INVALID"
    AUTH_CONTEXT_EXPIRED = "AUTH_CONTEXT_EXPIRED"
    ORGANIZATION_SCOPE_MISMATCH = "ORGANIZATION_SCOPE_MISMATCH"
    HOSPITAL_SCOPE_DENIED = "HOSPITAL_SCOPE_DENIED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    CROSS_HOSPITAL_ACCESS_DENIED = "CROSS_HOSPITAL_ACCESS_DENIED"
    TOOL_NOT_AUTHORIZED = "TOOL_NOT_AUTHORIZED"
    INVALID_TOOL_ARGUMENTS = "INVALID_TOOL_ARGUMENTS"
    DATA_ACCESS_DISABLED = "DATA_ACCESS_DISABLED"  # the request carries no access to live hospital records
    AGENT_EXECUTION_FAILED = "AGENT_EXECUTION_FAILED"
    ORCHESTRATION_FAILED = "ORCHESTRATION_FAILED"


PUBLIC_MESSAGES = {
    AuthErrorCode.AUTH_CONTEXT_MISSING: "No verified sign-in context was provided.",
    AuthErrorCode.AUTH_CONTEXT_INVALID: "The sign-in context could not be verified.",
    AuthErrorCode.AUTH_CONTEXT_EXPIRED: "The sign-in context has expired. Please sign in again.",
    AuthErrorCode.ORGANIZATION_SCOPE_MISMATCH: "That data belongs to a different organization.",
    AuthErrorCode.HOSPITAL_SCOPE_DENIED: "Access to that hospital's data is not permitted.",
    AuthErrorCode.PERMISSION_DENIED: "You do not have permission for this information.",
    AuthErrorCode.CROSS_HOSPITAL_ACCESS_DENIED: "This needs access across several hospitals. Select one hospital, "
                                                "or ask an administrator for cross-hospital access.",
    AuthErrorCode.TOOL_NOT_AUTHORIZED: "This lookup is not available to the assistant.",
    AuthErrorCode.INVALID_TOOL_ARGUMENTS: "The lookup request was not valid.",
    AuthErrorCode.DATA_ACCESS_DISABLED: "The assistant has no access to live hospital records.",
    AuthErrorCode.AGENT_EXECUTION_FAILED: "The assistant could not complete the request.",
    AuthErrorCode.ORCHESTRATION_FAILED: "The request could not be processed.",
}


class AuthorizationError(Exception):
    """Raised at trust boundaries (context verification, agent entry). Carries a code and a safe message."""

    def __init__(self, code: AuthErrorCode, detail: str = ""):
        self.code = code
        self.detail = detail  # for the security log only - never shown to users or the model
        super().__init__(PUBLIC_MESSAGES[code])

    @property
    def public_message(self) -> str:
        return PUBLIC_MESSAGES[self.code]


class AuthConfigurationError(RuntimeError):
    """The AI service is not configured to verify contexts (e.g. no backend public key). Fails closed."""
