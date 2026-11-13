"""Security event logging (Phase AI-9).

One logger, "imedora.ai.security", for authorization decisions and scope enforcement.
Every event carries the request's correlation id. Logged: identifiers (user, organization,
hospital ids), tool/agent names, outcome and code. Never logged: tokens, keys, prompts,
replies, tool argument VALUES (they may hold free text) or record contents.
Denials are WARNING, system failures ERROR, allowed decisions INFO - so denied
operations and system failures are distinguishable.
"""
import logging
from typing import Iterable, Optional

security_logger = logging.getLogger("imedora.ai.security")


def log_security_event(
    event: str, *, outcome: str, correlation_id: Optional[str] = None, code: Optional[str] = None,
    user_id: Optional[str] = None, organization_id: Optional[str] = None, tool: Optional[str] = None,
    agent: Optional[str] = None, hospital_ids: Iterable[str] = (), detail: str = "",
) -> None:
    level = {"allow": logging.INFO, "filtered": logging.INFO, "deny": logging.WARNING}.get(outcome, logging.ERROR)
    fields = {
        "event": event, "outcome": outcome, "code": code, "correlation_id": correlation_id, "user_id": user_id,
        "organization_id": organization_id, "tool": tool, "agent": agent,
        "hospital_ids": ",".join(sorted(hospital_ids)), "detail": detail[:200],
    }
    security_logger.log(level, "security " + " ".join(f"{k}={v}" for k, v in fields.items() if v not in (None, "")),
                        extra={"security": fields})
