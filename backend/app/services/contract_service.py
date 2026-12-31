"""Maintenance contracts with companies.

    action                                 technician      biomedical_engineer   admin          department_user
    -------------------------------------  --------------  --------------------  -------------  ---------------
    read contracts, devices, visits,       own hospital    own hospital          organization   403
    performance, history                   (no prices)
    protocol, documents, amendments' text  403             own hospital          organization   403
    create / edit / sign / amend / cancel  403             own hospital          organization   403
    edit the organization's clauses        403             403                   yes            403

Out of scope = 404. Prices are left out of the RESPONSE for technicians (app/schemas/contract.py).

Life of a contract (status: app/core/contract_status.py):
- a draft can be changed freely; it becomes a real contract only by `sign`, which needs the date, both
  signatories and every required piece of data (app/services/protocol_clauses.missing_data);
- signing freezes the clauses and stores the final protocol, which is never replaced or deleted;
- after that, terms and covered devices change only through a numbered, signed amendment with its own
  document; only the internal notes stay editable;
- cancelling needs a reason and is final. Nothing is ever deleted.

Every change locks the contract row, is audited, and commits once.
"""
import logging
import re
import uuid
from datetime import date
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Iterable, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.contract_status import ContractStatus, contract_status
from app.core.enums import AuditAction
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.contract import ContractAmendment, ContractDevice, ContractProtocolTemplate, MaintenanceContract
from app.documents.layout import Brand
from app.documents.protocol import amendment_pdf, company_name, protocol_number, protocol_pdf
from app.models.hospital import Hospital
from app.models.organization import Organization
from app.repositories.contract_repository import ContractFilters, ContractRepository
from app.repositories.device_repository import DeviceRepository
from app.schemas.contract import (
    COMMERCIAL_FIELDS, AmendmentCreate, ClauseSet, ContractCreate, ContractPerformance, ContractSign, ContractSummary,
    ContractUpdate, HistoryEvent, TimeAgainstAgreement, sees_prices,
)
from app.services.attachment_service import AttachmentService
from app.services.audit_service import AuditService, _json_safe, snapshot
from app.services.company_service import MANAGERS, CompanyService, require_company_reader
from app.services.logo_service import LogoService
from app.services.protocol_clauses import DEFAULT_CLAUSES, LABELS, missing_data

logger = logging.getLogger(__name__)


class ContractLockedError(ConflictError):
    code = "contract_locked"
    default_message = "A signed contract is changed only by an amendment."


class ContractIncompleteError(ConflictError):
    code = "contract_incomplete"
    default_message = "The contract cannot be signed yet: some data is missing."


def missing_items(keys: Iterable[str]) -> List[dict]:
    return [{"field": key, "label_ar": LABELS[key][0], "label_en": LABELS[key][1]} for key in keys]


