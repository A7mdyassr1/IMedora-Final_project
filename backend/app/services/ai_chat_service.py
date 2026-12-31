"""POST /ai/chat (B9): the backend's side of the AI assistant (Master Instructions 5 and 10).

Order of work:
1. Every signed-in role may ask (team decision 2026-11-26). A question about a device needs a
   device the caller can see: 403 `department_required` / 404 otherwise. This is checked before
   anything is sent to the AI service.
2. The AI service is off (AI_SERVICE_URL unset): 503 `ai_unavailable`.
3. The caller's context is prepared: role, user, organization, own hospital and - for an administrator -
   the organization's active hospitals. The client signs it into a single-use context for the AI
   service (AI-11.2 contract, app/core/ai_context.py), which then reads only that scope: never wider
   than what the caller may read here. No key and no token of the caller is sent to the AI service.
4. The database connection is released BEFORE waiting for the AI service (a chat may take seconds;
   holding a pool connection per open chat could exhaust the pool).
5. The AI service's reply is mapped to the app's shape: `message` → `text`, plus `follow_ups`,
   `source_type`, `data_available` and (additive, QVL v1) `verification` - REVIEW_REQUIRED when the AI service
   sent none (ai_client.py), never PASS.

Decision 7 (the AI service reads hospital data by calling this API back as the caller): when
AI_DATA_CALLBACKS_ENABLED is on and the caller has hospital data in their signed context (not department users),
a read-only data token bound to this request's correlation id is minted, registered in the ledger with its call
budget, sent in `X-IMedora-Data-Token`, and REVOKED as soon as the AI service has answered (or failed). The
rules every callback must pass: app/core/ai_data_access.py. With the setting off, no token leaves the backend.

Logging (condition 5): metadata only (user, role, whether a device was given, sizes, outcome,
duration, verification outcome). Never the question, the history, the answer, the signed context or a key. Chat changes no
data, so it writes no audit row.
"""
import logging
import time
import uuid
from typing import Optional

from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.ai_data_access import LedgerFull, UnknownToken, get_ledger
from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError
from app.core.roles import Role
from app.models.user import User
from app.repositories.device_repository import DeviceRepository
from app.core.security import create_ai_token
from app.repositories.hospital_repository import HospitalRepository
from app.schemas.ai import AiChatRequest, AiChatResponse
from app.services.ai_notice import with_notice
from app.services.ai_client import AiServiceClient, AiUnavailableError, CallerContext

logger = logging.getLogger(__name__)


class AiChatService:
    def __init__(self, db: Session, client: Optional[AiServiceClient]):
        self.db = db
        self.client = client

    def ask(self, user: User, scope: AccessScope, req: AiChatRequest) -> AiChatResponse:
        started = time.monotonic()
        user_id, role = user.id, user.role.name
        outcome = "internal_error"
        verification = "-"
        data_jti: Optional[str] = None
        try:
            if req.device_id is not None:                              # 1.
                scope.require_device_access()                          # 403 department_required
                if DeviceRepository(self.db).get(scope, req.device_id) is None:
                    raise NotFoundError("Device not found.")
            if self.client is None:                                    # 2.
                raise AiUnavailableError()
            hospitals = (HospitalRepository(self.db).active_hospital_ids(scope.organization_id)  # 3.
                         if scope.role is Role.ADMIN else [])
            cid = f"bk-{uuid.uuid4().hex}"
            caller = CallerContext(role=scope.role.value, user_id=str(scope.user_id),
                                   organization_id=str(scope.organization_id),
                                   own_hospital_id=str(scope.hospital_id),
                                   organization_hospital_ids=tuple(str(h) for h in hospitals), correlation_id=cid)
            data_token = None
            settings = get_settings()
            if settings.ai_data_callbacks_enabled and scope.role is not Role.DEPARTMENT_USER:
                minted = create_ai_token(user.id, user.password_hash, cid)
                try:
                    get_ledger().register(minted.jti, str(user.id), cid, minted.expires_in,
                                          settings.ai_data_token_max_calls)
                    data_jti, data_token = minted.jti, minted.token
                except (LedgerFull, UnknownToken):  # fail closed: this chat gets no data access, never a wider one
                    logger.warning("AI data token not issued (ledger refused it) user_id=%s", user_id)
            payload = {
                "question": req.question,
                "device_id": str(req.device_id) if req.device_id else None,
                "history": [{"role": m.role, "content": m.text} for m in req.history],
            }
            self.db.rollback()                                         # 4. read only so far: nothing lost
            reply = self.client.chat(payload, caller, data_token=data_token)
            outcome, verification = "ok", reply.verification.outcome
            text = reply.message if req.structured_notice else with_notice(reply, req.question)
            return AiChatResponse(text=text, follow_ups=reply.follow_ups,  # 5.
                                  source_type=reply.source_type, data_available=reply.data_available,
                                  verification=reply.verification, answer_type=reply.answer_type,
                                  references=reply.references, details=reply.details)
        except AppError as exc:
            outcome = exc.code
            raise
        finally:
            data_calls = None
            if data_jti is not None:
                data_calls = get_ledger().calls_made(data_jti)
                get_ledger().revoke(data_jti)  # the token dies with the chat request that minted it
            logger.info("AI chat user_id=%s role=%s device=%s question_chars=%s history=%s outcome=%s duration_ms=%s "
                        "ai_data_reads=%s verification=%s", user_id, role, req.device_id is not None,
                        len(req.question), len(req.history), outcome, round((time.monotonic() - started) * 1000),
                        "off" if data_calls is None else data_calls, verification)
