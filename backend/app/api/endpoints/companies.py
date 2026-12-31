"""Maintenance companies. Staff read; engineers and administrators manage; administrators archive."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, Pagination, pagination_params
from app.api.logos import LOGO_RESPONSES, LOGO_UPLOAD_NOTE, logo_response, read_logo
from app.core.access import scope_for
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import Page
from app.schemas.company import CompanyCreate, CompanyResponse, CompanyUpdate
from app.services.company_service import CompanyService, require_company_manager
from app.services.logo_service import LogoService

router = APIRouter(prefix="/maintenance-companies", tags=["maintenance contracts"])


@router.get("", response_model=Page[CompanyResponse], summary="List maintenance companies")
def list_companies(p: Pagination = Depends(pagination_params), search: Optional[str] = Query(None, max_length=100),
                   is_active: Optional[bool] = Query(None, description="true = active, false = archived, omitted = all"),
                   user: User = CurrentUser, db: Session = Depends(get_db)):
    items, total = CompanyService(db).list(scope_for(user), search, is_active, p.page, p.page_size)
    return Page[CompanyResponse](items=[CompanyResponse.model_validate(c) for c in items], total=total, page=p.page,
                                 page_size=p.page_size)


@router.post("", response_model=CompanyResponse, status_code=201, summary="Add a maintenance company")
def create_company(body: CompanyCreate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return CompanyService(db).create(scope_for(user), body)


@router.get("/{company_id}", response_model=CompanyResponse, summary="Get a maintenance company")
def get_company(company_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return CompanyService(db).get(scope_for(user), company_id)


@router.patch("/{company_id}", response_model=CompanyResponse, summary="Change, archive or restore a maintenance company")
def update_company(company_id: uuid.UUID, body: CompanyUpdate, user: User = CurrentUser, db: Session = Depends(get_db)):
    return CompanyService(db).update(scope_for(user), company_id, body)


@router.get("/{company_id}/logo", summary="The company's logo", response_class=Response, responses=LOGO_RESPONSES)
def get_logo(company_id: uuid.UUID, request: Request, user: User = CurrentUser, db: Session = Depends(get_db)):
    return logo_response(request, LogoService(db).read(CompanyService(db).get(scope_for(user), company_id)))


@router.post("/{company_id}/logo", response_model=CompanyResponse, summary="Set the company's logo",
             description=LOGO_UPLOAD_NOTE)
def upload_logo(company_id: uuid.UUID, file: UploadFile = File(...), user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    require_company_manager(scope)
    return LogoService(db).upload(user, CompanyService(db).get(scope, company_id), read_logo(file))


@router.delete("/{company_id}/logo", response_model=CompanyResponse, summary="Remove the company's logo")
def delete_logo(company_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    require_company_manager(scope)
    return LogoService(db).remove(user, CompanyService(db).get(scope, company_id))
