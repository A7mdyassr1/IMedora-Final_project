"""Profile pictures (B14): every signed-in user manages their OWN avatar - upload or replace, view,
delete. There is no way to address another user's avatar: the API has no user id in these paths.

Storage, no schema change:
- One file per user in AVATAR_DIR (its own folder, its own volume in compose; never mixed with
  ticket / device / record attachments). The file name is the user's id as 32 hex digits, created by
  the server; the client's file name is never used, so there is nothing to traverse or guess.
- The file itself is the picture: present = avatar, absent = none. Its modification time, inode and
  size form the version in `avatar_url` (`?v=...`) and the ETag, so a new picture is a new URL.
- The folder is created owner-only (mode 0700; on Windows a protected ACL, Python 3.12.4+), files are
  written to a temporary name (mkstemp, 0600), flushed to disk and renamed into place (a reader never
  sees half a file).

What is accepted: JPEG or PNG, recognised from the content, cleaned exactly like ticket photos
(app/utils/images.sanitize: GPS / EXIF / XMP / comments removed, orientation applied, decompression
bombs refused), at most AVATAR_MAX_MB (also refused before the body is read, upload_limit middleware).

Every change is audited (table "user_avatars", record = the user, old / new = type, size and SHA-256
of the picture; never the image). The committed audit log is the source of truth, and the files
follow it - also after a crash at any moment:

1. Every file change happens under a lock on the user's row (SELECT ... FOR UPDATE; across API workers).
2. A change is first only *staged* next to the picture, which stays untouched:
   upload -> `<id>.new` (the new picture), delete -> `<id>.del` (an empty marker).
3. The audit row is written (timed under the lock with clock_timestamp(), so rows sort in the order
   the changes were applied) and committed. The commit is the decision.
4. Then, under the lock again, the staged change is *settled* against the latest committed audit row:
   `.new` whose SHA-256 is that row's new picture -> renamed over the picture; otherwise discarded.
   `.del` and that row is a delete -> the picture is removed; the marker always goes.
A crash before the commit leaves a staged file that the audit log does not confirm (discarded); a crash
after it leaves one that it does (completed). Settling runs at the start of every change and on every
read that finds a staged file (GET /auth/me, login, GET /auth/me/avatar), so the next access repairs.
Failures in the running process take the same path: roll back, then settle.
Temporary files of a crash during writing (`.avatar-*`) are removed on a later change after an hour.
"""
import hashlib
import logging
import os
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import AuditAction
from app.core.exceptions import NotFoundError
from app.models.audit_log import AuditLog
from app.models.user import User
from app.services.attachment_service import FileTooLargeError, UnsupportedFileError
from app.services.audit_service import AuditService
from app.utils.images import InvalidImage, sanitize

logger = logging.getLogger(__name__)

AUDIT_TABLE = "user_avatars"
AVATAR_PATH = "/api/v1/auth/me/avatar"
_TEMP_PREFIX = ".avatar-"
_STALE_TEMP_SECONDS = 3600
_MIME = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}


@dataclass(frozen=True)
class Avatar:
    content: bytes
    mime_type: str
    version: str


def _mime(content: bytes) -> Optional[str]:
    return next((mime for magic, mime in _MIME.items() if content.startswith(magic)), None)


