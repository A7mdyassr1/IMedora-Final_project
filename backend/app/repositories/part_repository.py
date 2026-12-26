"""Spare parts catalog, hospital stock and part usage (B5 CP1/CP2).

Scope: `part_inventory` carries organization_id and hospital_id, so the caller's DEVICE scope
(AccessScope.device_hospital_id: own hospital for engineers / technicians, None = organization for
admins) becomes plain WHERE clauses, exactly like maintenance records and schedules. Usage rows
(`maintenance_parts`) have no hospital of their own: they are scoped through their maintenance
record. The parts catalog is global (no scope), like the device catalog.

Stock rows are locked with SELECT ... FOR UPDATE (only the part_inventory row: no joins) by every
writer, always in part_id order when several are locked at once, so concurrent writers queue
instead of deadlocking.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.enums import StockStatus
from app.models.audit_log import AuditLog
from app.models.maintenance import MaintenanceRecord
from app.models.part import MaintenancePart, Part, PartDeviceModel, PartInventory, StockCount, StockMovement
from app.repositories.pagination import paginate

INVENTORY_SORT = {"part_name": Part.name, "part_number": Part.part_number,
                  "quantity_on_hand": PartInventory.quantity_on_hand, "updated_at": PartInventory.updated_at,
                  "average_cost": PartInventory.average_cost,
                  "value": func.round(PartInventory.quantity_on_hand * PartInventory.average_cost, 2)}
IS_LOW = and_(PartInventory.reorder_threshold.is_not(None), PartInventory.quantity_on_hand <= PartInventory.reorder_threshold)
STATUS = {StockStatus.OUT_OF_STOCK: PartInventory.quantity_on_hand == 0,
          StockStatus.LOW_STOCK: and_(PartInventory.quantity_on_hand > 0, IS_LOW),
          StockStatus.AVAILABLE: and_(PartInventory.quantity_on_hand > 0, func.coalesce(PartInventory.quantity_on_hand > PartInventory.reorder_threshold, True))}
UNPRICED = and_(PartInventory.quantity_on_hand > 0, PartInventory.average_cost.is_(None))
USAGE_SORT = {"performed_at": MaintenanceRecord.performed_at, "created_at": MaintenancePart.created_at}


@dataclass
class InventoryFilters:
    hospital_id: Optional[uuid.UUID] = None
    part_id: Optional[uuid.UUID] = None
    low_stock: bool = False          # at or below the reorder threshold
    q: Optional[str] = None          # part name or part number contains
    category: Optional[str] = None
    manufacturer_id: Optional[uuid.UUID] = None
    status: Optional[str] = None     # available, low_stock, out_of_stock
    place: Optional[str] = None      # store, shelf or bin contains
    unpriced: bool = False           # stock on hand without a price


@dataclass
class MovementFilters:
    hospital_id: Optional[uuid.UUID] = None
    inventory_id: Optional[uuid.UUID] = None
    part_id: Optional[uuid.UUID] = None
    kinds: Optional[List[str]] = None
    supplier_id: Optional[uuid.UUID] = None
    category: Optional[str] = None
    q: Optional[str] = None
    created_from: Optional[datetime] = None   # inclusive
    created_to: Optional[datetime] = None     # exclusive


@dataclass
class UsageFilters:
    part_id: Optional[uuid.UUID] = None
    hospital_id: Optional[uuid.UUID] = None
    device_id: Optional[uuid.UUID] = None
    ticket_id: Optional[uuid.UUID] = None
    maintenance_record_id: Optional[uuid.UUID] = None
    performed_from: Optional[datetime] = None   # inclusive, record's work time
    performed_to: Optional[datetime] = None     # exclusive


def _like(q: str) -> str:
    escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _inventory_scope(scope: AccessScope) -> list:
    conditions = [PartInventory.organization_id == scope.organization_id]
    if scope.device_hospital_id is not None:
        conditions.append(PartInventory.hospital_id == scope.device_hospital_id)
    return conditions


def _named(q: str):
    pattern = _like(q)
    return or_(*(c.ilike(pattern, escape="\\") for c in (Part.name, Part.name_en, Part.part_number)))


def _filters(f: InventoryFilters) -> list:
    out = []
    if f.hospital_id is not None:
        out.append(PartInventory.hospital_id == f.hospital_id)
    if f.part_id is not None:
        out.append(PartInventory.part_id == f.part_id)
    if f.low_stock:
        out.append(IS_LOW)
    if f.category:
        out.append(Part.category == f.category)
    if f.manufacturer_id is not None:
        out.append(Part.manufacturer_id == f.manufacturer_id)
    if f.status:
        out.append(STATUS[f.status])
    if f.unpriced:
        out.append(UNPRICED)
    if f.place and f.place.strip():
        pattern = _like(f.place)
        out.append(or_(*(c.ilike(pattern, escape="\\") for c in (PartInventory.store, PartInventory.shelf, PartInventory.bin))))
    if f.q and f.q.strip():
        out.append(_named(f.q))
    return out


def _record_scope(scope: AccessScope) -> list:
    conditions = [MaintenanceRecord.organization_id == scope.organization_id]
    if scope.device_hospital_id is not None:
        conditions.append(MaintenanceRecord.hospital_id == scope.device_hospital_id)
    return conditions


class PartRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, obj):
        self.db.add(obj)
        self.db.flush()
        return obj

    # ---- catalog (global) ---------------------------------------------------------------------------
    def get_part(self, part_id: uuid.UUID, for_update: bool = False) -> Optional[Part]:
        stmt = select(Part).where(Part.id == part_id)
        if for_update:
            stmt = stmt.with_for_update(of=Part)
        return self.db.scalars(stmt.execution_options(populate_existing=True)).first()

    def parts_by_id(self, part_ids: Iterable[uuid.UUID]) -> Dict[uuid.UUID, Part]:
        ids = set(part_ids)
        if not ids:
            return {}
        return {p.id: p for p in self.db.scalars(select(Part).where(Part.id.in_(ids)))}

    def part_by_number(self, part_number: str) -> Optional[Part]:
        return self.db.scalar(select(Part).where(func.upper(Part.part_number) == part_number.upper()))

    def list_parts(self, q: Optional[str], page: int, page_size: int, category: Optional[str] = None,
                   manufacturer_id: Optional[uuid.UUID] = None, is_active: Optional[bool] = None,
                   device_model_id: Optional[uuid.UUID] = None) -> Tuple[List[Part], int]:
        stmt = select(Part)
        if q and q.strip():
            stmt = stmt.where(_named(q))
        if category:
            stmt = stmt.where(Part.category == category)
        if manufacturer_id is not None:
            stmt = stmt.where(Part.manufacturer_id == manufacturer_id)
        if is_active is not None:
            stmt = stmt.where(Part.is_active.is_(is_active))
        if device_model_id is not None:
            stmt = stmt.where(Part.id.in_(select(PartDeviceModel.part_id).where(PartDeviceModel.device_model_id == device_model_id)))
        return paginate(self.db, stmt.order_by(Part.name, Part.part_number, Part.id), page, page_size)

    # ---- stock --------------------------------------------------------------------------------------
    def get_inventory(self, scope: AccessScope, inventory_id: uuid.UUID, for_update: bool = False) -> Optional[PartInventory]:
        stmt = select(PartInventory).where(PartInventory.id == inventory_id, *_inventory_scope(scope))
        if for_update:
            stmt = stmt.with_for_update(of=PartInventory)
        return self.db.scalars(stmt.execution_options(populate_existing=True)).first()

    def stock_for(self, hospital_id: uuid.UUID, part_id: uuid.UUID) -> Optional[PartInventory]:
        return self.db.scalar(select(PartInventory).where(PartInventory.hospital_id == hospital_id,
                                                          PartInventory.part_id == part_id))

    def lock_stock(self, hospital_id: uuid.UUID, part_ids: Iterable[uuid.UUID]) -> Dict[uuid.UUID, PartInventory]:
        """Lock the hospital's stock rows of these parts (in part_id order) and return them, freshly
        read, by part_id. Parts the hospital does not stock are simply absent from the result."""
        ids = sorted(set(part_ids))
        if not ids:
            return {}
        rows = self.db.scalars(
            select(PartInventory)
            .where(PartInventory.hospital_id == hospital_id, PartInventory.part_id.in_(ids))
            .order_by(PartInventory.part_id)
            .with_for_update(of=PartInventory)
            .execution_options(populate_existing=True)
        ).all()
        return {row.part_id: row for row in rows}

    def refresh(self, obj) -> None:
        """Re-read a row after a database trigger changed it in this transaction."""
        self.db.refresh(obj)

    def list_inventory(self, scope: AccessScope, f: InventoryFilters, sort: str, descending: bool, page: int,
                       page_size: int) -> Tuple[List[PartInventory], int]:
        stmt = select(PartInventory).join(Part, Part.id == PartInventory.part_id).where(*_inventory_scope(scope), *_filters(f))
        column = INVENTORY_SORT[sort]
        stmt = stmt.order_by((column.desc() if descending else column.asc()).nulls_last(), PartInventory.id)
        return paginate(self.db, stmt, page, page_size)

    def inventory_totals(self, scope: AccessScope, f: InventoryFilters) -> Dict[str, Any]:
        """Over every row the filters match. The value adds up the same rounded line values the list shows."""
        def count(condition):
            return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)
        row = self.db.execute(
            select(func.count(), *(count(STATUS[s]) for s in (StockStatus.AVAILABLE, StockStatus.LOW_STOCK, StockStatus.OUT_OF_STOCK)),
                   func.coalesce(func.sum(PartInventory.quantity_on_hand), 0), func.coalesce(func.sum(INVENTORY_SORT["value"]), 0),
                   count(UNPRICED))
            .select_from(PartInventory).join(Part, Part.id == PartInventory.part_id).where(*_inventory_scope(scope), *_filters(f))).one()
        return dict(zip(("parts", "available", "low_stock", "out_of_stock", "units", "total_value", "unpriced"),
                        (*map(int, row[:5]), Decimal(row[5]).quantize(Decimal("0.01")), int(row[6]))))

    def used_value_this_month(self, scope: AccessScope, f: InventoryFilters) -> Decimal:
        """Cost of the parts used in maintenance since the first of this month, less what was given back."""
        value = self.db.scalar(
            select(func.coalesce(func.sum(func.round(-StockMovement.quantity_change * StockMovement.unit_cost, 2)), 0))
            .join(PartInventory, PartInventory.id == StockMovement.inventory_id).join(Part, Part.id == PartInventory.part_id)
            .where(*_inventory_scope(scope), *_filters(f), StockMovement.kind.in_(("usage", "usage_change", "usage_return")),
                   StockMovement.created_at >= func.date_trunc("month", func.now())))
        return Decimal(value).quantize(Decimal("0.01"))

    def to_buy(self, scope: AccessScope, f: InventoryFilters) -> List[PartInventory]:
        return list(self.db.scalars(
            select(PartInventory).join(Part, Part.id == PartInventory.part_id)
            .where(*_inventory_scope(scope), *_filters(f), IS_LOW, Part.is_active.is_(True))
            .order_by(PartInventory.hospital_id, Part.name, PartInventory.id)))

    def last_purchase_prices(self, inventory_ids: List[uuid.UUID]) -> Dict[uuid.UUID, Decimal]:
        m = StockMovement
        return dict(self.db.execute(
            select(m.inventory_id, m.unit_cost).distinct(m.inventory_id)
            .where(m.inventory_id.in_(inventory_ids), m.kind == "restock", m.unit_cost.is_not(None))
            .order_by(m.inventory_id, m.received_on.desc().nulls_last(), m.created_at.desc())).tuples().all()) if inventory_ids else {}

    def device_parts_cost(self, device_id: uuid.UUID) -> Tuple[Decimal, int, int]:
        """(total of the priced lines, lines, lines without a price)."""
        mp = MaintenancePart
        value, lines, unpriced = self.db.execute(
            select(func.coalesce(func.sum(func.round(mp.quantity * mp.unit_cost, 2)), 0), func.count(),
                   func.count().filter(mp.unit_cost.is_(None)))
            .select_from(mp).join(MaintenanceRecord, MaintenanceRecord.id == mp.maintenance_record_id)
            .where(MaintenanceRecord.device_id == device_id)).one()
        return Decimal(value).quantize(Decimal("0.01")), lines, unpriced

    def ensure_stock_row(self, organization_id: uuid.UUID, hospital_id: uuid.UUID, part_id: uuid.UUID) -> bool:
        """Adds an empty stock row unless the hospital already has one. True when it was added."""
        return self.db.execute(insert(PartInventory).values(organization_id=organization_id, hospital_id=hospital_id, part_id=part_id)
                        .on_conflict_do_nothing(constraint="uq_inventory_hospital_part")).rowcount == 1

    def lock_part_rows(self, part_id: uuid.UUID, hospital_ids: Iterable[uuid.UUID]) -> Dict[uuid.UUID, PartInventory]:
        """One part's stock rows at several hospitals, locked in hospital order, by hospital."""
        rows = self.db.scalars(select(PartInventory).where(PartInventory.part_id == part_id, PartInventory.hospital_id.in_(list(hospital_ids)))
                               .order_by(PartInventory.hospital_id).with_for_update(of=PartInventory)
                               .execution_options(populate_existing=True)).all()
        return {row.hospital_id: row for row in rows}

    def list_movements(self, scope: AccessScope, f: MovementFilters, descending: bool, page: int,
                       page_size: int) -> Tuple[List[StockMovement], int]:
        m = StockMovement
        stmt = select(m).join(Part, Part.id == m.part_id).where(m.organization_id == scope.organization_id)
        if scope.device_hospital_id is not None:
            stmt = stmt.where(m.hospital_id == scope.device_hospital_id)
        for column, value in ((m.hospital_id, f.hospital_id), (m.inventory_id, f.inventory_id), (m.part_id, f.part_id),
                              (m.supplier_id, f.supplier_id), (Part.category, f.category or None)):
            if value is not None:
                stmt = stmt.where(column == value)
        if f.kinds:
            stmt = stmt.where(m.kind.in_(f.kinds))
        if f.q and f.q.strip():
            stmt = stmt.where(_named(f.q))
        if f.created_from:
            stmt = stmt.where(m.created_at >= f.created_from)
        if f.created_to:
            stmt = stmt.where(m.created_at < f.created_to)
        order = (m.created_at.desc(), m.id.desc()) if descending else (m.created_at, m.id)
        return paginate(self.db, stmt.order_by(*order), page, page_size)

    # ---- stock counts -------------------------------------------------------------------------------
    def get_count(self, scope: AccessScope, count_id: uuid.UUID, for_update: bool = False) -> Optional[StockCount]:
        stmt = select(StockCount).where(StockCount.id == count_id, *self._count_scope(scope))
        if for_update:
            stmt = stmt.with_for_update(of=StockCount)
        return self.db.scalars(stmt.execution_options(populate_existing=True)).first()

    @staticmethod
    def _count_scope(scope: AccessScope) -> list:
        return [StockCount.organization_id == scope.organization_id,
                *([StockCount.hospital_id == scope.device_hospital_id] if scope.device_hospital_id is not None else [])]

    def list_counts(self, scope: AccessScope, hospital_id: Optional[uuid.UUID], status: Optional[str], page: int,
                    page_size: int) -> Tuple[List[StockCount], int]:
        stmt = select(StockCount).where(*self._count_scope(scope))
        if hospital_id is not None:
            stmt = stmt.where(StockCount.hospital_id == hospital_id)
        if status:
            stmt = stmt.where(StockCount.status == status)
        return paginate(self.db, stmt.order_by(StockCount.created_at.desc(), StockCount.id), page, page_size)

    def lock_rows(self, hospital_id: uuid.UUID, inventory_ids: Iterable[uuid.UUID]) -> Dict[uuid.UUID, PartInventory]:
        """Stock rows of one hospital by id, locked in part_id order like every other writer."""
        rows = self.db.scalars(select(PartInventory).where(PartInventory.hospital_id == hospital_id, PartInventory.id.in_(list(inventory_ids)))
                               .order_by(PartInventory.part_id).with_for_update(of=PartInventory)
                               .execution_options(populate_existing=True)).all()
        return {row.id: row for row in rows}

    def movement_rows(self, inventory: PartInventory) -> List[AuditLog]:
        """Audit rows of one stock row, oldest first (index ix_audit_logs_table_record)."""
        return list(self.db.scalars(
            select(AuditLog)
            .where(AuditLog.table_name == PartInventory.__tablename__, AuditLog.record_id == inventory.id)
            .order_by(AuditLog.created_at, AuditLog.id)
        ))

    # ---- usage --------------------------------------------------------------------------------------
    def usage_for_record(self, record_id: uuid.UUID) -> List[MaintenancePart]:
        return list(self.db.scalars(
            select(MaintenancePart).where(MaintenancePart.maintenance_record_id == record_id)
            .order_by(MaintenancePart.created_at, MaintenancePart.id)
            .execution_options(populate_existing=True)
        ))

    def usage_line(self, record_id: uuid.UUID, part_id: uuid.UUID, for_update: bool = False) -> Optional[MaintenancePart]:
        stmt = select(MaintenancePart).where(MaintenancePart.maintenance_record_id == record_id,
                                             MaintenancePart.part_id == part_id)
        if for_update:
            stmt = stmt.with_for_update(of=MaintenancePart)
        return self.db.scalars(stmt.execution_options(populate_existing=True)).first()

    def delete(self, obj) -> None:
        self.db.delete(obj)
        self.db.flush()

    def list_usage(self, scope: AccessScope, f: UsageFilters, sort: str, descending: bool, page: int,
                   page_size: int) -> Tuple[List[Tuple[MaintenancePart, MaintenanceRecord]], int]:
        stmt = (select(MaintenancePart, MaintenanceRecord)
                .join(MaintenanceRecord, MaintenanceRecord.id == MaintenancePart.maintenance_record_id)
                .where(*_record_scope(scope)))
        for column, value in ((MaintenancePart.part_id, f.part_id), (MaintenanceRecord.hospital_id, f.hospital_id),
                              (MaintenanceRecord.device_id, f.device_id), (MaintenanceRecord.ticket_id, f.ticket_id),
                              (MaintenancePart.maintenance_record_id, f.maintenance_record_id)):
            if value is not None:
                stmt = stmt.where(column == value)
        if f.performed_from:
            stmt = stmt.where(MaintenanceRecord.performed_at >= f.performed_from)
        if f.performed_to:
            stmt = stmt.where(MaintenanceRecord.performed_at < f.performed_to)
        column = USAGE_SORT[sort]
        stmt = stmt.order_by(column.desc() if descending else column.asc(), MaintenancePart.id)
        total = self.db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
        rows = self.db.execute(stmt.limit(page_size).offset((page - 1) * page_size)).all()
        return [(row[0], row[1]) for row in rows], total
