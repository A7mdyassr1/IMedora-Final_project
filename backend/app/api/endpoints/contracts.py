"""Maintenance contracts. Technicians read without prices; department users have no access. A signed contract
changes only through amendments; nothing is deleted. Rules: app/services/contract_service.py."""
import uuid
from datetime import date
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Pagination, pagination_params
from app.core.access import AccessScope, scope_for
from app.core.config import get_settings
from app.core.contract_status import ContractStatus, contract_status
from app.core.database import get_db
from app.core.enums import ContractType
from app.models.contract import MaintenanceContract
from app.models.user import User
from app.repositories.contract_repository import ContractFilters
from app.schemas.common import Page
from app.schemas.contract import (
    AmendmentCreate, AmendmentResponse, ClauseSet, ClausesResponse, CompanyContact, ContractCancel, ContractCreate,
    ContractDocument, ContractPerformance, ContractResponse, ContractSign, ContractSummary, ContractUpdate,
    CoveredDevice, DeviceCoverage, DeviceIds, HistoryEvent, ProtocolState,
)
from app.services.attachment_service import AttachmentService
from app.services.contract_service import ContractService, missing_items
from app.services.protocol_clauses import DEFAULT_CLAUSES, PLACEHOLDERS

router = APIRouter(prefix="/maintenance-contracts", tags=["maintenance contracts"])
device_router = APIRouter(tags=["maintenance contracts"])
template_router = APIRouter(prefix="/protocol-template", tags=["maintenance contracts"])


def contract_filters(
    search: Optional[str] = Query(None, max_length=100, description="Number, title or company"),
    hospital_id: Optional[uuid.UUID] = None, company_id: Optional[uuid.UUID] = None,
    contract_type: Optional[ContractType] = None, status: Optional[List[ContractStatus]] = Query(None),
    device_id: Optional[uuid.UUID] = Query(None, description="Contracts that cover this device"),
    ends_from: Optional[date] = None, ends_to: Optional[date] = None,
) -> ContractFilters:
    return ContractFilters(search, hospital_id, company_id, contract_type, [s.value for s in status or []] or None,
                           device_id, ends_from, ends_to)


def _one(service: ContractService, contract: MaintenanceContract, scope: AccessScope) -> ContractResponse:
    return ContractResponse.build(contract, scope, service.repo.today(), service.count(contract))


