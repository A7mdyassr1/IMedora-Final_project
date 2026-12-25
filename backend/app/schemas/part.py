"""Spare parts API schemas (B5): catalog, hospital stock, stock movements, part usage.

Requests reject unknown fields. Stock quantities can only change through an adjustment (restock /
correction, with a reason), a receipt, a transfer, an approved stock count or part usage on a maintenance
record - never by sending a new quantity_on_hand.

Prices are left out of the RESPONSE for technicians (null, with `prices_hidden` true), not only of the screen.
"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.common import reject_explicit_nulls
from app.services.stock_costs import amount

MAX_QUANTITY = 100_000            # one movement / one usage line
PART_DESCRIPTION_MAX = 2000
REASON_MAX = 500

PartName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
# IMedora's own catalog code: trimmed and upper-cased so "pn-psu-016" and "PN-PSU-016" are one part.
PartNumber = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=100,
                                              pattern=r"^\S+$")]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=20)]
PartDescription = Annotated[str, StringConstraints(strip_whitespace=True, max_length=PART_DESCRIPTION_MAX)]
Quantity = Annotated[int, Field(ge=1, le=MAX_QUANTITY)]
Threshold = Annotated[int, Field(ge=0, le=MAX_QUANTITY)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=REASON_MAX)]
Target = Annotated[int, Field(ge=1, le=MAX_QUANTITY)]
Price = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=2, description="Of one unit. Send as a string to keep it exact.")]
Place100 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Place50 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
PartCategory = Literal["battery", "cable", "consumable", "display", "electronic", "filter", "mechanical", "power", "sensor",
                       "tubing", "other"]
StockStatus = Literal["available", "low_stock", "out_of_stock"]
MAX_COUNT_LINES = 1000


def _blank_to_none(v: Any) -> Any:
    return None if isinstance(v, str) and not v.strip() else v


# ---- catalog ---------------------------------------------------------------------------------------
class PartCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: PartName
    part_number: PartNumber = Field(description="Unique catalog code; stored upper-case, no spaces.")
    unit: Unit = "piece"
    description: Optional[PartDescription] = None
    name_en: Optional[PartName] = Field(default=None, description="English name; `name` is the main (Arabic) one.")
    category: PartCategory = "other"
    manufacturer_id: Optional[uuid.UUID] = None
    device_model_ids: List[uuid.UUID] = Field(default_factory=list, max_length=100, description="Device models the part fits.")

    _blank = field_validator("name_en", mode="before")(_blank_to_none)


class PartUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[PartName] = None
    part_number: Optional[PartNumber] = None
    unit: Optional[Unit] = None
    description: Optional[PartDescription] = Field(default=None, description="null clears it.")
    name_en: Optional[PartName] = None
    category: Optional[PartCategory] = None
    manufacturer_id: Optional[uuid.UUID] = None
    device_model_ids: Optional[List[uuid.UUID]] = Field(default=None, max_length=100)
    is_active: Optional[bool] = Field(default=None, description="false archives the part: it is no longer received or newly stocked.")

    _blank = field_validator("name_en", mode="before")(_blank_to_none)

    @model_validator(mode="after")
    def _check(self):
        reject_explicit_nulls(self, ("name", "part_number", "unit", "category", "device_model_ids", "is_active"))
        if not self.model_fields_set:
            raise ValueError("Nothing to change.")
        return self


class NameRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str


class PartModelRef(NameRef):
    manufacturer: NameRef


class PartPhotoRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    is_main: bool


class PartResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    name_en: Optional[str] = None
    category: str = "other"
    manufacturer: Optional[NameRef] = None
    device_models: List[PartModelRef] = Field(default_factory=list)
    photos: List[PartPhotoRef] = Field(default_factory=list, description="Main photo first; GET /parts/{id}/photos/{photo_id}.")
    main_photo_id: Optional[uuid.UUID] = None
    is_active: bool = True
    id: uuid.UUID
    name: str
    part_number: str
    unit: str
    description: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class PartSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    part_number: str
    unit: str
    name_en: Optional[str] = None
    category: str = "other"
    main_photo_id: Optional[uuid.UUID] = None
    is_active: bool = True


# ---- stock -----------------------------------------------------------------------------------------
class _StockSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_quantity: Optional[Target] = Field(default=None, description="Quantity to buy up to; not below the minimum.")
    target_price: Optional[Price] = None
    store: Optional[Place100] = None
    shelf: Optional[Place50] = None
    bin: Optional[Place50] = None

    _blank = field_validator("store", "shelf", "bin", mode="before")(_blank_to_none)


class InventoryCreate(_StockSettings):
    part_id: uuid.UUID
    hospital_id: Optional[uuid.UUID] = Field(default=None, description="Defaults to the caller's own hospital.")
    quantity_on_hand: Annotated[int, Field(ge=0, le=MAX_QUANTITY)] = Field(
        default=0, description="Opening stock, recorded as the first stock movement.")
    reorder_threshold: Optional[Threshold] = None
    reason: Optional[Reason] = Field(default=None, description="Why / where the opening stock comes from.")
    unit_cost: Optional[Price] = Field(default=None, description="Cost of one unit of the opening stock, when known.")

    @model_validator(mode="after")
    def _cost_of_something(self):
        if self.unit_cost is not None and self.quantity_on_hand == 0:
            raise ValueError("unit_cost is the cost of the opening stock: give quantity_on_hand too")
        return self


class InventoryUpdate(_StockSettings):
    """Settings only: limits, target price, storage place. null removes a value. The quantity changes through movements."""
    reorder_threshold: Optional[Threshold] = Field(default=None, description="Minimum quantity. null removes the threshold.")

    @model_validator(mode="after")
    def _something(self):
        if not self.model_fields_set:
            raise ValueError("Nothing to change.")
        return self


class AdjustmentKind(StrEnum):
    RESTOCK = "restock"          # stock received: quantity_change > 0
    CORRECTION = "correction"    # stock count, damage, expiry, loss...: either sign
    LOSS = "loss"                # damaged or lost: quantity_change < 0


class InventoryAdjustment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: AdjustmentKind
    quantity_change: Annotated[int, Field(ge=-MAX_QUANTITY, le=MAX_QUANTITY)] = Field(
        description="Signed change of the quantity on hand (never 0).")
    reason: Reason

    @field_validator("quantity_change")
    @classmethod
    def _not_zero(cls, v: int) -> int:
        if v == 0:
            raise ValueError("quantity_change cannot be 0")
        return v

    @model_validator(mode="after")
    def _restock_adds(self):
        if self.kind is AdjustmentKind.RESTOCK and self.quantity_change < 0:
            raise ValueError("A restock adds stock: quantity_change must be positive (use a correction to remove stock).")
        if self.kind is AdjustmentKind.LOSS and self.quantity_change > 0:
            raise ValueError("Damage or loss removes stock: quantity_change must be negative.")
        return self


class ReceiptCreate(BaseModel):
    """A purchase that arrived. The unit price moves the hospital's average cost."""
    model_config = ConfigDict(extra="forbid")
    quantity: Quantity
    unit_price: Price
    supplier_id: uuid.UUID = Field(description="A maintenance company of the organization.")
    received_on: date
    invoice_number: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]] = None
    note: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=REASON_MAX)]] = None

    _blank = field_validator("invoice_number", "note", mode="before")(_blank_to_none)


