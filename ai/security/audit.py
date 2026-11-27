r"""Security event logging (Phase AI-9).

One logger, "imedora.ai.security", for authorization decisions and scope enforcement.
Every event carries the request's correlation id. Logged: identifiers (user, organization,
hospital ids), tool/agent names, outcome and code. Never logged: tokens, keys, prompts,
replies, tool argument VALUES (they may hold free text) or record contents.
Denials are WARNING, system failures ERROR, allowed decisions INFO - so denied
operations and system failures are distinguishable.

Injection-safe (AI-11.2): an event is always exactly ONE line of `key=value` fields. Every
value is escaped here, centrally, before it is written - some values can come from outside
(field names a client sent, a tool name an LLM asked for): a backslash becomes `\\`, `=`
becomes `\x3d`, newline / carriage return / tab become `\n` / `\r` / `\t`, and every other
control, format or line/paragraph-separator character becomes `\xNN` / `\uNNNN`. No value can
therefore end the line or start a forged `key=value` field. Each value is capped at 200
characters before escaping. Ordinary values (codes, ids, plain-English details) are unchanged.
"""
import logging
import unicodedata
from typing import Iterable, Optional

security_logger = logging.getLogger("imedora.ai.security")

MAX_VALUE_CHARS = 200
_NAMED_ESCAPES = {"\\": "\\\\", "=": "\\x3d", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
_UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})  # controls, format chars (e.g. bidi overrides), separators


def _escape_char(ch: str) -> str:
    if ch in _NAMED_ESCAPES:
        return _NAMED_ESCAPES[ch]
    if unicodedata.category(ch) in _UNSAFE_CATEGORIES:
        return f"\\x{ord(ch):02x}" if ord(ch) <= 0xFF else f"\\u{ord(ch):04x}"
    return ch


def sanitize_log_value(value: object) -> str:
    """One log field value, made safe to embed in a single `key=value` line."""
    return "".join(_escape_char(ch) for ch in str(value)[:MAX_VALUE_CHARS])


def log_security_event(
    event: str, *, outcome: str, correlation_id: Optional[str] = None, code: Optional[str] = None,
    user_id: Optional[str] = None, organization_id: Optional[str] = None, tool: Optional[str] = None,
    agent: Optional[str] = None, hospital_ids: Iterable[str] = (), detail: str = "",
) -> None:
    level = {"allow": logging.INFO, "filtered": logging.INFO, "deny": logging.WARNING}.get(outcome, logging.ERROR)
    raw = {
        "event": event, "outcome": outcome, "code": code, "correlation_id": correlation_id, "user_id": user_id,
        "organization_id": organization_id, "tool": tool, "agent": agent,
        "hospital_ids": ",".join(sorted(hospital_ids)), "detail": detail,
    }
    # Same structured shape as before (every key present; empty ones stay None / ""), values escaped.
    fields = {k: (sanitize_log_value(v) if v not in (None, "") else v) for k, v in raw.items()}
    security_logger.log(level, "security " + " ".join(f"{k}={v}" for k, v in fields.items() if v not in (None, "")),
                        extra={"security": fields})
