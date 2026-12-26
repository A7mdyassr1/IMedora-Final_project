"""Photos of a spare part (catalog managers write, every staff member reads).

The same checks and private storage as logos (app/services/logo_service.py): JPEG / PNG recognised from the content,
metadata removed, scaled down, random storage key. The first photo is the main one; deleting the main photo makes
the oldest remaining one the main photo. The part row is locked, so a part never ends up with two main photos.

Order: write the new file, commit the row and its audit row, then remove the replaced file.
"""
import logging
import uuid
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.config import get_settings

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.core.roles import Role
from app.models.part import Part, PartPhoto
from app.services.attachment_service import FileTooLargeError, StoredFile, UnsupportedFileError
from app.services.audit_service import AuditService, snapshot
from app.services.logo_service import LogoService, scaled
from app.storage import FileNotAvailable, Storage, get_storage
from app.utils.images import InvalidImage, sanitize

logger = logging.getLogger(__name__)
MAX_PHOTOS = 8
_MIME = {".png": "image/png", ".jpg": "image/jpeg"}
_STAFF = frozenset({Role.ADMIN, Role.BIOMEDICAL_ENGINEER, Role.TECHNICIAN})


class PartPhotoService:
    def __init__(self, db: Session, storage: Optional[Storage] = None):
        self.db = db
        self.audit = AuditService(db)
        self.storage = storage or get_storage()

    def _key(self, reference: Optional[str]) -> Optional[str]:
        return LogoService(self.db, self.storage)._key(reference)

    def require_manager(self, scope: AccessScope) -> None:
        if scope.role not in (Role.ADMIN, Role.BIOMEDICAL_ENGINEER):
            raise ForbiddenError("Only biomedical engineers and administrators can manage the parts catalog.")

    def _part(self, scope: AccessScope, part_id: uuid.UUID) -> Part:
        self.require_manager(scope)
        part = self.db.scalars(select(Part).where(Part.id == part_id).with_for_update(of=Part)
                               .execution_options(populate_existing=True)).first()
        if part is None:
            raise NotFoundError("Part not found.")
        return part

    def _photo(self, part_id: uuid.UUID, photo_id: uuid.UUID) -> PartPhoto:
        photo = self.db.scalar(select(PartPhoto).where(PartPhoto.id == photo_id, PartPhoto.part_id == part_id))
        if photo is None:
            raise NotFoundError("Photo not found.")
        return photo

    def read(self, scope: AccessScope, part_id: uuid.UUID, photo_id: uuid.UUID) -> StoredFile:
        if scope.role not in _STAFF:
            raise ForbiddenError("Spare parts are available to technicians, biomedical engineers and administrators.")
        photo = self._photo(part_id, photo_id)
        key = self._key(photo.file_url)
        try:
            content = self.storage.open(key) if key else None
        except FileNotAvailable:
            logger.warning("Part photo file missing id=%s", photo.id)
            content = None
        if content is None:
            raise NotFoundError("Photo not found.")
        extension = "." + photo.file_url.rsplit(".", 1)[-1]
        return StoredFile(content=content, mime_type=_MIME.get(extension, "application/octet-stream"), file_name=f"part{extension}")

    def _store(self, data: bytes) -> str:
        settings = get_settings()
        if len(data) > settings.max_upload_bytes:
            raise FileTooLargeError(f"The picture is larger than {settings.max_upload_mb} MB.")
        try:
            image = sanitize(data)
        except InvalidImage as exc:
            raise UnsupportedFileError(str(exc)) from None
        return self.storage.save(scaled(image), image.extension)

    def _finish(self, part_id: uuid.UUID) -> Part:
        self.db.commit()
        return self.db.scalars(select(Part).where(Part.id == part_id).execution_options(populate_existing=True)).one()

    def add(self, scope: AccessScope, part_id: uuid.UUID, data: bytes, replaces: Optional[uuid.UUID] = None) -> Part:
        """Adds a photo, or puts a new picture in the place of `replaces`."""
        part = self._part(scope, part_id)
        old = self._photo(part.id, replaces) if replaces else None
        if old is None and len(part.photos) >= MAX_PHOTOS:
            raise ConflictError(f"A part can have at most {MAX_PHOTOS} photos.")
        key = self._store(data)
        reference, removed = f"{self.storage.scheme}:{key}", None
        try:
            if old is None:
                photo = PartPhoto(part_id=part.id, file_url=reference, is_main=not part.photos)
                self.db.add(photo)
                self.db.flush()
                self.audit.inserted(scope.user_id, photo, organization_id=scope.organization_id)
            else:
                # a new row, not a changed one: the id is what clients cache a photo by
                removed, main = old.file_url, old.is_main
                self.audit.deleted(scope.user_id, old, organization_id=scope.organization_id)
                created = old.created_at
                self.db.delete(old)
                self.db.flush()
                photo = PartPhoto(part_id=part.id, file_url=reference, is_main=main, created_at=created)
                self.db.add(photo)
                self.db.flush()
                self.audit.inserted(scope.user_id, photo, organization_id=scope.organization_id)
            part = self._finish(part.id)
        except BaseException:
            self.db.rollback()
            self.storage.delete(key)
            raise
        self.discard([removed] if removed else [])
        return part

    def make_main(self, scope: AccessScope, part_id: uuid.UUID, photo_id: uuid.UUID) -> Part:
        part = self._part(scope, part_id)
        photo = self._photo(part.id, photo_id)
        if not photo.is_main:
            for other in part.photos:
                if other.is_main:
                    self._mark(scope, other, False)
            self._mark(scope, photo, True)
        return self._finish(part.id)

    def _mark(self, scope: AccessScope, photo: PartPhoto, main: bool) -> None:
        before = snapshot(photo)
        photo.is_main = main
        self.db.flush()
        self.audit.updated(scope.user_id, photo, before, organization_id=scope.organization_id)

    def remove(self, scope: AccessScope, part_id: uuid.UUID, photo_id: uuid.UUID) -> Part:
        part = self._part(scope, part_id)
        photo = self._photo(part.id, photo_id)
        reference, was_main, others = photo.file_url, photo.is_main, [p for p in part.photos if p.id != photo.id]
        self.audit.deleted(scope.user_id, photo, organization_id=scope.organization_id)
        self.db.delete(photo)
        self.db.flush()
        if was_main and others:
            self._mark(scope, min(others, key=lambda p: (p.created_at, p.id)), True)
        part = self._finish(part.id)
        self.discard([reference])
        return part

    def discard(self, references: Iterable[str]) -> None:
        """Removes files no row points at any more (after the commit)."""
        for reference in references:
            key = self._key(reference)
            if key:
                try:
                    self.storage.delete(key)
                except Exception:
                    logger.error("Part photo file could not be removed: orphaned storage key %s", key, exc_info=True)