class OpeningCost(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit_cost: Price
    reason: Reason


class TransferCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inventory_id: uuid.UUID = Field(description="Stock row the parts leave.")
    to_hospital_id: uuid.UUID
    quantity: Quantity
    reason: Reason


class HospitalRef(BaseModel):
    id: uuid.UUID
    name: str
    code: str


class InventoryResponse(BaseModel):
    id: uuid.UUID
    hospital: HospitalRef
    part: PartSummary
    quantity_on_hand: int
    reorder_threshold: Optional[int] = None
    is_low_stock: bool
    status: StockStatus
    target_quantity: Optional[int] = None
    store: Optional[str] = None
    shelf: Optional[str] = None
    bin: Optional[str] = None
    currency: str = "EGP"
    average_cost: Optional[Decimal] = Field(default=None, description="Weighted average cost of one unit; null = no price.")
    value: Optional[Decimal] = Field(default=None, description="quantity_on_hand x average_cost; null = no price.")
    target_price: Optional[Decimal] = None
    prices_hidden: bool = Field(default=True, description="true: the caller may not see prices; they are null.")
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, inv, prices: bool = False) -> "InventoryResponse":
        return cls(
            id=inv.id, hospital=HospitalRef(id=inv.hospital.id, name=inv.hospital.name, code=inv.hospital.code),
            part=PartSummary.model_validate(inv.part), quantity_on_hand=inv.quantity_on_hand,
            reorder_threshold=inv.reorder_threshold, is_low_stock=inv.is_low_stock,
            status=inv.status, target_quantity=inv.target_quantity, store=inv.store, shelf=inv.shelf, bin=inv.bin,
            currency=inv.currency, prices_hidden=not prices,
            **(dict(average_cost=inv.average_cost, value=amount(inv.quantity_on_hand, inv.average_cost),
                    target_price=inv.target_price) if prices else {}),
            created_at=inv.created_at, updated_at=inv.updated_at,
        )


