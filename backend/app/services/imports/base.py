"""Shared building blocks of the importers (B12).

An importer turns the rows read from a file into a PLAN: one RowPlan per row with its action
(create / update / unchanged / error), what would change, and the operations to carry it out.
Planning only reads the database. Executing a plan writes it, in the caller's transaction, with an
audit row for every insert and update; the caller commits once (all-or-nothing).

Matching names: a name in the file matches an existing row with exactly that name, otherwise the one
row whose name differs only in upper/lower case ("acme" finds "Acme"). Two rows that differ only in
case make the name ambiguous: the row is rejected rather than guessed.
"""
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple, TypeVar
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.access import AccessScope
from app.core.roles import Role
from app.models.hospital import Hospital
from app.models.user import User
from app.services.audit_service import AuditService
from app.services.imports import fields as F

T = TypeVar("T")

CREATE, UPDATE, UNCHANGED, ERROR = "create", "update", "unchanged", "error"
ACTIONS = (CREATE, UPDATE, UNCHANGED, ERROR)


@dataclass(frozen=True)
class Column:
    key: str
    header: str
    description: str
    example: str = ""
    required: bool = False   # the column must exist in the file


@dataclass
class RowPlan:
    row: int
    key: Optional[str] = None
    action: str = UNCHANGED
    changes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    errors: List[Dict[str, str]] = field(default_factory=list)
    ops: List[Dict[str, Any]] = field(default_factory=list)

    def error(self, column: str, message: str) -> None:
        self.errors.append({"field": column, "message": message})

    def change(self, name: str, old: Any, new: Any) -> None:
        self.changes[name] = {"old": old, "new": new}

    def finish(self) -> "RowPlan":
        if self.errors:
            self.action, self.ops = ERROR, []
        elif not self.ops:
            self.action = UNCHANGED
        return self

    def public(self) -> Dict[str, Any]:
        return {"row": self.row, "key": self.key, "action": self.action, "changes": self.changes,
                "errors": self.errors}


class Cells:
    """Typed access to one row's cells; parse errors land on the row instead of raising."""

    def __init__(self, raw: Dict[str, Any], plan: RowPlan):
        self.values: Dict[str, Optional[str]] = raw.get("values") or {}
        self.plan = plan
        for column, message in (raw.get("issues") or {}).items():
            plan.error(column if column != "_row" else "row", message)
        self._broken = set((raw.get("issues") or {}).keys())

    def get(self, column: str, parse: Callable[[Optional[str]], T]) -> Optional[T]:
        if column in self._broken:
            return None
        try:
            return parse(self.values.get(column))
        except F.CellError as exc:
            self.plan.error(column, str(exc))
            self._broken.add(column)
            return None

    def ok(self, column: str) -> bool:
        return column not in self._broken


def norm(name: Optional[str]) -> Optional[str]:
    return name.strip().lower() if name else None


def match_name(candidates: Sequence[T], name: str, attr: str = "name") -> Tuple[Optional[T], bool]:
    """(match, ambiguous) for `name` among rows whose lower-cased name equals lower(name)."""
    exact = [c for c in candidates if getattr(c, attr) == name]
    if len(exact) == 1:
        return exact[0], False
    if len(exact) > 1 or len(candidates) > 1:
        return None, True
    return (candidates[0], False) if candidates else (None, False)


def group_by_lower(rows: Iterable[T], attr: str = "name") -> Dict[str, List[T]]:
    groups: Dict[str, List[T]] = defaultdict(list)
    for r in rows:
        groups[getattr(r, attr).lower()].append(r)
    return groups


def mark_duplicates(plans: Dict[int, RowPlan], keys: Dict[int, Any], column: str, what: str) -> None:
    """Reject every row whose key appears more than once in the file (approved: repeated rows are
    rejected), naming the other rows."""
    rows_of: Dict[Any, List[int]] = defaultdict(list)
    for row, key in keys.items():
        if key is not None:
            rows_of[key].append(row)
    for rows in rows_of.values():
        if len(rows) > 1:
            for row in rows:
                others = ", ".join(str(r) for r in rows if r != row)
                plans[row].error(column, f"The same {what} is also in row {others}; each may appear only once.")


class ImportContext:
    """What planning and execution share: the session, the caller, and lookups done once per file."""

    def __init__(self, db: Session, scope: AccessScope, actor: User, *, lock: bool = False):
        self.db = db
        self.scope = scope
        self.actor = actor
        self.lock = lock          # confirm: lock the rows that will be updated
        self.audit = AuditService(db)
        self._hospitals: Optional[List[Hospital]] = None
        self._tz: Optional[tzinfo] = None

    @property
    def org_id(self) -> uuid.UUID:
        return self.scope.organization_id

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    @property
    def local_tz(self) -> tzinfo:
        """The database's time zone (the zone "the day" of a record is taken in)."""
        if self._tz is None:
            name = self.db.scalar(select(func.current_setting("TimeZone")))
            try:
                self._tz = ZoneInfo(name)
            except (ZoneInfoNotFoundError, ValueError, TypeError):
                offset = self.db.scalar(select(func.extract("timezone", func.now())))
                self._tz = F.fixed_offset(float(offset or 0))
        return self._tz

    # ---- hospitals -----------------------------------------------------------------------------------
    def hospitals(self) -> List[Hospital]:
        if self._hospitals is None:
            self._hospitals = list(self.db.scalars(select(Hospital).where(Hospital.organization_id == self.org_id)))
        return self._hospitals

    def hospital(self, cells: Cells, column: str = "hospital_code") -> Optional[Hospital]:
        """The row's hospital. Engineers: their own hospital (the column may be left empty; another
        hospital's code is answered exactly like an unknown one). Administrators: the hospital with
        that code; the column may be empty only when the organization has a single hospital."""
        code = cells.get(column, lambda v: F.text(v, 50))
        if not cells.ok(column):
            return None
        hospitals = self.hospitals()
        own_only = self.scope.structure_hospital_id
        if code is None:
            if own_only is not None:
                return next((h for h in hospitals if h.id == own_only), None)
            if len(hospitals) == 1:
                return hospitals[0]
            cells.plan.error(column, "Required: the code of the hospital.")
            return None
        found, ambiguous = match_name([h for h in hospitals if h.code.lower() == code.lower()], code, "code")
        if found is None or (own_only is not None and found.id != own_only):
            cells.plan.error(column, "Hospital does not exist in your organization."
                             if not ambiguous else "Two hospitals have this code in different letter case.")
            return None
        return found


class Importer:
    """One import type. Subclasses set the class attributes and implement plan() and execute()."""
    kind: str = ""
    title: str = ""
    columns: Tuple[Column, ...] = ()
    roles: FrozenSet[Role] = frozenset()

    def plan(self, ctx: ImportContext, rows: List[Dict[str, Any]]) -> List[RowPlan]:  # pragma: no cover
        raise NotImplementedError

    def execute(self, ctx: ImportContext, plans: List[RowPlan]) -> None:  # pragma: no cover
        raise NotImplementedError
