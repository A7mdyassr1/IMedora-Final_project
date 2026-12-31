"""Assignable staff and their workload (B13; Master Prompt §18-§19: "assign technician").

An assignment takes a user id (POST /tickets/{id}/assignments), but the user list is admin-only, so an
engineer had no way to find the people they may assign. GET /staff closes that gap:

- Who may ask: the people who assign others - administrators (whole organization) and biomedical
  engineers (their own hospital). Technicians only take tickets themselves and department users never
  assign: 403.
- Who is listed: exactly the users an assignment accepts - active, not deleted technicians and
  biomedical engineers (ASSIGNABLE_ROLES). `hospital_id` narrows the list (a ticket's hospital); it never
  widens the caller's scope.
- Workload: `open_assignments` = the user's active assignments on tickets that are not deleted and not
  resolved, closed or cancelled. One aggregate query; `sort=workload` lists the least busy first.
"""
import uuid
from typing import List, Optional, Tuple

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.exceptions import ForbiddenError
from app.core.roles import Role
from app.core.ticket_workflow import ASSIGNABLE_ROLES, ASSIGNMENTS_FROZEN
from app.models.department import Department
from app.models.hospital import Hospital
from app.models.role import Role as RoleRow
from app.models.ticket import MaintenanceTicket, TicketAssignment
from app.models.user import User

ASSIGNERS = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})


class StaffService:
    def __init__(self, db: Session):
        self.db = db

    def list(self, scope: AccessScope, hospital_id: Optional[uuid.UUID], role: Optional[Role], q: Optional[str],
             sort: str, page: int, page_size: int) -> Tuple[List[dict], int]:
        if scope.role not in ASSIGNERS:
            raise ForbiddenError("Only administrators and biomedical engineers can look up staff to assign.")
        roles = [r.value for r in ASSIGNABLE_ROLES if role is None or r is role]
        workload = (
            select(TicketAssignment.user_id, func.count().label("n"))
            .join(MaintenanceTicket, MaintenanceTicket.id == TicketAssignment.ticket_id)
            .where(TicketAssignment.unassigned_at.is_(None), MaintenanceTicket.deleted_at.is_(None),
                   MaintenanceTicket.organization_id == scope.organization_id,
                   MaintenanceTicket.status.not_in(list(ASSIGNMENTS_FROZEN)))
            .group_by(TicketAssignment.user_id).subquery()
        )
        open_count = func.coalesce(workload.c.n, 0)
        where = [User.organization_id == scope.organization_id, User.is_active.is_(True), User.deleted_at.is_(None),
                 RoleRow.name.in_(roles)]
        if scope.structure_hospital_id is not None:
            where.append(User.hospital_id == scope.structure_hospital_id)
        if hospital_id is not None:
            where.append(User.hospital_id == hospital_id)
        if q and q.strip():
            term = q.strip()
            where.append(or_(User.full_name.icontains(term, autoescape=True), User.email.icontains(term, autoescape=True)))
        base = (select(User.id, User.full_name, User.email, RoleRow.name, User.hospital_id, Hospital.name,
                       User.department_id, Department.name, open_count.label("open_assignments"))
                .join(RoleRow, RoleRow.id == User.role_id)
                .join(Hospital, and_(Hospital.id == User.hospital_id))
                .outerjoin(Department, Department.id == User.department_id)
                .outerjoin(workload, workload.c.user_id == User.id)
                .where(*where))
        total = self.db.scalar(select(func.count()).select_from(base.subquery()))
        order = ([open_count, func.lower(User.full_name), User.id] if sort == "workload"
                 else [func.lower(User.full_name), User.id])
        rows = self.db.execute(base.order_by(*order).offset((page - 1) * page_size).limit(page_size)).all()
        items = [{"id": r[0], "full_name": r[1], "email": r[2], "role": r[3], "hospital_id": r[4],
                  "hospital_name": r[5], "department_id": r[6], "department_name": r[7], "open_assignments": r[8]}
                 for r in rows]
        return items, total
