"""Assignable staff with workload (B13; Master Prompt §18-§19). Rules: app/services/staff_service.py."""
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Pagination, pagination_params
from app.core.access import scope_for
from app.core.database import get_db
from app.core.roles import Role
from app.models.user import User
from app.schemas.common import Page
from app.schemas.staff import StaffMember
from app.services.staff_service import StaffService

router = APIRouter(prefix="/staff", tags=["staff"])


@router.get(
    "", response_model=Page[StaffMember], summary="Staff who can be assigned to tickets, with their workload",
    description="Active technicians and biomedical engineers - exactly the users `POST /tickets/{id}/assignments` "
                "accepts for a ticket of their hospital. Administrators: whole organization; biomedical engineers: "
                "their own hospital; others 403. Pass the ticket's `hospital_id` to list who can take that ticket. "
                "`sort=workload` lists the least busy first.",
)
def list_staff(hospital_id: Optional[uuid.UUID] = None,
               role: Optional[Literal["technician", "biomedical_engineer"]] = None,
               q: Optional[str] = Query(None, max_length=100, description="Search name or e-mail"),
               sort: Literal["name", "workload"] = "name",
               p: Pagination = Depends(pagination_params), user: User = CurrentUser, db: Session = Depends(get_db)):
    items, total = StaffService(db).list(scope_for(user), hospital_id, Role(role) if role else None, q, sort,
                                         p.page, p.page_size)
    return Page[StaffMember](items=items, total=total, page=p.page, page_size=p.page_size)
