"""Maintenance contracts. Scope: the caller's DEVICE scope (own hospital; administrators: the organization),
as plain WHERE clauses. Department users are refused by the service before any lookup."""
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Dict, Iterable, List, Optional, Tuple

from sqlalchemy import Date, cast, func, or_, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.contract_status import IN_FORCE, status_sql
from app.core.enums import ContractType
from app.models.audit_log import AuditLog
from app.models.attachment import Attachment
from app.models.company import MaintenanceCompany
from app.models.contract import ContractAmendment, ContractDevice, ContractProtocolTemplate, MaintenanceContract
from app.models.device import Device
from app.models.maintenance import MaintenanceRecord, MaintenanceType
from app.models.ticket import MaintenanceTicket
from app.models.user import User
from app.repositories.analytics_repository import PREVENTIVE, type_named
from app.repositories.pagination import paginate

C = MaintenanceContract
SORT = {"end_date": C.end_date, "start_date": C.start_date, "contract_number": C.contract_number, "created_at": C.created_at}


@dataclass
class ContractFilters:
    search: Optional[str] = None
    hospital_id: Optional[uuid.UUID] = None
    company_id: Optional[uuid.UUID] = None
    contract_type: Optional[ContractType] = None
    status: Optional[List[str]] = None
    device_id: Optional[uuid.UUID] = None
    ends_from: Optional[date] = None   # inclusive
    ends_to: Optional[date] = None     # inclusive


def scoped(scope: AccessScope) -> list:
    conditions = [C.organization_id == scope.organization_id]
    if scope.device_hospital_id is not None:
        conditions.append(C.hospital_id == scope.device_hospital_id)
    return conditions


