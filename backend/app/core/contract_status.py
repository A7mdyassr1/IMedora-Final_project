"""The status of a maintenance contract: the ONE place that decides it, for rows (contract_status) and for
queries (status_sql). It is derived from the dates, never stored, so it cannot go stale.

    cancelled      a cancellation is recorded
    draft          not signed yet
    upcoming       signed, starts after today
    expired        ended before today (the end date itself is still covered)
    expiring_soon  in force, ends within renewal_notice_days
    active         in force
"""
from datetime import date
from enum import StrEnum

from sqlalchemy import case, func, literal

from app.models.contract import MaintenanceContract as C


class ContractStatus(StrEnum):
    DRAFT = "draft"
    UPCOMING = "upcoming"
    ACTIVE = "active"
    EXPIRING_SOON = "expiring_soon"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


IN_FORCE = (ContractStatus.ACTIVE, ContractStatus.EXPIRING_SOON)


def contract_status(c: C, today: date) -> ContractStatus:
    if c.cancelled_at is not None:
        return ContractStatus.CANCELLED
    if c.signed_date is None:
        return ContractStatus.DRAFT
    if c.start_date > today:
        return ContractStatus.UPCOMING
    if c.end_date < today:
        return ContractStatus.EXPIRED
    if (c.end_date - today).days <= c.renewal_notice_days:
        return ContractStatus.EXPIRING_SOON
    return ContractStatus.ACTIVE


def status_sql(today=None):
    """The same rule as an SQL expression (default: the database's own date)."""
    today = func.current_date() if today is None else literal(today)
    return case(
        (C.cancelled_at.is_not(None), ContractStatus.CANCELLED.value),
        (C.signed_date.is_(None), ContractStatus.DRAFT.value),
        (C.start_date > today, ContractStatus.UPCOMING.value),
        (C.end_date < today, ContractStatus.EXPIRED.value),
        (C.end_date - today <= C.renewal_notice_days, ContractStatus.EXPIRING_SOON.value),
        else_=ContractStatus.ACTIVE.value,
    )
