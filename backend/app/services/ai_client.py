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
  - 403: the AI refused a data access outside the caller's signed scope → a normal answer saying so
    (written here, `source_type: unavailable`, `data_available: false`; the AI's text is not used);
  - any other non-200 answer (401: the signed context was refused - check the keys, issuer and
    audience on both sides; 4xx: the contract is not met) or an unusable reply → 502 `ai_bad_response`.
- **Nothing passes through:** the client never sees the AI service's body or error text, the signed
  context or the key; the logs record only the status code, the error type and invalid field names.
"""
import json
import logging
import time
from dataclasses import dataclass
from typing import Annotated, List, Optional, Tuple

import httpx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.core.ai_context import CONTEXT_HEADER, AiContextSigner
from app.core.ai_data_access import DATA_TOKEN_HEADER
from app.core.exceptions import AppError
from app.schemas.ai import SourceType

logger = logging.getLogger(__name__)

CHAT_PATH = "/internal/v1/chat"
MAX_REPLY_BYTES = 256 * 1024
MAX_REQUEST_BYTES = 256 * 1024          # the AI service's default AI_HTTP_MAX_BODY_BYTES
ALLOWED_FIELDS = frozenset({"question", "device_id", "history"})
OUT_OF_SCOPE_ANSWER = ("I can't look that up: it is outside the data your account may see. "
                       "Your biomedical engineering team can help with it.")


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
                    if status == 200:
                        for chunk in r.iter_bytes():
                            body += chunk
                            if len(body) > MAX_REPLY_BYTES:
                                break
                            if time.monotonic() > deadline:  # B11: overall deadline, not per read
                                raise httpx.ReadTimeout("overall deadline passed")
        except httpx.TimeoutException as exc:
            logger.warning("AI service timed out (%s)", type(exc).__name__)
            raise AiUnavailableError()
        except httpx.HTTPError as exc:  # connection refused, DNS, protocol errors ...
            logger.warning("AI service unreachable (%s)", type(exc).__name__)
            raise AiUnavailableError()

        if status >= 500:
            logger.warning("AI service answered %s", status)
            raise AiUnavailableError()
        if status == 403:
            # The AI refused a data access outside the caller's signed scope (e.g. a department user asking
            # about hospital records). Enforced on the AI side; the caller gets a plain answer written here.
            logger.info("AI service denied a data access outside the caller's scope (403)")
            return AiServiceReply(message=OUT_OF_SCOPE_ANSWER, source_type="unavailable", data_available=False)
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
            return AiServiceReply(message=part.message, source_type=part.source_type,
                                  data_available=part.data_available)
        if envelope.message is not None:  # an answer without a structured part: say how far to trust it
            return AiServiceReply(message=envelope.message, source_type="unavailable", data_available=False)
        logger.error("AI service reply has no answer (neither response nor message)")
        raise AiBadResponseError()
