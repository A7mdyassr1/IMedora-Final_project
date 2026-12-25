"""The backend's client of the AI service (B9, integrated with the AI-11.2 service contract).

Contract: `docs/api/ai-service-contract.md`. One call: `POST {AI_SERVICE_URL}/internal/v1/chat` with the
header `X-IMedora-Context: <signed context>` (app/core/ai_context.py) and the body
`{"question", "device_id"?, "history"?}`. The AI service rejects any other body field (scope comes only
from the signed context) and accepts each context once, so a fresh one is signed for every request.

Safety rules:
- **Timeout:** AI_SERVICE_TIMEOUT_SECONDS for every phase (connect, write, read), and (B11) as an
  overall deadline for the whole call: a reply that trickles in slowly is cut off once the deadline has
  passed (→ 503), so a chat never holds its worker thread much longer than the timeout.
- **No redirects** and **no proxy settings from the environment**: the AI service is on the internal network.
- **Request size:** the AI service refuses bodies over 256 KiB (AI_HTTP_MAX_BODY_BYTES, 413). The
  oldest history messages are dropped until the body fits; the question is never cut.
- **Reply size cap:** the reply is read up to MAX_REPLY_BYTES and checked field by field.
- **Errors:**
  - the AI service cannot be reached, times out or answers 5xx (busy, timeout, provider failure)
    → 503 `ai_unavailable`;
  - 503 whose `error_code` is DATA_ACCESS_DISABLED, when this request carried no data token: the question needs live
    hospital records and the AI was given no access to them → 503 `ai_data_access_disabled`;
  - 403: the AI refused a data access outside the caller's signed scope → a normal answer saying so
    (written here, `source_type: unavailable`, `data_available: false`; the AI's text is not used);
  - any other non-200 answer (401: the signed context was refused - check the keys, issuer and
    audience on both sides; 4xx: the contract is not met) or an unusable reply → 502 `ai_bad_response`.
- **Nothing passes through:** the client never sees the AI service's body or error text, the signed
  context or the key; the logs record only the status code, the error type and invalid field names.
"""
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, List, Optional, Tuple

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, ValidationError

from app.core.ai_context import CONTEXT_HEADER, AiContextSigner
from app.core.ai_data_access import DATA_TOKEN_HEADER
from app.core.exceptions import AppError
from app.schemas.ai import (
    BACKEND_FIXED_MESSAGE, VERIFICATION_MISSING, AiVerification, SourceType, VerificationOutcome,
)

logger = logging.getLogger(__name__)

CHAT_PATH = "/internal/v1/chat"
MAX_REPLY_BYTES = 256 * 1024
MAX_ERROR_BYTES = 16 * 1024             # a 503 body is read only for its error_code
DATA_ACCESS_DISABLED = "DATA_ACCESS_DISABLED"
MAX_REQUEST_BYTES = 256 * 1024          # the AI service's default AI_HTTP_MAX_BODY_BYTES
ALLOWED_FIELDS = frozenset({"question", "device_id", "history"})
OUT_OF_SCOPE_ANSWER = ("I can't look that up: it is outside the data your account may see. "
                       "Your biomedical engineering team can help with it.")
# QVL v1: appended in code when the AI reply carries no readable verification (the backend's REVIEW_REQUIRED
# fallback), so clients that show only `text` still see that the answer is unverified. Same wording as the AI's own
# REVIEW_NOTICE (ai/quality/gate.py).
UNVERIFIED_NOTICE = (
    "Verification (added automatically): REVIEW REQUIRED - this answer has not been verified: it could not be fully "
    "checked against IMedora's records and sources. Confirm the details in IMedora before acting on them.")
UNVERIFIED_NOTICE_AR = (
    "تحقق (أُضيف تلقائياً): هذه الإجابة غير مُتحقَّق منها - تعذّر التحقق منها بالكامل مقابل سجلات IMedora "
    "ومصادرها. يُرجى تأكيد التفاصيل في IMedora قبل الاعتماد عليها.")
_ARABIC_SCRIPT = re.compile("[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")  # Arabic blocks, as ai/grounding


@dataclass(frozen=True)
class CallerContext:
    """Who asks: what the signed context is built from (app/core/ai_context.py). Ids are strings."""
    role: str
    user_id: str
    organization_id: str
    own_hospital_id: str
    organization_hospital_ids: Tuple[str, ...] = ()
    correlation_id: Optional[str] = None   # shared by the signed context and the Decision 7 data token


class AiUnavailableError(AppError):
    status_code = 503
    code = "ai_unavailable"
    default_message = "The AI assistant is not available right now. Please try again later."


class AiDataAccessDisabledError(AppError):
    """The assistant works, but this chat gave it no access to live records. Trying again does not help."""
    status_code = 503
    code = "ai_data_access_disabled"
    default_message = ("The assistant has no access to live hospital records, so it cannot answer this. It can still "
                       "help with general questions and manuals.")


