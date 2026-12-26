"""Quality & Verification Layer (QVL v1): a deterministic outcome for every chatbot reply. See
docs/ai/quality-verification-layer.md."""
from ai.quality.gate import GateDecision, verify_reply
from ai.quality.rules import POLICY_VERSION, RULES

__all__ = ["GateDecision", "POLICY_VERSION", "RULES", "verify_reply"]
