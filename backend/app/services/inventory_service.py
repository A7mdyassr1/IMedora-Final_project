"""Spare parts catalog and hospital stock (B5 CP1).

Who may do what:

    action                                technician     biomedical_engineer   admin          department_user
    ------------------------------------  -------------  --------------------  -------------  ---------------
    read the parts catalog                yes            yes                   yes            403
    create / change / delete a part       -              yes                   yes            403
    read stock, stock history             own hospital   own hospital          organization   403
    create a stock row, change settings,  -              own hospital          organization   403
      receive, correct, opening cost
    see prices, values, purchase list     -              own hospital          organization   403
      amounts (null for technicians)
    transfer between two hospitals        -              -                     organization   403

Rules:
- The parts catalog is global reference data, like the device catalog (its audit rows carry the
  acting user's organization). A part can only be deleted while nothing references it: the
  database's RESTRICT foreign keys decide (stock rows, usage) -> 409 in_use.
- One stock row per hospital and part. Out-of-scope stock rows are 404; another hospital in a
  create request gets the answer a non-existent hospital gets (400), as for devices.
- Nothing new is added to an inactive hospital and its stock cannot change (Decision 6); its data
  stays readable.
- The quantity on hand changes ONLY through: the opening quantity of a new stock row, an
  adjustment (restock > 0, or a signed correction, always with a reason), and part usage on
  maintenance records (CP2, via the database trigger). It can never go below zero: checked under
  a row lock (409 insufficient_stock), with the database CHECK as the last line of defence.
- Every change locks the stock row (SELECT ... FOR UPDATE), so concurrent restocks, corrections
  and usage are applied one after the other and none is lost.
- Money (app/services/stock_costs.py): a receipt has a purchase price and moves the weighted average cost of its
  hospital. Nobody can type the average. Stock without a known price has average_cost NULL; its cost can be
  entered once (`opening_cost`), and it must be entered before a priced receipt or transfer is mixed into it
  (409 opening_cost_required), because the average would otherwise be a guess.
- An adjustment `restock` (kept for older clients) carries no price: the units take the current average.
- A transfer changes both hospitals in one transaction, or neither. Rows are locked in (part, hospital) order.
- When a part becomes low (at or below its minimum, or empty) the hospital's engineers are notified once;
  `low_notified_at` is cleared when the stock is above the minimum again.
- `stock_movements` is the stock ledger: every quantity change adds one row, in the same transaction.
- Older stock history = the stock row's audit rows. Every quantity change writes one, in the same
  transaction, carrying a `movement` entry (kind, change, reason, maintenance record). No extra
  table is needed (no schema change); history written outside the API is reported as
  `untracked_change`.
"""
import logging
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.enums import AuditAction
from app.core.exceptions import AppError, BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.roles import Role
from app.models.hospital import Hospital
from app.models.company import MaintenanceCompany
from app.models.part import Part, PartDeviceModel, PartInventory, StockMovement
from app.models.catalog import DeviceModel, Manufacturer
from app.repositories.hospital_repository import HospitalRepository
from app.repositories.part_repository import InventoryFilters, MovementFilters, PartRepository
from app.repositories.ticket_repository import TicketRepository
from app.schemas.part import (
    Actor, InventoryAdjustment, InventoryCreate, InventoryUpdate, MovementKind, OpeningCost, PartCreate, PartUpdate, ReceiptCreate,
    StockMovement as HistoryEntry, TransferCreate,
)
from app.schemas.contract import sees_prices
from app.services.audit_service import AuditService, snapshot
from app.services.notification_service import Notifier
from app.services.device_service import DeviceService
from app.services.part_photo_service import PartPhotoService
from app.services.stock_costs import blend

logger = logging.getLogger(__name__)

STAFF = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER, Role.TECHNICIAN})
CATALOG_MANAGERS = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})


STOCK_SETTINGS = {"reorder_threshold", "target_quantity", "target_price", "store", "shelf", "bin"}
MAX_ON_HAND = 10_000_000


class ValidationFailedError(AppError):
    status_code = 422
    code = "validation_error"
    default_message = "The request is not valid."


class InsufficientStockError(ConflictError):
    code = "insufficient_stock"
    default_message = "There is not enough stock of this part."


class PartNotStockedError(ConflictError):
    code = "part_not_stocked"
    default_message = "This part is not stocked at the device's hospital, so its use cannot be recorded."


