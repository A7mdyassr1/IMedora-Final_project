"""Audit review, read-only, administrators only (B13; Master Prompt §25). Rules:
app/services/audit_review_service.py. There is no write endpoint: the audit log is append-only."""
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Pagination, pagination_params
from app.core.access import scope_for
from app.core.database import get_db
from app.core.enums import AuditAction
from app.models.user import User
from app.schemas.audit_log import AuditEntry
from app.schemas.common import Page
from app.services.audit_review_service import AuditReviewService

router = APIRouter(prefix="/audit-logs", tags=["audit"])


@router.get("", response_model=Page[AuditEntry], summary="Review the audit log (administrators)",
            description="Newest first. Filters combine: `table_name` (e.g. devices), `record_id` (the history of one "
                        "record), `user_id` (what one person did), `action`, and a time window `created_from` "
                        "(inclusive) to `created_to` (exclusive), ISO 8601.")
def list_audit_logs(table_name: Optional[str] = Query(None, max_length=100), record_id: Optional[uuid.UUID] = None,
                    user_id: Optional[uuid.UUID] = None, action: Optional[AuditAction] = None,
                    created_from: Optional[datetime] = None, created_to: Optional[datetime] = None,
                    p: Pagination = Depends(pagination_params), user: User = CurrentUser,
                    db: Session = Depends(get_db)):
    rows, total = AuditReviewService(db).list(
        scope_for(user), table_name=table_name, record_id=record_id, user_id=user_id, action=action,
        created_from=created_from, created_to=created_to, page=p.page, page_size=p.page_size)
    return Page[AuditEntry](items=[AuditEntry.build(r) for r in rows], total=total, page=p.page, page_size=p.page_size)


@router.get("/{audit_id}", response_model=AuditEntry, summary="One audit entry (administrators)")
def get_audit_log(audit_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return AuditEntry.build(AuditReviewService(db).get(scope_for(user), audit_id))