class ContractRepository:
    def __init__(self, db: Session):
        self.db = db

    def add(self, obj):
        self.db.add(obj)
        self.db.flush()
        return obj

    def today(self) -> date:
        return self.db.scalar(select(func.current_date()))

    def get(self, scope: AccessScope, contract_id: uuid.UUID, lock: Optional[str] = None) -> Optional[MaintenanceContract]:
        """lock: "update" (a change) or "share" (a visit: the contract must not change meanwhile)."""
        stmt = select(C).where(C.id == contract_id, *scoped(scope))
        if lock:
            stmt = stmt.with_for_update(of=C, read=lock == "share")
        return self.db.scalars(stmt.execution_options(populate_existing=True)).first()

    def _filtered(self, scope: AccessScope, f: ContractFilters):
        stmt = select(C).where(*scoped(scope))
        for column, value in ((C.hospital_id, f.hospital_id), (C.company_id, f.company_id), (C.contract_type, f.contract_type)):
            if value is not None:
                stmt = stmt.where(column == value)
        if f.status:
            stmt = stmt.where(status_sql().in_(f.status))
        if f.device_id:
            stmt = stmt.where(C.id.in_(select(ContractDevice.contract_id).where(
                ContractDevice.device_id == f.device_id, ContractDevice.removed_at.is_(None))))
        if f.ends_from:
            stmt = stmt.where(C.end_date >= f.ends_from)
        if f.ends_to:
            stmt = stmt.where(C.end_date <= f.ends_to)
        if f.search and f.search.strip():
            q = f.search.strip()
            companies = select(MaintenanceCompany.id).where(or_(MaintenanceCompany.name_ar.icontains(q, autoescape=True),
                                                                MaintenanceCompany.name_en.icontains(q, autoescape=True)))
            stmt = stmt.where(or_(C.contract_number.icontains(q, autoescape=True), C.title.icontains(q, autoescape=True),
                                  C.company_id.in_(companies)))
        return stmt

    def list(self, scope: AccessScope, f: ContractFilters, sort: str, descending: bool, page: int,
             page_size: int) -> Tuple[List[MaintenanceContract], int]:
        column = SORT[sort]
        return paginate(self.db, self._filtered(scope, f).order_by(column.desc() if descending else column.asc(), C.id),
                        page, page_size)

    def counts(self, scope: AccessScope, f: ContractFilters) -> Dict[str, int]:
        rows = self._filtered(scope, f).with_only_columns(status_sql().label("status")).subquery()
        return dict(self.db.execute(select(rows.c.status, func.count()).group_by(rows.c.status)).all())

    def value_in_force(self, scope: AccessScope, f: ContractFilters) -> dict:
        rows = self._filtered(scope, f).where(status_sql().in_(IN_FORCE), C.value.is_not(None)).with_only_columns(
            C.currency, C.value).subquery()
        return dict(self.db.execute(select(rows.c.currency, func.sum(rows.c.value)).group_by(rows.c.currency)).all())

    # ---- devices --------------------------------------------------------------------------------------
    def device_counts(self, contract_ids: Iterable[uuid.UUID]) -> Dict[uuid.UUID, int]:
        return dict(self.db.execute(select(ContractDevice.contract_id, func.count()).where(
            ContractDevice.contract_id.in_(list(contract_ids)), ContractDevice.removed_at.is_(None))
            .group_by(ContractDevice.contract_id)).all())

    def links(self, contract_id: uuid.UUID, active_only: bool = False) -> List[ContractDevice]:
        stmt = select(ContractDevice).join(Device, Device.id == ContractDevice.device_id).where(
            ContractDevice.contract_id == contract_id)
        if active_only:
            stmt = stmt.where(ContractDevice.removed_at.is_(None))
        return list(self.db.scalars(stmt.order_by(Device.device_code, Device.id).execution_options(populate_existing=True)))

    def covers(self, contract_id: uuid.UUID, device_id: uuid.UUID) -> bool:
        return self.db.scalar(select(ContractDevice.id).where(
            ContractDevice.contract_id == contract_id, ContractDevice.device_id == device_id,
            ContractDevice.removed_at.is_(None))) is not None

    def covering(self, scope: AccessScope, device_id: uuid.UUID) -> List[MaintenanceContract]:
        """Contracts in force that cover the device; the one that ends last comes first."""
        return list(self.db.scalars(self._filtered(scope, ContractFilters(device_id=device_id, status=list(IN_FORCE)))
                                    .order_by(C.end_date.desc(), C.id)))

    def company_devices(self, scope: AccessScope, company_id: uuid.UUID, page: int, page_size: int):
        """Devices the company covers today."""
        contracts = self._filtered(scope, ContractFilters(company_id=company_id, status=list(IN_FORCE))).with_only_columns(C.id)
        stmt = select(Device).where(Device.id.in_(select(ContractDevice.device_id).where(
            ContractDevice.contract_id.in_(contracts), ContractDevice.removed_at.is_(None)))).order_by(Device.device_code, Device.id)
        return paginate(self.db, stmt, page, page_size)

    # ---- amendments, documents, template ----------------------------------------------------------------
    def amendments(self, contract_id: uuid.UUID) -> List[ContractAmendment]:
        return list(self.db.scalars(select(ContractAmendment).where(ContractAmendment.contract_id == contract_id)
                                    .order_by(ContractAmendment.number)))

    def documents(self, contract_id: uuid.UUID) -> List[Attachment]:
        return list(self.db.scalars(select(Attachment).where(Attachment.contract_id == contract_id)
                                    .order_by(Attachment.created_at, Attachment.id)))

    def template(self, organization_id: uuid.UUID, for_update: bool = False) -> Optional[ContractProtocolTemplate]:
        stmt = select(ContractProtocolTemplate).where(ContractProtocolTemplate.organization_id == organization_id)
        return self.db.scalars(stmt.with_for_update() if for_update else stmt).first()

    # ---- performance ------------------------------------------------------------------------------------
    def visits(self, contract_id: uuid.UUID) -> Tuple[int, int]:
        """(days with preventive work, all records) of the contract."""
        r = MaintenanceRecord
        days = self.db.scalar(select(func.count(func.distinct(cast(r.performed_at, Date)))).where(
            r.contract_id == contract_id,
            r.maintenance_type_id.in_(select(MaintenanceType.id).where(type_named(PREVENTIVE)))))
        total = self.db.scalar(select(func.count()).select_from(r).where(r.contract_id == contract_id))
        return days or 0, total or 0

    def faults(self, contract: MaintenanceContract) -> list:
        """(reported at, first visit under the contract or None, resolved at or None, ticket id, device) for every request on a
        covered device reported while the contract was in force."""
        t, r = MaintenanceTicket, MaintenanceRecord
        first = (select(func.min(r.performed_at)).where(r.ticket_id == t.id, r.contract_id == contract.id)
                 .correlate(t).scalar_subquery())
        devices = select(ContractDevice.device_id).where(ContractDevice.contract_id == contract.id)
        stmt = select(t.created_at, first, t.resolved_at, t.id, Device).join(Device, Device.id == t.device_id).order_by(t.created_at).where(
            t.device_id.in_(devices), t.deleted_at.is_(None), t.status != "cancelled",
            cast(t.created_at, Date).between(contract.start_date, contract.end_date))
        if contract.cancelled_at is not None:
            stmt = stmt.where(t.created_at < contract.cancelled_at)
        return list(self.db.execute(stmt))

    # ---- history ----------------------------------------------------------------------------------------
    def audit_rows(self, contract: MaintenanceContract) -> list:
        """(AuditLog, actor name) of the contract and everything that belongs to it, oldest first."""
        def of(model):
            return select(model.id).where(model.contract_id == contract.id)
        a = AuditLog
        stmt = select(a, User.full_name).outerjoin(User, User.id == a.user_id).where(
            a.organization_id == contract.organization_id, or_(
                (a.table_name == C.__tablename__) & (a.record_id == contract.id),
                *((a.table_name == m.__tablename__) & a.record_id.in_(of(m)) for m in (ContractDevice, ContractAmendment, Attachment))))
        return list(self.db.execute(stmt.order_by(a.created_at, a.table_name.desc(), a.id)))
