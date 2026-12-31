"""Attachment downloads (B5 CP4, Decision 5) and deletion (B5 follow-up): files are private and leave
the server only here, after authentication and the same visibility check as their ticket / device /
record. B13: documents (PDF, JPEG, PNG) on devices and maintenance records."""
import uuid
from typing import List
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser
from app.core.access import scope_for
from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User
from app.schemas.ticket import AttachmentResponse
from app.services.attachment_service import MAX_PER_DOCUMENT_PARENT, AttachmentService

router = APIRouter(tags=["attachments"])


@router.get(
    "/attachments/{attachment_id}", summary="Download an attachment",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}, "application/pdf": {}}}},
    description="404 when the attachment is not visible to the caller, or when its file is not stored by IMedora. "
                "Images are shown inline; documents are always downloaded (`Content-Disposition: attachment`).",
)
def download_attachment(attachment_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    f = AttachmentService(db).download(scope_for(user), attachment_id)
    disposition = "inline" if f.mime_type in ("image/jpeg", "image/png") else "attachment"
    return Response(content=f.content, media_type=f.mime_type, headers={
        "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(f.file_name)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    })


@router.delete(
    "/attachments/{attachment_id}", status_code=204, summary="Delete a ticket photo or a document",
    description=(
        "Ticket photos: engineers of the ticket's hospital and administrators: any photo of the ticket; the "
        "reporter and active assignees: only the photos they added. Not on closed, cancelled or deleted tickets "
        "(409) nor in inactive hospitals (400), except for administrators. Device and maintenance-record "
        "documents (B13): administrators; engineers of the hospital; the person who did the work, for the "
        "record documents they added; not on archived devices nor in inactive hospitals (400) except for "
        "administrators. Removes the record and the stored file, is audited, and frees its slot in the limit. "
        "404 when the attachment is not visible to the caller."
    ),
)
def delete_attachment(attachment_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    AttachmentService(db).delete(scope_for(user), attachment_id)
    return Response(status_code=204)


# ---- device and maintenance-record documents (B13; Master Prompt §23) --------------------------------------
_UPLOAD = (f"Multipart field `file`: a PDF (complete, unencrypted, no scripts or embedded files) or a JPEG / PNG image "
           f"(metadata removed). At most MAX_UPLOAD_MB (413 `file_too_large`); other types 415 `unsupported_file`; "
           f"at most {MAX_PER_DOCUMENT_PARENT} per parent (409 `attachment_limit_reached`); not on archived devices "
           f"nor in inactive hospitals (400).")


def _read(file: UploadFile) -> bytes:
    return file.file.read(get_settings().max_upload_bytes + 1)  # never more than the limit + 1 byte in memory


@router.post("/devices/{device_id}/attachments", response_model=AttachmentResponse, status_code=201,
             summary="Add a document to a device (manual, certificate, ...)",
             description="Administrators and biomedical engineers of the device's hospital. " + _UPLOAD)
def upload_device_document(device_id: uuid.UUID, file: UploadFile = File(...), user: User = CurrentUser,
                           db: Session = Depends(get_db)):
    scope = scope_for(user)
    return AttachmentResponse.build(AttachmentService(db).upload_device_document(scope, device_id, file.filename,
                                                                                 _read(file)), scope)


@router.get("/devices/{device_id}/attachments", response_model=List[AttachmentResponse],
            summary="Documents of a device (oldest first)", description="Everyone who can see the device.")
def list_device_documents(device_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    return [AttachmentResponse.build(a, scope) for a in AttachmentService(db).for_device(scope, device_id)]


@router.post("/maintenance-records/{record_id}/attachments", response_model=AttachmentResponse, status_code=201,
             summary="Add a document to a maintenance record (service report, ...)",
             description="Administrators, the hospital's biomedical engineers and the person who did the work. " + _UPLOAD)
def upload_record_document(record_id: uuid.UUID, file: UploadFile = File(...), user: User = CurrentUser,
                           db: Session = Depends(get_db)):
    scope = scope_for(user)
    return AttachmentResponse.build(AttachmentService(db).upload_record_document(scope, record_id, file.filename,
                                                                                 _read(file)), scope)


@router.get("/maintenance-records/{record_id}/attachments", response_model=List[AttachmentResponse],
            summary="Documents of a maintenance record (oldest first)", description="Staff who can see the record.")
def list_record_documents(record_id: uuid.UUID, user: User = CurrentUser, db: Session = Depends(get_db)):
    scope = scope_for(user)
    return [AttachmentResponse.build(a, scope) for a in AttachmentService(db).for_record(scope, record_id)]