class OpeningCostRequiredError(ConflictError):
    code = "opening_cost_required"
    default_message = "The stock on hand has no price yet. Enter its opening cost first."


def require_prices(scope: AccessScope) -> None:
    require_staff(scope)
    if not sees_prices(scope):
        raise ForbiddenError("Prices are available to biomedical engineers and administrators.")


def require_staff(scope: AccessScope) -> None:
    if scope.role not in STAFF:
        raise ForbiddenError("Spare parts are available to technicians, biomedical engineers and administrators.")


def manages_hospital(scope: AccessScope, hospital_id: uuid.UUID) -> bool:
    return scope.is_admin or (scope.role is Role.BIOMEDICAL_ENGINEER and scope.hospital_id == hospital_id)


def movement(kind: MovementKind, change: int, reason: Optional[str] = None,
             maintenance_record_id: Optional[uuid.UUID] = None) -> Dict[str, Any]:
    entry: Dict[str, Any] = {"kind": kind.value, "quantity_change": change}
    if reason:
        entry["reason"] = reason
    if maintenance_record_id is not None:
        entry["maintenance_record_id"] = str(maintenance_record_id)
    return {"movement": entry}


class StockLedger:
    """Writes the audit row of a stock change (the stock history). Shared by stock adjustments
    (this module) and part usage (maintenance records, CP2) so both write the same shape.

    Movement rows are time-stamped with clock_timestamp() - the moment the row is written, while
    the stock row's lock is held - not now() (transaction start): concurrent changes queue on that
    lock, so this is the order in which they were really applied, and the history replays exactly."""

    def __init__(self, db: Session, audit: AuditService):
        self.db = db
        self.audit = audit
        self.notifier = Notifier(db, audit)

    def _write(self, actor_id: uuid.UUID, inv: PartInventory, kind: MovementKind, change: int, reason: Optional[str],
               unit_cost: Optional[Decimal], maintenance_record_id: Optional[uuid.UUID] = None, **facts: Any) -> None:
        self.db.add(StockMovement(
            organization_id=inv.organization_id, hospital_id=inv.hospital_id, inventory_id=inv.id, part_id=inv.part_id,
            kind=kind.value, quantity_change=change, quantity_before=inv.quantity_on_hand - change,
            quantity_after=inv.quantity_on_hand, unit_cost=unit_cost, average_after=inv.average_cost, reason=reason,
            maintenance_record_id=maintenance_record_id, created_by=actor_id, created_at=func.clock_timestamp(), **facts))
        self.db.flush()

    def watch(self, inv: PartInventory) -> None:
        """Notifies once when a part becomes low; ready to notify again after a restock."""
        low = inv.is_low_stock or inv.quantity_on_hand == 0
        if low and inv.low_notified_at is None:
            inv.low_notified_at = func.now()
            self.db.flush()
            self.notifier.part_low(inv)
        elif not low and inv.low_notified_at is not None:
            inv.low_notified_at = None
            self.db.flush()

    def cost_entered(self, actor_id: uuid.UUID, inv: PartInventory, before: Dict[str, Any], reason: str) -> None:
        self.audit.updated(actor_id, inv, before, extra_new=movement(MovementKind.OPENING_COST, 0, reason),
                           at=func.clock_timestamp())
        self._write(actor_id, inv, MovementKind.OPENING_COST, 0, reason, inv.average_cost)

    def opened(self, actor_id: uuid.UUID, inv: PartInventory, reason: Optional[str]) -> None:
        self.audit.record(
            actor_id=actor_id, organization_id=inv.organization_id, table_name=PartInventory.__tablename__,
            record_id=inv.id, action=AuditAction.INSERT,
            new_values={**snapshot(inv), **movement(MovementKind.OPENING, inv.quantity_on_hand, reason)},
            at=func.clock_timestamp(),
        )
        if inv.quantity_on_hand:
            self._write(actor_id, inv, MovementKind.OPENING, inv.quantity_on_hand, reason, inv.average_cost)
        if inv.is_low_stock:  # a new empty row without a minimum is not news
            self.watch(inv)

    def changed(self, actor_id: uuid.UUID, inv: PartInventory, before: Dict[str, Any], kind: MovementKind,
                reason: Optional[str] = None, maintenance_record_id: Optional[uuid.UUID] = None,
                unit_cost: Optional[Decimal] = None, **facts: Any) -> None:
        """`before` = snapshot(inv) taken before the change; `inv` already holds the new values. `unit_cost`: what one
        of the moved units cost; `facts`: supplier, invoice, transfer or stock count of the ledger row."""
        change = inv.quantity_on_hand - before["quantity_on_hand"]
        if change == 0:
            return
        self.audit.updated(actor_id, inv, before, extra_new=movement(kind, change, reason, maintenance_record_id),
                           at=func.clock_timestamp())
        self._write(actor_id, inv, kind, change, reason, unit_cost, maintenance_record_id, **facts)
        self.watch(inv)


