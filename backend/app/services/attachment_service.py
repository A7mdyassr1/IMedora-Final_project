"""Ticket photo attachments (B5 CP4, approved Decision 5).

Upload (POST /tickets/{id}/attachments):
- Who: the ticket's reporter, its active assignees, engineers of its hospital and admins - the
  people working on the problem. Anyone else who can see the ticket gets 403; a ticket outside the
  caller's scope is 404 (as every ticket read); a department user who has lost their department
  gets 403 department_required (no problem reporting without a department).
- When: not on deleted, closed or cancelled tickets (409); not in an inactive hospital (400).
- What: JPEG / PNG only, checked from the CONTENT; size limit MAX_UPLOAD_MB (413, refused before the
  body is read when Content-Length shows it: app/middleware/upload_limit.py); metadata such as
  GPS / EXIF is removed by re-encoding (app/utils/images.py). The original name is kept only as
  `file_name` (cleaned); the stored file gets a random key.
- At most MAX_PER_TICKET attachments per ticket, counted with the TICKET ROW LOCKED, so parallel
  uploads cannot exceed it (409 attachment_limit_reached).
- Consistency: the file is written first, then the row and its audit row are committed; if anything
  fails after the file was written, the file is deleted again. No row ever points at a missing file
  written by this code, and no file is left without a row.

Documents on devices and maintenance records (B13; Master Prompt §23: manuals, service reports,
calibration certificates):
- Upload: POST /devices/{id}/attachments - administrators and the engineers of the device's hospital;
  POST /maintenance-records/{id}/attachments - administrators, the hospital's engineers and the person
  who did the work (performed_by). Anyone else who can see the parent gets 403; an invisible parent 404.
- What: PDF (complete, unencrypted, without active content: app/utils/documents.py) or JPEG / PNG
  (cleaned as ticket photos); MAX_UPLOAD_MB; at most MAX_PER_DOCUMENT_PARENT per device / per record,
  counted with the parent row locked. Not on archived devices nor in inactive hospitals (400).
- Reading: GET .../attachments on the parent, and the downloads below, with the parent's visibility
  (device documents: everyone who sees the device, so department users find their manuals; record
  documents: staff who see the record).
- Delete (DELETE /attachments/{id}): administrators always; the hospital's engineers any document of
  their hospital; the performer of a record the documents they added. Same order and file handling as
  for photos.

Download (GET /attachments/{id}): only through the API, after the same visibility check as the
parent (ticket: ticket scope; device: device scope; maintenance record: staff record scope).
Files the backend did not store (pre-B5 rows with an external URL, missing files) are 404 - the
API never redirects to or fetches another address.

Delete (DELETE /attachments/{id}; B5 follow-up, team decision 2026-11-24):
- Ticket photos (below) and, since B13, device and record documents (above). Rows that have no parent
  the API knows are 400.
- Visibility first: an attachment whose ticket the caller cannot see is 404, as for downloads.
- Who: engineers of the ticket's hospital and admins may delete any photo of the ticket; the
  reporter and active assignees only the photos they uploaded themselves (403 otherwise; a
  department user without a department gets 403 department_required, as for uploads).
- When: as for uploads, not on deleted, closed or cancelled tickets (409) nor in inactive
  hospitals (400) - except for ADMINS, who may always remove a photo (e.g. one that should never
  have been uploaded, on a ticket that is already finished).
- The ticket row is locked as for uploads, so the "at most 3" count stays exact: a deleted photo
  frees its slot at once.
- Order: the row and its audit row (old values) are deleted / written and COMMITTED first; the
  file is removed only after that. If the commit fails, nothing changed (row and file remain).
  A file that is already missing, or a row whose file IMedora never stored (external URL), is
  simply removed from the database. If removing the file fails AFTER the commit (disk error), the
  deletion stands - the database is authoritative - and the now unreferenced file is logged at
  ERROR level with its storage key for manual cleanup. It can no longer be downloaded: files are
  served only through their row. This window cannot be closed without a two-phase commit between
  the database and the file system.
"""
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass
from typing import List, Optional

from sqlalchemy.orm import Session

