"""Data import (B12, Master Prompt §36): Upload -> Validate -> Show errors -> Preview -> Confirm ->
Transactional import. Rules: app/services/imports/ (service.py and one module per import type)."""
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CanManageAssets, CurrentUser, Pagination, pagination_params
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.schemas.common import Page
from app.schemas.imports import ImportPreviewResponse, ImportResultResponse, ImportRow, RowAction
from app.services.imports import ImportKind
from app.services.imports.service import MAX_LISTED_ERRORS, ImportService
from app.services.imports.templates import XLSX_MEDIA_TYPE, template

router = APIRouter(prefix="/imports", tags=["imports"])

WHO = ("Administrators and biomedical engineers (engineers: their own hospital only); the structure import "
       "(departments, locations) is for administrators only, like the structure API.")


@router.get(
    "/templates/{kind}", response_class=Response, summary="Download an import template",
    responses={200: {"content": {XLSX_MEDIA_TYPE: {}, "text/csv": {}}}},
    description="The columns of the import type, ready to fill in: `.xlsx` (default; with a sheet that explains "
                "every column) or `csv`. " + WHO,
)
def download_template(kind: ImportKind, format: Literal["xlsx", "csv"] = "xlsx", user: User = CanManageAssets):
    content, media_type, file_name = template(kind, format)
    return Response(content=content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{file_name}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post(
    "/{kind}/preview", response_model=ImportPreviewResponse, status_code=201,
    summary="Upload a file: validate it and preview the import (nothing is written)",
    description=(
        "Multipart field `file`: an Excel workbook (.xlsx, first sheet) or a CSV file (UTF-8; comma, semicolon or "
        "tab). Row 1 holds the column names of the template; unknown or missing required columns are refused (422 "
        "`invalid_file`). Every row is validated against the database and gets an action: `create`, `update`, "
        "`unchanged` or `error`. The preview is kept on the server for the uploader only and expires; uploading "
        "again replaces your previous preview of the same type. 413 `file_too_large`, 415 `unsupported_file`. " + WHO
    ),
)
def preview_import(kind: ImportKind, file: UploadFile = File(...), user: User = CurrentUser,
                   db: Session = Depends(get_db)):
    data = file.file.read(get_settings().import_max_bytes + 1)  # never more than the limit + 1 byte in memory
    doc = ImportService(db).preview(user, kind, file.filename, data)
    return ImportPreviewResponse.from_doc(doc, MAX_LISTED_ERRORS)


@router.get("/{import_id}", response_model=ImportPreviewResponse, summary="An import preview (summary and errors)",
            description="Only the uploader sees a preview; anyone else gets 404, as for an expired one.")
def get_import(import_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return ImportPreviewResponse.from_doc(ImportService(db).get(user, import_id), MAX_LISTED_ERRORS)


@router.get("/{import_id}/rows", response_model=Page[ImportRow], summary="The rows of an import preview",
            description="Every row with its action, changes (old and new values) and errors, in file order. "
                        "Filter with `action`, e.g. `action=error` for the rows to correct.")
def list_import_rows(import_id: uuid.UUID, action: Optional[RowAction] = Query(None),
                     p: Pagination = Depends(pagination_params), user: User = CurrentUser,
                     db: Session = Depends(get_db)):
    items, total = ImportService(db).rows(user, import_id, action, p.page, p.page_size)
    return Page[ImportRow](items=items, total=total, page=p.page, page_size=p.page_size)


@router.post(
    "/{import_id}/confirm", response_model=ImportResultResponse, summary="Confirm an import (all rows or none)",
    description=(
        "Imports every row of the preview in ONE transaction, with an audit row for every insert and update (old "
        "and new values of the changed fields). 409 `import_has_errors` while any row has an error. The rows are "
        "validated again first: if the data changed since the preview so that the result would differ, nothing "
        "is imported and the answer is 409 `import_preview_outdated` (preview the file again). " + WHO
    ),
)
def confirm_import(import_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    return ImportService(db).confirm(user, import_id)


@router.delete("/{import_id}", status_code=204, summary="Discard an import preview")
def discard_import(import_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    ImportService(db).discard(user, import_id)
    return Response(status_code=204)
