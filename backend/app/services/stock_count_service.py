"""Stock counts: count, review, approve.

1. A draft keeps, for every counted part, the quantity on hand at that moment and the counted one.
2. The review shows the differences and their value.
3. Approving locks the stock rows and writes one `correction` movement per difference, all in one transaction.
   If the stock of a counted part moved meanwhile (used, received), the count is refused (409 stock_changed): it
   describes a moment that has passed. Saving that part's counted quantity again takes the new quantity on hand.

Biomedical engineers (own hospital) and administrators only: a count shows values. Approved and cancelled counts
never change.
"""
import uuid
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.part import StockCount, StockCountLine
from app.repositories.ticket_repository import TicketRepository
from app.schemas.part import (
    Actor, CountCreate, CountEntry, CountLineResponse, CountLines, CountResponse, HospitalRef, MovementKind, PartSummary,
)
from app.services.audit_service import AuditService, snapshot
from app.services.inventory_service import InventoryService, StockLedger, require_prices
from app.services.stock_costs import amount

ZERO = Decimal("0.00")


class StockChangedError(ConflictError):
    code = "stock_changed"
    default_message = "The stock of some parts changed after they were counted. Count them again."


class StockCountService:
    def __init__(self, db: Session):
        self.db = db
        self.stock = InventoryService(db)
        self.repo = self.stock.repo
        self.audit = AuditService(db)
        self.ledger = StockLedger(db, self.audit)

    # ---- reading ----------------------------------------------------------------------------------------
    def get(self, scope: AccessScope, count_id: uuid.UUID, for_update: bool = False) -> StockCount:
        require_prices(scope)
        count = self.repo.get_count(scope, count_id, for_update)
        if count is None:
            raise NotFoundError("Stock count not found.")
        return count

    def list(self, scope: AccessScope, hospital_id: Optional[uuid.UUID], status: Optional[str], page: int, page_size: int):
        require_prices(scope)
        return self.repo.list_counts(scope, hospital_id, status, page, page_size)

    def describe(self, counts: List[StockCount], with_lines: bool = False) -> List[CountResponse]:
        ids = {u for c in counts for u in (c.created_by, c.approved_by) if u}
        people = TicketRepository(self.db).users_by_id(counts[0].organization_id, list(ids)) if counts else {}

        def actor(user_id) -> Optional[Actor]:
            person = people.get(user_id)
            return Actor(id=person.id, name=person.full_name, role=person.role.name) if person else None
        out = []
        for c in counts:
            differences = [(line.counted_quantity - line.system_quantity, line.unit_cost) for line in c.lines]
            values = [amount(d, cost) for d, cost in differences if d]
            out.append(CountResponse(
                id=c.id, hospital=HospitalRef(id=c.hospital.id, name=c.hospital.name, code=c.hospital.code), status=c.status,
                note=c.note, created_by=actor(c.created_by), created_at=c.created_at, approved_by=actor(c.approved_by),
                approved_at=c.approved_at, lines_total=len(c.lines), lines_different=len(values),
                surplus_value=sum((v for v in values if v is not None and v > 0), ZERO),
                shortage_value=-sum((v for v in values if v is not None and v < 0), ZERO),
                net_value=sum((v for v in values if v is not None), ZERO), unpriced_differences=sum(v is None for v in values),
                lines=[self._line(c, line) for line in sorted(c.lines, key=lambda x: (x.inventory.part.name, str(x.id)))]
                if with_lines else None))
        return out

    @staticmethod
    def _line(count: StockCount, line: StockCountLine) -> CountLineResponse:
        difference, inv = line.counted_quantity - line.system_quantity, line.inventory
        return CountLineResponse(
            inventory_id=inv.id, part=PartSummary.model_validate(inv.part), store=inv.store, shelf=inv.shelf, bin=inv.bin,
            system_quantity=line.system_quantity, counted_quantity=line.counted_quantity, difference=difference,
            unit_cost=line.unit_cost, difference_value=amount(difference, line.unit_cost),
            changed_since=count.status == "draft" and inv.quantity_on_hand != line.system_quantity)

    # ---- writing ----------------------------------------------------------------------------------------
    def create(self, scope: AccessScope, data: CountCreate) -> StockCount:
        require_prices(scope)
        hospital_id = data.hospital_id or scope.hospital_id
        hospital = self.stock.structure.get_in_organization(scope.organization_id, hospital_id)
        if hospital is None or (scope.device_hospital_id is not None and hospital_id != scope.device_hospital_id):
            raise BadRequestError("Hospital does not exist in your organization.")
        self.stock._require_active(hospital)
        count = StockCount(organization_id=scope.organization_id, hospital_id=hospital_id, note=data.note, created_by=scope.user_id)
        self.db.add(count)
        self.db.flush()
        self.audit.inserted(scope.user_id, count)
        self._save(scope, count, data.lines)
        self.db.commit()
        return self.get(scope, count.id)

    def _save(self, scope: AccessScope, count: StockCount, entries: List[CountEntry]) -> None:
        """Adds or replaces the counted quantities of these parts; other lines of the count stay."""
        rows = self.repo.lock_rows(count.hospital_id, [e.inventory_id for e in entries])
        unknown = [str(e.inventory_id) for e in entries if e.inventory_id not in rows]
        if unknown:
            raise BadRequestError("Unknown stock row in this hospital.", details=[{"inventory_id": i} for i in unknown])
        old = {line.inventory_id: line for line in count.lines}
        for e in entries:
            inv, line = rows[e.inventory_id], old.get(e.inventory_id)
            if line is None:
                line = StockCountLine(stock_count_id=count.id, inventory_id=inv.id, hospital_id=count.hospital_id)
                self.db.add(line)
                before = None
            else:
                before = snapshot(line)
            line.system_quantity, line.counted_quantity, line.unit_cost = inv.quantity_on_hand, e.counted_quantity, inv.average_cost
            self.db.flush()
            if before is None:
                self.audit.inserted(scope.user_id, line, organization_id=count.organization_id)
            else:
                self.audit.updated(scope.user_id, line, before, organization_id=count.organization_id)

    def _draft(self, scope: AccessScope, count_id: uuid.UUID) -> StockCount:
        count = self.get(scope, count_id, for_update=True)
        if count.status != "draft":
            raise ConflictError("Only a draft count can be changed.")
        self.stock._require_active(count.hospital)
        return count

    def save(self, scope: AccessScope, count_id: uuid.UUID, data: CountLines) -> StockCount:
        count = self._draft(scope, count_id)
        if "note" in data.model_fields_set and data.note != count.note:
            before = snapshot(count)
            count.note = data.note
            self.db.flush()
            self.audit.updated(scope.user_id, count, before)
        self._save(scope, count, data.lines)
        self.db.commit()
        return self.get(scope, count_id)

    def cancel(self, scope: AccessScope, count_id: uuid.UUID) -> StockCount:
        count = self._draft(scope, count_id)
        self._set(scope, count, status="cancelled")
        self.db.commit()
        return self.get(scope, count_id)

    def _set(self, scope: AccessScope, count: StockCount, **values) -> None:
        before = snapshot(count)
        for key, value in values.items():
            setattr(count, key, value)
        self.db.flush()
        self.db.refresh(count)
        self.audit.updated(scope.user_id, count, before)

    def approve(self, scope: AccessScope, count_id: uuid.UUID) -> StockCount:
        count = self._draft(scope, count_id)
        rows = self.repo.lock_rows(count.hospital_id, [line.inventory_id for line in count.lines])
        moved = [line for line in count.lines if rows[line.inventory_id].quantity_on_hand != line.system_quantity]
        if moved:
            raise StockChangedError(details=[{"inventory_id": str(x.inventory_id), "counted_when": x.system_quantity,
                                              "now": rows[x.inventory_id].quantity_on_hand} for x in moved])
        for line in sorted(count.lines, key=lambda x: rows[x.inventory_id].part_id):
            inv, difference = rows[line.inventory_id], line.counted_quantity - line.system_quantity
            if line.unit_cost != inv.average_cost:  # priced after counting: the value of the difference is today's
                line.unit_cost = inv.average_cost
            if difference == 0:
                continue
            before = snapshot(inv)
            inv.quantity_on_hand = line.counted_quantity
            self.db.flush()
            self.ledger.changed(scope.user_id, inv, before, MovementKind.CORRECTION, count.note, unit_cost=inv.average_cost,
                                stock_count_id=count.id)
        self._set(scope, count, status="approved", approved_by=scope.user_id, approved_at=func.now())
        self.db.commit()
        return self.get(scope, count_id)
