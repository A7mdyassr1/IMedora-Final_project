"""Audit review (B13; Master Prompt §25 "audit_logs" endpoints).

Read-only, administrators only, their own organization. The audit log itself stays append-only: the
API never updates or deletes audit rows, and the database role cannot (scripts/setup_db_roles.py).
Audit rows never contain passwords, tokens or secrets (AuditService drops them when writing).

Filters (all optional, combined with AND): table, record, acting user, action, and a time window
(`created_from` inclusive, `created_to` exclusive). Newest first; paginated. Every filter column has an
index (organization, user, table + record, created_at; migration 0005).
"""
import uuid
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.enums import AuditAction
from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.models.audit_log import AuditLog
from app.models.user import User


class AuditReviewService:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _require_admin(scope: AccessScope) -> None:
        if not scope.is_admin:
            raise ForbiddenError("Only administrators can review the audit log.")

    def _query(self, scope: AccessScope):
        return (select(AuditLog, User.full_name, User.email)
                .outerjoin(User, User.id == AuditLog.user_id)
                .where(AuditLog.organization_id == scope.organization_id))

    def list(self, scope: AccessScope, *, table_name: Optional[str], record_id: Optional[uuid.UUID],
             user_id: Optional[uuid.UUID], action: Optional[AuditAction], created_from: Optional[datetime],
             created_to: Optional[datetime], page: int, page_size: int) -> Tuple[List[tuple], int]:
        self._require_admin(scope)
        if created_from and created_to and created_to <= created_from:
            raise BadRequestError("created_to must be after created_from.")
        stmt = self._query(scope)
        if table_name:
            stmt = stmt.where(AuditLog.table_name == table_name)
        if record_id:
            stmt = stmt.where(AuditLog.record_id == record_id)
        if user_id:
            stmt = stmt.where(AuditLog.user_id == user_id)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if created_from:
            stmt = stmt.where(AuditLog.created_at >= created_from)
        if created_to:
            stmt = stmt.where(AuditLog.created_at < created_to)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = self.db.execute(stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
                               .offset((page - 1) * page_size).limit(page_size)).all()
        return rows, total

    def get(self, scope: AccessScope, audit_id: uuid.UUID) -> tuple:
        self._require_admin(scope)
        row = self.db.execute(self._query(scope).where(AuditLog.id == audit_id)).first()
        if row is None:
            raise NotFoundError("Audit entry not found.")
        return row
