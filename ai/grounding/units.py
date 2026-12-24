"""
Units for grounding (Phase AI-10): recognise a unit, know its dimension, and convert ONLY when the conversion is
exact (minutes/hours/days/weeks, mg/g/kg, ml/l, mA/A, mmHg/kPa/cmH2O...).

Months and years are calendar units with no fixed length in days, and temperatures need an offset: they are never
converted. A value with an unknown unit is compared as a plain number.
"""
import re
from typing import Dict, Optional, Tuple

# canonical unit -> (dimension, factor to the dimension's base unit; None = never converted)
UNITS: Dict[str, Tuple[str, Optional[float]]] = {
    "second": ("time", 1 / 60), "minute": ("time", 1.0), "hour": ("time", 60.0), "day": ("time", 1440.0),
    "week": ("time", 10080.0),
    "month": ("calendar_month", None), "year": ("calendar_year", None),
    "%": ("percent", 1.0),
    "mg": ("mass", 1.0), "g": ("mass", 1000.0), "kg": ("mass", 1_000_000.0),
    "mm": ("length", 1.0), "cm": ("length", 10.0), "m": ("length", 1000.0),
    "ml": ("volume", 1.0), "l": ("volume", 1000.0),
    "ma": ("current", 1.0), "a": ("current", 1000.0),
    "mv": ("voltage", 1.0), "v": ("voltage", 1000.0), "kv": ("voltage", 1_000_000.0),
    "w": ("power", 1.0), "kw": ("power", 1000.0),
    "mmhg": ("pressure", 133.322), "kpa": ("pressure", 1000.0), "cmh2o": ("pressure", 98.0665),
    "psi": ("pressure", 6894.76), "bar": ("pressure", 100_000.0),
    "celsius": ("temperature_c", None), "fahrenheit": ("temperature_f", None),
    "bpm": ("rate_per_minute", 1.0), "hz": ("frequency", 1.0),
    "count": ("count", 1.0),
}

# words as written -> canonical unit
ALIASES: Dict[str, str] = {
    "s": "second", "sec": "second", "secs": "second", "second": "second", "seconds": "second",
    "min": "minute", "mins": "minute", "minute": "minute", "minutes": "minute",
    "h": "hour", "hr": "hour", "hrs": "hour", "hour": "hour", "hours": "hour",
    "d": "day", "day": "day", "days": "day",
    "wk": "week", "wks": "week", "week": "week", "weeks": "week",
    "month": "month", "months": "month", "mo": "month",
    "year": "year", "years": "year", "yr": "year", "yrs": "year",
    "%": "%", "percent": "%", "per cent": "%", "percentage points": "%",
    "mg": "mg", "g": "g", "gram": "g", "grams": "g", "kg": "kg",
    "mm": "mm", "cm": "cm", "m": "m", "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "ml": "ml", "mL": "ml", "l": "l", "L": "l", "liter": "l", "liters": "l", "litre": "l", "litres": "l",
    "ma": "ma", "mA": "ma", "a": "a", "A": "a", "amp": "a", "amps": "a",
    "mv": "mv", "mV": "mv", "v": "v", "V": "v", "volt": "v", "volts": "v", "kv": "kv", "kV": "kv",
    "w": "w", "W": "w", "watt": "w", "watts": "w", "kw": "kw", "kW": "kw",
    "mmhg": "mmhg", "mmHg": "mmhg", "kpa": "kpa", "kPa": "kpa", "cmh2o": "cmh2o", "cmH2O": "cmh2o",
    "psi": "psi", "bar": "bar",
    "°c": "celsius", "°C": "celsius", "celsius": "celsius", "°f": "fahrenheit", "°F": "fahrenheit",
    "fahrenheit": "fahrenheit",
    "bpm": "bpm", "hz": "hz", "Hz": "hz",
    "devices": "count", "device": "count", "units": "count", "unit": "count", "pieces": "count", "pcs": "count",
    "items": "count", "tickets": "count", "ticket": "count", "records": "count", "record": "count",
    "parts": "count", "part": "count",
}

# Unit words that may follow a number in prose. Longest first so "mmHg" wins over "m".
_ALIAS_WORDS = sorted(ALIASES, key=len, reverse=True)
UNIT_AFTER_NUMBER = re.compile(
    r"\s?(" + "|".join(re.escape(a) for a in _ALIAS_WORDS) + r")(?![A-Za-z0-9])", re.IGNORECASE
)

# Field-name suffix/words -> unit, for database fields that carry the unit in their name.
FIELD_UNIT_HINTS = [
    (re.compile(r"(^|_)(days)$"), "day"), (re.compile(r"(^|_)(hours)$"), "hour"),
    (re.compile(r"(^|_)(minutes)$"), "minute"), (re.compile(r"(^|_)(seconds)$"), "second"),
    (re.compile(r"percent|percentage|pct"), "%"),
    (re.compile(r"(^|_)(quantity|quantity_on_hand|reorder_threshold|count|total|sample_size|tickets)$"), "count"),
]
RATE_FIELD = re.compile(r"rate|ratio|fraction|share|compliance")


# D11: a rate such as "5 mL/h" or "2 L per min" is one compound unit. It is never matched to its numerator alone
# (5 mL/h is not 5 mL) and never converted: it only matches the same compound unit.
UNIT_DENOMINATOR = re.compile(
    r"\s?(?:/|\s+per\s+)\s?(" + "|".join(re.escape(a) for a in _ALIAS_WORDS) + r")(?![A-Za-z0-9])", re.IGNORECASE)


def compound(numerator: str, denominator: str) -> str:
    return f"{numerator}/{denominator}"


def canonical(word: Optional[str]) -> Optional[str]:
    if not word:
        return None
    word = word.strip()
    return ALIASES.get(word) or ALIASES.get(word.lower())


def dimension(unit: Optional[str]) -> Optional[str]:
    if unit and "/" in unit:
        return f"rate:{unit}"  # a compound unit is its own dimension
    return UNITS[unit][0] if unit in UNITS else None


def compatible(a: Optional[str], b: Optional[str]) -> bool:
    """Same dimension (or either unknown)."""
    if a is None or b is None:
        return True
    if "/" in a or "/" in b:
        return a == b
    return dimension(a) == dimension(b)


def convert(value: float, from_unit: str, to_unit: str) -> Optional[float]:
    """Exact conversion inside one dimension; None when not possible (calendar units, temperatures, mismatch)."""
    if from_unit == to_unit:
        return value
    if from_unit not in UNITS or to_unit not in UNITS:
        return None
    (d1, f1), (d2, f2) = UNITS[from_unit], UNITS[to_unit]
    if d1 != d2 or f1 is None or f2 is None:
        return None
    return value * f1 / f2


def unit_from_field(path: str) -> Optional[str]:
    """Unit implied by a field name: '..._days' -> day; any segment naming a percentage -> % (e.g.
    'value.percentages.active')."""
    segments = [re.sub(r"\[\d+\]", "", s).lower() for s in path.split(".")]
    if any(re.search(r"percent|percentage|pct", s) for s in segments):
        return "%"
    for pattern, unit in FIELD_UNIT_HINTS:
        if pattern.search(segments[-1]):
            return unit
    return None