class AiBadResponseError(AppError):
    status_code = 502
    code = "ai_bad_response"
    default_message = "The AI assistant could not answer this time. Please try again later."


Text = Annotated[str, StringConstraints(min_length=1, max_length=10000)]


class _ChatPart(BaseModel):
    """The AI's ChatResponse (ai/models/chat.py) inside its reply. Other fields (issues...) are ignored."""
    model_config = ConfigDict(extra="ignore")

    message: Text
    source_type: SourceType
    sources: List[Annotated[str, StringConstraints(max_length=500)]] = Field(default_factory=list, max_length=50)
    data_available: bool = True
    verification: Any = None   # read on its own (_verification): a bad one must not cost the whole answer


RuleId = Annotated[str, StringConstraints(pattern=r"^QVL-[A-Z]{3}-\d{3}$")]


class _Verification(BaseModel):
    """The AI's VerificationSummary (ai/models/verification.py)."""
    model_config = ConfigDict(extra="ignore")

    outcome: VerificationOutcome   # an outcome the backend does not know is unreadable (fail closed)
    checked: StrictBool                                   # "yes" is not a verification
    rule_ids: List[RuleId] = Field(default_factory=list, max_length=50)
    checks_evaluated: StrictInt = Field(default=0, ge=0, le=100000)
    policy_version: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    verified_at: Optional[datetime] = None


def _verification(raw: Any) -> Optional[AiVerification]:
    """The AI's verification, or None when it is missing or unreadable. Only locations of problems are logged, never
    values."""
    if raw is None:
        logger.warning("AI service reply has no verification (older AI service?): REVIEW_REQUIRED")
        return None
    try:
        v = _Verification.model_validate(raw)
        return AiVerification(outcome=v.outcome, checked=v.checked, rule_ids=tuple(v.rule_ids),
                              checks_evaluated=v.checks_evaluated, policy_version=v.policy_version,
                              verified_at=v.verified_at)
    except ValidationError as exc:
        logger.warning("AI service verification not usable: %s", sorted({".".join(map(str, e["loc"])) or "-"
                                                                      for e in exc.errors()}))
        return None


def _answer(message: str, source_type: SourceType, data_available: bool, raw_verification: Any) -> "AiServiceReply":
    """QVL v1: a readable verification is forwarded and the text is left exactly as the AI wrote it. Otherwise the
    backend falls back to REVIEW_REQUIRED (QVL-SYS-003) - never PASS - and appends UNVERIFIED_NOTICE (bilingual for
    an Arabic answer) unless the text already carries it."""
    verification = _verification(raw_verification)
    if verification is not None:
        return AiServiceReply(message=message, source_type=source_type, data_available=data_available,
                              verification=verification)
    return AiServiceReply(message=_with_notice(message), source_type=source_type, data_available=data_available,
                          verification=VERIFICATION_MISSING)


def _with_notice(message: str) -> str:
    """Add each language's notice that is not already in the text, never one twice. An Arabic answer gets the Arabic
    line first, then the English one, as one block; a line already present gets the missing one beside it."""
    has_en, has_ar = UNVERIFIED_NOTICE in message, UNVERIFIED_NOTICE_AR in message
    both = f"{UNVERIFIED_NOTICE_AR}\n{UNVERIFIED_NOTICE}"
    if not (has_ar or _ARABIC_SCRIPT.search(message)):
        return message if has_en else f"{message}\n\n{UNVERIFIED_NOTICE}"
    if has_en and has_ar:
        return message
    if has_en:                                   # only the English line: put the Arabic one before it
        return message.replace(UNVERIFIED_NOTICE, both, 1)
    if has_ar:                                   # only the Arabic line: put the English one after it
        return message.replace(UNVERIFIED_NOTICE_AR, both, 1)
    return f"{message}\n\n{both}"


class _Envelope(BaseModel):
    """The AI's OrchestrationResult.public_dict()."""
    model_config = ConfigDict(extra="ignore")

    status: str
    message: Optional[Text] = None
    response: Optional[_ChatPart] = None


class AiServiceReply(BaseModel):
    """What the backend keeps from a 200 reply."""
    message: str
    source_type: SourceType
    data_available: bool
    follow_ups: List[str] = Field(default_factory=list)   # the AI service does not suggest any (yet)
    verification: AiVerification = VERIFICATION_MISSING


