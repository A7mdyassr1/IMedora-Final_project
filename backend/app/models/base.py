"""Declarative base for models that MIRROR the existing PostgreSQL tables.
The schema is owned by database/migrations; never call Base.metadata.create_all()."""
import hashlib
from typing import Optional

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def logo_version(reference: Optional[str]) -> Optional[str]:
    """A short public marker of a stored logo: a new logo has a new one. Never the storage key itself."""
    if not reference:
        return None
    return hashlib.sha256(reference.encode()).hexdigest()[:12]