class PriceWarning(BaseModel):
    """The purchase price is above the target price. The receipt is recorded all the same."""
    target_price: Decimal
    unit_price: Decimal
    difference: Decimal
    percent: Decimal


class ReceiptResponse(BaseModel):
    inventory: InventoryResponse
    previous_average_cost: Optional[Decimal] = None
    price_warning: Optional[PriceWarning] = None


class InventorySummary(BaseModel):
    """Totals of EVERY row the filters match, not of one page."""
    parts: int
    available: int
    low_stock: int
    out_of_stock: int
    units: int
    currency: str = "EGP"
    total_value: Optional[Decimal] = Field(default=None, description="Parts without a price are not included.")
    unpriced: Optional[int] = Field(default=None, description="Rows with stock on hand and no price.")
    used_value_this_month: Optional[Decimal] = None
    prices_hidden: bool


class PurchaseLine(BaseModel):
    inventory: InventoryResponse
    suggested_quantity: Optional[int] = Field(default=None, description="target - on hand; null = no target set.")
    expected_price: Optional[Decimal] = Field(default=None, description="Target price, else the last purchase price.")
    price_source: Optional[Literal["target", "last_purchase"]] = None
    line_total: Optional[Decimal] = None


class PurchaseList(BaseModel):
    """Parts at or below their minimum."""
    items: List[PurchaseLine]
    currency: str = "EGP"
    total: Optional[Decimal] = Field(default=None, description="Sum of the lines that have a quantity and a price.")
    without_price: int
    without_target: int
    prices_hidden: bool


class MovementKind(StrEnum):
    OPENING_COST = "opening_cost"  # the cost of stock that had none; the quantity does not change
    LOSS = "loss"                  # damaged or lost
    TRANSFER_OUT = "transfer_out"
    TRANSFER_IN = "transfer_in"
    OPENING = "opening"            # stock row created with an opening quantity
    RESTOCK = "restock"
    CORRECTION = "correction"
    USAGE = "usage"                # part used on a maintenance record
    USAGE_CHANGE = "usage_change"  # quantity of a usage line corrected
    USAGE_RETURN = "usage_return"  # usage line removed: stock given back


class Actor(BaseModel):
    id: uuid.UUID
    name: str
    role: str


class StockMovement(BaseModel):
    at: datetime
    kind: MovementKind
    quantity_change: int
    quantity_after: int
    reason: Optional[str] = None
    maintenance_record_id: Optional[uuid.UUID] = None
    by: Optional[Actor] = None


class StockHistory(BaseModel):
    inventory: InventoryResponse
    movements: List[StockMovement] = Field(description="Oldest first.")
    untracked_change: int = Field(
        description="Part of the current quantity not explained by the recorded movements: stock written "
                    "directly in the database (seed data, imports). 0 when every change went through the API.")


class SupplierRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name_ar: str
    name_en: Optional[str] = None


