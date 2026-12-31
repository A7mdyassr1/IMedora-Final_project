"""Assignable staff (B13)."""
import uuid
from typing import Optional

from pydantic import BaseModel, Field


class StaffMember(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    role: str = Field(description="technician or biomedical_engineer")
    hospital_id: uuid.UUID
    hospital_name: str
    department_id: Optional[uuid.UUID] = None
    department_name: Optional[str] = None
    open_assignments: int = Field(description="Active assignments on tickets not yet resolved, closed or cancelled.")
