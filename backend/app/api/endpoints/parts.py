"""Spare parts (B5): the global parts catalog and per-hospital stock.

Staff only (technicians, biomedical engineers, administrators); department users get 403. Technicians see
quantities; every price and value in their responses is null and `prices_hidden` is true.
Stock rows outside the caller's hospital (organization for admins) are 404.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Pagination, pagination_params
from app.api.logos import LOGO_RESPONSES, logo_response, read_logo
from app.core.access import scope_for
from app.core.database import get_db
from app.models.user import User
from app.repositories.part_repository import InventoryFilters, MovementFilters, UsageFilters
from app.schemas.common import Page
from app.schemas.contract import sees_prices
from app.schemas.part import (
    CountCreate, CountLines, CountResponse, DevicePartsCost, InventoryAdjustment, InventoryCreate, InventoryResponse, InventorySummary,
    InventoryUpdate, MovementKind, MovementResponse, OpeningCost, PartCategory, PartCreate, PartResponse, PartSummary, PartUpdate,
    PriceWarning, PurchaseLine, PurchaseList, ReceiptCreate, ReceiptResponse, StockHistory, StockStatus, TransferCreate,
    UsageResponse,
)
from app.services.inventory_service import InventoryService
from app.services.maintenance_service import MaintenanceService
from app.services.part_photo_service import PartPhotoService
from app.services.stock_costs import amount
from app.services.stock_count_service import StockCountService
from app.utils.ticket_number import ticket_number

router = APIRouter(tags=["parts"])


def _row(user: User, inv) -> InventoryResponse:
    return InventoryResponse.build(inv, sees_prices(scope_for(user)))


def inventory_filters(
    hospital_id: Optional[uuid.UUID] = None,
    part_id: Optional[uuid.UUID] = None,
    low_stock: bool = Query(False, description="At or below the reorder threshold (empty rows included)."),
    q: Optional[str] = Query(None, max_length=100, description="Part name or part number contains"),
    category: Optional[PartCategory] = None,
    manufacturer_id: Optional[uuid.UUID] = None,
    status: Optional[StockStatus] = None,
    place: Optional[str] = Query(None, max_length=100, description="Store, shelf or bin contains"),
    unpriced: bool = Query(False, description="Stock on hand without a price (engineers, administrators)."),
) -> InventoryFilters:
    return InventoryFilters(hospital_id=hospital_id, part_id=part_id, low_stock=low_stock, q=q, category=category,
                            manufacturer_id=manufacturer_id, status=status, place=place, unpriced=unpriced)


# ---- catalog --------------------------------------------------------------------------------------
@router.get("/parts", response_model=Page[PartResponse], summary="List spare parts (catalog)")
def list_parts(p: Pagination = Depends(pagination_params),
               q: Optional[str] = Query(None, max_length=100, description="Name or part number contains"),
               category: Optional[PartCategory] = None, manufacturer_id: Optional[uuid.UUID] = None,
               is_active: Optional[bool] = Query(None, description="true = active, false = archived, omitted = all"),
               device_model_id: Optional[uuid.UUID] = Query(None, description="Parts that fit this device model"),
               user: User = CurrentUser, db: Session = Depends(get_db)):
    items, total = InventoryService(db).list_parts(scope_for(user), q, p.page, p.page_size, category,
                                                     manufacturer_id, is_active, device_model_id)
    return Page[PartResponse](items=[PartResponse.model_validate(i) for i in items], total=total, page=p.page,
                              page_size=p.page_size)


@router.post("/parts", response_model=PartResponse, status_code=201,
             summary="Add a part to the catalog (engineers, administrators)",
             description="Global reference data. `part_number` is unique, stored upper-case.")
def create_part(body: PartCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return InventoryService(db).create_part(scope_for(user), body)


@router.get("/parts/{part_id}", response_model=PartResponse, summary="Get a part")
def get_part(part_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return InventoryService(db).get_part(scope_for(user), part_id)


@router.patch("/parts/{part_id}", response_model=PartResponse, summary="Change a part (engineers, administrators)")
def update_part(part_id: uuid.UUID, body: PartUpdate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return InventoryService(db).update_part(scope_for(user), part_id, body)


@router.delete("/parts/{part_id}", status_code=204, summary="Delete an unused part (engineers, administrators)",
               description="Refused (409 `in_use`) while any hospital stocks the part or it was used in maintenance.")
def delete_part(part_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    InventoryService(db).delete_part(scope_for(user), part_id)
    return Response(status_code=204)


# ---- photos ---------------------------------------------------------------------------------------
PHOTO_NOTE = "Multipart field `file`: a JPEG or PNG image, recognised from its content, at most MAX_UPLOAD_MB. Audited."


@router.get("/parts/{part_id}/photos/{photo_id}", summary="A photo of a part", response_class=Response, responses=LOGO_RESPONSES)
def get_photo(part_id: uuid.UUID, photo_id: uuid.UUID, request: Request, user: User = CurrentUser, db: Session = Depends(get_db)):
    return logo_response(request, PartPhotoService(db).read(scope_for(user), part_id, photo_id))


@router.post("/parts/{part_id}/photos", response_model=PartResponse, status_code=201,
             summary="Add a photo (engineers, administrators)", description=PHOTO_NOTE + " The first photo is the main one.")
def add_photo(part_id: uuid.UUID, file: UploadFile = File(...), user: User = CurrentUser, db: Session = Depends(get_db)):
    service, scope = PartPhotoService(db), scope_for(user)
    service.require_manager(scope)
    return service.add(scope, part_id, read_logo(file))


@router.put("/parts/{part_id}/photos/{photo_id}", response_model=PartResponse, summary="Replace a photo (engineers, administrators)",
            description=PHOTO_NOTE + " The new picture takes the old one's place and gets a new id.")
def replace_photo(part_id: uuid.UUID, photo_id: uuid.UUID, file: UploadFile = File(...), user: User = CurrentUser,
                  db: Session = Depends(get_db)):
    service, scope = PartPhotoService(db), scope_for(user)
    service.require_manager(scope)
    return service.add(scope, part_id, read_logo(file), replaces=photo_id)


@router.post("/parts/{part_id}/photos/{photo_id}/main", response_model=PartResponse, summary="Make a photo the main one")
def main_photo(part_id: uuid.UUID, photo_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return PartPhotoService(db).make_main(scope_for(user), part_id, photo_id)


@router.delete("/parts/{part_id}/photos/{photo_id}", response_model=PartResponse, summary="Delete a photo")
def delete_photo(part_id: uuid.UUID, photo_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return PartPhotoService(db).remove(scope_for(user), part_id, photo_id)


# ---- stock ----------------------------------------------------------------------------------------
@router.get("/inventory", response_model=Page[InventoryResponse], summary="Stock levels",
            description="Own hospital (administrators: organization). `low_stock=true`: at or below the reorder threshold.")
def list_inventory(
    p: Pagination = Depends(pagination_params),
    f: InventoryFilters = Depends(inventory_filters),
    sort: Literal["part_name", "part_number", "quantity_on_hand", "updated_at", "average_cost", "value"] = "part_name",
    order: Literal["asc", "desc"] = "asc",
    user: User = CurrentUser,
    db: Session = Depends(get_db),
):
    prices = sees_prices(scope_for(user))
    items, total = InventoryService(db).list_inventory(scope_for(user), f, sort, order == "desc", p.page, p.page_size)
    return Page[InventoryResponse](items=[InventoryResponse.build(i, prices) for i in items], total=total, page=p.page,
                                   page_size=p.page_size)


@router.post("/inventory", response_model=InventoryResponse, status_code=201,
             summary="Start stocking a part at a hospital (engineers: own hospital; administrators)",
             description="One stock row per hospital and part. The opening quantity is the first stock movement.")
def create_inventory(body: InventoryCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return _row(user, InventoryService(db).create_inventory(scope_for(user), body))


@router.get("/inventory/summary", response_model=InventorySummary, summary="Totals of the stock",
            description="The same filters as GET /inventory; the totals cover every matching row, not one page.")
def inventory_summary(f: InventoryFilters = Depends(inventory_filters), user: User = CurrentUser, db: Session = Depends(get_db)):
    return InventoryService(db).summary(scope_for(user), f)


@router.get("/inventory/purchase-list", response_model=PurchaseList, summary="What to buy (engineers, administrators)",
            description="Active parts at or below their minimum. Suggested quantity = target - on hand; expected price = target "
                        "price, else the last purchase price. Lines without a quantity or a price are not in the total.")
def purchase_list(f: InventoryFilters = Depends(inventory_filters), user: User = CurrentUser, db: Session = Depends(get_db)):
    return build_purchase_list(user, InventoryService(db).purchase_list(scope_for(user), f))


def build_purchase_list(user: User, rows) -> PurchaseList:
    items = [PurchaseLine(inventory=_row(user, inv), suggested_quantity=quantity, expected_price=price, price_source=source,
                          line_total=amount(quantity, price) if quantity is not None else None)
             for inv, quantity, price, source in rows]
    return PurchaseList(items=items, total=sum((i.line_total for i in items if i.line_total is not None), Decimal("0.00")),
                        without_price=sum(i.expected_price is None for i in items),
                        without_target=sum(i.suggested_quantity is None for i in items), prices_hidden=False)


@router.post("/inventory/transfers", response_model=List[InventoryResponse], summary="Move parts to another hospital (administrators)",
             description="Returns both stock rows, the source first. Both change in one transaction, or neither. The parts keep "
                         "the source's average cost.")
def transfer_stock(body: TransferCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return [_row(user, inv) for inv in InventoryService(db).transfer(scope_for(user), body)]


@router.post("/inventory/{inventory_id}/receipts", response_model=ReceiptResponse, summary="Receive a purchase (engineers, administrators)",
             description="Adds stock at a purchase price and recalculates the weighted average cost. A price above the target "
                         "price returns `price_warning` and does not block. 409 `opening_cost_required` when the stock on hand has "
                         "no price yet.")
def receive_stock(inventory_id: uuid.UUID, body: ReceiptCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    inv, previous, warning = InventoryService(db).receive(scope_for(user), inventory_id, body)
    return ReceiptResponse(inventory=_row(user, inv), previous_average_cost=previous,
                           price_warning=PriceWarning(**warning) if warning else None)


@router.post("/inventory/{inventory_id}/opening-cost", response_model=InventoryResponse,
             summary="Enter the cost of stock that has none (once)",
             description="Only while there is stock on hand without a price. The average cost cannot be typed in any other way.")
def opening_cost(inventory_id: uuid.UUID, body: OpeningCost, user: User = CurrentUser, db: Session = Depends(get_db)):
    return _row(user, InventoryService(db).set_opening_cost(scope_for(user), inventory_id, body))


@router.get("/inventory/{inventory_id}", response_model=InventoryResponse, summary="Get a stock row")
def get_inventory(inventory_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return _row(user, InventoryService(db).get_inventory(scope_for(user), inventory_id))


@router.patch("/inventory/{inventory_id}", response_model=InventoryResponse,
              summary="Change stock settings (limits, target price, storage place)",
              description="The quantity cannot be set here: use POST /inventory/{id}/adjustments.")
def update_inventory(inventory_id: uuid.UUID, body: InventoryUpdate, user: User = CurrentUser,
                     db: Session = Depends(get_db)):
    return _row(user, InventoryService(db).update_inventory(scope_for(user), inventory_id, body))


@router.post(
    "/inventory/{inventory_id}/adjustments", response_model=InventoryResponse,
    summary="Restock or correct the quantity on hand (engineers: own hospital; administrators)",
    description="`restock`: stock received (positive change). `loss`: damaged or lost (negative). `correction`: either "
                "sign). A reason is required. The quantity can never go below zero (409 `insufficient_stock`).",
)
def adjust_inventory(inventory_id: uuid.UUID, body: InventoryAdjustment, user: User = CurrentUser,
                     db: Session = Depends(get_db)):
    return _row(user, InventoryService(db).adjust(scope_for(user), inventory_id, body))


@router.get("/inventory/{inventory_id}/movements", response_model=StockHistory, summary="Stock history of a stock row",
            description="Every quantity change made through the API, oldest first: opening stock, restocks, "
                        "corrections, and parts used on (or returned from) maintenance records.")
def inventory_movements(inventory_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    inv, movements, untracked = InventoryService(db).history(scope_for(user), inventory_id)
    return StockHistory(inventory=_row(user, inv), movements=movements, untracked_change=untracked)


@router.get("/stock-movements", response_model=Page[MovementResponse], summary="Stock ledger",
            description="Every quantity change of the caller's hospital (administrators: organization), newest first. Rows are never "
                        "changed or deleted.")
def list_movements(
    p: Pagination = Depends(pagination_params),
    hospital_id: Optional[uuid.UUID] = None,
    inventory_id: Optional[uuid.UUID] = None,
    part_id: Optional[uuid.UUID] = None,
    kind: Optional[List[MovementKind]] = Query(None),
    supplier_id: Optional[uuid.UUID] = None,
    category: Optional[PartCategory] = None,
    q: Optional[str] = Query(None, max_length=100, description="Part name or part number contains"),
    created_from: Optional[datetime] = Query(None, description="Inclusive; ISO 8601, UTC if no offset"),
    created_to: Optional[datetime] = Query(None, description="Exclusive; ISO 8601, UTC if no offset"),
    order: Literal["asc", "desc"] = "desc",
    user: User = CurrentUser,
    db: Session = Depends(get_db),
):
    f = MovementFilters(hospital_id=hospital_id, inventory_id=inventory_id, part_id=part_id, kinds=[k.value for k in kind or []],
                        supplier_id=supplier_id, category=category, q=q, created_from=created_from, created_to=created_to)
    scope = scope_for(user)
    rows, total = InventoryService(db).list_movements(scope, f, order == "desc", p.page, p.page_size)
    prices = sees_prices(scope)
    return Page[MovementResponse](items=[MovementResponse.build(m, person, prices) for m, person in rows], total=total,
                                  page=p.page, page_size=p.page_size)


@router.get("/devices/{device_id}/parts-cost", response_model=DevicePartsCost, summary="Cost of all parts used on a device",
            description="Engineers and administrators. Parts used without a known price are counted, not included.")
def device_parts_cost(device_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    value, lines, unpriced = InventoryService(db).device_cost(scope_for(user), device_id)
    return DevicePartsCost(device_id=device_id, total=value, lines=lines, lines_without_price=unpriced)


# ---- stock counts ---------------------------------------------------------------------------------
@router.get("/stock-counts", response_model=Page[CountResponse], summary="Stock counts (engineers, administrators)")
def list_counts(p: Pagination = Depends(pagination_params), hospital_id: Optional[uuid.UUID] = None,
                status: Optional[Literal["draft", "approved", "cancelled"]] = None, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    items, total = service.list(scope_for(user), hospital_id, status, p.page, p.page_size)
    return Page[CountResponse](items=service.describe(items), total=total, page=p.page, page_size=p.page_size)


@router.post("/stock-counts", response_model=CountResponse, status_code=201, summary="Start a stock count",
             description="Saves the counted quantities as a draft. The stock does not change before the count is approved.")
def create_count(body: CountCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    return service.describe([service.create(scope_for(user), body)], True)[0]


@router.get("/stock-counts/{count_id}", response_model=CountResponse, summary="A stock count with its differences and their value")
def get_count(count_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    return service.describe([service.get(scope_for(user), count_id)], True)[0]


@router.put("/stock-counts/{count_id}/lines", response_model=CountResponse, summary="Add or correct counted quantities of a draft",
            description="Lines that are not sent stay as they are. A saved line takes the quantity on hand of this moment.")
def save_count(count_id: uuid.UUID, body: CountLines, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    return service.describe([service.save(scope_for(user), count_id, body)], True)[0]


@router.post("/stock-counts/{count_id}/approve", response_model=CountResponse, summary="Approve a count: writes the corrections",
             description="One correction movement per difference, in one transaction. 409 `stock_changed` when the stock moved "
                         "after counting: save those parts again.")
def approve_count(count_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    return service.describe([service.approve(scope_for(user), count_id)], True)[0]


@router.post("/stock-counts/{count_id}/cancel", response_model=CountResponse, summary="Cancel a draft count")
def cancel_count(count_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    service = StockCountService(db)
    return service.describe([service.cancel(scope_for(user), count_id)], True)[0]


# ---- usage ----------------------------------------------------------------------------------------
@router.get("/part-usage", response_model=Page[UsageResponse], summary="Spare parts used in maintenance",
            description="Usage lines of maintenance records in the caller's hospital (administrators: organization), "
                        "newest work first. Filter by part, device, ticket or record to see what was consumed where.")
def list_part_usage(
    p: Pagination = Depends(pagination_params),
    part_id: Optional[uuid.UUID] = None,
    hospital_id: Optional[uuid.UUID] = None,
    device_id: Optional[uuid.UUID] = None,
    ticket_id: Optional[uuid.UUID] = None,
    maintenance_record_id: Optional[uuid.UUID] = None,
    performed_from: Optional[datetime] = Query(None, description="Inclusive (work time); ISO 8601, UTC if no offset"),
    performed_to: Optional[datetime] = Query(None, description="Exclusive (work time); ISO 8601, UTC if no offset"),
    sort: Literal["performed_at", "created_at"] = "performed_at",
    order: Literal["asc", "desc"] = "desc",
    user: User = CurrentUser,
    db: Session = Depends(get_db),
):
    f = UsageFilters(part_id=part_id, hospital_id=hospital_id, device_id=device_id, ticket_id=ticket_id,
                     maintenance_record_id=maintenance_record_id, performed_from=performed_from, performed_to=performed_to)
    rows, total = MaintenanceService(db).list_usage(scope_for(user), f, sort, order == "desc", p.page, p.page_size)
    items = [UsageResponse(id=mp.id, part=PartSummary.model_validate(mp.part), quantity=mp.quantity,
                           maintenance_record_id=rec.id, hospital_id=rec.hospital_id, device_id=rec.device_id,
                           ticket_id=rec.ticket_id, ticket_number=ticket_number(rec.ticket_id) if rec.ticket_id else None,
                           performed_at=rec.performed_at, created_at=mp.created_at) for mp, rec in rows]
    return Page[UsageResponse](items=items, total=total, page=p.page, page_size=p.page_size)
