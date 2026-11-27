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
   `source_type` and `data_available`.

Decision 7 (the AI service reading hospital data by calling this API back with a read-only token of the
caller) needs the AI side's BackendDataProvider, which does not exist yet (B9 CP3, to agree with the AI
owner). Until then the read-only token (app/core/security.create_ai_token and its guard) is not sent:
an unused credential never leaves the backend.

Logging (condition 5): metadata only (user, role, whether a device was given, sizes, outcome,
duration). Never the question, the history, the answer, the signed context or a key. Chat changes no
data, so it writes no audit row.
"""
import logging
import time
from typing import Optional

from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.exceptions import AppError, NotFoundError
from app.core.roles import Role
from app.models.user import User
from app.repositories.device_repository import DeviceRepository
from app.repositories.hospital_repository import HospitalRepository
from app.schemas.ai import AiChatRequest, AiChatResponse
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
        try:
            if req.device_id is not None:                              # 1.
                scope.require_device_access()                          # 403 department_required
                if DeviceRepository(self.db).get(scope, req.device_id) is None:
                    raise NotFoundError("Device not found.")
            if self.client is None:                                    # 2.
                raise AiUnavailableError()
            hospitals = (HospitalRepository(self.db).active_hospital_ids(scope.organization_id)  # 3.
                         if scope.role is Role.ADMIN else [])
            caller = CallerContext(role=scope.role.value, user_id=str(scope.user_id),
                                   organization_id=str(scope.organization_id),
                                   own_hospital_id=str(scope.hospital_id),
                                   organization_hospital_ids=tuple(str(h) for h in hospitals))
            payload = {
                "question": req.question,
                "device_id": str(req.device_id) if req.device_id else None,
                "history": [{"role": m.role, "content": m.text} for m in req.history],
            }
            self.db.rollback()                                         # 4. read only so far: nothing lost
            reply = self.client.chat(payload, caller)
            outcome = "ok"
            return AiChatResponse(text=reply.message, follow_ups=reply.follow_ups,  # 5.
                                  source_type=reply.source_type, data_available=reply.data_available)
        except AppError as exc:
            outcome = exc.code
            raise
        finally:
            logger.info("AI chat user_id=%s role=%s device=%s question_chars=%s history=%s outcome=%s duration_ms=%s",
                        user_id, role, req.device_id is not None, len(req.question), len(req.history), outcome,
                        round((time.monotonic() - started) * 1000))
