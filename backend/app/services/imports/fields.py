"""Turning spreadsheet text into typed values, with row-level error messages (B12).

Every parser takes the cell text (None = empty) and returns the value, or raises CellError with a
message for that cell. "Empty" is never an error here: whether a value is required depends on the
row (a new device needs a name; an update ignores empty cells - approved: "blank cells: ignore").
"""
import re
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from enum import Enum
from typing import Optional, Type, TypeVar

E = TypeVar("E", bound=Enum)

MIN_DATE, MAX_DATE = date(1900, 1, 1), date(2999, 12, 31)  # same bounds as the analytics filters (B10)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ]00:00(:00(\.0+)?)?$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CellError(ValueError):
    pass


def text(value: Optional[str], max_length: int) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if len(value) > max_length:
        raise CellError(f"At most {max_length} characters.")
    return value


def _in_range(d: date) -> date:
    if not (MIN_DATE <= d <= MAX_DATE):
        raise CellError("The date must be between 1900-01-01 and 2999-12-31.")
    return d


def a_date(value: Optional[str]) -> Optional[date]:
    """YYYY-MM-DD, or an Excel date cell (read as YYYY-MM-DDT00:00:00)."""
    if value is None:
        return None
    value = value.strip()
    m = _ISO_MIDNIGHT.match(value)
    if m:
        value = m.group(1)
    if not _ISO_DATE.match(value):
        raise CellError("Use a date cell or the form YYYY-MM-DD.")
    try:
        return _in_range(date.fromisoformat(value))
    except ValueError:
        raise CellError("This is not a valid date.") from None


def a_datetime(value: Optional[str], local: tzinfo) -> Optional[datetime]:
    """A date (YYYY-MM-DD: midnight), or a date and time (YYYY-MM-DD HH:MM[:SS], or an Excel
    date/time cell). Without a UTC offset the time is read in the database's time zone - the zone
    the system uses for "the day" of a maintenance record (one deployment per organization)."""
    if value is None:
        return None
    value = value.strip()
    if _ISO_DATE.match(value):
        try:
            d = _in_range(date.fromisoformat(value))
        except ValueError:
            raise CellError("This is not a valid date.") from None
        return datetime.combine(d, time(0), tzinfo=local)
    try:
        parsed = datetime.fromisoformat(value.replace(" ", "T", 1))
    except ValueError:
        raise CellError("Use a date/time cell or the form YYYY-MM-DD HH:MM.") from None
    _in_range(parsed.date())
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=local)
    return parsed.astimezone(timezone.utc)


def choice(value: Optional[str], enum_cls: Type[E]) -> Optional[E]:
    """'Under maintenance', 'under-maintenance', 'UNDER_MAINTENANCE' -> DeviceStatus.UNDER_MAINTENANCE."""
    if value is None:
        return None
    key = re.sub(r"[\s\-]+", "_", value.strip().lower())
    try:
        return enum_cls(key)
    except ValueError:
        allowed = ", ".join(m.value for m in enum_cls)
        raise CellError(f"Use one of: {allowed}.") from None


def email(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    value = value.strip()
    if len(value) > 255 or not _EMAIL.match(value):
        raise CellError("This is not an e-mail address.")
    return value.lower()


def fixed_offset(seconds: float) -> tzinfo:
    return timezone(timedelta(seconds=int(seconds)))
