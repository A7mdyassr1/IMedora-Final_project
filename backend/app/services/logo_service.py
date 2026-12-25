"""Logos of organizations, hospitals and maintenance companies (printed on contracts and reports).

The same checks and private storage as every other picture: JPEG / PNG recognised from the content, metadata
removed (app/utils/images.py), a random storage key (app/storage). The row's `logo_url` is the only reference.
A logo is scaled down to MAX_SIDE, which is plenty for paper. Every change is audited with the row.

Order: write the new file, commit the row and its audit row, then remove the replaced file. A failure before the
commit removes the new file again; a replaced file that cannot be removed is only logged.
"""
import io
import logging
from typing import Optional

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.models.user import User
from app.services.attachment_service import FileTooLargeError, StoredFile, UnsupportedFileError
from app.services.audit_service import AuditService, snapshot
from app.storage import FileNotAvailable, Storage, get_storage
from app.utils.images import CleanImage, InvalidImage, sanitize

logger = logging.getLogger(__name__)

MAX_SIDE = 1000  # pixels
_MIME = {".png": "image/png", ".jpg": "image/jpeg"}


def _scaled(image: CleanImage) -> bytes:
    if max(image.width, image.height) <= MAX_SIDE:
        return image.content
    img = Image.open(io.BytesIO(image.content))
    fmt = img.format
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, fmt, **({"quality": 90} if fmt == "JPEG" else {"optimize": True}))
    return out.getvalue()


class LogoService:
    def __init__(self, db: Session, storage: Optional[Storage] = None):
        self.db = db
        self.audit = AuditService(db)
        self.storage = storage or get_storage()

    def _key(self, reference: Optional[str]) -> Optional[str]:
        scheme, _, key = (reference or "").partition(":")
        return key if key and scheme == self.storage.scheme else None

    def content(self, owner) -> Optional[bytes]:
        """The picture for a document, or None (no logo, or its file is missing: the name is printed)."""
        key = self._key(owner.logo_url)
        if key is None:
            return None
        try:
            return self.storage.open(key)
        except FileNotAvailable:
            logger.warning("Logo file missing table=%s id=%s", owner.__tablename__, owner.id)
            return None

    def read(self, owner) -> StoredFile:
        content = self.content(owner)
        if content is None:
            raise NotFoundError("No logo.")
        extension = "." + owner.logo_url.rsplit(".", 1)[-1]
        return StoredFile(content=content, mime_type=_MIME.get(extension, "application/octet-stream"),
                          file_name=f"logo{extension}")

    def upload(self, actor: User, owner, data: bytes):
        settings = get_settings()
        if len(data) > settings.max_upload_bytes:
            raise FileTooLargeError(f"The picture is larger than {settings.max_upload_mb} MB.")
        try:
            image = sanitize(data)
        except InvalidImage as exc:
            raise UnsupportedFileError(str(exc)) from None
        key = self.storage.save(_scaled(image), image.extension)
        try:
            return self._change(actor, owner, f"{self.storage.scheme}:{key}")
        except BaseException:
            self.db.rollback()
            self.storage.delete(key)
            raise

    def remove(self, actor: User, owner):
        return owner if owner.logo_url is None else self._change(actor, owner, None)

    def _change(self, actor: User, owner, reference: Optional[str]):
        model = type(owner)
        owner = self.db.scalars(select(model).where(model.id == owner.id).with_for_update(of=model)
                                .execution_options(populate_existing=True)).one()
        before, old = snapshot(owner), owner.logo_url
        owner.logo_url = reference
        self.db.flush()
        self.audit.updated(actor.id, owner, before, organization_id=actor.organization_id)
        self.db.commit()
        self.db.refresh(owner)
        old_key = self._key(old)
        if old_key and old != reference:
            try:
                self.storage.delete(old_key)
            except Exception:
                logger.error("Replaced logo file could not be removed: orphaned storage key %s", old_key, exc_info=True)
        return owner