@router.get("", response_model=Page[ContractResponse], summary="List maintenance contracts")
def list_contracts(p: Pagination = Depends(pagination_params), f: ContractFilters = Depends(contract_filters),
                   sort: Literal["end_date", "start_date", "contract_number", "created_at"] = "end_date",
                   order: Literal["asc", "desc"] = "asc", user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    items, total, counts, today = ContractService(db).list(scope, f, sort, order == "desc", p.page, p.page_size)
    return Page[ContractResponse](items=[ContractResponse.build(c, scope, today, counts.get(c.id, 0)) for c in items],
                                  total=total, page=p.page, page_size=p.page_size)


@router.get("/summary", response_model=ContractSummary, summary="Number of contracts by status, and the value in force")
def contracts_summary(f: ContractFilters = Depends(contract_filters), user: User = CurrentUser, db: Session = Depends(get_db)):
    return ContractService(db).summary(scope_for(user), f)


@router.post("", response_model=ContractResponse, status_code=201, summary="Create a contract (as a draft)")
def create_contract(body: ContractCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.create(scope, body), scope)


@router.get("/{contract_id}", response_model=ContractResponse, summary="Get a contract")
def get_contract(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.get(scope, contract_id), scope)


@router.patch("/{contract_id}", response_model=ContractResponse, summary="Change a draft (after signing: only the notes)")
def update_contract(contract_id: uuid.UUID, body: ContractUpdate, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.update(scope, contract_id, body), scope)


@router.post("/{contract_id}/sign", response_model=ContractResponse, summary="Sign a draft: it becomes a contract",
             description="409 `contract_incomplete` lists the data that is still missing.")
def sign_contract(contract_id: uuid.UUID, body: ContractSign, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.sign(scope, contract_id, body), scope)


@router.post("/{contract_id}/cancel", response_model=ContractResponse, summary="Cancel a contract (needs a reason)")
def cancel_contract(contract_id: uuid.UUID, body: ContractCancel, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.cancel(scope, contract_id, body.reason), scope)


# ---- devices ------------------------------------------------------------------------------------------
@router.get("/{contract_id}/devices", response_model=List[CoveredDevice], summary="Devices the contract covers")
def contract_devices(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return [CoveredDevice.build(d) for d in ContractService(db).covered_devices(scope_for(user), contract_id)]


@router.post("/{contract_id}/devices", response_model=ContractResponse, summary="Add devices to a draft")
def add_devices(contract_id: uuid.UUID, body: DeviceIds, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.add_devices(scope, contract_id, body.device_ids), scope)


@router.delete("/{contract_id}/devices/{device_id}", response_model=ContractResponse, summary="Take a device out of a draft")
def remove_device(contract_id: uuid.UUID, device_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return _one(service, service.remove_device(scope, contract_id, device_id), scope)


@device_router.get("/devices/{device_id}/contracts", response_model=List[DeviceCoverage],
                   summary="Contracts in force that cover a device (staff; no prices)")
def device_contracts(device_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    items, today = ContractService(db).coverage(scope_for(user), device_id)
    same = ("contract_number", "title", "contract_type", "start_date", "end_date", "response_time_hours",
            "repair_time_hours", "parts_included")
    return [DeviceCoverage(**{k: getattr(c, k) for k in same}, contract_id=c.id, status=contract_status(c, today),
                           days_remaining=(c.end_date - today).days, company=CompanyContact.model_validate(c.company))
            for c in items]


@device_router.get("/maintenance-companies/{company_id}/devices", response_model=Page[CoveredDevice],
                   summary="Devices the company covers today")
def company_devices(company_id: uuid.UUID, p: Pagination = Depends(pagination_params), user: User = CurrentUser,
                    db: Session = Depends(get_db)):
    items, total = ContractService(db).company_devices(scope_for(user), company_id, p.page, p.page_size)
    return Page[CoveredDevice](items=[CoveredDevice.build(d) for d in items], total=total, page=p.page, page_size=p.page_size)


# ---- performance, history, amendments -------------------------------------------------------------------
@router.get("/{contract_id}/performance", response_model=ContractPerformance, summary="Visits and times against the agreement",
            description="A preventive visit is a day with preventive work recorded under the contract. Response: request "
                        "created -> first work of the company on it. Repair: request created -> resolved.")
def contract_performance(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return ContractService(db).performance(scope_for(user), contract_id)


@router.get("/{contract_id}/history", response_model=List[HistoryEvent], summary="What happened to the contract")
def contract_history(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return ContractService(db).history(scope_for(user), contract_id)


@router.get("/{contract_id}/amendments", response_model=List[AmendmentResponse], summary="Amendments of the contract")
def list_amendments(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    return [AmendmentResponse.build(a, scope) for a in service.repo.amendments(service.get(scope, contract_id).id)]


@router.post("/{contract_id}/amendments", response_model=AmendmentResponse, status_code=201,
             summary="Change a signed contract by a signed amendment")
def create_amendment(contract_id: uuid.UUID, body: AmendmentCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    return AmendmentResponse.build(ContractService(db).amend(scope, contract_id, body), scope)


# ---- documents ---------------------------------------------------------------------------------------------
def _documents(db: Session, scope: AccessScope, contract: MaintenanceContract) -> List[ContractDocument]:
    repo = ContractService(db).repo
    numbers = {a.id: a.number for a in repo.amendments(contract.id)}
    return [ContractDocument(id=d.id, kind=d.document_kind, amendment_number=numbers.get(d.contract_amendment_id),
                             file_name=d.file_name, mime_type=d.mime_type, file_size_bytes=d.file_size_bytes,
                             uploaded_by=d.uploader.full_name, created_at=d.created_at) for d in repo.documents(contract.id)]


@router.get("/{contract_id}/documents", response_model=List[ContractDocument], summary="Documents (engineers, administrators)",
            description="Download with GET /attachments/{id}. Contract documents contain prices: technicians get 403.")
def list_documents(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    service.require_manager(scope)
    return _documents(db, scope, service.get(scope, contract_id))


@router.post("/{contract_id}/attachments", response_model=List[ContractDocument], status_code=201,
             summary="Add the scanned signed copy or another document",
             description="Multipart: `file` (PDF, JPEG or PNG, at most MAX_UPLOAD_MB) and `kind`. Contract documents are "
                         "never deleted. A signed copy needs a signed contract.")
def upload_document(contract_id: uuid.UUID, file: UploadFile = File(...), kind: Literal["signed_scan", "other"] = Form("signed_scan"),
                    user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    service.require_manager(scope)
    data = file.file.read(get_settings().max_upload_bytes + 1)
    AttachmentService(db).upload_contract_document(scope, contract_id, kind, file.filename, data)
    return _documents(db, scope, service.get(scope, contract_id))


# ---- clauses of the protocol ----------------------------------------------------------------------------------
@router.get("/{contract_id}/protocol", response_model=ProtocolState, summary="Is the protocol ready to be signed?")
def protocol_state(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    service.require_manager(scope)
    missing = service.missing(service.get(scope, contract_id))
    return ProtocolState(ready=not missing, missing=missing_items(missing))


@router.get("/{contract_id}/protocol.pdf", response_class=Response, summary="The protocol as a PDF",
            description="A draft is drawn now, in `language`, with the mark \"مسودة\" and the list of missing data. A signed "
                        "contract always gives its stored final version.",
            responses={200: {"content": {"application/pdf": {}}}})
def protocol_document(contract_id: uuid.UUID, language: Optional[Literal["ar", "en"]] = None, user: User = CurrentUser,
                      db: Session = Depends(get_db)):
    content, name = ContractService(db).protocol_file(scope_for(user), contract_id, language)
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/{contract_id}/clauses", response_model=ClausesResponse, summary="Clauses of this contract's protocol")
def get_clauses(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    service.require_manager(scope)
    contract = service.get(scope, contract_id)
    clauses, source = service.clauses(contract)
    return ClausesResponse(clauses=clauses, source=source, placeholders=list(PLACEHOLDERS),
                           editable=contract.signed_date is None and contract.cancelled_at is None)


@router.put("/{contract_id}/clauses", response_model=ClausesResponse, summary="Change the clauses of a draft")
def set_clauses(contract_id: uuid.UUID, body: ClauseSet, user: User = CurrentUser, db: Session = Depends(get_db)):
    ContractService(db).set_clauses(scope_for(user), contract_id, body)
    return get_clauses(contract_id, user, db)


@router.delete("/{contract_id}/clauses", response_model=ClausesResponse, summary="Back to the organization's clauses (draft)")
def reset_clauses(contract_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    ContractService(db).set_clauses(scope_for(user), contract_id, None)
    return get_clauses(contract_id, user, db)


@template_router.get("", response_model=ClausesResponse, summary="The organization's protocol clauses")
def get_template(user: User = CurrentUser, db: Session = Depends(get_db)):
    scope, service = scope_for(user), ContractService(db)
    service.require_manager(scope)
    clauses, source = service.template(scope.organization_id)
    return ClausesResponse(clauses=clauses, source=source, placeholders=list(PLACEHOLDERS), editable=scope.is_admin)


@template_router.get("/default", response_model=ClausesResponse, summary="The built-in clauses")
def get_default_template(user: User = CurrentUser):
    ContractService.require_manager(scope_for(user))
    return ClausesResponse(clauses=DEFAULT_CLAUSES, source="default", placeholders=list(PLACEHOLDERS), editable=False)


@template_router.put("", response_model=ClausesResponse, summary="Change the organization's clauses (administrators)",
                     description="Used by drafts without their own clauses and by new contracts. Signed contracts keep theirs.")
def set_template(body: ClauseSet, user: User = CurrentUser, db: Session = Depends(get_db)):
    ContractService(db).set_template(scope_for(user), body)
    return get_template(user, db)
