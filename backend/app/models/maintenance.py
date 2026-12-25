"""Maintenance types, schedules and records (B4) - exact mirrors of migration 0002.

Mapped in B4 CP1 together with the ticket tables so the whole maintenance schema is verified
against the live database at once; services and endpoints: B4 CP3 (app/services/maintenance_service.py).

Database rules these mirrors declare (enforced by PostgreSQL, not re-implemented here):
- A record's ticket must belong to the same device (fk_record_ticket_same_device).
- A record's schedule must match the same device AND maintenance type
  (fk_record_schedule_same_device_and_type).
- One schedule per (device, maintenance type) (uq_schedule_device_type).
- devices.next_maintenance_due_date is NOT maintained by a trigger: the backend keeps it in step
  with the active schedules (B4 CP3).
- maintenance_types has no organization_id: it is global reference data, like the catalog.
"""
import uuid
from datetime import date, datetime
from typing import List, Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, FetchedValue, ForeignKey, ForeignKeyConstraint, Index, Integer,
    String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.company import MaintenanceCompany
from app.models.contract import MaintenanceContract
from app.models.device import Device
from app.models.part import MaintenancePart
from app.models.user import User


class MaintenanceType(Base):
    __tablename__ = "maintenance_types"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(50), unique=True)  # maintenance_types_name_key
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())


class MaintenanceSchedule(Base):
    __tablename__ = "maintenance_schedules"
    __table_args__ = (
        UniqueConstraint("device_id", "maintenance_type_id", name="uq_schedule_device_type"),
        # target of fk_record_schedule_same_device_and_type
        UniqueConstraint("id", "device_id", "maintenance_type_id", name="uq_schedule_id_device_type"),
        CheckConstraint("frequency_days > 0", name="ck_schedule_frequency_positive"),
        Index("ix_maintenance_schedules_organization_id", "organization_id"),
        Index("ix_maintenance_schedules_hospital_id", "hospital_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("hospitals.id", ondelete="RESTRICT"))
    device_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("devices.id", ondelete="RESTRICT"))
    maintenance_type_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("maintenance_types.id", ondelete="RESTRICT"))
    frequency_days: Mapped[int] = mapped_column(Integer)
    next_due_date: Mapped[date] = mapped_column(Date)
    last_performed_date: Mapped[Optional[date]] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    # selectin (as for tickets): one extra SELECT per page, never per row, and no joins in paged queries
    device: Mapped[Device] = relationship(lazy="selectin")
    maintenance_type: Mapped[MaintenanceType] = relationship(lazy="selectin")


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    __table_args__ = (
        # ticket_id and schedule_id have NO single-column foreign keys in the database: only these
        # composite ones, which also tie the ticket / schedule to the record's device (and type).
        ForeignKeyConstraint(
            ["ticket_id", "device_id"], ["maintenance_tickets.id", "maintenance_tickets.device_id"],
            name="fk_record_ticket_same_device", ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["schedule_id", "device_id", "maintenance_type_id"],
            ["maintenance_schedules.id", "maintenance_schedules.device_id", "maintenance_schedules.maintenance_type_id"],
            name="fk_record_schedule_same_device_and_type", ondelete="RESTRICT",
        ),
        # company visits (0009): the contract's own company, and a device the contract lists
        ForeignKeyConstraint(["company_id", "organization_id"],
                             ["maintenance_companies.id", "maintenance_companies.organization_id"],
                             name="fk_record_company_same_organization", ondelete="RESTRICT"),
        ForeignKeyConstraint(["contract_id", "company_id"], ["maintenance_contracts.id", "maintenance_contracts.company_id"],
                             name="fk_record_contract_company", ondelete="RESTRICT"),
        ForeignKeyConstraint(["contract_id", "device_id"], ["contract_devices.contract_id", "contract_devices.device_id"],
                             name="fk_record_contract_device", ondelete="RESTRICT"),
        CheckConstraint("company_id IS NOT NULL OR (contract_id IS NULL AND external_technician IS NULL)",
                        name="ck_record_external_needs_company"),
        Index("ix_records_contract_id", "contract_id"),
        Index("ix_records_company_id", "company_id"),
        Index("ix_records_organization_id", "organization_id"),
        Index("ix_records_hospital_id", "hospital_id"),
        Index("ix_records_device_id", "device_id"),
        Index("ix_records_maintenance_type_id", "maintenance_type_id"),
        Index("ix_records_ticket_id", "ticket_id"),
        Index("ix_records_schedule_id", "schedule_id"),
        Index("ix_records_performed_by", "performed_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("hospitals.id", ondelete="RESTRICT"))
    device_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("devices.id", ondelete="RESTRICT"))
    maintenance_type_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("maintenance_types.id", ondelete="RESTRICT"))
    ticket_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    schedule_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    performed_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    contract_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    company_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    external_technician: Mapped[Optional[str]] = mapped_column(String(255))
    description: Mapped[str] = mapped_column(Text)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    device: Mapped[Device] = relationship(lazy="selectin")
    maintenance_type: Mapped[MaintenanceType] = relationship(lazy="selectin")
    performer: Mapped[User] = relationship(lazy="selectin", foreign_keys=[performed_by])
    contract: Mapped[Optional[MaintenanceContract]] = relationship(
        lazy="selectin", viewonly=True, foreign_keys=[contract_id],
        primaryjoin=lambda: MaintenanceContract.id == MaintenanceRecord.contract_id)
    company: Mapped[Optional[MaintenanceCompany]] = relationship(
        lazy="selectin", viewonly=True, foreign_keys=[company_id],
        primaryjoin=lambda: MaintenanceCompany.id == MaintenanceRecord.company_id)
    # B5: parts used (maintenance_parts). Read-only here: usage is written by app/services/part_usage.py
    # under stock row locks, and the database trigger adjusts the stock.
    parts_used: Mapped[List[MaintenancePart]] = relationship(
        lazy="selectin", viewonly=True, order_by=lambda: (MaintenancePart.created_at, MaintenancePart.id))
