"""First installation: the first organization, its first hospital and its first administrator.

Used only by the command `python -m app.bootstrap`; no HTTP route reaches it. Everything is one transaction,
so a failure leaves the database as it was. It works only on an uninitialized database: any organization or any
administrator, active or not, makes it refuse.
"""
import logging
import uuid
from typing import Optional

from pydantic import BaseModel
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.core.roles import Role as RoleName
from app.models.hospital import Hospital
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from app.repositories.hospital_repository import HospitalRepository
from app.repositories.role_repository import RoleRepository
from app.schemas.common import Code50, Name255
from app.schemas.structure import HospitalCreate
from app.schemas.user import UserCreate
from app.services.audit_service import AuditService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

LOCK_TIMEOUT_SECONDS = 10


class OrganizationCreate(BaseModel):
    name: Name255
    code: Code50


class AlreadyInitializedError(ConflictError):
    pass


class BootstrapService:
    """After an interruption or an error, these say what happened to the transaction:
    `committed`: PostgreSQL confirmed the commit. `commit_started` without `committed`: the commit was sent and its
    result is not known here; look for `organization_id` on a new connection. Neither: nothing was saved."""

    def __init__(self, db: Session):
        self.db = db
        self.commit_started = False
        self.committed = False
        self.organization_id: Optional[uuid.UUID] = None
        self.structure = HospitalRepository(db)
        self.roles = RoleRepository(db)
        self.audit = AuditService(db)

    def ensure_uninitialized(self) -> None:
        admins = select(func.count()).select_from(User).join(Role, Role.id == User.role_id).where(Role.name == RoleName.ADMIN.value)
        if self.db.scalar(admins):
            raise AlreadyInitializedError("An administrator already exists. Nothing was changed.")
        if self.db.scalar(select(func.count()).select_from(Organization)):
            raise AlreadyInitializedError("An organization already exists. Nothing was changed.")

    def _before_commit(self, db: Session) -> None:
        db.flush()      # a row the database refuses fails here, while the outcome is still certain
        self.commit_started = True

    def _after_commit(self, db: Session) -> None:
        self.committed = True

    def initialize(self, organization: OrganizationCreate, hospital: HospitalCreate, admin: UserCreate) -> User:
        """`admin.hospital_id` is ignored: the administrator belongs to the hospital created here."""
        if admin.role is not RoleName.ADMIN:
            raise ValueError("The first user must be an administrator")
        try:
            # Taken before the check and held until the commit. It conflicts with itself and with every writer, so a
            # second run (or any other way of adding an organization or a user) waits, and then sees this one's rows.
            self.db.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_SECONDS}s'"))
            self.db.execute(text("LOCK TABLE organizations, users IN SHARE ROW EXCLUSIVE MODE"))
            self.ensure_uninitialized()
            event.listen(self.db, "before_commit", self._before_commit)
            event.listen(self.db, "after_commit", self._after_commit)

            self.roles.ensure_standard_roles()
            org = self.structure.add(Organization(name=organization.name, code=organization.code, is_active=True))
            self.organization_id = org.id
            self.audit.inserted(None, org, organization_id=org.id)      # no acting user: command line
            first = self.structure.add(Hospital(organization_id=org.id, name=hospital.name, code=hospital.code,
                                                address=hospital.address, is_active=True))
            self.audit.inserted(None, first)
            # Validates, hashes the password, audits and makes the one commit of this transaction.
            user = UserService(self.db).create_user(org.id, admin.model_copy(update={"hospital_id": first.id}))
        except BaseException:
            self.db.rollback()
            raise
        logger.info("Installation initialized organization_id=%s hospital_id=%s user_id=%s", org.id, first.id, user.id)
        return user
