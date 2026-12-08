"""Temporary server-side storage of import previews (B12, approved: "preview storage: temporary
server-side storage").

One JSON file per preview in IMPORT_DIR, named by a random UUID. A preview holds the rows as they were
read from the file (never the file itself), the validation result shown to the user, and who made it.
It is private to that user (anyone else is told it does not exist), expires after
IMPORT_PREVIEW_TTL_MINUTES, and is removed when it is confirmed or discarded. A user keeps at most one
pending preview per import type: uploading again replaces the previous one.

Files are written to a temporary name and renamed into place (a reader never sees half a file), with
owner-only permissions. Every API worker of a deployment must use the same folder.
"""
import json
import logging
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_NAME = ".json"


class PreviewStore:
    def __init__(self, root: Path, ttl_minutes: int):
        self.root = Path(root)
        self.ttl = timedelta(minutes=ttl_minutes)

    def _path(self, preview_id: uuid.UUID) -> Path:
        return self.root / f"{uuid.UUID(str(preview_id)).hex}{_NAME}"  # never a client string

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _load(self, path: Path) -> Optional[Dict[str, Any]]:
        try:
            with path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError, OSError):
            return None

    @staticmethod
    def _expired(doc: Dict[str, Any], now: datetime) -> bool:
        try:
            return datetime.fromisoformat(doc["expires_at"]) <= now
        except (KeyError, TypeError, ValueError):
            return True

    def save(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        """Store a new preview. Sets id / created_at / expires_at. Replaces the same user's pending
        preview of the same kind, and removes expired previews."""
        now = self._now()
        doc = dict(doc, id=str(uuid.uuid4()), created_at=now.isoformat(), expires_at=(now + self.ttl).isoformat())
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self._sweep(now, owner=doc["owner_id"], kind=doc["kind"])
        target = self._path(uuid.UUID(doc["id"]))
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".preview-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(doc, f, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return doc

    def get(self, preview_id: uuid.UUID, owner_id: uuid.UUID) -> Optional[Dict[str, Any]]:
        """The preview if it exists, belongs to `owner_id` and has not expired; else None."""
        path = self._path(preview_id)
        doc = self._load(path)
        if doc is None or doc.get("owner_id") != str(owner_id):
            return None
        if self._expired(doc, self._now()):
            self._remove(path)
            return None
        return doc

    def delete(self, preview_id: uuid.UUID) -> None:
        self._remove(self._path(preview_id))

    @staticmethod
    def _remove(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:  # pragma: no cover - logged, the preview expires anyway
            logger.warning("Could not remove import preview %s", path.name)

    def _sweep(self, now: datetime, *, owner: str, kind: str) -> None:
        if not self.root.is_dir():
            return
        for path in self.root.glob(f"*{_NAME}"):
            doc = self._load(path)
            if doc is None:
                # unreadable: another worker may be renaming it into place right now; old ones go
                try:
                    if now.timestamp() - path.stat().st_mtime > self.ttl.total_seconds():
                        self._remove(path)
                except OSError:
                    pass
                continue
            if self._expired(doc, now) or (doc.get("owner_id") == owner and doc.get("kind") == kind):
                self._remove(path)
        for path in self.root.glob(".preview-*"):  # leftovers of a crash while writing
            try:
                if now.timestamp() - path.stat().st_mtime > 3600:
                    self._remove(path)
            except OSError:
                pass
