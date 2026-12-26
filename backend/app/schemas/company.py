"""Maintenance company API schemas. The organization is always the caller's own and cannot be sent."""
import uuid
from datetime import datetime
from typing import Annotated, Any, Optional

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.schemas.common import Name255, reject_explicit_nulls

Text50 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Text255 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=255,
                                         pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class _CompanyFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name_en: Optional[Text255] = None
    address: Optional[Text500] = None
    phone: Optional[Text50] = None
    email: Optional[Email] = None
    contact_person: Optional[Text255] = None
    commercial_register: Optional[Text50] = None
    tax_number: Optional[Text50] = None
    specialities: Optional[Text500] = Field(default=None, description="Free text, e.g. imaging, ventilators.")
    notes: Optional[LongText] = None

    @field_validator("*", mode="before")
    @classmethod
    def _blank_is_empty(cls, v: Any) -> Any:
        return None if isinstance(v, str) and not v.strip() else v


class CompanyCreate(_CompanyFields):
    name_ar: Name255


class CompanyUpdate(_CompanyFields):
    name_ar: Optional[Name255] = None
    is_active: Optional[bool] = Field(default=None, description="false archives the company (administrators).")

    @model_validator(mode="after")
    def _required(self):
        reject_explicit_nulls(self, ("name_ar", "is_active"))
        return self


class CompanyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name_ar: str
    name_en: Optional[str] = None
    logo_version: Optional[str] = Field(default=None, description="Changes with the logo; null = no logo.")
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    contact_person: Optional[str] = None
    commercial_register: Optional[str] = None
    tax_number: Optional[str] = None
    specialities: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
