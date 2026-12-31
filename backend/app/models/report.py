"""Issued reports: exact mirror of the `issued_reports` table (migration 0010)."""
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class IssuedReport(Base):
    __tablename__ = "issued_reports"
    __table_args__ = (
        UniqueConstraint("report_number", name="uq_issued_report_number"),
        CheckConstraint("language IN ('ar', 'en')", name="ck_issued_report_language"),
        CheckConstraint("file_format IN ('pdf', 'xlsx')", name="ck_issued_report_format"),
        CheckConstraint("row_count >= 0", name="ck_issued_report_rows"),
        Index("ix_issued_reports_organization_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    report_number: Mapped[str] = mapped_column(String(30))
    report_type: Mapped[str] = mapped_column(String(50))
    language: Mapped[str] = mapped_column(String(2))
    file_format: Mapped[str] = mapped_column(String(10))
    filters: Mapped[Any] = mapped_column(JSONB)
    row_count: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