class MovementResponse(BaseModel):
    """One row of the stock ledger. Rows are never changed or deleted."""
    id: uuid.UUID
    at: datetime
    kind: MovementKind
    inventory_id: uuid.UUID
    part: PartSummary
    hospital: HospitalRef
    quantity_change: int
    quantity_before: int
    quantity_after: int
    reason: Optional[str] = None
    supplier: Optional[SupplierRef] = None
    invoice_number: Optional[str] = None
    received_on: Optional[date] = None
    maintenance_record_id: Optional[uuid.UUID] = None
    transfer_id: Optional[uuid.UUID] = None
    other_hospital: Optional[HospitalRef] = None
    stock_count_id: Optional[uuid.UUID] = None
    by: Optional[Actor] = None
    currency: str = "EGP"
    unit_cost: Optional[Decimal] = None
    value: Optional[Decimal] = Field(default=None, description="quantity_change x unit_cost.")
    average_cost_after: Optional[Decimal] = None
    prices_hidden: bool

    @classmethod
    def build(cls, m, person=None, prices: bool = False) -> "MovementResponse":
        def hospital(h):
            return HospitalRef(id=h.id, name=h.name, code=h.code) if h else None
        return cls(
            id=m.id, at=m.created_at, kind=m.kind, inventory_id=m.inventory_id, part=PartSummary.model_validate(m.part),
            hospital=hospital(m.hospital), quantity_change=m.quantity_change, quantity_before=m.quantity_before,
            quantity_after=m.quantity_after, reason=m.reason,
            supplier=SupplierRef.model_validate(m.supplier) if m.supplier else None, invoice_number=m.invoice_number,
            received_on=m.received_on, maintenance_record_id=m.maintenance_record_id, transfer_id=m.transfer_id,
            other_hospital=hospital(m.other_hospital), stock_count_id=m.stock_count_id,
            by=Actor(id=person.id, name=person.full_name, role=person.role.name) if person else None, prices_hidden=not prices,
            **(dict(unit_cost=m.unit_cost, value=amount(m.quantity_change, m.unit_cost) if m.quantity_change else None,
                    average_cost_after=m.average_after) if prices else {}))


# ---- stock counts --------------------------------------------------------------------------------------
class CountEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inventory_id: uuid.UUID
    counted_quantity: Annotated[int, Field(ge=0, le=MAX_QUANTITY)]


class CountLines(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: List[CountEntry] = Field(min_length=1, max_length=MAX_COUNT_LINES)
    note: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=REASON_MAX)]] = None

    _blank = field_validator("note", mode="before")(_blank_to_none)

    @field_validator("lines")
    @classmethod
    def _once(cls, v):
        if len({line.inventory_id for line in v}) != len(v):
            raise ValueError("each stock row can be counted once")
        return v


class CountCreate(CountLines):
    hospital_id: Optional[uuid.UUID] = Field(default=None, description="Defaults to the caller's own hospital.")


class CountLineResponse(BaseModel):
    inventory_id: uuid.UUID
    part: PartSummary
    store: Optional[str] = None
    shelf: Optional[str] = None
    bin: Optional[str] = None
    system_quantity: int
    counted_quantity: int
    difference: int
    unit_cost: Optional[Decimal] = None
    difference_value: Optional[Decimal] = None
    changed_since: bool = Field(description="A draft only: the stock moved after this quantity was counted; count it again.")


class CountResponse(BaseModel):
    id: uuid.UUID
    hospital: HospitalRef
    status: Literal["draft", "approved", "cancelled"]
    note: Optional[str] = None
    created_by: Optional[Actor] = None
    created_at: datetime
    approved_by: Optional[Actor] = None
    approved_at: Optional[datetime] = None
    lines_total: int
    lines_different: int
    currency: str = "EGP"
    surplus_value: Decimal
    shortage_value: Decimal
    net_value: Decimal
    unpriced_differences: int
    lines: Optional[List[CountLineResponse]] = Field(default=None, description="Only when one count is read.")


# ---- usage -----------------------------------------------------------------------------------------
class PartUse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part_id: uuid.UUID
    quantity: Quantity


class PartUseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: Quantity


class UsedPart(BaseModel):
    id: uuid.UUID
    part: PartSummary
    quantity: int
    unit_cost: Optional[Decimal] = Field(default=None, description="Average cost at the moment of use; never changed later.")
    cost: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, mp, prices: bool = False) -> "UsedPart":
        return cls(id=mp.id, part=PartSummary.model_validate(mp.part), quantity=mp.quantity,
                   **(dict(unit_cost=mp.unit_cost, cost=amount(mp.quantity, mp.unit_cost)) if prices else {}),
                   created_at=mp.created_at, updated_at=mp.updated_at)


class UsageResponse(BaseModel):
    id: uuid.UUID
    part: PartSummary
    quantity: int
    maintenance_record_id: uuid.UUID
    hospital_id: uuid.UUID
    device_id: uuid.UUID
    ticket_id: Optional[uuid.UUID] = None
    ticket_number: Optional[str] = None
    performed_at: datetime
    created_at: datetime


class DevicePartsCost(BaseModel):
    """Everything used on one device since the first record."""
    device_id: uuid.UUID
    currency: str = "EGP"
    total: Decimal = Field(description="Lines without a price are not included.")
    lines: int
    lines_without_price: int
