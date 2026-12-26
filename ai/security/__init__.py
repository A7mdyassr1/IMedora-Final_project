"""AI-side identity, authorization and scope enforcement (Phase AI-9). See the module docstrings."""
from ai.security.authorization import AuthorizationDecision, AuthorizationEngine
from ai.security.context import AuthContext, HospitalGrant, TrustedAuthContext
from ai.security.errors import AuthConfigurationError, AuthErrorCode, AuthorizationError
from ai.security.permissions import Scope
from ai.security.tool_policies import TOOL_POLICIES, ToolPolicy
from ai.security.verification import ContextVerifier, Ed25519ContextVerifier

__all__ = [
    "AuthContext", "AuthConfigurationError", "AuthErrorCode", "AuthorizationDecision", "AuthorizationEngine",
    "AuthorizationError", "ContextVerifier", "Ed25519ContextVerifier", "HospitalGrant", "Scope", "TOOL_POLICIES",
    "ToolPolicy", "TrustedAuthContext",
]