class InventoryService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = PartRepository(db)
        self.structure = HospitalRepository(db)
        self.audit = AuditService(db)
        self.ledger = StockLedger(db, self.audit)

    def today(self) -> date:
        return self.db.scalar(select(func.current_date()))

    # ---- parts catalog -------------------------------------------------------------------------------
    def get_part(self, scope: AccessScope, part_id: uuid.UUID) -> Part:
        require_staff(scope)
        part = self.repo.get_part(part_id)
        if part is None:
            raise NotFoundError("Part not found.")
        return part

    def list_parts(self, scope: AccessScope, q: Optional[str], page: int, page_size: int, category: Optional[str] = None,
                   manufacturer_id: Optional[uuid.UUID] = None, is_active: Optional[bool] = None,
                   device_model_id: Optional[uuid.UUID] = None) -> Tuple[List[Part], int]:
        require_staff(scope)
        return self.repo.list_parts(q, page, page_size, category, manufacturer_id, is_active, device_model_id)

    def _check_references(self, manufacturer_id: Optional[uuid.UUID], model_ids: List[uuid.UUID]) -> None:
        if manufacturer_id is not None and self.db.get(Manufacturer, manufacturer_id) is None:
            raise BadRequestError("Unknown manufacturer.")
        found = set(self.db.scalars(select(DeviceModel.id).where(DeviceModel.id.in_(model_ids)))) if model_ids else set()
        missing = [str(m) for m in set(model_ids) - found]
        if missing:
            raise BadRequestError("Unknown device model.", details=[{"device_model_id": m} for m in missing])

    def _set_models(self, part: Part, model_ids: List[uuid.UUID]) -> bool:
        """Replaces the compatible device models. False when they are the same already."""
        wanted, rows = set(model_ids), self.db.scalars(select(PartDeviceModel).where(PartDeviceModel.part_id == part.id)).all()
        if wanted == {r.device_model_id for r in rows}:
            return False
        for row in rows:
            if row.device_model_id not in wanted:
                self.db.delete(row)
        for model_id in sorted(wanted - {r.device_model_id for r in rows}):
            self.db.add(PartDeviceModel(part_id=part.id, device_model_id=model_id))
        self.db.flush()
        return True

    @staticmethod
    def _with_models(values: Dict[str, Any], model_ids) -> Dict[str, Any]:
        return {**values, "device_model_ids": sorted(str(m) for m in model_ids)}

    @staticmethod
    def _require_catalog_manager(scope: AccessScope) -> None:
        if scope.role not in CATALOG_MANAGERS:
            raise ForbiddenError("Only biomedical engineers and administrators can manage the parts catalog.")

    def create_part(self, scope: AccessScope, data: PartCreate) -> Part:
        require_staff(scope)
        self._require_catalog_manager(scope)
        if self.repo.part_by_number(data.part_number) is not None:
            raise ConflictError("A part with this part number already exists.")
        self._check_references(data.manufacturer_id, data.device_model_ids)
        part = self.repo.add(Part(name=data.name, part_number=data.part_number, unit=data.unit,
                                  description=data.description or None, name_en=data.name_en, category=data.category,
                                  manufacturer_id=data.manufacturer_id))
        self._set_models(part, data.device_model_ids)
        self.audit.record(actor_id=scope.user_id, organization_id=scope.organization_id, table_name=Part.__tablename__,
                          record_id=part.id, action=AuditAction.INSERT,
                          new_values=self._with_models(snapshot(part), set(data.device_model_ids)))
        self.db.commit()
        logger.info("Part created id=%s number=%s", part.id, part.part_number)
        return self.repo.get_part(part.id)

    def update_part(self, scope: AccessScope, part_id: uuid.UUID, data: PartUpdate) -> Part:
        require_staff(scope)
        self._require_catalog_manager(scope)
        part = self.repo.get_part(part_id, for_update=True)
        if part is None:
            raise NotFoundError("Part not found.")
        changes = data.model_dump(exclude_unset=True)
        models = changes.pop("device_model_ids", None)
        self._check_references(changes.get("manufacturer_id"), models or [])
        if "description" in changes and not changes["description"]:
            changes["description"] = None
        if "part_number" in changes and changes["part_number"] != part.part_number:
            other = self.repo.part_by_number(changes["part_number"])
            if other is not None and other.id != part.id:
                raise ConflictError("A part with this part number already exists.")
        changes = {k: v for k, v in changes.items() if getattr(part, k) != v}
        old_models = {m.id for m in part.device_models}
        before = snapshot(part)
        models_changed = models is not None and self._set_models(part, models)
        if not changes and not models_changed:
            self.db.rollback()
            return self.repo.get_part(part_id)
        for key, value in changes.items():
            setattr(part, key, value)
        self.db.flush()
        if models_changed:
            after = snapshot(part)
            self.audit.record(actor_id=scope.user_id, organization_id=scope.organization_id, table_name=Part.__tablename__,
                              record_id=part.id, action=AuditAction.UPDATE,
                              old_values=self._with_models({k: before[k] for k in changes}, old_models),
                              new_values=self._with_models({k: after[k] for k in changes}, set(models)))
        else:
            self.audit.updated(scope.user_id, part, before, organization_id=scope.organization_id)
        self.db.commit()
        return self.repo.get_part(part.id)

    def delete_part(self, scope: AccessScope, part_id: uuid.UUID) -> None:
        require_staff(scope)
        self._require_catalog_manager(scope)
        part = self.get_part(scope, part_id)
        pictures = [photo.file_url for photo in part.photos]
        self.audit.deleted(scope.user_id, part, organization_id=scope.organization_id)
        self.db.delete(part)
        # RESTRICT: PostgreSQL refuses while a stock row or a usage line points at the part (409 in_use);
        # the audit row then rolls back with it.
        self.db.commit()
        PartPhotoService(self.db).discard(pictures)
        logger.info("Part deleted id=%s", part_id)

    # ---- stock rows ----------------------------------------------------------------------------------
    def get_inventory(self, scope: AccessScope, inventory_id: uuid.UUID) -> PartInventory:
        require_staff(scope)
        inv = self.repo.get_inventory(scope, inventory_id)
        if inv is None:
            raise NotFoundError("Stock record not found.")
        return inv

    def list_inventory(self, scope: AccessScope, f: InventoryFilters, sort: str, descending: bool, page: int,
                       page_size: int) -> Tuple[List[PartInventory], int]:
        require_staff(scope)
        if sort in ("average_cost", "value") or f.unpriced:
            require_prices(scope)  # the order of the rows would show who is expensive
        return self.repo.list_inventory(scope, f, sort, descending, page, page_size)

    def summary(self, scope: AccessScope, f: InventoryFilters) -> Dict[str, Any]:
        require_staff(scope)
        if f.unpriced:
            require_prices(scope)
        values = self.repo.inventory_totals(scope, f)
        prices = sees_prices(scope)
        if not prices:
            values.update(total_value=None, unpriced=None)
        return {**values, "used_value_this_month": self.repo.used_value_this_month(scope, f) if prices else None,
                "prices_hidden": not prices}

    def list_movements(self, scope: AccessScope, f: MovementFilters, descending: bool, page: int, page_size: int):
        require_staff(scope)
        rows, count = self.repo.list_movements(scope, f, descending, page, page_size)
        people = TicketRepository(self.db).users_by_id(scope.organization_id, [r.created_by for r in rows if r.created_by])
        return [(r, people.get(r.created_by)) for r in rows], count

    def purchase_list(self, scope: AccessScope, f: InventoryFilters) -> List[Tuple[PartInventory, Optional[int], Optional[Decimal], Optional[str]]]:
        """(stock row, suggested quantity, expected price, where the price comes from) of every active part at or
        below its minimum."""
        require_prices(scope)
        rows = self.repo.to_buy(scope, f)
        last = self.repo.last_purchase_prices([r.id for r in rows])
        out = []
        for inv in rows:
            quantity = max(inv.target_quantity - inv.quantity_on_hand, 0) if inv.target_quantity is not None else None
            price = inv.target_price if inv.target_price is not None else last.get(inv.id)
            out.append((inv, quantity, price, None if price is None else "target" if inv.target_price is not None else "last_purchase"))
        return out

    def device_cost(self, scope: AccessScope, device_id: uuid.UUID) -> Tuple[Decimal, int, int]:
        require_prices(scope)
        DeviceService(self.db).get(scope, device_id)  # 404 outside the scope
        return self.repo.device_parts_cost(device_id)

    def _require_stock_manager(self, scope: AccessScope, hospital_id: uuid.UUID) -> None:
        if not manages_hospital(scope, hospital_id):
            raise ForbiddenError("Only biomedical engineers of the hospital and administrators can manage its stock.")

    @staticmethod
    def _require_active(hospital: Hospital) -> None:
        if not hospital.is_active:  # Decision 6: an inactive hospital's data is read-only
            raise BadRequestError("Hospital is inactive; its stock cannot be changed.")

    def create_inventory(self, scope: AccessScope, data: InventoryCreate) -> PartInventory:
        require_staff(scope)
        if scope.role not in CATALOG_MANAGERS:
            raise ForbiddenError("Only biomedical engineers of the hospital and administrators can manage its stock.")
        hospital_id = data.hospital_id or scope.hospital_id
        # Engineers: only their own hospital. Another hospital gets the answer an unknown one gets.
        hospital = self.structure.get_in_organization(scope.organization_id, hospital_id)
        if hospital is None or (scope.device_hospital_id is not None and hospital_id != scope.device_hospital_id):
            raise BadRequestError("Hospital does not exist in your organization.")
        self._require_active(hospital)
        part = self.repo.get_part(data.part_id)
        if part is None:
            raise BadRequestError("Unknown part.")
        if not part.is_active:
            raise BadRequestError("This part is archived; it cannot be newly stocked.")
        self._check_limits(data.reorder_threshold, data.target_quantity)
        if self.repo.stock_for(hospital_id, data.part_id) is not None:
            raise ConflictError("This hospital already has a stock record for this part.")
        inv = self.repo.add(PartInventory(
            organization_id=scope.organization_id, hospital_id=hospital_id, part_id=data.part_id,
            quantity_on_hand=data.quantity_on_hand, reorder_threshold=data.reorder_threshold, average_cost=data.unit_cost,
            **data.model_dump(include=STOCK_SETTINGS - {"reorder_threshold"}),
        ))
        self.ledger.opened(scope.user_id, inv, data.reason)
        self.db.commit()  # uq_inventory_hospital_part still decides between two concurrent creates (409)
        logger.info("Stock row created id=%s hospital=%s part=%s qty=%s", inv.id, hospital_id, data.part_id,
                    data.quantity_on_hand)
        return self.get_inventory(scope, inv.id)

    def _locked(self, scope: AccessScope, inventory_id: uuid.UUID) -> PartInventory:
        inv = self.repo.get_inventory(scope, inventory_id, for_update=True)
        if inv is None:
            raise NotFoundError("Stock record not found.")
        self._require_stock_manager(scope, inv.hospital_id)
        self._require_active(inv.hospital)
        return inv

    def update_inventory(self, scope: AccessScope, inventory_id: uuid.UUID, data: InventoryUpdate) -> PartInventory:
        require_staff(scope)
        inv = self._locked(scope, inventory_id)
        changes = {k: v for k, v in data.model_dump(include=STOCK_SETTINGS, exclude_unset=True).items() if getattr(inv, k) != v}
        if not changes:
            self.db.rollback()  # nothing to change: release the row lock
            return self.get_inventory(scope, inventory_id)
        self._check_limits(changes.get("reorder_threshold", inv.reorder_threshold), changes.get("target_quantity", inv.target_quantity))
        before = snapshot(inv)
        for key, value in changes.items():
            setattr(inv, key, value)
        self.db.flush()
        self.audit.updated(scope.user_id, inv, before)
        if "reorder_threshold" in changes and (inv.reorder_threshold is not None or inv.quantity_on_hand):
            self.ledger.watch(inv)
        self.db.commit()
        return self.get_inventory(scope, inventory_id)

    def adjust(self, scope: AccessScope, inventory_id: uuid.UUID, data: InventoryAdjustment) -> PartInventory:
        require_staff(scope)
        inv = self._locked(scope, inventory_id)
        new_quantity = inv.quantity_on_hand + data.quantity_change
        if new_quantity < 0:
            raise InsufficientStockError(
                f"Only {inv.quantity_on_hand} {inv.part.unit} on hand; cannot remove {-data.quantity_change}.",
                details=[{"available": inv.quantity_on_hand, "requested": -data.quantity_change}])
        before = snapshot(inv)
        inv.quantity_on_hand = new_quantity
        self.db.flush()
        removed = inv.average_cost if data.quantity_change < 0 else None
        self.ledger.changed(scope.user_id, inv, before, MovementKind(data.kind.value), data.reason,
                            unit_cost=removed if data.kind.value != "restock" else None)
        self.db.commit()
        logger.info("Stock adjusted id=%s kind=%s change=%s now=%s", inv.id, data.kind.value, data.quantity_change,
                    new_quantity)
        return self.get_inventory(scope, inventory_id)

    # ---- purchases, opening cost, transfers ----------------------------------------------------------
    @staticmethod
    def _check_limits(minimum: Optional[int], target: Optional[int]) -> None:
        if target is not None and target < (minimum or 0):
            raise ValidationFailedError("The target quantity cannot be below the minimum.",
                                        details=[{"minimum": minimum, "target": target}])

    def receive(self, scope: AccessScope, inventory_id: uuid.UUID, data: ReceiptCreate) -> Tuple[PartInventory, Optional[Decimal], Optional[Dict[str, Decimal]]]:
        """(stock row, average cost before, price warning)."""
        require_staff(scope)
        inv = self._locked(scope, inventory_id)
        if not inv.part.is_active:
            raise BadRequestError("This part is archived; it can no longer be received.")
        supplier = self.db.scalar(select(MaintenanceCompany).where(MaintenanceCompany.id == data.supplier_id,
                                                                   MaintenanceCompany.organization_id == scope.organization_id))
        if supplier is None or not supplier.is_active:
            raise BadRequestError("Supplier does not exist in your organization, or is archived.")
        if data.received_on > self.today():
            raise ValidationFailedError("The receipt date cannot be in the future.")
        if inv.quantity_on_hand and inv.average_cost is None:
            raise OpeningCostRequiredError()
        self._not_too_many(inv, data.quantity)
        before, previous = snapshot(inv), inv.average_cost
        inv.average_cost = blend(inv.quantity_on_hand, inv.average_cost, data.quantity, data.unit_price)
        inv.quantity_on_hand += data.quantity
        self.db.flush()
        self.ledger.changed(scope.user_id, inv, before, MovementKind.RESTOCK, data.note, unit_cost=data.unit_price,
                            supplier_id=supplier.id, invoice_number=data.invoice_number, received_on=data.received_on)
        warning = None
        if inv.target_price is not None and data.unit_price > inv.target_price:
            difference = data.unit_price - inv.target_price
            warning = {"target_price": inv.target_price, "unit_price": data.unit_price, "difference": difference,
                       "percent": (difference * 100 / inv.target_price).quantize(Decimal("0.1"), ROUND_HALF_UP)}
        self.db.commit()
        logger.info("Stock received id=%s quantity=%s now=%s", inv.id, data.quantity, inv.quantity_on_hand)
        return self.get_inventory(scope, inventory_id), previous, warning

    @staticmethod
    def _not_too_many(inv: PartInventory, added: int) -> None:
        if inv.quantity_on_hand + added > MAX_ON_HAND:
            raise ValidationFailedError(f"A stock row can hold at most {MAX_ON_HAND} units.")

    def set_opening_cost(self, scope: AccessScope, inventory_id: uuid.UUID, data: OpeningCost) -> PartInventory:
        require_staff(scope)
        inv = self._locked(scope, inventory_id)
        if inv.average_cost is not None:
            raise ConflictError("This stock already has a cost. It changes only with priced receipts.")
        if inv.quantity_on_hand == 0:
            raise ConflictError("There is no stock on hand: the first receipt sets the cost.")
        before = snapshot(inv)
        inv.average_cost = data.unit_cost
        self.db.flush()
        self.ledger.cost_entered(scope.user_id, inv, before, data.reason)
        self.db.commit()
        return self.get_inventory(scope, inventory_id)

    def transfer(self, scope: AccessScope, data: TransferCreate) -> Tuple[PartInventory, PartInventory]:
        """Moves parts to another hospital of the organization: both stock rows change, or neither."""
        require_staff(scope)
        if not scope.is_admin:
            raise ForbiddenError("Only administrators can transfer parts between hospitals.")
        source = self.get_inventory(scope, data.inventory_id)
        target = self.structure.get_in_organization(scope.organization_id, data.to_hospital_id)
        if target is None:
            raise BadRequestError("Hospital does not exist in your organization.")
        if target.id == source.hospital_id:
            raise BadRequestError("Choose another hospital: the parts are already in this one.")
        self._require_active(source.hospital)
        self._require_active(target)
        new_row = self.repo.ensure_stock_row(scope.organization_id, target.id, source.part_id)
        rows = self.repo.lock_part_rows(source.part_id, (source.hospital_id, target.id))
        source, dest = rows[source.hospital_id], rows[target.id]
        if data.quantity > source.quantity_on_hand:
            raise InsufficientStockError(
                f"Only {source.quantity_on_hand} {source.part.unit} on hand; cannot transfer {data.quantity}.",
                details=[{"available": source.quantity_on_hand, "requested": data.quantity}])
        if dest.quantity_on_hand and (dest.average_cost is None) != (source.average_cost is None):
            raise OpeningCostRequiredError("One of the two hospitals has no price for this part. Enter its opening cost first.")
        self._not_too_many(dest, data.quantity)
        if new_row:
            self.audit.inserted(scope.user_id, dest)
        cost, transfer_id = source.average_cost, uuid.uuid4()
        before_source, before_dest = snapshot(source), snapshot(dest)
        source.quantity_on_hand -= data.quantity
        dest.average_cost = None if cost is None else blend(dest.quantity_on_hand, dest.average_cost, data.quantity, cost)
        dest.quantity_on_hand += data.quantity
        self.db.flush()
        self.ledger.changed(scope.user_id, source, before_source, MovementKind.TRANSFER_OUT, data.reason, unit_cost=cost,
                            transfer_id=transfer_id, other_hospital_id=dest.hospital_id)
        self.ledger.changed(scope.user_id, dest, before_dest, MovementKind.TRANSFER_IN, data.reason, unit_cost=cost,
                            transfer_id=transfer_id, other_hospital_id=source.hospital_id)
        self.db.commit()
        logger.info("Stock transferred id=%s part=%s quantity=%s", transfer_id, source.part_id, data.quantity)
        return self.get_inventory(scope, source.id), self.get_inventory(scope, dest.id)

    # ---- stock history -------------------------------------------------------------------------------
    def history(self, scope: AccessScope, inventory_id: uuid.UUID) -> Tuple[PartInventory, List[HistoryEntry], int]:
        inv = self.get_inventory(scope, inventory_id)
        rows = self.repo.movement_rows(inv)
        people = TicketRepository(self.db).users_by_id(inv.organization_id, [r.user_id for r in rows])
        movements: List[HistoryEntry] = []
        for r in rows:
            new = r.new_values or {}
            if "quantity_on_hand" not in new:
                continue  # a settings change (reorder threshold)
            old_qty = 0 if r.action is AuditAction.INSERT else (r.old_values or {}).get("quantity_on_hand")
            if old_qty is None:
                continue
            change = new["quantity_on_hand"] - old_qty
            if change == 0:
                continue
            meta = new.get("movement") or {}
            try:
                kind = MovementKind(meta.get("kind"))
            except ValueError:
                kind = MovementKind.OPENING if r.action is AuditAction.INSERT else MovementKind.CORRECTION
            person = people.get(r.user_id)
            movements.append(HistoryEntry(
                at=r.created_at, kind=kind, quantity_change=change, quantity_after=new["quantity_on_hand"],
                reason=meta.get("reason"),
                maintenance_record_id=meta.get("maintenance_record_id"),
                by=Actor(id=person.id, name=person.full_name, role=person.role.name) if person else None,
            ))
        untracked = inv.quantity_on_hand - sum(m.quantity_change for m in movements)
        return inv, movements, untracked
