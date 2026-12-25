"""Maintenance companies of an organization (contractors; also the suppliers of spare parts).

    action                 technician   biomedical_engineer   admin   department_user
    ---------------------  -----------  --------------------  ------  ---------------
    read companies, logos  yes          yes                   yes     403
    add / edit / logo      403          yes                   yes     403
    archive / restore      403          403                   yes     403

Companies belong to the whole organization; another organization's company is 404. They are archived
(is_active), never deleted: old contracts and visits keep their company. Every change is audited.
"""
import uuid
from typing import List, Optional, Tuple

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.core.roles import Role
from app.models.company import MaintenanceCompany
from app.repositories.pagination import paginate
from app.schemas.company import CompanyCreate, CompanyUpdate
from app.services.audit_service import AuditService, snapshot

STAFF = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER, Role.TECHNICIAN})
MANAGERS = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})
DUPLICATE = "A maintenance company with this Arabic name already exists."


def require_company_reader(scope: AccessScope) -> None:
    if scope.role not in STAFF:
        raise ForbiddenError("Maintenance companies and contracts are available to technicians, biomedical engineers "
                             "and administrators.")


def require_company_manager(scope: AccessScope) -> None:
    if scope.role not in MANAGERS:
        raise ForbiddenError("Only biomedical engineers and administrators can manage maintenance companies.")


class CompanyService:
    def __init__(self, db: Session):
        self.db = db
        self.audit = AuditService(db)

    def get(self, scope: AccessScope, company_id: uuid.UUID, for_update: bool = False) -> MaintenanceCompany:
        require_company_reader(scope)
        stmt = select(MaintenanceCompany).where(MaintenanceCompany.id == company_id,
                                                MaintenanceCompany.organization_id == scope.organization_id)
        if for_update:
            stmt = stmt.with_for_update()
        company = self.db.scalars(stmt.execution_options(populate_existing=True)).first()
        if company is None:
            raise NotFoundError("Maintenance company not found.")
        return company

    def list(self, scope: AccessScope, search: Optional[str], is_active: Optional[bool], page: int,
             page_size: int) -> Tuple[List[MaintenanceCompany], int]:
        require_company_reader(scope)
        c = MaintenanceCompany
        stmt = select(c).where(c.organization_id == scope.organization_id)
        if is_active is not None:
            stmt = stmt.where(c.is_active.is_(is_active))
        if search and search.strip():
            q = search.strip()
            stmt = stmt.where(or_(*(column.icontains(q, autoescape=True) for column in
                                    (c.name_ar, c.name_en, c.contact_person, c.phone, c.email, c.specialities,
                                     c.commercial_register, c.tax_number))))
        return paginate(self.db, stmt.order_by(c.name_ar, c.id), page, page_size)

    def _check_name(self, scope: AccessScope, name: str, except_id: Optional[uuid.UUID] = None) -> None:
        found = self.db.scalar(select(MaintenanceCompany.id).where(
            MaintenanceCompany.organization_id == scope.organization_id, MaintenanceCompany.name_ar == name))
        if found is not None and found != except_id:
            raise ConflictError(DUPLICATE)

    def create(self, scope: AccessScope, data: CompanyCreate) -> MaintenanceCompany:
        require_company_manager(scope)
        self._check_name(scope, data.name_ar)
        company = MaintenanceCompany(organization_id=scope.organization_id, **data.model_dump())
        self.db.add(company)
        self.db.flush()
        self.audit.inserted(scope.user_id, company)
        self.db.commit()
        return self.get(scope, company.id)

    def update(self, scope: AccessScope, company_id: uuid.UUID, data: CompanyUpdate) -> MaintenanceCompany:
        require_company_manager(scope)
        company = self.get(scope, company_id, for_update=True)
        changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if getattr(company, k) != v}
        if "is_active" in changes and not scope.is_admin:
            raise ForbiddenError("Only administrators can archive or restore a maintenance company.")
        if not changes:
            self.db.rollback()
            return self.get(scope, company_id)
        if "name_ar" in changes:
            self._check_name(scope, changes["name_ar"], company.id)
        before = snapshot(company)
        for key, value in changes.items():
            setattr(company, key, value)
        self.db.flush()
        self.audit.updated(scope.user_id, company, before)
        self.db.commit()
        return self.get(scope, company_id)
