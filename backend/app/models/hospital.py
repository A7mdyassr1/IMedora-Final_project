import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, FetchedValue, ForeignKey, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, logo_version


class Hospital(Base):
    __tablename__ = "hospitals"
    __table_args__ = (UniqueConstraint("id", "organization_id", name="uq_hospital_id_organization"),)  # 0009

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(String(255))
    code: Mapped[str] = mapped_column(String(50))
    address: Mapped[Optional[str]] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    logo_url: Mapped[Optional[str]] = mapped_column(String(500))  # internal storage reference (0007)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    @property
    def logo_version(self) -> Optional[str]:
        return logo_version(self.logo_url)