from app.core.access import AccessScope, DeviceAccess
from app.core.config import get_settings
from app.core.exceptions import AppError, BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.roles import Role
from app.core.ticket_workflow import TERMINAL, TicketFacts, is_active_assignee, manages
from app.models.attachment import Attachment
from app.models.contract import MaintenanceContract
from app.models.hospital import Hospital
from app.models.ticket import MaintenanceTicket
from app.repositories.attachment_repository import AttachmentRepository
from app.repositories.contract_repository import ContractRepository
from app.repositories.device_repository import DeviceRepository
from app.repositories.maintenance_repository import MaintenanceRepository
from app.repositories.ticket_repository import TicketRepository
from app.services.audit_service import AuditService
from app.models.device import Device
from app.models.maintenance import MaintenanceRecord
from app.storage import FileNotAvailable, Storage, get_storage
from app.utils.documents import InvalidDocument, check_pdf, is_pdf
from app.utils.images import InvalidImage, sanitize

logger = logging.getLogger(__name__)

MAX_PER_TICKET = 3
MAX_PER_DOCUMENT_PARENT = 20  # per device and per maintenance record (B13)
STAFF_ROLES = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER, Role.TECHNICIAN})
DOCUMENT_MANAGERS = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER})


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"
    default_message = "The file is too large."


class UnsupportedFileError(AppError):
    status_code = 415
    code = "unsupported_file"
    default_message = "Only JPEG and PNG images are accepted."


class AttachmentLimitError(ConflictError):
    code = "attachment_limit_reached"
    default_message = f"A ticket can have at most {MAX_PER_TICKET} attachments."


@dataclass(frozen=True)
class StoredFile:
    content: bytes
    mime_type: str
    file_name: str


