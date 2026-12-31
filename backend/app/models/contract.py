"""Maintenance contracts: exact mirrors of the tables of migration 0009 (see it for what the database guarantees).

The status is never stored: app/core/contract_status.py derives it from the dates."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, FetchedValue, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric,
    String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import ContractType
from app.models.base import Base
from app.models.company import MaintenanceCompany
from app.models.device import Device, _pg_enum
from app.models.hospital import Hospital


def _pk():
    return mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))


class ContractDevice(Base):
    """A device listed in a contract. removed_at: no longer covered (the row stays for its old visits)."""
    __tablename__ = "contract_devices"
    __table_args__ = (
        ForeignKeyConstraint(["contract_id", "hospital_id"], ["maintenance_contracts.id", "maintenance_contracts.hospital_id"],
                             name="fk_contract_device_contract_hospital", ondelete="RESTRICT"),
        ForeignKeyConstraint(["device_id", "hospital_id"], ["devices.id", "devices.hospital_id"],
                             name="fk_contract_device_same_hospital", ondelete="RESTRICT"),
        UniqueConstraint("contract_id", "device_id", name="uq_contract_device"),
        Index("ix_contract_devices_device_id", "device_id"),
    )

    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    device_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    removed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    device: Mapped[Device] = relationship(lazy="selectin", foreign_keys=[device_id],
                                          primaryjoin=lambda: Device.id == ContractDevice.device_id, viewonly=True)


class ContractAmendment(Base):
    __tablename__ = "contract_amendments"
    __table_args__ = (
        UniqueConstraint("contract_id", "number", name="uq_amendment_contract_number"),
        CheckConstraint("number > 0", name="ck_amendment_number_positive"),
    )

    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    contract_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("maintenance_contracts.id", ondelete="RESTRICT"))
    number: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    changes: Mapped[Any] = mapped_column(JSONB)
    signed_date: Mapped[date] = mapped_column(Date)
    first_party_name: Mapped[str] = mapped_column(String(255))
    first_party_title: Mapped[Optional[str]] = mapped_column(String(255))
    second_party_name: Mapped[str] = mapped_column(String(255))
    second_party_title: Mapped[Optional[str]] = mapped_column(String(255))
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())


class MaintenanceContract(Base):
    __tablename__ = "maintenance_contracts"
    __table_args__ = (
        ForeignKeyConstraint(["hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                             name="fk_contract_hospital_same_organization", ondelete="RESTRICT"),
        ForeignKeyConstraint(["company_id", "organization_id"],
                             ["maintenance_companies.id", "maintenance_companies.organization_id"],
                             name="fk_contract_company_same_organization", ondelete="RESTRICT"),
        UniqueConstraint("hospital_id", "contract_number", name="uq_contract_hospital_number"),
        UniqueConstraint("id", "hospital_id", name="uq_contract_id_hospital"),
        UniqueConstraint("id", "company_id", name="uq_contract_id_company"),
        CheckConstraint("end_date >= start_date", name="ck_contract_end_after_start"),
        CheckConstraint("value IS NULL OR value >= 0", name="ck_contract_value_non_negative"),
        CheckConstraint("(preventive_visits_per_year IS NULL OR preventive_visits_per_year >= 0) "
                        "AND (response_time_hours IS NULL OR response_time_hours > 0) "
                        "AND (repair_time_hours IS NULL OR repair_time_hours > 0) AND renewal_notice_days >= 0",
                        name="ck_contract_terms_valid"),
        CheckConstraint("(signed_date IS NULL AND first_party_name IS NULL AND second_party_name IS NULL) OR "
                        "(signed_date IS NOT NULL AND first_party_name IS NOT NULL AND second_party_name IS NOT NULL)",
                        name="ck_contract_signed_completely"),
        CheckConstraint("(cancelled_at IS NULL) = (cancel_reason IS NULL)", name="ck_contract_cancel_has_reason"),
        CheckConstraint("protocol_language IN ('ar', 'en')", name="ck_contract_protocol_language"),
        Index("ix_contracts_organization_id", "organization_id"),
        Index("ix_contracts_company_id", "company_id"),
        Index("ix_contracts_end_date", "end_date"),
    )

    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    company_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    contract_number: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(255))
    contract_type: Mapped[ContractType] = mapped_column(_pg_enum(ContractType, "contract_type"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    value: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'EGP'"))
    payment_terms: Mapped[Optional[str]] = mapped_column(Text)
    preventive_visits_per_year: Mapped[Optional[int]] = mapped_column(Integer)
    response_time_hours: Mapped[Optional[int]] = mapped_column(Integer)
    repair_time_hours: Mapped[Optional[int]] = mapped_column(Integer)
    parts_included: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    exclusions: Mapped[Optional[str]] = mapped_column(Text)
    penalties: Mapped[Optional[str]] = mapped_column(Text)
    renewal_notice_days: Mapped[int] = mapped_column(Integer, server_default=text("30"))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    protocol_language: Mapped[str] = mapped_column(String(2), server_default=text("'ar'"))
    protocol_clauses: Mapped[Optional[Any]] = mapped_column(JSONB(none_as_null=True))
    signed_date: Mapped[Optional[date]] = mapped_column(Date)
    first_party_name: Mapped[Optional[str]] = mapped_column(String(255))
    first_party_title: Mapped[Optional[str]] = mapped_column(String(255))
    second_party_name: Mapped[Optional[str]] = mapped_column(String(255))
    second_party_title: Mapped[Optional[str]] = mapped_column(String(255))
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    company: Mapped[MaintenanceCompany] = relationship(
        lazy="selectin", viewonly=True, foreign_keys=[company_id],
        primaryjoin=lambda: MaintenanceCompany.id == MaintenanceContract.company_id)
    hospital: Mapped[Hospital] = relationship(
        lazy="selectin", viewonly=True, foreign_keys=[hospital_id],
        primaryjoin=lambda: Hospital.id == MaintenanceContract.hospital_id)


class ContractProtocolTemplate(Base):
    """The organization's own clauses; no row = the built-in ones (app/services/protocol_clauses.py)."""
    __tablename__ = "contract_protocol_templates"
    __table_args__ = (UniqueConstraint("organization_id", name="uq_protocol_template_organization"),)

    id: Mapped[uuid.UUID] = _pk()
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    clauses: Mapped[Any] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())
