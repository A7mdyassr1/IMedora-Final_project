"""POST /reports: which report, in which language and format, with which filters."""
import uuid
from datetime import date
from typing import Annotated, Dict, List, Literal, Optional
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.contract_status import ContractStatus
from app.core.enums import ContractType, TicketPriority, TicketStatus
from app.schemas.part import MovementKind, PartCategory, StockStatus

ReportType = Literal["maintenance_record", "maintenance_records", "preventive_schedule", "device_history", "tickets",
                     "contract_performance", "contracts", "inventory_stock", "stock_movements", "parts_usage", "purchase_list",
                     "stock_count"]


class ReportFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    record_id: Optional[uuid.UUID] = None
    device_id: Optional[uuid.UUID] = None
    contract_id: Optional[uuid.UUID] = None
    hospital_id: Optional[uuid.UUID] = None
    department_id: Optional[uuid.UUID] = None
    maintenance_type_id: Optional[uuid.UUID] = None
    performed_by: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    assigned_to_me: Optional[bool] = None
    ticket_status: Optional[List[TicketStatus]] = None
    priority: Optional[List[TicketPriority]] = None
    contract_status: Optional[List[ContractStatus]] = None
    contract_type: Optional[ContractType] = None
    schedule_state: Optional[Literal["active", "inactive", "upcoming", "due_today", "overdue"]] = None
    inventory_id: Optional[uuid.UUID] = None
    stock_count_id: Optional[uuid.UUID] = None
    manufacturer_id: Optional[uuid.UUID] = None
    category: Optional[PartCategory] = None
    stock_status: Optional[StockStatus] = None
    place: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]] = None
    movement_kind: Optional[List[MovementKind]] = None
    unpriced: Optional[bool] = Field(default=None, description="Only stock on hand without a price (engineers, administrators).")
    search: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]] = None
    date_from: Optional[date] = Field(default=None, description="Inclusive, a day in `timezone`.")
    date_to: Optional[date] = Field(default=None, description="Inclusive, a day in `timezone`.")

    @model_validator(mode="after")
    def _period(self):
        for value in (self.date_from, self.date_to):
            if value is not None and not date(1900, 1, 1) <= value <= date(2999, 12, 31):
                raise ValueError("Dates must be between 1900-01-01 and 2999-12-31.")
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to.")
        return self


# Which filters each report understands: another one is refused instead of being ignored silently.
ALLOWED: Dict[str, set] = {
    "maintenance_record": {"record_id"},
    "maintenance_records": {"device_id", "hospital_id", "department_id", "maintenance_type_id", "performed_by", "company_id",
                            "contract_id", "search", "date_from", "date_to"},
    "preventive_schedule": {"device_id", "hospital_id", "department_id", "maintenance_type_id", "schedule_state", "search"},
    "device_history": {"device_id", "date_from", "date_to"},
    "tickets": {"device_id", "hospital_id", "department_id", "ticket_status", "priority", "assigned_to_me", "search", "date_from", "date_to"},
    "contract_performance": {"contract_id"},
    "contracts": {"device_id", "hospital_id", "company_id", "contract_status", "contract_type", "search"},
    "inventory_stock": {"hospital_id", "category", "manufacturer_id", "stock_status", "place", "search", "unpriced"},
    "stock_movements": {"hospital_id", "category", "inventory_id", "company_id", "movement_kind", "search", "date_from", "date_to"},
    "parts_usage": {"hospital_id", "device_id", "date_from", "date_to"},
    "purchase_list": {"hospital_id", "category", "manufacturer_id", "place", "search"},
    "stock_count": {"stock_count_id"},
}
REQUIRED = {"maintenance_record": "record_id", "device_history": "device_id", "contract_performance": "contract_id",
            "stock_count": "stock_count_id"}


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: ReportType
    language: Literal["ar", "en"] = "ar"
    format: Literal["pdf", "xlsx"] = "pdf"
    timezone: str = Field(default="Africa/Cairo", max_length=64, description="IANA name; times are printed in it.")
    filters: ReportFilters = Field(default_factory=ReportFilters)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception:
            raise ValueError("Unknown time zone.") from None
        return value

    @model_validator(mode="after")
    def _filters_of_the_type(self):
        given = {name for name, value in self.filters if value not in (None, "", [])}
        extra = sorted(given - ALLOWED[self.type])
        if extra:
            raise ValueError(f"Filters not used by this report: {', '.join(extra)}.")
        needed = REQUIRED.get(self.type)
        if needed and needed not in given:
            raise ValueError(f"This report needs {needed}.")
        return self
