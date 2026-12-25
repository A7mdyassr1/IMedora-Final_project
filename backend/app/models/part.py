"""Spare parts (B5) - exact mirrors of migrations 0003_phase3_parts (+ the 0006 index), 0011 and 0012.

Database rules these mirrors declare (enforced by PostgreSQL, not re-implemented here):
- `parts` is a GLOBAL catalog (no organization / hospital), like the device catalog;
  `part_number` is unique across the whole database (parts_part_number_key).
- `part_inventory` is one stock row per (hospital, part) (uq_inventory_hospital_part) and can
  never go below zero (ck_inventory_quantity_non_negative).
- `maintenance_parts` is the usage of a part in a maintenance record (one row per record and part,
  uq_record_part; quantity > 0). The trigger `trg_maintenance_parts_adjust_inventory` keeps
  `part_inventory.quantity_on_hand` in step with it: INSERT subtracts, UPDATE of quantity applies
  the difference, DELETE gives the quantity back. Using a part at a hospital that has no stock row
  for it raises P0001; using more than is on hand violates the CHECK above (23514).
  The backend NEVER writes quantity_on_hand for usage itself: it locks the stock row, checks, and
  lets the trigger do the arithmetic (B5 CP2).
- `part_inventory.average_cost` is the weighted average cost of one unit at that hospital (NULL = no known price,
  never zero). Only the backend calculates it (app/services/stock_costs.py).
- `stock_movements` is append-only: one row per quantity change (and one for an opening cost).
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, FetchedValue, ForeignKey, ForeignKeyConstraint, Index, Integer, Numeric, String,
    Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.enums import StockStatus
from app.models.base import Base
from app.models.catalog import DeviceModel, Manufacturer
from app.models.company import MaintenanceCompany
from app.models.hospital import Hospital


PART_CATEGORIES = ("battery", "cable", "consumable", "display", "electronic", "filter", "mechanical", "power", "sensor",
                   "tubing", "other")


def _in(column: str, values) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Part(Base):
    __tablename__ = "parts"
    __table_args__ = (
        CheckConstraint(_in("category", PART_CATEGORIES), name="ck_part_category"),
        Index("ix_parts_manufacturer_id", "manufacturer_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    name: Mapped[str] = mapped_column(String(255))
    part_number: Mapped[str] = mapped_column(String(100), unique=True)  # parts_part_number_key
    unit: Mapped[str] = mapped_column(String(20), server_default=text("'piece'"))
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())
    name_en: Mapped[Optional[str]] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(30), server_default=text("'other'"))
    manufacturer_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("manufacturers.id", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    manufacturer: Mapped[Optional[Manufacturer]] = relationship(lazy="selectin")
    device_models: Mapped[List[DeviceModel]] = relationship(secondary="part_device_models", lazy="selectin", viewonly=True,
                                                            order_by=DeviceModel.name)
    photos: Mapped[List["PartPhoto"]] = relationship(lazy="selectin", viewonly=True,
                                                     order_by=lambda: (PartPhoto.is_main.desc(), PartPhoto.created_at, PartPhoto.id))

    @property
    def main_photo_id(self) -> Optional[uuid.UUID]:
        return self.photos[0].id if self.photos else None


class PartDeviceModel(Base):
    """A device model the part fits."""
    __tablename__ = "part_device_models"
    __table_args__ = (UniqueConstraint("part_id", "device_model_id", name="uq_part_device_model"),
                      Index("ix_part_device_models_device_model_id", "device_model_id"))

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    part_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("parts.id", ondelete="CASCADE"))
    device_model_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("device_models.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PartPhoto(Base):
    __tablename__ = "part_photos"
    __table_args__ = (Index("ix_part_photos_part_id", "part_id"),
                      Index("uq_part_main_photo", "part_id", unique=True, postgresql_where=text("is_main")))

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    part_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("parts.id", ondelete="CASCADE"))
    file_url: Mapped[str] = mapped_column(String(500))  # internal storage reference
    is_main: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PartInventory(Base):
    __tablename__ = "part_inventory"
    __table_args__ = (
        UniqueConstraint("hospital_id", "part_id", name="uq_inventory_hospital_part"),
        CheckConstraint("quantity_on_hand >= 0", name="ck_inventory_quantity_non_negative"),
        CheckConstraint("reorder_threshold IS NULL OR reorder_threshold >= 0", name="ck_inventory_reorder_non_negative"),
        CheckConstraint("target_quantity IS NULL OR (target_quantity > 0 AND target_quantity >= COALESCE(reorder_threshold, 0))",
                        name="ck_inventory_target_not_below_minimum"),
        CheckConstraint("(target_price IS NULL OR target_price > 0) AND (average_cost IS NULL OR average_cost > 0)",
                        name="ck_inventory_prices_positive"),
        UniqueConstraint("id", "hospital_id", name="uq_inventory_id_hospital"),
        Index("ix_inventory_organization_id", "organization_id"),
        Index("ix_part_inventory_part_id", "part_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("hospitals.id", ondelete="RESTRICT"))
    part_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("parts.id", ondelete="RESTRICT"))
    quantity_on_hand: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    reorder_threshold: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    target_quantity: Mapped[Optional[int]] = mapped_column(Integer)
    target_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2))
    average_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'EGP'"))
    store: Mapped[Optional[str]] = mapped_column(String(100))
    shelf: Mapped[Optional[str]] = mapped_column(String(50))
    bin: Mapped[Optional[str]] = mapped_column(String(50))
    low_notified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))  # cleared by a restock

    # selectin, as everywhere in B4/B5: one extra SELECT per page, never one per row
    part: Mapped[Part] = relationship(lazy="selectin")
    hospital: Mapped[Hospital] = relationship(lazy="selectin")

    @property
    def is_low_stock(self) -> bool:
        """At or below the reorder threshold (no threshold = never low)."""
        return self.reorder_threshold is not None and self.quantity_on_hand <= self.reorder_threshold

    @property
    def status(self) -> StockStatus:
        """Always one of the three; repositories/part_repository.py has the same rules in SQL."""
        if self.quantity_on_hand == 0:
            return StockStatus.OUT_OF_STOCK
        return StockStatus.LOW_STOCK if self.is_low_stock else StockStatus.AVAILABLE


class MaintenancePart(Base):
    __tablename__ = "maintenance_parts"
    __table_args__ = (
        UniqueConstraint("maintenance_record_id", "part_id", name="uq_record_part"),
        CheckConstraint("quantity > 0", name="ck_maintenance_parts_quantity_positive"),
        CheckConstraint("unit_cost IS NULL OR unit_cost > 0", name="ck_maintenance_parts_unit_cost_positive"),
        Index("ix_maintenance_parts_part_id", "part_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    maintenance_record_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("maintenance_records.id", ondelete="CASCADE"))
    part_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("parts.id", ondelete="RESTRICT"))
    quantity: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))  # average cost at the moment of use

    part: Mapped[Part] = relationship(lazy="selectin")


COUNT_STATUSES = ("draft", "approved", "cancelled")
MOVEMENT_KINDS = ("opening", "opening_cost", "restock", "usage", "usage_change", "usage_return", "loss", "correction",
                  "transfer_out", "transfer_in")


class StockCount(Base):
    __tablename__ = "stock_counts"
    __table_args__ = (
        ForeignKeyConstraint(["hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                             name="fk_stock_count_hospital_same_organization", ondelete="RESTRICT"),
        UniqueConstraint("id", "hospital_id", name="uq_stock_count_id_hospital"),
        CheckConstraint(_in("status", COUNT_STATUSES), name="ck_stock_count_status"),
        CheckConstraint("(status = 'approved') = (approved_by IS NOT NULL) AND (approved_by IS NULL) = (approved_at IS NULL)",
                        name="ck_stock_count_approval"),
        Index("ix_stock_counts_organization_created", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"))
    note: Mapped[Optional[str]] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue())

    hospital: Mapped[Hospital] = relationship(lazy="selectin", viewonly=True)
    lines: Mapped[List["StockCountLine"]] = relationship(lazy="selectin", viewonly=True)


class StockCountLine(Base):
    __tablename__ = "stock_count_lines"
    __table_args__ = (
        ForeignKeyConstraint(["stock_count_id", "hospital_id"], ["stock_counts.id", "stock_counts.hospital_id"],
                             name="fk_count_line_count_hospital", ondelete="CASCADE"),
        ForeignKeyConstraint(["inventory_id", "hospital_id"], ["part_inventory.id", "part_inventory.hospital_id"],
                             name="fk_count_line_inventory_hospital", ondelete="RESTRICT"),
        UniqueConstraint("stock_count_id", "inventory_id", name="uq_count_line_inventory"),
        CheckConstraint("system_quantity >= 0 AND counted_quantity >= 0", name="ck_count_line_quantities"),
        Index("ix_stock_count_lines_inventory_id", "inventory_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    stock_count_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    inventory_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    system_quantity: Mapped[int] = mapped_column(Integer)   # on hand when the count was entered
    counted_quantity: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))  # average cost then

    inventory: Mapped[PartInventory] = relationship(lazy="selectin", viewonly=True)


class StockMovement(Base):
    __tablename__ = "stock_movements"
    __table_args__ = (
        ForeignKeyConstraint(["inventory_id", "hospital_id"], ["part_inventory.id", "part_inventory.hospital_id"],
                             name="fk_movement_inventory_hospital", ondelete="RESTRICT"),
        ForeignKeyConstraint(["supplier_id", "organization_id"], ["maintenance_companies.id", "maintenance_companies.organization_id"],
                             name="fk_movement_supplier_same_organization", ondelete="RESTRICT"),
        ForeignKeyConstraint(["other_hospital_id", "organization_id"], ["hospitals.id", "hospitals.organization_id"],
                             name="fk_movement_other_hospital_same_organization", ondelete="RESTRICT"),
        CheckConstraint(_in("kind", MOVEMENT_KINDS), name="ck_movement_kind"),
        CheckConstraint("quantity_before >= 0 AND quantity_after >= 0 AND quantity_after = quantity_before + quantity_change",
                        name="ck_movement_quantities"),
        CheckConstraint("(kind = 'opening_cost') = (quantity_change = 0)", name="ck_movement_changes_quantity"),
        CheckConstraint("(unit_cost IS NULL OR unit_cost > 0) AND (average_after IS NULL OR average_after > 0)",
                        name="ck_movement_costs_positive"),
        CheckConstraint("(kind IN ('transfer_out', 'transfer_in')) = (transfer_id IS NOT NULL) "
                        "AND (transfer_id IS NULL) = (other_hospital_id IS NULL)", name="ck_movement_transfer"),
        Index("ix_stock_movements_inventory_created", "inventory_id", "created_at"),
        Index("ix_stock_movements_organization_created", "organization_id", "created_at"),
        Index("ix_stock_movements_maintenance_record_id", "maintenance_record_id"),
        Index("ix_stock_movements_stock_count_id", "stock_count_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    organization_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"))
    hospital_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    inventory_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True))
    part_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("parts.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(20))
    quantity_change: Mapped[int] = mapped_column(Integer)
    quantity_before: Mapped[int] = mapped_column(Integer)
    quantity_after: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    average_after: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    reason: Mapped[Optional[str]] = mapped_column(String(500))
    supplier_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    invoice_number: Mapped[Optional[str]] = mapped_column(String(100))
    received_on: Mapped[Optional[date]] = mapped_column(Date)
    maintenance_record_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("maintenance_records.id", ondelete="RESTRICT"))
    transfer_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    other_hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True))
    stock_count_id: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("stock_counts.id", ondelete="RESTRICT"))
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    part: Mapped[Part] = relationship(lazy="selectin", viewonly=True)
    hospital: Mapped[Hospital] = relationship(lazy="selectin", viewonly=True, foreign_keys=[hospital_id],
                                              primaryjoin=lambda: StockMovement.hospital_id == Hospital.id)
    other_hospital: Mapped[Optional[Hospital]] = relationship(lazy="selectin", viewonly=True, foreign_keys=[other_hospital_id],
                                                              primaryjoin=lambda: StockMovement.other_hospital_id == Hospital.id)
    supplier: Mapped[Optional[MaintenanceCompany]] = relationship(lazy="selectin", viewonly=True)
