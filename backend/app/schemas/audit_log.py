"""Audit review (B13)."""
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from app.core.enums import AuditAction


class AuditEntry(BaseModel):
    id: uuid.UUID
    table_name: str = Field(description="The table changed; 'imports' = a data import as a whole (B12).")
    record_id: uuid.UUID
    action: AuditAction
    user_id: Optional[uuid.UUID] = Field(default=None, description="Who did it (null: the system or an "
                                                                    "unauthenticated request such as forgot-password).")
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    old_values: Optional[Dict[str, Any]] = None
    new_values: Optional[Dict[str, Any]] = None
    created_at: datetime

    @classmethod
    def build(cls, row) -> "AuditEntry":
        log, name, email = row
        return cls(id=log.id, table_name=log.table_name, record_id=log.record_id, action=log.action,
                   user_id=log.user_id, user_name=name, user_email=email, old_values=log.old_values,
                   new_values=log.new_values, created_at=log.created_at)
