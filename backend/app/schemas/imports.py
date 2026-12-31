"""Data import responses (B12)."""
import uuid
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.services.imports import ImportKind

RowAction = Literal["create", "update", "unchanged", "error"]


class ImportSummary(BaseModel):
    total: int = Field(description="Data rows read from the file (empty lines are skipped).")
    create: int
    update: int
    unchanged: int
    error: int


class ImportCellError(BaseModel):
    row: int = Field(description="Row number in the file (the column names are row 1).")
    field: str = Field(description="Column key, or 'row' for the row as a whole.")
    message: str


class ImportRowError(BaseModel):
    field: str
    message: str


class ImportChange(BaseModel):
    old: Any = Field(default=None, description="Current value (null for something new).")
    new: Any = None


class ImportRow(BaseModel):
    row: int
    key: Optional[str] = Field(default=None, description="What the row is about, e.g. the device code.")
    action: RowAction
    changes: Dict[str, ImportChange] = Field(
        default_factory=dict, description="Every value the import would set: old and new value (references by name).")
    errors: List[ImportRowError] = Field(default_factory=list)


class ImportPreviewResponse(BaseModel):
    id: uuid.UUID
    kind: ImportKind
    status: Literal["previewed"] = "previewed"
    file_name: Optional[str] = None
    format: Literal["xlsx", "csv"]
    created_at: datetime
    expires_at: datetime
    summary: ImportSummary
    can_confirm: bool = Field(description="False while any row has an error (invalid rows block confirmation).")
    errors: List[ImportCellError] = Field(description="Every error, row by row (at most 500 here; all of them via "
                                                      "GET /imports/{id}/rows?action=error).")
    errors_truncated: bool = False

    @classmethod
    def from_doc(cls, doc: Dict[str, Any], limit: int) -> "ImportPreviewResponse":
        errors = [{"row": r["row"], **e} for r in doc["results"] for e in r["errors"]]
        return cls(id=doc["id"], kind=doc["kind"], file_name=doc["file_name"], format=doc["format"],
                   created_at=doc["created_at"], expires_at=doc["expires_at"], summary=doc["summary"],
                   can_confirm=doc["summary"]["error"] == 0, errors=errors[:limit], errors_truncated=len(errors) > limit)


class ImportResultResponse(BaseModel):
    id: uuid.UUID
    kind: ImportKind
    status: Literal["imported"]
    summary: ImportSummary
