"""
Public verification summary of one AI reply (Quality & Verification Layer, QVL v1).

It travels on `ChatResponse.verification` (an additive, optional field: clients that ignore it see the reply exactly
as before). It carries codes and counts only - never reply text, evidence values, excerpts or identifiers - so it is
safe to forward to clients and to log.

    outcome          PASS             every claim the deterministic checks can evaluate passed its rules. This is not
                                      a guarantee that every statement is correct (see `checked`).
                     REVIEW_REQUIRED  the app shows its "unverified" notice with the reply; a person must confirm it.
                     BLOCK            the generated reply was withheld and replaced by a fixed, code-written message.
    checked          True when the claim-by-claim check ran over the model's reply and completed. A fixed system
                     message is PASS with checked=False; an Arabic reply is REVIEW_REQUIRED with checked=False.
    rule_ids         the QVL rules that applied (ai/quality/rules.py), sorted; informational rules included.
    checks_evaluated how many claim checks the grounding engine evaluated (0 when nothing was checkable).

Outcomes and rules are decided in code (ai/quality/gate.py) from the existing grounding results - never by the model.
"""
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class VerificationOutcome(str, Enum):
    PASS = "PASS"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    BLOCK = "BLOCK"


class VerificationSummary(BaseModel):
    outcome: VerificationOutcome
    checked: bool
    rule_ids: List[str] = Field(default_factory=list)
    reason_code: Optional[str] = None  # name of the rule that decided the outcome (ai/quality/rules.py), e.g. CLAIM_UNSUPPORTED
    checks_evaluated: int = 0
    policy_version: str
    verified_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
