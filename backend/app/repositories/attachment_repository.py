"""Attachments (B5 CP4; device and record documents B13). Visibility is decided by the PARENT (ticket,
device or record) in the service: this repository only loads rows by id or by parent."""
import uuid
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.attachment import Attachment


class AttachmentRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, obj: Attachment) -> Attachment:
        self.db.add(obj)
        self.db.flush()
        return obj

    def get(self, organization_id: uuid.UUID, attachment_id: uuid.UUID) -> Optional[Attachment]:
        return self.db.scalar(select(Attachment).where(Attachment.id == attachment_id,
                                                       Attachment.organization_id == organization_id))

    def get_for_update(self, organization_id: uuid.UUID, attachment_id: uuid.UUID) -> Optional[Attachment]:
        """Lock the row (deletion). Re-read, so a row deleted meanwhile by someone else is None."""
        return self.db.scalars(select(Attachment)
                               .where(Attachment.id == attachment_id, Attachment.organization_id == organization_id)
                               .with_for_update(of=Attachment)
                               .execution_options(populate_existing=True)).first()

    def delete(self, obj: Attachment) -> None:
        self.db.delete(obj)
        self.db.flush()

    def for_ticket(self, ticket_id: uuid.UUID) -> List[Attachment]:
        return list(self.db.scalars(select(Attachment).where(Attachment.ticket_id == ticket_id)
                                    .order_by(Attachment.created_at, Attachment.id)))

    def count_for_ticket(self, ticket_id: uuid.UUID) -> int:
        return self.db.scalar(select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket_id)) or 0

    # ---- device and maintenance-record documents (B13) -------------------------------------------------
    def for_device(self, device_id: uuid.UUID) -> List[Attachment]:
        return list(self.db.scalars(select(Attachment).where(Attachment.device_id == device_id)
                                    .order_by(Attachment.created_at, Attachment.id)))

    def for_record(self, record_id: uuid.UUID) -> List[Attachment]:
        return list(self.db.scalars(select(Attachment).where(Attachment.maintenance_record_id == record_id)
                                    .order_by(Attachment.created_at, Attachment.id)))

    def count_for_device(self, device_id: uuid.UUID) -> int:
        return self.db.scalar(select(func.count()).select_from(Attachment).where(Attachment.device_id == device_id)) or 0

    def count_for_record(self, record_id: uuid.UUID) -> int:
        return self.db.scalar(select(func.count()).select_from(Attachment)
                              .where(Attachment.maintenance_record_id == record_id)) or 0

    # ---- contract documents ----------------------------------------------------------------------------
    def count_uploaded_for_contract(self, contract_id: uuid.UUID) -> int:
        """Files added by people; the final protocol and the amendments are produced by the system."""
        return self.db.scalar(select(func.count()).select_from(Attachment).where(
            Attachment.contract_id == contract_id, Attachment.document_kind.in_(("signed_scan", "other")))) or 0