def _facts(content: bytes) -> dict:
    """What the audit log records about a picture (never the picture)."""
    return {"mime_type": _mime(content), "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}


class AvatarStore:
    """The avatar files. Paths come only from user ids (uuid.UUID), never from client input."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, user_id: uuid.UUID) -> Path:
        return self.root / uuid.UUID(str(user_id)).hex

    def staged_new(self, user_id: uuid.UUID) -> Path:
        return self.root / f"{uuid.UUID(str(user_id)).hex}.new"

    def staged_delete(self, user_id: uuid.UUID) -> Path:
        return self.root / f"{uuid.UUID(str(user_id)).hex}.del"

    def has_staged(self, user_id: uuid.UUID) -> bool:
        return self.staged_new(user_id).exists() or self.staged_delete(user_id).exists()

    def version(self, user_id: uuid.UUID) -> Optional[str]:
        try:
            return self._version(self.path(user_id).stat())
        except FileNotFoundError:
            return None

    @staticmethod
    def _version(st: os.stat_result) -> str:
        return f"{st.st_mtime_ns:x}-{st.st_ino:x}-{st.st_size:x}"  # a new file (os.replace) = a new version

    def read(self, user_id: uuid.UUID) -> Optional[bytes]:
        found = self.read_versioned(user_id)
        return found[0] if found else None

    def read_versioned(self, user_id: uuid.UUID) -> Optional[Tuple[bytes, str]]:
        """Content and version of the same file (one open file: a concurrent replace cannot mix them)."""
        try:
            with self.path(user_id).open("rb") as f:
                return f.read(), self._version(os.fstat(f.fileno()))
        except FileNotFoundError:
            return None

    def _sync_dir(self) -> None:
        """Make renames durable (power loss). POSIX only: Windows cannot open a folder this way."""
        if os.name != "posix":
            return
        fd = os.open(self.root, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _write_to(self, target: Path, content: bytes) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.root, prefix=_TEMP_PREFIX)
        tmp = Path(name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)   # atomic in one folder
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        self._sync_dir()

    def stage_new(self, user_id: uuid.UUID, content: bytes) -> None:
        self._write_to(self.staged_new(user_id), content)

    def stage_delete(self, user_id: uuid.UUID) -> None:
        self._write_to(self.staged_delete(user_id), b"")

    def promote(self, user_id: uuid.UUID) -> None:
        os.replace(self.staged_new(user_id), self.path(user_id))
        self._sync_dir()

    def remove(self, path: Path) -> None:
        path.unlink(missing_ok=True)
        self._sync_dir()

    def sweep(self) -> None:
        if not self.root.is_dir():
            return
        cutoff = time.time() - _STALE_TEMP_SECONDS
        for leftover in self.root.glob(f"{_TEMP_PREFIX}*"):
            try:
                if leftover.stat().st_mtime < cutoff:
                    leftover.unlink(missing_ok=True)
            except OSError:
                pass


class AvatarService:
    def __init__(self, db: Session, store: Optional[AvatarStore] = None):
        self.db = db
        self.settings = get_settings()
        self.store = store or AvatarStore(self.settings.avatar_dir)
        self.audit = AuditService(db)

    # ---- reading -------------------------------------------------------------------------------------
    def url(self, user: User) -> Optional[str]:
        self._settle_if_staged(user.id)
        version = self.store.version(user.id)
        return f"{AVATAR_PATH}?v={version}" if version else None

    def get(self, user: User) -> Avatar:
        self._settle_if_staged(user.id)
        found = self.store.read_versioned(user.id)
        mime = _mime(found[0]) if found else None
        if mime is None:
            if found:  # not a file this service wrote
                logger.warning("Avatar file of user %s is not a JPEG or PNG; not served", user.id)
            raise NotFoundError("No profile picture.")
        return Avatar(found[0], mime, found[1])

    # ---- changing ------------------------------------------------------------------------------------
    def upload(self, user: User, data: bytes) -> None:
        if len(data) > self.settings.avatar_max_bytes:
            raise FileTooLargeError(f"The picture is larger than {self.settings.avatar_max_mb} MB.")
        try:
            image = sanitize(data)
        except InvalidImage:
            raise UnsupportedFileError("Only JPEG and PNG images are accepted.") from None

        # Plain ids: after a rollback the ORM object is expired, and reloading it could fail just when the
        # database is the problem.
        uid, org = user.id, user.organization_id
        self._lock(uid)
        self.store.sweep()
        self._settle(uid)
        old = self.store.read(uid)
        try:
            self.store.stage_new(uid, image.content)
            self.audit.record(actor_id=uid, organization_id=org, table_name=AUDIT_TABLE, record_id=uid,
                              action=AuditAction.UPDATE if old is not None else AuditAction.INSERT,
                              old_values=_facts(old) if old is not None else None, new_values=_facts(image.content),
                              at=func.clock_timestamp())
            self.db.commit()
        except BaseException:
            self._recover(uid)
            raise
        self._settle_after_commit(uid)
        logger.info("Avatar stored user=%s bytes=%s type=%s replaced=%s", uid, len(image.content),
                    image.mime_type, old is not None)

    def delete(self, user: User) -> bool:
        """Remove the avatar; False when there was none (nothing changes, nothing is audited)."""
        uid, org = user.id, user.organization_id
        self._lock(uid)
        self.store.sweep()
        self._settle(uid)
        old = self.store.read(uid)
        if old is None:
            self.db.rollback()
            return False
        try:
            self.store.stage_delete(uid)
            self.audit.record(actor_id=uid, organization_id=org, table_name=AUDIT_TABLE, record_id=uid,
                              action=AuditAction.DELETE, old_values=_facts(old), at=func.clock_timestamp())
            self.db.commit()
        except BaseException:
            self._recover(uid)
            raise
        self._settle_after_commit(uid)
        logger.info("Avatar deleted user=%s", uid)
        return True

    # ---- the lock and settling staged changes ---------------------------------------------------------
    def _lock(self, user_id: uuid.UUID) -> None:
        self.db.execute(select(User.id).where(User.id == user_id).with_for_update())

    def _latest(self, user_id: uuid.UUID) -> Optional[AuditLog]:
        """The last committed avatar change of the user (the source of truth)."""
        return self.db.scalars(
            select(AuditLog).where(AuditLog.table_name == AUDIT_TABLE, AuditLog.record_id == user_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(1)
        ).first()

    def _settle(self, user_id: uuid.UUID) -> None:
        """Finish or discard a staged change so the files match the committed audit log. Lock held."""
        new, marker = self.store.staged_new(user_id), self.store.staged_delete(user_id)
        if not new.exists() and not marker.exists():
            return
        latest = self._latest(user_id)
        deleted = latest is not None and latest.action == AuditAction.DELETE
        if new.exists():
            expected = (latest.new_values or {}).get("sha256") if latest is not None and not deleted else None
            if expected and hashlib.sha256(new.read_bytes()).hexdigest() == expected:
                self.store.promote(user_id)
                logger.info("Avatar change of user %s completed from its staged file", user_id)
            else:
                self.store.remove(new)
                logger.info("Uncommitted avatar change of user %s discarded", user_id)
        if marker.exists():
            if deleted:
                self.store.remove(self.store.path(user_id))
            self.store.remove(marker)

    def _settle_if_staged(self, user_id: uuid.UUID) -> None:
        """Reads: almost always nothing is staged (two stats). Otherwise wait for the lock and settle."""
        if self.store.has_staged(user_id):
            self._lock(user_id)
            self._settle(user_id)
            self.db.commit()

    def _settle_after_commit(self, user_id: uuid.UUID) -> None:
        """The change is committed; applying it to the files may still fail (it is repaired later)."""
        try:
            self._lock(user_id)
            self._settle(user_id)
            self.db.commit()
        except Exception:
            self._rollback()
            logger.exception("Committed avatar change of user %s not applied yet; the next access completes it",
                             user_id)

    def _recover(self, user_id: uuid.UUID) -> None:
        """The change failed before or during the commit: roll back, then settle (discards the staged file).
        If that fails too, the staged file stays and the next access settles it. Never hides the error."""
        self._rollback()
        try:
            self._lock(user_id)
            self._settle(user_id)
            self.db.commit()
        except Exception:
            self._rollback()
            logger.exception("Avatar of user %s could not be settled after a failed change", user_id)

    def _rollback(self) -> None:
        try:
            self.db.rollback()
        except Exception:
            logger.exception("Rollback after a failed avatar change failed")