def clean_file_name(name: Optional[str], extension: str, default: str = "photo") -> str:
    """The client's file name, for display only: no folders, no control characters, at most 255
    characters, and the extension of the STORED type (the content decides, not the name)."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = "".join(ch for ch in unicodedata.normalize("NFC", base) if unicodedata.category(ch)[0] != "C").strip()
    stem = base.rsplit(".", 1)[0].strip(" .") if "." in base else base.strip(" .")
    stem = stem[: 255 - len(extension)] or default
    return f"{stem}{extension}"


class AttachmentService:
    def __init__(self, db: Session, storage: Optional[Storage] = None):
        self.db = db
        self.repo = AttachmentRepository(db)
        self.tickets = TicketRepository(db)
        self.audit = AuditService(db)
        self.storage = storage or get_storage()

    # ---- permissions --------------------------------------------------------------------------------
    @staticmethod
    def _facts(ticket: MaintenanceTicket) -> TicketFacts:
        return TicketFacts(ticket.hospital_id, ticket.reported_by, ticket.status,
                           frozenset(a.user_id for a in ticket.active_assignments))

    def _check_upload(self, scope: AccessScope, ticket: Optional[MaintenanceTicket]) -> MaintenanceTicket:
        if ticket is None:
            raise NotFoundError("Ticket not found.")
        # A department user without a department cannot report problems (B3.1 condition); adding
        # photos is part of reporting. Reading their own tickets stays possible (Q11).
        if scope.role is Role.DEPARTMENT_USER:
            scope.require_device_access()
        facts = self._facts(ticket)
        if not (ticket.reported_by == scope.user_id or manages(scope, facts) or is_active_assignee(scope, facts)):
            raise ForbiddenError("Only the reporter, the assigned staff, the hospital's engineers and administrators "
                                 "can add photos to this ticket.")
        if ticket.is_deleted:
            raise ConflictError("Deleted tickets cannot be modified.")
        if ticket.status in TERMINAL:
            raise ConflictError("Closed or cancelled tickets cannot receive attachments.")
        if not self.db.get(Hospital, ticket.hospital_id).is_active:
            raise BadRequestError("Hospital is inactive; attachments cannot be added to it.")
        return ticket

    # ---- upload -------------------------------------------------------------------------------------
    def upload(self, scope: AccessScope, ticket_id: uuid.UUID, file_name: Optional[str], data: bytes) -> Attachment:
        limit = get_settings().max_upload_bytes
        # cheap checks first, so nobody can make the server decode images for a ticket they cannot touch
        self._check_upload(scope, self.tickets.get(scope, ticket_id, include_deleted=scope.is_admin))
        if len(data) > limit:
            raise FileTooLargeError(f"The file is larger than {get_settings().max_upload_mb} MB.")
        try:
            image = sanitize(data)
        except InvalidImage as exc:
            raise UnsupportedFileError(str(exc)) from None

        # authoritative checks under the ticket row lock (status / count cannot change meanwhile)
        ticket = self._check_upload(scope, self.tickets.get_for_update(scope, ticket_id, include_deleted=scope.is_admin))
        if self.repo.count_for_ticket(ticket.id) >= MAX_PER_TICKET:
            raise AttachmentLimitError()

        attachment = self._store(scope, image.content, image.mime_type, clean_file_name(file_name, image.extension),
                                 organization_id=ticket.organization_id, hospital_id=ticket.hospital_id,
                                 ticket_id=ticket.id)
        logger.info("Attachment stored id=%s ticket=%s bytes=%s type=%s", attachment.id, ticket.id,
                    len(image.content), image.mime_type)
        return self.repo.get(scope.organization_id, attachment.id)

    def _store(self, scope: AccessScope, content: bytes, mime_type: str, file_name: str, **parent) -> Attachment:
        """Write the file, then its row and audit row, and commit; on any failure remove the file again
        (Decision 5: no file without its row). The caller holds the parent's row lock."""
        key = self.storage.save(content, "." + file_name.rsplit(".", 1)[-1])
        try:
            attachment = self.repo.add(Attachment(uploaded_by=scope.user_id, file_url=f"{self.storage.scheme}:{key}",
                                                  file_name=file_name, mime_type=mime_type,
                                                  file_size_bytes=len(content), **parent))
            self.audit.inserted(scope.user_id, attachment)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            self.storage.delete(key)
            raise
        return attachment

    # ---- device and maintenance-record documents (B13) ---------------------------------------------------
    @staticmethod
    def _document(data: bytes):
        """(content, mime type, extension) of an accepted PDF or image."""
        settings = get_settings()
        if len(data) > settings.max_upload_bytes:
            raise FileTooLargeError(f"The file is larger than {settings.max_upload_mb} MB.")
        try:
            if is_pdf(data):
                doc = check_pdf(data)
                return doc.content, doc.mime_type, doc.extension
            image = sanitize(data)
            return image.content, image.mime_type, image.extension
        except InvalidDocument as exc:
            raise UnsupportedFileError(str(exc)) from None
        except InvalidImage:
            raise UnsupportedFileError("Only PDF documents, JPEG and PNG images are accepted.") from None

    def _device(self, scope: AccessScope, device_id: uuid.UUID, *, lock: bool = False) -> Device:
        devices = DeviceRepository(self.db)
        device = devices.get(scope, device_id) if scope.device_access is not DeviceAccess.NONE else None
        if device is None:
            raise NotFoundError("Device not found.")
        if lock:
            MaintenanceRepository(self.db).lock_device(device.id)
            device = devices.get(scope, device_id)
        return device

    def _record(self, scope: AccessScope, record_id: uuid.UUID, *, lock: bool = False) -> MaintenanceRecord:
        record = (MaintenanceRepository(self.db).get_record(scope, record_id, for_update=lock)
                  if scope.role in STAFF_ROLES else None)
        if record is None:
            raise NotFoundError("Maintenance record not found.")
        return record

    def _writable(self, device: Device, what: str) -> None:
        if device.is_archived:
            raise BadRequestError(f"Archived devices cannot receive {what}.")
        if not device.hospital.is_active:
            raise BadRequestError(f"Hospital is inactive; {what} cannot be added to it.")

    @staticmethod
    def _may_add_to_record(scope: AccessScope, record: MaintenanceRecord) -> None:
        if scope.role not in DOCUMENT_MANAGERS and record.performed_by != scope.user_id:
            raise ForbiddenError("Only the person who did the work, the hospital's engineers and administrators "
                                 "can add documents to this maintenance record.")

    def upload_device_document(self, scope: AccessScope, device_id: uuid.UUID, file_name: Optional[str],
                               data: bytes) -> Attachment:
        if scope.role not in DOCUMENT_MANAGERS:  # role first, no lookup (as B6)
            raise ForbiddenError("Only biomedical engineers and administrators can add device documents.")
        self._writable(self._device(scope, device_id), "documents")
        content, mime, ext = self._document(data)
        device = self._device(scope, device_id, lock=True)  # authoritative, under the device row lock
        self._writable(device, "documents")
        if self.repo.count_for_device(device.id) >= MAX_PER_DOCUMENT_PARENT:
            raise AttachmentLimitError(f"A device can have at most {MAX_PER_DOCUMENT_PARENT} documents.")
        a = self._store(scope, content, mime, clean_file_name(file_name, ext, "document"),
                        organization_id=device.organization_id, hospital_id=device.hospital_id, device_id=device.id)
        logger.info("Device document stored id=%s device=%s bytes=%s type=%s", a.id, device.id, len(content), mime)
        return self.repo.get(scope.organization_id, a.id)

    def upload_record_document(self, scope: AccessScope, record_id: uuid.UUID, file_name: Optional[str],
                               data: bytes) -> Attachment:
        record = self._record(scope, record_id)
        self._may_add_to_record(scope, record)
        self._writable(record.device, "documents")
        content, mime, ext = self._document(data)
        record = self._record(scope, record_id, lock=True)
        self._writable(record.device, "documents")
        if self.repo.count_for_record(record.id) >= MAX_PER_DOCUMENT_PARENT:
            raise AttachmentLimitError(f"A maintenance record can have at most {MAX_PER_DOCUMENT_PARENT} documents.")
        a = self._store(scope, content, mime, clean_file_name(file_name, ext, "document"),
                        organization_id=record.organization_id, hospital_id=record.hospital_id,
                        maintenance_record_id=record.id)
        logger.info("Record document stored id=%s record=%s bytes=%s type=%s", a.id, record.id, len(content), mime)
        return self.repo.get(scope.organization_id, a.id)

    # ---- contract documents ----------------------------------------------------------------------------
    # They contain prices: engineers of the hospital and administrators only. They are never deleted.
    def _contract(self, scope: AccessScope, contract_id: uuid.UUID, *, lock: bool = False) -> MaintenanceContract:
        contract = (ContractRepository(self.db).get(scope, contract_id, "update" if lock else None)
                    if scope.role in DOCUMENT_MANAGERS else None)
        if contract is None:
            raise NotFoundError("Maintenance contract not found.")
        return contract

    def upload_contract_document(self, scope: AccessScope, contract_id: uuid.UUID, kind: str, file_name: Optional[str],
                                 data: bytes) -> Attachment:
        self._contract(scope, contract_id)
        content, mime, ext = self._document(data)
        contract = self._contract(scope, contract_id, lock=True)
        if kind == "signed_scan" and contract.signed_date is None:
            raise ConflictError("The signed copy can be added after the contract is signed.")
        if self.repo.count_uploaded_for_contract(contract.id) >= MAX_PER_DOCUMENT_PARENT:
            raise AttachmentLimitError(f"A contract can have at most {MAX_PER_DOCUMENT_PARENT} added documents.")
        a = self._store(scope, content, mime, clean_file_name(file_name, ext, "document"),
                        organization_id=contract.organization_id, hospital_id=contract.hospital_id,
                        contract_id=contract.id, document_kind=kind)
        logger.info("Contract document stored id=%s contract=%s kind=%s", a.id, contract.id, kind)
        return self.repo.get(scope.organization_id, a.id)

    def store_contract_pdf(self, scope: AccessScope, contract: MaintenanceContract, kind: str, file_name: str, content: bytes,
                           amendment_id: Optional[uuid.UUID] = None) -> Attachment:
        """The final protocol or an amendment, drawn by the server. Commits the caller's transaction with it: the
        signature and its document are stored together or not at all. The caller holds the contract's lock."""
        return self._store(scope, content, "application/pdf", file_name, organization_id=contract.organization_id,
                           hospital_id=contract.hospital_id, contract_id=contract.id, document_kind=kind,
                           contract_amendment_id=amendment_id)

    def for_device(self, scope: AccessScope, device_id: uuid.UUID) -> List[Attachment]:
        return self.repo.for_device(self._device(scope, device_id).id)

    def for_record(self, scope: AccessScope, record_id: uuid.UUID) -> List[Attachment]:
        return self.repo.for_record(self._record(scope, record_id).id)

    # ---- reads --------------------------------------------------------------------------------------
    def for_ticket(self, scope: AccessScope, ticket_id: uuid.UUID) -> List[Attachment]:
        if self.tickets.get(scope, ticket_id, include_deleted=scope.is_admin) is None:
            raise NotFoundError("Ticket not found.")
        return self.repo.for_ticket(ticket_id)

    def ticket_attachments(self, ticket: MaintenanceTicket) -> List[Attachment]:
        """For a ticket the caller has already been allowed to read."""
        return self.repo.for_ticket(ticket.id)

    def _visible(self, scope: AccessScope, a: Attachment) -> bool:
        if a.ticket_id is not None:
            return self.tickets.get(scope, a.ticket_id, include_deleted=scope.is_admin) is not None
        if a.maintenance_record_id is not None:
            return scope.role in STAFF_ROLES and MaintenanceRepository(self.db).get_record(
                scope, a.maintenance_record_id) is not None
        if a.device_id is not None:
            return scope.device_access is not DeviceAccess.NONE and DeviceRepository(self.db).get(scope, a.device_id) is not None
        if a.contract_id is not None:
            return scope.role in DOCUMENT_MANAGERS and ContractRepository(self.db).get(scope, a.contract_id) is not None
        return False

    # ---- delete -------------------------------------------------------------------------------------
    def _check_delete(self, scope: AccessScope, a: Attachment, ticket: Optional[MaintenanceTicket]) -> None:
        if ticket is None:
            raise NotFoundError("Attachment not found.")
        if scope.is_admin:
            return  # admins may always remove a photo (privacy), whatever the ticket's state
        if scope.role is Role.DEPARTMENT_USER:
            scope.require_device_access()
        facts = self._facts(ticket)
        works_on_it = ticket.reported_by == scope.user_id or is_active_assignee(scope, facts)
        if not (manages(scope, facts) or (works_on_it and a.uploaded_by == scope.user_id)):
            raise ForbiddenError("Only the person who added this photo, the hospital's engineers and administrators "
                                 "can delete it.")
        if ticket.is_deleted:
            raise ConflictError("Deleted tickets cannot be modified.")
        if ticket.status in TERMINAL:
            raise ConflictError("Photos of closed or cancelled tickets can only be removed by an administrator.")
        if not self.db.get(Hospital, ticket.hospital_id).is_active:
            raise BadRequestError("Hospital is inactive; its attachments cannot be changed.")

    def _check_document_delete(self, scope: AccessScope, a: Attachment, device: Device,
                               record: Optional[MaintenanceRecord]) -> None:
        if scope.is_admin:
            return  # as for photos: administrators may always remove a document
        own_record_upload = (record is not None and record.performed_by == scope.user_id
                             and a.uploaded_by == scope.user_id)
        if scope.role is not Role.BIOMEDICAL_ENGINEER and not own_record_upload:
            raise ForbiddenError("Only the hospital's engineers, administrators and the person who added a "
                                 "maintenance-record document can delete it.")
        if device.is_archived:
            raise BadRequestError("Documents of archived devices can only be removed by an administrator.")
        if not device.hospital.is_active:
            raise BadRequestError("Hospital is inactive; its attachments cannot be changed.")

    def delete(self, scope: AccessScope, attachment_id: uuid.UUID) -> None:
        a = self.repo.get(scope.organization_id, attachment_id)
        if a is None or not self._visible(scope, a):
            raise NotFoundError("Attachment not found.")
        if a.contract_id is not None:
            raise ConflictError("Documents of a contract are kept and cannot be deleted.")
        # lock order as for uploads: the parent's row first (keeps its count exact), then the row
        if a.ticket_id is not None:
            ticket = self.tickets.get_for_update(scope, a.ticket_id, include_deleted=scope.is_admin)
            self._check_delete(scope, a, ticket)
        elif a.device_id is not None:
            self._check_document_delete(scope, a, self._device(scope, a.device_id, lock=True), None)
        elif a.maintenance_record_id is not None:
            record = self._record(scope, a.maintenance_record_id, lock=True)
            self._check_document_delete(scope, a, record.device, record)
        else:
            raise BadRequestError("This attachment has no parent the API manages.")
        a = self.repo.get_for_update(scope.organization_id, attachment_id)
        if a is None:  # deleted by someone else while we waited for the lock
            raise NotFoundError("Attachment not found.")
        scheme, _, key = (a.file_url or "").partition(":")
        parent = a.ticket_id or a.device_id or a.maintenance_record_id
        try:
            self.audit.deleted(scope.user_id, a)
            self.repo.delete(a)
            self.db.commit()
        except BaseException:
            self.db.rollback()  # nothing changed: the row and its file both remain
            raise
        logger.info("Attachment deleted id=%s parent=%s by=%s", attachment_id, parent, scope.user_id)
        if scheme != self.storage.scheme:
            return  # IMedora never stored this file (pre-B5 external URL): nothing to remove
        try:
            self.storage.delete(key)  # a file that is already missing is not an error
        except Exception:
            logger.error("Attachment row deleted but its file could not be removed: orphaned storage key %s "
                         "(attachment %s); remove it manually", key, attachment_id, exc_info=True)

    def download(self, scope: AccessScope, attachment_id: uuid.UUID) -> StoredFile:
        a = self.repo.get(scope.organization_id, attachment_id)
        if a is None or not self._visible(scope, a):
            raise NotFoundError("Attachment not found.")
        scheme, _, key = (a.file_url or "").partition(":")
        if scheme != self.storage.scheme:
            raise NotFoundError("The file of this attachment is not stored by IMedora.")
        try:
            content = self.storage.open(key)
        except FileNotAvailable:
            logger.warning("Attachment file missing id=%s", a.id)
            raise NotFoundError("The file of this attachment is not available.") from None
        return StoredFile(content=content, mime_type=a.mime_type or "application/octet-stream",
                          file_name=a.file_name or "attachment")