class ContractService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ContractRepository(db)
        self.devices = DeviceRepository(db)
        self.companies = CompanyService(db)
        self.audit = AuditService(db)

    # ---- permissions and loading -------------------------------------------------------------------------
    @staticmethod
    def require_manager(scope: AccessScope) -> None:
        if scope.role not in MANAGERS:
            raise ForbiddenError("Only biomedical engineers and administrators can manage maintenance contracts.")

    def get(self, scope: AccessScope, contract_id: uuid.UUID, lock: Optional[str] = None) -> MaintenanceContract:
        require_company_reader(scope)
        contract = self.repo.get(scope, contract_id, lock)
        if contract is None:
            raise NotFoundError("Maintenance contract not found.")
        return contract

    def _to_change(self, scope: AccessScope, contract_id: uuid.UUID) -> MaintenanceContract:
        self.require_manager(scope)
        return self.get(scope, contract_id, lock="update")

    def _draft(self, scope: AccessScope, contract_id: uuid.UUID) -> MaintenanceContract:
        contract = self._to_change(scope, contract_id)
        self._not_cancelled(contract)
        if contract.signed_date is not None:
            raise ContractLockedError()
        return contract

    @staticmethod
    def _not_cancelled(contract: MaintenanceContract) -> None:
        if contract.cancelled_at is not None:
            raise ConflictError("A cancelled contract cannot be changed.")

    def count(self, contract: MaintenanceContract) -> int:
        return self.repo.device_counts([contract.id]).get(contract.id, 0)

    # ---- reads --------------------------------------------------------------------------------------------
    def list(self, scope: AccessScope, f: ContractFilters, sort: str, descending: bool, page: int, page_size: int):
        require_company_reader(scope)
        items, total = self.repo.list(scope, f, sort, descending, page, page_size)
        return items, total, self.repo.device_counts(c.id for c in items), self.repo.today()

    def summary(self, scope: AccessScope, f: ContractFilters) -> ContractSummary:
        require_company_reader(scope)
        counts = self.repo.counts(scope, f)
        return ContractSummary(total=sum(counts.values()), by_status={s.value: counts.get(s.value, 0) for s in ContractStatus},
                               value_in_force=self.repo.value_in_force(scope, f) if sees_prices(scope) else None)

    def covered_devices(self, scope: AccessScope, contract_id: uuid.UUID) -> list:
        return [link.device for link in self.repo.links(self.get(scope, contract_id).id, active_only=True)]

    def coverage(self, scope: AccessScope, device_id: uuid.UUID) -> Tuple[List[MaintenanceContract], date]:
        require_company_reader(scope)
        if self.devices.get(scope, device_id) is None:
            raise NotFoundError("Device not found.")
        return self.repo.covering(scope, device_id), self.repo.today()

    def company_devices(self, scope: AccessScope, company_id: uuid.UUID, page: int, page_size: int):
        return self.repo.company_devices(scope, self.companies.get(scope, company_id).id, page, page_size)

    def performance(self, scope: AccessScope, contract_id: uuid.UUID) -> ContractPerformance:
        c = self.get(scope, contract_id)
        today = self.repo.today()
        days, records = self.repo.visits(c.id)
        faults = self.repo.faults(c)
        until = min(today, c.end_date)
        per_year, agreed, expected = c.preventive_visits_per_year, None, None
        if per_year is not None:
            def share(from_, to) -> Decimal:
                return Decimal(per_year) * max((to - from_).days + 1, 0) / 365
            agreed = int(share(c.start_date, c.end_date).to_integral_value(ROUND_HALF_UP))
            expected = min(agreed, int(share(c.start_date, until).to_integral_value(ROUND_FLOOR)))

        def compare(hours: Optional[int], pairs: list) -> TimeAgainstAgreement:
            taken = [(end - start).total_seconds() / 3600 for start, end in pairs if end is not None]
            return TimeAgainstAgreement(
                agreed_hours=hours, measured=len(taken), average_hours=round(sum(taken) / len(taken), 1) if taken else None,
                within=sum(t <= hours for t in taken) if hours is not None and taken else None)
        visited = [f for f in faults if f[1] is not None]
        return ContractPerformance(
            period_from=c.start_date, period_to=max(until, c.start_date), preventive_visits_per_year=per_year,
            visits_agreed_total=agreed, visits_expected_to_date=expected, preventive_visits_done=days, records_total=records,
            faults=len(faults), faults_visited=len(visited),
            response=compare(c.response_time_hours, [(f[0], f[1]) for f in visited]),
            repair=compare(c.repair_time_hours, [(f[0], f[2]) for f in visited]))

    def history(self, scope: AccessScope, contract_id: uuid.UUID) -> List[HistoryEvent]:
        """From the audit log. Rows of one transaction become one event; no values are shown, only what changed."""
        c = self.get(scope, contract_id)
        prices = sees_prices(scope)
        codes = {str(link.id): link.device.device_code for link in self.repo.links(c.id)}
        rows = self.repo.audit_rows(c)
        amended = {log.created_at for log, _ in rows if log.table_name == ContractAmendment.__tablename__}
        events: List[HistoryEvent] = []

        def add(log, who, event: str, **more) -> HistoryEvent:
            for old in events:
                if old.at == log.created_at and old.event == event and event != "document_added":
                    return old
            events.append(HistoryEvent(at=log.created_at, event=event, by=who, **more))
            return events[-1]

        for log, who in rows:
            new, old = log.new_values or {}, log.old_values or {}
            if log.table_name == MaintenanceContract.__tablename__:
                if log.action == AuditAction.INSERT:
                    add(log, who, "created")
                elif new.get("cancelled_at"):
                    add(log, who, "cancelled")
                elif new.get("signed_date"):
                    add(log, who, "signed")
                elif log.created_at not in amended:
                    fields = [k for k in new if prices or k not in COMMERCIAL_FIELDS]
                    if fields:
                        add(log, who, "updated", fields=fields)
            elif log.table_name == ContractDevice.__tablename__:
                left = bool(new.get("removed_at")) and not old.get("removed_at")
                add(log, who, "devices_removed" if left else "devices_added").devices.append(codes.get(str(log.record_id), "?"))
            elif log.table_name == ContractAmendment.__tablename__ and log.action == AuditAction.INSERT:
                add(log, who, "amended", amendment_number=new.get("number"))
            elif log.action == AuditAction.INSERT and prices:
                add(log, who, "document_added", document=new.get("file_name"))
        return sorted(events, key=lambda e: e.at)

    def missing(self, contract: MaintenanceContract) -> List[str]:
        return missing_data(contract, self.count(contract))

    # ---- writes: the draft ----------------------------------------------------------------------------------
    @staticmethod
    def _check_period(start: date, end: date) -> None:
        if end < start:
            raise BadRequestError("The contract cannot end before it starts.")

    def create(self, scope: AccessScope, data: ContractCreate) -> MaintenanceContract:
        self.require_manager(scope)
        hospital = self.db.scalar(select(Hospital).where(Hospital.id == data.hospital_id,
                                                         Hospital.organization_id == scope.organization_id))
        if hospital is None or (scope.device_hospital_id is not None and hospital.id != scope.device_hospital_id):
            raise BadRequestError("Hospital does not exist in your organization.")
        if not hospital.is_active:
            raise BadRequestError("Hospital is inactive; contracts cannot be added to it.")
        self._check_period(data.start_date, data.end_date)
        self.active_company(scope, data.company_id)
        contract = self.repo.add(MaintenanceContract(organization_id=scope.organization_id, created_by=scope.user_id,
                                                     **data.model_dump(exclude={"device_ids"})))
        self.audit.inserted(scope.user_id, contract)
        self._add_devices(scope, contract, data.device_ids)
        self.db.commit()
        logger.info("Contract created id=%s hospital=%s devices=%s", contract.id, hospital.id, len(data.device_ids))
        return self.get(scope, contract.id)

    def _apply(self, scope: AccessScope, contract: MaintenanceContract, changes: dict) -> None:
        before = snapshot(contract)
        for key, value in changes.items():
            setattr(contract, key, value)
        self.db.flush()
        self.audit.updated(scope.user_id, contract, before)

    def update(self, scope: AccessScope, contract_id: uuid.UUID, data: ContractUpdate) -> MaintenanceContract:
        contract = self._to_change(scope, contract_id)
        self._not_cancelled(contract)
        changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if getattr(contract, k) != v}
        if contract.signed_date is not None and set(changes) - {"notes"}:
            raise ContractLockedError()
        if "company_id" in changes:
            self.active_company(scope, changes["company_id"])
        self._check_period(changes.get("start_date", contract.start_date), changes.get("end_date", contract.end_date))
        if changes:
            self._apply(scope, contract, changes)
            self.db.commit()
        else:
            self.db.rollback()
        return self.get(scope, contract_id)

    def _add_devices(self, scope: AccessScope, contract: MaintenanceContract, device_ids: Iterable[uuid.UUID]) -> list:
        known = {link.device_id: link for link in self.repo.links(contract.id)}
        added = []
        for device_id in dict.fromkeys(device_ids):
            device = self.devices.get(scope, device_id)
            if device is None:
                raise BadRequestError("One of the devices does not exist.", details=[{"device_id": str(device_id)}])
            if device.hospital_id != contract.hospital_id:
                raise BadRequestError("A contract covers only devices of its own hospital.",
                                      details=[{"device_id": str(device_id), "device_code": device.device_code}])
            if device.is_archived:
                raise BadRequestError("Archived devices cannot be added to a contract.",
                                      details=[{"device_id": str(device_id), "device_code": device.device_code}])
            link = known.get(device_id)
            if link is not None and link.removed_at is None:
                continue  # already covered
            if link is None:
                link = self.repo.add(ContractDevice(organization_id=contract.organization_id, contract_id=contract.id,
                                                    device_id=device_id, hospital_id=contract.hospital_id))
                self.audit.inserted(scope.user_id, link)
            else:
                before = snapshot(link)
                link.removed_at = None
                self.db.flush()
                self.audit.updated(scope.user_id, link, before)
            added.append(device)
        return added

    def _remove_devices(self, scope: AccessScope, contract: MaintenanceContract, device_ids: Iterable[uuid.UUID]) -> list:
        covered = {link.device_id: link for link in self.repo.links(contract.id, active_only=True)}
        removed = []
        for device_id in dict.fromkeys(device_ids):
            link = covered.get(device_id)
            if link is None:
                raise NotFoundError("This contract does not cover that device.")
            before = snapshot(link)
            link.removed_at = func.now()
            self.db.flush()
            self.db.refresh(link)
            self.audit.updated(scope.user_id, link, before)
            removed.append(link.device)
        return removed

    def add_devices(self, scope: AccessScope, contract_id: uuid.UUID, device_ids: List[uuid.UUID]) -> MaintenanceContract:
        self._add_devices(scope, self._draft(scope, contract_id), device_ids)
        self.db.commit()
        return self.get(scope, contract_id)

    def remove_device(self, scope: AccessScope, contract_id: uuid.UUID, device_id: uuid.UUID) -> MaintenanceContract:
        self._remove_devices(scope, self._draft(scope, contract_id), [device_id])
        self.db.commit()
        return self.get(scope, contract_id)

    # ---- clauses ----------------------------------------------------------------------------------------------
    def clauses(self, contract: MaintenanceContract) -> Tuple[dict, str]:
        if contract.protocol_clauses:
            return contract.protocol_clauses, "contract"
        return self.template(contract.organization_id)

    def template(self, organization_id: uuid.UUID) -> Tuple[dict, str]:
        row = self.repo.template(organization_id)
        return (row.clauses, "organization") if row is not None else (DEFAULT_CLAUSES, "default")

    def set_template(self, scope: AccessScope, clauses: ClauseSet) -> None:
        if not scope.is_admin:
            raise ForbiddenError("Only administrators can change the organization's protocol clauses.")
        row = self.repo.template(scope.organization_id, for_update=True)
        if row is None:
            row = self.repo.add(ContractProtocolTemplate(organization_id=scope.organization_id, updated_by=scope.user_id,
                                                         clauses=clauses.model_dump()))
            self.audit.inserted(scope.user_id, row)
        else:
            before = snapshot(row)
            row.clauses, row.updated_by = clauses.model_dump(), scope.user_id
            self.db.flush()
            self.audit.updated(scope.user_id, row, before)
        self.db.commit()

    def set_clauses(self, scope: AccessScope, contract_id: uuid.UUID, clauses: Optional[ClauseSet]) -> MaintenanceContract:
        """None = back to the organization's template."""
        contract = self._draft(scope, contract_id)
        self._apply(scope, contract, {"protocol_clauses": clauses.model_dump() if clauses else None})
        self.db.commit()
        return self.get(scope, contract_id)

    # ---- printed documents ---------------------------------------------------------------------------------------
    def _brands(self, contract: MaintenanceContract, language: str) -> Tuple[Brand, Brand]:
        """The hospital (its own logo, else the organization's) and the company."""
        logos = LogoService(self.db)
        organization = self.db.get(Organization, contract.organization_id)
        return (Brand(contract.hospital.name, logos.content(contract.hospital) or logos.content(organization)),
                Brand(company_name(contract, language), logos.content(contract.company)))

    def _protocol(self, contract: MaintenanceContract, language: str) -> bytes:
        devices = [link.device for link in self.repo.links(contract.id, active_only=True)]
        return protocol_pdf(contract, devices, self.clauses(contract)[0], language, *self._brands(contract, language),
                            missing_data(contract, len(devices)))

    def protocol_file(self, scope: AccessScope, contract_id: uuid.UUID, language: Optional[str]) -> Tuple[bytes, str]:
        """(PDF, file name): the stored final version of a signed contract, or a draft drawn now with its mark."""
        self.require_manager(scope)
        contract = self.get(scope, contract_id)
        if contract.signed_date is not None:
            final = next((d for d in self.repo.documents(contract.id) if d.document_kind == "final_protocol"), None)
            if final is None:
                raise NotFoundError("The final protocol of this contract is not stored.")
            stored = AttachmentService(self.db).download(scope, final.id)
            return stored.content, stored.file_name
        return self._protocol(contract, language or contract.protocol_language), self._file_name(protocol_number(contract) + "-draft")

    @staticmethod
    def _file_name(number: str) -> str:
        return re.sub(r"[^A-Za-z0-9._-]+", "-", number).strip("-") + ".pdf"

    # ---- signing, amendments, cancelling -------------------------------------------------------------------------
    def _check_signed_date(self, signed: date) -> None:
        if signed > self.repo.today():
            raise BadRequestError("The signing date cannot be in the future.")

    def sign(self, scope: AccessScope, contract_id: uuid.UUID, data: ContractSign) -> MaintenanceContract:
        contract = self._draft(scope, contract_id)
        self._check_signed_date(data.signed_date)
        missing = self.missing(contract)
        if missing:
            raise ContractIncompleteError(details=missing_items(missing))
        self._apply(scope, contract, {**data.model_dump(), "protocol_clauses": self.clauses(contract)[0]})
        AttachmentService(self.db).store_contract_pdf(
            scope, contract, "final_protocol", self._file_name(protocol_number(contract)),
            self._protocol(contract, contract.protocol_language))  # commits
        logger.info("Contract signed id=%s", contract_id)
        return self.get(scope, contract_id)

    def amend(self, scope: AccessScope, contract_id: uuid.UUID, data: AmendmentCreate) -> ContractAmendment:
        contract = self._to_change(scope, contract_id)
        self._not_cancelled(contract)
        if contract.signed_date is None:
            raise ConflictError("The contract is still a draft: change it directly.")
        self._check_signed_date(data.signed_date)
        if data.signed_date < contract.signed_date:
            raise BadRequestError("An amendment cannot be signed before the contract.")
        changes = {k: v for k, v in data.changes.model_dump(exclude_unset=True).items() if getattr(contract, k) != v}
        if "end_date" in changes:
            self._check_period(contract.start_date, changes["end_date"])
        fields = {k: {"from": _json_safe(getattr(contract, k)), "to": _json_safe(v)} for k, v in changes.items()}
        removed = self._remove_devices(scope, contract, data.remove_device_ids)
        added = self._add_devices(scope, contract, data.add_device_ids)
        if not (fields or added or removed):
            raise BadRequestError("The amendment changes nothing.")
        if self.count(contract) == 0:
            raise BadRequestError("A contract must cover at least one device.")

        def names(devices):
            return [{"device_code": d.device_code, "name": d.name} for d in devices]
        amendment = self.repo.add(ContractAmendment(
            organization_id=contract.organization_id, contract_id=contract.id, created_by=scope.user_id,
            number=len(self.repo.amendments(contract.id)) + 1, description=data.description,
            changes={"fields": fields, "devices_added": names(added), "devices_removed": names(removed)},
            **{k: getattr(data, k) for k in ("signed_date", "first_party_name", "first_party_title", "second_party_name",
                                             "second_party_title")}))
        self.audit.inserted(scope.user_id, amendment)
        if changes:
            self._apply(scope, contract, changes)
        language = contract.protocol_language
        AttachmentService(self.db).store_contract_pdf(
            scope, contract, "amendment", self._file_name(f"{protocol_number(contract)}-A{amendment.number}"),
            amendment_pdf(contract, amendment, language, *self._brands(contract, language)), amendment.id)  # commits
        logger.info("Contract amended id=%s number=%s", contract_id, amendment.number)
        return amendment

    def cancel(self, scope: AccessScope, contract_id: uuid.UUID, reason: str) -> MaintenanceContract:
        contract = self._to_change(scope, contract_id)
        self._not_cancelled(contract)
        if contract_status(contract, self.repo.today()) is ContractStatus.EXPIRED:
            raise ConflictError("The contract has already ended.")
        before = snapshot(contract)
        contract.cancelled_at, contract.cancel_reason = func.now(), reason
        self.db.flush()
        self.db.refresh(contract)
        self.audit.updated(scope.user_id, contract, before)
        self.db.commit()
        logger.info("Contract cancelled id=%s", contract_id)
        return self.get(scope, contract_id)

    # ---- visits (called by MaintenanceService) ----------------------------------------------------------------------
    def contract_for_visit(self, scope: AccessScope, contract_id: uuid.UUID, device_id: uuid.UUID) -> MaintenanceContract:
        """The contract of a new visit, locked against a change at the same moment."""
        contract = self.repo.get(scope, contract_id, lock="share")
        if contract is None:
            raise BadRequestError("The maintenance contract does not exist.")
        if contract.cancelled_at is not None or contract.signed_date is None:
            raise ConflictError("Visits are recorded only on signed contracts that were not cancelled.")
        if not self.repo.covers(contract.id, device_id):
            raise ConflictError("The contract does not cover this device.")
        return contract

    def active_company(self, scope: AccessScope, company_id: uuid.UUID) -> uuid.UUID:
        try:
            company = self.companies.get(scope, company_id)
        except NotFoundError:
            raise BadRequestError("The maintenance company does not exist in your organization.") from None
        if not company.is_active:
            raise BadRequestError("The maintenance company is archived.")
        return company.id

    @staticmethod
    def check_visit_date(contract: MaintenanceContract, day: date) -> None:
        if not contract.start_date <= day <= contract.end_date:
            raise ConflictError("The visit date is outside the contract period.")


