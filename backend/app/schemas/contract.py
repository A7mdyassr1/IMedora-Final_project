"""Maintenance contract API schemas. Prices and commercial terms are left out of the RESPONSE for technicians
(COMMERCIAL_FIELDS are null and `commercial_hidden` is true): hiding them is not left to the screen."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.access import AccessScope
from app.core.contract_status import IN_FORCE, ContractStatus, contract_status
from app.core.enums import ContractType
from app.core.roles import Role
from app.models.contract import ContractAmendment, MaintenanceContract
from app.schemas.common import Name255, reject_explicit_nulls
from app.schemas.company import LongText, Text255
from app.services.protocol_clauses import unknown_placeholders

MAX_DEVICES = 500
COMMERCIAL_FIELDS = ("value", "currency", "payment_terms", "penalties", "notes")
Number50 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]
Currency = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z]{3}$")]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Language = Literal["ar", "en"]


def sees_prices(scope: AccessScope) -> bool:
    return scope.role in (Role.ADMIN, Role.BIOMEDICAL_ENGINEER)


class _Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Optional[Money] = Field(default=None, description="Send as a string to keep it exact.")
    payment_terms: Optional[LongText] = None
    preventive_visits_per_year: Optional[int] = Field(default=None, ge=0, le=366)
    response_time_hours: Optional[int] = Field(default=None, ge=1, le=8760)
    repair_time_hours: Optional[int] = Field(default=None, ge=1, le=8760)
    exclusions: Optional[LongText] = None
    penalties: Optional[LongText] = None

    @field_validator("payment_terms", "exclusions", "penalties", "notes", mode="before", check_fields=False)
    @classmethod
    def _blank_is_empty(cls, v: Any) -> Any:
        return None if isinstance(v, str) and not v.strip() else v


class ContractCreate(_Terms):
    contract_number: Number50
    title: Name255
    hospital_id: uuid.UUID
    company_id: uuid.UUID
    contract_type: ContractType
    start_date: date
    end_date: date
    currency: Currency = "EGP"
    parts_included: bool = False
    renewal_notice_days: int = Field(default=30, ge=0, le=365)
    notes: Optional[LongText] = None
    device_ids: List[uuid.UUID] = Field(default_factory=list, max_length=MAX_DEVICES)


class ContractUpdate(_Terms):
    """A draft: everything except the hospital. After signing only `notes` can change; the rest needs an amendment."""
    contract_number: Optional[Number50] = None
    title: Optional[Name255] = None
    company_id: Optional[uuid.UUID] = None
    contract_type: Optional[ContractType] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    currency: Optional[Currency] = None
    parts_included: Optional[bool] = None
    renewal_notice_days: Optional[int] = Field(default=None, ge=0, le=365)
    notes: Optional[LongText] = None
    protocol_language: Optional[Language] = None

    @model_validator(mode="after")
    def _required(self):
        reject_explicit_nulls(self, ("contract_number", "title", "company_id", "contract_type", "start_date", "end_date",
                                     "currency", "parts_included", "renewal_notice_days", "protocol_language"))
        return self


class DeviceIds(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_ids: List[uuid.UUID] = Field(min_length=1, max_length=MAX_DEVICES)


class Signatures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signed_date: date
    first_party_name: Name255 = Field(description="Who signs for the hospital")
    first_party_title: Name255
    second_party_name: Name255 = Field(description="Who signs for the company")
    second_party_title: Name255


class ContractSign(Signatures):
    protocol_language: Language = "ar"


class ContractCancel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Reason


class AmendmentChanges(_Terms):
    title: Optional[Name255] = None
    end_date: Optional[date] = None
    parts_included: Optional[bool] = None
    renewal_notice_days: Optional[int] = Field(default=None, ge=0, le=365)

    @model_validator(mode="after")
    def _no_nulls(self):
        reject_explicit_nulls(self, self.model_fields_set)
        return self


class AmendmentCreate(Signatures):
    description: Reason
    changes: AmendmentChanges = Field(default_factory=AmendmentChanges)
    add_device_ids: List[uuid.UUID] = Field(default_factory=list, max_length=MAX_DEVICES)
    remove_device_ids: List[uuid.UUID] = Field(default_factory=list, max_length=MAX_DEVICES)

    @model_validator(mode="after")
    def _something(self):
        if not (self.changes.model_fields_set or self.add_device_ids or self.remove_device_ids):
            raise ValueError("Nothing to change: give a new value or devices to add or remove.")
        if set(self.add_device_ids) & set(self.remove_device_ids):
            raise ValueError("The same device cannot be added and removed.")
        return self


class Clause(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Name255
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ClauseSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ar: List[Clause] = Field(min_length=1, max_length=40)
    en: List[Clause] = Field(min_length=1, max_length=40)

    @model_validator(mode="after")
    def _known(self):
        unknown = unknown_placeholders(self.model_dump())
        if unknown:
            raise ValueError("Unknown placeholder: " + ", ".join("{" + u + "}" for u in unknown))
        return self


class ClausesResponse(BaseModel):
    clauses: Dict[str, List[Clause]]
    source: Literal["default", "organization", "contract"]
    placeholders: List[str]
    editable: bool


# ---- responses -------------------------------------------------------------------------------------
class CompanyRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name_ar: str
    name_en: Optional[str] = None
    logo_version: Optional[str] = None


class CompanyContact(CompanyRef):
    phone: Optional[str] = None
    email: Optional[str] = None
    contact_person: Optional[str] = None


class HospitalRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str


class ContractResponse(BaseModel):
    id: uuid.UUID
    contract_number: str
    title: str
    hospital: HospitalRef
    company: CompanyContact
    contract_type: ContractType
    status: ContractStatus
    start_date: date
    end_date: date
    days_remaining: Optional[int] = Field(default=None, description="Until the end date; only while in force.")
    device_count: int
    value: Optional[Decimal] = None
    currency: Optional[str] = None
    payment_terms: Optional[str] = None
    preventive_visits_per_year: Optional[int] = None
    response_time_hours: Optional[int] = None
    repair_time_hours: Optional[int] = None
    parts_included: bool
    exclusions: Optional[str] = None
    penalties: Optional[str] = None
    renewal_notice_days: int
    notes: Optional[str] = None
    commercial_hidden: bool = Field(description="true for technicians: prices and commercial terms are left out.")
    protocol_language: Language
    signed_date: Optional[date] = None
    first_party_name: Optional[str] = None
    first_party_title: Optional[str] = None
    second_party_name: Optional[str] = None
    second_party_title: Optional[str] = None
    cancelled_at: Optional[datetime] = None
    cancel_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, c: MaintenanceContract, scope: AccessScope, today: date, device_count: int) -> "ContractResponse":
        status = contract_status(c, today)
        same = {name: getattr(c, name) for name in cls.model_fields if name not in
                ("hospital", "company", "status", "days_remaining", "device_count", "commercial_hidden")}
        hidden = not sees_prices(scope)
        if hidden:
            same.update(dict.fromkeys(COMMERCIAL_FIELDS))
        return cls(**same, hospital=HospitalRef.model_validate(c.hospital), company=CompanyContact.model_validate(c.company),
                   status=status, days_remaining=(c.end_date - today).days if status in IN_FORCE else None,
                   device_count=device_count, commercial_hidden=hidden)


class ContractSummary(BaseModel):
    total: int
    by_status: Dict[str, int]
    value_in_force: Optional[Dict[str, Decimal]] = Field(
        default=None, description="Value of the contracts in force, by currency; null for technicians.")


class CoveredDevice(BaseModel):
    id: uuid.UUID
    device_code: str
    name: str
    serial_number: Optional[str] = None
    manufacturer_name: str
    model_name: str
    department_name: str
    hospital_name: str
    is_archived: bool

    @classmethod
    def build(cls, d) -> "CoveredDevice":
        return cls(id=d.id, device_code=d.device_code, name=d.name, serial_number=d.serial_number,
                   manufacturer_name=d.model.manufacturer.name, model_name=d.model.name,
                   department_name=d.department.name, hospital_name=d.hospital.name, is_archived=d.is_archived)


class AmendmentResponse(BaseModel):
    id: uuid.UUID
    number: int
    description: str
    changes: Dict[str, Any]
    signed_date: date
    first_party_name: str
    first_party_title: Optional[str] = None
    second_party_name: str
    second_party_title: Optional[str] = None
    created_at: datetime

    @classmethod
    def build(cls, a: ContractAmendment, scope: AccessScope) -> "AmendmentResponse":
        changes = dict(a.changes)
        if not sees_prices(scope):
            changes["fields"] = {k: v for k, v in changes.get("fields", {}).items() if k not in COMMERCIAL_FIELDS}
        same = {name: getattr(a, name) for name in cls.model_fields if name not in ("changes", "description")}
        # the free text of an amendment may name an amount
        return cls(**same, changes=changes, description=a.description if sees_prices(scope) else "")


class TimeAgainstAgreement(BaseModel):
    agreed_hours: Optional[int] = None
    measured: int = Field(description="Faults with both times recorded.")
    average_hours: Optional[float] = None
    within: Optional[int] = Field(default=None, description="How many kept the agreed time; null = nothing agreed.")


class ContractPerformance(BaseModel):
    period_from: date
    period_to: date = Field(description="Today, or the contract's last day.")
    preventive_visits_per_year: Optional[int] = None
    visits_agreed_total: Optional[int] = Field(default=None, description="For the whole contract.")
    visits_expected_to_date: Optional[int] = None
    preventive_visits_done: int = Field(description="Days with preventive work by the company: one visit may serve many devices.")
    records_total: int
    faults: int = Field(description="Maintenance requests on covered devices in the period.")
    faults_visited: int
    response: TimeAgainstAgreement
    repair: TimeAgainstAgreement


class HistoryEvent(BaseModel):
    at: datetime
    event: Literal["created", "updated", "signed", "cancelled", "amended", "devices_added", "devices_removed", "document_added"]
    by: Optional[str] = None
    fields: List[str] = Field(default_factory=list)
    devices: List[str] = Field(default_factory=list)
    amendment_number: Optional[int] = None
    document: Optional[str] = None


class ContractDocument(BaseModel):
    id: uuid.UUID
    kind: str
    amendment_number: Optional[int] = None
    file_name: Optional[str] = None
    mime_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    uploaded_by: str
    created_at: datetime


class MissingItem(BaseModel):
    field: str
    label_ar: str
    label_en: str


class ProtocolState(BaseModel):
    ready: bool
    missing: List[MissingItem]


class DeviceCoverage(BaseModel):
    """What a device or ticket page needs: no price at all."""
    contract_id: uuid.UUID
    contract_number: str
    title: str
    contract_type: ContractType
    status: ContractStatus
    start_date: date
    end_date: date
    days_remaining: int
    response_time_hours: Optional[int] = None
    repair_time_hours: Optional[int] = None
    parts_included: bool
    company: CompanyContact
