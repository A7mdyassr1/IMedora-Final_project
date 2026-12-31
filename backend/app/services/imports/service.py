"""The import workflow (B12, Master Prompt §36).

    1. Upload    POST /imports/{kind}/preview      the file (.xlsx or CSV UTF-8, at most IMPORT_MAX_MB,
                                                   IMPORT_MAX_ROWS data rows)
    2. Validate  every row, against the database   nothing is written
    3. Errors    in the preview: row, column, message
    4. Preview   the action per row (create / update / unchanged / error) and every changed value;
                 stored on the server (temporary, private to the uploader, IMPORT_PREVIEW_TTL_MINUTES)
    5. Confirm   POST /imports/{id}/confirm         refused while any row has an error
    6. Import    one transaction: all rows or none, an audit row for every insert and update
                 (old and new values of the changed fields), plus one audit row for the import itself

Approved rules applied here:
- Invalid rows block confirmation.
- Relevant database changes after the preview require a new preview: at confirmation the stored rows
  are validated again against the current data (with the devices being updated locked). If the result
  differs from the preview in any way - an action, a value, an old value, a new error - nothing is
  imported (409 import_preview_outdated) and the file must be previewed again.
- Imports of one organization are confirmed one at a time (a transaction-level advisory lock), so a
  preview confirmed twice imports once: the second confirmation finds the data changed.
"""
import hashlib
import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope, scope_for
from app.core.config import get_settings
from app.core.enums import AuditAction
from app.core.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from app.models.user import User
from app.services.imports import IMPORTERS, ImportKind
from app.services.imports.base import ACTIONS, CREATE, ERROR, UNCHANGED, UPDATE, ImportContext, Importer, RowPlan
from app.services.imports.store import PreviewStore
from app.utils.tabular import TabularError, read_table

logger = logging.getLogger(__name__)

MAX_LISTED_ERRORS = 500
AUDIT_TABLE = "imports"  # the audit row of the import as a whole (record_id = the preview's id)


class ImportFileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"
    default_message = "The file is too large."


class UnsupportedImportFileError(AppError):
    status_code = 415
    code = "unsupported_file"
    default_message = "Upload an Excel workbook (.xlsx) or a CSV file (UTF-8)."


class InvalidImportFileError(AppError):
    status_code = 422
    code = "invalid_file"
    default_message = "The file cannot be imported."


class ImportHasErrorsError(ConflictError):
    code = "import_has_errors"
    default_message = "Rows with errors block the import; correct the file and preview it again."


class ImportOutdatedError(ConflictError):
    code = "import_preview_outdated"
    default_message = ("The data changed since the preview, so the import would not do what the preview "
                       "showed. Nothing was imported; preview the file again.")