def encode_request(payload: dict, max_bytes: int = MAX_REQUEST_BYTES) -> bytes:
    """The JSON body, trimmed to the AI service's size limit by dropping the OLDEST history messages."""
    unexpected = set(payload) - ALLOWED_FIELDS
    if unexpected:  # the AI service would refuse them (400); a programming error here, not user input
        raise ValueError(f"fields not accepted by the AI service: {sorted(unexpected)}")
    body = {k: v for k, v in payload.items() if v is not None}
    history = list(body.get("history") or [])
    while True:
        if history:
            body["history"] = history
        else:
            body.pop("history", None)
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(raw) <= max_bytes or not history:
            return raw
        history = history[1:]


def _error_code(body: bytes) -> Optional[str]:
    """`error_code` of an error reply, or None. Compared with one known value only; never forwarded or logged."""
    if len(body) > MAX_ERROR_BYTES:
        return None
    try:
        parsed = json.loads(body)
    except ValueError:
        return None
    return parsed.get("error_code") if isinstance(parsed, dict) else None


class AiServiceClient:
    def __init__(self, base_url: str, signer: AiContextSigner, timeout_seconds: float,
                 transport: httpx.BaseTransport = None):
        self._base_url = base_url.rstrip("/")
        self._signer = signer
        self._timeout = httpx.Timeout(timeout_seconds)
        self._deadline_seconds = timeout_seconds
        self._transport = transport  # tests: httpx.MockTransport

    def chat(self, payload: dict, caller: CallerContext, data_token: Optional[str] = None) -> AiServiceReply:
        """`payload`: question, device_id, history. `caller`: who asks (signed into a fresh context).
        `data_token`: the Decision 7 read-only data token, sent in its own header (never in the body or a log)."""
        deadline = time.monotonic() + self._deadline_seconds
        content = encode_request(payload)
        headers = {CONTEXT_HEADER: self._signer.token_for(**caller.__dict__), "Content-Type": "application/json"}
        if data_token is not None:
            headers[DATA_TOKEN_HEADER] = data_token
        try:
            with httpx.Client(base_url=self._base_url, timeout=self._timeout, transport=self._transport,
                              follow_redirects=False, trust_env=False) as http:
                with http.stream("POST", CHAT_PATH, content=content, headers=headers) as r:
                    status = r.status_code
                    body = b""
                    if status in (200, 503):
                        for chunk in r.iter_bytes():
                            body += chunk
                            if len(body) > (MAX_REPLY_BYTES if status == 200 else MAX_ERROR_BYTES):
                                break
                            if time.monotonic() > deadline:  # B11: overall deadline, not per read
                                raise httpx.ReadTimeout("overall deadline passed")
        except httpx.TimeoutException as exc:
            logger.warning("AI service timed out (%s)", type(exc).__name__)
            raise AiUnavailableError()
        except httpx.HTTPError as exc:  # connection refused, DNS, protocol errors ...
            logger.warning("AI service unreachable (%s)", type(exc).__name__)
            raise AiUnavailableError()

        if status == 503 and data_token is None and _error_code(body) == DATA_ACCESS_DISABLED:
            logger.info("AI service needed live records, but this chat has no data access")
            raise AiDataAccessDisabledError()
        if status >= 500:
            logger.warning("AI service answered %s", status)
            raise AiUnavailableError()
        if status == 403:
            # The AI refused a data access outside the caller's signed scope (e.g. a department user asking
            # about hospital records). Enforced on the AI side; the caller gets a plain answer written here.
            logger.info("AI service denied a data access outside the caller's scope (403)")
            return AiServiceReply(message=OUT_OF_SCOPE_ANSWER, source_type="unavailable", data_available=False,
                                  verification=BACKEND_FIXED_MESSAGE)  # a fixed text written here
        if status == 401:
            logger.error("AI service refused the signed context (401): check AI_CONTEXT_PRIVATE_KEY_FILE / "
                         "AI_CONTEXT_ISSUER / AI_CONTEXT_AUDIENCE against the AI's AI_AUTH_* settings")
            raise AiBadResponseError()
        if status != 200:
            logger.error("AI service refused the request with status %s", status)
            raise AiBadResponseError()
        if len(body) > MAX_REPLY_BYTES:
            logger.error("AI service reply larger than %s bytes", MAX_REPLY_BYTES)
            raise AiBadResponseError()
        try:
            envelope = _Envelope.model_validate_json(body)
        except ValidationError as exc:
            # Only the locations of the problems, never their values (they may echo conversation text).
            logger.error("AI service reply not usable: %s", sorted({".".join(map(str, e["loc"])) for e in exc.errors()}))
            raise AiBadResponseError()
        if envelope.response is not None:
            part = envelope.response
            return _answer(part.message, part.source_type, part.data_available, part.verification)
        if envelope.message is not None:  # an answer without a structured part: say how far to trust it
            return _answer(envelope.message, "unavailable", False, None)  # never verified: REVIEW_REQUIRED + notice
        logger.error("AI service reply has no answer (neither response nor message)")
        raise AiBadResponseError()