def clean_file_name(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    name = re.split(r"[\\/]", name)[-1]
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    return name[:255] or None


def _json(value: Any) -> Any:
    """What the preview stores and shows: plain JSON values (dates as ISO text)."""
    return json.loads(json.dumps(value, default=str))


def summarize(results: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {action: 0 for action in ACTIONS}
    for r in results:
        counts[r["action"]] += 1
    return {"total": len(results), **counts}


def _advisory_key(org_id: uuid.UUID) -> int:
    return int.from_bytes(hashlib.sha256(b"imedora-import:" + org_id.bytes).digest()[:8], "big", signed=True)


class ImportService:
    def __init__(self, db: Session, store: Optional[PreviewStore] = None):
        self.db = db
        settings = get_settings()
        self.settings = settings
        self.store = store or PreviewStore(settings.import_dir, settings.import_preview_ttl_minutes)

    # ---- helpers --------------------------------------------------------------------------------------
    @staticmethod
    def _importer(scope: AccessScope, kind: ImportKind) -> Importer:
        importer = IMPORTERS[ImportKind(kind)]
        if scope.role not in importer.roles:
            who = " and ".join(sorted(r.value.replace("_", " ") + "s" for r in importer.roles))
            raise ForbiddenError(f"Only {who} can import {importer.title.lower()}.")
        return importer

    def _rows(self, importer: Importer, content: bytes) -> Tuple[str, List[Dict[str, Any]]]:
        if len(content) > self.settings.import_max_bytes:
            raise ImportFileTooLargeError(f"The file is larger than {self.settings.import_max_mb} MB.")
        try:
            table = read_table(content, self.settings.import_max_rows)
        except TabularError as exc:
            if exc.unsupported:
                raise UnsupportedImportFileError(exc.message) from None
            raise InvalidImportFileError(exc.message) from None
        known = {c.key for c in importer.columns}
        unknown = [c for c in table.columns if c not in known]
        missing = [c.header for c in importer.columns if c.required and c.key not in table.columns]
        details = ([{"field": c, "message": "Unknown column (use the template's column names)."} for c in unknown]
                   + [{"field": m, "message": "Required column is missing."} for m in missing])
        if details:
            raise InvalidImportFileError("The columns do not match the template for this import.", details=details)
        rows = [{"row": r.number, "values": {k: r.values.get(k) for k in known}, "issues": r.issues}
                for r in table.rows]
        return table.format, rows

    def _plan(self, importer: Importer, scope: AccessScope, actor: User, rows, *,
              lock: bool) -> Tuple[List[RowPlan], ImportContext]:
        ctx = ImportContext(self.db, scope, actor, lock=lock)
        return importer.plan(ctx, rows), ctx

    def _doc(self, scope: AccessScope, preview_id: uuid.UUID) -> Dict[str, Any]:
        doc = self.store.get(preview_id, scope.user_id)
        if doc is None or doc.get("organization_id") != str(scope.organization_id):
            raise NotFoundError("Import preview not found or expired; upload the file again.")
        return doc

    # ---- 1-4: upload, validate, preview ------------------------------------------------------------------
    def preview(self, actor: User, kind: ImportKind, file_name: Optional[str], content: bytes) -> Dict[str, Any]:
        scope = scope_for(actor)
        importer = self._importer(scope, kind)
        fmt, rows = self._rows(importer, content)
        plans, _ = self._plan(importer, scope, actor, rows, lock=False)
        self.db.rollback()  # planning only reads
        results = _json([p.public() for p in plans])
        doc = self.store.save({
            "owner_id": str(scope.user_id), "organization_id": str(scope.organization_id), "kind": importer.kind,
            "file_name": clean_file_name(file_name), "file_sha256": hashlib.sha256(content).hexdigest(), "format": fmt,
            "rows": rows, "results": results, "summary": summarize(results),
        })
        logger.info("Import previewed id=%s kind=%s rows=%s errors=%s by=%s", doc["id"], importer.kind,
                    len(rows), doc["summary"][ERROR], scope.user_id)
        return doc

    def get(self, actor: User, preview_id: uuid.UUID) -> Dict[str, Any]:
        return self._doc(scope_for(actor), preview_id)

    def rows(self, actor: User, preview_id: uuid.UUID, action: Optional[str], page: int, page_size: int):
        results = self._doc(scope_for(actor), preview_id)["results"]
        if action:
            results = [r for r in results if r["action"] == action]
        start = (page - 1) * page_size
        return results[start:start + page_size], len(results)

    def discard(self, actor: User, preview_id: uuid.UUID) -> None:
        self._doc(scope_for(actor), preview_id)
        self.store.delete(preview_id)

    # ---- 5-6: confirm, import -------------------------------------------------------------------------
    def confirm(self, actor: User, preview_id: uuid.UUID) -> Dict[str, Any]:
        scope = scope_for(actor)
        doc = self._doc(scope, preview_id)
        importer = self._importer(scope, ImportKind(doc["kind"]))  # the role is checked again now
        if doc["summary"][ERROR]:
            raise ImportHasErrorsError(details=[{"field": "rows", "message": f"{doc['summary'][ERROR]} row(s) have errors."}])

        self.db.execute(select(func.pg_advisory_xact_lock(_advisory_key(scope.organization_id))))
        plans, ctx = self._plan(importer, scope, actor, doc["rows"], lock=True)
        if _json([p.public() for p in plans]) != doc["results"]:
            self.db.rollback()
            self.store.delete(preview_id)
            logger.info("Import refused, data changed since the preview id=%s by=%s", preview_id, scope.user_id)
            raise ImportOutdatedError()

        importer.execute(ctx, plans)
        summary = summarize(doc["results"])
        if summary[CREATE] or summary[UPDATE]:
            ctx.audit.record(
                actor_id=scope.user_id, organization_id=scope.organization_id, table_name=AUDIT_TABLE,
                record_id=uuid.UUID(doc["id"]), action=AuditAction.INSERT,
                new_values={"kind": importer.kind, "file_name": doc["file_name"], "file_sha256": doc["file_sha256"],
                            "rows": summary["total"], "created": summary[CREATE], "updated": summary[UPDATE],
                            "unchanged": summary[UNCHANGED]},
            )
        self.db.commit()
        self.store.delete(preview_id)
        logger.info("Import confirmed id=%s kind=%s created=%s updated=%s unchanged=%s by=%s", doc["id"],
                    importer.kind, summary[CREATE], summary[UPDATE], summary[UNCHANGED], scope.user_id)
        return {"id": doc["id"], "kind": importer.kind, "status": "imported", "summary": summary}
